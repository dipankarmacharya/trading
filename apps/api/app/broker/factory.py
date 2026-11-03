"""Resolve the active BrokerAdapter from secure config."""

from __future__ import annotations

from typing import Optional

from ..errors import ToolAPIError
from .adapter import BrokerAdapter
from .alpaca import AlpacaPaperAdapter
from .config import BrokerConfig, load_broker_config
from .disconnected import DisconnectedBroker
from .mock import MockPaperBroker
from .types import ProviderKind

_OVERRIDE: Optional[BrokerAdapter] = None


def set_adapter_override(adapter: Optional[BrokerAdapter]) -> None:
    """Test hook — inject a mock without env mutation."""
    global _OVERRIDE
    _OVERRIDE = adapter


def get_broker_adapter(config: Optional[BrokerConfig] = None) -> BrokerAdapter:
    if _OVERRIDE is not None:
        return _OVERRIDE
    cfg = config or load_broker_config()
    if cfg.provider == ProviderKind.MOCK:
        return MockPaperBroker(cfg)  # live_mock ledger; historical via get_mock_broker()
    if cfg.provider == ProviderKind.DISCONNECTED:
        return DisconnectedBroker()
    if cfg.provider == ProviderKind.ALPACA_PAPER:
        if not cfg.allow_http:
            return DisconnectedBroker(
                reason="Alpaca paper selected but TRADEROS_ALLOW_BROKER_HTTP is false"
            )
        if not cfg.credentials_configured:
            return DisconnectedBroker(
                reason="Alpaca paper selected but API credentials are not configured"
            )
        try:
            return AlpacaPaperAdapter(cfg)
        except ToolAPIError as exc:
            return DisconnectedBroker(reason=exc.message)
    return DisconnectedBroker(reason=f"unsupported provider {cfg.provider}")
