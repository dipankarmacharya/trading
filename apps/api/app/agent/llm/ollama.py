"""Optional local Ollama adapter — disabled until explicitly configured.

Does not download models or assume Ollama is installed. Reports availability only.
Live HTTP planning requires TRADEROS_AGENT_LLM_PROVIDER=ollama and a reachable base URL.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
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


class OllamaProvider(AgentLLM):
    provider_id = ProviderId.OLLAMA

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "llama3.2:3b",
        enable_live: bool = False,
        timeout_sec: float = 60.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model_name = model
        self.enable_live = enable_live
        self.timeout_sec = timeout_sec

    def health(self) -> dict[str, Any]:
        reachable = False
        models: list[str] = []
        err: Optional[str] = None
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                reachable = True
                models = [m.get("name", "") for m in payload.get("models") or []]
        except Exception as exc:  # noqa: BLE001 — health probe
            err = str(exc)
        return {
            "provider": self.provider_id.value,
            "model": self.model_name,
            "available": reachable and self.enable_live,
            "reachable": reachable,
            "enable_live": self.enable_live,
            "models_seen": models[:20],
            "error": err,
            "note": (
                "Local inference only. Requires Ollama installed + model pulled. "
                "Set TRADEROS_AGENT_LLM_ENABLE_LIVE=true to allow live calls."
            ),
        }

    def plan(self, request: InferenceRequest) -> InferenceResponse:
        if not self.enable_live:
            # Safe fallback: never silently call a local daemon without opt-in
            raise ProviderUnavailableError(
                "provider_not_enabled",
                "Ollama live calls are disabled. Set TRADEROS_AGENT_LLM_ENABLE_LIVE=true "
                "after reviewing TRADEROS_AGENT_MODEL_OPTIONS.md, or use provider=deterministic|fake.",
                provider=self.provider_id.value,
            )
        if request.cancel_requested:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                cancelled=True,
                error_code="cancelled",
                error_message="Cancelled before Ollama call.",
            )

        # Minimal OpenAI-compatible-ish chat; if Ollama fails, raise unavailable
        user_text = next(
            (m.content for m in reversed(request.messages) if m.role.value == "user"),
            "",
        )
        system = (
            "You are TraderOS intent router. Reply with JSON only: "
            '{"actions":[{"kind":"playbook|tool|respond|refuse","name":"...","params":{},'
            '"draft_text":null,"reasoning":"..."}]}. '
            "Never invent prices. Prefer playbooks: stock_analysis, market_scan, "
            "research_summary, diagnostics, account_ticket_explain."
        )
        body = {
            "model": self.model_name,
            "stream": False,
            "format": "json",
            "options": {"num_predict": min(512, request.budget.max_tokens)},
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "message": user_text,
                            "session": request.session.model_dump(),
                            "playbooks": request.available_playbooks,
                        }
                    ),
                },
            ],
        }
        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/chat",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ProviderUnavailableError(
                "provider_unavailable",
                f"Ollama unreachable: {exc}",
                provider=self.provider_id.value,
            ) from exc
        except TimeoutError as exc:
            return InferenceResponse(
                provider=self.provider_id.value,
                model=self.model_name,
                error_code="timeout",
                error_message=str(exc),
            )

        content = ((payload.get("message") or {}).get("content")) or "{}"
        try:
            parsed = json.loads(content)
            actions = [PlannedAction.model_validate(a) for a in parsed.get("actions") or []]
        except Exception:
            # Fall back to deterministic rather than inventing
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
                usage=InferenceUsage(tool_plans=len(actions)),
                raw_notes="ollama_json_parse_failed_fallback_deterministic",
            )
        return InferenceResponse(
            provider=self.provider_id.value,
            model=self.model_name,
            actions=actions[: request.budget.max_tool_calls + 2],
            usage=InferenceUsage(tool_plans=len(actions)),
        )
