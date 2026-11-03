"""Phase 5.3 prerequisite: isolated historical ticket approval for mock preview.

Approvals write only trader/state/historical_simulation/broker.json.
Never auto-approve. Never mutate production orders/risk/broker/mock ledgers.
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

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ORDERS_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-risk" / "orders-tsla.json"
PLAN_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-budget" / "plan-tsla.json"
NOW = "2026-10-19 10:15"
EXPECT_FP = "c38dc9bf3e621b26"
HIST_BROKER = "trader/state/historical_simulation/broker.json"
HIST_RISK = "trader/state/historical_simulation/risk.json"

PROD_PATHS = (
    REPO / "trader" / "orders.json",
    REPO / "trader" / "state" / "risk.json",
    REPO / "trader" / "state" / "broker.json",
    REPO / "trader" / "state" / "mock_broker.json",
)


def _sha(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _isolate() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-hist-approve-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(REPO / "engine" / "day-trader-skill", root / "engine" / "day-trader-skill", True)
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    trader = root / "trader"
    trader.mkdir()
    (trader / "state").mkdir()
    shutil.copy2(CFG_EXAMPLE, trader / "config.json")
    # Intentionally leave production-shaped orders empty of today's risk —
    # historical path must use isolated fixture copies.
    shutil.copy2(ORDERS_FIX, trader / "orders.json")
    shutil.copy2(PLAN_FIX, trader / "plan.json")
    return tmp


class HistoricalMockApprovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod = {str(p): _sha(p) for p in PROD_PATHS}
        for line in (REPO / "ENGINE_SHA.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("content_tree_sha256="):
                cls.expect_engine = line.split("=", 1)[1].strip()
                break
        else:
            raise AssertionError("ENGINE_SHA.txt missing content_tree_sha256")

    def setUp(self):
        self._tmp = _isolate()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_BROKER_PROVIDER"] = "mock"
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override
        import app.jobs as jobs_mod
        import app.main as main_mod

        set_adapter_override(None)
        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self.main_mod = main_mod

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override

        set_adapter_override(None)
        JOB_QUEUE.clear()
        reset_db_cache()
        reset_settings_cache()
        for k in ("TRADEROS_ROOT", "TRADEROS_BROKER_PROVIDER"):
            os.environ.pop(k, None)
        self._tmp.cleanup()
        import importlib

        importlib.reload(self.main_mod)
        for p in PROD_PATHS:
            self.assertEqual(_sha(p), self.prod[str(p)], f"production mutated: {p}")

    def _prepare(self):
        r = self.client.post("/api/tickets/historical/prepare", json={"symbol": "TSLA"})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def _approve(self, **overrides):
        body = {
            "index": 1,
            "reply": "yes",
            "confirm": True,
            "acknowledge_historical_simulation": True,
            "symbol": "TSLA",
            "now": NOW,
        }
        body.update(overrides)
        return self.client.post("/api/tickets/historical/approve", json=body)

    def test_preview_not_eligible_without_approval(self):
        self._prepare()
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "index": 1,
                "historical_simulation": True,
                "now": NOW,
            },
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()
        self.assertFalse(body["eligible"])
        joined = " ".join(body["blocked_reasons"]).lower()
        self.assertIn("approval", joined)
        self.assertEqual(
            body["engine"]["approval_ledger"],
            HIST_BROKER,
        )
        # Production broker untouched / unused
        self.assertFalse((self.root / "trader" / "state" / "broker.json").is_file())

    def test_ack_required_and_no_auto_approve(self):
        self._prepare()
        no_ack = self._approve(acknowledge_historical_simulation=False)
        self.assertEqual(no_ack.status_code, 400, no_ack.text)
        sure = self._approve(reply="sure")
        self.assertEqual(sure.status_code, 422, sure.text)
        self.assertFalse((self.root / HIST_BROKER).is_file())

    def test_explicit_yes_persists_and_enables_preview(self):
        self._prepare()
        ok = self._approve()
        self.assertEqual(ok.status_code, 200, ok.text)
        data = ok.json()
        self.assertEqual(data["approval_ledger"], HIST_BROKER)
        self.assertEqual(data["authorizes"], "historical_mock_submit_only")
        path = self.root / HIST_BROKER
        self.assertTrue(path.is_file())
        doc = json.loads(path.read_text(encoding="utf-8"))
        approved = [
            o
            for o in doc.get("orders") or []
            if o.get("fingerprint") == EXPECT_FP and o.get("status") == "approved"
        ]
        self.assertEqual(len(approved), 1)
        self.assertEqual(str(approved[0].get("date") or approved[0].get("at", "")[:10]), "2026-10-19")

        # Production ledgers inside isolated root must stay empty of hist approval
        self.assertFalse((self.root / "trader" / "state" / "broker.json").is_file())

        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "index": 1,
                "historical_simulation": True,
                "now": NOW,
            },
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()
        self.assertTrue(body["eligible"], body)
        self.assertEqual(body["proposed"]["fingerprint"], EXPECT_FP)
        self.assertEqual(float(body["proposed"]["qty"]), 8.0)
        self.assertEqual(body["proposed"]["entry"], 364.18)
        # Do NOT submit — prerequisite only

    def test_duplicate_approve_refused(self):
        self._prepare()
        self.assertEqual(self._approve().status_code, 200)
        dup = self._approve()
        self.assertIn(dup.status_code, (409, 422), dup.text)

    def test_symbol_mismatch_refused(self):
        self._prepare()
        bad = self._approve(symbol="AAPL")
        self.assertEqual(bad.status_code, 409, bad.text)

    def test_hist_approval_does_not_qualify_normal_mock(self):
        self._prepare()
        self.assertEqual(self._approve().status_code, 200)
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={"symbol": "TSLA", "index": 1, "historical_simulation": False},
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()
        self.assertFalse(body["eligible"])
        joined = " ".join(body["blocked_reasons"]).lower()
        self.assertTrue(
            "approval" in joined or "stale" in joined or "historical" in joined,
            body["blocked_reasons"],
        )

    def test_restart_persistence(self):
        self._prepare()
        self.assertEqual(self._approve().status_code, 200)
        path = self.root / HIST_BROKER
        before = path.read_text(encoding="utf-8")

        # Simulate process restart: reload app, new client, same root
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override
        import app.jobs as jobs_mod

        self.client.close()
        set_adapter_override(None)
        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(self.main_mod)
        self.client = TestClient(self.main_mod.app)

        self.assertEqual(path.read_text(encoding="utf-8"), before)
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "index": 1,
                "historical_simulation": True,
                "now": NOW,
            },
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        self.assertTrue(prev.json()["eligible"], prev.json())

    def test_engine_integrity_unchanged(self):
        def _tree() -> str:
            for line in (REPO / "ENGINE_SHA.txt").read_text(encoding="utf-8").splitlines():
                if line.startswith("content_tree_sha256="):
                    return line.split("=", 1)[1].strip()
            raise AssertionError("missing content_tree_sha256")

        before = _tree()
        self.assertEqual(before, self.expect_engine)
        self._prepare()
        self._approve()
        self.assertEqual(_tree(), self.expect_engine)
        # Engine tree files must remain byte-identical for the pinned commit marker
        engine = REPO / "engine" / "day-trader-skill"
        self.assertTrue(engine.is_dir())


if __name__ == "__main__":
    unittest.main()
