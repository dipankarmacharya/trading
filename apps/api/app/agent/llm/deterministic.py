"""Zero-cost keyword/intent router — default when no live model is configured."""

from __future__ import annotations

from .base import (
    AgentLLM,
    InferenceRequest,
    InferenceResponse,
    InferenceUsage,
    ProviderId,
)
from .intent import plan_from_text


class DeterministicProvider(AgentLLM):
    provider_id = ProviderId.DETERMINISTIC
    model_name = "intent-router-v1"

    def plan(self, request: InferenceRequest) -> InferenceResponse:
        if request.cancel_requested:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                cancelled=True,
                error_code="cancelled",
                error_message="Inference cancelled before planning.",
            )
        user_text = ""
        for msg in reversed(request.messages):
            if msg.role.value == "user":
                user_text = msg.content
                break
        actions = plan_from_text(
            user_text,
            bound_symbol=request.session.bound_symbol,
            mode=request.session.mode,
            clock_now=request.session.clock_now,
        )
        # Cap to budget
        max_n = max(1, request.budget.max_tool_calls)
        toolish = [a for a in actions if a.kind in ("playbook", "tool")]
        other = [a for a in actions if a.kind not in ("playbook", "tool")]
        capped = toolish[:max_n] + other
        return InferenceResponse(
            provider=self.provider_id.value,
            model=self.model_name,
            actions=capped,
            usage=InferenceUsage(
                input_tokens=len(user_text.split()),
                output_tokens=sum(len((a.draft_text or a.reasoning).split()) for a in capped),
                tool_plans=len([a for a in capped if a.kind in ("playbook", "tool")]),
            ),
        )
