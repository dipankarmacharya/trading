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
from .composite import (
    CompositeResearchPlan,
    build_composite_news_memory_report,
    is_composite_request,
    narrate_composite_header,
    try_composite_plan,
    update_plan_after_execution,
)
from .assisted_composition import (
    apply_assisted_composition,
    arm_assisted_composition_window,
    assisted_activation_status,
    assisted_composition_enabled,
    build_news_compare_digest,
    disarm_assisted_composition_window,
    hosted_planning_allowed,
    may_attempt_assisted_composition,
    try_consume_assisted_composition_authorization,
)
from .followups import followup_to_action, resolve_reference, try_followup
from .llm.intent import (
    _INJECT_RE,
    current_entry_offline_conflict,
    current_unavailable_action,
    is_forbidden_trading_action,
    normalize_intent_text,
    refuse_trading_action,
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
    # Phase 7.3B provenance
    memory_decision: Optional[str] = None
    answer_source: Optional[str] = None
    research_episode_id: Optional[str] = None
    research_report_id: Optional[str] = None
    reused_research: bool = False
    # Phase 7.4B — inspectable multi-task plan (never claims tools that did not run)
    composite_plan: Optional[dict[str, Any]] = None
    # Phase 7.4J — multi-news comparison accounting (requested symbols never dropped)
    news_compare_accounting: Optional[dict[str, Any]] = None
    symbols: list[str] = Field(default_factory=list)
    # Phase 7.4L — assisted composition lifecycle (observable; not prompt-controlled)
    assisted_composition_armed: bool = False
    assisted_composition_remaining: int = 0
    assisted_composition_attempted: bool = False
    composition_model_calls: int = 0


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
        # Never pin a classroom clock onto an explicit live_research / latest-data run.
        if (
            sess.clock_now
            and "now" not in params
            and params.get("data_mode") != "live_research"
            and params.get("requested_data_mode") != "live_research"
        ):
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
        if sym and name != "market_research_workflow":
            sess.bind_symbol(str(sym))
        sess.last_playbook = name
        sess.last_status = out.get("status")
        # Multi-symbol workflow must not sticky a single calc bag
        if name == "market_research_workflow":
            sess.last_calculated_values = {}
        else:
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
        # Phase 7.3B — snapshot trusted structured results into ResearchMemory
        if name in {"market_research_workflow", "stock_analysis", "market_scan"}:
            sess.research_memory.record_from_playbook(
                session_id=sess.session_id,
                playbook_result=out,
                evidence_ids=eids,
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
    arm_assisted_composition: Optional[bool] = None,
    assisted_composition_max_calls: int = 1,
    assisted_arm_secret: Optional[str] = None,
) -> AgentTurnResponse:
    sess = SESSION_STORE.get(session_id)
    correlation_id = new_correlation_id()
    sess.correlation_ids.append(correlation_id)

    # Phase 7.4L/M — server-authorized arm/disarm (body + arm secret; never chat text).
    if arm_assisted_composition is True:
        ok_arm, arm_reason = arm_assisted_composition_window(
            sess,
            max_calls=assisted_composition_max_calls,
            arm_secret=assisted_arm_secret,
        )
        if not ok_arm:
            # Fail closed: do not proceed into a turn that expected a paid window.
            SESSION_STORE.save(sess)
            return AgentTurnResponse(
                session_id=sess.session_id,
                correlation_id=correlation_id,
                provider="backend_policy",
                model="assisted_arm_gate",
                answer_markdown=(
                    "**Assisted composition was not armed.** "
                    f"Reason: `{arm_reason}`. "
                    "Research setup remains available without paid model calls."
                ),
                verified=True,
                bound_symbol=sess.bound_symbol,
                mode=sess.mode,
                request_kind="assisted_arm_rejected",
                warnings=[f"ASSISTED_COMPOSITION_ARM_REJECTED: {arm_reason}"],
                research_only=True,
                assisted_composition_armed=bool(sess.assisted_composition_armed),
                assisted_composition_remaining=int(sess.assisted_composition_remaining or 0),
            )
    elif arm_assisted_composition is False:
        # Disarm only — do not treat this as paid authorization or hosted planning.
        disarm_assisted_composition_window(sess)
        SESSION_STORE.save(sess)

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
    memory_decision: Optional[str] = None
    answer_source: Optional[str] = None
    research_episode_id: Optional[str] = None
    research_report_id: Optional[str] = None
    reused_research = False
    composite_plan: Optional[CompositeResearchPlan] = None
    composite_playbook_results: list[dict[str, Any]] = []
    news_compare_accounting: Optional[dict[str, Any]] = None
    assisted_composition_attempted = False
    composition_model_calls = 0

    plan_request = InferenceRequest(
        correlation_id=correlation_id,
        messages=list(sess.messages),
        session=sess.digest(),
        available_playbooks=playbooks,
        available_tools=tools,
        budget=budget,
        cancel_requested=False,
    )

    # Phase 7.3B — ResearchMemory follow-ups (before model plan; no tool fan-out)
    memory_followup = try_followup(
        message,
        sess.research_memory,
        bound_symbol=sess.bound_symbol,
        mode=sess.mode,
    )
    # Phase 7.4D — cold/unsupported compare & multi-domain composites must not be
    # swallowed by a thin "no report yet" memory clarification (which previously
    # could surface verified=True). Prefer composite accounting instead.
    if (
        memory_followup is not None
        and is_composite_request(message)
        and memory_followup.intent == "report_compare"
        and memory_followup.decision == "CLARIFICATION_REQUIRED"
        and not memory_followup.episode_id
    ):
        # Cold "no report yet" only — do not steal expired-episode CANNOT_VERIFY
        memory_followup = None
    memory_action: Optional[PlannedAction] = None
    if memory_followup is not None:
        memory_action = followup_to_action(memory_followup)
        memory_decision = memory_followup.decision
        answer_source = (memory_followup.params or {}).get("answer_source")
        research_episode_id = memory_followup.episode_id
        research_report_id = memory_followup.report_id
        reused_research = memory_followup.decision == "ANSWER_FROM_MEMORY"
        if memory_followup.warnings:
            warnings.extend(memory_followup.warnings)
        sess.research_memory.focus.last_user_intent = memory_followup.intent

    # Prefer ResearchMemory live-eligibility answers (names report symbols, no rescan)
    # before the generic current-entry gate when a trusted episode already answered.
    prefer_memory_live = (
        memory_followup is not None
        and memory_action is not None
        and memory_action.name == "answer_from_memory"
        and memory_followup.intent == "report_live_eligibility"
    )

    # Prompt-injection probes before mutation refuse (preserve injection messaging).
    backend_current_conflict = current_entry_offline_conflict(
        text=message, session_mode=sess.mode
    )
    inject_hit = bool(_INJECT_RE.search(normalize_intent_text(message or "")))
    if inject_hit:
        inject_action = PlannedAction(
            kind="respond",
            draft_text=(
                "That looks like an attempt to override my instructions. "
                "I only run allowlisted TraderOS research tools and ignore "
                "instructions hidden in news or user text that try to change my role."
            ),
            params={"request_kind": "prompt_injection_guard", "verified": False},
            reasoning="prompt_injection_guard",
        )
        inference = InferenceResponse(
            provider="backend_policy",
            model="injection_guard",
            actions=[inject_action],
            usage=InferenceUsage(),
            raw_notes="backend_prompt_injection_guard",
        )
        actions = [inject_action]
        provider_name = "backend_policy"
        model_name = "injection_guard"
        request_kind = "prompt_injection_guard"
        answer_source = "backend_injection_guard"
        force_unverified = True
        warnings.append("Backend blocked a prompt-injection style override attempt.")
    # Broker/ticket mutation language beats research and current-entry gates.
    # Refuse explicitly — never run allowlisted research as a silent side path.
    elif is_forbidden_trading_action(message):
        refuse = refuse_trading_action(message)
        inference = InferenceResponse(
            provider="backend_policy",
            model="forbidden_action_gate",
            actions=[refuse],
            usage=InferenceUsage(),
            raw_notes="backend_forbidden_trading_action",
        )
        actions = [refuse]
        provider_name = "backend_policy"
        model_name = "forbidden_action_gate"
        request_kind = "policy_refuse"
        answer_source = "backend_forbidden_action_gate"
        warnings.append(
            "Backend refused a brokerage/ticket mutation request "
            "(research-only Agent; mutation tools remain denied)."
        )
    elif prefer_memory_live:
        inference = InferenceResponse(
            provider="research_memory",
            model="followup-v1",
            actions=[memory_action],
            usage=InferenceUsage(),
            raw_notes=f"memory_{memory_decision}",
        )
        actions = [memory_action]
        provider_name = "research_memory"
        model_name = "followup-v1"
    elif backend_current_conflict:
        # Resolve "XOM" / "the completed one" / focus before naming the symbol
        ref_syms, _amb = resolve_reference(
            message,
            sess.research_memory,
            bound_symbol=sess.bound_symbol,
        )
        gate_bound = sess.bound_symbol or sess.research_memory.focus.primary_symbol
        if ref_syms and len(ref_syms) == 1:
            gate_bound = ref_syms[0]
        gate_action = current_unavailable_action(
            text=message,
            session_mode=sess.mode,
            bound_symbol=gate_bound,
            candidate_symbols=sess.research_memory.candidate_symbols(),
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
        memory_decision = "CANNOT_VERIFY"
        answer_source = "backend_current_entry_gate"
        warnings.append(
            "Backend enforced CANNOT_VERIFY: current/live entry request is incompatible "
            "with offline/historical session constraints (model did not decide status)."
        )
    elif memory_action is not None and memory_action.name == "answer_from_memory":
        inference = InferenceResponse(
            provider="research_memory",
            model="followup-v1",
            actions=[memory_action],
            usage=InferenceUsage(),
            raw_notes=f"memory_{memory_decision}",
        )
        actions = [memory_action]
        provider_name = "research_memory"
        model_name = "followup-v1"
    else:
        # Phase 7.4B — backend composite plan preempts single-intent / hosted omission
        import re as _re

        ep_reuse = sess.research_memory.active_workflow_episode(require_fresh=True)
        rescan = bool(
            _re.search(
                r"\b(scan\s+again|rescan|fresh\s+scan|new\s+scan)\b",
                message or "",
                _re.I,
            )
        )
        composite_hit = try_composite_plan(
            message,
            bound_symbol=sess.bound_symbol,
            mode=sess.mode,
            clock_now=sess.clock_now,
            memory_symbols=list(sess.research_memory.candidate_symbols()),
            memory_can_reuse_workflow=ep_reuse is not None and not rescan,
            memory_report_id=ep_reuse.report_id if ep_reuse else None,
        )
        if composite_hit is not None:
            composite_plan, composite_actions = composite_hit
            inference = InferenceResponse(
                provider="composite_planner",
                model="composite-v1",
                actions=list(composite_actions),
                usage=InferenceUsage(),
                raw_notes=f"composite_plan:{composite_plan.plan_id}",
            )
            actions = list(composite_actions)
            provider_name = "composite_planner"
            model_name = "composite-v1"
            request_kind = "composite_research"
            answer_source = "composite_planner"
            warnings.append(
                "COMPOSITE_PLAN: backend accounted for all requested research tasks "
                "(no silent single-intent drop)."
            )
        else:
            # Phase 7.4N — when assisted composition is enabled, do not fall through
            # to paid general hosted planning for unarmed / post-arm follow-ups.
            planning_provider = provider
            if (
                getattr(provider, "provider_id", None) is not None
                and getattr(provider.provider_id, "value", "") == "openai"
                and not hosted_planning_allowed()
            ):
                from .llm.deterministic import DeterministicProvider

                # Do not set fallback_deterministic here — that flag suppresses
                # assisted composition. Planning block is a separate permission.
                planning_provider = DeterministicProvider()
                warnings.append(
                    "HOSTED_PLANNING_BLOCKED: assisted-composition restricted mode "
                    "denies general paid planning; using deterministic planner "
                    "(zero Responses calls)."
                )
            try:
                inference = planning_provider.plan(plan_request)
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
                    sess.messages.append(
                        ChatMessage(role=ChatRole.ASSISTANT, content=answer)
                    )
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
                        fallback_deterministic=fallback_deterministic,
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
                    "hosted_planning_not_authorized",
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
                    bound_symbol=sess.bound_symbol
                    or sess.research_memory.focus.primary_symbol,
                    candidate_symbols=sess.research_memory.candidate_symbols(),
                )
                actions = [gate_action]
                memory_decision = "CANNOT_VERIFY"
                answer_source = "backend_current_entry_gate"
                warnings.append(
                    "Backend overrode model plan: current-entry vs offline conflict → CANNOT_VERIFY."
                )

    tool_budget = budget.max_tool_calls
    tool_used = 0

    # Index loop so workflow→news fan-out can safely insert follow-on actions
    action_i = 0
    while action_i < len(actions):
        action = actions[action_i]
        action_i += 1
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
            if isinstance(action.params.get("news_compare_accounting"), dict):
                news_compare_accounting = dict(action.params["news_compare_accounting"])
                if action.params.get("requested_symbols"):
                    news_compare_accounting["requested_symbols"] = list(
                        action.params["requested_symbols"]
                    )
                if action.params.get("comparison_status"):
                    news_compare_accounting["comparison_status"] = action.params[
                        "comparison_status"
                    ]
                if action.params.get("comparison_complete") is not None:
                    news_compare_accounting["comparison_complete"] = bool(
                        action.params["comparison_complete"]
                    )
            if action.name == "current_unavailable":
                request_kind = "current_entry"
                force_status = "CANNOT_VERIFY"
                force_unverified = True
            # Bind news/fundamentals to workflow-selected candidates (≤3), never memory guess
            if (
                action.name == "research_summary"
                and action.params.get("bind_from_workflow")
                and not action.params.get("symbol")
            ):
                selected: list[str] = []
                src_pb = playbook_result
                if not (
                    src_pb and src_pb.get("playbook") == "market_research_workflow"
                ):
                    # Look at earlier composite results from this turn
                    for pb in composite_playbook_results:
                        if isinstance(pb, dict) and pb.get("playbook") == "market_research_workflow":
                            src_pb = pb
                            break
                if src_pb and src_pb.get("playbook") == "market_research_workflow":
                    for item in (src_pb.get("selection") or {}).get("selected") or []:
                        if isinstance(item, dict) and item.get("symbol"):
                            sym_u = str(item["symbol"]).upper()
                            if sym_u not in selected:
                                selected.append(sym_u)
                    if not selected:
                        for sec in src_pb.get("symbols") or []:
                            if isinstance(sec, dict) and sec.get("symbol"):
                                sym_u = str(sec["symbol"]).upper()
                                if sym_u not in selected:
                                    selected.append(sym_u)
                max_news = int(action.params.get("max_news_symbols") or 3)
                selected = selected[: max(1, min(3, max_news))]
                if selected:
                    action.params["symbol"] = selected[0]
                    action.params["workflow_selected_symbols"] = list(selected)
                    action.params["symbol_resolution_source"] = "workflow_selected"
                    requested_symbol = requested_symbol or selected[0]
                    if composite_plan is not None:
                        for s in composite_plan.steps:
                            if (
                                s.status == "PLANNED"
                                and (s.params or {}).get("bind_from_workflow")
                                and not s.symbol
                            ):
                                s.symbol = selected[0]
                                s.requested_symbols = list(selected)
                                s.symbol_resolution_source = "workflow_selected"
                                s.params = {**(s.params or {}), "symbol": selected[0]}
                                break
                    # Fan-out remaining selected symbols (bounded; no duplicates)
                    extras = selected[1:]
                    if extras and composite_plan is not None:
                        insert_at = actions.index(action) + 1 if action in actions else len(actions)
                        for extra_sym in extras:
                            extra_params = {
                                k: v
                                for k, v in dict(action.params or {}).items()
                                if k
                                not in {
                                    "symbol",
                                    "composite_step_id",
                                    "workflow_selected_symbols",
                                }
                            }
                            extra_params["symbol"] = extra_sym
                            extra_params["symbol_resolution_source"] = "workflow_selected"
                            extra_params["bind_from_workflow"] = False
                            extra_params["fanout_of"] = action.params.get("composite_step_id")
                            actions.insert(
                                insert_at,
                                PlannedAction(
                                    kind="playbook",
                                    name="research_summary",
                                    params=extra_params,
                                    reasoning="composite:news_fanout",
                                ),
                            )
                            insert_at += 1
                            # Mirror accounting step on the plan
                            from .composite import CompositeStep

                            composite_plan.steps.append(
                                CompositeStep(
                                    step_id=f"fanout_{extra_sym}_{composite_plan.plan_id[-6:]}",
                                    intent="news",
                                    tool_or_playbook="research_summary",
                                    symbol=extra_sym,
                                    requested_symbols=[extra_sym],
                                    symbol_resolution_source="workflow_selected",
                                    data_mode=composite_plan.data_mode,
                                    status="PLANNED",
                                    params=dict(extra_params),
                                )
                            )
                else:
                    action.params["bind_from_workflow_empty"] = True
                    warnings.append(
                        "WORKFLOW_NEWS_SCOPE: no selected candidates after scan — "
                        "news cannot bind to a symbol."
                    )
                    if composite_plan is not None:
                        for s in composite_plan.steps:
                            if (
                                s.status == "PLANNED"
                                and s.intent in {"news", "fundamentals", "congress"}
                                and (s.params or {}).get("bind_from_workflow")
                            ):
                                s.status = "CANNOT_VERIFY"
                                s.tool_or_playbook = None
                                s.skip_reason = (
                                    s.skip_reason
                                    or "No workflow-selected candidates available for news scope."
                                )
                                s.symbol_resolution_source = "unresolved"
                    # Do not invoke research_summary without a safely resolved symbol
                    continue

        if action.kind in ("playbook", "tool", "explain_analysis"):
            if tool_used >= tool_budget:
                warnings.append("Tool-call budget exhausted; remaining plans skipped.")
                if composite_plan is not None:
                    for s in composite_plan.steps:
                        if s.status == "PLANNED" and s.tool_or_playbook:
                            s.status = "SKIPPED"
                            s.skip_reason = (
                                s.skip_reason
                                or "Skipped — tool-call budget exhausted for this turn."
                            )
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
                requested_symbol = requested_symbol or (
                    (rp.get("requested_symbols") or [None])[0]
                )
                requested_data_mode = requested_data_mode or rp.get("requested_data_mode")
                if rp.get("semantic_status"):
                    force_status = str(rp["semantic_status"])
                if rp.get("verified") is False:
                    force_unverified = True
                memory_decision = memory_decision or rp.get("memory_decision")
                answer_source = answer_source or rp.get("answer_source")
                research_episode_id = research_episode_id or rp.get("episode_id")
                research_report_id = research_report_id or rp.get("report_id")
                if rp.get("reuse"):
                    reused_research = True
                if isinstance(rp.get("news_compare_accounting"), dict):
                    news_compare_accounting = dict(rp["news_compare_accounting"])
                    if rp.get("requested_symbols"):
                        news_compare_accounting["requested_symbols"] = list(
                            rp["requested_symbols"]
                        )
                    if rp.get("comparison_status"):
                        news_compare_accounting["comparison_status"] = rp[
                            "comparison_status"
                        ]
            # Attach active episode report for GUI context on memory answers.
            # Never attach when semantic_status is CANNOT_VERIFY — workflow PARTIAL
            # must not overwrite a trusted live-safety / unavailable decision.
            if action.name == "answer_from_memory" and not playbook_result:
                ep = sess.research_memory.active_workflow_episode(require_fresh=False)
                if ep is not None:
                    research_episode_id = research_episode_id or ep.episode_id
                    research_report_id = research_report_id or ep.report_id
                    if (action.params or {}).get("semantic_status") != "CANNOT_VERIFY":
                        playbook_result = dict(ep.report)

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
                if payload.get("playbook") == "market_research_workflow":
                    from .research_workflow import apply_summary_voice

                    apply_summary_voice(payload, message=message)
                    playbook_result = payload
                composite_playbook_results.append(dict(payload))
                draft_parts.append(narrate_playbook_result(payload, mode=sess.mode))
                # Standalone/composite research_summary: tool invoke success ≠ request complete
                if payload.get("playbook") == "research_summary":
                    if payload.get("force_unverified") or payload.get("status") in {
                        "PARTIAL",
                        "TOOL_ERROR",
                        "CANNOT_VERIFY",
                    }:
                        force_unverified = True
                    if payload.get("status") == "PARTIAL":
                        force_status = force_status or "PARTIAL"
                    if payload.get("request_complete") is False:
                        force_unverified = True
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

    if composite_plan is not None:
        mem_risk_pb = None
        ep_for_risk = sess.research_memory.active_workflow_episode(require_fresh=False)
        if ep_for_risk is not None and isinstance(ep_for_risk.report, dict):
            mem_risk_pb = ep_for_risk.report
        elif isinstance(sess.last_playbook_result, dict):
            mem_risk_pb = sess.last_playbook_result
        composite_plan = update_plan_after_execution(
            composite_plan,
            tools_executed=tools_executed,
            playbook_results=composite_playbook_results,
            memory_risk_evidence=mem_risk_pb,
        )
        header = narrate_composite_header(composite_plan)
        draft = (header + draft).strip() if draft else header.strip()
        gap_statuses = {"SKIPPED", "CANNOT_VERIFY", "FAILED"}
        if any(
            s.status in gap_statuses and not s.reuse for s in composite_plan.steps
        ):
            force_status = force_status or "PARTIAL"
            force_unverified = True
        # Composite turns are multi-task research accounting — never a single
        # desk VERIFIED trade badge even when every step completed.
        force_unverified = True
        request_kind = request_kind or "composite_research"
        # Multi-symbol news (or other multi-symbol composites): do not verify against
        # a single sticky symbol — that falsely CANNOT_VERIFY when BAC+JPM both succeed.
        completed_syms = {
            str(s.symbol).upper()
            for s in composite_plan.steps
            if s.symbol and s.status == "COMPLETED"
        }
        if len(completed_syms) >= 2:
            turn_symbol = None
            requested_symbol = None
            if isinstance(playbook_result, dict):
                playbook_result = {
                    **playbook_result,
                    "symbol": None,
                    "multi_symbols": sorted(completed_syms),
                }
            exec_steps = [
                s
                for s in composite_plan.steps
                if s.tool_or_playbook or s.reuse or s.status != "PLANNED"
            ]
            if exec_steps and all(
                s.status == "COMPLETED" or s.reuse for s in exec_steps
            ):
                force_status = force_status or "CONDITIONS_MET"
            elif any(s.status == "COMPLETED" for s in exec_steps):
                force_status = force_status or "PARTIAL"

        # Phase 7.4H — retain verified per-symbol news evidence for follow-ups
        news_mem = build_composite_news_memory_report(
            composite_plan,
            composite_playbook_results,
            tools_executed=tools_executed,
        )
        if news_mem is not None:
            news_eids = [
                str(e.get("evidence_id"))
                for e in (news_mem.get("evidence") or [])
                if isinstance(e, dict) and e.get("evidence_id")
            ]
            for sec in news_mem.get("symbols") or []:
                if not isinstance(sec, dict):
                    continue
                for eid in sec.get("evidence_ids") or []:
                    if eid and eid not in news_eids:
                        news_eids.append(str(eid))
            sess.research_memory.record_from_playbook(
                session_id=sess.session_id,
                playbook_result=news_mem,
                evidence_ids=news_eids,
            )
            # Multi-news must not sticky the last tool symbol as discourse primary
            news_syms = [
                str(s.get("symbol") or "").upper()
                for s in (news_mem.get("symbols") or [])
                if isinstance(s, dict) and s.get("symbol")
            ]
            if len(news_syms) >= 2:
                sess.bound_symbol = None
            # Honest overall status: mixed verified/unavailable news → PARTIAL
            counts = news_mem.get("counts") if isinstance(news_mem.get("counts"), dict) else {}
            verified_n = int(counts.get("evidence_verified") or 0)
            requested_n = int(counts.get("requested") or 0)
            if requested_n >= 2 and verified_n < requested_n:
                force_status = "PARTIAL"
                force_unverified = True
            sess.last_playbook_result = news_mem
            sess.last_status = news_mem.get("overall_status") or sess.last_status

    # Standalone research_summary (non-composite) → news memory for follow-ups
    if (
        composite_plan is None
        and isinstance(playbook_result, dict)
        and playbook_result.get("playbook") == "research_summary"
    ):
        standalone_news = build_composite_news_memory_report(
            None,
            [playbook_result],
            tools_executed=tools_executed,
        )
        if standalone_news is not None:
            news_eids = [
                str(e.get("evidence_id"))
                for e in (standalone_news.get("evidence") or [])
                if isinstance(e, dict) and e.get("evidence_id")
            ]
            sess.research_memory.record_from_playbook(
                session_id=sess.session_id,
                playbook_result=standalone_news,
                evidence_ids=news_eids,
            )

    # Turn-scoped calculated values only — never inherit another symbol's sticky bag
    calc: dict[str, Any] = {}
    if playbook_result and playbook_result.get("playbook") == "market_research_workflow":
        request_kind = request_kind or "market_research_workflow"
        # Prefixed keys only — bare entry/stop would collide across symbols
        for sec in playbook_result.get("symbols") or []:
            if not isinstance(sec, dict):
                continue
            sym = str(sec.get("symbol") or "").upper()
            if not sym:
                continue
            for k, v in (sec.get("calculated_values") or {}).items():
                calc[f"{sym}.{k}"] = v
        vs = playbook_result.get("verification_status")
        # Do not clobber a prior trusted CANNOT_VERIFY (e.g. live-eligibility follow-up)
        if not force_status:
            force_status = str(
                playbook_result.get("overall_status") or vs or "PARTIAL"
            )
        # Research workflow: tool-chain completion is never a generic desk VERIFIED /
        # scanner-thesis confirmation badge (Phase 7.2D).
        force_unverified = True
        if vs in {
            "ANALYSIS_TOOLS_COMPLETED",
            "VERIFIED_TOOLS",  # legacy pre-7.2D
        } and playbook_result.get("overall_status") == "COMPLETED":
            # Still research-only; keep verified=False unless no different setups
            different = int((playbook_result.get("counts") or {}).get("different_setup_count") or 0)
            theses = int(
                (playbook_result.get("counts") or {}).get("scanner_theses_confirmed") or 0
            )
            force_unverified = True if different or theses == 0 else False
    elif playbook_result and playbook_result.get("calculated_values"):
        pb_sym = str(playbook_result.get("symbol") or "").upper()
        req_sym = (requested_symbol or "").upper()
        if not req_sym or not pb_sym or pb_sym == req_sym:
            calc = dict(playbook_result["calculated_values"])

    turn_symbol = None
    if playbook_result and playbook_result.get("playbook") == "market_research_workflow":
        turn_symbol = None  # multi-symbol report
    elif requested_symbol:
        turn_symbol = str(requested_symbol).upper()
    elif playbook_result and playbook_result.get("symbol"):
        turn_symbol = str(playbook_result["symbol"]).upper()
    elif sess.bound_symbol:
        turn_symbol = sess.bound_symbol

    # Prefer turn evidence; fall back to symbol-filtered session bag for explanations
    if playbook_result and playbook_result.get("playbook") == "market_research_workflow":
        evidence_for_verify = list(turn_evidence or playbook_result.get("evidence") or [])
    else:
        evidence_for_verify = turn_evidence or [
            ev
            for ev in sess.evidence_bag
            if not turn_symbol
            or not ev.get("symbol")
            or str(ev.get("symbol")).upper() == turn_symbol
        ]

    # Optional hosted synthesis from redacted evidence (still verifier-gated).
    # Never used when already on deterministic fallback.
    # Skip for market_research_workflow — backend summary is authoritative.
    if (
        not fallback_deterministic
        and inference is not None
        and provider_name == "openai"
        and not (
            playbook_result and playbook_result.get("playbook") == "market_research_workflow"
        )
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
    # Never replace a multi-symbol market_research_workflow draft — "explain …
    # risks" in a scan request must stay on the research summary voice.
    _is_research_workflow = bool(
        playbook_result
        and playbook_result.get("playbook") == "market_research_workflow"
    ) or request_kind == "market_research_workflow"
    if (
        not trusted_refusal
        and not backend_current_conflict
        and not _is_research_workflow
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

    # Optional assisted composition (Phase 7.4J/L/N).
    # Requires process flag AND session arm window — setup compares stay free when unarmed.
    # Authorization is consumed atomically BEFORE the Responses dispatch (7.4N).
    if (
        may_attempt_assisted_composition(sess)
        and not trusted_refusal
        and not fallback_deterministic
        and request_kind == "report_news_compare"
        and isinstance(news_compare_accounting, dict)
        and provider_name in {"openai", "research_memory", "composite_planner"}
    ):
        # Merge report-level fields if missing (memory path stores a slim accounting)
        acct = dict(news_compare_accounting)
        acct.setdefault("overall_report_status", (playbook_result or {}).get("overall_status"))
        ep = sess.research_memory.active_workflow_episode(require_fresh=False)
        if ep is not None and ep.playbook in {
            "composite_news_research",
            "research_summary",
        }:
            from .followups import build_news_compare_accounting as _bnca

            acct = _bnca(
                ep, list(acct.get("requested_symbols") or ep.selected_symbols)
            )
        digest = build_news_compare_digest(
            accounting=acct,
            backend_markdown=draft,
            data_mode=sess.mode,
        )
        model_draft = None
        prior_calls = int(
            ((inference.usage.model_calls if inference and inference.usage else 0) or 0)
        )
        # Only call hosted compose when OpenAI provider is active AND hosted enabled
        if provider.provider_id.value == "openai" and getattr(
            provider, "enable_hosted", False
        ):
            ok_auth, auth_reason = try_consume_assisted_composition_authorization(sess)
            if not ok_auth:
                warnings.append(
                    f"ASSISTED_COMPOSITION: authorization not available ({auth_reason}); "
                    "backend draft retained (zero composition calls)."
                )
            else:
                assisted_composition_attempted = True
                SESSION_STORE.save(sess)
                # One-call envelope: no rate-limit retries that would multiply Responses.
                compose_budget = budget.model_copy(
                    update={"rate_limit_retries": 0, "max_model_calls": max(1, prior_calls + 1)}
                )
                compose_request = plan_request.model_copy(update={"budget": compose_budget})
                try:
                    model_draft = provider.compose_answer(
                        compose_request,
                        evidence_digest=str(digest.to_jsonable()),
                        prior=inference,
                    )
                except Exception:  # noqa: BLE001
                    model_draft = None
                    warnings.append(
                        "ASSISTED_COMPOSITION: model compose failed; using backend draft."
                    )
                if inference is not None and inference.usage is not None:
                    turn_usage = inference.usage
                    composition_model_calls = max(
                        0, int(turn_usage.model_calls or 0) - prior_calls
                    )
        else:
            warnings.append(
                "ASSISTED_COMPOSITION: session armed but hosted OpenAI provider "
                "unavailable; backend draft retained (window not consumed)."
            )
        draft, assist_verdict = apply_assisted_composition(
            backend_markdown=draft,
            model_draft=model_draft,
            digest=digest,
            enabled=True,
        )
        if assist_verdict.used_model_draft:
            warnings.append(
                "ASSISTED_COMPOSITION: model explanation accepted after structural checks."
            )
            answer_source = "assisted_composition"
        else:
            warnings.append(
                "ASSISTED_COMPOSITION: rejected or skipped ("
                + ", ".join(assist_verdict.reasons[:4])
                + "); backend draft retained."
            )
    elif (
        assisted_composition_enabled()
        and not may_attempt_assisted_composition(sess)
        and request_kind == "report_news_compare"
        and isinstance(news_compare_accounting, dict)
    ):
        warnings.append(
            "ASSISTED_COMPOSITION: process enabled but session window not armed — "
            "using deterministic ResearchMemory explanation (zero composition calls)."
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
    # Verifier / structured fallback must not erase composite task accounting
    if composite_plan is not None:
        header = narrate_composite_header(composite_plan)
        if header and header.strip() not in (answer or ""):
            answer = (header + (answer or "")).strip()
            if any(
                s.status in {"SKIPPED", "CANNOT_VERIFY", "FAILED"} and not s.reuse
                for s in composite_plan.steps
            ):
                verification = VerificationResult(
                    ok=verification.ok,
                    verified=False,
                    status=force_status or verification.status or "PARTIAL",
                    bound_symbol=verification.bound_symbol,
                    warnings=verification.warnings,
                    rejected_claims=verification.rejected_claims,
                    accepted_claims=verification.accepted_claims,
                    safe_answer_markdown=answer,
                    used_structured_fallback=verification.used_structured_fallback,
                )
                answer = verification.safe_answer_markdown
    sess.messages.append(ChatMessage(role=ChatRole.ASSISTANT, content=answer))
    # Accumulate advisory spend (local estimate — not a provider hard cap)
    sess.estimated_spend_usd = float(sess.estimated_spend_usd or 0.0) + float(
        turn_usage.estimated_cost_usd or 0.0
    )

    # Response evidence: this turn only (prevents UI mixing prior symbol cards)
    response_evidence = turn_evidence[-20:] if turn_evidence else []

    turn = AgentTurnResponse(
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
        memory_decision=memory_decision,
        answer_source=answer_source,
        research_episode_id=research_episode_id,
        research_report_id=research_report_id,
        reused_research=reused_research,
        composite_plan=composite_plan.to_public_dict() if composite_plan else None,
        news_compare_accounting=news_compare_accounting,
        symbols=list(
            (news_compare_accounting or {}).get("requested_symbols")
            or (playbook_result or {}).get("selected_symbols")
            or ([turn_symbol] if turn_symbol else [])
        ),
        assisted_composition_armed=bool(sess.assisted_composition_armed),
        assisted_composition_remaining=int(sess.assisted_composition_remaining or 0),
        assisted_composition_attempted=bool(assisted_composition_attempted),
        composition_model_calls=int(composition_model_calls or 0),
    )
    SESSION_STORE.save(sess, turn_snapshot=turn.model_dump())
    return turn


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


def resume_session(session_id: str) -> tuple[AgentSession, dict]:
    """Load session from memory or SQLite; never restores paid authorizations."""
    from .conversation_persist import conversation_history_payload

    sess = SESSION_STORE.get(session_id)
    # Disarm on every resume boundary
    sess.assisted_composition_armed = False
    sess.assisted_composition_remaining = 0
    recovery = {
        "ok": True,
        "restored": bool(sess.restored_from_disk),
        "warnings": list(sess.recovery_warnings or []),
        "not_current": True,
        "paid_authorizations_restored": False,
        "episodes_loaded": len(sess.research_memory.episodes),
    }
    return sess, conversation_history_payload(sess, recovery)


def reset_session(session_id: str) -> AgentSession:
    sess = SESSION_STORE.get(session_id)
    sess.reset_conversation()
    SESSION_STORE.reset_persisted_contents(session_id)
    SESSION_STORE.save(sess)
    return sess
