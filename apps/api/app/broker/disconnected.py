"""Safe disconnected / unconfigured broker (no network, no invented balances)."""

from __future__ import annotations

from datetime import datetime, timezone

from ..errors import ToolAPIError
from .adapter import BrokerSubmitDisabled
from .types import (
    BrokerAccount,
    BrokerOrder,
    BrokerPosition,
    BrokerStatus,
    ConnectionState,
    OrderPreviewRequest,
    OrderPreviewResult,
    ProviderKind,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class DisconnectedBroker:
    def __init__(self, *, reason: str = "Broker provider is disconnected / unconfigured"):
        self._reason = reason

    @property
    def provider_id(self) -> str:
        return ProviderKind.DISCONNECTED.value

    def status(self) -> BrokerStatus:
        return BrokerStatus(
            provider=ProviderKind.DISCONNECTED,
            connection=ConnectionState.DISCONNECTED,
            paper=True,
            base_url=None,
            account_id=None,
            credentials_configured=False,
            http_enabled=False,
            submit_enabled=False,
            message=self._reason,
            as_of=_utc_now(),
            health="unconfigured",
        )

    def get_account(self) -> BrokerAccount:
        raise ToolAPIError("broker_unconfigured", self._reason, status_code=503)

    def list_orders(self, *, status: str = "open", limit: int = 50) -> list[BrokerOrder]:
        raise ToolAPIError("broker_unconfigured", self._reason, status_code=503)

    def get_order(self, order_id: str) -> BrokerOrder:
        raise ToolAPIError("broker_unconfigured", self._reason, status_code=503)

    def list_positions(self) -> list[BrokerPosition]:
        raise ToolAPIError("broker_unconfigured", self._reason, status_code=503)

    def preview_order(self, order: OrderPreviewRequest) -> OrderPreviewResult:
        return OrderPreviewResult(
            eligible=False,
            reasons=[self._reason],
            warnings=[],
            provider=self.provider_id,
            estimated_notional=None,
            buying_power=None,
            buying_power_ok=None,
            supported=False,
            as_of=_utc_now(),
            details={},
        )

    def submit_order(self, order: OrderPreviewRequest) -> BrokerOrder:
        raise BrokerSubmitDisabled("submission disabled — broker disconnected")

    def cancel_order(self, order_id: str) -> BrokerOrder:
        raise BrokerSubmitDisabled("cancel disabled — broker disconnected")
