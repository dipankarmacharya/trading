"""Application-level broker types (Phase 5.2).

These are TraderOS models — not claimed broker ledger events.
Original ticket.py never talks to a broker; these wrap optional paper adapters.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional


class ProviderKind(str, Enum):
    MOCK = "mock"
    ALPACA_PAPER = "alpaca_paper"
    DISCONNECTED = "disconnected"


class ConnectionState(str, Enum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    UNCONFIGURED = "unconfigured"
    MISCONFIGURED = "misconfigured"
    ERROR = "error"


class AppOrderState(str, Enum):
    """Durable application order lifecycle (not invented broker fills)."""

    LOCAL_PREPARED = "local_prepared"
    LOCALLY_APPROVED = "locally_approved"
    SUBMISSION_PENDING = "submission_pending"
    BROKER_ACCEPTED = "broker_accepted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCEL_PENDING = "cancel_pending"
    CANCELLED = "cancelled"
    UNKNOWN_RECONCILE = "unknown_reconcile_required"


# Official Alpaca paper Trading API base (docs.alpaca.markets — Paper Trading).
ALPACA_PAPER_BASE_URL = "https://paper-api.alpaca.markets"
ALPACA_LIVE_BASE_URL = "https://api.alpaca.markets"


@dataclass
class BrokerAccount:
    account_id: str
    status: str
    currency: str
    cash: Optional[float]
    buying_power: Optional[float]
    portfolio_value: Optional[float]
    pattern_day_trader: Optional[bool]
    trading_blocked: Optional[bool]
    account_blocked: Optional[bool]
    paper: bool
    raw_source: str
    as_of: str

    def to_public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BrokerOrder:
    id: str
    client_order_id: Optional[str]
    symbol: str
    side: str
    qty: Optional[str]
    order_type: str
    status: str
    time_in_force: Optional[str]
    limit_price: Optional[str]
    stop_price: Optional[str]
    filled_qty: Optional[str]
    filled_avg_price: Optional[str]
    submitted_at: Optional[str]
    updated_at: Optional[str]
    order_class: Optional[str]
    legs: list[dict[str, Any]] = field(default_factory=list)
    raw_source: str = "broker"
    # Mock bracket / OCO metadata (optional — Alpaca rows leave these unset)
    role: Optional[str] = None
    child_role: Optional[str] = None
    parent_id: Optional[str] = None
    oco_group: Optional[str] = None
    remaining_qty: Optional[str] = None

    def to_public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BrokerPosition:
    symbol: str
    qty: str
    side: str
    market_value: Optional[str]
    avg_entry_price: Optional[str]
    unrealized_pl: Optional[str]
    raw_source: str

    def to_public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BrokerStatus:
    provider: ProviderKind
    connection: ConnectionState
    paper: bool
    base_url: Optional[str]
    account_id: Optional[str]
    credentials_configured: bool
    http_enabled: bool
    submit_enabled: bool
    message: str
    as_of: str
    health: str  # ok | degraded | down | unconfigured

    def to_public(self) -> dict[str, Any]:
        d = asdict(self)
        d["provider"] = self.provider.value
        d["connection"] = self.connection.value
        return d


@dataclass
class OrderPreviewRequest:
    """Normalized order intent for provider validation (never auto-submitted)."""

    symbol: str
    side: str
    qty: str
    type: str
    time_in_force: str
    order_class: Optional[str] = None
    limit_price: Optional[str] = None
    take_profit_limit_price: Optional[str] = None
    stop_loss_stop_price: Optional[str] = None
    client_order_id: Optional[str] = None
    fingerprint: Optional[str] = None


@dataclass
class OrderPreviewResult:
    eligible: bool
    reasons: list[str]
    warnings: list[str]
    provider: str
    estimated_notional: Optional[float]
    buying_power: Optional[float]
    buying_power_ok: Optional[bool]
    supported: bool
    as_of: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_public(self) -> dict[str, Any]:
        return asdict(self)
