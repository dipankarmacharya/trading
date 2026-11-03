"""Durable SIMULATED mock broker ledger (Phase 5.3).

Separate from original ticket.py broker.json — never invents real-broker events.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..errors import ToolAPIError
from ..paths import repo_root
from ..security import safe_workspace_write_path

SCHEMA = "traderos.mock_broker.v1"
LIVE_REL = "trader/state/mock_broker.json"
HIST_REL = "trader/state/mock_broker_historical.json"

_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _locks_guard:
        if key not in _locks:
            _locks[key] = threading.RLock()
        return _locks[key]


def ledger_path(root: Optional[Path] = None, *, historical: bool = False) -> Path:
    root = (root or repo_root()).resolve()
    rel = HIST_REL if historical else LIVE_REL
    return Path(safe_workspace_write_path(root, None, default_rel=rel, label="mock_broker_ledger"))


def empty_ledger(
    *,
    cash: float,
    buying_power: float,
    account_id: str = "mock-paper-001",
    historical: bool = False,
) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
        "mode": "historical_simulation" if historical else "live_mock",
        "account_id": account_id,
        "cash": float(cash),
        "buying_power": float(buying_power),
        "starting_cash": float(cash),
        "seq": 0,
        "orders": [],
        "fills": [],
        "positions": {},
        "events": [],
        "client_order_ids": [],
        "pending_confirmations": {},
        "realized_pnl": [],
        "updated_at": _utc_now(),
    }


def load_ledger(
    root: Optional[Path] = None,
    *,
    historical: bool = False,
    cash: float = 100_000.0,
    buying_power: float = 100_000.0,
    account_id: str = "mock-paper-001",
) -> dict[str, Any]:
    path = ledger_path(root, historical=historical)
    if not path.is_file():
        return empty_ledger(
            cash=cash, buying_power=buying_power, account_id=account_id, historical=historical
        )
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ToolAPIError("invalid_state", f"mock ledger unreadable: {exc}", status_code=500) from exc
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ToolAPIError("invalid_state", "mock ledger schema mismatch", status_code=500)
    for key, default in (
        ("orders", []),
        ("fills", []),
        ("events", []),
        ("client_order_ids", []),
        ("pending_confirmations", {}),
        ("positions", {}),
        ("realized_pnl", []),
    ):
        if key not in doc or not isinstance(doc[key], type(default)):
            doc[key] = default
    return doc


def save_ledger(doc: dict[str, Any], root: Optional[Path] = None, *, historical: bool = False) -> Path:
    path = ledger_path(root, historical=historical)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = dict(doc)
    doc["updated_at"] = _utc_now()
    doc["schema"] = SCHEMA
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".mock_broker_", suffix=".tmp")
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
    return path


def with_ledger(
    root: Optional[Path],
    *,
    historical: bool,
    cash: float,
    buying_power: float,
    account_id: str,
):
    """Context manager-like helper returning (lock, path, load, save)."""
    path = ledger_path(root, historical=historical)
    lock = _lock_for(path)

    def _load() -> dict[str, Any]:
        return load_ledger(
            root, historical=historical, cash=cash, buying_power=buying_power, account_id=account_id
        )

    def _save(doc: dict[str, Any]) -> Path:
        return save_ledger(doc, root, historical=historical)

    return lock, path, _load, _save


def append_event(doc: dict[str, Any], kind: str, payload: dict[str, Any]) -> None:
    events = doc.setdefault("events", [])
    events.insert(
        0,
        {
            "at": _utc_now(),
            "kind": kind,
            "payload": payload,
        },
    )
    doc["events"] = events[:500]
