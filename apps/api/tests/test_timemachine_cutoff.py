"""Phase 3.4.1 — Time Machine cutoff mapping (plan flat_by vs engine 16:00)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.timemachine_api import (
    ENGINE_DEFAULT_UNTIL,
    EXIT_DEFAULT_FLAT_BY,
    build_timemachine_argv,
    resolve_timemachine_cutoff,
)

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
    "target": 370.04,
    "target_r": 1.0,
    "risk_per_share": 5.86,
    "flat_by": "15:55",
}


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-cutoff-")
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


class CutoffResolverUnitTests(unittest.TestCase):
    def test_explicit_overrides_plan(self):
        c = resolve_timemachine_cutoff(requested_until="16:00", plan_flat_by="15:55")
        self.assertEqual(c["source"], "explicit")
        self.assertEqual(c["effective_until"], "16:00")
        self.assertTrue(c["argv_passes_until"])
        self.assertEqual(c["plan_flat_by"], "15:55")
        self.assertEqual(c["engine_default"], ENGINE_DEFAULT_UNTIL)
        self.assertEqual(c["exit_default_flat_by"], EXIT_DEFAULT_FLAT_BY)

    def test_plan_flat_by_maps_to_until(self):
        c = resolve_timemachine_cutoff(requested_until=None, plan_flat_by="15:55")
        self.assertEqual(c["source"], "plan_flat_by")
        self.assertEqual(c["effective_until"], "15:55")
        self.assertTrue(c["argv_passes_until"])

    def test_engine_default_when_nothing_set(self):
        c = resolve_timemachine_cutoff(requested_until=None, plan_flat_by=None)
        self.assertEqual(c["source"], "engine_default")
        self.assertEqual(c["effective_until"], "16:00")
        self.assertFalse(c["argv_passes_until"])

    def test_argv_includes_until_only_when_set(self):
        with_until = build_timemachine_argv(
            {
                "plan": "trader/plan.json",
                "replays": 100,
                "seed": 19,
                "window": 2,
                "until": "15:55",
                "write": False,
            }
        )
        self.assertIn("--until", with_until)
        self.assertEqual(with_until[with_until.index("--until") + 1], "15:55")

        without = build_timemachine_argv(
            {
                "plan": "trader/plan.json",
                "replays": 100,
                "seed": 19,
                "window": 2,
                "write": False,
            }
        )
        self.assertNotIn("--until", without)


class CutoffApiMappingTests(unittest.TestCase):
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
        """Join/cancel jobs and close DB before deleting the temp workspace.

        Intermittent OSError [Errno 66] Directory not empty was caused by
        TemporaryDirectory.cleanup() racing residual job/DB file handles —
        not concealed: we shut down the queue, close connections, then retry
        rmtree only for Errno 66, re-raising if the tree still cannot be removed.
        """
        import shutil
        import time
        import importlib

        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        import app.main as main_mod

        try:
            JOB_QUEUE.shutdown(wait_sec=1.0)
        except Exception:  # noqa: BLE001 — best-effort drain before delete
            pass
        JOB_QUEUE.clear()
        reset_db_cache()
        os.environ.pop("TRADEROS_ROOT", None)
        path = self._tmp.name
        # Prevent TemporaryDirectory __del__ from racing a second cleanup
        self._tmp._finalizer.detach()  # type: ignore[attr-defined]
        last_err: Exception | None = None
        for attempt in range(8):
            try:
                shutil.rmtree(path)
                last_err = None
                break
            except OSError as exc:
                last_err = exc
                # macOS: directory not empty while a handle is releasing
                if getattr(exc, "errno", None) != 66:
                    raise
                time.sleep(0.025 * (attempt + 1))
        if last_err is not None:
            raise last_err
        importlib.reload(main_mod)

    def test_workspace_plan_maps_flat_by_into_argv(self):
        res = self.client.post(
            "/api/timemachine/run",
            json={
                "offline": str(TM_FIX),
                "now": "2026-10-19 10:50",
                "replays": 200,
                "seed": 19,
                "write": False,
                "use_workspace_plan": True,
                # intentionally omit until — must come from plan.flat_by
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        cutoff = body["data_used"]["cutoff"]
        self.assertEqual(cutoff["source"], "plan_flat_by")
        self.assertEqual(cutoff["plan_flat_by"], "15:55")
        self.assertEqual(cutoff["effective_until"], "15:55")
        self.assertTrue(cutoff["argv_passes_until"])
        argv = body["data_used"]["argv"]
        self.assertIn("--until", argv)
        self.assertEqual(argv[argv.index("--until") + 1], "15:55")

    def test_explicit_until_overrides_plan_flat_by(self):
        res = self.client.post(
            "/api/timemachine/run",
            json={
                "offline": str(TM_FIX),
                "now": "2026-10-19 10:50",
                "replays": 200,
                "seed": 19,
                "until": "16:00",
                "write": False,
                "use_workspace_plan": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        cutoff = res.json()["data_used"]["cutoff"]
        self.assertEqual(cutoff["source"], "explicit")
        self.assertEqual(cutoff["requested_until"], "16:00")
        self.assertEqual(cutoff["plan_flat_by"], "15:55")
        self.assertEqual(cutoff["effective_until"], "16:00")
        argv = res.json()["data_used"]["argv"]
        self.assertEqual(argv[argv.index("--until") + 1], "16:00")


if __name__ == "__main__":
    unittest.main()
