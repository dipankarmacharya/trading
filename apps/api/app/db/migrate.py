"""Versioned SQLite migrations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def list_migration_files() -> list[Path]:
    if not MIGRATIONS_DIR.is_dir():
        return []
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    return files


def _version_of(path: Path) -> str:
    # 001_initial.sql -> 001_initial
    return path.stem


def applied_versions(conn: sqlite3.Connection) -> set[str]:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
          version TEXT PRIMARY KEY,
          applied_at TEXT NOT NULL
        )
        """
    )
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {r[0] if not isinstance(r, sqlite3.Row) else r["version"] for r in rows}


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply pending migrations in order. Returns list of newly applied versions."""
    conn.execute("PRAGMA foreign_keys = ON")
    applied = applied_versions(conn)
    newly: list[str] = []
    for path in list_migration_files():
        version = _version_of(path)
        if version in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        with conn:
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, _utc_now()),
            )
        newly.append(version)
    return newly
