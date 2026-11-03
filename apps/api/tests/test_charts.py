"""Phase 3.1: read-only chart API — offline fixture + validation."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
ENTRY_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-entry" / "TSLA-2026-10-19-5m.json"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-charts-")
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


class ChartApiTests(unittest.TestCase):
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

    def test_offline_tsla_candles_ordered(self):
        res = self.client.get(
            "/api/charts/TSLA",
            params={
                "interval": "5m",
                "offline": str(ENTRY_FIX),
                "include_incomplete": "true",
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["symbol"], "TSLA")
        self.assertEqual(body["source"], "offline")
        self.assertEqual(body["interval"], "5m")
        candles = body["candles"]
        self.assertGreater(len(candles), 5)
        times = [c["time"] for c in candles]
        self.assertEqual(times, sorted(times))
        for c in candles:
            self.assertIn("open", c)
            self.assertIn("high", c)
            self.assertIn("low", c)
            self.assertIn("close", c)
            self.assertIn("volume", c)
            self.assertGreaterEqual(c["high"], c["low"])
            self.assertGreaterEqual(c["high"], c["open"])
            self.assertGreaterEqual(c["high"], c["close"])
            self.assertLessEqual(c["low"], c["open"])
            self.assertLessEqual(c["low"], c["close"])
        # No fabricated absolute path leakage requirement — offline label relative or basename
        self.assertNotIn("/Users/", str(body.get("offline") or ""))

    def test_invalid_interval_and_symbol(self):
        bad_i = self.client.get("/api/charts/TSLA", params={"interval": "3m"})
        self.assertEqual(bad_i.status_code, 400)
        bad_s = self.client.get("/api/charts/NOT A TICKER!!")
        self.assertEqual(bad_s.status_code, 400)

    def test_offline_boolean_flag_rejected_clearly(self):
        """Phase 5.5: offline=1 must not become 'no offline chart file 1'."""
        for flag in ("1", "true", "yes"):
            res = self.client.get("/api/charts/TSLA", params={"offline": flag})
            self.assertEqual(res.status_code, 400, flag)
            body = res.json()
            msg = str(
                (body.get("error") or {}).get("message")
                or body.get("detail")
                or body
            )
            self.assertIn("fixture", msg.lower())
            self.assertNotIn("/Users/", msg)
            self.assertNotRegex(msg, r"no offline chart file 1")

    def test_bad_range_for_interval(self):
        res = self.client.get("/api/charts/TSLA", params={"interval": "1m", "range": "60d"})
        self.assertEqual(res.status_code, 400)

    def test_overlays_from_workspace_artifacts(self):
        # Plant entry + plan matching TSLA
        entry = {
            "symbol": "TSLA",
            "status": "triggered",
            "setup": "orb",
            "reason": "the 10:10 bar closed above the range high",
            "opening_range": {"high": 362.18, "low": 354.47, "minutes": 15},
            "trigger": {"price": 364.18, "time": "10:15 AM", "bar_start": "10:10"},
        }
        plan = {
            "symbol": "TSLA",
            "entry": 364.18,
            "stop": 358.32,
            "target": 370.04,
            "stop_label": "opening-range midpoint",
            "target_label": "1R (one times the risk)",
            "risk_per_share": 5.86,
            "flat_by": "15:55",
        }
        (self.root / "trader" / "entry.json").write_text(json.dumps(entry), encoding="utf-8")
        (self.root / "trader" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

        res = self.client.get(
            "/api/charts/TSLA",
            params={"interval": "5m", "offline": str(ENTRY_FIX), "include_overlays": "true"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        levels = {lv["id"]: lv for lv in res.json()["overlays"]["levels"]}
        self.assertAlmostEqual(levels["or_high"]["price"], 362.18)
        self.assertAlmostEqual(levels["or_low"]["price"], 354.47)
        self.assertAlmostEqual(levels["entry"]["price"], 364.18)
        self.assertEqual(levels["entry"]["kind"], "observed")
        self.assertAlmostEqual(levels["stop"]["price"], 358.32)
        self.assertEqual(levels["stop"]["kind"], "proposed")
        self.assertAlmostEqual(levels["target"]["price"], 370.04)
        self.assertEqual(levels["target"]["kind"], "proposed")

    def test_overlay_symbol_mismatch_omits_levels(self):
        (self.root / "trader" / "entry.json").write_text(
            json.dumps({"symbol": "AAPL", "status": "triggered", "trigger": {"price": 1}}),
            encoding="utf-8",
        )
        res = self.client.get(
            "/api/charts/TSLA",
            params={"interval": "5m", "offline": str(ENTRY_FIX), "include_overlays": "true"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["overlays"]["levels"], [])
        self.assertTrue(any("AAPL" in n for n in res.json()["overlays"]["notes"]))


if __name__ == "__main__":
    unittest.main()
