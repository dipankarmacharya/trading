"""Runtime settings for Phase 1 Step 5 security defaults.

Development backend binds to localhost and is NOT ready for public internet
exposure without authentication and deployment hardening.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_cors() -> List[str]:
    raw = os.environ.get("TRADEROS_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [o.strip() for o in raw.split(",") if o.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TRADEROS_", extra="ignore")

    # Bind defaults — localhost only for Phase 1
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000, ge=1, le=65535)

    cors_origins: List[str] = Field(default_factory=_default_cors)

    paper_only: bool = Field(default=True)
    # When True, optional Alpaca *paper* reads are allowed (never live).
    # Order submission remains gated by allow_broker_submit (Phase 5.3).
    allow_broker_http: bool = Field(default=False)
    # Phase 5.2: must stay False — no brokerage order POST/DELETE.
    allow_broker_submit: bool = Field(default=False)
    # mock | alpaca_paper | none
    broker_provider: str = Field(default="mock")
    mock_broker_cash: float = Field(default=100_000.0)
    mock_broker_buying_power: float = Field(default=100_000.0)

    # Public exposure warning (surfaced in /api/health)
    public_ready: bool = Field(default=False)

    # Phase 6.2/7.1 agent LLM — defaults are free/local-safe; hosted stays opt-in.
    # Secrets: OPENAI_API_KEY or TRADEROS_AGENT_LLM_API_KEY in process env only (never web).
    agent_llm_provider: str = Field(default="deterministic")
    agent_llm_model: str = Field(default="gpt-6-luna")
    agent_llm_base_url: str = Field(default="")
    agent_llm_api_key: str = Field(default="")
    agent_llm_enable_live: bool = Field(default=False)
    agent_llm_enable_hosted: bool = Field(default=False)
    agent_llm_max_tool_calls: int = Field(default=5, ge=1, le=20)
    agent_llm_max_model_calls: int = Field(default=2, ge=1, le=8)
    agent_llm_max_tokens: int = Field(default=2048, ge=256, le=32000)
    agent_llm_max_input_tokens: int = Field(default=8000, ge=512, le=128000)
    agent_llm_max_output_tokens: int = Field(default=2048, ge=256, le=32000)
    agent_llm_timeout_sec: float = Field(default=60.0, ge=1.0, le=600.0)
    agent_llm_rate_limit_retries: int = Field(default=2, ge=0, le=5)
    agent_llm_rate_limit_backoff_sec: float = Field(default=2.0, ge=0.1, le=60.0)
    agent_llm_session_budget_usd: float = Field(default=0.50, ge=0.0, le=100.0)
    agent_llm_price_input_per_m: float = Field(default=0.10, ge=0.0)
    agent_llm_price_cached_input_per_m: float = Field(default=0.01, ge=0.0)
    agent_llm_price_output_per_m: float = Field(default=0.50, ge=0.0)

    @property
    def security_notes(self) -> list[str]:
        notes = [
            "Binds to localhost by default (127.0.0.1)",
            "Not ready for public internet exposure without auth + TLS + deployment security",
            "Paper trading only — live brokerage endpoints are rejected",
            "CORS restricted to configured local frontend origins",
            "Phase 5.4: Local paper research workstation; mock SIMULATED execution enabled; Alpaca/real submit still disabled",
        ]
        if self.allow_broker_http:
            notes.append(
                "allow_broker_http=True — Alpaca paper reads permitted when provider=alpaca_paper"
            )
        if self.allow_broker_submit:
            notes.append(
                "WARNING: allow_broker_submit is True — real-provider submit must stay false"
            )
        if self.host not in ("127.0.0.1", "localhost", "::1"):
            notes.append(
                f"WARNING: host={self.host} is not loopback — do not expose without auth"
            )
        return notes


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
