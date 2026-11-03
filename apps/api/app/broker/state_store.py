"""Durable application-level broker order state (Phase 5.2).

Stores TraderOS lifecycle — never fabricates broker fills.
Idempotency keys bind fingerprint + account + calendar day.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..errors import ToolAPIError
from ..paths import repo_root
from ..security import safe_workspace_write_path
from .types import AppOrderState

STATE_REL = "trader/state/broker_adapter.json"
SCHEMA = "traderos.broker_adapter_state.v1"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _atomic_write(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".broker_adapter_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema": SCHEMA, "orders": [], "updated_at": None}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ToolAPIError("invalid_state", f"broker_adapter.json unreadable: {exc}", status_code=500) from exc
    if not isinstance(doc, dict):
        raise ToolAPIError("invalid_state", "broker_adapter.json must be an object", status_code=500)
    if not isinstance(doc.get("orders"), list):
        doc["orders"] = []
    return doc


def state_path(root: Optional[Path] = None) -> Path:
    root = (root or repo_root()).resolve()
    return Path(safe_workspace_write_path(root, None, default_rel=STATE_REL, label="broker_adapter_state"))


def list_app_orders(root: Optional[Path] = None, *, symbol: Optional[str] = None) -> list[dict[str, Any]]:
    doc = _load(state_path(root))
    rows = [r for r in doc["orders"] if isinstance(r, dict)]
    if symbol:
        sym = symbol.upper()
        rows = [r for r in rows if str(r.get("symbol") or "").upper() == sym]
    return rows


def get_by_idempotency(root: Optional[Path], key: str) -> Optional[dict[str, Any]]:
    for row in list_app_orders(root):
        if row.get("idempotency_key") == key:
            return row
    return None


def make_idempotency_key(*, fingerprint: str, account_id: str, day: str) -> str:
    return f"{day}:{account_id}:{fingerprint}"


def upsert_prepared(
    root: Optional[Path],
    *,
    fingerprint: str,
    symbol: str,
    account_id: str,
    day: str,
    tool_input: dict[str, Any],
    ticket_approved: bool,
    risk_pass: bool,
    state: AppOrderState = AppOrderState.LOCAL_PREPARED,
    notes: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Create or refresh a local prepared/approved row. Never invents fills."""
    path = state_path(root)
    doc = _load(path)
    key = make_idempotency_key(fingerprint=fingerprint, account_id=account_id, day=day)
    existing = None
    for row in doc["orders"]:
        if isinstance(row, dict) and row.get("idempotency_key") == key:
            existing = row
            break
    if existing and existing.get("state") in {
        AppOrderState.SUBMISSION_PENDING.value,
        AppOrderState.BROKER_ACCEPTED.value,
        AppOrderState.PARTIALLY_FILLED.value,
        AppOrderState.FILLED.value,
        AppOrderState.UNKNOWN_RECONCILE.value,
    }:
        raise ToolAPIError(
            "duplicate_order",
            "an application order with this idempotency key already advanced past prepare",
            status_code=409,
            details={"idempotency_key": key, "state": existing.get("state")},
        )
    now = _utc_now()
    rec = {
        "id": (existing or {}).get("id") or str(uuid.uuid4()),
        "idempotency_key": key,
        "fingerprint": fingerprint,
        "symbol": symbol.upper(),
        "account_id": account_id,
        "day": day,
        "state": state.value if isinstance(state, AppOrderState) else str(state),
        "ticket_approved": bool(ticket_approved),
        "risk_pass": bool(risk_pass),
        "tool_input": tool_input,
        "broker_order_id": (existing or {}).get("broker_order_id"),
        "notes": list(notes or []),
        "created_at": (existing or {}).get("created_at") or now,
        "updated_at": now,
        "timeout_policy": (
            "Phase 5.3: on submit timeout mark unknown_reconcile_required; "
            "never blind-retry without GET by client_order_id / broker id"
        ),
    }
    orders = [r for r in doc["orders"] if not (isinstance(r, dict) and r.get("idempotency_key") == key)]
    orders.insert(0, rec)
    doc = {"schema": SCHEMA, "updated_at": now, "orders": orders[:200]}
    _atomic_write(path, doc)
    return rec


def normalize_broker_status(status: str) -> AppOrderState:
    """Map provider status strings → application states (evidence required to advance)."""
    s = (status or "").lower().strip()
    mapping = {
        "new": AppOrderState.BROKER_ACCEPTED,
        "accepted": AppOrderState.BROKER_ACCEPTED,
        "pending_new": AppOrderState.SUBMISSION_PENDING,
        "partially_filled": AppOrderState.PARTIALLY_FILLED,
        "filled": AppOrderState.FILLED,
        "canceled": AppOrderState.CANCELLED,
        "cancelled": AppOrderState.CANCELLED,
        "expired": AppOrderState.CANCELLED,
        "rejected": AppOrderState.REJECTED,
        "pending_cancel": AppOrderState.CANCEL_PENDING,
    }
    return mapping.get(s, AppOrderState.UNKNOWN_RECONCILE)
