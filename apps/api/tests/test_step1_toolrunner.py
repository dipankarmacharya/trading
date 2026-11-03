"""Phase 1 Step 1 tests: paths, workspace bootstrap, lock, ToolRunner, health."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# Resolve monorepo root (…/TraderOS AI)
REPO = Path(__file__).resolve().parents[3]


def _isolate_root() -> tempfile.TemporaryDirectory:
    """Temp TRADEROS_ROOT with engine symlink + ENGINE_SHA so tools resolve."""
    tmp = tempfile.TemporaryDirectory(prefix="traderos-step1-")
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


class PathsTests(unittest.TestCase):
    def test_all_eleven_scripts_resolve(self):
        from app.paths import TOOL_SCRIPTS, tool_script

        self.assertEqual(len(TOOL_SCRIPTS), 11)
        for name in TOOL_SCRIPTS:
            path = tool_script(name, REPO)
            self.assertTrue(path.is_file(), name)


class WorkspaceTests(unittest.TestCase):
    def test_ensure_workspace_seeds_paper_config(self):
        from app.workspace import ensure_workspace, read_config

        with _isolate_root() as tmp:
            root = Path(tmp)
            status = ensure_workspace(root, force_paper=True, create_config=True)
            self.assertTrue(status.created)
            self.assertTrue(status.config_exists)
            self.assertTrue(status.paper)
            cfg = read_config(root)
            self.assertIs(cfg["paper"], True)
            self.assertEqual(cfg["max_loss_per_trade_usd"], 50)
            # idempotent
            again = ensure_workspace(root, force_paper=True, create_config=True)
            self.assertFalse(again.created)

    def test_force_paper_rewrites_live_flag(self):
        from app.workspace import ensure_workspace, read_config

        with _isolate_root() as tmp:
            root = Path(tmp)
            ensure_workspace(root)
            cfg_path = root / "trader" / "config.json"
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            data["paper"] = False
            cfg_path.write_text(json.dumps(data), encoding="utf-8")
            status = ensure_workspace(root, force_paper=True)
            self.assertTrue(status.paper)
            self.assertIs(read_config(root)["paper"], True)


class LockTests(unittest.TestCase):
    def test_exclusive_lock_blocks_second_holder(self):
        from app.lock import WorkspaceLock, WorkspaceLockError
        from app.workspace import ensure_workspace

        with _isolate_root() as tmp:
            root = Path(tmp)
            ensure_workspace(root)
            a = WorkspaceLock(root)
            a.acquire(timeout_sec=0)
            b = WorkspaceLock(root)
            with self.assertRaises(WorkspaceLockError):
                b.acquire(timeout_sec=0)
            a.release()
            b.acquire(timeout_sec=0)
            b.release()

    def test_lock_context_manager(self):
        from app.lock import WorkspaceLock
        from app.workspace import ensure_workspace

        with _isolate_root() as tmp:
            root = Path(tmp)
            ensure_workspace(root)
            lock = WorkspaceLock(root)
            with lock.hold():
                self.assertTrue(lock.status().held)
            self.assertFalse(lock.status().held)


class ToolRunnerTests(unittest.TestCase):
    def test_smoke_alerts_clock_offline(self):
        from app.tool_runner import ToolRunner
        from app.workspace import ensure_workspace

        with _isolate_root() as tmp:
            root = Path(tmp)
            ensure_workspace(root)
            runner = ToolRunner(root)
            result = runner.run(
                "alerts",
                ["clock", "--json", "--now", "2026-10-19 10:15"],
                timeout_sec=30,
                acquire_lock=False,
                parse_json=True,
            )
            self.assertFalse(result.timed_out)
            self.assertEqual(result.exit_code, 0)  # market open at 10:15 that Monday
            self.assertIsNotNone(result.parsed_json)
            self.assertIn("open", result.parsed_json)

    def test_unknown_tool_raises(self):
        from app.tool_runner import ToolRunner, ToolRunnerError

        runner = ToolRunner(REPO)
        with self.assertRaises(ToolRunnerError):
            runner.run("not-a-tool", [])

    def test_lock_around_run(self):
        from app.lock import WorkspaceLock, WorkspaceLockError
        from app.tool_runner import ToolRunner
        from app.workspace import ensure_workspace

        with _isolate_root() as tmp:
            root = Path(tmp)
            ensure_workspace(root)
            runner = ToolRunner(root)
            held = threading.Event()
            done = threading.Event()

            def hold():
                lock = WorkspaceLock(root)
                lock.acquire(timeout_sec=0)
                held.set()
                done.wait(5)
                lock.release()

            t = threading.Thread(target=hold)
            t.start()
            self.assertTrue(held.wait(2))
            with self.assertRaises(WorkspaceLockError):
                runner.run(
                    "alerts",
                    ["clock", "--json", "--now", "2026-10-19 12:00"],
                    acquire_lock=True,
                    lock_timeout_sec=0,
                    timeout_sec=15,
                    parse_json=True,
                )
            done.set()
            t.join(2)


class ApiStep1Tests(unittest.TestCase):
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

    def test_health_reports_step1(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["ok"])
        self.assertGreaterEqual(body["phase1_step"], 1)  # later steps bump the health marker
        self.assertEqual(len(body["skills_found"]), 11)
        self.assertTrue(body["workspace"]["paper"])

    def test_workspace_init(self):
        res = self.client.post("/api/workspace/init")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["workspace"]["config_exists"])
        self.assertTrue((self.root / "trader" / "config.json").is_file())

    def test_tools_list_and_smoke(self):
        res = self.client.get("/api/tools")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["tools"]), 11)

        smoke = self.client.post("/api/tools/smoke")
        self.assertEqual(smoke.status_code, 200)
        payload = smoke.json()
        self.assertEqual(payload["result"]["exit_code"], 0)
        self.assertIsNotNone(payload["result"]["parsed_json"])


if __name__ == "__main__":
    unittest.main()
