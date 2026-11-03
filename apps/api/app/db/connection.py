"""SQLite connection helpers — WAL, foreign keys, per-root cache."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Optional

from ..paths import repo_root, workspace_dir
from .migrate import migrate


def db_path(root: Optional[Path] = None) -> Path:
    root = (root or repo_root()).resolve()
    return workspace_dir(root) / "state" / "traderos.db"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


class Database:
    """Thin wrapper around a SQLite connection for one repo root."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = (root or repo_root()).resolve()
        self.path = db_path(self.root)
        self._lock = threading.RLock()
        self._conn = connect(self.path)
        migrate(self._conn)

    def connection(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def executemany(self, sql: str, seq) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.executemany(sql, seq)
            self._conn.commit()
            return cur

    def transaction(self):
        return _Transaction(self)


class _Transaction:
    def __init__(self, db: Database) -> None:
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        self.db._lock.acquire()
        self.db._conn.execute("BEGIN")
        return self.db._conn

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self.db._conn.commit()
            else:
                self.db._conn.rollback()
        finally:
            self.db._lock.release()


_CACHE: dict[str, Database] = {}
_CACHE_LOCK = threading.Lock()


def get_db(root: Optional[Path] = None) -> Database:
    root = (root or repo_root()).resolve()
    key = str(root)
    with _CACHE_LOCK:
        db = _CACHE.get(key)
        if db is None:
            db = Database(root)
            _CACHE[key] = db
        return db


def reset_db_cache() -> None:
    """Test helper — close and drop cached Database instances."""
    with _CACHE_LOCK:
        for db in _CACHE.values():
            try:
                db.close()
            except Exception:  # noqa: BLE001
                pass
        _CACHE.clear()
