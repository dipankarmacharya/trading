"""Permission classes and hard enforcement at the execution boundary."""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .registry import ToolSpec


class PermissionClass(str, Enum):
    """A=read-only, B=controlled research write, C=sensitive (denied), X=forbidden."""

    A_READ = "A_READ"
    B_RESEARCH = "B_RESEARCH"
    C_SENSITIVE = "C_SENSITIVE"
    X_FORBIDDEN = "X_FORBIDDEN"


class AgentPermissionError(Exception):
    def __init__(self, code: str, message: str, *, tool_id: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.tool_id = tool_id


# Tools that must never execute via the agent registry (Phase 6.1).
DENIED_TOOL_IDS: frozenset[str] = frozenset(
    {
        "tickets_approve",
        "tickets_decline",
        "tickets_cancel",
        "tickets_flatten",
        "tickets_fill",
        "tickets_result",
        "tickets_historical_prepare",
        "tickets_historical_approve",
        "broker_submit",
        "broker_cancel",
        "broker_mock_submit",
        "broker_mock_cancel",
        "broker_mock_simulate_fill",
        "alerts_add",
        "alerts_from_plan",
        "alerts_reset",
        "alerts_quote_write",
        "shell_exec",
        "filesystem_write",
        "risk_config_mutate",
    }
)


def assert_tool_executable(spec: "ToolSpec") -> None:
    """Raise if the tool is not allowed to run in Phase 6.1."""
    if spec.tool_id in DENIED_TOOL_IDS or spec.permission in (
        PermissionClass.C_SENSITIVE,
        PermissionClass.X_FORBIDDEN,
    ):
        raise AgentPermissionError(
            "agent_tool_denied",
            f"Tool {spec.tool_id!r} is prohibited for the Phase 6.1 agent "
            f"(class={spec.permission.value}).",
            tool_id=spec.tool_id,
        )
    if not spec.callable:
        raise AgentPermissionError(
            "agent_tool_not_callable",
            f"Tool {spec.tool_id!r} is registered but not callable in this build.",
            tool_id=spec.tool_id,
        )
