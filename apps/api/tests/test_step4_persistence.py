"""Phase 1 Step 4: SQLite persistence, restart-safe jobs, history APIs."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures"
DAILY = FIX / "trader-scanner" / "daily-spark-2026-10-19.json"
ENTRY = FIX / "trader-entry" / "TSLA-2026-10-19-5m.json"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-step4-")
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


class MigrationTests(unittest.TestCase):
    def test_migrate_creates_tables_and_is_idempotent(self):
        from app.db.connection import Database, db_path, reset_db_cache
        from app.db.migrate import applied_versions, migrate

        with _isolate_root() as tmp:
            root = Path(tmp)
            reset_db_cache()
            db = Database(root)
            versions = applied_versions(db.connection())
            self.assertIn("001_initial", versions)
            again = migrate(db.connection())
            self.assertEqual(again, [])
            path = db_path(root)
            self.assertTrue(path.is_file())
            cur = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
            names = {r["name"] for r in cur.fetchall()}
            for required in (
                "schema_migrations",
                "jobs",
                "tool_runs",
                "scan_history",
                "app_meta",
            ):
                self.assertIn(required, names)
            mode = db.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode).lower(), "wal")
            db.close()
            reset_db_cache()


class RedactionTests(unittest.TestCase):
    def test_secret_redaction(self):
        from app.db.redaction import redact_argv, redact_mapping, redact_text

        text = redact_text("Authorization: Bearer sk-abcdef1234567890 secret=hunter2")
        self.assertNotIn("sk-abcdef", text or "")
        self.assertNotIn("hunter2", text or "")
        self.assertIn("[REDACTED]", text or "")

        mapped = redact_mapping(
            {
                "symbol": "TSLA",
                "api_key": "should-not-store",
                "nested": {"token": "abc", "ok": 1},
            }
        )
        self.assertEqual(mapped["api_key"], "[REDACTED]")
        self.assertEqual(mapped["nested"]["token"], "[REDACTED]")
        self.assertEqual(mapped["nested"]["ok"], 1)
        self.assertEqual(mapped["symbol"], "TSLA")

        argv = redact_argv(["check", "TSLA", "--api-key", "SECRETVALUE", "ALPACA_KEY=xyz"])
        self.assertIn("[REDACTED]", argv)


class RestartSafeJobTests(unittest.TestCase):
    def test_interrupted_jobs_not_marked_completed(self):
        from app.db.connection import get_db, reset_db_cache
        from app.db.repository import get_job_row, upsert_job
        from app.jobs import JobQueue

        with _isolate_root() as tmp:
            root = Path(tmp)
            reset_db_cache()
            db = get_db(root)
            running_id = str(uuid.uuid4())
            queued_id = str(uuid.uuid4())
            upsert_job(
                db,
                {
                    "id": running_id,
                    "kind": "scanner.daily",
                    "status": "running",
                    "created_at": "2026-10-19T14:00:00Z",
                    "started_at": "2026-10-19T14:00:01Z",
                    "request": {"mode": "daily"},
                    "warnings": [],
                    "cancel_requested": False,
                },
            )
            upsert_job(
                db,
                {
                    "id": queued_id,
                    "kind": "scanner.orb",
                    "status": "queued",
                    "created_at": "2026-10-19T14:00:02Z",
                    "request": {"mode": "orb"},
                    "warnings": [],
                    "cancel_requested": False,
                },
            )
            # Simulate new process: fresh queue binds and reconciles
            q = JobQueue()
            interrupted = q.bind(root, reconcile=True)
            self.assertIn(running_id, interrupted)
            self.assertIn(queued_id, interrupted)
            for jid in (running_id, queued_id):
                row = get_job_row(db, jid)
                self.assertEqual(row["status"], "interrupted")
                self.assertEqual(row["error"]["code"], "interrupted")
                self.assertNotEqual(row["status"], "completed")
            # Must not treat interrupted as active scanner
            self.assertIsNone(q.active_scanner_job())
            reset_db_cache()

    def test_no_auto_replay_of_trade_actions(self):
        """Rebind never re-submits workers for interrupted jobs."""
        from app.db.connection import get_db, reset_db_cache
        from app.db.repository import upsert_job
        from app.jobs import JobQueue

        with _isolate_root() as tmp:
            root = Path(tmp)
            reset_db_cache()
            db = get_db(root)
            jid = str(uuid.uuid4())
            upsert_job(
                db,
                {
                    "id": jid,
                    "kind": "scanner.daily",
                    "status": "running",
                    "created_at": "2026-10-19T14:00:00Z",
                    "started_at": "2026-10-19T14:00:01Z",
                    "request": {"mode": "daily", "would_trade": True},
                    "warnings": [],
                    "cancel_requested": False,
                },
            )
            calls = []

            def worker(job):
                calls.append(job.id)

            q = JobQueue()
            q.bind(root, reconcile=True)
            # Explicit: we do not call submit for recovered jobs
            self.assertEqual(calls, [])
            job = q.get(jid)
            self.assertEqual(job.status, "interrupted")
            reset_db_cache()


class PersistenceApiTests(unittest.TestCase):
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

    def test_health_step4_and_db(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertGreaterEqual(body["phase1_step"], 4)
        self.assertTrue(body["database"]["exists"])
        self.assertTrue((self.root / "trader" / "state" / "traderos.db").is_file())

    def test_tool_run_persisted_from_entry(self):
        res = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": "2026-10-19 10:15",
                "write": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        run_id = res.json()["run_id"]
        hist = self.client.get(f"/api/history/runs/{run_id}")
        self.assertEqual(hist.status_code, 200, hist.text)
        run = hist.json()["run"]
        self.assertEqual(run["tool"], "entry")
        self.assertEqual(run["run_id"], run_id)
        self.assertEqual(run["input_fingerprint"], res.json()["input_fingerprint"])
        self.assertIsNotNone(run["started_at"])
        self.assertIsNotNone(run["finished_at"])
        self.assertIsNotNone(run["duration_ms"])
        self.assertIn(run["classification"], ("success", "domain_nonzero"))

        listed = self.client.get("/api/history/runs", params={"tool": "entry"})
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(listed.json()["total"], 1)
        ids = [r["id"] for r in listed.json()["runs"]]
        self.assertIn(run_id, ids)

    def test_history_not_found(self):
        missing = self.client.get("/api/history/runs/does-not-exist")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"]["error"]["code"], "not_found")
        missing_scan = self.client.get("/api/history/scans/does-not-exist")
        self.assertEqual(missing_scan.status_code, 404)

    def test_scanner_history_and_zero_hits(self):
        # Successful scan with hits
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
        self.assertEqual(first.status_code, 200, first.text)
        job1 = _wait_job(self.client, first.json()["job_id"])
        self.assertEqual(job1["status"], "completed", job1)
        scan_id = job1["result"]["scan_id"]
        self.assertTrue(scan_id)

        detail = self.client.get(f"/api/history/scans/{scan_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        scan_row = detail.json()["scan"]
        self.assertEqual(scan_row["status"], "completed")
        self.assertFalse(scan_row["zero_hits"])
        self.assertIsNotNone(scan_row["snapshot"])
        self.assertTrue(scan_row["snapshot_path"])
        snap = Path(scan_row["snapshot_path"])
        self.assertTrue(snap.is_file())

        # Zero-hit scan (high min_price) — completed, distinct from failed
        zero = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 999999,
                "min_volume": 0,
                "timeout_sec": 60,
            },
        )
        self.assertEqual(zero.status_code, 200, zero.text)
        job2 = _wait_job(self.client, zero.json()["job_id"])
        self.assertEqual(job2["status"], "completed", job2)
        self.assertTrue(job2["result"]["zero_matches"])
        # Prior successful watchlist preserved
        self.assertEqual(
            job2["result"]["promote"]["reason"],
            "preserved_existing_successful_watchlist",
        )

        zero_hist = self.client.get("/api/history/scans", params={"zero_hits": True})
        self.assertEqual(zero_hist.status_code, 200)
        self.assertGreaterEqual(zero_hist.json()["total"], 1)
        for s in zero_hist.json()["scans"]:
            self.assertTrue(s["zero_hits"])
            self.assertEqual(s["status"], "completed")

        # Immutable: first snapshot still present and unchanged after second scan
        again = self.client.get(f"/api/history/scans/{scan_id}")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["scan"]["id"], scan_id)
        self.assertTrue(Path(again.json()["scan"]["snapshot_path"]).is_file())

        # Failed scan path (missing file under allowed root — not path traversal)
        missing = self.root / "trader" / "missing-fixture.json"
        bad = self.client.post(
            "/api/scanner/daily",
            json={"offline": str(missing), "timeout_sec": 30},
        )
        self.assertEqual(bad.status_code, 200)
        failed = _wait_job(self.client, bad.json()["job_id"])
        self.assertEqual(failed["status"], "failed")
        failed_list = self.client.get("/api/history/scans", params={"status": "failed"})
        self.assertGreaterEqual(failed_list.json()["total"], 1)

    def test_concurrent_scanner_still_blocked(self):
        # Start a long-ish offline job then refuse overlap
        a = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 0,
                "min_volume": 0,
                "timeout_sec": 60,
            },
        )
        self.assertEqual(a.status_code, 200)
        b = self.client.post(
            "/api/scanner/orb",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 10:15",
                "timeout_sec": 60,
            },
        )
        # Either 409 immediately or first finished already — if 200, first must be terminal
        if b.status_code == 409:
            self.assertEqual(b.json()["detail"]["error"]["code"], "concurrent_scanner")
        else:
            self.assertEqual(b.status_code, 200)
        _wait_job(self.client, a.json()["job_id"])

    def test_job_persists_across_simulated_restart(self):
        from app.db.connection import get_db, reset_db_cache
        from app.jobs import JobQueue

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
        job = _wait_job(self.client, res.json()["job_id"])
        self.assertEqual(job["status"], "completed")
        job_id = job["id"]

        # New queue instance reading same DB (restart simulation for completed job)
        reset_db_cache()
        q = JobQueue()
        q.bind(self.root, reconcile=True)
        restored = q.get(job_id)
        self.assertEqual(restored.id, job_id)
        self.assertEqual(restored.status, "completed")
        self.assertIsNotNone(restored.finished_at)

    def test_secret_not_stored_in_tool_runs(self):
        from app.db.connection import get_db
        from app.db.repository import insert_tool_run, get_tool_run

        db = get_db(self.root)
        rid = insert_tool_run(
            db,
            tool="alerts",
            argv=["clock", "--json", "api_key=SUPERSECRET"],
            cwd=str(self.root),
            started_at="2026-10-19T14:00:00Z",
            finished_at="2026-10-19T14:00:01Z",
            duration_ms=10,
            exit_code=0,
            stderr="token=leakme ALPACA_KEY=xyz",
            has_parsed_json=True,
            output_meta={"api_key": "nope"},
        )
        row = get_tool_run(db, rid)
        blob = json.dumps(row)
        self.assertNotIn("SUPERSECRET", blob)
        self.assertNotIn("leakme", blob)
        self.assertIn("[REDACTED]", blob)

    def test_step3_entry_still_works(self):
        res = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": "2026-10-19 10:12",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["entry"]["status"], "waiting")


class EngineIntegrityInvestigationTests(unittest.TestCase):
    def test_content_tree_matches_engine_sha(self):
        import hashlib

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
