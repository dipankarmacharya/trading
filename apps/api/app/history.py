"""History query helpers for tool runs and scan records."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from .db.connection import get_db
from .db.repository import get_scan, get_tool_run, list_scans, list_tool_runs
from .errors import ToolAPIError
from .paths import repo_root


def list_runs(
    *,
    root: Optional[Path] = None,
    tool: Optional[str] = None,
    classification: Optional[str] = None,
    job_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    db = get_db(root)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    items, total = list_tool_runs(
        db,
        tool=tool,
        classification=classification,
        job_id=job_id,
        limit=limit,
        offset=offset,
    )
    return {
        "what": "listed tool execution history",
        "why": "SQLite RunRecords from ToolRunner (Step 4)",
        "data_used": {
            "tool": tool,
            "classification": classification,
            "job_id": job_id,
            "limit": limit,
            "offset": offset,
            "total": total,
        },
        "unconfirmed": [
            "history stores redacted metadata — not full stdout or credentials",
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "runs": items,
    }


def get_run(run_id: str, *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    row = get_tool_run(get_db(root), run_id)
    if not row:
        raise ToolAPIError(
            "not_found",
            f"no tool run with id {run_id}",
            status_code=404,
            details={"run_id": run_id},
        )
    return {
        "what": "loaded tool execution record",
        "why": "immutable history row from SQLite",
        "data_used": {"run_id": run_id},
        "unconfirmed": [],
        "run": row,
    }


def list_scan_history(
    *,
    root: Optional[Path] = None,
    mode: Optional[str] = None,
    status: Optional[str] = None,
    zero_hits: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    db = get_db(root)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    items, total = list_scans(
        db,
        mode=mode,
        status=status,
        zero_hits=zero_hits,
        limit=limit,
        offset=offset,
    )
    # List view: omit bulky snapshot bodies
    lean = []
    for item in items:
        lean.append(
            {
                **{k: v for k, v in item.items() if k != "snapshot"},
                "has_snapshot": item.get("snapshot") is not None or bool(item.get("snapshot_path")),
            }
        )
    return {
        "what": "listed scanner execution history",
        "why": "immutable scan snapshots separate from trader/watchlist.json",
        "data_used": {
            "mode": mode,
            "status": status,
            "zero_hits": zero_hits,
            "limit": limit,
            "offset": offset,
            "total": total,
        },
        "unconfirmed": [
            "zero-hit completed scans are valid results, distinct from failed scans",
            "watchlist.json may still hold a prior successful promote",
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "scans": lean,
    }


def get_scan_history(scan_id: str, *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    row = get_scan(get_db(root), scan_id)
    if not row:
        raise ToolAPIError(
            "not_found",
            f"no scan history with id {scan_id}",
            status_code=404,
            details={"scan_id": scan_id},
        )
    return {
        "what": "loaded scanner history record",
        "why": "immutable snapshot for one scan job — not replaced by later scans",
        "data_used": {"scan_id": scan_id},
        "unconfirmed": [],
        "scan": row,
    }
