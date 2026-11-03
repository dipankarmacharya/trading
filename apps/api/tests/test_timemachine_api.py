"""Phase 3.2: Time Machine API — offline fixture parity + job lifecycle."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
TM_FIX = (
    REPO
    / "engine"
    / "day-trader-skill"
    / "tests"
    / "fixtures"
    / "trader-timemachine"
    / "TSLA-60d5m.json.gz"
)
TM_SCRIPT = REPO / "engine" / "day-trader-skill" / "trader-timemachine" / "timemachine.py"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"

PLAN = {
    "created_by": "trader-exit",
    "symbol": "TSLA",
    "side": "buy",
    "date": "2026-10-19",
    "setup": "orb",
    "entry": 364.18,
    "entry_time": "10:15 AM",
    "entry_bar": 8,
    "interval": "5m",
    "opening_range": {"high": 362.18, "low": 354.47, "minutes": 15},
    "stop": 358.32,
    "stop_rule": "or_mid",
    "stop_label": "opening-range midpoint",
    "target": 370.04,
    "target_r": 1.0,
    "target_label": "1R (one times the risk)",
    "risk_per_share": 5.86,
    "reward_risk": 1.0,
    "flat_by": "15:55",
}

REPLAYS = 500
SEED = 19
NOW = "2026-10-19 10:50"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-tm-")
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
    (trader / "plan.json").write_text(json.dumps(PLAN), encoding="utf-8")
    return tmp


def _wait_job(client: TestClient, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200, res.text
        job = res.json()["job"]
        if job["status"] in ("completed", "failed", "cancelled", "interrupted"):
            return job
        time.sleep(0.15)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")


class TimeMachineApiTests(unittest.TestCase):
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

    def test_latest_missing(self):
        res = self.client.get("/api/timemachine/latest")
        self.assertEqual(res.status_code, 404)

    def test_bad_replays_rejected(self):
        res = self.client.post(
            "/api/timemachine/run",
            json={"replays": 0, "offline": str(TM_FIX), "now": NOW},
        )
        self.assertEqual(res.status_code, 422)

    def test_symbol_mismatch_with_plan(self):
        res = self.client.post(
            "/api/timemachine/run",
            json={
                "symbol": "AAPL",
                "offline": str(TM_FIX),
                "now": NOW,
                "replays": REPLAYS,
                "use_workspace_plan": True,
            },
        )
        self.assertEqual(res.status_code, 409)

    def test_offline_run_matches_direct_cli(self):
        # Direct engine invocation (same settings + seed)
        cmd = [
            "python3",
            str(TM_SCRIPT),
            "run",
            "--plan",
            "trader/plan.json",
            "--offline",
            str(TM_FIX),
            "--now",
            NOW,
            "--replays",
            str(REPLAYS),
            "--seed",
            str(SEED),
            "--until",
            "15:55",
            "--json",
        ]
        direct = subprocess.run(cmd, cwd=str(self.root), capture_output=True, text=True, check=False)
        self.assertEqual(direct.returncode, 0, direct.stderr)
        direct_doc = json.loads(direct.stdout)

        # API job
        res = self.client.post(
            "/api/timemachine/run",
            json={
                "offline": str(TM_FIX),
                "now": NOW,
                "replays": REPLAYS,
                "seed": SEED,
                "write": True,
                "use_workspace_plan": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        job_id = res.json()["job_id"]
        job = _wait_job(self.client, job_id)
        self.assertEqual(job["status"], "completed", job)

        latest = self.client.get("/api/timemachine/latest?symbol=TSLA")
        self.assertEqual(latest.status_code, 200, latest.text)
        body = latest.json()
        tm = body["timemachine"]
        self.assertEqual(tm["source"], "offline")
        self.assertIn("mc", tm)
        self.assertIn("history", tm)
        self.assertNotEqual(tm.get("mc"), tm.get("history"))

        # Exact parity on odds / history counts
        for key in ("p_target", "p_stop", "p_neither", "p_green", "avg_R", "seed", "replays"):
            self.assertEqual(tm["mc"][key], direct_doc["mc"][key], key)
        for key in ("sessions", "triggered", "target", "stop", "close", "green", "avg_R"):
            self.assertEqual(tm["history"][key], direct_doc["history"][key], key)
        self.assertEqual(tm["verdict"], direct_doc["verdict"])

    def test_stale_symbol_on_latest(self):
        # Plant a completed artifact for TSLA then query AAPL
        res = self.client.post(
            "/api/timemachine/run",
            json={
                "offline": str(TM_FIX),
                "now": NOW,
                "replays": 200,
                "seed": SEED,
                "write": True,
            },
        )
        job = _wait_job(self.client, res.json()["job_id"])
        self.assertEqual(job["status"], "completed", job)
        bad = self.client.get("/api/timemachine/latest?symbol=AAPL")
        self.assertEqual(bad.status_code, 409)

    def test_duplicate_job_conflict(self):
        body = {
            "offline": str(TM_FIX),
            "now": NOW,
            "replays": 8000,
            "seed": SEED,
            "write": True,
        }
        first = self.client.post("/api/timemachine/run", json=body)
        self.assertEqual(first.status_code, 200, first.text)
        second = self.client.post("/api/timemachine/run", json=body)
        self.assertEqual(second.status_code, 409, second.text)
        _wait_job(self.client, first.json()["job_id"], timeout=120)


if __name__ == "__main__":
    unittest.main()
