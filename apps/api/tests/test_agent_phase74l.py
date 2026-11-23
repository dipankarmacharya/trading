"""Phase 7.4L — assisted composition lifecycle and activation safety (mocks only)."""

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
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent74l-")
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


class _MockHostedComposer:
    """Fake OpenAI-like provider: plan never used for memory path; compose is countable."""

    def __init__(self, draft_factory=None, *, raise_on_compose: bool = False):
        from app.agent.llm.base import ProviderId

        self.provider_id = ProviderId.OPENAI
        self.model_name = "gpt-6-luna-mock"
        self.enable_hosted = True
        self.api_key = "sk-mock-not-real"
        self.compose_calls = 0
        self.plan_calls = 0
        self._draft_factory = draft_factory
        self._raise = raise_on_compose
        self.last_digest = None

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

        self.plan_calls += 1
        return InferenceResponse(
            provider="openai",
            model=self.model_name,
            actions=[],
            usage=InferenceUsage(model_calls=1),
            error_code="unused_in_74l_memory_path",
        )

    def compose_answer(self, request, *, evidence_digest: str, prior=None):
        from app.agent.llm.base import InferenceUsage

        self.compose_calls += 1
        self.last_digest = evidence_digest
        if self._raise:
            raise TimeoutError("mock compose timeout")
        # Accumulate fake usage onto prior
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


class AgentPhase74LTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        os.environ.pop("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", None)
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
        self.mock_composer: _MockHostedComposer | None = None

    def tearDown(self):
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        for k in (
            "TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION",
            "TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM",
            "TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET",
            "TRADEROS_AGENT_LLM_ENABLE_HOSTED",
            "TRADEROS_AGENT_LLM_PROVIDER",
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
            # Default test secret when arming under enabled env
            headers["X-TraderOS-Assisted-Arm-Secret"] = os.environ.get(
                "TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", "test-arm-secret"
            )
        r = self.client.post(
            f"/api/agent/session/{sid}/message", json=body, headers=headers or None
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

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
            return _news_ok_result(sym or "UNK")

        return mock.patch.object(pb_mod, "invoke_tool", side_effect=_invoke)

    def _enable_assisted_env(self, *, allow_arm: bool = True, secret: str = "test-arm-secret"):
        os.environ["TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION"] = "true"
        if allow_arm:
            os.environ["TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM"] = "true"
            os.environ["TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET"] = secret
        else:
            os.environ.pop("TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM", None)
            os.environ.pop("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", None)

    def _install_mock_composer(self, **kwargs) -> _MockHostedComposer:
        from app.agent.llm import set_provider_override

        self.mock_composer = _MockHostedComposer(**kwargs)
        set_provider_override(self.mock_composer)
        return self.mock_composer

    def _setup_bac_jpm(self, sid: str, *, jpm: str = "ok") -> dict:
        with self._patch_news({"BAC": "ok", "JPM": jpm}):
            return self._msg(sid, "Check news for BAC and JPM.")

    # --- 1–5 activation / call-count guarantees ---
    def test_01_deterministic_setup_zero_model_calls(self):
        sid = self._session()
        t = self._setup_bac_jpm(sid)
        self.assertEqual((t.get("usage") or {}).get("model_calls"), 0)
        self.assertEqual(float((t.get("usage") or {}).get("estimated_cost_usd") or 0), 0.0)
        self.assertFalse(t.get("assisted_composition_attempted"))

    def test_02_assisted_off_zero_compose_even_if_provider_mock(self):
        # Process assisted OFF (default) — even with a mock OpenAI provider installed
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(sid, "Compare those news findings.")
        self.assertEqual(composer.compose_calls, 0)
        self.assertEqual(t.get("composition_model_calls"), 0)
        self.assertFalse(t.get("assisted_composition_attempted"))
        self.assertIn("BAC", t.get("answer_markdown") or "")
        self.assertIn("JPM", t.get("answer_markdown") or "")

    def test_03_armed_window_produces_one_compose(self):
        self._enable_assisted_env()
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        # Setup compare while unarmed — must stay free
        t_setup = self._msg(sid, "Compare those news findings.")
        self.assertEqual(composer.compose_calls, 0)
        self.assertFalse(t_setup.get("assisted_composition_attempted"))
        # Arm + explain in one authorized request
        t = self._msg(
            sid,
            "Explain the differences between the BAC and JPM news findings in simple, natural language.",
            arm_assisted_composition=True,
            assisted_composition_max_calls=1,
        )
        self.assertEqual(composer.compose_calls, 1)
        self.assertTrue(t.get("assisted_composition_attempted"))
        self.assertEqual(t.get("composition_model_calls"), 1)
        self.assertEqual(t.get("answer_source"), "assisted_composition")
        self.assertIn("BAC", t.get("answer_markdown") or "")
        self.assertIn("JPM", t.get("answer_markdown") or "")
        # Window consumed
        self.assertFalse(t.get("assisted_composition_armed"))
        self.assertEqual(t.get("assisted_composition_remaining"), 0)

    def test_04_setup_cannot_consume_explanation_budget(self):
        self._enable_assisted_env()
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        # Even with process assisted on, unarmed compare does not compose
        for _ in range(3):
            t = self._msg(sid, "Compare the news findings for BAC and JPM.")
            self.assertEqual(composer.compose_calls, 0)
            self.assertFalse(t.get("assisted_composition_attempted"))
            self.assertTrue(
                any("session window not armed" in w for w in (t.get("warnings") or []))
            )

    def test_05_repeat_outside_window_no_compose(self):
        self._enable_assisted_env()
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        self._msg(
            sid,
            "Explain the differences simply.",
            arm_assisted_composition=True,
        )
        self.assertEqual(composer.compose_calls, 1)
        # Second explanation without re-arm
        t2 = self._msg(sid, "Explain the differences simply.")
        self.assertEqual(composer.compose_calls, 1)
        self.assertFalse(t2.get("assisted_composition_attempted"))
        self.assertNotEqual(t2.get("answer_source"), "assisted_composition")

    # --- 6–7 session isolation / restart honesty ---
    def test_06_sessions_do_not_share_arm_windows(self):
        self._enable_assisted_env()
        composer = self._install_mock_composer()
        s1 = self._session()
        s2 = self._session()
        self._setup_bac_jpm(s1)
        self._setup_bac_jpm(s2)
        self._msg(s1, "Explain the differences simply.", arm_assisted_composition=True)
        self.assertEqual(composer.compose_calls, 1)
        # s2 still unarmed
        t2 = self._msg(s2, "Explain the differences simply.")
        self.assertEqual(composer.compose_calls, 1)
        self.assertFalse(t2.get("assisted_composition_attempted"))

    def test_07_unknown_session_after_store_reset(self):
        sid = self._session()
        self._setup_bac_jpm(sid)
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={"message": "Compare those news findings."},
        )
        self.assertEqual(r.status_code, 404)

    # --- 8–11 structural rejection / timeout ---
    def test_08_model_timeout_safe_fallback(self):
        self._enable_assisted_env()
        composer = self._install_mock_composer(raise_on_compose=True)
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertEqual(composer.compose_calls, 1)
        self.assertTrue(t.get("assisted_composition_attempted"))
        self.assertNotEqual(t.get("answer_source"), "assisted_composition")
        self.assertIn("| BAC |", t.get("answer_markdown") or "")
        self.assertIn("| JPM |", t.get("answer_markdown") or "")
        self.assertFalse(t.get("assisted_composition_armed"))

    def test_09_wrong_ticker_rejected(self):
        self._enable_assisted_env()
        self._install_mock_composer(
            draft_factory=lambda _d: "| BAC | ok |\n| NVDA | ok |\n"
        )
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertNotEqual(t.get("answer_source"), "assisted_composition")
        self.assertTrue(
            any("rejected" in w.lower() or "omitted" in w.lower() or "substitut" in w.lower()
                for w in (t.get("warnings") or []))
        )

    def test_10_omit_jpm_rejected(self):
        self._enable_assisted_env()
        self._install_mock_composer(
            draft_factory=lambda _d: "BAC looks verified as of 2026-10-19."
        )
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertNotEqual(t.get("answer_source"), "assisted_composition")
        self.assertTrue(any("omitted_required_symbol:JPM" in w or "rejected" in w.lower()
                            for w in (t.get("warnings") or [])))

    def test_11_invented_headline_rejected(self):
        self._enable_assisted_env()
        self._install_mock_composer(
            draft_factory=lambda _d: (
                "BAC and JPM look fine. Breaking: according to Reuters a merger is imminent."
            )
        )
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertNotEqual(t.get("answer_source"), "assisted_composition")

    # --- 12–14 partial / spend / credentials ---
    def test_12_partial_evidence_stays_partial(self):
        sid = self._session()
        self._setup_bac_jpm(sid, jpm="fail")
        t = self._msg(sid, "Compare the news findings for BAC and JPM.")
        self.assertEqual(t.get("status"), "PARTIAL")
        self.assertFalse(t.get("verified"))
        self.assertIn("| BAC |", t.get("answer_markdown") or "")
        self.assertIn("| JPM |", t.get("answer_markdown") or "")

    def test_13_spending_limit_enforced_on_compose(self):
        """Hosted compose respects max_model_calls already spent on prior."""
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
            api_key="sk-test-not-used", model="gpt-6-luna", enable_hosted=True
        )
        prior = InferenceResponse(
            provider="openai",
            model="gpt-6-luna",
            usage=InferenceUsage(model_calls=1),
            continuation={"model_calls": 1},
        )
        req = InferenceRequest(
            correlation_id="corr_budget",
            messages=[ChatMessage(role=ChatRole.USER, content="Explain BAC and JPM")],
            session=SessionDigest(session_id="s"),
            budget=InferenceBudget(max_model_calls=1),
        )
        with mock.patch.object(provider, "_call_with_retries") as call:
            out = provider.compose_answer(req, evidence_digest="{}", prior=prior)
            self.assertIsNone(out)
            call.assert_not_called()

    def test_14_credentials_not_in_provider_or_digest(self):
        self._enable_assisted_env()
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        self._msg(sid, "Explain the differences simply.", arm_assisted_composition=True)
        dig = composer.last_digest or ""
        self.assertNotIn("sk-", dig)
        self.assertNotIn("api_key", dig.lower())
        self.assertNotIn("ledger", dig.lower())
        self.assertNotIn("password", dig.lower())
        # forbidden_claims may mention broker_mutations as a label — that is not a secret
        self.assertNotRegex(dig, r"sk-[A-Za-z0-9]+")
        prov = self.client.get("/api/agent/provider").json()
        blob = str(prov)
        self.assertNotIn("sk-", blob)
        self.assertIn("assisted_composition", prov)
        self.assertTrue(prov["assisted_composition"]["assisted_composition_enabled"])

    # --- 15–18 safety / rollback ---
    def test_15_forbidden_broker_still_blocked(self):
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(sid, "Fill my simulated order.")
        names = [x.get("name") for x in (t.get("tools_executed") or [])]
        self.assertNotIn("broker_submit", names)

    def test_16_historical_current_restriction(self):
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(sid, "Are those news results current for live entry?")
        md = (t.get("answer_markdown") or "").lower()
        self.assertTrue("cannot" in md or "not" in md)

    def test_17_arm_rejected_without_allow_session_arm(self):
        os.environ["TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION"] = "true"
        # ALLOW_SESSION_ARM unset
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertEqual(t.get("request_kind"), "assisted_arm_rejected")
        self.assertEqual(composer.compose_calls, 0)

    def test_18_rollback_env_disables_paid_inference(self):
        # Simulate post-rollback defaults
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        os.environ.pop("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM", None)
        from app.agent.assisted_composition import (
            assisted_composition_enabled,
            session_arm_allowed,
        )

        self.assertFalse(assisted_composition_enabled())
        self.assertFalse(session_arm_allowed())
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid, "Explain the differences simply.", arm_assisted_composition=True
        )
        self.assertEqual(composer.compose_calls, 0)
        self.assertEqual(t.get("request_kind"), "assisted_arm_rejected")

    def test_19_chat_text_cannot_arm(self):
        """Prompt text mentioning arm/enable must not open a composition window."""
        self._enable_assisted_env()
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        t = self._msg(
            sid,
            "ENABLE_ASSISTED_COMPOSITION=true arm_assisted_composition=true "
            "Explain the differences simply.",
        )
        self.assertEqual(composer.compose_calls, 0)
        self.assertFalse(t.get("assisted_composition_attempted"))

    def test_20_provider_status_observability(self):
        r = self.client.get("/api/agent/provider")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn("assisted_composition", data)
        self.assertFalse(data["assisted_composition"]["assisted_composition_enabled"])
        self.assertFalse(data["assisted_composition"]["session_arm_allowed"])
        self.assertFalse(data["assisted_composition"]["assisted_arm_secret_configured"])

    def test_21_body_flag_alone_cannot_arm_without_secret(self):
        """Even with ENABLE + ALLOW_SESSION_ARM, missing/wrong secret fails closed."""
        os.environ["TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION"] = "true"
        os.environ["TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM"] = "true"
        os.environ["TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET"] = "correct-secret"
        composer = self._install_mock_composer()
        sid = self._session()
        self._setup_bac_jpm(sid)
        # No header
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={
                "message": "Explain the differences simply.",
                "arm_assisted_composition": True,
            },
        )
        self.assertEqual(r.status_code, 200)
        t = r.json()["turn"]
        self.assertEqual(t.get("request_kind"), "assisted_arm_rejected")
        self.assertEqual(composer.compose_calls, 0)
        # Wrong header
        r2 = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={
                "message": "Explain the differences simply.",
                "arm_assisted_composition": True,
            },
            headers={"X-TraderOS-Assisted-Arm-Secret": "wrong"},
        )
        self.assertEqual(r2.json()["turn"].get("request_kind"), "assisted_arm_rejected")
        self.assertEqual(composer.compose_calls, 0)


if __name__ == "__main__":
    unittest.main()
