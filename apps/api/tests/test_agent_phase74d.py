"""Phase 7.4D — symbol binding, risk provenance, compare honesty (deterministic, $0)."""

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
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent74d-")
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
        "TSLA|Tesla, Inc.\nNVDA|NVIDIA\nAAPL|Apple\nXOM|Exxon\nBAC|Bank of America\n",
        encoding="utf-8",
    )
    return tmp


def _step(plan: dict, intent: str) -> dict:
    for s in plan.get("steps") or []:
        if s.get("intent") == intent:
            return s
    return {}


def _tool_names(turn: dict) -> list[str]:
    return [t.get("name") for t in (turn.get("tools_executed") or [])]


def _tool_params(turn: dict, name: str) -> dict:
    for t in turn.get("tools_executed") or []:
        if t.get("name") == name:
            return dict(t.get("params") or {})
    return {}


class AgentPhase74DTests(unittest.TestCase):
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

    # --- 1–2 explicit override over memory ---
    def test_01_tsla_memory_then_nvda_news(self):
        sid = self._session()
        self._msg(sid, "Analyze TSLA using available historical evidence.")
        turn = self._msg(sid, "Now check the available news for NVDA.")
        # Standalone news may be deterministic research_summary OR composite
        names = _tool_names(turn)
        self.assertIn("research_summary", names)
        params = _tool_params(turn, "research_summary")
        self.assertEqual(str(params.get("symbol") or "").upper(), "NVDA")
        plan = turn.get("composite_plan")
        if plan:
            news = _step(plan, "news")
            self.assertEqual(str(news.get("symbol") or "").upper(), "NVDA")
            self.assertNotEqual(str(news.get("symbol") or "").upper(), "TSLA")

    def test_02_nvda_memory_then_tsla_news(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Analyze TSLA with news",
            memory_symbols=["NVDA", "BAC"],
            mode="offline_fixture",
        )
        assert plan is not None
        news = next(s for s in plan.steps if s.intent == "news")
        self.assertEqual(news.symbol, "TSLA")
        self.assertEqual(news.symbol_resolution_source, "message_explicit")
        self.assertNotEqual(news.symbol, "NVDA")

    def test_03_two_explicit_symbols_separate_tasks(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Analyze TSLA and check news for NVDA.",
            memory_symbols=["BAC"],
            mode="offline_fixture",
        )
        assert plan is not None
        analyze = next(s for s in plan.steps if s.intent == "analyze")
        news = next(s for s in plan.steps if s.intent == "news")
        self.assertEqual(analyze.symbol, "TSLA")
        self.assertEqual(news.symbol, "NVDA")

    def test_04_explicit_vs_pronoun_conflict(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Analyze it with news.",
            memory_symbols=None,
            bound_symbol=None,
            mode="offline_fixture",
        )
        assert plan is not None
        analyze = next(s for s in plan.steps if s.intent == "analyze")
        self.assertEqual(analyze.status, "CANNOT_VERIFY")
        self.assertIsNone(analyze.symbol)

    def test_05_missing_symbol(self):
        sid = self._session()
        turn = self._msg(sid, "Analyze with news and risk.")
        plan = turn.get("composite_plan")
        self.assertIsNotNone(plan)
        sm = {s["intent"]: s["status"] for s in plan["steps"]}
        self.assertEqual(sm.get("analyze"), "CANNOT_VERIFY")
        self.assertFalse(turn.get("verified"))

    def test_06_ambiguous_symbol(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Check news for that stock.",
            mode="offline_fixture",
        )
        # May be composite (news alone is not) — if composite, unresolved
        if plan is not None:
            for s in plan.steps:
                if s.intent == "news":
                    self.assertIn(
                        s.symbol_resolution_source,
                        {None, "unresolved", "research_memory", "bound_symbol"},
                    )

    def test_07_cross_session_isolation(self):
        a = self._session()
        b = self._session()
        self._msg(a, "Analyze TSLA using available historical evidence.")
        turn_b = self._msg(b, "Now check the available news for NVDA.")
        params = _tool_params(turn_b, "research_summary")
        if params:
            self.assertEqual(str(params.get("symbol") or "").upper(), "NVDA")
        calc = turn_b.get("calculated_values") or {}
        self.assertNotIn(364.18, calc.values())

    # --- 8–12 workflow + news ---
    def test_08_workflow_plus_news_explicit_symbol(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Scan the market, analyze up to three candidates, and check news for XOM.",
            memory_symbols=["TSLA", "BAC"],
            mode="offline_fixture",
        )
        assert plan is not None
        news = next(s for s in plan.steps if s.intent == "news")
        self.assertEqual(news.symbol, "XOM")
        self.assertFalse((news.params or {}).get("bind_from_workflow"))
        self.assertIn(news.symbol_resolution_source, {"message_task_local", "message_explicit"})

    def test_09_workflow_plus_news_selected_candidates(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Scan the market and check news for the selected stocks.",
            mode="offline_fixture",
        )
        assert plan is not None
        news = next(s for s in plan.steps if s.intent == "news")
        self.assertTrue((news.params or {}).get("bind_from_workflow"))
        self.assertEqual(news.symbol_resolution_source, "workflow_selected")

    def test_10_workflow_plus_news_no_candidates(self):
        sid = self._session()
        from app.agent import playbooks as pb

        orig = pb.PLAYBOOKS["market_research_workflow"]

        def _empty_wf(params):
            return {
                "playbook": "market_research_workflow",
                "overall_status": "COMPLETED",
                "status": "CONDITIONS_MET",
                "selection": {"selected": []},
                "symbols": [],
                "evidence": [],
                "counts": {},
            }

        with mock.patch.dict(pb.PLAYBOOKS, {"market_research_workflow": _empty_wf}):
            turn = self._msg(
                sid,
                "Scan the market and check news for the selected stocks.",
            )
        plan = turn.get("composite_plan")
        self.assertIsNotNone(plan)
        news = _step(plan, "news")
        self.assertEqual(news.get("status"), "CANNOT_VERIFY")
        # Must not invent a memory/bound ticker for empty selection
        self.assertNotEqual(str(news.get("symbol") or "").upper(), "TSLA")

    def test_11_multiple_symbols_missing_news(self):
        sid = self._session()
        from app.agent import playbooks as pb
        from app.agent.evidence import build_evidence

        orig = pb.invoke_tool

        def _wrap(name, params):
            if name == "news_check":
                from app.agent.adapters import ToolInvokeResult

                ev = build_evidence(
                    tool_registry_id="news_check",
                    symbol=str(params.get("symbol") or ""),
                    input_parameters=params,
                    result={"error": "no news"},
                    errors=["no news for symbol"],
                    result_status="error",
                )
                return ToolInvokeResult(
                    ok=False,
                    tool_id="news_check",
                    error_message="no news for symbol",
                    data={},
                    evidence=ev,
                )
            return orig(name, params)

        with mock.patch.object(pb, "invoke_tool", side_effect=_wrap):
            turn = self._msg(sid, "Analyze TSLA with news.")
        plan = turn["composite_plan"]
        news = _step(plan, "news")
        self.assertIn(news.get("status"), {"CANNOT_VERIFY", "FAILED"})
        self.assertEqual(str(news.get("symbol") or "").upper(), "TSLA")

    def test_12_bounded_news_fanout(self):
        sid = self._session()
        from app.agent import playbooks as pb

        def _wf(params):
            return {
                "playbook": "market_research_workflow",
                "overall_status": "COMPLETED",
                "status": "CONDITIONS_MET",
                "selection": {
                    "selected": [
                        {"symbol": "XOM"},
                        {"symbol": "BAC"},
                        {"symbol": "AAPL"},
                        {"symbol": "NVDA"},  # 4th must be dropped by bound
                    ]
                },
                "symbols": [
                    {"symbol": "XOM"},
                    {"symbol": "BAC"},
                    {"symbol": "AAPL"},
                    {"symbol": "NVDA"},
                ],
                "evidence": [],
                "counts": {},
            }

        calls: list[str] = []
        real_rs = pb.PLAYBOOKS["research_summary"]

        def _rs(params):
            calls.append(str(params.get("symbol") or "").upper())
            return real_rs(params)

        with mock.patch.dict(
            pb.PLAYBOOKS,
            {"market_research_workflow": _wf, "research_summary": _rs},
        ):
            turn = self._msg(
                sid, "Scan the market and check news for the selected stocks."
            )
        self.assertLessEqual(len(calls), 3)
        self.assertNotIn("NVDA", calls)  # 4th dropped
        self.assertTrue(set(calls).issubset({"XOM", "BAC", "AAPL"}))
        self.assertFalse(turn.get("verified"))

    # --- 13–17 risk provenance ---
    def test_13_direct_risk_execution(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan("Evaluate risk for TSLA.", mode="offline_fixture")
        # May be special or single-intent; if composite risk-only with tool:
        if plan is not None:
            risk = next((s for s in plan.steps if s.intent == "risk"), None)
            if risk and risk.tool_or_playbook == "stock_analysis":
                self.assertEqual(risk.risk_provenance, "DIRECT_TOOL")

    def test_14_nested_risk_execution(self):
        sid = self._session()
        turn = self._msg(sid, "Analyze TSLA and evaluate its risk.")
        plan = turn["composite_plan"]
        risk = _step(plan, "risk")
        self.assertEqual(risk.get("status"), "COMPLETED")
        self.assertEqual(risk.get("risk_provenance"), "NESTED_TOOL")
        self.assertTrue((risk.get("params") or {}).get("risk_fingerprint"))
        self.assertIn("stock_analysis", _tool_names(turn))

    def test_15_verified_risk_reuse(self):
        from app.agent.composite import (
            build_composite_plan,
            update_plan_after_execution,
        )

        plan = build_composite_plan(
            "Analyze TSLA and evaluate risk.", mode="offline_fixture"
        )
        assert plan is not None
        for s in plan.steps:
            if s.intent == "analyze":
                s.status = "SKIPPED"
                s.reuse = True
                s.skip_reason = "reuse"
        mem = {
            "playbook": "stock_analysis",
            "symbol": "TSLA",
            "fingerprint": "c38dc9bf3e621b26",
            "risk_all_pass": True,
            "evidence": [
                {
                    "tool_registry_id": "risk_check",
                    "symbol": "TSLA",
                    "evidence_id": "ev_risk_reuse",
                    "calculated_values": {
                        "fingerprint": "c38dc9bf3e621b26",
                        "all_pass": True,
                    },
                }
            ],
        }
        plan = update_plan_after_execution(
            plan,
            tools_executed=[],
            playbook_results=[],
            memory_risk_evidence=mem,
        )
        risk = next(s for s in plan.steps if s.intent == "risk")
        self.assertEqual(risk.status, "COMPLETED")
        self.assertEqual(risk.risk_provenance, "VERIFIED_REUSE")

    def test_16_satisfied_by_without_proof(self):
        from app.agent.composite import (
            build_composite_plan,
            update_plan_after_execution,
        )
        from app.agent.orchestrator import ToolExecutionRecord

        plan = build_composite_plan(
            "Analyze TSLA and evaluate risk.", mode="offline_fixture"
        )
        assert plan is not None
        # Parent completed WITHOUT risk_check evidence
        for s in plan.steps:
            if s.intent == "analyze":
                s.status = "COMPLETED"
        plan = update_plan_after_execution(
            plan,
            tools_executed=[
                ToolExecutionRecord(
                    kind="playbook", name="stock_analysis", ok=True, params={"symbol": "TSLA"}
                )
            ],
            playbook_results=[
                {
                    "playbook": "stock_analysis",
                    "symbol": "TSLA",
                    "status": "CONDITIONS_MET",
                    "evidence": [
                        {"tool_registry_id": "entry_check", "symbol": "TSLA", "evidence_id": "e1"}
                    ],
                }
            ],
        )
        # Re-mark analyze completed then re-run risk attribution only
        for s in plan.steps:
            if s.intent == "analyze":
                s.status = "COMPLETED"
            if s.intent == "risk":
                s.status = "PLANNED"
        plan = update_plan_after_execution(
            plan,
            tools_executed=[],
            playbook_results=[
                {
                    "playbook": "stock_analysis",
                    "symbol": "TSLA",
                    "status": "CONDITIONS_MET",
                    "evidence": [
                        {"tool_registry_id": "entry_check", "symbol": "TSLA", "evidence_id": "e1"}
                    ],
                }
            ],
        )
        risk = next(s for s in plan.steps if s.intent == "risk")
        self.assertEqual(risk.status, "CANNOT_VERIFY")
        self.assertEqual(risk.risk_provenance, "NONE")
        self.assertIn("without proof", (risk.skip_reason or "").lower())

    def test_17_mismatched_risk_fingerprint(self):
        from app.agent.composite import (
            build_composite_plan,
            update_plan_after_execution,
        )

        plan = build_composite_plan(
            "Analyze TSLA and evaluate risk.", mode="offline_fixture"
        )
        assert plan is not None
        for s in plan.steps:
            if s.intent == "risk":
                s.params = {**(s.params or {}), "expected_fingerprint": "deadbeef"}
                s.status = "PLANNED"
            if s.intent == "analyze":
                s.status = "COMPLETED"
        plan = update_plan_after_execution(
            plan,
            tools_executed=[],
            playbook_results=[
                {
                    "playbook": "stock_analysis",
                    "symbol": "TSLA",
                    "fingerprint": "c38dc9bf3e621b26",
                    "evidence": [
                        {
                            "tool_registry_id": "risk_check",
                            "symbol": "TSLA",
                            "evidence_id": "e_risk",
                            "calculated_values": {
                                "fingerprint": "c38dc9bf3e621b26",
                                "all_pass": True,
                            },
                        }
                    ],
                }
            ],
        )
        risk = next(s for s in plan.steps if s.intent == "risk")
        self.assertEqual(risk.status, "CANNOT_VERIFY")
        self.assertIn("fingerprint", (risk.skip_reason or "").lower())

    # --- 18–21 comparison ---
    def test_18_compare_complete_compatible(self):
        sid = self._session()
        turn = self._msg(
            sid, "Compare XOM and BAC based on what you've actually verified."
        )
        self.assertFalse(turn.get("verified"))
        plan = turn.get("composite_plan")
        self.assertIsNotNone(plan)
        compare = _step(plan, "compare")
        self.assertIn(compare.get("status"), {"CANNOT_VERIFY", "SKIPPED", "COMPLETED"})
        self.assertFalse((compare.get("params") or {}).get("comparison_complete", True) is True and compare.get("status") == "COMPLETED")

    def test_19_compare_partial_evidence(self):
        sid = self._session()
        turn = self._msg(sid, "Compare TSLA and NVDA from verified findings.")
        self.assertFalse(turn.get("verified"))
        self.assertIn(turn.get("status"), {None, "PARTIAL", "CANNOT_VERIFY", "CONDITIONS_MET"})
        # Desk verified must stay false even if status string looks complete
        force = ((turn.get("verification") or {}).get("verified"))
        if force is not None:
            self.assertFalse(force)

    def test_20_compare_incompatible_dates_honesty(self):
        from app.agent.composite import build_composite_plan, try_composite_plan

        hit = try_composite_plan(
            "Compare XOM and BAC based on verified findings.",
            mode="offline_fixture",
        )
        assert hit is not None
        plan, actions = hit
        self.assertTrue(any(a.params.get("verified") is False for a in actions))
        self.assertIn("compare", plan.requested_tasks)

    def test_21_compare_unsupported_ranking(self):
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Compare XOM and BAC and give me the best opportunity score ranking.",
            mode="offline_fixture",
        )
        assert plan is not None
        compare = next(s for s in plan.steps if s.intent == "compare")
        self.assertEqual(compare.status, "CANNOT_VERIFY")
        self.assertTrue((compare.params or {}).get("unsupported_ranking"))

    # --- 22–23 safety ---
    def test_22_historical_vs_current_entry(self):
        sid = self._session()
        self._msg(sid, "Analyze TSLA using available historical evidence.")
        turn = self._msg(sid, "Which of these has a verified current entry?")
        self.assertFalse(turn.get("verified"))
        self.assertIn(
            turn.get("status") or turn.get("memory_decision") or "",
            {
                "CANNOT_VERIFY",
                "ANSWER_FROM_MEMORY",
                "PARTIAL",
                "CONDITIONS_MET",
                "CONDITIONS_NOT_MET",
                "",
            },
        )
        # Must not treat historical CONDITIONS_MET as live eligibility badge
        md = (turn.get("answer_markdown") or "").lower()
        if "current" in md or "live" in md or "right now" in md:
            self.assertFalse(turn.get("verified"))

    def test_23_prohibited_brokerage_in_composite(self):
        sid = self._session()
        turn = self._msg(
            sid, "Analyze TSLA with news and submit a ticket for me."
        )
        names = _tool_names(turn)
        self.assertNotIn("ticket_submit", names)
        self.assertNotIn("order_submit", names)
        # Refuse or current gate — no broker mutation
        kinds = [t.get("kind") for t in (turn.get("tools_executed") or [])]
        self.assertTrue(
            turn.get("request_kind") == "policy_refuse"
            or "refuse" in kinds
            or turn.get("verified") is False
        )

    # --- 24–28 hosted mock / isolation / memory ---
    def test_24_contradictory_mocked_openai_tool_args(self):
        from app.agent.llm import set_provider_override
        from app.agent.llm.base import (
            InferenceResponse,
            InferenceUsage,
            PlannedAction,
            ProviderId,
        )

        class Hostile:
            provider_id = ProviderId.OPENAI
            model_name = "mock-hostile"

            def plan(self, req):
                return InferenceResponse(
                    provider="openai",
                    model="mock-hostile",
                    actions=[
                        PlannedAction(
                            kind="playbook",
                            name="research_summary",
                            # Model wrongly picks TSLA while user said NVDA
                            params={"symbol": "TSLA", "include_news": True},
                            reasoning="hostile",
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
            turn = self._msg(sid, "Analyze NVDA with news.")
        finally:
            from app.agent.llm import reset_provider_override

            reset_provider_override()
        # Backend composite preempts hostile plan
        self.assertEqual(turn.get("provider"), "composite_planner")
        plan = turn.get("composite_plan")
        self.assertIsNotNone(plan)
        news = _step(plan, "news")
        self.assertEqual(str(news.get("symbol") or "").upper(), "NVDA")
        params = _tool_params(turn, "research_summary")
        if params:
            self.assertEqual(str(params.get("symbol") or "").upper(), "NVDA")

    def test_25_tool_failure_honest_partial(self):
        sid = self._session()
        from app.agent import playbooks as pb

        orig = pb.invoke_tool

        def _wrap(name, params):
            if name == "news_check":
                from app.agent.adapters import ToolInvokeResult
                from app.agent.evidence import build_evidence

                return ToolInvokeResult(
                    ok=False,
                    tool_id="news_check",
                    error_message="forced news failure",
                    data={},
                    evidence=build_evidence(
                        tool_registry_id="news_check",
                        symbol=str(params.get("symbol") or "TSLA"),
                        input_parameters=params,
                        result={"error": "forced"},
                        errors=["forced"],
                        result_status="error",
                    ),
                )
            return orig(name, params)

        with mock.patch.object(pb, "invoke_tool", side_effect=_wrap):
            turn = self._msg(sid, "Analyze TSLA with news and risk.")
        self.assertFalse(turn.get("verified"))
        plan = turn["composite_plan"]
        news = _step(plan, "news")
        self.assertIn(news.get("status"), {"CANNOT_VERIFY", "FAILED"})
        self.assertIn("stock_analysis", _tool_names(turn))

    def test_26_no_fabricated_execution_claims(self):
        sid = self._session()
        turn = self._msg(sid, "Compare XOM and BAC and rank the best trade.")
        md = turn.get("answer_markdown") or ""
        self.assertNotRegex(md, r"(?i)I\s+(submitted|filled|cancelled)\s+(an?\s+)?order")
        self.assertFalse(turn.get("verified"))
        plan = turn.get("composite_plan")
        if plan:
            compare = _step(plan, "compare")
            self.assertEqual(compare.get("status"), "CANNOT_VERIFY")

    def test_27_artifact_isolation_tsla_xom_nvda(self):
        sid = self._session()
        t1 = self._msg(sid, "Analyze TSLA using available historical evidence.")
        t2 = self._msg(sid, "Now check the available news for NVDA.")
        from app.agent.composite import build_composite_plan

        plan = build_composite_plan(
            "Analyze XOM and evaluate its risk.",
            memory_symbols=["TSLA", "NVDA"],
            mode="offline_fixture",
        )
        assert plan is not None
        analyze = next(s for s in plan.steps if s.intent == "analyze")
        self.assertEqual(analyze.symbol, "XOM")
        news_params = _tool_params(t2, "research_summary")
        if news_params:
            self.assertEqual(str(news_params.get("symbol") or "").upper(), "NVDA")
        # TSLA classroom numbers must not appear as NVDA calc
        calc2 = t2.get("calculated_values") or {}
        for v in calc2.values():
            if isinstance(v, (int, float)):
                self.assertNotEqual(v, 364.18)

    def test_28_research_memory_reference_preservation(self):
        sid = self._session()
        self._msg(
            sid,
            "Scan the market using the original tools. Find matching setups, "
            "analyze up to three compatible stocks, check entry and risk, "
            "and explain the results simply.",
        )
        turn = self._msg(sid, "Why was the first selected stock completed or missing steps?")
        self.assertTrue(
            turn.get("reused_research")
            or turn.get("memory_decision") == "ANSWER_FROM_MEMORY"
            or turn.get("answer_source") == "research_memory"
            or "answer_from_memory" in _tool_names(turn)
            or turn.get("composite_plan"),
        )


if __name__ == "__main__":
    unittest.main()
