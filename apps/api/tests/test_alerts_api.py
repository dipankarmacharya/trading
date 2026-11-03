"""Phase 4.3: alerts API wrap of original trader-alerts/alerts.py (offline fixtures)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
PLAN_FIXTURE = "engine/day-trader-skill/tests/fixtures/trader-budget/plan-tsla.json"
OFFLINE = "engine/day-trader-skill/tests/fixtures/trader-alerts"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-alerts-")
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
    # Seed plan for from-plan tests
    plan_src = REPO / "engine/day-trader-skill/tests/fixtures/trader-budget/plan-tsla.json"
    shutil.copy2(plan_src, trader / "plan.json")
    return tmp


class AlertsApiTests(unittest.TestCase):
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

    def test_list_empty(self):
        res = self.client.get("/api/alerts")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["alerts"]["empty"])
        self.assertEqual(body["alerts"]["rule_count"], 0)

    def test_add_and_duplicate(self):
        res = self.client.post(
            "/api/alerts",
            json={"symbol": "AAPL", "above": 350},
        )
        self.assertEqual(res.status_code, 200, res.text)
        listing = self.client.get("/api/alerts").json()
        self.assertEqual(listing["alerts"]["rule_count"], 1)
        self.assertEqual(listing["alerts"]["rules"][0]["type"], "above")
        self.assertEqual(listing["alerts"]["rules"][0]["status"], "armed")

        dup = self.client.post("/api/alerts", json={"symbol": "AAPL", "above": 350})
        self.assertEqual(dup.status_code, 409, dup.text)

    def test_invalid_condition(self):
        res = self.client.post("/api/alerts", json={"symbol": "AAPL"})
        self.assertEqual(res.status_code, 400, res.text)
        res2 = self.client.post(
            "/api/alerts",
            json={"symbol": "AAPL", "above": 1, "below": 2},
        )
        self.assertIn(res2.status_code, (400, 422), res2.text)

    def test_from_plan_and_check_reel(self):
        add = self.client.post("/api/alerts/from-plan", json={})
        self.assertEqual(add.status_code, 200, add.text)
        bell = self.client.post("/api/alerts", json={"opening_bell": True})
        self.assertEqual(bell.status_code, 200, bell.text)

        # 10:52 — opening bell rings
        c1 = self.client.post(
            "/api/alerts/check",
            json={
                "offline": OFFLINE,
                "now": "2026-10-19 10:52",
                "persist": True,
            },
        )
        self.assertEqual(c1.status_code, 200, c1.text)
        b1 = c1.json()
        self.assertTrue(b1.get("rang"))
        self.assertEqual(b1["status"], "triggered")
        ids = [r["id"] for r in b1["check"]["rings"]]
        self.assertIn("opening-bell", ids)

        # 10:53 — nothing hit (parity with engine reel)
        c2 = self.client.post(
            "/api/alerts/check",
            json={"offline": OFFLINE, "now": "2026-10-19 10:53", "persist": True},
        )
        self.assertEqual(c2.status_code, 200, c2.text)
        b2 = c2.json()
        self.assertFalse(b2.get("rang"))
        self.assertEqual(b2["status"], "clear")
        self.assertTrue(b2["check"]["empty_rings"])
        self.assertAlmostEqual(b2["check"]["quotes_all"]["TSLA"], 366.475, places=3)

        # Flat-by at 15:55
        c3 = self.client.post(
            "/api/alerts/check",
            json={"offline": OFFLINE, "now": "2026-10-19 15:55", "persist": True},
        )
        self.assertEqual(c3.status_code, 200, c3.text)
        self.assertTrue(c3.json().get("rang"))
        self.assertTrue(
            any("flat" in str(r.get("id", "")).lower() or "Flat" in r.get("message", "")
                for r in c3.json()["check"]["rings"])
        )

        # Snapshot + history
        latest = self.client.get("/api/alerts/check/latest")
        self.assertEqual(latest.status_code, 200, latest.text)
        hist = self.client.get("/api/alerts/history")
        self.assertEqual(hist.status_code, 200, hist.text)
        self.assertGreaterEqual(len(hist.json()["history"]["app_checks"]), 1)
        self.assertGreaterEqual(len(hist.json()["history"]["engine_rung_events"]), 1)

        # Symbol isolation
        listing_ko = self.client.get("/api/alerts?symbol=KO")
        self.assertEqual(listing_ko.status_code, 200)
        self.assertEqual(listing_ko.json()["alerts"]["rule_count"], 0)
        listing_tsla = self.client.get("/api/alerts?symbol=TSLA")
        self.assertGreaterEqual(listing_tsla.json()["alerts"]["rule_count"], 2)

    def test_reset_and_not_rung(self):
        self.client.post("/api/alerts", json={"opening_bell": True})
        self.client.post(
            "/api/alerts/check",
            json={"offline": OFFLINE, "now": "2026-10-19 10:52", "persist": True},
        )
        ok = self.client.post("/api/alerts/reset", json={"id": "opening-bell"})
        self.assertEqual(ok.status_code, 200, ok.text)
        again = self.client.post("/api/alerts/reset", json={"id": "opening-bell"})
        self.assertEqual(again.status_code, 404, again.text)

    def test_clock(self):
        open_ = self.client.get("/api/alerts/clock?now=2026-10-19%2010:15")
        self.assertEqual(open_.status_code, 200, open_.text)
        self.assertTrue(open_.json()["market"]["open"])
        closed = self.client.post(
            "/api/alerts/clock",
            json={"now": "2026-12-25T10:00"},
        )
        self.assertEqual(closed.status_code, 200, closed.text)
        self.assertFalse(closed.json()["market"]["open"])

    def test_quote_offline(self):
        res = self.client.post(
            "/api/alerts/quote",
            json={"symbols": ["AAPL", "KO"], "offline": OFFLINE, "write": True},
        )
        self.assertEqual(res.status_code, 200, res.text)
        q = res.json()["quotes"]
        self.assertIn("AAPL", q)
        self.assertEqual(q["AAPL"]["price"], 341.27)
        self.assertTrue((self.root / "trader" / "prices.json").is_file())

    def test_check_without_rules(self):
        res = self.client.post(
            "/api/alerts/check",
            json={"offline": OFFLINE, "now": "2026-10-19 10:52"},
        )
        self.assertEqual(res.status_code, 404, res.text)

    def test_restart_persistence(self):
        self.client.post("/api/alerts", json={"symbol": "AAPL", "above": 340})
        rules_path = self.root / "trader" / "alerts.json"
        self.assertTrue(rules_path.is_file())
        # Reload app (same TRADEROS_ROOT)
        import importlib
        import app.main as main_mod

        importlib.reload(main_mod)
        client2 = TestClient(main_mod.app)
        try:
            listing = client2.get("/api/alerts").json()
            self.assertEqual(listing["alerts"]["rule_count"], 1)
        finally:
            client2.close()

    def test_no_delete_route(self):
        paths = {getattr(r, "path", None) for r in self.client.app.routes}
        self.assertNotIn("/api/alerts/{id}", paths)
        # reset exists
        self.assertTrue(any("/api/alerts/reset" == getattr(r, "path", None) for r in self.client.app.routes))


if __name__ == "__main__":
    unittest.main()
