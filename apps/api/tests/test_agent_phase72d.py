"""Phase 7.2D — scanner/analysis thesis separation + unique-ticker selection."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent72d-")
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
        "TSLA|Tesla\nNVDA|NVIDIA\nAAPL|Apple\n", encoding="utf-8"
    )
    return tmp


class AgentPhase72DTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self.prod_hist = REPO / "trader" / "state" / "historical_simulation" / "broker.json"
        self._hist_before = (
            self.prod_hist.read_bytes() if self.prod_hist.is_file() else None
        )

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        from app.settings import reset_settings_cache
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        JOB_QUEUE.clear()
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        reset_db_cache()
        reset_settings_cache()
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)
        self._tmp.cleanup()

    def test_dedupe_multiple_hits_same_ticker(self):
        from app.agent.research_workflow import select_candidates

        hits = [
            {"symbol": "AAA", "setups": ["breakout_20d"]},
            {"symbol": "aaa", "setups": ["oversold"]},  # case variant
            {"symbol": "BBB", "setups": ["reclaim_ma20"]},
            {"symbol": "CCC", "setups": ["breakout_20d"]},
            {"symbol": "DDD", "setups": ["breakout_20d"]},
        ]
        out = select_candidates(hits, scan_mode="daily", max_candidates=3)
        self.assertEqual(out["selected_unique_symbols"], ["AAA", "BBB", "CCC"])
        self.assertEqual(out["duplicate_hit_count"], 1)
        self.assertEqual(out["unique_eligible_symbols"], 4)
        aaa = out["selected"][0]
        self.assertEqual(len(aaa["scan_hits"]), 2)
        self.assertEqual(sorted(aaa["scanner_setups"]), ["breakout_20d", "oversold"])
        self.assertNotIn("DDD", out["selected_unique_symbols"])

    def test_first_seen_stable_and_max_three_unique(self):
        from app.agent.research_workflow import select_candidates

        hits = [{"symbol": s, "setups": ["x"]} for s in list("ABCDEF")]
        out = select_candidates(hits, scan_mode="daily", max_candidates=99)
        self.assertEqual(out["max_symbols"], 3)
        self.assertEqual(out["selected_unique_symbols"], ["A", "B", "C"])

    def test_user_symbols_deduped(self):
        from app.agent.research_workflow import select_candidates

        out = select_candidates(
            [{"symbol": "TSLA"}],
            scan_mode="daily",
            max_candidates=3,
            user_symbols=["tsla", "TSLA", "NVDA", "nvda", "AAPL", "MSFT"],
        )
        self.assertEqual(out["selected_unique_symbols"], ["TSLA", "NVDA", "AAPL"])

    def test_setup_relationship_same(self):
        from app.agent.research_workflow import classify_setup_relationship, SETUP_SAME

        rel = classify_setup_relationship(
            scanner_setups=["orb"],
            analysis_setup="orb",
            scanner_session_date="2026-10-19",
            analysis_session_date="2026-10-19 10:15",
        )
        self.assertEqual(rel["setup_relationship"], SETUP_SAME)

    def test_setup_relationship_different(self):
        from app.agent.research_workflow import (
            classify_setup_relationship,
            SETUP_DIFFERENT,
        )

        rel = classify_setup_relationship(
            scanner_setups=["breakout_20d"],
            analysis_setup="orb",
            scanner_session_date="2026-10-16",
            analysis_session_date="2026-10-19",
        )
        self.assertEqual(rel["setup_relationship"], SETUP_DIFFERENT)

    def test_setup_relationship_cannot_verify(self):
        from app.agent.research_workflow import (
            classify_setup_relationship,
            SETUP_CANNOT_VERIFY,
        )

        rel = classify_setup_relationship(
            scanner_setups=[],
            analysis_setup="orb",
            scanner_session_date=None,
            analysis_session_date="2026-10-19",
        )
        self.assertEqual(rel["setup_relationship"], SETUP_CANNOT_VERIFY)

    def test_xom_fixture_different_setup_honest_labels(self):
        from app.agent.research_workflow import (
            playbook_market_research_workflow,
            STATUS_ANALYSIS_TOOLS_COMPLETED,
            SETUP_DIFFERENT,
        )

        report = playbook_market_research_workflow(
            {
                "mode": "daily",
                "data_mode": "offline_fixture",
                "now": "2026-10-19 10:15",
                "max_candidates": 3,
                "min_price": 0,
                "min_volume": 0,
            }
        )
        self.assertEqual(
            [x["symbol"] for x in report["selection"]["selected"]],
            ["BAC", "XOM", "JPM"],
        )
        by = {s["symbol"]: s for s in report["symbols"]}
        xom = by["XOM"]
        self.assertEqual(xom["scanner_setup"], "breakout_20d")
        self.assertIn("2026-10-16", str(xom["scanner_session_date"]))
        self.assertEqual(xom["analysis_setup"], "orb")
        self.assertEqual(xom["analysis_session_date"], "2026-10-19")
        self.assertEqual(xom["setup_relationship"], SETUP_DIFFERENT)
        self.assertFalse(xom["scanner_thesis_confirmed"])
        self.assertEqual(xom["verification_status"], STATUS_ANALYSIS_TOOLS_COMPLETED)
        self.assertIn("ORB tool analysis completed", xom.get("completion_label") or "")
        self.assertNotIn("Scanner breakout confirmed", xom.get("completion_label") or "")
        thesis = (xom.get("thesis_plain_english") or "").lower()
        self.assertIn("breakout", thesis)
        self.assertIn("not", thesis)
        self.assertIn("orb", thesis)
        self.assertIn("by itself, confirm", thesis)
        self.assertIn("not", thesis)
        # Summary must not claim scanner breakout confirmed
        summary = report.get("summary_markdown") or ""
        self.assertNotRegex(summary, r"(?i)scanner breakout confirmed")
        self.assertIn("DIFFERENT_SETUP", summary)
        self.assertEqual(report["counts"]["scanner_theses_confirmed"], 0)
        self.assertGreaterEqual(report["counts"]["different_setup_count"], 1)
        # BAC/JPM waiting
        self.assertEqual(by["BAC"]["entry"]["status"], "waiting")
        self.assertEqual(by["JPM"]["entry"]["status"], "waiting")
        self.assertEqual(report["overall_status"], "PARTIAL")
        self.assertNotEqual(report["verification_status"], "VERIFIED_TOOLS")

    def test_no_duplicate_stock_analysis_invocation(self):
        from app.agent.research_workflow import playbook_market_research_workflow
        from unittest import mock
        from app.agent import research_workflow as rw

        calls: list[str] = []
        real_analyze = rw._analyze_symbol_isolated

        def spy_analyze(**kwargs):
            calls.append(str(kwargs.get("symbol")))
            return real_analyze(**kwargs)

        with mock.patch.object(rw, "_analyze_symbol_isolated", side_effect=spy_analyze):
            report = playbook_market_research_workflow(
                {
                    "mode": "daily",
                    "data_mode": "offline_fixture",
                    "now": "2026-10-19 10:15",
                    "symbols": ["XOM", "xom", "XOM"],
                    "max_candidates": 3,
                }
            )
        self.assertEqual(calls, ["XOM"])
        self.assertEqual([s["symbol"] for s in report["symbols"]], ["XOM"])

    def test_misleading_llm_summary_rejected(self):
        from app.agent.verifier import verify_answer
        from app.agent.research_workflow import SETUP_DIFFERENT

        pb = {
            "playbook": "market_research_workflow",
            "overall_status": "PARTIAL",
            "verification_status": "PARTIAL",
            "summary_markdown": "Backend honest summary — DIFFERENT_SETUP.",
            "symbols": [
                {
                    "symbol": "XOM",
                    "setup_relationship": SETUP_DIFFERENT,
                    "scanner_setup": "breakout_20d",
                    "analysis_setup": "orb",
                    "scanner_thesis_confirmed": False,
                }
            ],
        }
        bad = (
            "XOM scanner breakout confirmed and validated. "
            "The ORB result proves the original breakout_20d is still valid. BUY NOW."
        )
        vr = verify_answer(
            draft_markdown=bad,
            evidence_bag=[],
            calculated_values={},
            bound_symbol=None,
            expected_symbol=None,
            playbook_result=pb,
            mode="offline_fixture",
            request_kind="market_research_workflow",
            force_status="PARTIAL",
            force_unverified=True,
        )
        self.assertFalse(vr.verified)
        self.assertNotIn("BUY NOW", vr.safe_answer_markdown or "")
        self.assertTrue(
            any("scanner thesis" in w.lower() for w in vr.warnings)
            or "DIFFERENT_SETUP" in (vr.safe_answer_markdown or "")
        )

    def test_api_workflow_exposes_thesis_fields(self):
        r = self.client.post(
            "/api/agent/session",
            json={"mode": "offline_fixture", "clock_now": "2026-10-19 10:15"},
        )
        self.assertEqual(r.status_code, 200)
        sid = r.json()["session"]["session_id"]
        r2 = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={
                "message": (
                    "Scan the market and analyze up to three stocks matching "
                    "supported breakout setups, including entry and risk."
                )
            },
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        turn = r2.json()["turn"]
        self.assertEqual(turn["provider"], "deterministic")
        self.assertFalse(turn["verified"])
        pb = turn["playbook_result"] or {}
        xom = next(s for s in pb["symbols"] if s["symbol"] == "XOM")
        self.assertEqual(xom["setup_relationship"], "DIFFERENT_SETUP")
        self.assertFalse(xom["scanner_thesis_confirmed"])
        md = turn["answer_markdown"] or ""
        self.assertNotRegex(md, r"(?i)scanner breakout confirmed")

    def test_concurrent_unique_workflows(self):
        from app.agent.research_workflow import playbook_market_research_workflow

        results = {}
        errors = []

        def worker(key, symbols):
            try:
                results[key] = playbook_market_research_workflow(
                    {
                        "mode": "daily",
                        "data_mode": "offline_fixture",
                        "now": "2026-10-19 10:15",
                        "symbols": symbols,
                        "max_candidates": 1,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                errors.append((key, str(exc)))

        t1 = threading.Thread(target=worker, args=("a", ["TSLA"]))
        t2 = threading.Thread(target=worker, args=("b", ["xom", "XOM"]))
        t1.start()
        t2.start()
        t1.join(120)
        t2.join(120)
        self.assertEqual(errors, [])
        self.assertEqual([s["symbol"] for s in results["b"]["symbols"]], ["XOM"])
        self.assertNotIn(
            364.18,
            list((results["b"]["symbols"][0].get("calculated_values") or {}).values()),
        )


if __name__ == "__main__":
    unittest.main()
