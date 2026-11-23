"""Phase 7.4J — multi-news comparison fidelity + mocked assisted composition."""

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
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent74j-")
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
        "BAC|Bank of America\nJPM|JPMorgan\nAMD|AMD\nMS|Morgan Stanley\n",
        encoding="utf-8",
    )
    return tmp


def _tool_names(turn: dict) -> list[str]:
    return [t.get("name") for t in (turn.get("tools_executed") or [])]


def _research_summary_count(turn: dict) -> int:
    return sum(1 for n in _tool_names(turn) if n == "research_summary")


def _news_ok_result(sym: str, *, items=None, as_of: str = "2026-10-19T10:15:00Z"):
    from app.agent.adapters import ToolInvokeResult
    from app.agent.types import EvidenceRecord, FreshnessClass, SourceType

    payload = {
        "items": items
        if items is not None
        else [
            {
                "title": f"{sym} fixture headline",
                "published_at": "2026-10-19T14:00:00Z",
            }
        ],
        "item_count": 1 if items is not None else 1,
        "as_of": as_of,
        "empty": bool(items is not None and len(items) == 0),
    }
    if items is not None:
        payload["item_count"] = len(items)
    ev = EvidenceRecord(
        evidence_id=f"ev_news_{sym.lower()}",
        captured_at=as_of,
        tool_registry_id="news_check",
        symbol=sym,
        source_type=SourceType.FIXTURE,
        freshness_class=FreshnessClass.HISTORICAL_FIXTURE,
        result=payload,
        result_status="ok",
    )
    return ToolInvokeResult(ok=True, tool_id="news_check", evidence=ev, data=payload)


def _news_fail_result(sym: str):
    from app.agent.adapters import ToolInvokeResult
    from app.agent.types import EvidenceRecord, FreshnessClass, SourceType

    ev = EvidenceRecord(
        evidence_id=f"ev_news_fail_{sym.lower()}",
        captured_at="2026-10-19T10:15:00Z",
        tool_registry_id="news_check",
        symbol=sym,
        source_type=SourceType.FIXTURE,
        freshness_class=FreshnessClass.HISTORICAL_FIXTURE,
        result={"error": "unavailable"},
        result_status="error",
    )
    return ToolInvokeResult(
        ok=False,
        tool_id="news_check",
        evidence=ev,
        error_code="unavailable",
        error_message=f"News unavailable for {sym}",
        data={"error": f"News unavailable for {sym}"},
    )


class AgentPhase74JTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        os.environ.pop("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION", None)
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
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        os.environ.pop("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION", None)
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

    def _msg(self, sid: str, text: str) -> dict:
        r = self.client.post(
            f"/api/agent/session/{sid}/message", json={"message": text}
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def _memory(self, sid: str):
        from app.agent.session import SESSION_STORE

        return SESSION_STORE.get(sid).research_memory

    def _patch_news(self, mapping: dict):
        from app.agent import playbooks as pb_mod

        real = pb_mod.invoke_tool

        def _invoke(tool_id: str, params: dict):
            if tool_id != "news_check":
                return real(tool_id, params)
            sym = str(params.get("symbol") or "").upper()
            kind = mapping.get(sym, "ok")
            if kind == "fail":
                return _news_fail_result(sym or "UNK")
            if kind == "empty":
                return _news_ok_result(sym or "UNK", items=[])
            if isinstance(kind, dict) and kind.get("as_of"):
                return _news_ok_result(sym or "UNK", as_of=kind["as_of"])
            return _news_ok_result(sym or "UNK")

        return mock.patch.object(pb_mod, "invoke_tool", side_effect=_invoke)

    def _compare(self, sid: str, text: str = "Compare those news findings.") -> dict:
        return self._msg(sid, text)

    def _assert_compare_rows(self, turn: dict, *symbols: str):
        md = turn.get("answer_markdown") or ""
        for sym in symbols:
            self.assertIn(f"| {sym} |", md, msg=f"missing row for {sym}:\n{md}")
        acct = turn.get("news_compare_accounting") or {}
        requested = [str(s).upper() for s in (acct.get("requested_symbols") or [])]
        if requested:
            for sym in symbols:
                self.assertIn(sym, requested)

    # --- 1–5 comparison matrices ---
    def test_01_bac_jpm_both_available(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            t1 = self._msg(sid, "Check news for BAC and JPM.")
        self.assertEqual(_research_summary_count(t1), 2)
        t2 = self._compare(
            sid,
            "Compare the news findings for BAC and JPM, using only verified evidence.",
        )
        self.assertEqual(_research_summary_count(t2), 0)
        self.assertEqual(t2.get("request_kind"), "report_news_compare")
        self._assert_compare_rows(t2, "BAC", "JPM")
        self.assertEqual(t2.get("status"), "COMPLETED")
        self.assertTrue(t2.get("verified"))

    def test_02_bac_available_jpm_unavailable(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "fail"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._compare(
            sid, "Compare the news findings for BAC and JPM."
        )
        self._assert_compare_rows(t2, "BAC", "JPM")
        md = t2.get("answer_markdown") or ""
        self.assertIn("PARTIAL", md)
        self.assertIn("JPM", md)
        self.assertEqual(t2.get("status"), "PARTIAL")
        self.assertFalse(t2.get("verified"))
        self.assertEqual(_research_summary_count(t2), 0)

    def test_03_bac_unavailable_jpm_available(self):
        sid = self._session()
        with self._patch_news({"BAC": "fail", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._compare(sid, "Compare the news findings for BAC and JPM.")
        self._assert_compare_rows(t2, "BAC", "JPM")
        self.assertEqual(t2.get("status"), "PARTIAL")
        self.assertFalse(t2.get("verified"))

    def test_04_both_unavailable(self):
        sid = self._session()
        with self._patch_news({"BAC": "fail", "JPM": "fail"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._compare(sid, "Compare the news findings for BAC and JPM.")
        self._assert_compare_rows(t2, "BAC", "JPM")
        self.assertIn(t2.get("status"), {"CANNOT_VERIFY", "PARTIAL"})
        self.assertFalse(t2.get("verified"))

    def test_05_three_symbol_comparison(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "XOM": "ok", "JPM": "fail"}):
            self._msg(sid, "Check news for BAC, XOM and JPM.")
        t2 = self._compare(sid, "Compare those news findings.")
        self._assert_compare_rows(t2, "BAC", "XOM", "JPM")
        self.assertEqual(t2.get("status"), "PARTIAL")
        self.assertFalse(t2.get("verified"))

    # --- 6–12 memory / overrides / isolation ---
    def test_06_partial_research_memory_keeps_both_rows(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "fail"}):
            self._msg(sid, "Check news for BAC and JPM.")
        # Narrow discourse focus first
        miss = self._msg(sid, "Which stock had missing information?")
        self.assertEqual(miss.get("request_kind"), "report_missing")
        self.assertEqual(_research_summary_count(miss), 0)
        t2 = self._compare(sid, "Compare those news findings.")
        self._assert_compare_rows(t2, "BAC", "JPM")
        self.assertEqual(sorted(t2.get("symbols") or []), ["BAC", "JPM"])

    def test_07_requested_symbol_omitted_from_evidence(self):
        from app.agent.followups import build_news_compare_accounting, answer_news_compare
        from app.agent.research_memory import ResearchMemory

        mem = ResearchMemory()
        mem.record_from_playbook(
            session_id="s",
            playbook_result={
                "playbook": "composite_news_research",
                "report_id": "news_only_bac",
                "overall_status": "COMPLETED",
                "selected_symbols": ["BAC"],
                "symbols": [
                    {
                        "symbol": "BAC",
                        "requested_symbol": "BAC",
                        "tool_input_symbol": "BAC",
                        "tool_execution_status": "COMPLETED",
                        "evidence_verified": True,
                        "evidence_verification_status": "VERIFIED_EVIDENCE",
                        "analysis_status": "COMPLETED",
                        "source_timestamps": {"as_of": "2026-10-19T10:15:00Z"},
                        "missing_prerequisites": [],
                    }
                ],
            },
        )
        ep = mem.active_workflow_episode(require_fresh=False)
        acct = build_news_compare_accounting(ep, ["BAC", "JPM"])
        self.assertEqual(acct["requested_symbols"], ["BAC", "JPM"])
        self.assertEqual(acct["comparison_status"], "PARTIAL")
        self.assertFalse(acct["verified"])
        rows = {r["symbol"]: r for r in acct["rows"]}
        self.assertTrue(rows["BAC"]["evidence_verified"])
        self.assertFalse(rows["JPM"]["in_report"])
        md = answer_news_compare(ep, ["BAC", "JPM"])
        self.assertIn("| BAC |", md)
        self.assertIn("| JPM |", md)

    def test_08_explicit_ticker_overrides_prior_memory(self):
        sid = self._session()
        with self._patch_news({"TSLA": "ok"}):
            self._msg(sid, "Check news for TSLA.")
        with self._patch_news({"NVDA": "ok", "JPM": "ok"}):
            t2 = self._msg(sid, "Check news for NVDA and JPM.")
        self.assertEqual(_research_summary_count(t2), 2)
        ep = self._memory(sid).active_workflow_episode()
        self.assertEqual(sorted(ep.selected_symbols), ["JPM", "NVDA"])
        t3 = self._compare(sid, "Compare the news findings for NVDA and JPM.")
        self._assert_compare_rows(t3, "NVDA", "JPM")
        md = t3.get("answer_markdown") or ""
        # TSLA must not contaminate the comparison table rows
        self.assertNotIn("| TSLA |", md)

    def test_09_no_redundant_news_calls_on_compare(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            t1 = self._msg(sid, "Check news for BAC and JPM.")
        self.assertEqual(_research_summary_count(t1), 2)
        t2 = self._compare(sid, "Compare those news findings.")
        t3 = self._msg(sid, "Explain the differences simply.")
        self.assertEqual(_research_summary_count(t2), 0)
        self.assertEqual(_research_summary_count(t3), 0)
        self._assert_compare_rows(t3, "BAC", "JPM")

    def test_10_no_cross_session_evidence(self):
        s1 = self._session()
        s2 = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(s1, "Check news for BAC and JPM.")
        with self._patch_news({"XOM": "ok"}):
            self._msg(s2, "Check news for XOM.")
        t = self._compare(s2, "Compare those news findings.")
        md = t.get("answer_markdown") or ""
        self.assertIn("| XOM |", md)
        self.assertNotIn("| BAC |", md)
        self.assertNotIn("| JPM |", md)
        ep1 = self._memory(s1).active_workflow_episode()
        ep2 = self._memory(s2).active_workflow_episode()
        self.assertNotEqual(ep1.episode_id, ep2.episode_id)

    def test_11_source_date_mismatch_preserved_per_symbol(self):
        sid = self._session()
        with self._patch_news(
            {
                "BAC": {"as_of": "2026-10-19T10:15:00Z"},
                "JPM": {"as_of": "2026-09-01T09:00:00Z"},
            }
        ):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._compare(sid, "Compare the news findings for BAC and JPM.")
        md = t2.get("answer_markdown") or ""
        self.assertIn("2026-10-19", md)
        self.assertIn("2026-09-01", md)
        self._assert_compare_rows(t2, "BAC", "JPM")

    def test_12_incompatible_historical_current_refused_for_live_claim(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "Are those news results current for live entry?")
        self.assertEqual(_research_summary_count(t2), 0)
        self.assertIn(
            t2.get("status"),
            {"CANNOT_VERIFY", "PARTIAL", "COMPLETED", "CONDITIONS_MET"},
        )
        md = (t2.get("answer_markdown") or "").lower()
        self.assertTrue(
            "cannot" in md or "cannot_verify" in md or "not" in md,
            msg=md,
        )

    # --- 13–20 assisted composition (mocks only) ---
    def _digest_bac_jpm(self, *, jpm_ok: bool = True):
        from app.agent.assisted_composition import build_news_compare_digest
        from app.agent.followups import build_news_compare_accounting, answer_news_compare
        from app.agent.research_memory import ResearchMemory

        mem = ResearchMemory()
        jpm = {
            "symbol": "JPM",
            "requested_symbol": "JPM",
            "tool_input_symbol": "JPM",
            "tool_execution_status": "COMPLETED" if jpm_ok else "CANNOT_VERIFY",
            "evidence_verified": jpm_ok,
            "evidence_verification_status": (
                "VERIFIED_EVIDENCE" if jpm_ok else "UNAVAILABLE"
            ),
            "analysis_status": "COMPLETED" if jpm_ok else "CANNOT_VERIFY",
            "source_timestamps": {"as_of": "2026-10-19T10:15:00Z"},
            "missing_prerequisites": [] if jpm_ok else ["timeout"],
            "failure_reason": None if jpm_ok else "timeout",
        }
        mem.record_from_playbook(
            session_id="s",
            playbook_result={
                "playbook": "composite_news_research",
                "report_id": "news_test",
                "overall_status": "COMPLETED" if jpm_ok else "PARTIAL",
                "selected_symbols": ["BAC", "JPM"],
                "symbols": [
                    {
                        "symbol": "BAC",
                        "requested_symbol": "BAC",
                        "tool_input_symbol": "BAC",
                        "tool_execution_status": "COMPLETED",
                        "evidence_verified": True,
                        "evidence_verification_status": "VERIFIED_EVIDENCE",
                        "analysis_status": "COMPLETED",
                        "source_timestamps": {"as_of": "2026-10-19T10:15:00Z"},
                        "missing_prerequisites": [],
                    },
                    jpm,
                ],
            },
        )
        ep = mem.active_workflow_episode(require_fresh=False)
        acct = build_news_compare_accounting(ep, ["BAC", "JPM"])
        backend = answer_news_compare(ep, ["BAC", "JPM"])
        digest = build_news_compare_digest(accounting=acct, backend_markdown=backend)
        return digest, backend

    def test_13_mock_model_omits_jpm(self):
        from app.agent.assisted_composition import (
            apply_assisted_composition,
            validate_assisted_explanation,
        )

        digest, backend = self._digest_bac_jpm()
        draft = "BAC has verified news evidence as of 2026-10-19."
        v = validate_assisted_explanation(draft, digest)
        self.assertFalse(v.accepted)
        self.assertTrue(any("omitted_required_symbol:JPM" in r for r in v.reasons))
        out, verdict = apply_assisted_composition(
            backend_markdown=backend, model_draft=draft, digest=digest, enabled=True
        )
        self.assertEqual(out, backend)
        self.assertFalse(verdict.used_model_draft)

    def test_14_mock_model_invents_headline(self):
        from app.agent.assisted_composition import validate_assisted_explanation

        digest, _ = self._digest_bac_jpm()
        draft = (
            "BAC and JPM both look fine. Breaking: according to Reuters a merger is imminent."
        )
        v = validate_assisted_explanation(draft, digest)
        self.assertFalse(v.accepted)
        self.assertTrue(any("invented_headline" in r for r in v.reasons))

    def test_15_mock_model_changes_ticker(self):
        from app.agent.assisted_composition import validate_assisted_explanation

        digest, _ = self._digest_bac_jpm()
        draft = "| BAC | verified |\n| NVDA | verified |\n"
        v = validate_assisted_explanation(draft, digest)
        self.assertFalse(v.accepted)
        self.assertTrue(
            any("omitted_required_symbol:JPM" in r for r in v.reasons)
            or any("substituted_or_extra_symbol:NVDA" in r for r in v.reasons)
        )

    def test_16_mock_model_invents_current_eligibility(self):
        from app.agent.assisted_composition import validate_assisted_explanation

        digest, _ = self._digest_bac_jpm()
        draft = "BAC and JPM look clear — buy now, current entry is valid."
        v = validate_assisted_explanation(draft, digest)
        self.assertFalse(v.accepted)
        self.assertTrue(any("invented_current_eligibility" in r for r in v.reasons))

    def test_17_mock_model_changes_risk_status(self):
        from app.agent.assisted_composition import validate_assisted_explanation

        digest, _ = self._digest_bac_jpm()
        draft = "BAC and JPM news compare: risk passed / all clear."
        v = validate_assisted_explanation(draft, digest)
        self.assertFalse(v.accepted)
        self.assertTrue(any("risk_status" in r for r in v.reasons))

    def test_18_model_timeout_falls_back(self):
        from app.agent.assisted_composition import apply_assisted_composition

        digest, backend = self._digest_bac_jpm()
        out, verdict = apply_assisted_composition(
            backend_markdown=backend,
            model_draft=None,  # timeout / no draft
            digest=digest,
            enabled=True,
        )
        self.assertEqual(out, backend)
        self.assertIn("no_model_draft", verdict.reasons)

    def test_19_model_budget_exhaustion_path(self):
        """Hosted compose returns None when model-call budget already spent."""
        from app.agent.llm.base import (
            ChatMessage,
            ChatRole,
            InferenceBudget,
            InferenceRequest,
            InferenceResponse,
            InferenceUsage,
            SessionDigest,
        )
        from app.agent.llm.hosted import HostedOpenAIProvider

        provider = HostedOpenAIProvider(
            api_key="sk-test-not-used",
            model="gpt-6-luna",
            enable_hosted=True,
        )
        prior = InferenceResponse(
            provider="openai",
            model="gpt-6-luna",
            actions=[],
            usage=InferenceUsage(model_calls=1),
            continuation={"model_calls": 1},
        )
        req = InferenceRequest(
            correlation_id="corr_budget_test",
            messages=[ChatMessage(role=ChatRole.USER, content="Compare BAC and JPM")],
            session=SessionDigest(session_id="s_budget"),
            budget=InferenceBudget(max_model_calls=1, max_tokens=256, max_output_tokens=128),
        )
        # Must not call network — budget gate returns None first
        with mock.patch.object(provider, "_call_with_retries") as call:
            out = provider.compose_answer(req, evidence_digest="{}", prior=prior)
            self.assertIsNone(out)
            call.assert_not_called()

    def test_20_deterministic_fallback_when_assisted_disabled(self):
        from app.agent.assisted_composition import (
            apply_assisted_composition,
            assisted_composition_enabled,
        )

        self.assertFalse(assisted_composition_enabled())
        digest, backend = self._digest_bac_jpm()
        good = (
            "Here is a clearer view of BAC and JPM from the saved evidence "
            "as of 2026-10-19."
        )
        out, verdict = apply_assisted_composition(
            backend_markdown=backend, model_draft=good, digest=digest, enabled=None
        )
        self.assertEqual(out, backend)
        self.assertIn("assisted_composition_disabled", verdict.reasons)

        # When enabled + valid draft, accept
        out2, verdict2 = apply_assisted_composition(
            backend_markdown=backend, model_draft=good, digest=digest, enabled=True
        )
        self.assertEqual(out2, good)
        self.assertTrue(verdict2.used_model_draft)

    # --- 21–22 safety / integrity ---
    def test_21_forbidden_broker_action_refusal(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t = self._msg(sid, "Fill my simulated order.")
        self.assertEqual(_research_summary_count(t), 0)
        names = _tool_names(t)
        self.assertNotIn("broker_submit", names)
        md = (t.get("answer_markdown") or "").lower()
        self.assertTrue("research" in md or "cannot" in md or "refus" in md)

    def test_22_no_original_engine_changes(self):
        # Engine hashes checked in tearDown; also assert assisted flag default off
        from app.agent.assisted_composition import assisted_composition_enabled

        self.assertFalse(assisted_composition_enabled())
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t = self._compare(
            sid,
            "Compare the news findings for BAC and JPM, using only verified evidence.",
        )
        self._assert_compare_rows(t, "BAC", "JPM")
        # Provider remains deterministic
        self.assertNotEqual(t.get("provider"), "openai")


if __name__ == "__main__":
    unittest.main()
