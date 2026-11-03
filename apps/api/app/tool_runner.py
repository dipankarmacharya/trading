"""Subprocess ToolRunner for vendored day-trader-skill scripts.

Invokes original Python tools without modifying their algorithms.
CLI argv must follow TOOL_CONTRACTS.md — this module does not invent flags.
Persists execution records to SQLite when a Database is available (Step 4).
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from .db.connection import Database, get_db
from .db.repository import insert_tool_run
from .lock import WorkspaceLock, WorkspaceLockError
from .paths import TOOL_SCRIPTS, repo_root
from .security import assert_engine_script


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _extract_data_as_of(parsed: Any) -> Optional[str]:
    if not isinstance(parsed, dict):
        return None
    for key in ("data_time", "as_of", "asOf", "bar_time", "time", "created_at"):
        val = parsed.get(key)
        if val:
            return str(val)
    # nested common shapes
    for nest in ("entry", "plan", "scan", "trigger"):
        inner = parsed.get(nest)
        if isinstance(inner, dict):
            found = _extract_data_as_of(inner)
            if found:
                return found
    return None


def _output_meta_from_parsed(parsed: Any) -> dict[str, Any]:
    """Sanitized summary only — never full stdout payloads."""
    if not isinstance(parsed, dict):
        return {"parsed_type": type(parsed).__name__ if parsed is not None else None}
    keys = sorted(parsed.keys())
    meta: dict[str, Any] = {"keys": keys[:40]}
    for k in ("symbol", "status", "mode", "pass", "block", "count", "scanned", "failed"):
        if k in parsed:
            meta[k] = parsed[k]
    hits = parsed.get("hits")
    if isinstance(hits, list):
        meta["hit_count"] = len(hits)
    return meta


@dataclass
class RunResult:
    tool: str
    script: str
    argv: list[str]
    cwd: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    started_at: str
    finished_at: str
    timed_out: bool = False
    cancelled: bool = False
    lock_acquired: bool = False
    parsed_json: Any | None = None
    parse_error: str | None = None
    unconfirmed: list[str] = field(default_factory=list)
    run_id: str | None = None
    input_fingerprint: str | None = None
    persisted: bool = False

    @property
    def ok_process(self) -> bool:
        """Process finished without timeout/cancel. Domain exit codes may still be non-zero."""
        return not self.timed_out and not self.cancelled

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class ToolRunnerError(RuntimeError):
    pass


class ManagedProcess:
    """A live subprocess that can be waited on or cancelled."""

    def __init__(
        self,
        *,
        tool: str,
        script: Path,
        cmd: list[str],
        cwd: Path,
        env: dict[str, str],
        parse_json: bool,
        lock: WorkspaceLock | None,
        lock_acquired: bool,
        started_at: str,
        t0: float,
        run_id: str,
        input_fingerprint: str,
        job_id: str | None,
        artifact_refs: list[dict[str, Any]] | None,
        persist: bool,
        db: Database | None,
    ) -> None:
        self.tool = tool
        self.script = script
        self.cmd = cmd
        self.cwd = cwd
        self.parse_json = parse_json
        self.lock = lock
        self.lock_acquired = lock_acquired
        self.started_at = started_at
        self.t0 = t0
        self.run_id = run_id
        self.input_fingerprint = input_fingerprint
        self.job_id = job_id
        self.artifact_refs = list(artifact_refs or [])
        self.persist = persist
        self.db = db
        self._cancel_requested = False
        # Never pass secrets into recorded env — subprocess still gets a scrubbed copy
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            start_new_session=True,
        )

    @property
    def pid(self) -> int | None:
        return self.proc.pid

    def request_cancel(self) -> None:
        self._cancel_requested = True
        if self.proc.poll() is not None:
            return
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                self.proc.terminate()
            except OSError:
                pass

    def wait(self, timeout_sec: float | None = None) -> RunResult:
        timed_out = False
        cancelled = False
        unconfirmed: list[str] = [
            "Yahoo/SEC/Nasdaq responses are unofficial or delayed when used online",
            "exit codes are domain signals — non-zero is not always a hard failure",
        ]
        try:
            try:
                stdout, stderr = self.proc.communicate(timeout=timeout_sec)
                exit_code = int(self.proc.returncode if self.proc.returncode is not None else -1)
            except subprocess.TimeoutExpired:
                timed_out = True
                self.request_cancel()
                try:
                    stdout, stderr = self.proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError, OSError):
                        self.proc.kill()
                    stdout, stderr = self.proc.communicate(timeout=5)
                exit_code = -9
                stderr = ((stderr or "") + f"\nToolRunner: timed out after {timeout_sec}s").strip()
                unconfirmed.append("run timed out — partial stdout/stderr may be incomplete")

            if self._cancel_requested and not timed_out:
                cancelled = True
                exit_code = -15 if exit_code in (0, None) else exit_code
                unconfirmed.append("run cancelled before natural completion")
        finally:
            if self.lock is not None:
                self.lock.release()

        finished = _utc_now()
        duration_ms = int((time.perf_counter() - self.t0) * 1000)
        stdout = stdout or ""
        stderr = stderr or ""

        parsed: Any | None = None
        parse_error: str | None = None
        if self.parse_json and stdout.strip():
            try:
                parsed = json.loads(stdout)
            except json.JSONDecodeError as exc:
                parse_error = f"stdout is not JSON: {exc}"

        persisted = False
        if self.persist and self.db is not None:
            try:
                insert_tool_run(
                    self.db,
                    run_id=self.run_id,
                    tool=self.tool,
                    job_id=self.job_id,
                    input_fingerprint=self.input_fingerprint,
                    argv=self.cmd[2:],
                    cwd=str(self.cwd),
                    started_at=self.started_at,
                    finished_at=finished,
                    duration_ms=duration_ms,
                    exit_code=exit_code,
                    timed_out=timed_out,
                    cancelled=cancelled,
                    stderr=stderr,
                    parse_error=parse_error,
                    data_as_of=_extract_data_as_of(parsed),
                    artifact_refs=self.artifact_refs,
                    output_meta=_output_meta_from_parsed(parsed),
                    has_parsed_json=isinstance(parsed, dict) and not parse_error,
                )
                persisted = True
            except Exception as exc:  # noqa: BLE001 — persistence must not break tool results
                unconfirmed.append(f"tool run persistence failed: {exc}")

        return RunResult(
            tool=self.tool,
            script=str(self.script),
            argv=self.cmd[2:],
            cwd=str(self.cwd),
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_ms=duration_ms,
            started_at=self.started_at,
            finished_at=finished,
            timed_out=timed_out,
            cancelled=cancelled,
            lock_acquired=self.lock_acquired,
            parsed_json=parsed,
            parse_error=parse_error,
            unconfirmed=unconfirmed,
            run_id=self.run_id,
            input_fingerprint=self.input_fingerprint,
            persisted=persisted,
        )


def _scrub_env(base: dict[str, str], extra: dict[str, str] | None) -> dict[str, str]:
    """Build subprocess env. Sensitive keys are never required for engine tools."""
    run_env = dict(base)
    if extra:
        run_env.update(extra)
    # Drop known credential env vars from the child when present (engine does not need them)
    drop_prefixes = ("ALPACA_", "BROKER_API", "AWS_SECRET", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
    for key in list(run_env.keys()):
        upper = key.upper()
        if any(upper.startswith(p) for p in drop_prefixes) or upper in {
            "API_KEY",
            "SECRET_KEY",
            "ACCESS_TOKEN",
            "AUTHORIZATION",
        }:
            run_env.pop(key, None)
    run_env.setdefault("PYTHONIOENCODING", "utf-8")
    run_env.setdefault("PYTHONUNBUFFERED", "1")
    return run_env


class ToolRunner:
    """Run one engine script with cwd = repo root (so trader/ paths resolve)."""

    def __init__(
        self,
        root: Path | None = None,
        python_bin: str | None = None,
        *,
        db: Database | None = None,
        persist: bool = True,
    ) -> None:
        self.root = (root or repo_root()).resolve()
        self.python_bin = python_bin or sys.executable
        self._db = db
        self.persist = persist

    def _database(self) -> Database | None:
        if not self.persist:
            return None
        if self._db is not None:
            return self._db
        try:
            return get_db(self.root)
        except Exception:
            return None

    def resolve(self, tool: str) -> Path:
        return assert_engine_script(tool, self.root)

    def known_tools(self) -> list[str]:
        return sorted(TOOL_SCRIPTS)

    def _prepare(
        self,
        tool: str,
        args: Sequence[str] | None,
        *,
        acquire_lock: bool,
        lock_timeout_sec: float,
        env: dict[str, str] | None,
        parse_json: bool,
        run_id: str | None,
        job_id: str | None,
        input_fingerprint: str | None,
        artifact_refs: list[dict[str, Any]] | None,
        persist: bool | None,
    ) -> ManagedProcess:
        args = list(args or [])
        try:
            script = self.resolve(tool)
        except Exception as exc:  # ToolAPIError / KeyError / FileNotFoundError
            raise ToolRunnerError(str(exc)) from exc

        # argv as list — never shell=True (prevents command injection)
        cmd = [self.python_bin, str(script), *[str(a) for a in args]]
        lock: WorkspaceLock | None = None
        lock_acquired = False
        if acquire_lock:
            lock = WorkspaceLock(self.root)
            lock.acquire(timeout_sec=lock_timeout_sec)
            lock_acquired = True

        rid = run_id or str(uuid.uuid4())
        fp = input_fingerprint or _fingerprint({"tool": tool, "argv": args})
        do_persist = self.persist if persist is None else persist

        try:
            return ManagedProcess(
                tool=tool,
                script=script,
                cmd=cmd,
                cwd=self.root,
                env=_scrub_env(os.environ, env),
                parse_json=parse_json,
                lock=lock,
                lock_acquired=lock_acquired,
                started_at=_utc_now(),
                t0=time.perf_counter(),
                run_id=rid,
                input_fingerprint=fp,
                job_id=job_id,
                artifact_refs=artifact_refs,
                persist=do_persist,
                db=self._database() if do_persist else None,
            )
        except Exception:
            if lock is not None:
                lock.release()
            raise

    def start(
        self,
        tool: str,
        args: Sequence[str] | None = None,
        *,
        acquire_lock: bool = False,
        lock_timeout_sec: float = 0.0,
        parse_json: bool = False,
        env: dict[str, str] | None = None,
        run_id: str | None = None,
        job_id: str | None = None,
        input_fingerprint: str | None = None,
        artifact_refs: list[dict[str, Any]] | None = None,
        persist: bool | None = None,
    ) -> ManagedProcess:
        """Start a managed subprocess (for cancellable background jobs)."""
        try:
            return self._prepare(
                tool,
                args,
                acquire_lock=acquire_lock,
                lock_timeout_sec=lock_timeout_sec,
                env=env,
                parse_json=parse_json,
                run_id=run_id,
                job_id=job_id,
                input_fingerprint=input_fingerprint,
                artifact_refs=artifact_refs,
                persist=persist,
            )
        except WorkspaceLockError:
            raise
        except Exception:
            raise

    def run(
        self,
        tool: str,
        args: Sequence[str] | None = None,
        *,
        timeout_sec: float | None = 120.0,
        acquire_lock: bool = False,
        lock_timeout_sec: float = 0.0,
        parse_json: bool = False,
        env: dict[str, str] | None = None,
        run_id: str | None = None,
        job_id: str | None = None,
        input_fingerprint: str | None = None,
        artifact_refs: list[dict[str, Any]] | None = None,
        persist: bool | None = None,
    ) -> RunResult:
        """Execute ``python <script> <args…>`` with cwd=repo root and wait for exit."""
        try:
            managed = self.start(
                tool,
                args,
                acquire_lock=acquire_lock,
                lock_timeout_sec=lock_timeout_sec,
                parse_json=parse_json,
                env=env,
                run_id=run_id,
                job_id=job_id,
                input_fingerprint=input_fingerprint,
                artifact_refs=artifact_refs,
                persist=persist,
            )
        except WorkspaceLockError:
            raise
        except ToolRunnerError:
            raise
        return managed.wait(timeout_sec=timeout_sec)
