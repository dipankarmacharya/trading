"""Repository and engine path helpers.

Respects TRADEROS_ROOT for tests; defaults to the monorepo root
(three levels above apps/api/app/).
"""

from __future__ import annotations

import os
from pathlib import Path

# skill folder name -> script filename (must match vendored engine)
TOOL_SCRIPTS: dict[str, tuple[str, str]] = {
    "scanner": ("trader-scanner", "scan.py"),
    "news": ("trader-news", "news.py"),
    "entry": ("trader-entry", "entry.py"),
    "exit": ("trader-exit", "exit.py"),
    "timemachine": ("trader-timemachine", "timemachine.py"),
    "budget": ("trader-budget", "size.py"),
    "risk": ("trader-risk", "check.py"),
    "broker": ("trader-broker", "ticket.py"),
    "alerts": ("trader-alerts", "alerts.py"),
    "analyst": ("trader-analyst", "facts.py"),
    "pelosi": ("trader-pelosi", "ptr.py"),
}


def repo_root() -> Path:
    env = os.environ.get("TRADEROS_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[3]


def engine_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / "engine" / "day-trader-skill"


def workspace_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / "trader"


def engine_sha_file(root: Path | None = None) -> Path:
    return (root or repo_root()) / "ENGINE_SHA.txt"


def config_example(root: Path | None = None) -> Path:
    return engine_dir(root) / "trader-budget" / "config.example.json"


def tool_script(tool: str, root: Path | None = None) -> Path:
    """Resolve a ToolRunner tool key to an absolute script path."""
    key = tool.strip().lower()
    if key not in TOOL_SCRIPTS:
        known = ", ".join(sorted(TOOL_SCRIPTS))
        raise KeyError(f"unknown tool {tool!r}; expected one of: {known}")
    skill, script = TOOL_SCRIPTS[key]
    path = engine_dir(root) / skill / script
    if not path.is_file():
        raise FileNotFoundError(f"engine script missing: {path}")
    return path.resolve()


def list_skills(root: Path | None = None) -> list[str]:
    eng = engine_dir(root)
    if not eng.is_dir():
        return []
    return sorted(
        p.name
        for p in eng.iterdir()
        if p.is_dir() and (p / "SKILL.md").is_file()
    )


def read_engine_sha(root: Path | None = None) -> str | None:
    path = engine_sha_file(root)
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("commit="):
            return line.split("=", 1)[1].strip()
    return None
