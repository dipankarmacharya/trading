"""Cross-layer research report consistency (counts, SKIPPED truthfulness)."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ENGINE_DIR = REPO / "engine" / "day-trader-skill"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-report-consistency-")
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
    (trader / "favorites.txt").write_text("NVDA|NVIDIA\nTSLA|Tesla\n", encoding="utf-8")
    (trader / "universe.txt").write_text(
        "TSLA|Tesla\nNVDA|NVIDIA\nAAPL|Apple\nAMZN|Amazon\nBAC|Bank of America\n",
        encoding="utf-8",
    )
    return tmp


class ReportConsistencyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        os.environ["TRADEROS_ROOT"] = str(Path(self._tmp.name))
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        for k in (
            "TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION",
            "TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM",
            "TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING",
        ):
            os.environ.pop(k, None)
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(Path(self._tmp.name))
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self.prod_hist = REPO / "trader" / "state" / "historical_simulation" / "broker.json"
        self._hist_before = (
            self.prod_hist.read_bytes() if self.prod_hist.is_file() else None
        )
        self._engine_hashes = {
            p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in ENGINE_DIR.rglob("*.py")
            if p.is_file() and "test" not in p.parts
        }

    def tearDown(self):
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)
        for p, h in self._engine_hashes.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), h)
        self._tmp.cleanup()

    def test_live_delayed_counts_and_skipped_truth(self):
        from app.agent.research_workflow import (
            apply_summary_voice,
            playbook_market_research_workflow,
            report_count_snapshot,
        )

        report = playbook_market_research_workflow(
            {"mode": "daily", "data_mode": "live_research", "max_candidates": 3}
        )
        apply_summary_voice(
            report,
            message=(
                "Scan the market using the latest available data. Explain when the "
                "data was recorded, which stocks matched the scanner, why they were "
                "selected, which original-tool checks completed, and what is still "
                "missing. Explain everything as if I'm new to trading."
            ),
        )
        snap = report_count_snapshot(report)
        self.assertEqual(report.get("display_counts"), snap)
        self.assertEqual(report.get("data_freshness_label"), "DELAYED")
        # Raw tool hits may exceed eligible unique symbols (e.g. BRK.B).
        self.assertGreaterEqual(snap["raw_scanner_hits"], snap["unique_eligible_symbols"])
        md = report.get("summary_markdown") or ""
        self.assertIn(str(snap["raw_scanner_hits"]), md)
        self.assertIn(str(snap["unique_eligible_symbols"]), md)
        self.assertNotIn("2026-10-19", md)
        self.assertNotIn("Explain BAC", md)
        for sec in report.get("symbols") or []:
            if sec.get("analysis_status") == "SKIPPED":
                self.assertIsNone(sec.get("analysis_session_date"))
                self.assertIsNone(sec.get("analysis_setup"))
                thesis = (sec.get("thesis_plain_english") or "").lower()
                self.assertIn("no", thesis)
                self.assertNotIn("allowed a **separate**", thesis)
                self.assertNotIn("2026-10-19", thesis)
                self.assertEqual(sec.get("setup_relationship"), "CANNOT_VERIFY")
        self.assertEqual(report["counts"]["different_setup_count"], 0)
        self.assertEqual(report["counts"]["tool_chains_completed"], 0)

    def test_http_beginner_latest_scan_consistency(self):
        r = self.client.post(
            "/api/agent/session",
            json={"mode": "offline_fixture", "clock_now": "2026-10-19 10:15"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        sid = r.json()["session"]["session_id"]
        msg = (
            "Scan the market using the latest available data. Explain when the data "
            "was recorded, which stocks matched the scanner, why they were selected, "
            "which original-tool checks completed, and what is still missing. "
            "Explain everything as if I'm new to trading."
        )
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={"message": msg},
        )
        self.assertEqual(r.status_code, 200, r.text)
        turn = r.json()["turn"]
        self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)
        pb = turn.get("playbook_result") or {}
        self.assertEqual(pb.get("playbook"), "market_research_workflow")
        snap = pb.get("display_counts") or pb.get("counts") or {}
        ans = turn.get("answer_markdown") or ""
        raw = snap.get("raw_scanner_hits")
        unique = snap.get("unique_eligible_symbols")
        if raw is not None:
            self.assertIn(str(raw), ans)
        if unique is not None:
            self.assertIn(str(unique), ans)
        self.assertNotIn("2026-10-19", ans)
        self.assertNotIn("Explain BAC", ans)
        selected = [
            str(s.get("symbol")).upper()
            for s in (pb.get("symbols") or [])
            if s.get("symbol")
        ]
        for sym in selected:
            self.assertIn(sym, ans)
        self.assertEqual(pb.get("data_freshness_label"), "DELAYED")

    def test_offline_fixture_still_preserves_different_setup(self):
        from app.agent.research_workflow import playbook_market_research_workflow

        report = playbook_market_research_workflow(
            {
                "mode": "daily",
                "data_mode": "offline_fixture",
                "now": "2026-10-19 10:15",
                "max_candidates": 3,
            }
        )
        by = {s["symbol"]: s for s in report["symbols"]}
        self.assertIn("XOM", by)
        self.assertEqual(by["XOM"]["setup_relationship"], "DIFFERENT_SETUP")
        self.assertIn("DIFFERENT_SETUP", report.get("summary_markdown") or "")


if __name__ == "__main__":
    unittest.main()
