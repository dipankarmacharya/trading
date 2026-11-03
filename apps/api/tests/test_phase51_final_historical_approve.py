"""Phase 5.1 final: historical paper approval in an isolated fixture workspace.

Never touches the real repo trader/ workspace. No broker HTTP, no fills, no P&L.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ORDERS_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-risk" / "orders-tsla.json"
PLAN_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-budget" / "plan-tsla.json"
NOW = "2026-10-19 10:15"
EXPECT_FP = "c38dc9bf3e621b26"
PROD_PATHS = (
    REPO / "trader" / "orders.json",
    REPO / "trader" / "state" / "risk.json",
    REPO / "trader" / "state" / "broker.json",
    REPO / "trader" / "portfolio.json",
)


def _sha(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-phase51-final-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(
        REPO / "engine" / "day-trader-skill",
        root / "engine" / "day-trader-skill",
        target_is_directory=True,
    )
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    trader = root / "trader"
    trader.mkdir()
    (trader / "state").mkdir()
    shutil.copy2(CFG_EXAMPLE, trader / "config.json")
    shutil.copy2(ORDERS_FIX, trader / "orders.json")
    shutil.copy2(PLAN_FIX, trader / "plan.json")
    return tmp


class Phase51FinalHistoricalApproveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod_hashes = {str(p): _sha(p) for p in PROD_PATHS}

    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        import importlib

        from app.db.connection import reset_db_cache
        import app.jobs as jobs_mod
        import app.main as main_mod

        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self._http_calls: list[tuple] = []

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE

        JOB_QUEUE.clear()
        reset_db_cache()
        os.environ.pop("TRADEROS_ROOT", None)
        self._tmp.cleanup()
        import importlib
        import app.main as main_mod

        importlib.reload(main_mod)
        for p in PROD_PATHS:
            self.assertEqual(
                _sha(p),
                self.prod_hashes[str(p)],
                f"production workspace mutated: {p}",
            )

    def _run_risk(self):
        res = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "now": NOW, "no_write": False},
        )
        self.assertEqual(res.status_code, 200, res.text)

    def test_final_historical_fixture_approve_once(self):
        """Isolated TSLA 2026-10-19 fixture: HISTORICAL READY → one yes → no duplicate → no HTTP."""
        self._run_risk()

        preview = self.client.post(
            "/api/tickets/preview",
            json={"symbol": "TSLA", "now": NOW, "persist": True},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["status"], "historical_fixture_ready")
        self.assertFalse(body.get("broker_http"))
        self.assertEqual(body["tickets"]["live_ready_count"], 0)
        self.assertEqual(body["tickets"]["historical_fixture_count"], 1)
        self.assertNotEqual(body["status"], "live_ready")
        self.assertNotIn("LIVE READY", (body.get("status") or "").upper())

        t = body["tickets"]["tickets"][0]
        self.assertTrue(t["historical_fixture"])
        self.assertFalse(t["live_ready"])
        self.assertTrue(t["ready"])
        self.assertIn("HISTORICAL FIXTURE READY", t["status_display"])
        self.assertNotIn("LIVE READY", (t.get("status_display") or "").upper())
        self.assertEqual(t["symbol"], "TSLA")
        self.assertEqual(t["qty"], 8.0)
        self.assertEqual(t["entry"], 364.18)
        self.assertEqual(t["stop"], 358.32)
        self.assertEqual(t["target"], 370.04)
        self.assertEqual(t["max_loss"], 46.88)
        self.assertEqual(t["fingerprint"], EXPECT_FP)
        self.assertTrue(t["fingerprint_match_risk"])
        self.assertEqual(body["tickets"]["clock"]["evaluation_today"], "2026-10-19")
        self.assertEqual(body["tickets"]["clock"]["risk_date"], "2026-10-19")
        self.assertNotEqual(body["tickets"]["clock"]["real_today_ny"], "2026-10-19")

        # Reject without historical acknowledgement
        blocked = self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "symbol": "TSLA",
                "now": NOW,
            },
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["detail"]["error"]["code"], "historical_fixture")
        self.assertFalse((self.root / "trader" / "state" / "broker.json").is_file())

        # Reject non-yes reply
        sure = self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "sure",
                "confirm": True,
                "acknowledge_historical_fixture": True,
                "symbol": "TSLA",
                "now": NOW,
            },
        )
        self.assertEqual(sure.status_code, 422, sure.text)
        self.assertFalse((self.root / "trader" / "state" / "broker.json").is_file())

        # Patch urllib to prove no broker HTTP during approve
        import urllib.request

        real_urlopen = urllib.request.urlopen

        def guarded_urlopen(*args, **kwargs):
            self._http_calls.append((args, kwargs))
            return real_urlopen(*args, **kwargs)

        with mock.patch("urllib.request.urlopen", side_effect=guarded_urlopen):
            ok = self.client.post(
                "/api/tickets/approve",
                json={
                    "index": 1,
                    "reply": "yes",
                    "confirm": True,
                    "acknowledge_historical_fixture": True,
                    "symbol": "TSLA",
                    "now": NOW,
                },
            )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["status"], "approved_recorded")
        self.assertFalse(ok.json().get("broker_http"))
        self.assertEqual(self._http_calls, [])

        broker_path = self.root / "trader" / "state" / "broker.json"
        self.assertTrue(broker_path.is_file())
        broker = json.loads(broker_path.read_text(encoding="utf-8"))
        rows = broker.get("orders") or []
        approved = [r for r in rows if r.get("status") == "approved"]
        self.assertEqual(len(approved), 1)
        rec = approved[0]
        self.assertEqual(rec["fingerprint"], EXPECT_FP)
        self.assertEqual(rec["symbol"], "TSLA")
        self.assertEqual(rec["date"], "2026-10-19")
        self.assertEqual(rec["reply"], "yes")
        self.assertTrue(rec.get("paper"))
        self.assertEqual(str(rec.get("qty")), "8")

        # Duplicate yes refused — still exactly one approved row
        dup = self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "acknowledge_historical_fixture": True,
                "symbol": "TSLA",
                "now": NOW,
            },
        )
        self.assertIn(dup.status_code, (409, 422), dup.text)
        broker2 = json.loads(broker_path.read_text(encoding="utf-8"))
        approved2 = [r for r in (broker2.get("orders") or []) if r.get("status") == "approved"]
        self.assertEqual(len(approved2), 1)

        # No fills / portfolio / result statuses
        self.assertFalse((self.root / "trader" / "portfolio.json").is_file())
        statuses = {r.get("status") for r in (broker2.get("orders") or [])}
        self.assertEqual(statuses, {"approved"})
        self.assertNotIn("filled", statuses)
        self.assertNotIn("placed", statuses)

        # Persist isolated artifact summary for the report (under tmp; cleaned after assert dump)
        summary = {
            "isolated_root": str(self.root),
            "files_written": {
                "trader/state/risk.json": True,
                "trader/state/broker.json": broker2,
            },
            "orders_unchanged_sha256": hashlib.sha256(
                (self.root / "trader" / "orders.json").read_bytes()
            ).hexdigest(),
            "fixture_orders_sha256": hashlib.sha256(ORDERS_FIX.read_bytes()).hexdigest(),
        }
        self.assertEqual(
            summary["orders_unchanged_sha256"],
            summary["fixture_orders_sha256"],
            "isolated orders.json must remain the fixture copy",
        )
        # Attach for optional discovery (not required by unittest)
        Phase51FinalHistoricalApproveTests.last_summary = summary  # type: ignore[attr-defined]


if __name__ == "__main__":
    unittest.main()
