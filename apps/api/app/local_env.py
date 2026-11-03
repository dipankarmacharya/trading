"""Load local, gitignored env files for SEC identity (Phase 4.2).

Prefer SEC_USER_AGENT in a local .env over storing contact details in any
tracked file. Does not invent names/emails. Never logs the UA value.
"""

from __future__ import annotations

import os
from pathlib import Path

from .paths import repo_root

# Same substring the original facts.py / news.py reject as fake.
_ENGINE_PLACEHOLDER = "you@example.com"


def _candidate_env_files(root: Path | None = None) -> list[Path]:
    root = (root or repo_root()).resolve()
    return [
        root / ".env",
        root / "apps" / "api" / ".env",
    ]


def load_local_env(*, root: Path | None = None, override: bool = False) -> list[str]:
    """Load gitignored .env files into os.environ if python-dotenv is available.

    Returns paths that were loaded (for diagnostics — never includes values).
    Existing process env wins unless override=True.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return []

    loaded: list[str] = []
    for path in _candidate_env_files(root):
        if not path.is_file():
            continue
        load_dotenv(path, override=override)
        loaded.append(str(path))
    return loaded


def sec_user_agent_configured() -> bool:
    """True when original engine would accept a live SEC User-Agent.

    Checks SEC_USER_AGENT then trader/config.json sec_user_agent — same order
    as facts.py / news.py (minus CLI --user-agent). Never returns the value.
    """
    ua = (os.environ.get("SEC_USER_AGENT") or "").strip()
    if not ua:
        cfg = repo_root() / "trader" / "config.json"
        if cfg.is_file():
            try:
                import json

                data = json.loads(cfg.read_text(encoding="utf-8"))
                ua = str(data.get("sec_user_agent") or "").strip()
            except (OSError, ValueError):
                ua = ""
    if not ua or "@" not in ua or _ENGINE_PLACEHOLDER in ua:
        return False
    return True


def sec_user_agent_source() -> str:
    """Where a usable UA would come from — never the contact string itself."""
    env_ua = (os.environ.get("SEC_USER_AGENT") or "").strip()
    if env_ua and "@" in env_ua and _ENGINE_PLACEHOLDER not in env_ua:
        return "SEC_USER_AGENT"
    cfg = repo_root() / "trader" / "config.json"
    if cfg.is_file():
        try:
            import json

            ua = str(json.loads(cfg.read_text(encoding="utf-8")).get("sec_user_agent") or "").strip()
        except (OSError, ValueError):
            ua = ""
        if ua and "@" in ua and _ENGINE_PLACEHOLDER not in ua:
            return "trader/config.json"
    if env_ua:
        return "SEC_USER_AGENT_invalid_or_placeholder"
    return "unset"
