"""Input validation and path/symbol security helpers (Phase 1 Step 5).

Prevents path traversal, invalid tickers, and execution outside the
vendored engine allowlist. Does not invent trading logic.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Sequence, Union

from .db.redaction import redact_mapping, redact_text
from .errors import ToolAPIError
from .paths import TOOL_SCRIPTS, engine_dir, repo_root, tool_script, workspace_dir

# Nasdaq/Yahoo-style tickers used by upstream fixtures (TSLA, BRK.B, etc.)
_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]{0,9}$")
_SYMBOLS_SPLIT = re.compile(r"[\s,]+")


def normalize_symbol(symbol: str) -> str:
    s = (symbol or "").strip().upper()
    if not s or not _SYMBOL_RE.match(s):
        raise ToolAPIError(
            "invalid_symbol",
            f"invalid ticker symbol {symbol!r}; expected 1–10 alphanumeric/dot chars",
            status_code=400,
        )
    return s


def normalize_symbols(value: Union[str, Sequence[str], None]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p for p in _SYMBOLS_SPLIT.split(value.strip()) if p]
    else:
        parts = [str(p).strip() for p in value if str(p).strip()]
    if not parts:
        raise ToolAPIError("invalid_symbols", "symbols is empty or invalid", status_code=400)
    normed = [normalize_symbol(p) for p in parts]
    return ",".join(normed)


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def allowed_data_roots(root: Optional[Path] = None) -> list[Path]:
    """Paths user-supplied file arguments may resolve into."""
    root = (root or repo_root()).resolve()
    roots = [
        root,
        workspace_dir(root).resolve(),
        engine_dir(root).resolve(),
    ]
    # De-dupe while preserving order
    seen: set[str] = set()
    out: list[Path] = []
    for r in roots:
        key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def safe_resolve_path(
    root: Path,
    value: Optional[str],
    *,
    must_exist: bool = False,
    allow_missing: bool = True,
    label: str = "path",
) -> Optional[str]:
    """Resolve a user path and reject traversal outside allowed roots.

    Allows repo root, trader workspace, and the vendored engine tree
    (including symlink-resolved fixture paths used in tests).
    """
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    # Reject null bytes / obvious injection fragments in path strings
    if "\x00" in raw:
        raise ToolAPIError("invalid_path", f"{label} contains NUL", status_code=400)

    p = Path(raw)
    if not p.is_absolute():
        p = (root / p)
    try:
        resolved = p.resolve()
    except (OSError, RuntimeError) as exc:
        raise ToolAPIError(
            "invalid_path",
            f"{label} could not be resolved: {exc}",
            status_code=400,
        ) from exc

    if not any(_is_under(resolved, allowed) for allowed in allowed_data_roots(root)):
        raise ToolAPIError(
            "path_not_allowed",
            f"{label} escapes allowed workspace/engine roots: {resolved}",
            status_code=400,
            details={"path": str(resolved)},
        )

    if must_exist and not resolved.exists():
        raise ToolAPIError(
            "path_not_found",
            f"{label} not found: {resolved}",
            status_code=404,
            details={"path": str(resolved)},
        )
    if not allow_missing and not resolved.exists():
        raise ToolAPIError(
            "path_not_found",
            f"{label} not found: {resolved}",
            status_code=404,
        )
    return str(resolved)


def safe_workspace_write_path(
    root: Path,
    value: Optional[str],
    *,
    default_rel: str,
    label: str = "out",
) -> str:
    """Restrict writable output paths to trader/ only.

    ``default_rel`` is relative to the trader workspace (e.g. ``plan.json``)
    or a repo-relative ``trader/...`` path.
    """
    ws = workspace_dir(root).resolve()
    if not value:
        if default_rel.startswith("trader/") or default_rel.startswith("trader\\"):
            target = (root / default_rel).resolve()
        else:
            target = (ws / default_rel).resolve()
    else:
        p = Path(value)
        if not p.is_absolute():
            p = root / p
        target = p.resolve()
    if not _is_under(target, ws):
        raise ToolAPIError(
            "path_not_allowed",
            f"{label} must stay under trader/ workspace",
            status_code=400,
            details={"path": str(target)},
        )
    return str(target)


def assert_engine_script(tool: str, root: Optional[Path] = None) -> Path:
    """Ensure ToolRunner only ever executes a known script under engine/."""
    root = (root or repo_root()).resolve()
    if tool not in TOOL_SCRIPTS:
        raise ToolAPIError(
            "unknown_tool",
            f"tool {tool!r} is not in the allowlist",
            status_code=400,
        )
    script = tool_script(tool, root)
    eng = engine_dir(root).resolve()
    if not _is_under(script, eng):
        raise ToolAPIError(
            "tool_path_violation",
            f"script for {tool} is outside the vendored engine",
            status_code=500,
            details={"script": str(script)},
        )
    return script


def assert_paper_only(root: Optional[Path] = None) -> None:
    """Enforce paper workspace. Phase 5.2 may enable paper HTTP *reads*.

    Live endpoints and order submission are blocked separately
    (broker config + allow_broker_submit=False).
    """
    from .settings import get_settings
    from .workspace import ensure_workspace, read_config

    settings = get_settings()
    if not settings.paper_only:
        raise ToolAPIError(
            "paper_required",
            "paper_only setting is required",
            status_code=403,
        )
    if settings.allow_broker_submit:
        raise ToolAPIError(
            "broker_submit_forbidden",
            "allow_broker_submit must remain false until Phase 5.3",
            status_code=403,
        )
    status = ensure_workspace(root, force_paper=True, create_config=True)
    if status.paper is not True:
        raise ToolAPIError(
            "paper_required",
            "trader/config.json must have paper=true",
            status_code=403,
        )
    cfg = read_config(root)
    if cfg.get("paper") is not True:
        raise ToolAPIError(
            "paper_required",
            "refusing non-paper workspace config",
            status_code=403,
        )


def sanitize_public_payload(obj):
    """Deep-redact secrets before returning API JSON."""
    return redact_mapping(obj)


def sanitize_error_details(details: dict) -> dict:
    return redact_mapping(details) if details else {}


def sanitize_message(message: str) -> str:
    return redact_text(message) or message
