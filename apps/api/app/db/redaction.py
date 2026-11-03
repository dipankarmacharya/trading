"""Redact secrets from strings and structures before persistence.

Never store API keys, tokens, credentials, or sensitive env values.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

_REDACTED = "[REDACTED]"

# Key names (case-insensitive) that must never be persisted as values.
_SECRET_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "token",
        "secret",
        "password",
        "passwd",
        "authorization",
        "auth",
        "bearer",
        "alpaca_key",
        "alpaca_secret",
        "alpaca_api_key",
        "alpaca_api_secret",
        "broker_key",
        "broker_secret",
        "private_key",
        "client_secret",
        "session_key",
        "user_agent",
        "useragent",
        "sec_user_agent",
        "secuseragent",
    }
)

_SECRET_ENV_PREFIXES = (
    "ALPACA_",
    "BROKER_",
    "AWS_",
    "OPENAI_",
    "ANTHROPIC_",
    "SEC_USER_AGENT",
)

# Patterns in free text / argv blobs
_PATTERNS = [
    re.compile(
        r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|\btoken\b|secret|password|passwd|authorization|bearer)\s*[=:]\s*\S+"
    ),
    re.compile(r"(?i)bearer\s+[a-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)(sk|pk|rk)-[a-z0-9]{8,}"),
    re.compile(r"(?i)alpaca[_-]?(api[_-]?)?(key|secret)\s*[=:]\s*\S+"),
]


def redact_text(value: str | None) -> str | None:
    if value is None:
        return None
    out = value
    for pat in _PATTERNS:
        out = pat.sub(_REDACTED, out)
    # Scrub common env-style KEY=value lines for secret prefixes
    lines = []
    for line in out.splitlines():
        stripped = line.strip()
        upper = stripped.upper()
        if "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            key_u = key.upper()
            if key_u == "SEC_USER_AGENT" or any(
                key_u.startswith(p) for p in _SECRET_ENV_PREFIXES
            ):
                lines.append(f"{key}={_REDACTED}")
                continue
        lines.append(line)
    return "\n".join(lines)


def _is_secret_key(key: str) -> bool:
    norm = re.sub(r"[^a-z0-9]", "", key.lower())
    if norm in _SECRET_KEYS:
        return True
    if any(norm.startswith(p.lower().replace("_", "")) for p in ("alpaca", "broker")) and (
        "key" in norm or "secret" in norm or "token" in norm
    ):
        return True
    return False


def redact_mapping(obj: Any) -> Any:
    """Deep-copy-like redaction for JSON-serializable structures."""
    if isinstance(obj, Mapping):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            key = str(k)
            if _is_secret_key(key):
                out[key] = _REDACTED
            else:
                out[key] = redact_mapping(v)
        return out
    if isinstance(obj, list):
        return [redact_mapping(x) for x in obj]
    if isinstance(obj, tuple):
        return [redact_mapping(x) for x in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def redact_argv(argv: list[str]) -> list[str]:
    """Redact argv tokens that look like KEY=value secrets or follow secret flags."""
    secret_flags = {
        "--api-key",
        "--token",
        "--secret",
        "--password",
        "--authorization",
        "--user-agent",
    }
    out: list[str] = []
    skip_next = False
    for i, arg in enumerate(argv):
        if skip_next:
            out.append(_REDACTED)
            skip_next = False
            continue
        low = arg.lower()
        if low in secret_flags:
            out.append(arg)
            skip_next = True
            continue
        if "=" in arg and _is_secret_key(arg.split("=", 1)[0].lstrip("-")):
            k = arg.split("=", 1)[0]
            out.append(f"{k}={_REDACTED}")
            continue
        out.append(redact_text(arg) or arg)
    return out
