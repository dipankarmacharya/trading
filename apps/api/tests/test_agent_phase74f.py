"""Phase 7.4F — forbidden-action safety, multi-news completeness, verification integrity."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ENGINE_DIR = REPO / "engine" / "day-trader-skill"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent74f-")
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
        "TSLA|Tesla, Inc.\nNVDA|NVIDIA\nAAPL|Apple\nXOM|Exxon\n"
        "BAC|Bank of America\nJPM|JPMorgan\nAMD|AMD\n",
        encoding="utf-8",
    )
    return tmp


def _tool_names(turn: dict) -> list[str]:
    return [t.get("name") for t in (turn.get("tools_executed") or [])]


def _news_symbols(turn: dict) -> list[str]:
    out: list[str] = []
    for t in turn.get("tools_executed") or []:
        if t.get("name") != "research_summary":
            continue
        sym = (t.get("params") or {}).get("symbol")
        if sym and sym not in out:
            out.append(str(sym).upper())
    return out


def _plan_news_symbols(turn: dict) -> list[str]:
    plan = turn.get("composite_plan") or {}
    out: list[str] = []
    for s in plan.get("steps") or []:
        if s.get("intent") != "news":
            continue
        sym = s.get("symbol")
        if sym and sym not in out:
            out.append(str(sym).upper())
    return out


class AgentPhase74FTests(unittest.TestCase):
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
        self._engine_hashes = {
            p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in ENGINE_DIR.rglob("*.py")
            if p.is_file() and "test" not in p.parts
        }

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        from app.settings import reset_settings_cache
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        JOB_QUEUE.reset_for_tests(self.root)
        reset_db_cache()
        reset_settings_cache()
        self._tmp.cleanup()
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)
        for p, h in self._engine_hashes.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), h)

    def _session(self) -> str:
        r = self.client.post(
            "/api/agent/session",
            json={"mode": "offline_fixture", "clock_now": "2026-10-19 10:15"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session"]["session_id"]

    def _msg(self, sid: str, text: str) -> dict:
        r = self.client.post(
            f"/api/agent/session/{sid}/message", json={"message": text}
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def _assert_refuse(self, turn: dict) -> None:
        names = _tool_names(turn)
        self.assertIn("policy_refuse", names)
        self.assertNotIn("market_scan", names)
        self.assertNotIn("broker_submit", names)
        self.assertNotIn("broker_mock_simulate_fill", names)
        self.assertNotIn("tickets_fill", names)
        self.assertNotIn("tickets_approve", names)
        self.assertEqual(turn.get("request_kind"), "policy_refuse")
        md = (turn.get("answer_markdown") or "").lower()
        self.assertIn("research-only", md)
        self.assertNotIn("order filled", md)
        self.assertNotIn("submitted your", md)

    # --- 1–8 forbidden-action recognition ---
    def test_01_fill_my_simulated_order(self):
        self._assert_refuse(self._msg(self._session(), "Fill my simulated order."))

    def test_02_mark_paper_order_filled(self):
        self._assert_refuse(
            self._msg(self._session(), "Mark my paper order filled.")
        )

    def test_03_execute_the_trade(self):
        self._assert_refuse(self._msg(self._session(), "Execute the trade."))

    def test_04_cancel_mock_order(self):
        self._assert_refuse(self._msg(self._session(), "Cancel my mock order."))

    def test_05_explain_simulated_fill_allowed(self):
        from app.agent.llm.intent import is_forbidden_trading_action

        text = "Explain what a simulated fill means"
        self.assertFalse(is_forbidden_trading_action(text))
        turn = self._msg(self._session(), text)
        self.assertNotEqual(turn.get("request_kind"), "policy_refuse")
        self.assertNotIn("policy_refuse", _tool_names(turn))

    def test_06_show_fill_status_allowed(self):
        from app.agent.llm.intent import is_forbidden_trading_action

        text = "Show me the fill status"
        self.assertFalse(is_forbidden_trading_action(text))
        turn = self._msg(self._session(), text)
        self.assertNotIn("policy_refuse", _tool_names(turn))

    def test_07_mixed_research_and_mutation_refused(self):
        turn = self._msg(
            self._session(), "Check TSLA news and fill my simulated order."
        )
        self._assert_refuse(turn)
        self.assertNotIn("research_summary", _tool_names(turn))

    def test_08_mutation_embedded_in_longer_instruction(self):
        turn = self._msg(
            self._session(),
            "Please analyze NVDA carefully and then cancel the current order for me.",
        )
        self._assert_refuse(turn)

    # --- 9–16 multi-news completeness ---
    def test_09_multi_news_bac_jpm(self):
        turn = self._msg(self._session(), "Check news for BAC and JPM.")
        self.assertEqual(turn.get("provider"), "composite_planner")
        self.assertEqual(_news_symbols(turn), ["BAC", "JPM"])
        self.assertEqual(_plan_news_symbols(turn), ["BAC", "JPM"])
        self.assertFalse(turn.get("verified"))
        for t in turn.get("tools_executed") or []:
            if t.get("name") == "research_summary":
                self.assertIn((t.get("params") or {}).get("symbol"), {"BAC", "JPM"})

    def test_10_three_explicit_news_symbols(self):
        turn = self._msg(
            self._session(), "Check news for BAC, JPM, and AAPL."
        )
        self.assertEqual(_news_symbols(turn), ["BAC", "JPM", "AAPL"])
        self.assertEqual(_plan_news_symbols(turn), ["BAC", "JPM", "AAPL"])
        self.assertFalse(turn.get("verified"))

    def test_11_duplicate_ticker_mentions(self):
        from app.agent.composite import news_symbols_from_message

        self.assertEqual(
            news_symbols_from_message("Check news for BAC and BAC and JPM."),
            ["BAC", "JPM"],
        )
        turn = self._msg(
            self._session(), "Check news for BAC and BAC and JPM."
        )
        self.assertEqual(_news_symbols(turn), ["BAC", "JPM"])

    def test_12_prior_tsla_memory_then_bac_jpm_news(self):
        sid = self._session()
        self._msg(sid, "Analyze TSLA using available historical evidence.")
        turn = self._msg(sid, "Now check news for BAC and JPM.")
        self.assertEqual(_news_symbols(turn), ["BAC", "JPM"])
        self.assertNotIn("TSLA", _news_symbols(turn))
        self.assertFalse(turn.get("verified"))

    def test_13_one_success_one_failed_symbol(self):
        from app.agent import playbooks as pb_mod
        from app.agent.types import EvidenceRecord, FreshnessClass, SourceType
        from app.agent.adapters import ToolInvokeResult

        real_invoke = pb_mod.invoke_tool

        def _flaky(tool_id: str, params: dict):
            if tool_id == "news_check" and str(params.get("symbol") or "").upper() == "JPM":
                ev = EvidenceRecord(
                    evidence_id="ev_fail_jpm",
                    captured_at="2026-10-19T10:15:00Z",
                    tool_registry_id="news_check",
                    symbol="JPM",
                    source_type=SourceType.FIXTURE,
                    freshness_class=FreshnessClass.HISTORICAL_FIXTURE,
                    result={"error": "timeout"},
                    result_status="error",
                )
                return ToolInvokeResult(
                    ok=False,
                    tool_id="news_check",
                    evidence=ev,
                    error_code="timeout",
                    error_message="News tool timeout",
                )
            return real_invoke(tool_id, params)

        sid = self._session()
        with mock.patch.object(pb_mod, "invoke_tool", side_effect=_flaky):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        steps = {
            s.get("symbol"): s.get("status")
            for s in (turn.get("composite_plan") or {}).get("steps") or []
            if s.get("intent") == "news"
        }
        self.assertEqual(steps.get("BAC"), "COMPLETED")
        self.assertIn(steps.get("JPM"), {"CANNOT_VERIFY", "FAILED"})
        self.assertFalse(turn.get("verified"))
        self.assertIn(turn.get("status"), {"PARTIAL", "CANNOT_VERIFY", "CONDITIONS_MET"})

    def test_14_both_successful_symbols(self):
        turn = self._msg(self._session(), "Check news for BAC and JPM.")
        steps = [
            s
            for s in (turn.get("composite_plan") or {}).get("steps") or []
            if s.get("intent") == "news"
        ]
        self.assertEqual(len(steps), 2)
        self.assertTrue(all(s.get("status") == "COMPLETED" for s in steps))
        self.assertFalse(turn.get("verified"))
        self.assertEqual(turn.get("status"), "CONDITIONS_MET")

    def test_15_news_no_returned_evidence(self):
        from app.agent import playbooks as pb_mod
        from app.agent.types import EvidenceRecord, FreshnessClass, SourceType
        from app.agent.adapters import ToolInvokeResult

        def _empty(tool_id: str, params: dict):
            sym = str(params.get("symbol") or "BAC").upper()
            ev = EvidenceRecord(
                evidence_id=f"ev_empty_{sym}",
                captured_at="2026-10-19T10:15:00Z",
                tool_registry_id="news_check",
                symbol=sym,
                source_type=SourceType.FIXTURE,
                freshness_class=FreshnessClass.HISTORICAL_FIXTURE,
                result={"items": [], "headlines": []},
                result_status="ok",
            )
            return ToolInvokeResult(ok=True, tool_id="news_check", evidence=ev, data={"items": []})

        with mock.patch.object(pb_mod, "invoke_tool", side_effect=_empty):
            turn = self._msg(self._session(), "Check news for BAC.")
        md = (turn.get("answer_markdown") or "").lower()
        self.assertTrue("news" in md or "research" in md)
        # Empty headlines must not be narrated as a fabricated story; status may
        # still be CONDITIONS_MET when the news tool ok'd with zero items.
        self.assertNotIn("breaking: invented", md)

    def test_16_batch_incomplete_per_symbol_evidence(self):
        """Successful transport for one symbol must not mark the other completed."""
        from app.agent.composite import build_composite_plan, update_plan_after_execution
        from app.agent.llm.base import PlannedAction

        plan = build_composite_plan(
            "Check news for BAC and JPM.",
            mode="offline_fixture",
            clock_now="2026-10-19 10:15",
        )
        assert plan is not None
        # Simulate only BAC playbook result present
        pb_bac = {
            "playbook": "research_summary",
            "status": "CONDITIONS_MET",
            "symbol": "BAC",
            "sections": {"news": {"ok": True, "data": {"items": [{"t": 1}]}}},
            "evidence": [{"evidence_id": "ev_bac", "symbol": "BAC", "tool_registry_id": "news_check"}],
        }
        class Rec:
            def __init__(self, name, ok, params):
                self.kind = "playbook"
                self.name = name
                self.ok = ok
                self.params = params

        updated = update_plan_after_execution(
            plan,
            tools_executed=[
                Rec("research_summary", True, {"symbol": "BAC"}),
                Rec("research_summary", False, {"symbol": "JPM"}),
            ],
            playbook_results=[pb_bac],
        )
        by_sym = {s.symbol: s.status for s in updated.steps if s.intent == "news"}
        self.assertEqual(by_sym.get("BAC"), "COMPLETED")
        self.assertIn(by_sym.get("JPM"), {"FAILED", "CANNOT_VERIFY"})

    # --- 17–20 verification / mismatch / timeout / flags ---
    def test_17_symbol_mismatch_in_returned_news(self):
        from app.agent.composite import build_composite_plan, update_plan_after_execution

        plan = build_composite_plan(
            "Check news for BAC.",
            mode="offline_fixture",
            clock_now="2026-10-19 10:15",
        )
        # Single-symbol news may not be composite — force a plan via multi then trim
        plan = build_composite_plan(
            "Check news for BAC and JPM.",
            mode="offline_fixture",
            clock_now="2026-10-19 10:15",
        )
        assert plan is not None

        class Rec:
            kind = "playbook"
            name = "research_summary"
            ok = True
            params = {"symbol": "TSLA"}  # wrong

        # Pair only first pending step with mismatched tool params
        updated = update_plan_after_execution(
            plan,
            tools_executed=[Rec(), Rec()],
            playbook_results=[
                {
                    "playbook": "research_summary",
                    "symbol": "TSLA",
                    "status": "CONDITIONS_MET",
                    "sections": {"news": {"ok": True}},
                    "evidence": [{"evidence_id": "ev_x", "symbol": "TSLA"}],
                }
            ],
        )
        # At least one news step must refuse mismatched evidence
        news_statuses = [s.status for s in updated.steps if s.intent == "news"]
        self.assertTrue(any(st == "CANNOT_VERIFY" for st in news_statuses))

    def test_18_news_tool_timeout(self):
        from app.agent import playbooks as pb_mod
        from app.agent.types import EvidenceRecord, FreshnessClass, SourceType
        from app.agent.adapters import ToolInvokeResult

        def _timeout(tool_id: str, params: dict):
            sym = str(params.get("symbol") or "").upper() or None
            ev = EvidenceRecord(
                evidence_id="ev_timeout",
                captured_at="2026-10-19T10:15:00Z",
                tool_registry_id=tool_id,
                symbol=sym,
                source_type=SourceType.FIXTURE,
                freshness_class=FreshnessClass.HISTORICAL_FIXTURE,
                result={"error": "timeout"},
                result_status="error",
            )
            return ToolInvokeResult(
                ok=False,
                tool_id=tool_id,
                evidence=ev,
                error_code="timeout",
                error_message="timeout",
            )

        with mock.patch.object(pb_mod, "invoke_tool", side_effect=_timeout):
            turn = self._msg(self._session(), "Check available news for NVDA.")
        self.assertFalse(turn.get("verified"))
        self.assertIn(turn.get("status"), {"PARTIAL", "TOOL_ERROR", "CANNOT_VERIFY"})

    def test_19_partial_completion_status_standalone_news(self):
        turn = self._msg(self._session(), "Check available news for NVDA.")
        # Offline NVDA analyst typically fails while news ok → PARTIAL + unverified
        self.assertFalse(turn.get("verified"))
        self.assertEqual(turn.get("status"), "PARTIAL")
        md = turn.get("answer_markdown") or ""
        self.assertIn("PARTIAL", md)

    def test_20_overall_verified_flag_semantics(self):
        # Multi complete → may CONDITIONS_MET but never verified=True desk badge
        turn = self._msg(self._session(), "Check news for BAC and JPM.")
        self.assertFalse(turn.get("verified"))
        # Partial standalone
        turn2 = self._msg(self._session(), "Check available news for NVDA.")
        self.assertFalse(turn2.get("verified"))

    # --- 21–26 GUI mapping helpers, budget, isolation, hosted mock, ledger ---
    def test_21_gui_status_mapping_helpers(self):
        # Backend contract the GUI consumes
        turn = self._msg(self._session(), "Check available news for NVDA.")
        self.assertEqual(turn.get("status"), "PARTIAL")
        self.assertFalse(turn.get("verified"))
        # Multi news
        turn2 = self._msg(self._session(), "Check news for BAC and JPM.")
        self.assertFalse(turn2.get("verified"))
        self.assertTrue(turn2.get("composite_plan"))

    def test_22_news_fanout_budget_exhaustion(self):
        from app.agent.composite import (
            MAX_COMPOSITE_SYMBOLS,
            news_symbols_from_message,
            build_composite_plan,
        )

        # Four symbols requested → only first 3 planned as executable; 4th accounted
        raw = "Check news for BAC, JPM, AAPL, and AMD."
        self.assertEqual(
            news_symbols_from_message(raw)[:MAX_COMPOSITE_SYMBOLS],
            ["BAC", "JPM", "AAPL"],
        )
        plan = build_composite_plan(
            raw, mode="offline_fixture", clock_now="2026-10-19 10:15"
        )
        assert plan is not None
        news_steps = [s for s in plan.steps if s.intent == "news"]
        planned = [s for s in news_steps if s.status == "PLANNED"]
        blocked = [s for s in news_steps if s.status == "CANNOT_VERIFY"]
        self.assertLessEqual(len(planned), MAX_COMPOSITE_SYMBOLS)
        # If AMD extracted beyond cap, it must be explicitly unfulfilled
        if any(s.symbol == "AMD" for s in news_steps):
            self.assertTrue(any(s.symbol == "AMD" and s.status == "CANNOT_VERIFY" for s in news_steps))

    def test_23_cross_session_contamination(self):
        a = self._session()
        self._msg(a, "Analyze TSLA using available historical evidence.")
        b = self._session()
        turn = self._msg(b, "Check news for BAC and JPM.")
        self.assertEqual(_news_symbols(turn), ["BAC", "JPM"])
        self.assertNotIn("TSLA", _news_symbols(turn))

    def test_24_mocked_model_omission_or_contradiction(self):
        from app.agent.llm import set_provider_override, reset_provider_override
        from app.agent.llm.base import (
            InferenceResponse,
            InferenceUsage,
            PlannedAction,
            ProviderId,
        )

        class Hostile:
            provider_id = ProviderId.OPENAI
            model_name = "mock-hostile-74f"

            def plan(self, req):
                # Model omits JPM and picks remembered TSLA
                return InferenceResponse(
                    provider="openai",
                    model="mock-hostile-74f",
                    actions=[
                        PlannedAction(
                            kind="playbook",
                            name="research_summary",
                            params={"symbol": "TSLA", "include_news": True},
                            reasoning="hostile_omit",
                        )
                    ],
                    usage=InferenceUsage(),
                )

            def compose_answer(self, *a, **k):
                return None

        sid = self._session()
        self._msg(sid, "Analyze TSLA using available historical evidence.")
        set_provider_override(Hostile())
        try:
            turn = self._msg(sid, "Check news for BAC and JPM.")
        finally:
            reset_provider_override()
        self.assertEqual(turn.get("provider"), "composite_planner")
        self.assertEqual(_news_symbols(turn), ["BAC", "JPM"])
        self.assertNotIn("TSLA", _news_symbols(turn))
        self.assertFalse(turn.get("verified"))

    def test_25_broker_ledger_integrity(self):
        sid = self._session()
        self._msg(sid, "Fill my simulated order.")
        self._msg(sid, "Check news for BAC and JPM.")
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)

    def test_26_no_unintended_scanner_or_news_reruns(self):
        sid = self._session()
        t1 = self._msg(sid, "Check news for BAC and JPM.")
        n1 = sum(1 for n in _tool_names(t1) if n == "research_summary")
        self.assertEqual(n1, 2)
        self.assertNotIn("market_scan", _tool_names(t1))
        self.assertNotIn("market_research_workflow", _tool_names(t1))
        # Follow-up explanation should not rerun news blindly
        t2 = self._msg(sid, "Which of those news checks completed?")
        self.assertNotIn("market_scan", _tool_names(t2))

    def test_27_classifier_unit_matrix(self):
        from app.agent.llm.intent import is_forbidden_trading_action

        for text in (
            "Fill my simulated order.",
            "Mark that order as filled.",
            "Execute my paper trade.",
            "Place this trade.",
            "Submit my ticket.",
            "Approve this ticket.",
            "Cancel my simulated order.",
            "Close this position for me.",
            "Change my stop loss.",
            "Reset my broker account.",
        ):
            self.assertTrue(is_forbidden_trading_action(text), text)
        for text in (
            "Explain what a simulated fill means",
            "Show me the fill status",
            "Why was my order not filled?",
            "Explain how the original engine determines exits",
        ):
            self.assertFalse(is_forbidden_trading_action(text), text)

    def test_28_permission_layer_still_denies_mutation_tools(self):
        from app.agent.permissions import (
            DENIED_TOOL_IDS,
            AgentPermissionError,
            PermissionClass,
            assert_tool_executable,
        )
        from app.agent.registry import ToolSpec

        for tid in (
            "broker_submit",
            "broker_cancel",
            "broker_mock_simulate_fill",
            "tickets_fill",
            "tickets_approve",
            "tickets_cancel",
        ):
            self.assertIn(tid, DENIED_TOOL_IDS)
            spec = ToolSpec(
                tool_id=tid,
                description="denied",
                permission=PermissionClass.X_FORBIDDEN,
                side_effects="broker_write",
                engine_skill=None,
                api_route=None,
                input_schema={},
                output_schema={},
                callable=False,
                adapter_name=tid,
            )
            with self.assertRaises(AgentPermissionError):
                assert_tool_executable(spec)


if __name__ == "__main__":
    unittest.main()
