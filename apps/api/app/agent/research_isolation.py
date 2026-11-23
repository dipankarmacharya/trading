"""Request-scoped research workspace isolation for multi-symbol workflows.

The original engines write shared artifacts under ``trader/`` (entry.json,
plan.json, orders.json). Concurrent or sequential analyses in one process must
not bleed levels/fingerprints across symbols or into the user's saved broker
ledgers.

Approach: temporarily point ``TRADEROS_ROOT`` at a fresh temp tree (engine
symlink + empty trader workspace) under a process-wide lock, run analysis,
then restore the previous root. Original engine algorithms are unchanged.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from ..paths import repo_root

# Serialize TRADEROS_ROOT swaps — env is process-global.
_RESEARCH_ROOT_LOCK = threading.RLock()

WALL_FIXTURE = (
    Path(__file__).resolve().parents[4]
    / "engine"
    / "day-trader-skill"
    / "tests"
    / "fixtures"
    / "trader-scanner"
    / "wall5m-2026-10-19.json.gz"
)
ENTRY_TSLA_FIXTURE = (
    Path(__file__).resolve().parents[4]
    / "engine"
    / "day-trader-skill"
    / "tests"
    / "fixtures"
    / "trader-entry"
    / "TSLA-2026-10-19-5m.json"
)


def wall_fixture_path() -> Path:
    return WALL_FIXTURE


def tsla_entry_fixture_path() -> Path:
    return ENTRY_TSLA_FIXTURE


def symbol_in_wall(symbol: str, *, wall_path: Optional[Path] = None) -> bool:
    path = wall_path or WALL_FIXTURE
    if not path.is_file():
        return False
    sym = symbol.upper()
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        wall = json.load(fh)
    return isinstance(wall, dict) and sym in wall


def extract_wall_chart_offline(
    symbol: str,
    dest: Path,
    *,
    wall_path: Optional[Path] = None,
) -> Path:
    """Write a per-symbol offline chart JSON suitable for entry --offline."""
    path = wall_path or WALL_FIXTURE
    sym = symbol.upper()
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        wall = json.load(fh)
    if not isinstance(wall, dict) or sym not in wall:
        raise FileNotFoundError(f"{sym} not present in wall fixture {path}")
    raw = wall[sym]
    payload: dict[str, Any]
    if isinstance(raw, dict) and "chart" in raw:
        payload = raw
    else:
        payload = {"chart": raw}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload), encoding="utf-8")
    return dest


def _seed_isolated_root(dest: Path, *, monorepo: Path) -> None:
    (dest / "engine").mkdir(parents=True, exist_ok=True)
    eng_link = dest / "engine" / "day-trader-skill"
    if not eng_link.exists():
        os.symlink(
            monorepo / "engine" / "day-trader-skill",
            eng_link,
            target_is_directory=True,
        )
    sha_src = monorepo / "ENGINE_SHA.txt"
    if sha_src.is_file():
        shutil.copy2(sha_src, dest / "ENGINE_SHA.txt")
    trader = dest / "trader"
    trader.mkdir(parents=True, exist_ok=True)
    (trader / "state").mkdir(exist_ok=True)
    cfg = monorepo / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
    if cfg.is_file():
        shutil.copy2(cfg, trader / "config.json")
    (trader / "favorites.txt").write_text("TSLA|Tesla\nNVDA|NVIDIA\nAAPL|Apple\n", encoding="utf-8")
    (trader / "universe.txt").write_text(
        "TSLA|Tesla\nNVDA|NVIDIA\nAAPL|Apple\n", encoding="utf-8"
    )


@contextmanager
def isolated_research_root(*, label: str = "research") -> Iterator[Path]:
    """Yield an isolated TRADEROS_ROOT; restores previous env on exit."""
    monorepo = Path(__file__).resolve().parents[4]
    # Prefer real monorepo even if tests already set TRADEROS_ROOT
    if (monorepo / "engine" / "day-trader-skill").is_dir() is False:
        monorepo = repo_root()
        # Walk up if we're inside a prior isolate
        for parent in [monorepo, *monorepo.parents]:
            if (parent / "engine" / "day-trader-skill").is_dir() and (
                parent / "ENGINE_SHA.txt"
            ).is_file():
                monorepo = parent
                break

    with _RESEARCH_ROOT_LOCK:
        prev = os.environ.get("TRADEROS_ROOT")
        tmp = tempfile.mkdtemp(prefix=f"traderos-{label}-")
        root = Path(tmp)
        try:
            _seed_isolated_root(root, monorepo=monorepo)
            os.environ["TRADEROS_ROOT"] = str(root)
            # Drop path/settings caches that bake in old roots
            try:
                from ..settings import reset_settings_cache

                reset_settings_cache()
            except Exception:
                pass
            yield root
        finally:
            if prev is None:
                os.environ.pop("TRADEROS_ROOT", None)
            else:
                os.environ["TRADEROS_ROOT"] = prev
            try:
                from ..settings import reset_settings_cache

                reset_settings_cache()
            except Exception:
                pass
            shutil.rmtree(root, ignore_errors=True)


def resolve_offline_chart_for_symbol(
    symbol: str,
    *,
    isolated_trader: Path,
    data_mode: Optional[str],
    explicit_offline: Optional[str] = None,
) -> tuple[Optional[str], str]:
    """Return (offline_path, reason). Prefer TSLA classroom reel; else wall extract."""
    sym = symbol.upper()
    if explicit_offline:
        return str(explicit_offline), "explicit_offline_path"
    if data_mode != "offline_fixture":
        return None, "live_or_unspecified_mode_no_auto_fixture"
    if sym == "TSLA" and ENTRY_TSLA_FIXTURE.is_file():
        return str(ENTRY_TSLA_FIXTURE), "tsla_classroom_entry_fixture"
    if symbol_in_wall(sym):
        dest = isolated_trader / f"offline-{sym}-5m.json"
        extract_wall_chart_offline(sym, dest)
        return str(dest), "wall5m_2026-10-19_extract"
    return None, "no_compatible_offline_intraday_fixture"
