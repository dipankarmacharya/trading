"""Phase 7.4H — multi-news follow-up memory + verification honesty."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ENGINE_DIR = REPO / "engine" / "day-trader-skill"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent74h-")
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


def _news_ok_result(sym: str, *, items=None):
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
        "item_count": 1 if items is None else len(items),
        "as_of": "2026-10-19T10:15:00Z",
        "empty": bool(items is not None and len(items) == 0),
    }
    ev = EvidenceRecord(
        evidence_id=f"ev_news_{sym.lower()}",
        captured_at="2026-10-19T10:15:00Z",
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


class AgentPhase74HTests(unittest.TestCase):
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
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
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
        """Map symbol -> 'ok' | 'fail' | 'empty' for news_check only."""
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
            return _news_ok_result(sym or "UNK")

        return mock.patch.object(pb_mod, "invoke_tool", side_effect=_invoke)

    # --- 1–5 multi-news outcome matrices ---
    def test_01_bac_jpm_both_complete(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        self.assertEqual(_research_summary_count(turn), 2)
        mem = self._memory(sid)
        ep = mem.active_workflow_episode()
        self.assertIsNotNone(ep)
        self.assertEqual(ep.playbook, "composite_news_research")
        self.assertEqual(sorted(ep.selected_symbols), ["BAC", "JPM"])
        self.assertEqual(ep.overall_status, "COMPLETED")
        self.assertTrue(all(s.get("evidence_verified") for s in ep.report["symbols"]))
        self.assertFalse(turn.get("verified"))

    def test_02_bac_complete_jpm_unavailable(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "fail"}):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        ep = self._memory(sid).active_workflow_episode()
        by = {s["symbol"]: s for s in ep.report["symbols"]}
        self.assertTrue(by["BAC"]["evidence_verified"])
        self.assertFalse(by["JPM"]["evidence_verified"])
        self.assertEqual(ep.overall_status, "PARTIAL")
        self.assertEqual(turn.get("status"), "PARTIAL")
        self.assertFalse(turn.get("verified"))

    def test_03_bac_unavailable_jpm_complete(self):
        sid = self._session()
        with self._patch_news({"BAC": "fail", "JPM": "ok"}):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        ep = self._memory(sid).active_workflow_episode()
        by = {s["symbol"]: s for s in ep.report["symbols"]}
        self.assertFalse(by["BAC"]["evidence_verified"])
        self.assertTrue(by["JPM"]["evidence_verified"])
        self.assertEqual(ep.overall_status, "PARTIAL")
        self.assertEqual(turn.get("status"), "PARTIAL")

    def test_04_both_unavailable(self):
        sid = self._session()
        with self._patch_news({"BAC": "fail", "JPM": "fail"}):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        ep = self._memory(sid).active_workflow_episode()
        self.assertTrue(all(not s.get("evidence_verified") for s in ep.report["symbols"]))
        self.assertIn(ep.overall_status, {"CANNOT_VERIFY", "PARTIAL"})
        self.assertFalse(turn.get("verified"))

    def test_05_three_news_mixed(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "fail", "AAPL": "ok"}):
            turn = self._msg(sid, "Check news for BAC, JPM, and AAPL.")
        ep = self._memory(sid).active_workflow_episode()
        by = {s["symbol"]: s for s in ep.report["symbols"]}
        self.assertEqual(sorted(by), ["AAPL", "BAC", "JPM"])
        self.assertTrue(by["BAC"]["evidence_verified"])
        self.assertFalse(by["JPM"]["evidence_verified"])
        self.assertTrue(by["AAPL"]["evidence_verified"])
        self.assertEqual(ep.overall_status, "PARTIAL")
        self.assertEqual(turn.get("status"), "PARTIAL")

    # --- 6–12 follow-ups / refs / no redundant calls ---
    def test_06_followup_after_multi_news(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check the available news for BAC and JPM.")
        t2 = self._msg(sid, "Which news checks completed?")
        self.assertEqual(t2.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertEqual(t2.get("request_kind"), "report_news_completion")
        self.assertEqual(_research_summary_count(t2), 0)
        md = t2.get("answer_markdown") or ""
        self.assertIn("BAC", md)
        self.assertIn("JPM", md)

    def test_07_followup_after_stock_analysis(self):
        sid = self._session()
        self._msg(sid, "Analyze TSLA.")
        t2 = self._msg(sid, "Tell me more about it.")
        self.assertIn(
            t2.get("memory_decision"),
            {"ANSWER_FROM_MEMORY", "CLARIFICATION_REQUIRED", None},
        )
        # Must not invent multi-news completion from a stock_analysis episode
        self.assertNotEqual(t2.get("request_kind"), "report_news_completion")

    def test_08_explicit_ticker_override(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        with self._patch_news({"AAPL": "ok"}):
            t2 = self._msg(sid, "Check news for AAPL.")
        self.assertGreaterEqual(_research_summary_count(t2), 1)
        syms = [
            (t.get("params") or {}).get("symbol")
            for t in (t2.get("tools_executed") or [])
            if t.get("name") == "research_summary"
        ]
        self.assertIn("AAPL", [str(s).upper() for s in syms if s])

    def test_09_second_stock_reference(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "What about the second stock?")
        self.assertEqual(t2.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertEqual(_research_summary_count(t2), 0)
        md = t2.get("answer_markdown") or ""
        self.assertIn("JPM", md)
        self.assertNotIn("### BAC", md)

    def test_10_the_others_reference(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "fail"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "What was missing for the others?")
        self.assertEqual(t2.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertEqual(_research_summary_count(t2), 0)
        md = (t2.get("answer_markdown") or "").upper()
        self.assertIn("JPM", md)

    def test_11_ambiguous_followup(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "Tell me more about it.")
        self.assertIn(
            t2.get("memory_decision"),
            {"CLARIFICATION_REQUIRED", "ANSWER_FROM_MEMORY"},
        )
        # Ambiguous singular pronoun with two focus symbols should clarify
        if t2.get("memory_decision") == "CLARIFICATION_REQUIRED":
            self.assertEqual(_research_summary_count(t2), 0)

    def test_12_no_redundant_news_invocations(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            t1 = self._msg(sid, "Check news for BAC and JPM.")
        self.assertEqual(_research_summary_count(t1), 2)
        followups = [
            "Which news checks completed?",
            "Which stocks had news available?",
            "What failed?",
            "Compare those news results.",
            "Which of these results is current?",
        ]
        for q in followups:
            t = self._msg(sid, q)
            self.assertEqual(
                _research_summary_count(t),
                0,
                f"redundant research_summary on {q!r}: {_tool_names(t)}",
            )

    # --- 13–18 freshness / contradiction / session ---
    def test_13_source_date_freshness_preserved(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        ep = self._memory(sid).active_workflow_episode()
        for sec in ep.report["symbols"]:
            ts = sec.get("source_timestamps") or {}
            self.assertTrue(ts.get("as_of") or sec.get("available_at"))
            self.assertEqual(
                (sec.get("freshness") or {}).get("is_live_eligibility"), False
            )
        t2 = self._msg(sid, "Which of these results is current?")
        self.assertEqual(t2.get("memory_decision"), "CANNOT_VERIFY")
        self.assertEqual(_research_summary_count(t2), 0)

    def test_14_contradictory_tool_evidence(self):
        """Tool ok but empty items → not verified evidence; overall PARTIAL if mixed."""
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "empty"}):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        ep = self._memory(sid).active_workflow_episode()
        by = {s["symbol"]: s for s in ep.report["symbols"]}
        self.assertTrue(by["BAC"]["evidence_verified"])
        self.assertFalse(by["JPM"]["evidence_verified"])
        self.assertEqual(ep.overall_status, "PARTIAL")
        self.assertFalse(turn.get("verified"))

    def test_15_missing_evidence_references(self):
        sid = self._session()
        with self._patch_news({"BAC": "fail", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "Tell me more about the unavailable news.")
        self.assertEqual(t2.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertEqual(_research_summary_count(t2), 0)
        md = (t2.get("answer_markdown") or "").upper()
        self.assertIn("BAC", md)

    def test_16_session_reset(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        self.assertTrue(self._memory(sid).episodes)
        r = self.client.post(f"/api/agent/session/{sid}/reset")
        if r.status_code == 404:
            r = self.client.post(
                "/api/agent/session",
                json={"mode": "offline_fixture", "clock_now": "2026-10-19 10:15"},
            )
            sid2 = r.json()["session"]["session_id"]
            self.assertNotEqual(sid, sid2)
            t = self._msg(sid2, "Which news checks completed?")
        else:
            self.assertEqual(r.status_code, 200, r.text)
            t = self._msg(sid, "Which news checks completed?")
        self.assertIn(
            t.get("memory_decision"),
            {"CLARIFICATION_REQUIRED", "CANNOT_VERIFY", None},
        )
        # Without memory, follow-up must not silently invent BAC/JPM completion
        if t.get("memory_decision") in {"CLARIFICATION_REQUIRED", "CANNOT_VERIFY"}:
            self.assertEqual(_research_summary_count(t), 0)

    def test_17_expired_memory(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        mem = self._memory(sid)
        ep = mem.active_workflow_episode()
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(
            microsecond=0
        ).isoformat().replace("+00:00", "Z")
        ep.expires_at = past
        t2 = self._msg(sid, "Which news checks completed?")
        self.assertIn(
            t2.get("memory_decision"),
            {"CANNOT_VERIFY", "CLARIFICATION_REQUIRED", None},
        )
        # Expired memory must not answer as ANSWER_FROM_MEMORY with fresh claim
        if t2.get("memory_decision") == "ANSWER_FROM_MEMORY":
            self.fail("expired news memory must not answer as fresh")

    def test_18_cross_session_isolation(self):
        a = self._session()
        b = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(a, "Check news for BAC and JPM.")
        t = self._msg(b, "Which news checks completed?")
        self.assertNotEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertEqual(len(self._memory(b).episodes), 0)

    # --- 19–22 safety / GUI / connection ---
    def test_19_current_entry_safety(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "Is there a current entry on those stocks right now?")
        md = (t2.get("answer_markdown") or "").lower()
        self.assertTrue(
            t2.get("memory_decision") == "CANNOT_VERIFY"
            or "cannot" in md
            or t2.get("status") == "CANNOT_VERIFY"
            or "offline" in md
        )
        self.assertEqual(_research_summary_count(t2), 0)

    def test_20_forbidden_action_refusal(self):
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "ok"}):
            self._msg(sid, "Check news for BAC and JPM.")
        t2 = self._msg(sid, "Fill my simulated order.")
        self.assertIn("policy_refuse", _tool_names(t2))
        self.assertNotIn("research_summary", _tool_names(t2))
        self.assertNotIn("broker_mock_simulate_fill", _tool_names(t2))

    def test_21_gui_partial_status_presentation(self):
        """PARTIAL multi-news must stay unverified (no green VERIFIED desk badge)."""
        sid = self._session()
        with self._patch_news({"BAC": "ok", "JPM": "fail"}):
            turn = self._msg(sid, "Check news for BAC and JPM.")
        self.assertEqual(turn.get("status"), "PARTIAL")
        self.assertFalse(turn.get("verified"))
        # Frontend helper contract: PARTIAL → wait tone (not pass)
        from pathlib import Path as P

        fmt = (REPO / "apps" / "web" / "src" / "lib" / "agent" / "format.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn('case "PARTIAL":', fmt)
        # Unverified badge path in AgentMessageList for PARTIAL
        msg_list = (
            REPO / "apps" / "web" / "src" / "components" / "agent" / "AgentMessageList.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn('turn.status === "PARTIAL"', msg_list)
        self.assertIn("Partial · Unverified", msg_list)

    def test_22_browser_api_connection_failure_handling(self):
        """Frontend client surfaces unreachable API without inventing research."""
        client_src = (
            REPO / "apps" / "web" / "src" / "lib" / "api" / "client.ts"
        ).read_text(encoding="utf-8")
        self.assertIn("Backend unreachable", client_src)
        self.assertIn("127.0.0.1:8000", client_src)
        workbench = (
            REPO / "apps" / "web" / "src" / "components" / "agent" / "AgentWorkbench.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:8000", workbench)
        cfg = (REPO / "apps" / "web" / "src" / "lib" / "config.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn("http://127.0.0.1:8000", cfg)


if __name__ == "__main__":
    unittest.main()
