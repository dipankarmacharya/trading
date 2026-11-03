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
    # Refuse any broker HTTP even if credentials appear in the environment
    allow_broker_http: bool = Field(default=False)

    # Public exposure warning (surfaced in /api/health)
    public_ready: bool = Field(default=False)

    @property
    def security_notes(self) -> list[str]:
        notes = [
            "Phase 1 binds to localhost by default (127.0.0.1)",
            "Not ready for public internet exposure without auth + TLS + deployment security",
            "Paper trading only — no live brokerage connections",
            "CORS restricted to configured local frontend origins",
        ]
        if self.allow_broker_http:
            notes.append("WARNING: allow_broker_http is True — unexpected for Phase 1")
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
