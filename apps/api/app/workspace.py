"""Bootstrap and inspect the shared trader/ workspace.

Seeds trader/config.json from the upstream example with paper trading forced
on. Never modifies engine/day-trader-skill algorithms.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import config_example, repo_root, workspace_dir

STATE_SUBDIRS = ("state",)
PLACEHOLDER_UA = "Your Name you@example.com"
# Original facts.py / news.py reject any UA containing this substring.
_ENGINE_UA_PLACEHOLDER = "you@example.com"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class WorkspaceStatus:
    root: str
    workspace: str
    present: bool
    config_path: str
    config_exists: bool
    paper: bool | None
    sec_user_agent_set: bool
    created: bool
    files: list[str]
    warnings: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "workspace": self.workspace,
            "present": self.present,
            "config_path": self.config_path,
            "config_exists": self.config_exists,
            "paper": self.paper,
            "sec_user_agent_set": self.sec_user_agent_set,
            "created": self.created,
            "files": self.files,
            "warnings": self.warnings,
            "as_of": _utc_now(),
        }


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object in {path}")
    return data


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def ensure_workspace(
    root: Path | None = None,
    *,
    force_paper: bool = True,
    create_config: bool = True,
) -> WorkspaceStatus:
    """Create trader/ + state/ and seed config.json if missing.

    If config already exists, it is left intact except ``paper`` may be forced
    True when force_paper=True (Phase 1 default: paper-only).
    """
    root = (root or repo_root()).resolve()
    ws = workspace_dir(root)
    warnings: list[str] = []
    created = False

    ws.mkdir(parents=True, exist_ok=True)
    for name in STATE_SUBDIRS:
        (ws / name).mkdir(parents=True, exist_ok=True)

    config_path = ws / "config.json"
    paper: bool | None = None
    sec_set = False

    if not config_path.is_file():
        if create_config:
            example = config_example(root)
            if not example.is_file():
                raise FileNotFoundError(
                    f"missing upstream config example: {example}"
                )
            data = _load_json(example)
            data["paper"] = True
            # Keep placeholder UA visible; settings will replace it later.
            if not str(data.get("sec_user_agent") or "").strip():
                data["sec_user_agent"] = PLACEHOLDER_UA
            _atomic_write_json(config_path, data)
            created = True
            paper = True
            sec_set = bool(data.get("sec_user_agent"))
            warnings.append(
                "seeded trader/config.json from trader-budget/config.example.json "
                "with paper=true"
            )
        else:
            warnings.append("trader/config.json missing")
    else:
        data = _load_json(config_path)
        paper = bool(data.get("paper")) if "paper" in data else None
        ua = str(data.get("sec_user_agent") or "").strip()
        env_ua = (os.environ.get("SEC_USER_AGENT") or "").strip()
        cfg_ok = bool(ua) and "@" in ua and _ENGINE_UA_PLACEHOLDER not in ua
        env_ok = bool(env_ua) and "@" in env_ua and _ENGINE_UA_PLACEHOLDER not in env_ua
        sec_set = env_ok or cfg_ok
        if force_paper and data.get("paper") is not True:
            data["paper"] = True
            _atomic_write_json(config_path, data)
            paper = True
            warnings.append(
                "forced paper=true in trader/config.json (Phase 1 paper-only mode)"
            )
        if not sec_set:
            warnings.append(
                "SEC User-Agent not configured for live EDGAR. Preferred: set "
                "SEC_USER_AGENT in a gitignored repo-root .env (real name + email), "
                "then restart the API. Fallback: real sec_user_agent in "
                "trader/config.json (already gitignored via trader/**). "
                "Placeholder you@example.com is rejected by the original tools."
            )

    files = sorted(
        p.relative_to(ws).as_posix()
        for p in ws.rglob("*")
        if p.is_file() and p.name != ".gitkeep"
    )

    return WorkspaceStatus(
        root=str(root),
        workspace=str(ws),
        present=ws.is_dir(),
        config_path=str(config_path),
        config_exists=config_path.is_file(),
        paper=paper,
        sec_user_agent_set=sec_set,
        created=created,
        files=files,
        warnings=warnings,
    )


def read_config(root: Path | None = None) -> dict[str, Any]:
    path = workspace_dir(root) / "config.json"
    if not path.is_file():
        raise FileNotFoundError(f"workspace config missing: {path}")
    return _load_json(path)
