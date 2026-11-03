"""BrokerAdapter protocol — paper trading only (Phase 5.2)."""

from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable

from .types import (
    BrokerAccount,
    BrokerOrder,
    BrokerPosition,
    BrokerStatus,
    OrderPreviewRequest,
    OrderPreviewResult,
)


class BrokerSubmitDisabled(Exception):
    """Phase 5.2: submission / cancel HTTP is intentionally unavailable."""


@runtime_checkable
class BrokerAdapter(Protocol):
    """Modular paper-broker interface.

    Read methods may contact a verified paper endpoint or a deterministic mock.
    Submit / cancel exist for later phases but must raise BrokerSubmitDisabled
    in Phase 5.2 (no HTTP routes either).
    """

    @property
    def provider_id(self) -> str: ...

    def status(self) -> BrokerStatus: ...

    def get_account(self) -> BrokerAccount: ...

    def list_orders(self, *, status: str = "open", limit: int = 50) -> list[BrokerOrder]: ...

    def get_order(self, order_id: str) -> BrokerOrder: ...

    def list_positions(self) -> list[BrokerPosition]: ...

    def preview_order(self, order: OrderPreviewRequest) -> OrderPreviewResult: ...

    def submit_order(self, order: OrderPreviewRequest) -> BrokerOrder:
        """Reserved for Phase 5.3 — must not place orders in 5.2."""
        ...

    def cancel_order(self, order_id: str) -> BrokerOrder:
        """Reserved for Phase 5.3."""
        ...
