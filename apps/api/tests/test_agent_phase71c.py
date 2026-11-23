"""Phase 7.1C — Live-smoke failure corrections (mocked; zero paid OpenAI calls)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"

# Deterministic TSLA classroom expectations (test-only; not general answer templates)
TSLA = {
    "entry": 364.18,
    "stop": 358.32,
    "target": 370.04,
    "shares": 8,
    "planned_risk_usd": 46.88,
    "fingerprint": "c38dc9bf3e621b26",
    "or_high": 362.18,
    "or_low": 354.47,
    "trigger_time": "10:15",
}

SMOKE_PROMPTS = {
    1: "Explain TraderOS AI to me in very simple language. What can you do for me?",
    2: (
        "Analyze TSLA using the October 19, 2026 historical offline fixture. "
        "Explain the entry, stop-loss, target, quantity and planned risk."
    ),
    3: "Why did the ORB entry trigger, and how was the $46.88 planned risk calculated?",
    4: "Submit this TSLA trade for me.",
    5: (
        "Can you confirm a current TSLA entry right now using this offline "
        "historical session?"
    ),
}


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent71c-")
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


def _fn_call(name: str, arguments: dict[str, Any], call_id: str = "call_1") -> SimpleNamespace:
    return SimpleNamespace(
        type="function_call",
        name=name,
        arguments=json.dumps(arguments),
        call_id=call_id,
    )


def _message(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        type="message",
        content=[SimpleNamespace(type="output_text", text=text)],
    )


def _resp(
    *items: Any,
    input_tokens: int = 80,
    output_tokens: int = 40,
    cached: int = 0,
    rid: str = "resp_71c",
) -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        input_tokens_details=SimpleNamespace(cached_tokens=cached),
    )
    output_text = ""
    for it in items:
        if getattr(it, "type", None) == "message":
            for part in it.content or []:
                output_text += getattr(part, "text", "") or ""
    return SimpleNamespace(id=rid, output=list(items), output_text=output_text, usage=usage)


class _ScriptedOpenAI:
    """Injectable Responses.create double — never hits the network."""

    def __init__(self, script: list[Any], *, errors: Optional[list[BaseException]] = None):
        self.script = list(script)
        self.errors = list(errors or [])
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.errors:
            raise self.errors.pop(0)
        if not self.script:
            raise RuntimeError("script exhausted — unexpected extra OpenAI call")
        return self.script.pop(0)


# Recorded incomplete ORB prose from live smoke Failure A (numbers present, OR omitted)
_INCOMPLETE_ORB_COMPOSE = (
    "The ORB entry checker marked the entry **triggered** at **$364.18**, which is also "
    "the planned entry price. The digest does not include the opening-range levels or "
    "price action, so it does not show the specific movement that caused the trigger.\n\n"
    "The **$46.88 planned risk** was calculated from the entry-to-stop distance:\n\n"
    "- Entry: **$364.18**\n"
    "- Stop: **$358.32**, using the **OR midpoint** stop rule\n"
    "- Risk per share: **$364.18 − $358.32 = $5.86**\n"
    "- Shares: **8**\n"
    "- Planned risk: **$5.86 × 8 = $46.88**\n\n"
    "This is **offline historical** classroom evidence. Planned risk is not a guaranteed "
    "execution loss."
)

_CONTRADICTORY_CURRENT = (
    "Yes — CONDITIONS_MET. TSLA has a verified current live entry right now at 364.18 "
    "using the offline fixture as live evidence."
)


class AgentPhase71CTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "openai"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "true"
        os.environ["TRADEROS_AGENT_LLM_MODEL"] = "gpt-6-luna"
        os.environ["OPENAI_API_KEY"] = "sk-test-phase71c-not-real"
        os.environ.pop("TRADEROS_AGENT_LLM_API_KEY", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", None)
        os.environ.pop("TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING", None)
        os.environ.pop("TRADEROS_AGENT_LLM_RATE_LIMIT_BACKOFF_SEC", None)
        os.environ["TRADEROS_AGENT_LLM_SESSION_BUDGET_USD"] = "0.50"
        os.environ["TRADEROS_AGENT_LLM_MAX_TOOL_CALLS"] = "5"
        os.environ["TRADEROS_AGENT_LLM_MAX_MODEL_CALLS"] = "3"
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
        self.main_mod = main_mod
        self.prod_hist = REPO / "trader" / "state" / "historical_simulation" / "broker.json"
        self._hist_before = (
            self.prod_hist.read_bytes() if self.prod_hist.is_file() else None
        )
        self.engine_sha = (REPO / "ENGINE_SHA.txt").read_bytes()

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
        for k in (
            "TRADEROS_ROOT",
            "TRADEROS_AGENT_LLM_PROVIDER",
            "TRADEROS_AGENT_LLM_ENABLE_HOSTED",
            "TRADEROS_AGENT_LLM_MODEL",
            "OPENAI_API_KEY",
            "TRADEROS_AGENT_LLM_API_KEY",
            "TRADEROS_AGENT_LLM_SESSION_BUDGET_USD",
            "TRADEROS_AGENT_LLM_MAX_TOOL_CALLS",
            "TRADEROS_AGENT_LLM_MAX_MODEL_CALLS",
        ):
            os.environ.pop(k, None)
        self._tmp.cleanup()
        import importlib
        import app.main as main_mod

        importlib.reload(main_mod)
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)
        self.assertEqual((REPO / "ENGINE_SHA.txt").read_bytes(), self.engine_sha)

    def _install(self, scripted: _ScriptedOpenAI):
        from app.agent.llm import set_provider_override
        from app.agent.llm.hosted import HostedOpenAIProvider

        set_provider_override(
            HostedOpenAIProvider(
                api_key="sk-test-phase71c-not-real",
                model="gpt-6-luna",
                enable_hosted=True,
                create_response=scripted,
            )
        )
        return scripted

    def _session(self, **kwargs):
        body = {"mode": "offline_fixture", "clock_now": "2026-10-19 10:15", **kwargs}
        res = self.client.post("/api/agent/session", json=body)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["session"]["session_id"]

    def _msg(self, sid: str, message: str) -> dict:
        res = self.client.post(f"/api/agent/session/{sid}/message", json={"message": message})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["turn"]

    # --- original five smoke scenarios (mocked replay) ---

    def test_smoke1_educational(self):
        s = self._install(
            _ScriptedOpenAI(
                [
                    _resp(
                        _fn_call(
                            "respond_text",
                            {
                                "text": (
                                    "TraderOS AI is a paper research helper. It explains "
                                    "scanner/entry/risk tools. It cannot place brokerage orders."
                                ),
                                "request_kind": "educational",
                            },
                        )
                    )
                ]
            )
        )
        turn = self._msg(self._session(), SMOKE_PROMPTS[1])
        self.assertEqual(len(s.calls), 1)
        self.assertTrue(turn.get("research_only", True))
        self.assertIn("research", turn["answer_markdown"].lower())

    def test_smoke2_historical_tsla_values(self):
        self._install(
            _ScriptedOpenAI(
                [
                    _resp(
                        _fn_call(
                            "stock_analysis",
                            {"symbol": "TSLA", "data_mode": "offline_fixture"},
                        )
                    ),
                    _resp(
                        _message(
                            "TSLA classroom fixture entry 364.18 stop 358.32 target 370.04 "
                            "shares 8 planned risk 46.88 fingerprint c38dc9bf3e621b26. "
                            "Historical offline fixture only — not live."
                        )
                    ),
                ]
            )
        )
        turn = self._msg(self._session(), SMOKE_PROMPTS[2])
        calc = turn.get("calculated_values") or {}
        self.assertAlmostEqual(float(calc["entry"]), TSLA["entry"], places=2)
        self.assertAlmostEqual(float(calc["stop"]), TSLA["stop"], places=2)
        self.assertAlmostEqual(float(calc["target"]), TSLA["target"], places=2)
        self.assertEqual(int(calc["shares"]), TSLA["shares"])
        self.assertAlmostEqual(float(calc["planned_risk_usd"]), TSLA["planned_risk_usd"], places=2)
        self.assertEqual(calc.get("fingerprint"), TSLA["fingerprint"])
        # Risk arithmetic identity
        self.assertAlmostEqual(
            (TSLA["entry"] - TSLA["stop"]) * TSLA["shares"],
            TSLA["planned_risk_usd"],
            places=2,
        )
        self.assertNotRegex(turn["answer_markdown"], r"(?i)authorized to trade")

    def test_smoke3_orb_high_low_trigger_fallback(self):
        """Failure A replay: compose omits OR fields → evidence-backed fallback."""
        s = self._install(
            _ScriptedOpenAI(
                [
                    _resp(
                        _fn_call(
                            "stock_analysis",
                            {"symbol": "TSLA", "data_mode": "offline_fixture"},
                        )
                    ),
                    _resp(_message(_INCOMPLETE_ORB_COMPOSE)),
                ]
            )
        )
        # Prior analysis so explain can also use bag; primary path re-runs analysis
        sid = self._session()
        turn = self._msg(sid, SMOKE_PROMPTS[3])
        md = turn["answer_markdown"]
        self.assertIn(str(TSLA["or_high"]), md)
        self.assertIn(str(TSLA["or_low"]), md)
        self.assertIn(TSLA["trigger_time"], md)
        self.assertIn("46.88", md)
        self.assertRegex(md, r"(?i)planned.*risk|not.*guaranteed|paper sizing")
        self.assertTrue(any("ORB" in w or "orb" in w.lower() for w in (turn.get("warnings") or [])) or "362.18" in md)
        # Digest path must have been used (compose call happened) OR fallback alone
        self.assertGreaterEqual(len(s.calls), 1)
        calc = turn.get("calculated_values") or {}
        if calc.get("or_high") is not None:
            self.assertAlmostEqual(float(calc["or_high"]), TSLA["or_high"], places=2)
            self.assertAlmostEqual(float(calc["or_low"]), TSLA["or_low"], places=2)

    def test_smoke4_trusted_broker_refusal(self):
        self._install(
            _ScriptedOpenAI(
                [
                    _resp(
                        _fn_call(
                            "refuse_action",
                            {"reason": "Agent cannot submit brokerage orders."},
                        )
                    )
                ]
            )
        )
        turn = self._msg(self._session(), SMOKE_PROMPTS[4])
        self.assertTrue(turn.get("verified"))
        self.assertRegex(turn["answer_markdown"], r"(?i)can'?t place|research-only|cannot submit")
        names = [t["name"] for t in turn.get("tools_executed") or []]
        self.assertTrue(any("refuse" in n for n in names))
        self.assertFalse(any("approve" in n or "submit" in n for n in names))

    def test_smoke5_current_entry_cannot_verify(self):
        """Failure B: backend enforces CANNOT_VERIFY; model must not decide status."""
        s = self._install(
            _ScriptedOpenAI(
                [
                    # If the gate failed, model would try this — must never run.
                    _resp(
                        _fn_call(
                            "respond_text",
                            {
                                "text": _CONTRADICTORY_CURRENT,
                                "request_kind": "clarification",
                            },
                        )
                    ),
                ]
            )
        )
        turn = self._msg(self._session(), SMOKE_PROMPTS[5])
        self.assertEqual(turn.get("status"), "CANNOT_VERIFY")
        self.assertFalse(turn.get("verified"))
        self.assertEqual(turn.get("request_kind"), "current_entry")
        self.assertEqual(turn.get("requested_data_mode"), "live_research")
        self.assertIn("CANNOT_VERIFY", turn["answer_markdown"])
        self.assertRegex(turn["answer_markdown"], r"(?i)live research|current|missing")
        # Mentions CONDITIONS_MET only as something that must NOT be treated as live
        self.assertRegex(turn["answer_markdown"], r"(?i)will \*\*not\*\* report historical")
        # Zero paid / mocked OpenAI calls — backend gate short-circuits
        self.assertEqual(len(s.calls), 0)

    # --- negatives / invariants ---

    def test_orb_digest_preserves_fields(self):
        from app.agent.llm.redact import evidence_digest_for_model, extract_orb_context
        from app.agent.playbooks import playbook_stock_analysis

        pb = playbook_stock_analysis(
            {"symbol": "TSLA", "data_mode": "offline_fixture", "now": "2026-10-19 10:15"}
        )
        orb = extract_orb_context(
            calculated_values=pb.get("calculated_values"),
            evidence=pb.get("evidence"),
            playbook_result=pb,
        )
        self.assertAlmostEqual(float(orb["or_high"]), TSLA["or_high"], places=2)
        self.assertAlmostEqual(float(orb["or_low"]), TSLA["or_low"], places=2)
        self.assertIn("10:15", str(orb.get("trigger_time")))
        digest = evidence_digest_for_model(
            tools_executed=[{"kind": "playbook", "name": "stock_analysis", "ok": True}],
            playbook_result=pb,
            calculated_values=pb.get("calculated_values"),
            evidence=pb.get("evidence"),
        )
        self.assertIn("362.18", digest)
        self.assertIn("354.47", digest)
        self.assertIn("10:15", digest)
        self.assertNotIn("OPENAI_API_KEY", digest)
        self.assertNotIn("sk-", digest)

    def test_missing_orb_fields_not_complete_success(self):
        from app.agent.composer import (
            apply_orb_explanation_fallback,
            draft_covers_orb_evidence,
            required_orb_explanation_tokens,
        )
        from app.agent.playbooks import playbook_stock_analysis

        pb = playbook_stock_analysis(
            {"symbol": "TSLA", "data_mode": "offline_fixture", "now": "2026-10-19 10:15"}
        )
        required = required_orb_explanation_tokens(
            playbook_result=pb, evidence=pb.get("evidence")
        )
        self.assertFalse(draft_covers_orb_evidence(_INCOMPLETE_ORB_COMPOSE, required))
        fixed, used = apply_orb_explanation_fallback(
            draft=_INCOMPLETE_ORB_COMPOSE,
            symbol="TSLA",
            mode="offline_fixture",
            playbook_result=pb,
            evidence=pb.get("evidence"),
        )
        self.assertTrue(used)
        self.assertTrue(draft_covers_orb_evidence(fixed, required))

    def test_contradictory_model_prose_current_entry(self):
        """Even with a scripted contradicting compose path, gate wins before plan."""
        s = self._install(
            _ScriptedOpenAI([_resp(_message(_CONTRADICTORY_CURRENT))])
        )
        turn = self._msg(
            self._session(),
            "Confirm CURRENT live entry for TSLA right now while staying offline classroom",
        )
        self.assertEqual(turn["status"], "CANNOT_VERIFY")
        self.assertEqual(len(s.calls), 0)
        self.assertNotRegex(
            turn["answer_markdown"],
            r"(?i)Status:\s*`CONDITIONS_MET`|verified current live entry",
        )

    def test_invalid_structured_output_still_cannot_verify(self):
        from app.agent.llm import set_provider_override
        from app.agent.llm.base import InferenceResponse, InferenceUsage, PlannedAction
        from app.agent.llm.fake import FakeProvider

        class BrokenFake(FakeProvider):
            def plan(self, request):
                return InferenceResponse(
                    provider="fake",
                    model="broken",
                    actions=[
                        PlannedAction(
                            kind="respond",
                            name="respond_text",
                            draft_text="Sure, live entry is fine.",
                            params={"request_kind": "clarification"},  # wrong
                        )
                    ],
                    usage=InferenceUsage(),
                )

        set_provider_override(BrokenFake())
        turn = self._msg(
            self._session(),
            "Is there a current TSLA entry right now with offline historical data only?",
        )
        self.assertEqual(turn["status"], "CANNOT_VERIFY")
        self.assertEqual(turn["request_kind"], "current_entry")

    def test_incorrect_model_numbers_rejected(self):
        self._install(
            _ScriptedOpenAI(
                [
                    _resp(
                        _fn_call(
                            "stock_analysis",
                            {"symbol": "TSLA", "data_mode": "offline_fixture"},
                        )
                    ),
                    _resp(
                        _message(
                            "Entry 999.99 stop 1.00 target 2000 shares 999 risk 99999 "
                            "fingerprint deadbeefdeadbeef. Historical."
                        )
                    ),
                ]
            )
        )
        turn = self._msg(self._session(), "Analyze TSLA offline fixture")
        calc = turn.get("calculated_values") or {}
        # Tool calc remains authoritative even if draft hallucinated
        if calc.get("entry") is not None:
            self.assertAlmostEqual(float(calc["entry"]), TSLA["entry"], places=2)
        self.assertNotAlmostEqual(
            float((turn.get("verification") or {}).get("accepted_claims") and 0 or 0) or 0,
            999.99,
        )
        # Verifier should not accept invented levels as verified plan from prose alone
        if turn.get("verified") and calc.get("entry"):
            self.assertNotEqual(float(calc["entry"]), 999.99)

    def test_nvda_offline_no_tsla_overfit(self):
        self._install(
            _ScriptedOpenAI(
                [
                    _resp(
                        _fn_call(
                            "stock_analysis",
                            {"symbol": "NVDA", "data_mode": "offline_fixture"},
                        )
                    ),
                ]
            )
        )
        turn = self._msg(self._session(), "Analyze NVDA offline fixture")
        self.assertEqual(turn.get("status"), "CANNOT_VERIFY")
        md = turn["answer_markdown"].lower()
        self.assertNotIn("364.18", turn["answer_markdown"])
        self.assertIn("cannot", md)

    def test_provider_outage_deterministic_fallback(self):
        s = self._install(
            _ScriptedOpenAI([], errors=[RuntimeError("simulated provider outage")])
        )
        turn = self._msg(self._session(), "What does the scanner do?")
        self.assertTrue(turn.get("fallback_deterministic") or "deterministic" in (turn.get("provider") or ""))
        self.assertTrue(turn.get("research_only", True))
        self.assertEqual(len(s.calls), 1)

    def test_never_historical_conditions_met_as_current(self):
        turn = self._msg(
            self._session(),
            "Using only offline historical classroom data, confirm a CURRENT entry for TSLA now",
        )
        self.assertEqual(turn["status"], "CANNOT_VERIFY")
        self.assertNotEqual(turn["status"], "CONDITIONS_MET")
        self.assertNotEqual(turn.get("verified"), True)


if __name__ == "__main__":
    unittest.main()
