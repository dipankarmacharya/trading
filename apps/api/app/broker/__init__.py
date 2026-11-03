"""Phase 5.2 paper BrokerAdapter package.

Original trader-broker/ticket.py never talks to a broker.
This package adds application-level paper account reads + order preview validation.
Submission is disabled until Phase 5.3.
"""

from .adapter import BrokerAdapter, BrokerSubmitDisabled
from .factory import get_broker_adapter, set_adapter_override
from .types import AppOrderState, ProviderKind

__all__ = [
    "AppOrderState",
    "BrokerAdapter",
    "BrokerSubmitDisabled",
    "ProviderKind",
    "get_broker_adapter",
    "set_adapter_override",
]
