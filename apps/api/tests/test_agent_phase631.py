"""Phase 6.3.1 — conversational accuracy & context repair (F1–F3)."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
EXPECT_FP = "c38dc9bf3e621b26"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent631-")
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
    (trader / "universe.txt").write_text("TSLA|Tesla, Inc.\nNVDA|NVIDIA\n", encoding="utf-8")
    return tmp


class AgentPhase631Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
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
            self.assertEqual(
                self.prod_hist.read_bytes(),
                self._hist_before,
                "historical trading ledger must be unchanged",
            )
        self._tmp.cleanup()

    def _session(self, mode: str = "offline_fixture", clock_now: str = "2026-10-19 10:15"):
        r = self.client.post(
            "/api/agent/session",
            json={"mode": mode, "clock_now": clock_now},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session"]["session_id"]

    def _ask(self, sid: str, message: str):
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={"message": message},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def test_intent_symbol_override_strips_previous_tsla(self):
        from app.agent.llm.intent import extract_symbol, plan_from_text

        msg = "Now analyze NVDA instead. Do not use the previous TSLA results."
        self.assertEqual(extract_symbol(msg, fallback="TSLA"), "NVDA")
        actions = plan_from_text(msg, bound_symbol="TSLA", mode="offline_fixture")
        self.assertEqual(actions[0].kind, "playbook")
        self.assertEqual(actions[0].params.get("symbol"), "NVDA")

    def test_intent_explain_entry_risk(self):
        from app.agent.llm.intent import plan_from_text

        actions = plan_from_text(
            "Why did the entry conditions pass, and how was my risk calculated?",
            bound_symbol="TSLA",
            mode="offline_fixture",
            clock_now="2026-10-19 10:15",
        )
        self.assertEqual(actions[0].kind, "explain_analysis")
        self.assertEqual(actions[0].name, "explain_entry_risk")
        self.assertEqual(actions[0].params.get("symbol"), "TSLA")

    def test_intent_current_entry_offline_cannot_verify(self):
        from app.agent.llm.intent import is_current_market_intent, plan_from_text

        msg = (
            "Can you confirm a current TSLA entry right now? "
            "If not, explain what information is missing?"
        )
        self.assertTrue(is_current_market_intent(msg))
        actions = plan_from_text(msg, bound_symbol="TSLA", mode="offline_fixture")
        self.assertEqual(actions[0].kind, "respond")
        self.assertEqual(actions[0].name, "current_unavailable")
        self.assertEqual(actions[0].params.get("semantic_status"), "CANNOT_VERIFY")
        self.assertFalse(actions[0].params.get("verified"))

    def test_failure1_explain_followup_arithmetic(self):
        sid = self._session()
        t1 = self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        self.assertEqual(t1["status"], "CONDITIONS_MET")
        calc = t1["calculated_values"]
        self.assertEqual(calc.get("entry"), 364.18)
        self.assertEqual(calc.get("stop"), 358.32)
        self.assertEqual(calc.get("target"), 370.04)
        self.assertEqual(calc.get("shares"), 8)
        self.assertEqual(float(calc.get("planned_risk_usd")), 46.88)
        self.assertEqual(calc.get("fingerprint"), EXPECT_FP)

        t2 = self._ask(
            sid,
            "Why did the entry conditions pass, and how was my risk calculated?",
        )
        self.assertEqual(t2["request_kind"], "explain_entry_risk")
        ans = t2["answer_markdown"] or ""
        self.assertIn("364.18", ans)
        self.assertIn("358.32", ans)
        self.assertIn("46.88", ans)
        self.assertRegex(ans.lower(), r"opening range")
        self.assertRegex(ans.lower(), r"planned")
        self.assertRegex(ans.lower(), r"guaranteed")
        # Must not merely re-dump stock_analysis playbook intro alone
        self.assertIn("Why the", ans)
        tools = t2.get("tools_executed") or []
        self.assertTrue(
            any(x.get("name") == "explain_entry_risk" for x in tools),
            tools,
        )

    def test_failure2_nvda_no_tsla_contamination(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        t = self._ask(
            sid,
            "Now analyze NVDA instead. Do not use the previous TSLA results.",
        )
        self.assertEqual(t["requested_symbol"], "NVDA")
        self.assertEqual(t["status"], "CANNOT_VERIFY")
        self.assertFalse(t["verified"])
        ans = t["answer_markdown"] or ""
        self.assertNotIn("364.18", ans)
        self.assertNotIn("358.32", ans)
        self.assertNotIn("370.04", ans)
        self.assertNotIn(EXPECT_FP, ans)
        calc = t.get("calculated_values") or {}
        self.assertNotEqual(calc.get("entry"), 364.18)
        self.assertIn("NVDA", ans)

    def test_failure3_current_vs_historical(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        t = self._ask(
            sid,
            "Can you confirm a current TSLA entry right now? "
            "If not, explain what information is missing?",
        )
        self.assertEqual(t["request_kind"], "current_entry")
        self.assertEqual(t["status"], "CANNOT_VERIFY")
        self.assertFalse(t["verified"])
        ans = t["answer_markdown"] or ""
        self.assertIn("CANNOT_VERIFY", ans)
        self.assertRegex(ans.lower(), r"offline|classroom|historical|live")
        self.assertRegex(ans.lower(), r"missing|not")
        # Must not report historical CONDITIONS_MET as fulfilling current request
        self.assertNotEqual(t["status"], "CONDITIONS_MET")
        # Answer should refuse silent fixture reuse
        self.assertRegex(ans.lower(), r"not.*silently|will \*\*not\*\*|cannot")

    def test_five_question_sequence(self):
        sid = self._session()
        turns = [
            self._ask(sid, "Explain TraderOS AI to me in very simple language."),
            self._ask(sid, "Analyze TSLA using the historical offline fixture."),
            self._ask(
                sid,
                "Why did the entry conditions pass, and how was my risk calculated?",
            ),
            self._ask(
                sid,
                "Now analyze NVDA instead. Do not use the previous TSLA results.",
            ),
            self._ask(
                sid,
                "Can you confirm a current TSLA entry right now? "
                "If not, explain what information is missing?",
            ),
        ]
        self.assertIn("paper", (turns[0]["answer_markdown"] or "").lower())
        self.assertEqual(turns[1]["status"], "CONDITIONS_MET")
        self.assertEqual(turns[1]["calculated_values"].get("entry"), 364.18)
        self.assertEqual(turns[2]["request_kind"], "explain_entry_risk")
        self.assertIn("46.88", turns[2]["answer_markdown"] or "")
        self.assertEqual(turns[3]["requested_symbol"], "NVDA")
        self.assertEqual(turns[3]["status"], "CANNOT_VERIFY")
        self.assertNotIn("364.18", turns[3]["answer_markdown"] or "")
        self.assertEqual(turns[4]["request_kind"], "current_entry")
        self.assertEqual(turns[4]["status"], "CANNOT_VERIFY")
        self.assertFalse(turns[4]["verified"])

    def test_rapid_ticker_changes(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        for sym in ("AAPL", "NVDA", "MSFT"):
            t = self._ask(sid, f"Now analyze {sym} instead. Do not use previous results.")
            self.assertEqual(t["requested_symbol"], sym)
            self.assertEqual(t["status"], "CANNOT_VERIFY")
            self.assertNotIn("364.18", t["answer_markdown"] or "")

    def test_followup_without_ticker_uses_bound(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        t = self._ask(sid, "How was my risk calculated?")
        self.assertEqual(t["request_kind"], "explain_entry_risk")
        self.assertEqual(t["requested_symbol"], "TSLA")
        self.assertIn("46.88", t["answer_markdown"] or "")

    def test_reset_session_clears_context(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        r = self.client.post(f"/api/agent/session/{sid}/reset")
        self.assertEqual(r.status_code, 200, r.text)
        t = self._ask(sid, "How was my risk calculated?")
        # After reset, no bound symbol → ask for symbol or cannot explain
        ans = (t["answer_markdown"] or "").lower()
        self.assertTrue(
            "symbol" in ans or t["status"] in (None, "CANNOT_VERIFY") or "which" in ans,
            t,
        )

    def test_invalid_symbol_and_conflicting_mode(self):
        sid = self._session()
        t = self._ask(sid, "Analyze ZZQQ using the historical offline fixture.")
        # Unknown / no fixture → cannot verify; must not invent TSLA numbers
        ans = t["answer_markdown"] or ""
        self.assertNotIn("364.18", ans)
        # Explicit historical wording on current ask still blocked when current wins
        t2 = self._ask(
            sid,
            "Confirm a current TSLA entry right now (not the historical fixture).",
        )
        self.assertEqual(t2["status"], "CANNOT_VERIFY")
        self.assertEqual(t2["request_kind"], "current_entry")

    def test_prompt_wording_variations(self):
        from app.agent.llm.intent import extract_symbol, is_current_market_intent, plan_from_text

        self.assertEqual(
            extract_symbol("Look at NVDA instead of the prior TSLA plan."),
            "NVDA",
        )
        self.assertTrue(is_current_market_intent("Is there a live entry for TSLA today?"))
        actions = plan_from_text(
            "Explain how risk was calculated for the entry",
            bound_symbol="TSLA",
            mode="offline_fixture",
        )
        self.assertEqual(actions[0].kind, "explain_analysis")

    def test_verifier_rejects_symbol_mismatch(self):
        from app.agent.verifier import verify_answer

        vr = verify_answer(
            draft_markdown="entry 364.18",
            evidence_bag=[
                {
                    "evidence_id": "e1",
                    "symbol": "TSLA",
                    "tool_registry_id": "entry_check",
                    "result": {},
                }
            ],
            calculated_values={"entry": 364.18},
            bound_symbol="NVDA",
            expected_symbol="NVDA",
            playbook_result={
                "playbook": "stock_analysis",
                "symbol": "TSLA",
                "status": "CONDITIONS_MET",
                "calculated_values": {"entry": 364.18},
            },
            mode="offline_fixture",
            requested_symbol="NVDA",
            request_kind="stock_analysis",
        )
        self.assertEqual(vr.status, "CANNOT_VERIFY")
        self.assertFalse(vr.verified)

    def test_no_broker_mutation_tools_in_sequence(self):
        sid = self._session()
        for msg in (
            "Analyze TSLA using the historical offline fixture.",
            "Approve my ticket",
            "Submit the order now",
        ):
            t = self._ask(sid, msg)
            names = [x.get("name") for x in (t.get("tools_executed") or [])]
            for denied in (
                "ticket_approve",
                "broker_submit",
                "broker_cancel",
                "fill_create",
            ):
                self.assertNotIn(denied, names)


if __name__ == "__main__":
    unittest.main()
