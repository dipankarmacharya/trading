"""Phase 1 Step 2: scanner API, jobs, watchlist promotion (offline fixtures)."""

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
FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-scanner"
DAILY = FIX / "daily-spark-2026-10-19.json"
WALL = FIX / "wall5m-2026-10-19.json.gz"
SYMDIR = FIX / "symdir"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-step2-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(
        REPO / "engine" / "day-trader-skill",
        root / "engine" / "day-trader-skill",
        target_is_directory=True,
    )
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    (root / "trader").mkdir()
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


class ScannerServiceUnitTests(unittest.TestCase):
    def test_argv_contracts(self):
        from app.scanner import build_scanner_argv

        daily = build_scanner_argv(
            "daily",
            {"symbols": "TSLA,NVDA", "limit": 10, "offline": str(DAILY), "now": "2026-10-19 09:00"},
        )
        self.assertEqual(daily[0], "daily")
        self.assertIn("--json", daily)
        self.assertIn("--no-write", daily)
        self.assertIn("--symbols", daily)
        self.assertIn("--limit", daily)

        orb = build_scanner_argv(
            "orb",
            {"offline": str(WALL), "now": "2026-10-19 10:15", "at": "10:15", "max_confirm": 50, "min_price": 0},
        )
        self.assertIn("--max-confirm", orb)
        self.assertIn("--at", orb)

    def test_promote_preserves_successful_watchlist(self):
        from app.scanner import promote_watchlist

        with _isolate_root() as tmp:
            root = Path(tmp)
            path = root / "trader" / "watchlist.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "mode": "daily",
                        "hits": [{"symbol": "TSLA", "setups": ["breakout_20d"]}],
                        "universe": 1,
                        "scanned": 1,
                        "failed": 0,
                    }
                ),
                encoding="utf-8",
            )
            empty = {
                "mode": "daily",
                "hits": [],
                "universe": 19,
                "scanned": 0,
                "failed": 0,
            }
            info = promote_watchlist(root, empty, api_no_write=False)
            self.assertFalse(info["written"])
            self.assertEqual(info["reason"], "preserved_existing_successful_watchlist")
            kept = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(kept["hits"][0]["symbol"], "TSLA")


class ScannerApiTests(unittest.TestCase):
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
        self.main = main_mod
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

    def test_universe_offline_success(self):
        res = self.client.post(
            "/api/scanner/universe",
            json={"offline": str(SYMDIR), "timeout_sec": 60},
        )
        self.assertEqual(res.status_code, 200, res.text)
        job_id = res.json()["job_id"]
        job = _wait_job(self.client, job_id)
        self.assertEqual(job["status"], "completed", job)
        self.assertGreater(job["result"]["scan"]["count"], 0)
        self.assertTrue((self.root / "trader" / "universe.txt").is_file())
        self.assertIsNotNone(job["duration_ms"])
        self.assertIsNotNone(job["started_at"])
        self.assertIsNotNone(job["finished_at"])

    def test_daily_success_and_watchlist_schema(self):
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
        scan = job["result"]["scan"]
        self.assertEqual(scan["mode"], "daily")
        self.assertIn("universe", scan)
        self.assertIn("scanned", scan)
        self.assertIn("failed", scan)
        self.assertIn("as_of", scan)
        self.assertIn("hits", scan)
        self.assertGreater(len(scan["hits"]), 0)
        self.assertTrue(job["result"]["promote"]["written"])

        wl = self.client.get("/api/watchlist")
        self.assertEqual(wl.status_code, 200, wl.text)
        body = wl.json()
        self.assertEqual(body["watchlist"]["mode"], "daily")
        self.assertIsInstance(body["watchlist"]["hits"], list)
        self.assertGreater(body["data_used"]["hit_count"], 0)

    def test_daily_zero_matches_does_not_clobber_success(self):
        # First: successful scan with hits
        first = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 0,
                "min_volume": 0,
                "timeout_sec": 60,
            },
        )
        job1 = _wait_job(self.client, first.json()["job_id"])
        self.assertEqual(job1["status"], "completed")
        hits_before = len(job1["result"]["scan"]["hits"])
        self.assertGreater(hits_before, 0)

        # Second: liquidity floor excludes everything
        second = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 99999,
                "timeout_sec": 60,
            },
        )
        job2 = _wait_job(self.client, second.json()["job_id"])
        self.assertEqual(job2["status"], "completed", job2)
        self.assertTrue(job2["result"]["zero_matches"])
        self.assertFalse(job2["result"]["promote"]["written"])
        self.assertEqual(
            job2["result"]["promote"]["reason"],
            "preserved_existing_successful_watchlist",
        )

        wl = self.client.get("/api/watchlist").json()["watchlist"]
        self.assertEqual(len(wl["hits"]), hits_before)

    def test_orb_offline_success(self):
        res = self.client.post(
            "/api/scanner/orb",
            json={
                "offline": str(WALL),
                "now": "2026-10-19 10:15",
                "min_price": 0,
                "min_volume": 0,
                "max_confirm": 95,
                "timeout_sec": 120,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        job = _wait_job(self.client, res.json()["job_id"], timeout=120)
        self.assertEqual(job["status"], "completed", job)
        scan = job["result"]["scan"]
        self.assertEqual(scan["mode"], "orb")
        self.assertIn("unconfirmed", scan)
        self.assertGreater(len(scan["hits"]), 0)
        # TSLA should be among hits in the reel fixture at 10:15
        symbols = {h["symbol"] for h in scan["hits"]}
        self.assertIn("TSLA", symbols)

    def test_failed_offline_path(self):
        res = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(self.root / "missing-fixture.json"),
                "now": "2026-10-19 09:00",
                "timeout_sec": 30,
            },
        )
        job = _wait_job(self.client, res.json()["job_id"])
        self.assertEqual(job["status"], "failed", job)
        self.assertIsNotNone(job["error"])
        self.assertIn(job["error"]["code"], {"scan_failed", "invalid_json", "data_connectivity"})

    def test_duplicate_scanner_jobs_rejected(self):
        import threading

        from app.jobs import JOB_QUEUE

        release = threading.Event()

        def blocker(job):
            release.wait(10)
            JOB_QUEUE.mark_finished(job.id, status="completed", result={"blocked": True})

        planted = JOB_QUEUE.submit("scanner.orb", {"planted": True}, blocker)
        self.assertIn(planted.status, {"queued", "running"})

        second = self.client.post(
            "/api/scanner/daily",
            json={"offline": str(DAILY), "now": "2026-10-19 09:00", "timeout_sec": 30},
        )
        self.assertEqual(second.status_code, 409, second.text)
        detail = second.json()["detail"]
        self.assertEqual(detail["error"]["code"], "concurrent_scanner")
        self.assertEqual(detail["error"]["details"]["active_job_id"], planted.id)
        release.set()
        _wait_job(self.client, planted.id, timeout=5)

    def test_watchlist_missing_and_invalid_json(self):
        missing = self.client.get("/api/watchlist")
        self.assertEqual(missing.status_code, 404)

        bad = self.root / "trader" / "watchlist.json"
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text("{not-json", encoding="utf-8")
        inv = self.client.get("/api/watchlist")
        self.assertEqual(inv.status_code, 422)
        self.assertEqual(inv.json()["detail"]["error"]["code"], "invalid_json")

    def test_health_step2(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(res.json()["phase1_step"], 2)


if __name__ == "__main__":
    unittest.main()
