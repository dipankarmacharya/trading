"""Server-side broker configuration (credentials never leave the process).

Env (gitignored .env / process):
  TRADEROS_BROKER_PROVIDER=mock|alpaca_paper|none
  TRADEROS_ALLOW_BROKER_HTTP=true  (required for Alpaca paper reads)
  ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY  (or APCA_API_KEY_ID / APCA_API_SECRET_KEY)
  ALPACA_BASE_URL  (must be https://paper-api.alpaca.markets — live URL rejected)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

from ..errors import ToolAPIError
from ..settings import get_settings
from .types import ALPACA_LIVE_BASE_URL, ALPACA_PAPER_BASE_URL, ProviderKind


def _env(*names: str) -> str:
    for name in names:
        raw = (os.environ.get(name) or "").strip()
        if raw:
            return raw
    return ""


@dataclass(frozen=True)
class BrokerConfig:
    provider: ProviderKind
    base_url: Optional[str]
    api_key_id: Optional[str]
    api_secret_key: Optional[str]
    allow_http: bool
    allow_submit: bool
    mock_cash: float
    mock_buying_power: float

    @property
    def credentials_configured(self) -> bool:
        return bool(self.api_key_id and self.api_secret_key)

    def public_dict(self) -> dict:
        """Safe diagnostics — never includes secrets."""
        return {
            "provider": self.provider.value,
            "base_url": self.base_url,
            "credentials_configured": self.credentials_configured,
            "api_key_id_present": bool(self.api_key_id),
            "api_secret_present": bool(self.api_secret_key),
            "allow_http": self.allow_http,
            "allow_submit": self.allow_submit,
            "mock_cash": self.mock_cash if self.provider == ProviderKind.MOCK else None,
        }


def _normalize_base_url(raw: str) -> str:
    u = (raw or "").strip().rstrip("/")
    if not u:
        return ALPACA_PAPER_BASE_URL
    parsed = urlparse(u)
    if parsed.scheme != "https":
        raise ToolAPIError(
            "broker_misconfigured",
            "broker base URL must use https",
            status_code=403,
            details={"base_url_host": parsed.hostname},
        )
    host = (parsed.hostname or "").lower()
    # Fail closed on live Trading API host
    if host == "api.alpaca.markets" or u.rstrip("/") == ALPACA_LIVE_BASE_URL.rstrip("/"):
        raise ToolAPIError(
            "live_broker_forbidden",
            "live Alpaca endpoint is forbidden — paper-only Phase 5.2",
            status_code=403,
            details={"host": host},
        )
    if host != "paper-api.alpaca.markets":
        raise ToolAPIError(
            "broker_misconfigured",
            "Alpaca base URL must be the official paper host paper-api.alpaca.markets",
            status_code=403,
            details={"host": host},
        )
    # Strip accidental /v2 suffix — adapter adds /v2 paths
    if u.endswith("/v2"):
        u = u[: -len("/v2")]
    return u


def load_broker_config() -> BrokerConfig:
    settings = get_settings()
    raw_provider = (os.environ.get("TRADEROS_BROKER_PROVIDER") or settings.broker_provider or "mock").strip().lower()
    if raw_provider in ("none", "disconnected", "off", ""):
        provider = ProviderKind.DISCONNECTED
    elif raw_provider in ("mock", "mock_paper"):
        provider = ProviderKind.MOCK
    elif raw_provider in ("alpaca", "alpaca_paper", "paper"):
        provider = ProviderKind.ALPACA_PAPER
    else:
        raise ToolAPIError(
            "broker_misconfigured",
            f"unknown TRADEROS_BROKER_PROVIDER={raw_provider!r}; use mock|alpaca_paper|none",
            status_code=400,
        )

    key = _env("ALPACA_API_KEY_ID", "APCA_API_KEY_ID")
    secret = _env("ALPACA_API_SECRET_KEY", "APCA_API_SECRET_KEY")
    base_raw = _env("ALPACA_BASE_URL", "APCA_API_BASE_URL")
    base_url: Optional[str] = None
    if provider == ProviderKind.ALPACA_PAPER:
        base_url = _normalize_base_url(base_raw or ALPACA_PAPER_BASE_URL)

    mock_cash = float(os.environ.get("TRADEROS_MOCK_BROKER_CASH") or settings.mock_broker_cash)
    mock_bp = float(os.environ.get("TRADEROS_MOCK_BROKER_BUYING_POWER") or settings.mock_broker_buying_power)

    return BrokerConfig(
        provider=provider,
        base_url=base_url,
        api_key_id=key or None,
        api_secret_key=secret or None,
        allow_http=bool(settings.allow_broker_http),
        allow_submit=bool(settings.allow_broker_submit),
        mock_cash=mock_cash,
        mock_buying_power=mock_bp,
    )
