"""CRUD helpers for tool runs, jobs, scan history, and app meta."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from .connection import Database
from .redaction import redact_argv, redact_mapping, redact_text


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _dumps(obj: Any) -> Optional[str]:
    if obj is None:
        return None
    return json.dumps(redact_mapping(obj), default=str, separators=(",", ":"))


def _loads(text: Optional[str]) -> Any:
    if text is None or text == "":
        return None
    return json.loads(text)


def classify_run(
    *,
    exit_code: Optional[int],
    timed_out: bool,
    cancelled: bool,
    interrupted: bool = False,
    parse_error: Optional[str] = None,
    has_parsed_json: bool = False,
) -> tuple[bool, str]:
    """Return (success_flag, classification). success = process finished cleanly."""
    if interrupted:
        return False, "interrupted"
    if timed_out:
        return False, "timeout"
    if cancelled:
        return False, "cancelled"
    if exit_code is None:
        return False, "failed"
    if exit_code == 0:
        return True, "success"
    if has_parsed_json and not parse_error:
        return True, "domain_nonzero"
    return False, "failed"


# --- Jobs ------------------------------------------------------------------------

def upsert_job(db: Database, job: dict[str, Any]) -> None:
    now = _utc_now()
    db.execute(
        """
        INSERT INTO jobs (
          id, kind, status, created_at, started_at, finished_at, duration_ms,
          request_json, result_meta_json, error_json, warnings_json,
          cancel_requested, tool_run_id, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          kind=excluded.kind,
          status=excluded.status,
          started_at=excluded.started_at,
          finished_at=excluded.finished_at,
          duration_ms=excluded.duration_ms,
          request_json=excluded.request_json,
          result_meta_json=excluded.result_meta_json,
          error_json=excluded.error_json,
          warnings_json=excluded.warnings_json,
          cancel_requested=excluded.cancel_requested,
          tool_run_id=excluded.tool_run_id,
          updated_at=excluded.updated_at
        """,
        (
            job["id"],
            job["kind"],
            job["status"],
            job["created_at"],
            job.get("started_at"),
            job.get("finished_at"),
            job.get("duration_ms"),
            _dumps(job.get("request") or {}),
            _dumps(job.get("result_meta")),
            _dumps(job.get("error")),
            _dumps(job.get("warnings") or []),
            1 if job.get("cancel_requested") else 0,
            job.get("tool_run_id"),
            now,
        ),
    )


def get_job_row(db: Database, job_id: str) -> Optional[dict[str, Any]]:
    cur = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
    row = cur.fetchone()
    return _job_row_to_dict(row) if row else None


def list_job_rows(
    db: Database,
    *,
    kind_prefix: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kind_prefix:
        clauses.append("kind LIKE ?")
        params.append(f"{kind_prefix}%")
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.extend([limit, offset])
    cur = db.execute(
        f"SELECT * FROM jobs{where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        tuple(params),
    )
    return [_job_row_to_dict(r) for r in cur.fetchall()]


def list_active_scanner_jobs(db: Database) -> list[dict[str, Any]]:
    cur = db.execute(
        """
        SELECT * FROM jobs
        WHERE kind LIKE 'scanner.%' AND status IN ('queued', 'running')
        ORDER BY created_at ASC
        """
    )
    return [_job_row_to_dict(r) for r in cur.fetchall()]


def reconcile_interrupted_jobs(db: Database) -> list[str]:
    """Mark any queued/running jobs as interrupted after a process restart.

    Never auto-replays work. Returns interrupted job ids.
    """
    now = _utc_now()
    cur = db.execute(
        "SELECT id, status FROM jobs WHERE status IN ('queued', 'running')"
    )
    rows = cur.fetchall()
    ids: list[str] = []
    for row in rows:
        jid = row["id"]
        prev = row["status"]
        error = {
            "code": "interrupted",
            "message": (
                f"job was {prev} when the API process stopped; "
                "marked interrupted — not auto-replayed"
            ),
            "details": {"previous_status": prev},
        }
        db.execute(
            """
            UPDATE jobs SET
              status = 'interrupted',
              finished_at = COALESCE(finished_at, ?),
              error_json = ?,
              updated_at = ?
            WHERE id = ?
            """,
            (now, _dumps(error), now, jid),
        )
        ids.append(jid)
    return ids


def _job_row_to_dict(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "duration_ms": row["duration_ms"],
        "request": _loads(row["request_json"]) or {},
        "result_meta": _loads(row["result_meta_json"]),
        "error": _loads(row["error_json"]),
        "warnings": _loads(row["warnings_json"]) or [],
        "cancel_requested": bool(row["cancel_requested"]),
        "tool_run_id": row["tool_run_id"],
        "updated_at": row["updated_at"],
    }


# --- Tool runs -------------------------------------------------------------------

def insert_tool_run(
    db: Database,
    *,
    run_id: Optional[str] = None,
    tool: str,
    job_id: Optional[str] = None,
    input_fingerprint: Optional[str] = None,
    argv: Sequence[str],
    cwd: Optional[str] = None,
    started_at: str,
    finished_at: Optional[str] = None,
    duration_ms: Optional[int] = None,
    exit_code: Optional[int] = None,
    timed_out: bool = False,
    cancelled: bool = False,
    interrupted: bool = False,
    stderr: Optional[str] = None,
    parse_error: Optional[str] = None,
    data_as_of: Optional[str] = None,
    artifact_refs: Optional[list[dict[str, Any]]] = None,
    output_meta: Optional[dict[str, Any]] = None,
    has_parsed_json: bool = False,
) -> str:
    rid = run_id or str(uuid.uuid4())
    success, classification = classify_run(
        exit_code=exit_code,
        timed_out=timed_out,
        cancelled=cancelled,
        interrupted=interrupted,
        parse_error=parse_error,
        has_parsed_json=has_parsed_json,
    )
    # Ensure parent job exists if referenced (FK)
    if job_id:
        existing = get_job_row(db, job_id)
        if not existing:
            job_id = None
    db.execute(
        """
        INSERT INTO tool_runs (
          id, tool, job_id, input_fingerprint, argv_json, cwd,
          started_at, finished_at, duration_ms, exit_code, success, classification,
          data_as_of, stderr_redacted, parse_error, timed_out, cancelled,
          artifact_refs_json, output_meta_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rid,
            tool,
            job_id,
            input_fingerprint,
            _dumps(redact_argv(list(argv))),
            cwd,
            started_at,
            finished_at,
            duration_ms,
            exit_code,
            1 if success else 0,
            classification,
            data_as_of,
            redact_text(stderr),
            redact_text(parse_error) if parse_error else None,
            1 if timed_out else 0,
            1 if cancelled else 0,
            _dumps(artifact_refs or []),
            _dumps(output_meta or {}),
            _utc_now(),
        ),
    )
    if job_id:
        db.execute(
            "UPDATE jobs SET tool_run_id = ?, updated_at = ? WHERE id = ?",
            (rid, _utc_now(), job_id),
        )
    return rid


def get_tool_run(db: Database, run_id: str) -> Optional[dict[str, Any]]:
    cur = db.execute("SELECT * FROM tool_runs WHERE id = ?", (run_id,))
    row = cur.fetchone()
    return _run_row_to_dict(row) if row else None


def list_tool_runs(
    db: Database,
    *,
    tool: Optional[str] = None,
    classification: Optional[str] = None,
    job_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if tool:
        clauses.append("tool = ?")
        params.append(tool)
    if classification:
        clauses.append("classification = ?")
        params.append(classification)
    if job_id:
        clauses.append("job_id = ?")
        params.append(job_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    total = db.execute(f"SELECT COUNT(*) AS c FROM tool_runs{where}", tuple(params)).fetchone()["c"]
    cur = db.execute(
        f"SELECT * FROM tool_runs{where} ORDER BY started_at DESC LIMIT ? OFFSET ?",
        tuple(params + [limit, offset]),
    )
    return [_run_row_to_dict(r) for r in cur.fetchall()], int(total)


def _run_row_to_dict(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "run_id": row["id"],
        "tool": row["tool"],
        "job_id": row["job_id"],
        "input_fingerprint": row["input_fingerprint"],
        "argv": _loads(row["argv_json"]) or [],
        "cwd": row["cwd"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "duration_ms": row["duration_ms"],
        "exit_code": row["exit_code"],
        "success": bool(row["success"]),
        "classification": row["classification"],
        "data_as_of": row["data_as_of"],
        "stderr_redacted": row["stderr_redacted"],
        "parse_error": row["parse_error"],
        "timed_out": bool(row["timed_out"]),
        "cancelled": bool(row["cancelled"]),
        "artifact_refs": _loads(row["artifact_refs_json"]) or [],
        "output_meta": _loads(row["output_meta_json"]) or {},
        "created_at": row["created_at"],
    }


# --- Scan history ----------------------------------------------------------------

def insert_scan_history(
    db: Database,
    *,
    scan_id: Optional[str] = None,
    job_id: str,
    tool_run_id: Optional[str] = None,
    mode: str,
    status: str,
    zero_hits: bool = False,
    hit_count: Optional[int] = None,
    partial: bool = False,
    input_fingerprint: Optional[str] = None,
    data_as_of: Optional[str] = None,
    argv: Optional[Sequence[str]] = None,
    snapshot: Optional[dict[str, Any]] = None,
    snapshot_path: Optional[str] = None,
    promote: Optional[dict[str, Any]] = None,
    error: Optional[dict[str, Any]] = None,
    created_at: Optional[str] = None,
    finished_at: Optional[str] = None,
) -> str:
    sid = scan_id or str(uuid.uuid4())
    db.execute(
        """
        INSERT INTO scan_history (
          id, job_id, tool_run_id, mode, status, zero_hits, hit_count, partial,
          input_fingerprint, data_as_of, argv_json, snapshot_path, snapshot_json,
          promote_json, error_json, created_at, finished_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
            job_id,
            tool_run_id,
            mode,
            status,
            1 if zero_hits else 0,
            hit_count,
            1 if partial else 0,
            input_fingerprint,
            data_as_of,
            _dumps(redact_argv(list(argv or []))),
            snapshot_path,
            _dumps(snapshot) if snapshot is not None else None,
            _dumps(promote),
            _dumps(error),
            created_at or _utc_now(),
            finished_at,
        ),
    )
    return sid


def get_scan(db: Database, scan_id: str) -> Optional[dict[str, Any]]:
    cur = db.execute("SELECT * FROM scan_history WHERE id = ?", (scan_id,))
    row = cur.fetchone()
    return _scan_row_to_dict(row) if row else None


def list_scans(
    db: Database,
    *,
    mode: Optional[str] = None,
    status: Optional[str] = None,
    zero_hits: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if mode:
        clauses.append("mode = ?")
        params.append(mode)
    if status:
        clauses.append("status = ?")
        params.append(status)
    if zero_hits is not None:
        clauses.append("zero_hits = ?")
        params.append(1 if zero_hits else 0)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    total = db.execute(f"SELECT COUNT(*) AS c FROM scan_history{where}", tuple(params)).fetchone()["c"]
    cur = db.execute(
        f"SELECT * FROM scan_history{where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        tuple(params + [limit, offset]),
    )
    return [_scan_row_to_dict(r) for r in cur.fetchall()], int(total)


def _scan_row_to_dict(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "scan_id": row["id"],
        "job_id": row["job_id"],
        "tool_run_id": row["tool_run_id"],
        "mode": row["mode"],
        "status": row["status"],
        "zero_hits": bool(row["zero_hits"]),
        "hit_count": row["hit_count"],
        "partial": bool(row["partial"]),
        "input_fingerprint": row["input_fingerprint"],
        "data_as_of": row["data_as_of"],
        "argv": _loads(row["argv_json"]) or [],
        "snapshot_path": row["snapshot_path"],
        "snapshot": _loads(row["snapshot_json"]),
        "promote": _loads(row["promote_json"]),
        "error": _loads(row["error_json"]),
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
    }


# --- App meta --------------------------------------------------------------------

def set_meta(db: Database, key: str, value: Any) -> None:
    db.execute(
        """
        INSERT INTO app_meta(key, value_json, updated_at) VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
        """,
        (key, _dumps(value), _utc_now()),
    )


def get_meta(db: Database, key: str) -> Any:
    cur = db.execute("SELECT value_json FROM app_meta WHERE key = ?", (key,))
    row = cur.fetchone()
    return _loads(row["value_json"]) if row else None


def write_scan_snapshot_file(
    root: Path,
    scan_id: str,
    snapshot: dict[str, Any],
) -> str:
    """Immutable file reference under trader/history/scans/ — never overwritten."""
    dest_dir = root / "trader" / "history" / "scans"
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{scan_id}.json"
    if path.exists():
        # Never replace an existing historical snapshot
        return str(path)
    tmp = path.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(redact_mapping(snapshot), fh, indent=2, default=str)
        fh.write("\n")
    tmp.replace(path)
    return str(path)
