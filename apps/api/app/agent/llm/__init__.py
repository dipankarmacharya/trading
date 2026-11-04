"""LLM provider factory for Phase 6.2 / 7.1."""

from __future__ import annotations

import os
from typing import Optional

from .base import AgentLLM, ProviderId, ProviderUnavailableError
from .deterministic import DeterministicProvider
from .fake import FakeProvider
from .hosted import HostedAnthropicProvider, HostedOpenAIProvider, resolve_openai_api_key
from .ollama import OllamaProvider

_OVERRIDE: Optional[AgentLLM] = None


def set_provider_override(provider: Optional[AgentLLM]) -> None:
    """Tests inject FakeProvider / mocked OpenAI here."""
    global _OVERRIDE
    _OVERRIDE = provider


def reset_provider_override() -> None:
    set_provider_override(None)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def get_provider(*, provider_name: Optional[str] = None) -> AgentLLM:
    if _OVERRIDE is not None:
        return _OVERRIDE

    name = (provider_name or os.environ.get("TRADEROS_AGENT_LLM_PROVIDER") or "deterministic")
    name = name.strip().lower()
    model = (os.environ.get("TRADEROS_AGENT_LLM_MODEL") or "").strip()
    base_url = (os.environ.get("TRADEROS_AGENT_LLM_BASE_URL") or "").strip()
    # Prefer TRADEROS_AGENT_LLM_API_KEY, else OPENAI_API_KEY (single key, no second requirement)
    api_key = resolve_openai_api_key()
    enable_live = _env_bool("TRADEROS_AGENT_LLM_ENABLE_LIVE", False)
    enable_hosted = _env_bool("TRADEROS_AGENT_LLM_ENABLE_HOSTED", False)
    timeout = float(os.environ.get("TRADEROS_AGENT_LLM_TIMEOUT_SEC") or "60")

    if name in ("deterministic", "router", "none", ""):
        return DeterministicProvider()
    if name == "fake":
        return FakeProvider()
    if name == "ollama":
        return OllamaProvider(
            base_url=base_url or "http://127.0.0.1:11434",
            model=model or "llama3.2:3b",
            enable_live=enable_live,
            timeout_sec=timeout,
        )
    if name in ("openai", "openai_compat"):
        return HostedOpenAIProvider(
            # Pass resolved key (possibly "") so constructor does not re-read env oddly;
            # factory already applied OPENAI_API_KEY alias via resolve_openai_api_key().
            api_key=api_key if api_key else "",
            model=model or "gpt-6-luna",
            base_url=base_url or "https://api.openai.com/v1",
            enable_hosted=enable_hosted,
            timeout_sec=timeout,
        )
    if name == "anthropic":
        return HostedAnthropicProvider(
            api_key=api_key,
            model=model or "claude-haiku-4-5",
            enable_hosted=enable_hosted,
            timeout_sec=timeout,
        )
    raise ProviderUnavailableError(
        "unknown_provider",
        f"Unknown TRADEROS_AGENT_LLM_PROVIDER={name!r}. "
        "Use deterministic|fake|ollama|openai|anthropic.",
        provider=name,
    )


__all__ = [
    "AgentLLM",
    "ProviderId",
    "ProviderUnavailableError",
    "DeterministicProvider",
    "FakeProvider",
    "HostedOpenAIProvider",
    "get_provider",
    "set_provider_override",
    "reset_provider_override",
    "resolve_openai_api_key",
]
