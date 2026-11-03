"""Phase 1 Step 3: entry / exit / budget / risk offline integration tests."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures"
ENTRY = FIX / "trader-entry" / "TSLA-2026-10-19-5m.json"
PLAN = FIX / "trader-budget" / "plan-tsla.json"
ORDERS = FIX / "trader-risk" / "orders-tsla.json"
DAILY = FIX / "trader-scanner" / "daily-spark-2026-10-19.json"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-step3-")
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
    return tmp


def _wait_job(client: TestClient, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200, res.text
        last = res.json()["job"]
        if last["status"] in {"completed", "failed", "cancelled", "interrupted"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish: {last}")


class TradeApiTests(unittest.TestCase):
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

    def test_entry_waiting_triggered_expired(self):
        waiting = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": "2026-10-19 10:12",
            },
        )
        self.assertEqual(waiting.status_code, 200, waiting.text)
        w = waiting.json()
        self.assertEqual(w["entry"]["status"], "waiting")
        self.assertIn("forming", w["entry"])
        self.assertIn("run_id", w)
        self.assertIn("input_fingerprint", w)

        triggered = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": "2026-10-19 10:15",
                "write": True,
            },
        )
        self.assertEqual(triggered.status_code, 200, triggered.text)
        t = triggered.json()
        self.assertEqual(t["entry"]["status"], "triggered")
        self.assertEqual(t["entry"]["trigger"]["price"], 364.18)
        self.assertTrue((self.root / "trader" / "entry.json").is_file())

        # Direct script parity for trigger price
        import subprocess
        import sys

        raw = subprocess.run(
            [
                sys.executable,
                str(REPO / "engine/day-trader-skill/trader-entry/entry.py"),
                "check",
                "TSLA",
                "--offline",
                str(ENTRY),
                "--now",
                "2026-10-19 10:15",
                "--json",
            ],
            cwd=str(self.root),
            capture_output=True,
            text=True,
            check=False,
        )
        direct = json.loads(raw.stdout)
        self.assertEqual(direct["trigger"]["price"], t["entry"]["trigger"]["price"])

        expired = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "setup": "level",
                "level": 9999,
                "offline": str(ENTRY),
                "now": "2026-10-19 15:31",
            },
        )
        self.assertEqual(expired.status_code, 200, expired.text)
        self.assertEqual(expired.json()["entry"]["status"], "expired")

    def test_exit_plan_and_get_plan(self):
        res = self.client.post(
            "/api/exit/plan",
            json={
                "symbol": "TSLA",
                "entry": 364.18,
                "or_high": 362.18,
                "or_low": 354.47,
                "stop": "or-mid",
                "target": "1R",
                "now": "2026-10-19 10:15",
                "write": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        plan = res.json()["plan"]
        self.assertEqual(plan["stop"], 358.32)
        self.assertEqual(plan["target"], 370.04)
        self.assertEqual(plan["risk_per_share"], 5.86)
        self.assertEqual(plan["stop_rule"], "or_mid")
        self.assertEqual(plan["flat_by"], "15:55")

        got = self.client.get("/api/plan")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.json()["plan"]["stop"], 358.32)

        bad = self.client.get("/api/plan", params={"symbol": "AAPL"})
        self.assertEqual(bad.status_code, 409)
        self.assertEqual(bad.json()["detail"]["error"]["code"], "symbol_mismatch")

        invalid = self.client.post(
            "/api/exit/plan",
            json={"symbol": "TSLA", "entry": 364.18, "stop": "magic-fib", "target": "1R"},
        )
        # Pydantic schema validation (Step 5) returns 422 for invalid stop methods
        self.assertIn(invalid.status_code, (400, 422))

    def test_budget_size_and_boundary(self):
        shutil.copy2(PLAN, self.root / "trader" / "plan.json")
        ok = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "write": True},
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        body = ok.json()
        self.assertEqual(body["budget"]["labeled"]["shares"], 8)
        self.assertEqual(body["budget"]["labeled"]["planned_risk_usd"], 46.88)
        self.assertEqual(body["budget"]["labeled"]["notional_usd"], 2913.44)
        self.assertTrue((self.root / "trader" / "orders.json").is_file())

        # Boundary: max loss too small for one share at 5.86 risk
        refuse = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "budget": 5000, "now": "2026-10-19 10:15", "write": False},
        )
        # Still OK with default $50. Force refusal by rewriting config max_loss
        cfg = json.loads((self.root / "trader" / "config.json").read_text(encoding="utf-8"))
        cfg["max_loss_per_trade_usd"] = 1
        (self.root / "trader" / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        boundary = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "write": False},
        )
        self.assertEqual(boundary.status_code, 422, boundary.text)
        self.assertEqual(boundary.json()["detail"]["error"]["code"], "tool_refused")

    def test_risk_pass_and_block(self):
        shutil.copy2(PLAN, self.root / "trader" / "plan.json")
        # restore config defaults
        shutil.copy2(CFG_EXAMPLE, self.root / "trader" / "config.json")
        sized = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "write": True},
        )
        self.assertEqual(sized.status_code, 200, sized.text)

        passed = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "no_write": True},
        )
        self.assertEqual(passed.status_code, 200, passed.text)
        summary = passed.json()["risk"]["summary"]
        self.assertTrue(summary["all_pass"])
        self.assertEqual(summary["verdicts"][0]["verdict"], "PASS")
        self.assertEqual(summary["verdicts"][0]["reasons"], [])

        # Block: 9 shares over $50 max loss
        orders = json.loads((self.root / "trader" / "orders.json").read_text(encoding="utf-8"))
        orders["orders"][0]["qty"] = "9"
        (self.root / "trader" / "orders.json").write_text(json.dumps(orders), encoding="utf-8")
        blocked = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "no_write": True},
        )
        self.assertEqual(blocked.status_code, 200, blocked.text)
        bsum = blocked.json()["risk"]["summary"]
        self.assertEqual(bsum["verdicts"][0]["verdict"], "BLOCK")
        self.assertTrue(bsum["verdicts"][0]["reasons"])

    def test_mismatched_symbol_and_prerequisites(self):
        # budget without plan
        missing = self.client.post("/api/budget/size", json={"symbol": "TSLA"})
        self.assertEqual(missing.status_code, 409)
        self.assertEqual(missing.json()["detail"]["error"]["code"], "prerequisite")

        risk_missing = self.client.post("/api/risk/check", json={})
        self.assertEqual(risk_missing.status_code, 409)

        shutil.copy2(PLAN, self.root / "trader" / "plan.json")
        wrong = self.client.post("/api/budget/size", json={"symbol": "AAPL"})
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(wrong.json()["detail"]["error"]["code"], "symbol_mismatch")

        # plant entry for NVDA then ask exit for TSLA from file
        (self.root / "trader" / "entry.json").write_text(
            json.dumps(
                {
                    "symbol": "NVDA",
                    "status": "triggered",
                    "setup": "orb",
                    "side": "buy",
                    "opening_range": {"high": 100, "low": 90, "minutes": 15},
                    "trigger": {"price": 101, "time": "10:15 AM", "bar_index": 8},
                }
            ),
            encoding="utf-8",
        )
        mismatch = self.client.post(
            "/api/exit/plan",
            json={"symbol": "TSLA", "stop": "or-mid", "target": "1R", "now": "2026-10-19 10:15"},
        )
        self.assertEqual(mismatch.status_code, 409)

    def test_scanner_still_works(self):
        res = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 0,
                "min_volume": 0,
                "timeout_sec": 60,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        job = _wait_job(self.client, res.json()["job_id"])
        self.assertEqual(job["status"], "completed", job)

    def test_health_step3(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(res.json()["phase1_step"], 3)


if __name__ == "__main__":
    unittest.main()
