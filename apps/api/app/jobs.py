"""Restart-safe background job queue backed by SQLite.

Status transitions are persisted. A restarted server marks interrupted
queued/running jobs as ``interrupted`` and never auto-replays them.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .db.connection import get_db, reset_db_cache
from .db.repository import (
    get_job_row,
    list_active_scanner_jobs,
    list_job_rows,
    reconcile_interrupted_jobs,
    upsert_job,
)
from .paths import repo_root
from .tool_runner import ManagedProcess


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


TERMINAL = frozenset({"completed", "failed", "cancelled", "interrupted"})
ACTIVE = frozenset({"queued", "running"})


@dataclass
class Job:
    id: str
    kind: str
    status: str
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    duration_ms: Optional[int] = None
    request: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    cancel_requested: bool = False
    tool_run_id: Optional[str] = None
    _managed: ManagedProcess | None = field(default=None, repr=False, compare=False)

    def as_dict(self) -> dict[str, Any]:
        # Keep Step 2/3 contract: ``result`` key (full in-memory when available;
        # after restart, result_meta from DB is exposed as result).
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "request": self.request,
            "result": self.result,
            "error": self.error,
            "warnings": self.warnings,
            "cancel_requested": self.cancel_requested,
            "tool_run_id": self.tool_run_id,
        }

    def to_persist_dict(self) -> dict[str, Any]:
        # Store a compact result_meta — drop huge nested scan documents from jobs row
        # (full snapshots live in scan_history).
        result_meta = None
        if isinstance(self.result, dict):
            result_meta = {
                k: v
                for k, v in self.result.items()
                if k != "scan"
            }
            scan = self.result.get("scan")
            if isinstance(scan, dict):
                result_meta["scan_summary"] = {
                    "mode": scan.get("mode"),
                    "as_of": scan.get("as_of"),
                    "hit_count": len(scan["hits"]) if isinstance(scan.get("hits"), list) else None,
                    "scanned": scan.get("scanned"),
                    "failed": scan.get("failed"),
                }
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "request": self.request,
            "result_meta": result_meta,
            "error": self.error,
            "warnings": self.warnings,
            "cancel_requested": self.cancel_requested,
            "tool_run_id": self.tool_run_id,
        }


def _job_from_row(row: dict[str, Any]) -> Job:
    return Job(
        id=row["id"],
        kind=row["kind"],
        status=row["status"],
        created_at=row["created_at"],
        started_at=row.get("started_at"),
        finished_at=row.get("finished_at"),
        duration_ms=row.get("duration_ms"),
        request=row.get("request") or {},
        result=row.get("result_meta"),
        error=row.get("error"),
        warnings=list(row.get("warnings") or []),
        cancel_requested=bool(row.get("cancel_requested")),
        tool_run_id=row.get("tool_run_id"),
    )


class JobConflictError(RuntimeError):
    def __init__(self, message: str, active_job_id: str):
        super().__init__(message)
        self.active_job_id = active_job_id


class JobNotFoundError(KeyError):
    pass


class JobQueue:
    """Thread-backed job registry with SQLite durability.

    Completion is recorded only after the process exits (or interruption on restart).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._root: Optional[Path] = None
        self._bound = False

    def bind(self, root: Optional[Path] = None, *, reconcile: bool = True) -> list[str]:
        """Attach to a repo root DB, optionally mark interrupted jobs, hydrate cache."""
        root = (root or repo_root()).resolve()
        with self._lock:
            self._root = root
            db = get_db(root)
            interrupted: list[str] = []
            if reconcile:
                interrupted = reconcile_interrupted_jobs(db)
            # Hydrate recent jobs into memory (including just-interrupted)
            self._jobs.clear()
            for row in list_job_rows(db, limit=500, offset=0):
                self._jobs[row["id"]] = _job_from_row(row)
            self._bound = True
            return interrupted

    def _ensure_bound(self) -> Path:
        if not self._bound or self._root is None:
            self.bind(repo_root(), reconcile=False)
        assert self._root is not None
        return self._root

    def _persist(self, job: Job) -> None:
        root = self._ensure_bound()
        upsert_job(get_db(root), job.to_persist_dict())

    def clear(self) -> None:
        """Test helper — drop in-memory jobs (does not kill processes)."""
        with self._lock:
            self._jobs.clear()

    def reset_for_tests(self, root: Path) -> None:
        """Test helper — rebind to an isolated root without reconciling leftovers."""
        with self._lock:
            reset_db_cache()
            self._jobs.clear()
            self._root = root.resolve()
            get_db(self._root)  # migrate
            self._bound = True

    def get(self, job_id: str) -> Job:
        with self._lock:
            self._ensure_bound()
            job = self._jobs.get(job_id)
            if job:
                return job
            row = get_job_row(get_db(self._root), job_id)
            if not row:
                raise JobNotFoundError(job_id)
            job = _job_from_row(row)
            self._jobs[job_id] = job
            return job

    def list_jobs(self, *, kind_prefix: Optional[str] = None) -> list[Job]:
        with self._lock:
            root = self._ensure_bound()
            rows = list_job_rows(get_db(root), kind_prefix=kind_prefix, limit=500, offset=0)
            jobs = []
            for row in rows:
                job = self._jobs.get(row["id"]) or _job_from_row(row)
                # Prefer live in-memory result if richer
                if row["id"] in self._jobs and self._jobs[row["id"]].result is not None:
                    job = self._jobs[row["id"]]
                else:
                    self._jobs[row["id"]] = job
                jobs.append(job)
            return sorted(jobs, key=lambda j: j.created_at, reverse=True)

    def active_scanner_job(self) -> Optional[Job]:
        with self._lock:
            root = self._ensure_bound()
            # Memory first
            for job in self._jobs.values():
                if job.kind.startswith("scanner.") and job.status in ACTIVE:
                    return job
            # DB (covers other workers / post-restart before hydrate)
            actives = list_active_scanner_jobs(get_db(root))
            if actives:
                job = _job_from_row(actives[0])
                self._jobs[job.id] = job
                return job
        return None

    def submit(
        self,
        kind: str,
        request: dict[str, Any],
        worker: Callable[[Job], None],
        *,
        refuse_if_scanner_active: bool = True,
        job_id: Optional[str] = None,
    ) -> Job:
        with self._lock:
            root = self._ensure_bound()
            if refuse_if_scanner_active and kind.startswith("scanner."):
                active = self.active_scanner_job()
                if active is not None:
                    raise JobConflictError(
                        f"scanner job already {active.status}: {active.id}",
                        active.id,
                    )
            job = Job(
                id=job_id or str(uuid.uuid4()),
                kind=kind,
                status="queued",
                created_at=_utc_now(),
                request=dict(request),
            )
            self._jobs[job.id] = job
            self._persist(job)

        def _run() -> None:
            with self._lock:
                if job.cancel_requested:
                    job.status = "cancelled"
                    job.finished_at = _utc_now()
                    self._persist(job)
                    return
                job.status = "running"
                job.started_at = _utc_now()
                self._persist(job)
            try:
                worker(job)
            except Exception as exc:  # noqa: BLE001 — surface as failed job
                with self._lock:
                    if job.status not in TERMINAL:
                        job.status = "failed"
                        job.finished_at = _utc_now()
                        job.error = {
                            "code": "internal_error",
                            "message": str(exc),
                        }
                        self._persist(job)

        threading.Thread(target=_run, name=f"job-{job.id[:8]}", daemon=True).start()
        return job

    def attach_managed(self, job_id: str, managed: ManagedProcess) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job._managed = managed
            if managed.run_id:
                job.tool_run_id = managed.run_id
                self._persist(job)
            if job.cancel_requested:
                managed.request_cancel()

    def request_cancel(self, job_id: str) -> Job:
        with self._lock:
            job = self.get(job_id)
            if job.status in TERMINAL:
                return job
            job.cancel_requested = True
            self._persist(job)
            managed = job._managed
        if managed is not None:
            managed.request_cancel()
        return job

    def mark_finished(
        self,
        job_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
        warnings: list[str] | None = None,
        duration_ms: int | None = None,
        tool_run_id: str | None = None,
    ) -> Job:
        if status not in TERMINAL:
            raise ValueError(f"status must be terminal, got {status}")
        with self._lock:
            job = self.get(job_id)
            job.status = status
            job.finished_at = _utc_now()
            job.result = result
            job.error = error
            if warnings:
                job.warnings = list(warnings)
            if duration_ms is not None:
                job.duration_ms = duration_ms
            if tool_run_id:
                job.tool_run_id = tool_run_id
            job._managed = None
            self._persist(job)
            return job

    def shutdown(self, *, wait_sec: float = 2.0) -> list[str]:
        """Best-effort cancel of active jobs on process shutdown.

        Does not mark completed. Next boot reconciles leftovers as interrupted.
        """
        cancelled: list[str] = []
        with self._lock:
            active = [j for j in self._jobs.values() if j.status in ACTIVE]
        for job in active:
            try:
                self.request_cancel(job.id)
                cancelled.append(job.id)
            except Exception:  # noqa: BLE001
                pass
        deadline = time.time() + max(0.0, wait_sec)
        while time.time() < deadline:
            with self._lock:
                still = [j for j in self._jobs.values() if j.id in cancelled and j.status in ACTIVE]
            if not still:
                break
            time.sleep(0.05)
        return cancelled


# Process-wide queue (one API process).
JOB_QUEUE = JobQueue()
