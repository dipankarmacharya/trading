"""TraderOS Agent — Phase 6.1 registry/playbooks + Phase 6.2 conversation.

No chat GUI (6.3). No broker/ticket mutation tools are executable.
Default model provider is deterministic (zero cost); hosted providers opt-in only.
"""

from .permissions import AgentPermissionError, PermissionClass
from .registry import TOOL_REGISTRY, get_tool, list_tools
from .types import EvidenceRecord, ResearchStatus

__all__ = [
    "AgentPermissionError",
    "PermissionClass",
    "TOOL_REGISTRY",
    "get_tool",
    "list_tools",
    "EvidenceRecord",
    "ResearchStatus",
]
