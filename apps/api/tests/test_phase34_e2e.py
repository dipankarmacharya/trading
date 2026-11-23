"""Phase 3.4: full offline TSLA research workflow with Time Machine + charts.

Runs real engine tools via the API (not hardcoded UI values). Asserts the
canonical Oct 19 2026 reel numbers and 10k-replay / seed-19 Time Machine odds.
"""

from __future__ import annotations

import hashlib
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
DAILY = FIX / "trader-scanner" / "daily-spark-2026-10-19.json"
TM_FIX = FIX / "trader-timemachine" / "TSLA-60d5m.json.gz"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"

NOW_TRIGGERED = "2026-10-19 10:15"
NOW_TM = "2026-10-19 10:50"
REPLAYS = 10000
SEED = 19


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-p34-")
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


def _wait_job(client: TestClient, job_id: str, timeout: float = 300.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200, res.text
        last = res.json()["job"]
        if last["status"] in {"completed", "failed", "cancelled", "interrupted"}:
            return last
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish: {last}")


class Phase34FullWorkflowTests(unittest.TestCase):
    """scanner → entry → exit → budget → risk → chart → Time Machine."""

    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        from app.settings import reset_settings_cache

        JOB_QUEUE.clear()
        reset_db_cache()
        reset_settings_cache()
        os.environ.pop("TRADEROS_ROOT", None)
        self._tmp.cleanup()
        import importlib
        import app.main as main_mod

        importlib.reload(main_mod)

    def test_tsla_full_research_workflow_with_timemachine(self):
        # 1) Scanner daily offline
        scan_res = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 0,
                "min_volume": 0,
                "timeout_sec": 60,
            },
        )
        self.assertEqual(scan_res.status_code, 200, scan_res.text)
        scan_job = _wait_job(self.client, scan_res.json()["job_id"])
        self.assertEqual(scan_job["status"], "completed", scan_job)

        wl = self.client.get("/api/watchlist")
        self.assertEqual(wl.status_code, 200)
        wl_body = wl.json()
        watchlist = wl_body.get("watchlist") or wl_body.get("data") or {}
        hits = watchlist.get("hits") or []
        self.assertIsInstance(hits, list)

        # 2) Entry check — triggered
        triggered = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": NOW_TRIGGERED,
                "write": True,
            },
        )
        self.assertEqual(triggered.status_code, 200, triggered.text)
        entry = triggered.json()["entry"]
        self.assertEqual(entry["status"], "triggered")
        self.assertEqual(entry["trigger"]["price"], 364.18)

        # 3) Exit plan — or-mid / 1R
        plan_res = self.client.post(
            "/api/exit/plan",
            json={
                "symbol": "TSLA",
                "entry": entry["trigger"]["price"],
                "or_high": entry["opening_range"]["high"],
                "or_low": entry["opening_range"]["low"],
                "stop": "or-mid",
                "target": "1R",
                "now": NOW_TRIGGERED,
                "write": True,
            },
        )
        self.assertEqual(plan_res.status_code, 200, plan_res.text)
        plan = plan_res.json()["plan"]
        self.assertEqual(plan["entry"], 364.18)
        self.assertEqual(plan["stop"], 358.32)
        self.assertEqual(plan["target"], 370.04)
        self.assertEqual(plan["risk_per_share"], 5.86)

        # Symbol switch guard — AAPL must not see TSLA plan
        mismatch = self.client.get("/api/plan", params={"symbol": "AAPL"})
        self.assertEqual(mismatch.status_code, 409)
        ok_plan = self.client.get("/api/plan", params={"symbol": "TSLA"})
        self.assertEqual(ok_plan.status_code, 200)

        # 4) Budget
        budget = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "now": NOW_TRIGGERED, "write": True},
        )
        self.assertEqual(budget.status_code, 200, budget.text)
        labeled = budget.json()["budget"]["labeled"]
        self.assertEqual(labeled["shares"], 8)
        self.assertEqual(labeled["planned_risk_usd"], 46.88)

        # 5) Risk
        risk = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "now": NOW_TRIGGERED, "no_write": True},
        )
        self.assertEqual(risk.status_code, 200, risk.text)
        summary = risk.json()["risk"]["summary"]
        self.assertTrue(summary["all_pass"])
        self.assertEqual(summary["verdicts"][0]["verdict"], "PASS")
        self.assertTrue(risk.json()["paper"])
        self.assertFalse((self.root / "trader" / "state" / "broker.json").exists())

        # 6) Chart overlays from workspace artifacts
        chart = self.client.get(
            "/api/charts/TSLA",
            params={
                "offline": str(ENTRY),
                "interval": "5m",
                "include_overlays": "true",
            },
        )
        self.assertEqual(chart.status_code, 200, chart.text)
        body = chart.json()
        self.assertEqual(body["symbol"], "TSLA")
        levels = {lv["id"]: lv for lv in body["overlays"]["levels"]}
        self.assertAlmostEqual(levels["entry"]["price"], 364.18)
        self.assertAlmostEqual(levels["stop"]["price"], 358.32)
        self.assertAlmostEqual(levels["target"]["price"], 370.04)

        # 7) Time Machine — 10000 replays, seed 19
        tm_res = self.client.post(
            "/api/timemachine/run",
            json={
                "symbol": "TSLA",
                "offline": str(TM_FIX),
                "now": NOW_TM,
                "replays": REPLAYS,
                "seed": SEED,
                "write": True,
                "use_workspace_plan": True,
            },
        )
        self.assertEqual(tm_res.status_code, 200, tm_res.text)
        tm_job = _wait_job(self.client, tm_res.json()["job_id"], timeout=300)
        self.assertEqual(tm_job["status"], "completed", tm_job)

        latest = self.client.get("/api/timemachine/latest", params={"symbol": "TSLA"})
        self.assertEqual(latest.status_code, 200, latest.text)
        tm = latest.json()["timemachine"]
        mc = tm["mc"]
        hist = tm["history"]

        self.assertEqual(mc["seed"], SEED)
        self.assertEqual(mc["replays"], REPLAYS)
        # Engine rounds to 4dp odds / 3dp avg_R. UI shows 29.2% / 24.2% / 46.6%.
        self.assertEqual(mc["p_target"], 0.2917)
        self.assertEqual(mc["p_stop"], 0.242)
        self.assertEqual(mc["p_neither"], 0.4663)
        self.assertEqual(mc["avg_R"], 0.045)

        self.assertEqual(hist["sessions"], 59)
        self.assertEqual(hist["triggered"], 33)
        self.assertEqual(hist["target"], 13)
        self.assertEqual(hist["stop"], 15)
        # Upstream history JSON uses outcome key "close" for neither-hit-flat-by.
        self.assertEqual(hist["close"], 5)
        self.assertEqual(hist["avg_R"], -0.07)

        # Stale symbol must 409
        stale = self.client.get("/api/timemachine/latest", params={"symbol": "AAPL"})
        self.assertEqual(stale.status_code, 409)

        # Missing plan for another root — no broker auto action
        self.assertFalse((self.root / "trader" / "state" / "broker.json").exists())


class Phase34IntegrityTests(unittest.TestCase):
    def test_engine_pin_unchanged(self):
        root = REPO / "engine" / "day-trader-skill"
        h = hashlib.sha256()
        n = 0
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if rel.startswith(".git"):
                continue
            # Python bytecode caches appear whenever the engine tests run; not engine content.
            if "__pycache__" in rel.split("/") or rel.endswith(".pyc"):
                continue
            data = p.read_bytes()
            h.update(rel.encode())
            h.update(b"\0")
            h.update(str(len(data)).encode())
            h.update(b"\0")
            h.update(hashlib.sha256(data).digest())
            n += 1
        expected = None
        for line in (REPO / "ENGINE_SHA.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("content_tree_sha256="):
                expected = line.split("=", 1)[1].strip()
        self.assertEqual(n, 85)
        self.assertEqual(h.hexdigest(), expected)


if __name__ == "__main__":
    unittest.main()
