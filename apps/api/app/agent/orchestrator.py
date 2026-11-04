"""Conversational orchestrator — plans via AgentLLM, executes allowlisted tools only."""

from __future__ import annotations

import os
from typing import Any, Optional

from pydantic import BaseModel, Field

from .adapters import invoke_tool
from .composer import (
    apply_orb_explanation_fallback,
    narrate_cannot_verify_symbol,
    narrate_entry_risk_explanation,
    narrate_playbook_result,
    narrate_tool_result,
)
from .llm import get_provider
from .llm.base import (
    ChatMessage,
    ChatRole,
    InferenceBudget,
    InferenceRequest,
    InferenceResponse,
    InferenceUsage,
    PlannedAction,
    ProviderUnavailableError,
)
from .llm.intent import (
    current_entry_offline_conflict,
    current_unavailable_action,
    wants_orb_risk_explanation,
)
from .llm.redact import evidence_digest_for_model
from .permissions import AgentPermissionError, DENIED_TOOL_IDS, assert_tool_executable
from .playbooks import PLAYBOOKS, run_playbook
from .registry import get_tool, list_tools
from .session import SESSION_STORE, AgentSession, new_correlation_id
from .verifier import VerificationResult, compose_structured_fallback, verify_answer


class ToolExecutionRecord(BaseModel):
    kind: str
    name: str
    params: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    evidence_ids: list[str] = Field(default_factory=list)


class AgentTurnResponse(BaseModel):
    session_id: str
    correlation_id: str
    provider: str
    model: str
    answer_markdown: str
    verified: bool
    status: Optional[str] = None
    bound_symbol: Optional[str] = None
    mode: str
    requested_symbol: Optional[str] = None
    requested_data_mode: Optional[str] = None
    actual_data_mode: Optional[str] = None
    request_kind: Optional[str] = None
    tools_executed: list[ToolExecutionRecord] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    calculated_values: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    verification: Optional[dict[str, Any]] = None
    playbook_result: Optional[dict[str, Any]] = None
    cancelled: bool = False
    usage: Optional[dict[str, Any]] = None
    research_only: bool = True
    fallback_deterministic: bool = False


def _budget_from_env(*, session_spend_usd: float = 0.0) -> InferenceBudget:
    return InferenceBudget(
        max_tool_calls=int(os.environ.get("TRADEROS_AGENT_LLM_MAX_TOOL_CALLS") or "5"),
        max_model_calls=int(os.environ.get("TRADEROS_AGENT_LLM_MAX_MODEL_CALLS") or "2"),
        max_tokens=int(os.environ.get("TRADEROS_AGENT_LLM_MAX_TOKENS") or "2048"),
        max_input_tokens=int(os.environ.get("TRADEROS_AGENT_LLM_MAX_INPUT_TOKENS") or "8000"),
        max_output_tokens=int(os.environ.get("TRADEROS_AGENT_LLM_MAX_OUTPUT_TOKENS") or "2048"),
        timeout_sec=float(os.environ.get("TRADEROS_AGENT_LLM_TIMEOUT_SEC") or "60"),
        rate_limit_retries=int(os.environ.get("TRADEROS_AGENT_LLM_RATE_LIMIT_RETRIES") or "2"),
        rate_limit_backoff_sec=float(
            os.environ.get("TRADEROS_AGENT_LLM_RATE_LIMIT_BACKOFF_SEC") or "2"
        ),
        session_budget_usd=float(os.environ.get("TRADEROS_AGENT_LLM_SESSION_BUDGET_USD") or "0.50"),
        price_input_per_m=float(os.environ.get("TRADEROS_AGENT_LLM_PRICE_INPUT_PER_M") or "0.10"),
        price_cached_input_per_m=float(
            os.environ.get("TRADEROS_AGENT_LLM_PRICE_CACHED_INPUT_PER_M") or "0.01"
        ),
        price_output_per_m=float(os.environ.get("TRADEROS_AGENT_LLM_PRICE_OUTPUT_PER_M") or "0.50"),
        session_spend_usd=float(session_spend_usd or 0.0),
    )


def _append_evidence(sess: AgentSession, evidence_list: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for ev in evidence_list:
        eid = ev.get("evidence_id")
        if eid and eid not in sess.evidence_ids:
            sess.evidence_ids.append(eid)
            sess.evidence_bag.append(ev)
        if eid:
            ids.append(eid)
    return ids


def _prior_result_matches(
    sess: AgentSession,
    *,
    symbol: str,
    mode: str,
) -> Optional[dict[str, Any]]:
    prior = sess.last_playbook_result
    if not isinstance(prior, dict):
        return None
    if prior.get("playbook") != "stock_analysis":
        return None
    if str(prior.get("symbol") or "").upper() != symbol.upper():
        return None
    prior_mode = prior.get("data_mode") or sess.last_data_mode or sess.mode
    # Require same historical/live family
    if mode == "offline_fixture" and prior_mode not in {
        "offline_fixture",
        "historical_fixture",
        "derived_from_entry_or_inline",
    }:
        # allow offline fixture analyses
        if "fixture" not in str(prior_mode) and prior_mode != "offline_fixture":
            return None
    return prior


def _execute_action(
    sess: AgentSession,
    action: PlannedAction,
) -> tuple[ToolExecutionRecord, Optional[dict[str, Any]], list[str], list[dict[str, Any]]]:
    """Run one planned action. Returns record, payload, warnings, turn_evidence."""
    warnings: list[str] = []
    turn_evidence: list[dict[str, Any]] = []

    if action.kind in ("respond", "refuse"):
        return (
            ToolExecutionRecord(kind=action.kind, name=action.name or action.kind, ok=True),
            {"respond_params": dict(action.params or {})},
            warnings,
            turn_evidence,
        )

    if action.kind == "reset_symbol":
        sess.bound_symbol = None
        sess.last_calculated_values = {}
        sess.last_playbook_result = None
        return (
            ToolExecutionRecord(kind="reset_symbol", name="reset_symbol", ok=True),
            None,
            warnings,
            turn_evidence,
        )

    if action.kind == "explain_analysis":
        symbol = str((action.params or {}).get("symbol") or sess.bound_symbol or "").upper()
        if not symbol:
            return (
                ToolExecutionRecord(
                    kind="explain_analysis",
                    name="explain_entry_risk",
                    ok=False,
                    error_code="invalid_input",
                    error_message="symbol required for explanation",
                ),
                None,
                warnings,
                turn_evidence,
            )
        sess.bind_symbol(symbol)
        prior = _prior_result_matches(sess, symbol=symbol, mode=sess.mode)
        if prior is None:
            # Re-run analysis to obtain evidence (still explanation narration afterward)
            try:
                params = dict(action.params or {})
                params.pop("request_kind", None)
                if sess.mode == "offline_fixture" and "data_mode" not in params:
                    params["data_mode"] = "offline_fixture"
                if sess.clock_now and "now" not in params:
                    params["now"] = sess.clock_now
                out = run_playbook("stock_analysis", params)
            except AgentPermissionError as exc:
                draft = narrate_cannot_verify_symbol(
                    symbol=symbol, mode=sess.mode, error_message=exc.message
                )
                return (
                    ToolExecutionRecord(
                        kind="explain_analysis",
                        name="explain_entry_risk",
                        params=action.params,
                        ok=False,
                        error_code=exc.code,
                        error_message=exc.message,
                    ),
                    {
                        "explain_draft": draft,
                        "semantic_status": "CANNOT_VERIFY",
                        "symbol": symbol,
                        "request_kind": "explain_entry_risk",
                    },
                    warnings,
                    turn_evidence,
                )
            eids = _append_evidence(sess, list(out.get("evidence") or []))
            turn_evidence = list(out.get("evidence") or [])
            sess.last_playbook = "stock_analysis"
            sess.last_status = out.get("status")
            sess.last_calculated_values = dict(out.get("calculated_values") or {})
            sess.last_playbook_result = out
            sess.last_data_mode = out.get("data_mode") or sess.mode
            prior = out
            record_ok = out.get("status") != "TOOL_ERROR"
        else:
            turn_evidence = [
                ev
                for ev in (prior.get("evidence") or [])
                if not ev.get("symbol") or str(ev.get("symbol")).upper() == symbol
            ]
            eids = [e.get("evidence_id") for e in turn_evidence if e.get("evidence_id")]
            record_ok = True
            warnings.append("Reused prior matching stock_analysis evidence for explanation.")

        draft = narrate_entry_risk_explanation(
            symbol=symbol, playbook_result=prior, mode=sess.mode
        )
        return (
            ToolExecutionRecord(
                kind="explain_analysis",
                name="explain_entry_risk",
                params=dict(action.params or {}),
                ok=record_ok,
                evidence_ids=[e for e in eids if e],
            ),
            {
                "explain_draft": draft,
                "playbook_result": prior,
                "symbol": symbol,
                "request_kind": "explain_entry_risk",
                "semantic_status": prior.get("status"),
            },
            warnings,
            turn_evidence,
        )

    if action.kind == "playbook":
        name = action.name or ""
        if name not in PLAYBOOKS:
            return (
                ToolExecutionRecord(
                    kind="playbook",
                    name=name,
                    params=action.params,
                    ok=False,
                    error_code="unknown_playbook",
                    error_message=f"Unknown playbook {name!r}",
                ),
                None,
                warnings,
                turn_evidence,
            )
        params = dict(action.params or {})
        request_kind = params.pop("request_kind", None)
        if sess.mode == "offline_fixture" and "data_mode" not in params:
            params["data_mode"] = "offline_fixture"
        if sess.clock_now and "now" not in params:
            params["now"] = sess.clock_now
        if params.get("symbol"):
            sess.bind_symbol(str(params["symbol"]))
        try:
            out = run_playbook(name, params)
        except AgentPermissionError as exc:
            sym = str(params.get("symbol") or sess.bound_symbol or "").upper()
            # Clear sticky numbers on failed symbol-scoped research
            if sym:
                sess.last_calculated_values = {}
                if sess.last_playbook_result and str(
                    sess.last_playbook_result.get("symbol") or ""
                ).upper() != sym:
                    sess.last_playbook_result = None
                    sess.last_status = None
            draft = narrate_cannot_verify_symbol(
                symbol=sym or "UNKNOWN",
                mode=sess.mode,
                error_message=exc.message,
            )
            return (
                ToolExecutionRecord(
                    kind="playbook",
                    name=name,
                    params=params,
                    ok=False,
                    error_code=exc.code,
                    error_message=exc.message,
                ),
                {
                    "explain_draft": draft,
                    "semantic_status": "CANNOT_VERIFY"
                    if exc.code in {"cannot_verify", "invalid_input"}
                    else "TOOL_ERROR",
                    "symbol": sym,
                    "request_kind": request_kind or name,
                    "force_unverified": True,
                },
                warnings,
                turn_evidence,
            )
        except Exception as exc:  # noqa: BLE001
            return (
                ToolExecutionRecord(
                    kind="playbook",
                    name=name,
                    params=params,
                    ok=False,
                    error_code="playbook_error",
                    error_message=str(exc),
                ),
                None,
                warnings,
                turn_evidence,
            )

        turn_evidence = list(out.get("evidence") or [])
        eids = _append_evidence(sess, turn_evidence)
        sym = out.get("symbol") or params.get("symbol")
        if sym:
            sess.bind_symbol(str(sym))
        sess.last_playbook = name
        sess.last_status = out.get("status")
        sess.last_calculated_values = dict(out.get("calculated_values") or {})
        sess.last_playbook_result = out
        sess.last_data_mode = out.get("data_mode") or sess.mode
        sess.last_tool_ids = list(
            {
                e.get("tool_registry_id")
                for e in turn_evidence
                if e.get("tool_registry_id")
            }
        )
        out = dict(out)
        out["request_kind"] = request_kind or name
        return (
            ToolExecutionRecord(
                kind="playbook",
                name=name,
                params=params,
                ok=out.get("status") != "TOOL_ERROR",
                evidence_ids=[e for e in eids if e],
                error_code="TOOL_ERROR" if out.get("status") == "TOOL_ERROR" else None,
            ),
            out,
            list(out.get("warnings") or []),
            turn_evidence,
        )

    if action.kind == "tool":
        tool_id = action.name or ""
        if tool_id in DENIED_TOOL_IDS:
            return (
                ToolExecutionRecord(
                    kind="tool",
                    name=tool_id,
                    params=action.params,
                    ok=False,
                    error_code="agent_tool_denied",
                    error_message=f"Tool {tool_id!r} is prohibited.",
                ),
                None,
                warnings,
                turn_evidence,
            )
        try:
            spec = get_tool(tool_id)
            assert_tool_executable(spec)
        except AgentPermissionError as exc:
            return (
                ToolExecutionRecord(
                    kind="tool",
                    name=tool_id,
                    params=action.params,
                    ok=False,
                    error_code=exc.code,
                    error_message=exc.message,
                ),
                None,
                warnings,
                turn_evidence,
            )

        params = dict(action.params or {})
        params.pop("request_kind", None)
        if sess.bound_symbol and "symbol" in params:
            if str(params["symbol"]).upper() != sess.bound_symbol:
                sess.bind_symbol(str(params["symbol"]))
        elif sess.bound_symbol and "symbol" not in params:
            if tool_id in {
                "timemachine_latest",
                "charts_get",
                "plan_get",
                "entry_check",
                "news_latest",
                "analyst_latest",
            }:
                params["symbol"] = sess.bound_symbol

        result = invoke_tool(tool_id, params)
        ev = result.evidence.model_dump()
        turn_evidence = [ev]
        _append_evidence(sess, turn_evidence)
        if result.ok and params.get("symbol"):
            sess.bind_symbol(str(params["symbol"]))
        return (
            ToolExecutionRecord(
                kind="tool",
                name=tool_id,
                params=params,
                ok=result.ok,
                error_code=result.error_code,
                error_message=result.error_message,
                evidence_ids=[result.evidence.evidence_id],
            ),
            {"tool_id": tool_id, "data": result.data, "ok": result.ok} if result.ok else None,
            list(result.evidence.warnings),
            turn_evidence,
        )

    return (
        ToolExecutionRecord(
            kind=action.kind,
            name=action.name or "",
            ok=False,
            error_code="unsupported_action",
            error_message=f"Unsupported action kind {action.kind!r}",
        ),
        None,
        warnings,
        turn_evidence,
    )


def handle_message(
    session_id: str,
    message: str,
    *,
    cancel: bool = False,
) -> AgentTurnResponse:
    sess = SESSION_STORE.get(session_id)
    correlation_id = new_correlation_id()
    sess.correlation_ids.append(correlation_id)

    if cancel:
        sess.cancelled = True
        SESSION_STORE.save(sess)
        return AgentTurnResponse(
            session_id=sess.session_id,
            correlation_id=correlation_id,
            provider="n/a",
            model="n/a",
            answer_markdown="Turn cancelled.",
            verified=True,
            bound_symbol=sess.bound_symbol,
            mode=sess.mode,
            cancelled=True,
        )

    sess.cancelled = False
    sess.messages.append(ChatMessage(role=ChatRole.USER, content=message))

    provider = get_provider()
    budget = _budget_from_env(session_spend_usd=float(sess.estimated_spend_usd or 0.0))
    playbooks = sorted(PLAYBOOKS.keys())
    tools = [t.tool_id for t in list_tools(executable_only=True)]

    errors: list[str] = []
    warnings: list[str] = []
    tools_executed: list[ToolExecutionRecord] = []
    playbook_result: Optional[dict[str, Any]] = None
    turn_evidence: list[dict[str, Any]] = []
    draft_parts: list[str] = []
    provider_name = provider.provider_id.value
    model_name = provider.model_name
    request_kind: Optional[str] = None
    requested_symbol: Optional[str] = None
    requested_data_mode: Optional[str] = None
    force_status: Optional[str] = None
    force_unverified = False
    trusted_refusal = False
    fallback_deterministic = False
    inference: Optional[InferenceResponse] = None
    turn_usage = InferenceUsage()

    plan_request = InferenceRequest(
        correlation_id=correlation_id,
        messages=list(sess.messages),
        session=sess.digest(),
        available_playbooks=playbooks,
        available_tools=tools,
        budget=budget,
        cancel_requested=False,
    )

    # Backend gate (not prompt-only): current-entry vs offline/historical is untrusted
    # for LLM planning — enforce CANNOT_VERIFY before any hosted model call.
    backend_current_conflict = current_entry_offline_conflict(
        text=message, session_mode=sess.mode
    )
    if backend_current_conflict:
        gate_action = current_unavailable_action(
            text=message,
            session_mode=sess.mode,
            bound_symbol=sess.bound_symbol,
        )
        inference = InferenceResponse(
            provider="backend_policy",
            model="current_entry_gate",
            actions=[gate_action],
            usage=InferenceUsage(),
            raw_notes="backend_current_vs_offline_gate",
        )
        actions = [gate_action]
        provider_name = "backend_policy"
        model_name = "current_entry_gate"
        warnings.append(
            "Backend enforced CANNOT_VERIFY: current/live entry request is incompatible "
            "with offline/historical session constraints (model did not decide status)."
        )
    else:
        try:
            inference = provider.plan(plan_request)
            provider_name = inference.provider
            model_name = inference.model
            turn_usage = inference.usage or InferenceUsage()
            if inference.cancelled or inference.error_code == "timeout":
                msg = inference.error_message or "Provider timeout/cancel."
                errors.append(msg)
                answer = (
                    "The model provider timed out or cancelled. "
                    "No tool results were invented. You can retry, or switch to "
                    "`TRADEROS_AGENT_LLM_PROVIDER=deterministic`."
                )
                sess.messages.append(ChatMessage(role=ChatRole.ASSISTANT, content=answer))
                SESSION_STORE.save(sess)
                return AgentTurnResponse(
                    session_id=sess.session_id,
                    correlation_id=correlation_id,
                    provider=provider_name,
                    model=model_name,
                    answer_markdown=answer,
                    verified=False,
                    status="CANNOT_VERIFY",
                    bound_symbol=sess.bound_symbol,
                    mode=sess.mode,
                    errors=errors,
                    cancelled=inference.cancelled,
                    usage=turn_usage.model_dump(),
                    research_only=True,
                    fallback_deterministic=False,
                )
            if inference.error_code and not inference.actions:
                raise ProviderUnavailableError(
                    inference.error_code,
                    inference.error_message or "provider error",
                    provider=provider_name,
                )
            actions = list(inference.actions)
        except ProviderUnavailableError as exc:
            errors.append(f"{exc.code}: {exc.message}")
            from .llm.deterministic import DeterministicProvider

            fallback = DeterministicProvider()
            fallback_deterministic = True
            provider_name = f"{exc.provider}+fallback_deterministic"
            model_name = fallback.model_name
            warnings.append(
                f"DETERMINISTIC FALLBACK (not live OpenAI): provider {exc.provider} "
                f"unavailable ({exc.code})."
            )
            inference = fallback.plan(plan_request)
            turn_usage = inference.usage or InferenceUsage()
            actions = list(inference.actions)
            if exc.code in {
                "missing_credentials",
                "hosted_not_enabled",
                "provider_not_enabled",
                "session_budget_exceeded",
                "auth_failed",
                "model_access_denied",
                "rate_limited",
                "provider_outage",
                "provider_unavailable",
                "timeout",
            }:
                warnings.append(exc.message)

        # Defense in depth: if the model still planned a conflicting path, replace it.
        if current_entry_offline_conflict(text=message, session_mode=sess.mode):
            gate_action = current_unavailable_action(
                text=message,
                session_mode=sess.mode,
                bound_symbol=sess.bound_symbol,
            )
            actions = [gate_action]
            warnings.append(
                "Backend overrode model plan: current-entry vs offline conflict → CANNOT_VERIFY."
            )

    tool_budget = budget.max_tool_calls
    tool_used = 0

    for action in actions:
        # Capture request metadata from planned params
        if action.params:
            request_kind = request_kind or action.params.get("request_kind")
            requested_symbol = requested_symbol or action.params.get("requested_symbol")
            requested_symbol = requested_symbol or action.params.get("symbol")
            requested_data_mode = requested_data_mode or action.params.get(
                "requested_data_mode"
            )
            if action.params.get("semantic_status"):
                force_status = str(action.params["semantic_status"])
            if action.params.get("verified") is False:
                force_unverified = True
            if action.name == "current_unavailable":
                request_kind = "current_entry"
                force_status = "CANNOT_VERIFY"
                force_unverified = True

        if action.kind in ("playbook", "tool", "explain_analysis"):
            if tool_used >= tool_budget:
                warnings.append("Tool-call budget exhausted; remaining plans skipped.")
                break
            tool_used += 1

        record, payload, w, evs = _execute_action(sess, action)
        tools_executed.append(record)
        warnings.extend(w)
        if evs:
            turn_evidence.extend(evs)

        if action.kind == "refuse":
            # Policy refuse is classified by backend intent/tool allowlist only.
            # Always use the trusted template — never untrusted model refuse prose.
            from .llm.intent import TRUSTED_REFUSAL_MARKDOWN

            draft_parts.append(TRUSTED_REFUSAL_MARKDOWN)
            trusted_refusal = True
            request_kind = request_kind or "policy_refuse"
            # Do not inherit sticky calculated values as a "verified trade plan"
            force_unverified = False
        elif action.kind == "respond" and action.draft_text:
            draft_parts.append(action.draft_text)
            if isinstance(payload, dict) and payload.get("respond_params"):
                rp = payload["respond_params"]
                request_kind = request_kind or rp.get("request_kind")
                requested_symbol = requested_symbol or rp.get("requested_symbol")
                requested_data_mode = requested_data_mode or rp.get("requested_data_mode")
                if rp.get("semantic_status"):
                    force_status = str(rp["semantic_status"])
                if rp.get("verified") is False:
                    force_unverified = True

        if action.kind == "explain_analysis" and isinstance(payload, dict):
            draft_parts.append(payload.get("explain_draft") or "")
            if payload.get("playbook_result"):
                playbook_result = payload["playbook_result"]
            force_status = force_status or payload.get("semantic_status")
            request_kind = "explain_entry_risk"
            requested_symbol = requested_symbol or payload.get("symbol")
            if payload.get("force_unverified"):
                force_unverified = True
            if not record.ok:
                errors.append(record.error_message or "explanation failed")

        if action.kind == "playbook" and payload:
            if payload.get("explain_draft") and payload.get("semantic_status"):
                # Failed playbook with cannot_verify narration
                draft_parts.append(payload["explain_draft"])
                force_status = str(payload["semantic_status"])
                force_unverified = True
                requested_symbol = requested_symbol or payload.get("symbol")
                # Do not keep prior symbol calculated values
                calc_clear = True
            else:
                calc_clear = False
                playbook_result = payload
                draft_parts.append(narrate_playbook_result(payload, mode=sess.mode))
            if not record.ok:
                errors.append(record.error_message or "playbook failed")
            if calc_clear:
                playbook_result = None

        if action.kind == "tool":
            if record.ok and payload:
                draft_parts.append(
                    narrate_tool_result(
                        record.name,
                        payload.get("data") or {},
                        ok=True,
                        error=None,
                    )
                )
            else:
                draft_parts.append(
                    narrate_tool_result(
                        record.name,
                        {},
                        ok=False,
                        error=record.error_message,
                    )
                )
                if record.error_code == "agent_tool_denied":
                    errors.append(record.error_message or "denied")
                elif not record.ok:
                    errors.append(record.error_message or "tool failed")

    draft = "\n\n".join(p for p in draft_parts if p).strip()

    # Turn-scoped calculated values only — never inherit another symbol's sticky bag
    calc: dict[str, Any] = {}
    if playbook_result and playbook_result.get("calculated_values"):
        pb_sym = str(playbook_result.get("symbol") or "").upper()
        req_sym = (requested_symbol or "").upper()
        if not req_sym or not pb_sym or pb_sym == req_sym:
            calc = dict(playbook_result["calculated_values"])

    turn_symbol = None
    if requested_symbol:
        turn_symbol = str(requested_symbol).upper()
    elif playbook_result and playbook_result.get("symbol"):
        turn_symbol = str(playbook_result["symbol"]).upper()
    elif sess.bound_symbol:
        turn_symbol = sess.bound_symbol

    # Prefer turn evidence; fall back to symbol-filtered session bag for explanations
    evidence_for_verify = turn_evidence or [
        ev
        for ev in sess.evidence_bag
        if not turn_symbol
        or not ev.get("symbol")
        or str(ev.get("symbol")).upper() == turn_symbol
    ]

    # Optional hosted synthesis from redacted evidence (still verifier-gated).
    # Never used when already on deterministic fallback.
    if (
        not fallback_deterministic
        and inference is not None
        and provider_name == "openai"
        and any(t.kind in ("playbook", "tool", "explain_analysis") and t.ok for t in tools_executed)
    ):
        digest = evidence_digest_for_model(
            tools_executed=[t.model_dump() for t in tools_executed],
            playbook_result=playbook_result,
            calculated_values=calc,
            evidence=evidence_for_verify,
        )
        composed = provider.compose_answer(
            plan_request,
            evidence_digest=digest,
            prior=inference,
        )
        if composed:
            draft = composed
            turn_usage = inference.usage or turn_usage
            warnings.append(
                "Answer drafted by OpenAI from redacted tool evidence; "
                "numbers still verified against original engine outputs."
            )

    # ORB / planned-risk explanation: require evidence-backed OR high/low/trigger.
    # If the model omits them, replace with authoritative composer narration.
    if (
        not trusted_refusal
        and not backend_current_conflict
        and (
            request_kind == "explain_entry_risk"
            or wants_orb_risk_explanation(message)
        )
        and (playbook_result or evidence_for_verify)
    ):
        draft, used_orb_fallback = apply_orb_explanation_fallback(
            draft=draft,
            symbol=str(turn_symbol or sess.bound_symbol or "SYMBOL"),
            mode=sess.mode,
            playbook_result=playbook_result,
            evidence=evidence_for_verify,
            calculated_values=calc,
        )
        if used_orb_fallback:
            request_kind = request_kind or "explain_entry_risk"
            warnings.append(
                "Model prose omitted required ORB evidence fields; "
                "replaced with evidence-backed engine explanation."
            )

    # Trusted policy refusals are not research trade plans — clear sticky calc for verify
    verify_calc = {} if trusted_refusal else calc
    verify_playbook = None if trusted_refusal else playbook_result
    verification: VerificationResult = verify_answer(
        draft_markdown=draft,
        evidence_bag=[] if trusted_refusal else evidence_for_verify,
        calculated_values=verify_calc,
        bound_symbol=sess.bound_symbol,
        expected_symbol=None if trusted_refusal else turn_symbol,
        playbook_result=verify_playbook,
        mode=sess.mode,
        requested_symbol=None if trusted_refusal else turn_symbol,
        requested_data_mode=requested_data_mode,
        request_kind=request_kind,
        force_status=None if trusted_refusal else force_status,
        force_unverified=False if trusted_refusal else force_unverified,
        trusted_refusal=trusted_refusal,
    )
    warnings.extend(verification.warnings)

    if tools_executed and all(
        (t.kind in ("playbook", "tool", "explain_analysis") and not t.ok)
        for t in tools_executed
        if t.kind in ("playbook", "tool", "explain_analysis")
    ) and any(
        t.kind in ("playbook", "tool", "explain_analysis") for t in tools_executed
    ):
        if not verification.status or verification.status == "CONDITIONS_MET":
            # Failed closed — never keep prior CONDITIONS_MET
            verification = VerificationResult(
                ok=True,
                verified=False,
                status=force_status or "CANNOT_VERIFY",
                bound_symbol=turn_symbol,
                warnings=warnings + ["Tool/playbook did not complete successfully."],
                safe_answer_markdown=draft
                or compose_structured_fallback(
                    status=force_status or "CANNOT_VERIFY",
                    symbol=turn_symbol,
                    calculated={},
                    playbook=None,
                    warnings=warnings,
                    mode=sess.mode,
                ),
                used_structured_fallback=not bool(draft),
            )

    if fallback_deterministic:
        banner = (
            "**Deterministic fallback** — this answer was produced by the local "
            "intent router, **not** live OpenAI / gpt-6-luna.\n\n"
        )
        if not (verification.safe_answer_markdown or "").startswith("**Deterministic fallback**"):
            verification = VerificationResult(
                ok=verification.ok,
                verified=verification.verified,
                status=verification.status,
                bound_symbol=verification.bound_symbol,
                warnings=verification.warnings,
                rejected_claims=verification.rejected_claims,
                accepted_claims=verification.accepted_claims,
                safe_answer_markdown=banner + (verification.safe_answer_markdown or ""),
                used_structured_fallback=verification.used_structured_fallback,
            )

    answer = verification.safe_answer_markdown
    sess.messages.append(ChatMessage(role=ChatRole.ASSISTANT, content=answer))
    # Accumulate advisory spend (local estimate — not a provider hard cap)
    sess.estimated_spend_usd = float(sess.estimated_spend_usd or 0.0) + float(
        turn_usage.estimated_cost_usd or 0.0
    )
    SESSION_STORE.save(sess)

    # Response evidence: this turn only (prevents UI mixing prior symbol cards)
    response_evidence = turn_evidence[-20:] if turn_evidence else []

    return AgentTurnResponse(
        session_id=sess.session_id,
        correlation_id=correlation_id,
        provider=provider_name,
        model=model_name,
        answer_markdown=answer,
        verified=verification.verified,
        status=verification.status,
        bound_symbol=sess.bound_symbol,
        mode=sess.mode,
        requested_symbol=turn_symbol,
        requested_data_mode=requested_data_mode or (
            "offline_fixture" if sess.mode == "offline_fixture" else "live_research"
        ),
        actual_data_mode=(
            (playbook_result or {}).get("data_mode")
            if playbook_result
            else sess.mode
        ),
        request_kind=request_kind,
        tools_executed=tools_executed,
        evidence=response_evidence,
        calculated_values=calc,
        warnings=warnings,
        errors=errors,
        verification=verification.model_dump(),
        playbook_result=playbook_result,
        cancelled=False,
        usage=turn_usage.model_dump(),
        research_only=True,
        fallback_deterministic=fallback_deterministic,
    )


def create_session(
    *,
    mode: str = "offline_fixture",
    clock_now: Optional[str] = None,
    bound_symbol: Optional[str] = None,
) -> AgentSession:
    return SESSION_STORE.create(
        mode=mode,
        clock_now=clock_now,
        bound_symbol=bound_symbol,
    )


def reset_session(session_id: str) -> AgentSession:
    sess = SESSION_STORE.get(session_id)
    sess.reset_conversation()
    SESSION_STORE.save(sess)
    return sess
