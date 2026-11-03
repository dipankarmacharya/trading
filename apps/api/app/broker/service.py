"""High-level paper broker service façade (Phase 5.2)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..errors import ToolAPIError
from ..paths import repo_root
from ..security import assert_paper_only, normalize_symbol, sanitize_public_payload
from .adapter import BrokerSubmitDisabled
from .config import load_broker_config
from .factory import get_broker_adapter
from .state_store import list_app_orders, normalize_broker_status
from .validation import build_order_preview


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def broker_status(*, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    cfg = load_broker_config()
    adapter = get_broker_adapter(cfg)
    st = adapter.status()
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "phase": "5.3",
            "submission_enabled": False,
            "broker": st.to_public(),
            "config": cfg.public_dict(),
            "as_of": _utc_now(),
            "source": "BrokerAdapter (application) — not ticket.py",
        }
    )


def broker_account(*, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    adapter = get_broker_adapter()
    acct = adapter.get_account()
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "account": acct.to_public(),
            "as_of": acct.as_of,
            "source": f"BrokerAdapter:{adapter.provider_id}",
            "note": "Balances come only from the adapter — never invented by TraderOS",
        }
    )


def broker_orders(
    *,
    status: str = "open",
    limit: int = 50,
    symbol: Optional[str] = None,
    root: Optional[Path] = None,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    adapter = get_broker_adapter()
    rows = adapter.list_orders(status=status, limit=limit)
    if symbol:
        sym = normalize_symbol(symbol)
        rows = [o for o in rows if o.symbol == sym]
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "orders": [o.to_public() for o in rows],
            "count": len(rows),
            "filter": {"status": status, "symbol": symbol},
            "as_of": _utc_now(),
            "source": f"BrokerAdapter:{adapter.provider_id}",
            "app_states": [
                {"broker_status": o.status, "app_state": normalize_broker_status(o.status).value}
                for o in rows
            ],
        }
    )


def broker_order(order_id: str, *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    if not order_id or "\x00" in order_id:
        raise ToolAPIError("invalid_option", "order id required", status_code=400)
    adapter = get_broker_adapter()
    order = adapter.get_order(order_id)
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "order": order.to_public(),
            "app_state": normalize_broker_status(order.status).value,
            "as_of": _utc_now(),
            "source": f"BrokerAdapter:{adapter.provider_id}",
        }
    )


def broker_positions(*, symbol: Optional[str] = None, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    adapter = get_broker_adapter()
    rows = adapter.list_positions()
    if symbol:
        sym = normalize_symbol(symbol)
        rows = [p for p in rows if p.symbol == sym]
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "positions": [p.to_public() for p in rows],
            "count": len(rows),
            "as_of": _utc_now(),
            "source": f"BrokerAdapter:{adapter.provider_id}",
            "note": "Positions are broker-reported only — no fabricated P&L",
        }
    )


def broker_preview(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    payload = build_order_preview(options, root=root)
    return sanitize_public_payload(
        {
            "status": "preview" if not payload.get("eligible_for_future_submission") else "eligible_preview",
            "paper": True,
            "broker_http_submit": False,
            "preview": payload,
        }
    )


def broker_app_orders(*, symbol: Optional[str] = None, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    rows = list_app_orders(root, symbol=symbol)
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "orders": rows,
            "count": len(rows),
            "path": "trader/state/broker_adapter.json",
            "as_of": _utc_now(),
            "source": "TraderOS application state (not broker ledger)",
        }
    )


def broker_submit_disabled() -> dict[str, Any]:
    raise ToolAPIError(
        "submission_disabled",
        "Order submission is reserved for Phase 5.3 — HTTP route disabled",
        status_code=403,
    )


def broker_cancel_disabled() -> dict[str, Any]:
    raise ToolAPIError(
        "cancellation_disabled",
        "Broker cancellation is reserved for Phase 5.3 — HTTP route disabled",
        status_code=403,
    )


def assert_submit_raises(adapter=None) -> None:
    """Internal guard used by tests."""
    from .types import OrderPreviewRequest

    ad = adapter or get_broker_adapter()
    try:
        ad.submit_order(
            OrderPreviewRequest(
                symbol="TSLA",
                side="buy",
                qty="1",
                type="market",
                time_in_force="day",
            )
        )
    except BrokerSubmitDisabled:
        return
    raise ToolAPIError("invariant", "submit_order must raise BrokerSubmitDisabled", status_code=500)
