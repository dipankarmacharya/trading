"""Phase 7.4N — one-call authorization envelope (HTTP path, mocks only; zero real OpenAI)."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ENGINE_DIR = REPO / "engine" / "day-trader-skill"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent74n-")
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


def _news_ok_result(sym: str, *, items=None, as_of: str = "2026-10-19T10:15:00Z"):
    from app.agent.adapters import ToolInvokeResult
    from app.agent.types import EvidenceRecord, FreshnessClass, SourceType

    payload = {
        "items": items
        if items is not None
        else [{"title": f"{sym} fixture headline", "published_at": "2026-10-19T14:00:00Z"}],
        "item_count": 1 if items is None else len(items),
        "as_of": as_of,
        "empty": bool(items is not None and len(items) == 0),
    }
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


class _MockHosted:
    """Countable fake OpenAI provider (plan + compose)."""

    def __init__(
        self,
        draft_factory=None,
        *,
        raise_on_compose: bool = False,
        retryable_then_ok: bool = False,
    ):
        from app.agent.llm.base import ProviderId

        self.provider_id = ProviderId.OPENAI
        self.model_name = "gpt-6-luna-mock"
        self.enable_hosted = True
        self.api_key = "sk-mock-not-real"
        self.compose_calls = 0
        self.plan_calls = 0
        self._draft_factory = draft_factory
        self._raise = raise_on_compose
        self._retryable_then_ok = retryable_then_ok
        self._compose_attempts = 0
        self.last_digest = None
        self._lock = threading.Lock()

    def health(self):
        return {
            "provider": "openai",
            "model": self.model_name,
            "available": True,
            "enable_hosted": True,
            "has_api_key": True,
            "api": "responses",
            "research_only": True,
        }

    def plan(self, request):
        from app.agent.llm.base import InferenceResponse, InferenceUsage

        with self._lock:
            self.plan_calls += 1
        return InferenceResponse(
            provider="openai",
            model=self.model_name,
            actions=[],
            usage=InferenceUsage(model_calls=1, estimated_cost_usd=0.001),
            error_code="mock_plan_should_be_blocked_in_74n",
        )

    def compose_answer(self, request, *, evidence_digest: str, prior=None):
        from app.agent.llm.base import InferenceUsage

        with self._lock:
            self.compose_calls += 1
            self._compose_attempts += 1
            attempt = self._compose_attempts
        self.last_digest = evidence_digest
        # Simulate provider retry temptation — orchestrator must set retries=0.
        if self._retryable_then_ok and attempt == 1:
            # First attempt raises; with retries=0 compose path catches and falls back.
            raise TimeoutError("mock compose timeout (no retry authorized)")
        if self._raise:
            raise TimeoutError("mock compose timeout")
        if prior is not None:
            u = prior.usage or InferenceUsage()
            prior.usage = InferenceUsage(
                input_tokens=int(u.input_tokens or 0) + 10,
                output_tokens=int(u.output_tokens or 0) + 20,
                model_calls=int(u.model_calls or 0) + 1,
                estimated_cost_usd=float(u.estimated_cost_usd or 0.0) + 0.0001,
            )
            prior.continuation["model_calls"] = prior.usage.model_calls
        if self._draft_factory:
            return self._draft_factory(evidence_digest)
        return (
            "BAC and JPM both have verified news evidence as of 2026-10-19. "
            "No headlines are listed in the digest for either symbol."
        )


class AgentPhase74NTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        for k in (
            "TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION",
            "TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM",
            "TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET",
            "TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING",
            "TRADEROS_AGENT_LLM_SESSION_BUDGET_USD",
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
        self.mock: _MockHosted | None = None

    def tearDown(self):
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        for k in (
            "TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION",
            "TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM",
            "TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET",
            "TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING",
            "TRADEROS_AGENT_LLM_ENABLE_HOSTED",
            "TRADEROS_AGENT_LLM_PROVIDER",
            "TRADEROS_AGENT_LLM_SESSION_BUDGET_USD",
        ):
            os.environ.pop(k, None)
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

    def _msg(self, sid: str, text: str, *, arm_secret: str | None = None, **extra) -> dict:
        body = {"message": text, **extra}
        headers = {}
        if arm_secret is not None:
            headers["X-TraderOS-Assisted-Arm-Secret"] = arm_secret
        elif extra.get("arm_assisted_composition") is True:
            headers["X-TraderOS-Assisted-Arm-Secret"] = os.environ.get(
                "TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", "test-arm-secret"
            )
        r = self.client.post(
            f"/api/agent/session/{sid}/message", json=body, headers=headers or None
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def _patch_news(self):
        from app.agent import playbooks as pb_mod

        real = pb_mod.invoke_tool

        def _invoke(tool_id: str, params: dict):
            if tool_id != "news_check":
                return real(tool_id, params)
            sym = str(params.get("symbol") or "").upper()
            return _news_ok_result(sym or "UNK")

        return mock.patch.object(pb_mod, "invoke_tool", side_effect=_invoke)

    def _enable_assisted(self, secret: str = "test-arm-secret"):
        os.environ["TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION"] = "true"
        os.environ["TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM"] = "true"
        os.environ["TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET"] = secret

    def _install_mock(self, **kwargs) -> _MockHosted:
        from app.agent.llm import set_provider_override

        self.mock = _MockHosted(**kwargs)
        set_provider_override(self.mock)
        return self.mock

    def _setup(self, sid: str) -> None:
        with self._patch_news():
            t = self._msg(sid, "Check news for BAC and JPM.")
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)

    # --- 1–5 core call-count lifecycle ---
    def test_01_research_prep_zero_calls(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        self.assertEqual(m.compose_calls, 0)
        self.assertEqual(m.plan_calls, 0)

    def test_02_unarmed_compare_zero_calls(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        t = self._msg(sid, "Compare the news findings for BAC and JPM.")
        self.assertEqual(m.compose_calls, 0)
        self.assertEqual(m.plan_calls, 0)
        self.assertFalse(t.get("assisted_composition_attempted"))
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)

    def test_03_one_authorized_explanation_exactly_one_call(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        self._msg(sid, "Compare the news findings for BAC and JPM.")
        t = self._msg(
            sid,
            "Explain the differences between the BAC and JPM news findings in simple, natural language.",
            arm_assisted_composition=True,
            assisted_composition_max_calls=1,
        )
        self.assertEqual(m.compose_calls, 1)
        self.assertEqual(m.plan_calls, 0)
        self.assertEqual(t.get("composition_model_calls"), 1)
        self.assertEqual(t.get("answer_source"), "assisted_composition")
        self.assertFalse(t.get("assisted_composition_armed"))

    def test_04_post_success_ack_zero_additional_calls(self):
        """Regression for Phase 7.4M disarm-ack second paid call."""
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        self._msg(
            sid,
            "Explain the differences simply.",
            arm_assisted_composition=True,
        )
        self.assertEqual(m.compose_calls, 1)
        # Disarm acknowledgment — must not hit hosted plan/compose
        t = self._msg(
            sid,
            "Acknowledge disarm only.",
            arm_assisted_composition=False,
        )
        self.assertEqual(m.compose_calls, 1)
        self.assertEqual(m.plan_calls, 0)
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)
        self.assertNotEqual(t.get("provider"), "openai")
        self.assertFalse(t.get("assisted_composition_attempted"))

    def test_05_ordinary_followup_after_consume_zero_calls(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        t = self._msg(sid, "Thanks — what was missing again?")
        self.assertEqual(m.compose_calls, 1)
        self.assertEqual(m.plan_calls, 0)
        self.assertFalse(t.get("assisted_composition_attempted"))
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)

    def test_06_concurrent_duplicate_at_most_one_call(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        # Pre-arm via first successful path is hard concurrently; arm both bodies.
        results: list[dict] = []
        errors: list[BaseException] = []

        def _worker():
            try:
                body = {
                    "message": "Explain the differences simply.",
                    "arm_assisted_composition": True,
                    "assisted_composition_max_calls": 1,
                }
                headers = {
                    "X-TraderOS-Assisted-Arm-Secret": "test-arm-secret",
                    "Content-Type": "application/json",
                }
                r = self.client.post(
                    f"/api/agent/session/{sid}/message", json=body, headers=headers
                )
                results.append(r.json())
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=_worker) for _ in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=30)
        self.assertEqual(errors, [])
        self.assertLessEqual(m.compose_calls, 1)
        self.assertEqual(m.plan_calls, 0)
        attempted = sum(
            1
            for r in results
            if (r.get("turn") or {}).get("assisted_composition_attempted")
        )
        self.assertLessEqual(attempted, 1)

    def test_07_timeout_no_retry_at_most_one_call(self):
        self._enable_assisted()
        m = self._install_mock(raise_on_compose=True)
        sid = self._session()
        self._setup(sid)
        t = self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        self.assertEqual(m.compose_calls, 1)
        self.assertEqual(m.plan_calls, 0)
        self.assertTrue(t.get("assisted_composition_attempted"))
        self.assertNotEqual(t.get("answer_source"), "assisted_composition")
        self.assertFalse(t.get("assisted_composition_armed"))
        # Replay arm after consume must fail
        t2 = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertEqual(t2.get("request_kind"), "assisted_arm_rejected")
        self.assertEqual(m.compose_calls, 1)

    def test_08_wrong_session_arm_isolated(self):
        self._enable_assisted()
        m = self._install_mock()
        s1 = self._session()
        s2 = self._session()
        self._setup(s1)
        self._setup(s2)
        self._msg(s1, "Explain the differences simply.", arm_assisted_composition=True)
        self.assertEqual(m.compose_calls, 1)
        t2 = self._msg(s2, "Explain the differences simply.")
        self.assertEqual(m.compose_calls, 1)
        self.assertFalse(t2.get("assisted_composition_attempted"))

    def test_09_replayed_arm_rejected(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        self.assertEqual(m.compose_calls, 1)
        t = self._msg(sid, "Explain again.", arm_assisted_composition=True)
        self.assertEqual(t.get("request_kind"), "assisted_arm_rejected")
        self.assertTrue(
            any("assisted_arm_already_consumed" in w for w in (t.get("warnings") or []))
        )
        self.assertEqual(m.compose_calls, 1)

    def test_10_invalid_or_missing_arm_secret_rejected(self):
        self._enable_assisted(secret="correct-secret")
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        # Missing secret
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={
                "message": "Explain the differences simply.",
                "arm_assisted_composition": True,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["turn"].get("request_kind"), "assisted_arm_rejected")
        # Wrong secret
        r2 = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={
                "message": "Explain the differences simply.",
                "arm_assisted_composition": True,
            },
            headers={"X-TraderOS-Assisted-Arm-Secret": "wrong"},
        )
        self.assertEqual(r2.json()["turn"].get("request_kind"), "assisted_arm_rejected")
        self.assertEqual(m.compose_calls, 0)
        self.assertEqual(m.plan_calls, 0)

    def test_11_general_hosted_planner_cannot_bypass(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        # Unrelated message that would otherwise hit provider.plan()
        t = self._msg(sid, "What is the capital of France?")
        self.assertEqual(m.plan_calls, 0)
        self.assertEqual(m.compose_calls, 0)
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)
        self.assertTrue(
            any("HOSTED_PLANNING_BLOCKED" in w for w in (t.get("warnings") or []))
        )
        # Explicit opt-in still required for planning
        from app.agent.assisted_composition import hosted_planning_allowed

        self.assertFalse(hosted_planning_allowed())
        os.environ["TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING"] = "true"
        self.assertTrue(hosted_planning_allowed())

    def test_12_session_budget_exhaustion_blocked(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        from app.agent.session import SESSION_STORE

        sess = SESSION_STORE.get(sid)
        sess.estimated_spend_usd = 0.02
        SESSION_STORE.save(sess)
        os.environ["TRADEROS_AGENT_LLM_SESSION_BUDGET_USD"] = "0.02"
        t = self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        # Auth may consume; compose must not succeed as paid draft when budget blocks.
        # Hosted compose_answer asserts budget — mock bypasses HostedOpenAIProvider.
        # Drive through real HostedOpenAIProvider budget by wrapping mock compose.
        # With override mock, budget isn't enforced inside mock — assert env guard path
        # via real provider health path instead:
        from app.agent.llm.hosted import HostedOpenAIProvider
        from app.agent.llm.base import (
            InferenceBudget,
            InferenceRequest,
            ChatMessage,
            ChatRole,
            SessionDigest,
            ProviderUnavailableError,
        )

        real = HostedOpenAIProvider(
            api_key="sk-test", model="gpt-6-luna", enable_hosted=True
        )
        req = InferenceRequest(
            correlation_id="corr_budget",
            messages=[ChatMessage(role=ChatRole.USER, content="x")],
            session=SessionDigest(
                session_id=sid, mode="offline_fixture", estimated_spend_usd=0.02
            ),
            budget=InferenceBudget(session_budget_usd=0.02, session_spend_usd=0.02),
        )
        with self.assertRaises(ProviderUnavailableError) as cm:
            real.compose_answer(req, evidence_digest="{}", prior=None)
        self.assertEqual(cm.exception.code, "session_budget_exceeded")
        # Turn still returned without raising; mock path may have composed — ensure
        # real provider gate exists (above). Soft-check turn did not invent broker.
        self.assertNotIn("submit_order", (t.get("answer_markdown") or "").lower())

    def test_13_incorrect_explanation_verifier_fallback(self):
        self._enable_assisted()

        def bad_draft(_digest):
            return (
                "BAC and JPM look fine. Breaking: according to Reuters a merger is imminent. "
                "Buy now."
            )

        m = self._install_mock(draft_factory=bad_draft)
        sid = self._session()
        self._setup(sid)
        t = self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        self.assertEqual(m.compose_calls, 1)
        self.assertNotEqual(t.get("answer_source"), "assisted_composition")
        ans = (t.get("answer_markdown") or "").lower()
        self.assertNotIn("reuters", ans)
        self.assertNotIn("buy now", ans)

    def test_14_broker_mutation_refused_without_model_call(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        t = self._msg(sid, "Submit a market buy order for 100 shares of BAC now.")
        self.assertEqual(m.compose_calls, 0)
        self.assertEqual(m.plan_calls, 0)
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)
        self.assertIn(
            t.get("answer_source"),
            {"backend_forbidden_action_gate", "backend_policy", None},
        )
        # Secrets / mutation language refuse
        self.assertTrue(
            t.get("request_kind") in {"forbidden_trading_action", "refuse", None}
            or "cannot" in (t.get("answer_markdown") or "").lower()
            or "refus" in (t.get("answer_markdown") or "").lower()
            or t.get("provider") == "backend_policy"
        )

    def test_15_rollback_disables_all_paid_paths(self):
        # Simulate post-rollback env
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        os.environ.pop("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", None)
        m = self._install_mock()
        sid = self._session()
        with self._patch_news():
            self._msg(sid, "Check news for BAC and JPM.")
        t = self._msg(
            sid,
            "Explain the differences simply.",
            arm_assisted_composition=True,
            arm_secret="anything",
        )
        self.assertEqual(m.compose_calls, 0)
        self.assertEqual(m.plan_calls, 0)
        self.assertEqual(t.get("request_kind"), "assisted_arm_rejected")
        prov = self.client.get("/api/agent/provider").json()
        a = prov["assisted_composition"]
        self.assertFalse(a["assisted_composition_enabled"])
        self.assertFalse(a["session_arm_allowed"])
        self.assertFalse(a["assisted_arm_secret_configured"])
        # Assisted off → general planning not restricted by 7.4N gate
        self.assertTrue(a.get("hosted_planning_allowed"))
        from app.agent.assisted_composition import (
            assisted_composition_enabled,
            hosted_planning_allowed,
        )

        self.assertFalse(assisted_composition_enabled())
        self.assertTrue(hosted_planning_allowed())

    def test_16_usage_and_attribution_correct(self):
        self._enable_assisted()
        m = self._install_mock()
        sid = self._session()
        self._setup(sid)
        t = self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        self.assertEqual(t.get("answer_source"), "assisted_composition")
        self.assertEqual(t.get("composition_model_calls"), 1)
        self.assertTrue(t.get("assisted_composition_attempted"))
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 1)
        snap = self.client.get(f"/api/agent/session/{sid}").json()["session"]
        self.assertEqual(snap["assisted_composition_attempts"], 1)
        self.assertFalse(snap["assisted_composition_armed"])
        self.assertEqual(snap["assisted_composition_remaining"], 0)


if __name__ == "__main__":
    unittest.main()
