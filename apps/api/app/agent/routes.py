"""HTTP surface for Phase 6.1 registry/playbooks + Phase 6.2 conversation."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from .adapters import invoke_tool
from .llm import get_provider
from .assisted_composition import (
    ASSISTED_ARM_SECRET_HEADER,
    assisted_activation_status,
)
from .conversation_persist import (
    conversation_history_payload,
    delete_conversation,
    list_conversations,
)
from .orchestrator import create_session, handle_message, reset_session, resume_session
from .permissions import AgentPermissionError
from .playbooks import PLAYBOOKS, run_playbook
from .registry import get_tool, list_tools, registry_summary
from .session import SESSION_STORE

router = APIRouter(prefix="/api/agent", tags=["agent"])


class ToolInvokeBody(BaseModel):
    tool_id: str
    params: dict[str, Any] = Field(default_factory=dict)


class PlaybookBody(BaseModel):
    playbook: str
    params: dict[str, Any] = Field(default_factory=dict)


class SessionCreateBody(BaseModel):
    mode: str = "offline_fixture"
    clock_now: Optional[str] = None
    bound_symbol: Optional[str] = None


class MessageBody(BaseModel):
    message: str = Field(..., min_length=1)
    cancel: bool = False
    # Phase 7.4L/M — composition window flag (NOT derived from message text).
    # Also requires ALLOW_SESSION_ARM + matching X-TraderOS-Assisted-Arm-Secret header.
    arm_assisted_composition: Optional[bool] = None
    assisted_composition_max_calls: int = Field(default=1, ge=1, le=3)


def _http_agent_error(exc: AgentPermissionError) -> HTTPException:
    status = 403 if exc.code in {
        "agent_tool_denied",
        "agent_tool_not_callable",
        "symbol_contamination",
    } else 400
    if exc.code in {"unknown_tool", "unknown_playbook", "unknown_session"}:
        status = 404
    return HTTPException(
        status_code=status,
        detail={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "tool_id": exc.tool_id,
            }
        },
    )


@router.get("/registry")
def agent_registry(executable_only: bool = False) -> dict[str, Any]:
    specs = list_tools(executable_only=executable_only)
    return {
        "what": "Phase 6.1 allowlisted agent tool registry",
        "why": "Deterministic tool execution without LLM",
        "phase": "6.1",
        "summary": registry_summary(),
        "tools": [
            {
                "tool_id": s.tool_id,
                "description": s.description,
                "permission": s.permission.value,
                "side_effects": s.side_effects,
                "engine_skill": s.engine_skill,
                "api_route": s.api_route,
                "callable": s.callable,
                "timeout_sec": s.timeout_sec,
                "supports_historical": s.supports_historical,
                "supports_live": s.supports_live,
                "prerequisites": s.prerequisites,
                "input_schema": s.input_schema,
            }
            for s in specs
        ],
    }


@router.get("/registry/{tool_id}")
def agent_registry_tool(tool_id: str) -> dict[str, Any]:
    try:
        s = get_tool(tool_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": f"registry entry for {tool_id}",
        "why": "inspect permission and schemas",
        "tool": {
            "tool_id": s.tool_id,
            "description": s.description,
            "permission": s.permission.value,
            "side_effects": s.side_effects,
            "engine_skill": s.engine_skill,
            "api_route": s.api_route,
            "callable": s.callable,
            "timeout_sec": s.timeout_sec,
            "input_schema": s.input_schema,
            "output_schema": s.output_schema,
            "prerequisites": s.prerequisites,
        },
    }


@router.post("/tools/invoke")
def agent_invoke_tool(body: ToolInvokeBody) -> dict[str, Any]:
    try:
        result = invoke_tool(body.tool_id, body.params)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": f"invoked agent tool {body.tool_id}",
        "why": "allowlisted adapter over existing engine/API services",
        "ok": result.ok,
        "tool_id": result.tool_id,
        "error_code": result.error_code,
        "error_message": result.error_message,
        "evidence": result.evidence.model_dump(),
        "data": result.data,
    }


@router.get("/playbooks")
def agent_list_playbooks() -> dict[str, Any]:
    return {
        "what": "deterministic Phase 6.1 playbooks",
        "why": "structured research without LLM routing",
        "playbooks": sorted(PLAYBOOKS.keys()),
    }


@router.post("/playbooks/run")
def agent_run_playbook(body: PlaybookBody) -> dict[str, Any]:
    try:
        out = run_playbook(body.playbook, body.params)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": f"ran playbook {body.playbook}",
        "why": "deterministic orchestration of allowlisted tools",
        "phase": "6.1",
        "result": out,
    }


# --- Phase 6.2 conversational API ---


@router.get("/provider")
def agent_provider_status() -> dict[str, Any]:
    provider = get_provider()
    health = provider.health()
    # Never expose secret material — boolean credential presence only.
    if "has_api_key" not in health and hasattr(provider, "api_key"):
        health["has_api_key"] = bool(getattr(provider, "api_key", "") or "")
    health["research_only"] = True
    activation = assisted_activation_status()
    health.update(activation)
    return {
        "what": "Phase 6.2/7.1 model provider status",
        "why": "Inspect configured inference backend without exposing secrets",
        "phase": "7.4L",
        "health": health,
        "assisted_composition": activation,
        "default_note": (
            "Default provider is deterministic (zero cost). "
            "OpenAI Responses (gpt-6-luna) requires TRADEROS_AGENT_LLM_PROVIDER=openai, "
            "TRADEROS_AGENT_LLM_ENABLE_HOSTED=true, and OPENAI_API_KEY "
            "(or TRADEROS_AGENT_LLM_API_KEY). Assisted composition additionally requires "
            "ENABLE_ASSISTED_COMPOSITION plus a server-authorized session arm window "
            "(ALLOW_SESSION_ARM); chat text alone cannot enable paid composition. "
            "Assisted enablement blocks general hosted planning unless "
            "ALLOW_HOSTED_PLANNING is explicitly set (Phase 7.4N). "
            "See TRADEROS_AGENT_MODEL_OPTIONS.md."
        ),
    }


@router.get("/conversations")
def agent_list_conversations(
    mode: Optional[str] = None, limit: int = 30
) -> dict[str, Any]:
    """List locally persisted research conversations (single-user local access)."""
    items = list_conversations(mode=mode, limit=limit)
    return {
        "what": "persisted agent conversations",
        "why": "reopen prior research without inventing evidence",
        "phase": "7.5",
        "access_model": "local_single_user",
        "note": (
            "Session IDs are continuity handles for this local TraderOS instance, "
            "not proof of remote authentication. Do not expose this API on a public network."
        ),
        "conversations": items,
    }


@router.post("/session")
def agent_create_session(body: SessionCreateBody) -> dict[str, Any]:
    sess = create_session(
        mode=body.mode,
        clock_now=body.clock_now,
        bound_symbol=body.bound_symbol,
    )
    return {
        "what": "created agent conversation session",
        "why": "preserve symbol/mode context across follow-ups",
        "phase": "7.5",
        "session": {
            "session_id": sess.session_id,
            "mode": sess.mode,
            "clock_now": sess.clock_now,
            "bound_symbol": sess.bound_symbol,
            "created_at": sess.created_at,
            "restored_from_disk": False,
            "assisted_composition_armed": False,
            "assisted_composition_remaining": 0,
        },
    }


@router.post("/session/{session_id}/resume")
def agent_resume_session(session_id: str) -> dict[str, Any]:
    """Hydrate a conversation from memory or SQLite after refresh/restart.

    Never restores paid assisted-composition arms. Restored research is not current.
    """
    try:
        sess, payload = resume_session(session_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": "resumed agent conversation",
        "why": "restore trusted ResearchMemory without rerunning tools or paid inference",
        "phase": "7.5",
        "access_model": "local_single_user",
        **payload,
        "session": {
            **payload["session"],
            "assisted_composition_armed": False,
            "assisted_composition_remaining": 0,
            "assisted_composition_attempts": int(sess.assisted_composition_attempts or 0),
        },
    }


@router.get("/session/{session_id}/history")
def agent_session_history(session_id: str) -> dict[str, Any]:
    try:
        sess = SESSION_STORE.get(session_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    recovery = {
        "ok": True,
        "restored": bool(sess.restored_from_disk),
        "warnings": list(sess.recovery_warnings or []),
        "not_current": True,
        "paid_authorizations_restored": False,
    }
    return {
        "what": "agent conversation history",
        "phase": "7.5",
        **conversation_history_payload(sess, recovery),
    }


@router.delete("/session/{session_id}")
def agent_delete_session(session_id: str) -> dict[str, Any]:
    try:
        # Ensure it exists (memory or disk)
        SESSION_STORE.get(session_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    SESSION_STORE.delete(session_id)
    try:
        delete_conversation(session_id)
    except Exception:  # noqa: BLE001
        pass
    return {
        "what": "deleted agent conversation",
        "session_id": session_id,
        "deleted": True,
    }


@router.get("/session/{session_id}")
def agent_get_session(session_id: str) -> dict[str, Any]:
    try:
        sess = SESSION_STORE.get(session_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": "agent session snapshot",
        "session": {
            "session_id": sess.session_id,
            "mode": sess.mode,
            "clock_now": sess.clock_now,
            "bound_symbol": sess.bound_symbol,
            "message_count": len(sess.messages),
            "evidence_ids": sess.evidence_ids,
            "last_status": sess.last_status,
            "last_playbook": sess.last_playbook,
            "last_calculated_values": sess.last_calculated_values,
            "created_at": sess.created_at,
            "updated_at": sess.updated_at,
            "restored_from_disk": bool(sess.restored_from_disk),
            "recovery_warnings": list(sess.recovery_warnings or []),
            # Always report disarmed after get — UI must not assume restored arms
            "assisted_composition_armed": False,
            "assisted_composition_remaining": 0,
            "assisted_composition_attempts": int(sess.assisted_composition_attempts or 0),
            "estimated_spend_usd": float(sess.estimated_spend_usd or 0.0),
            "research_episode_count": len(sess.research_memory.episodes),
        },
    }


@router.get("/session/{session_id}/evidence")
def agent_session_evidence(session_id: str) -> dict[str, Any]:
    try:
        sess = SESSION_STORE.get(session_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": "session evidence bag",
        "session_id": session_id,
        "evidence": sess.evidence_bag,
    }


@router.post("/session/{session_id}/message")
def agent_session_message(
    session_id: str,
    body: MessageBody,
    x_traderos_assisted_arm_secret: Optional[str] = Header(
        default=None, alias=ASSISTED_ARM_SECRET_HEADER
    ),
) -> dict[str, Any]:
    try:
        turn = handle_message(
            session_id,
            body.message,
            cancel=body.cancel,
            arm_assisted_composition=body.arm_assisted_composition,
            assisted_composition_max_calls=body.assisted_composition_max_calls,
            assisted_arm_secret=x_traderos_assisted_arm_secret,
        )
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": "agent conversational turn",
        "why": "NL → allowlisted playbooks/tools → verified answer",
        "phase": "7.4M",
        "turn": turn.model_dump(),
    }


@router.post("/session/{session_id}/reset")
def agent_session_reset(session_id: str) -> dict[str, Any]:
    try:
        sess = reset_session(session_id)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {
        "what": "session conversation reset",
        "why": "clear messages, evidence bag, and bound symbol",
        "session_id": sess.session_id,
        "bound_symbol": sess.bound_symbol,
        "message_count": len(sess.messages),
    }


@router.post("/session/{session_id}/cancel")
def agent_session_cancel(session_id: str) -> dict[str, Any]:
    try:
        turn = handle_message(session_id, "(cancel)", cancel=True)
    except AgentPermissionError as exc:
        raise _http_agent_error(exc) from exc
    return {"what": "cancel current turn flag", "turn": turn.model_dump()}
