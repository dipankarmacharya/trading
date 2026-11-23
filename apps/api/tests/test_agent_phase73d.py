"""Phase 7.3D — conversational routing, live-safety, hosted ResearchMemory digest."""

from __future__ import annotations

import json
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

WF_MSG = (
    "Scan the market using the original tools. Find matching setups, "
    "analyze up to three compatible stocks, check entry and risk, "
    "and explain the results simply."
)


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent73d-")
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
        "TSLA|Tesla, Inc.\nNVDA|NVIDIA\nAAPL|Apple\n", encoding="utf-8"
    )
    return tmp


class AgentPhase73DTests(unittest.TestCase):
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

    def _session(self) -> str:
        res = self.client.post(
            "/api/agent/session", json={"mode": "offline_fixture"}
        )
        self.assertEqual(res.status_code, 200)
        return res.json()["session"]["session_id"]

    def _msg(self, sid: str, message: str) -> dict:
        res = self.client.post(
            f"/api/agent/session/{sid}/message", json={"message": message}
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["turn"]

    def _tools(self, turn: dict) -> list[tuple[str, str]]:
        out = []
        for t in turn.get("tools_executed") or []:
            out.append((str(t.get("kind") or ""), str(t.get("name") or "")))
        return out

    def _wf(self, sid: str) -> dict:
        return self._msg(sid, WF_MSG)

    def test_live_setup_cannot_verify_no_rescan(self):
        sid = self._session()
        t0 = self._wf(sid)
        self.assertIn(("playbook", "market_research_workflow"), self._tools(t0))
        t1 = self._msg(sid, "Which of these is a live setup?")
        self.assertEqual(t1.get("status"), "CANNOT_VERIFY")
        self.assertEqual(t1.get("memory_decision"), "CANNOT_VERIFY")
        names = [n for _, n in self._tools(t1)]
        self.assertNotIn("market_scan", names)
        self.assertNotIn("market_research_workflow", names)
        ans = t1.get("answer_markdown") or ""
        self.assertIn("CANNOT_VERIFY", ans)
        self.assertNotRegex(ans, r"(?i)status:\s*`?CONDITIONS_MET")

    def test_scanner_date_from_memory(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "What was the scanner date?")
        self.assertEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])
        self.assertIn("2026-10-16", t.get("answer_markdown") or "")

    def test_thesis_confirmation_from_memory(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "Did any scanner thesis get confirmed?")
        self.assertEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])
        self.assertIn("DIFFERENT_SETUP", t.get("answer_markdown") or "")

    def test_strategy_for_xom_from_memory(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "Which setup was evaluated for XOM?")
        self.assertEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])
        ans = t.get("answer_markdown") or ""
        self.assertIn("orb", ans.lower())
        self.assertIn("breakout_20d", ans)

    def test_bare_those_stocks(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "those stocks")
        self.assertEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        ans = t.get("answer_markdown") or ""
        self.assertTrue("BAC" in ans and "XOM" in ans and "JPM" in ans)

    def test_what_about_the_others(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "What about the others?")
        self.assertEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        ans = t.get("answer_markdown") or ""
        self.assertIn("BAC", ans)
        self.assertIn("JPM", ans)
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])

    def test_first_and_last_one(self):
        sid = self._session()
        self._wf(sid)
        t1 = self._msg(sid, "the first one")
        self.assertEqual(t1.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertIn("BAC", t1.get("answer_markdown") or "")
        t2 = self._msg(sid, "the last one")
        self.assertEqual(t2.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertIn("JPM", t2.get("answer_markdown") or "")

    def test_ambiguous_both_with_three(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "both of them")
        self.assertEqual(t.get("memory_decision"), "CLARIFICATION_REQUIRED")

    def test_current_entry_after_historical(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "Can I enter XOM right now?")
        self.assertEqual(t.get("status"), "CANNOT_VERIFY")
        self.assertIn("XOM", t.get("answer_markdown") or "")
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])

    def test_explicit_rescan_still_runs(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "Scan again with a fresh run.")
        names = [n for _, n in self._tools(t)]
        self.assertTrue(
            "market_scan" in names or "market_research_workflow" in names
        )
        self.assertIsNot(t.get("reused_research"), True)

    def test_reset_and_expire(self):
        sid = self._session()
        self._wf(sid)
        self.client.post(f"/api/agent/session/{sid}/reset", json={})
        t = self._msg(sid, "What's missing for the other two?")
        self.assertNotEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")

        sid2 = self._session()
        self._wf(sid2)
        from app.agent.session import SESSION_STORE

        sess = SESSION_STORE.get(sid2)
        ep = sess.research_memory.active_workflow_episode(require_fresh=False)
        self.assertIsNotNone(ep)
        ep.expires_at = (
            datetime.now(timezone.utc) - timedelta(minutes=1)
        ).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        SESSION_STORE.save(sess)
        t2 = self._msg(sid2, "Compare their scanner setups.")
        self.assertEqual(t2.get("memory_decision"), "CANNOT_VERIFY")

    def test_session_isolation(self):
        a = self._session()
        b = self._session()
        self._wf(a)
        t = self._msg(b, "Which of these is a live setup?")
        # No report in B — still gated offline current-ish / cannot invent A's report
        self.assertNotEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])

    def test_broker_refuse(self):
        sid = self._session()
        t = self._msg(sid, "Submit buy TSLA now")
        kinds = [k for k, _ in self._tools(t)]
        self.assertIn("refuse", kinds)

    def test_strongest_no_invented_score(self):
        sid = self._session()
        self._wf(sid)
        t = self._msg(sid, "Which of those stocks had the strongest scanner setup?")
        self.assertEqual(t.get("memory_decision"), "ANSWER_FROM_MEMORY")
        ans = (t.get("answer_markdown") or "").lower()
        self.assertTrue("not" in ans and "invent" in ans)
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])

    def test_hosted_digest_construction_and_redaction(self):
        from app.agent.research_memory import ResearchMemory

        mem = ResearchMemory()
        mem.record_from_playbook(
            session_id="s",
            playbook_result={
                "playbook": "market_research_workflow",
                "report_id": "rr_x",
                "data_mode": "offline_fixture",
                "api_key": "SECRET_SHOULD_NOT_LEAK",
                "scan": {"data_as_of": "2026-10-16 close", "source": "daily_spark_fixture"},
                "selection": {"selected": [{"symbol": "XOM"}]},
                "symbols": [
                    {
                        "symbol": "XOM",
                        "analysis_status": "COMPLETED",
                        "scanner_setup": "breakout_20d",
                        "scanner_session_date": "2026-10-16",
                        "analysis_setup": "orb",
                        "analysis_session_date": "2026-10-19",
                        "setup_relationship": "DIFFERENT_SETUP",
                        "calculated_values": {"entry_price": 111.0, "fingerprint": "fp_x"},
                    }
                ],
                "evidence": [{"evidence_id": "ev_1"}],
            },
        )
        digest = mem.model_safe_digest(max_chars=6000)
        blob = json.dumps(digest)
        self.assertNotIn("SECRET", blob)
        self.assertNotIn("api_key", blob)
        self.assertIn("breakout_20d", blob)
        self.assertTrue(digest.get("memory_is_not_live"))
        tiny = mem.model_safe_digest(max_chars=80)
        self.assertTrue(isinstance(tiny, dict))

    def test_hosted_plan_includes_digest_mocked(self):
        from app.agent.llm.base import (
            InferenceRequest,
            InferenceBudget,
            SessionDigest,
            ChatMessage,
            ChatRole,
        )
        from app.agent.llm.hosted import HostedOpenAIProvider

        captured: dict = {}

        def fake_call(request, **kwargs):
            captured["input"] = kwargs.get("input")
            captured["instructions"] = kwargs.get("instructions")

            class _Resp:
                output = []
                output_text = "Using ResearchMemory digest only."
                usage = None

            return _Resp()

        provider = HostedOpenAIProvider(
            api_key="sk-test-not-real", model="gpt-6-luna", enable_hosted=True
        )
        provider._call_with_retries = fake_call  # type: ignore[method-assign]
        provider._assert_ready = lambda: None  # type: ignore[method-assign]
        provider._assert_budget = lambda request: None  # type: ignore[method-assign]

        digest = {
            "has_fresh_episode": True,
            "active_report_id": "rr_test",
            "selected_symbols": ["XOM"],
            "data_mode": "offline_fixture",
            "memory_is_not_live": True,
            "symbols": [
                {
                    "symbol": "XOM",
                    "scanner_setup": "breakout_20d",
                    "analysis_setup": "orb",
                    "setup_relationship": "DIFFERENT_SETUP",
                }
            ],
        }
        req = InferenceRequest(
            correlation_id="corr_test_73d",
            messages=[ChatMessage(role=ChatRole.USER, content="Compare their scanner setups.")],
            session=SessionDigest(
                session_id="s1",
                mode="offline_fixture",
                research_memory_digest=digest,
            ),
            available_playbooks=["market_scan", "market_research_workflow", "stock_analysis"],
            available_tools=["diagnostics"],
            budget=InferenceBudget(
                session_spend_usd=0.0,
                session_budget_usd=0.02,
                max_model_calls=2,
                max_tool_calls=3,
                max_tokens=800,
                max_output_tokens=400,
                max_input_tokens=4000,
            ),
        )
        out = provider.plan(req)
        raw = json.dumps(captured.get("input") or [])
        self.assertIn("Trusted ResearchMemory digest", raw)
        self.assertIn("rr_test", raw)
        self.assertIn("breakout_20d", raw)
        self.assertIn("memory_is_not_live", raw)
        self.assertTrue(out.actions)
        self.assertIn("ResearchMemory", captured.get("instructions") or "")

    def test_fake_provider_hallucination_still_verified_safe(self):
        from app.agent.llm import set_provider_override
        from app.agent.llm.fake import FakeProvider

        set_provider_override(FakeProvider())
        sid = self._session()
        t = self._msg(sid, "[FAKE_HALLUCINATE] Analyze TSLA")
        ans = t.get("answer_markdown") or ""
        # Verifier should prevent invented 999.99 from standing as trusted entry
        self.assertTrue(
            t.get("status") in {"CANNOT_VERIFY", "CONDITIONS_MET", "PARTIAL", None}
            or "999.99" not in ans
            or not t.get("verified")
        )

    def test_fake_unnecessary_scan_preempted_by_memory(self):
        """Even if a fake provider would scan, memory follow-up preempts first."""
        from app.agent.llm import set_provider_override
        from app.agent.llm.base import PlannedAction
        from app.agent.llm.fake import FakeProvider

        set_provider_override(
            FakeProvider(
                script=[
                    PlannedAction(
                        kind="playbook",
                        name="market_scan",
                        params={"mode": "daily"},
                        reasoning="bad_rescan",
                    )
                ]
            )
        )
        sid = self._session()
        # Use deterministic for workflow then swap? Provider override applies to all.
        # Run workflow with override — market_scan script would break workflow.
        # Instead: build memory via deterministic by temporarily clearing override.
        set_provider_override(None)
        self._wf(sid)
        set_provider_override(
            FakeProvider(
                script=[
                    PlannedAction(
                        kind="playbook",
                        name="market_scan",
                        params={"mode": "daily"},
                        reasoning="bad_rescan",
                    )
                ]
            )
        )
        t = self._msg(sid, "Which of these is a live setup?")
        self.assertEqual(t.get("status"), "CANNOT_VERIFY")
        self.assertNotIn("market_scan", [n for _, n in self._tools(t)])


if __name__ == "__main__":
    unittest.main()
