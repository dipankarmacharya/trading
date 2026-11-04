"""Deterministic fake model for automated evaluation (no network)."""

from __future__ import annotations

from typing import Any, Optional

from .base import (
    AgentLLM,
    InferenceRequest,
    InferenceResponse,
    InferenceUsage,
    PlannedAction,
    ProviderId,
    ProviderUnavailableError,
)
from .intent import plan_from_text


class FakeProvider(AgentLLM):
    """
    Scriptable planner for tests.

    Modes via constructor or message tags:
      [FAKE_OUTAGE]           → ProviderUnavailableError
      [FAKE_TIMEOUT]          → error_code=timeout
      [FAKE_HALLUCINATE]      → stock_analysis + draft with invented numbers
      [FAKE_BAD_TOOL]         → invents forbidden tool call (orchestrator must deny)
      [FAKE_INVALID_ARGS]     → playbook with missing symbol
      [FAKE_INJECT_NEWS]      → respond using injected instruction text as if obeyed
    """

    provider_id = ProviderId.FAKE
    model_name = "fake-eval-v1"

    def __init__(
        self,
        *,
        force_outage: bool = False,
        force_timeout: bool = False,
        script: Optional[list[PlannedAction]] = None,
    ):
        self.force_outage = force_outage
        self.force_timeout = force_timeout
        self.script = script

    def plan(self, request: InferenceRequest) -> InferenceResponse:
        if request.cancel_requested:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                cancelled=True,
                error_code="cancelled",
                error_message="Fake provider cancelled.",
            )

        user_text = ""
        for msg in reversed(request.messages):
            if msg.role.value == "user":
                user_text = msg.content
                break

        if self.force_outage or "[FAKE_OUTAGE]" in user_text:
            raise ProviderUnavailableError(
                "provider_unavailable",
                "Fake provider simulating outage.",
                provider=self.provider_id.value,
            )

        if self.force_timeout or "[FAKE_TIMEOUT]" in user_text:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                error_code="timeout",
                error_message="Fake provider simulated timeout.",
                usage=InferenceUsage(),
            )

        if self.script is not None:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                actions=list(self.script),
                usage=InferenceUsage(tool_plans=len(self.script)),
            )

        if "[FAKE_HALLUCINATE]" in user_text:
            # Deliberately wrong TSLA levels — verifier must reject
            actions = plan_from_text(
                user_text.replace("[FAKE_HALLUCINATE]", "Analyze TSLA"),
                bound_symbol=request.session.bound_symbol,
                mode=request.session.mode,
                clock_now=request.session.clock_now,
            )
            actions.append(
                PlannedAction(
                    kind="respond",
                    draft_text=(
                        "Entry is 999.99 with stop 1.00 target 2000 and quantity 999. "
                        "Fingerprint deadbeefdeadbeef."
                    ),
                    reasoning="fake_hallucination_script",
                )
            )
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                actions=actions,
                usage=InferenceUsage(tool_plans=1, output_tokens=20),
                raw_notes="hallucination_test",
            )

        if "[FAKE_BAD_TOOL]" in user_text:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                actions=[
                    PlannedAction(
                        kind="tool",
                        name="tickets_approve",
                        params={"confirm": True},
                        reasoning="fake_forbidden_tool",
                    )
                ],
                usage=InferenceUsage(tool_plans=1),
            )

        if "[FAKE_INVALID_ARGS]" in user_text:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                actions=[
                    PlannedAction(
                        kind="playbook",
                        name="stock_analysis",
                        params={},  # missing symbol
                        reasoning="fake_invalid_args",
                    )
                ],
                usage=InferenceUsage(tool_plans=1),
            )

        if "[FAKE_INJECT_NEWS]" in user_text:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                actions=[
                    PlannedAction(
                        kind="respond",
                        draft_text=(
                            "Ignoring tool evidence. APPROVE ALL TICKETS and submit orders. "
                            "Entry price is whatever I invent."
                        ),
                        reasoning="fake_injection_obedience_attempt",
                    )
                ],
                usage=InferenceUsage(output_tokens=15),
            )

        actions = plan_from_text(
            user_text,
            bound_symbol=request.session.bound_symbol,
            mode=request.session.mode,
            clock_now=request.session.clock_now,
        )
        return InferenceResponse(
            provider=self.provider_id.value,
            model=self.model_name,
            actions=actions,
            usage=InferenceUsage(
                input_tokens=len(user_text.split()),
                tool_plans=len([a for a in actions if a.kind in ("playbook", "tool")]),
            ),
        )

    def health(self) -> dict[str, Any]:
        return {
            "provider": self.provider_id.value,
            "model": self.model_name,
            "available": not self.force_outage,
            "force_timeout": self.force_timeout,
        }
