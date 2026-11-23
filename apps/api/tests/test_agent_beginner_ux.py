"""Beginner UX — concise/beginner market-research narration (deterministic, no OpenAI)."""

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
    tmp = tempfile.TemporaryDirectory(prefix="traderos-beginner-ux-")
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
        "TSLA|Tesla\nNVDA|NVIDIA\nBAC|Bank of America\nJPM|JPMorgan\nXOM|Exxon\n",
        encoding="utf-8",
    )
    return tmp


class BeginnerUxTests(unittest.TestCase):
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

    def _session(self) -> str:
        r = self.client.post(
            "/api/agent/session",
            json={"mode": "offline_fixture", "clock_now": "2026-10-19 10:15"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session"]["session_id"]

    def test_beginner_scan_voice_and_no_raw_headings(self):
        sid = self._session()
        msg = (
            "Scan the market using the available data. Explain which stocks deserve "
            "further research, why they were selected, what risks the original trading "
            "tools identify, and what information is still missing. Explain everything "
            "as if I'm new to trading."
        )
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={"message": msg},
        )
        self.assertEqual(r.status_code, 200, r.text)
        turn = r.json()["turn"]
        self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)
        ans = turn.get("answer_markdown") or ""
        self.assertNotIn("####", ans)
        self.assertNotIn("fingerprint", ans.lower())
        self.assertIn("Bottom line", ans)
        pb = turn.get("playbook_result") or {}
        # May be composite wrapping workflow — find nested report if needed
        if pb.get("playbook") != "market_research_workflow":
            # Composite path: look for workflow in composite results via answer
            self.assertTrue(
                "HISTORICAL" in ans
                or "historical" in ans.lower()
                or "classroom" in ans.lower()
            )
        else:
            self.assertEqual(pb.get("summary_voice"), "beginner")
            self.assertEqual(pb.get("data_freshness_label"), "HISTORICAL")
            tech = pb.get("summary_markdown_technical") or ""
            self.assertTrue(len(tech) > 40)
        # Unranked disclaimer somewhere in answer or report
        self.assertTrue(
            "not a ranked" in ans.lower()
            or "not** a ranked" in ans.lower()
            or "homework examples" in ans.lower()
            or "scanner order" in ans.lower()
        )

    def test_concise_non_beginner_scan(self):
        sid = self._session()
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={"message": "Run a market research workflow scan and analyze up to 3."},
        )
        self.assertEqual(r.status_code, 200, r.text)
        turn = r.json()["turn"]
        ans = turn.get("answer_markdown") or ""
        self.assertNotIn("####", ans)
        self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)
        self.assertNotIn("Bottom line", ans)  # beginner-only phrasing
        self.assertIn("Research summary", ans)
        self.assertIn("Overall workflow status", ans)
        self.assertNotIn("fingerprint", ans.lower())
        pb = turn.get("playbook_result") or {}
        self.assertEqual(pb.get("data_freshness_label"), "HISTORICAL")
        self.assertEqual(pb.get("summary_voice"), "concise")
        by = {s["symbol"]: s for s in (pb.get("symbols") or [])}
        self.assertEqual(set(by), {"BAC", "XOM", "JPM"})
        self.assertEqual(by["XOM"]["setup_relationship"], "DIFFERENT_SETUP")
        self.assertFalse(by["XOM"]["scanner_thesis_confirmed"])
        self.assertIn("DIFFERENT_SETUP", ans)
        # Unranked scanner-order selection — not a score ranking
        self.assertTrue(
            "not** a priority ranking" in ans
            or "not a priority ranking" in ans.lower()
            or "not a ranked" in ans.lower()
        )

    def test_bac_xom_jpm_fixture_dates_preserved(self):
        from app.agent.research_workflow import (
            data_freshness_label,
            playbook_market_research_workflow,
        )

        report = playbook_market_research_workflow(
            {
                "mode": "daily",
                "data_mode": "offline_fixture",
                "now": "2026-10-19 10:15",
                "max_candidates": 3,
            }
        )
        self.assertEqual(data_freshness_label(report), "HISTORICAL")
        self.assertEqual(report["scan"]["data_as_of"], "2026-10-16 close")
        self.assertEqual(report["scan"]["source"], "daily_spark_fixture")
        self.assertEqual(report["counts"]["scanner_theses_confirmed"], 0)
        by = {s["symbol"]: s for s in report["symbols"]}
        self.assertEqual(by["BAC"]["scanner_session_date"], "2026-10-16")
        self.assertEqual(by["XOM"]["scanner_setup"], "breakout_20d")
        self.assertEqual(by["XOM"]["analysis_setup"], "orb")
        self.assertEqual(by["XOM"]["analysis_session_date"], "2026-10-19")
        self.assertEqual(by["JPM"]["analysis_status"], "PARTIAL")
        # Missing risk results for waiting names
        self.assertIsNone((by["BAC"].get("risk") or {}).get("risk_all_pass"))
        self.assertTrue((by["XOM"].get("risk") or {}).get("risk_all_pass"))

    def test_yahoo_delayed_not_labeled_current(self):
        from app.agent.research_workflow import data_freshness_label

        label = data_freshness_label(
            {
                "data_mode": "live_research",
                "scan": {
                    "data_as_of": "2026-11-04 close",
                    "source": "scanner",
                    "freshness_class": "delayed",
                    "evidence": [
                        {
                            "source_type": "yahoo_delayed",
                            "freshness_class": "delayed",
                            "data_as_of": "2026-11-04 close",
                        }
                    ],
                },
            }
        )
        self.assertEqual(label, "DELAYED")

    def test_technical_summary_keeps_audit_codes(self):
        from app.agent.research_workflow import (
            apply_summary_voice,
            playbook_market_research_workflow,
        )

        report = playbook_market_research_workflow(
            {
                "mode": "daily",
                "data_mode": "offline_fixture",
                "now": "2026-10-19 10:15",
                "max_candidates": 3,
            }
        )
        apply_summary_voice(report, message="explain like a beginner")
        chat = report.get("summary_markdown") or ""
        tech = report.get("summary_markdown_technical") or ""
        self.assertIn("Bottom line", chat)
        self.assertNotIn("fingerprint", chat.lower())
        self.assertIn("fingerprint", tech.lower())
        self.assertIn("Overall workflow status", tech)


if __name__ == "__main__":
    unittest.main()
