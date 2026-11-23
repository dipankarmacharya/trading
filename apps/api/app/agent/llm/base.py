"""Provider-neutral conversational inference interface (Phase 6.2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Literal, Optional  # Any used by SessionDigest.research_memory_digest

from pydantic import BaseModel, Field


class ProviderId(str, Enum):
    DETERMINISTIC = "deterministic"
    FAKE = "fake"
    OLLAMA = "ollama"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"


class ChatRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ChatMessage(BaseModel):
    role: ChatRole
    content: str
    name: Optional[str] = None


class PlannedAction(BaseModel):
    """Schema-validated tool/playbook selection from a provider."""

    kind: Literal[
        "playbook",
        "tool",
        "respond",
        "refuse",
        "reset_symbol",
        "explain_analysis",
    ]
    name: Optional[str] = None  # playbook or tool id when kind is playbook|tool
    params: dict[str, Any] = Field(default_factory=dict)
    draft_text: Optional[str] = None  # for respond / educational
    reasoning: str = ""


class InferenceBudget(BaseModel):
    max_tool_calls: int = 5
    max_model_calls: int = 2
    max_tokens: int = 2048
    max_input_tokens: int = 8000
    max_output_tokens: int = 2048
    timeout_sec: float = 60.0
    rate_limit_retries: int = 2
    rate_limit_backoff_sec: float = 2.0
    session_budget_usd: float = 0.50
    price_input_per_m: float = 0.10
    price_cached_input_per_m: float = 0.01
    price_output_per_m: float = 0.50
    session_spend_usd: float = 0.0


class SessionDigest(BaseModel):
    session_id: str
    bound_symbol: Optional[str] = None
    mode: str = "offline_fixture"
    clock_now: Optional[str] = None
    last_status: Optional[str] = None
    last_playbook: Optional[str] = None
    message_count: int = 0
    estimated_spend_usd: float = 0.0
    # Phase 7.3B — flags only (no prices / broker secrets)
    research_memory_digest: dict[str, Any] = Field(default_factory=dict)


class InferenceRequest(BaseModel):
    correlation_id: str
    messages: list[ChatMessage]
    session: SessionDigest
    available_playbooks: list[str] = Field(default_factory=list)
    available_tools: list[str] = Field(default_factory=list)
    budget: InferenceBudget = Field(default_factory=InferenceBudget)
    cancel_requested: bool = False


class InferenceUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    tool_plans: int = 0
    model_calls: int = 0
    estimated_cost_usd: float = 0.0


class InferenceResponse(BaseModel):
    provider: str
    model: str
    actions: list[PlannedAction] = Field(default_factory=list)
    usage: InferenceUsage = Field(default_factory=InferenceUsage)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    cancelled: bool = False
    raw_notes: Optional[str] = None
    # Opaque state for a follow-up compose call (OpenAI previous_response_id, etc.)
    continuation: dict[str, Any] = Field(default_factory=dict)


class ProviderUnavailableError(Exception):
    def __init__(self, code: str, message: str, *, provider: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.provider = provider


class AgentLLM(ABC):
    """Abstract conversational planner. Must not invent engine numbers."""

    provider_id: ProviderId
    model_name: str = "unspecified"

    @abstractmethod
    def plan(self, request: InferenceRequest) -> InferenceResponse:
        """Return schema-validated actions. May raise ProviderUnavailableError."""

    def compose_answer(
        self,
        request: InferenceRequest,
        *,
        evidence_digest: str,
        prior: Optional[InferenceResponse] = None,
    ) -> Optional[str]:
        """Optional second-pass synthesis from redacted tool evidence.

        Default: None → orchestrator keeps local engine narration.
        Hosted providers may return natural-language draft still subject to verifier.
        """
        return None

    def health(self) -> dict[str, Any]:
        return {
            "provider": self.provider_id.value,
            "model": self.model_name,
            "available": True,
        }


def estimate_cost_usd(
    *,
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: int = 0,
    price_input_per_m: float = 0.10,
    price_cached_input_per_m: float = 0.01,
    price_output_per_m: float = 0.50,
) -> float:
    """Advisory local estimate — not a provider hard spend cap."""
    billable_in = max(0, int(input_tokens) - int(cached_input_tokens))
    cost = (
        billable_in / 1_000_000.0 * float(price_input_per_m)
        + max(0, int(cached_input_tokens)) / 1_000_000.0 * float(price_cached_input_per_m)
        + max(0, int(output_tokens)) / 1_000_000.0 * float(price_output_per_m)
    )
    return round(cost, 8)
