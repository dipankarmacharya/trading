"""Exclusive workspace file lock for writer tool runs.

Uses fcntl (POSIX). Step 1 provides the lock primitive; Step 2+ job queue
will coordinate long-running writers through it.
"""

from __future__ import annotations

import fcntl
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from .paths import workspace_dir


class WorkspaceLockError(RuntimeError):
    """Raised when the workspace lock cannot be acquired."""


@dataclass
class LockInfo:
    path: str
    held: bool
    owner_pid: int | None = None


class WorkspaceLock:
    """Exclusive advisory lock on trader/.lock."""

    def __init__(self, root: Path | None = None, lock_name: str = ".lock") -> None:
        self.root = root
        self.lock_path = workspace_dir(root) / lock_name
        self._fh = None

    def status(self) -> LockInfo:
        held = False
        owner = None
        if self._fh is not None:
            held = True
            owner = os.getpid()
        return LockInfo(path=str(self.lock_path), held=held, owner_pid=owner)

    def acquire(self, *, timeout_sec: float = 0.0, stale_sec: float = 3600.0) -> None:
        if self._fh is not None:
            return
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.lock_path, "a+", encoding="utf-8")
        deadline = time.monotonic() + max(0.0, timeout_sec)
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    fh.close()
                    raise WorkspaceLockError(
                        f"workspace lock busy: {self.lock_path}"
                    )
                time.sleep(0.05)
        fh.seek(0)
        fh.truncate()
        fh.write(f"pid={os.getpid()}\nheld_at={time.time()}\n")
        fh.flush()
        self._fh = fh
        # Touch mtime for operators; stale_sec reserved for future recovery UX.
        _ = stale_sec

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None

    @contextmanager
    def hold(self, *, timeout_sec: float = 0.0) -> Iterator["WorkspaceLock"]:
        self.acquire(timeout_sec=timeout_sec)
        try:
            yield self
        finally:
            self.release()
