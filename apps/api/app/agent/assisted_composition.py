"""Optional model-assisted explanation composition (Phase 7.4J/N).

Disabled by default. Trusted backend execution + ResearchMemory remain authoritative.
When enabled (server-side flag only), a model may rewrite readability from a redacted
evidence digest; a structural verifier accepts or rejects the draft before the
existing AnswerVerifier runs.

Phase 7.4N — assisted-composition permission is distinct from general hosted planning.
When assisted composition is enabled, unpaid/unarmed turns must not fall through to
paid general planning; one-call authorization is consumed atomically before dispatch.

Never invents tool calls, numbers, headlines, eligibility, or brokerage mutations.
Never log or return the arm secret value.
"""

from __future__ import annotations

import hmac
import os
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Optional

# Header name for ops arm secret (never log the value).
ASSISTED_ARM_SECRET_HEADER = "X-TraderOS-Assisted-Arm-Secret"

# Serializes arm consume so concurrent duplicate requests share one paid slot.
_AUTH_LOCK = threading.Lock()


def _env_truthy(name: str) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def assisted_composition_enabled() -> bool:
    """Process-level master switch (default false)."""
    return _env_truthy("TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION")


def session_arm_allowed() -> bool:
    """Ops flag: allow server-authorized per-session arming via API body fields.

    Default false. Chat message text alone can never arm paid composition.
    Requires ENABLE_ASSISTED_COMPOSITION as well (checked by arm helpers).
    """
    return _env_truthy("TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM")


def assisted_arm_secret_configured() -> bool:
    """True when a non-empty arm secret is set in process env (value never returned)."""
    return bool((os.environ.get("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET") or "").strip())


def verify_assisted_arm_secret(provided: Optional[str]) -> bool:
    """Constant-time compare against process secret. Fail closed if unset."""
    expected = (os.environ.get("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET") or "").strip()
    if not expected:
        return False
    return hmac.compare_digest(expected, (provided or "").strip())


def hosted_planning_allowed() -> bool:
    """Whether general hosted plan()/Responses planning may run.

    Distinct from assisted-composition authorization.
    Default: when ENABLE_ASSISTED_COMPOSITION is on (restricted test / ops window),
    general paid planning is denied unless TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING
    is explicitly true. Monetary budget alone is not a substitute.
    """
    if _env_truthy("TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING"):
        return True
    if assisted_composition_enabled():
        return False
    return True


def assisted_activation_status() -> dict[str, Any]:
    """Observable activation settings (no secrets)."""
    return {
        "assisted_composition_enabled": assisted_composition_enabled(),
        "session_arm_allowed": session_arm_allowed(),
        "assisted_arm_secret_configured": assisted_arm_secret_configured(),
        "hosted_planning_allowed": hosted_planning_allowed(),
        "note": (
            "Paid composition requires process ENABLE_ASSISTED_COMPOSITION=true, "
            "ALLOW_SESSION_ARM=true, a configured ASSISTED_ARM_SECRET presented via "
            f"{ASSISTED_ARM_SECRET_HEADER}, hosted OpenAI, and an eligible "
            "explanation request_kind. Chat text alone cannot enable paid composition. "
            "Assisted enablement blocks general hosted planning unless "
            "ALLOW_HOSTED_PLANNING=true (Phase 7.4N)."
        ),
    }


def session_composition_armed(sess: Any) -> bool:
    return bool(getattr(sess, "assisted_composition_armed", False)) and int(
        getattr(sess, "assisted_composition_remaining", 0) or 0
    ) > 0


def may_attempt_assisted_composition(sess: Any) -> bool:
    """True only when process flag AND session window are both active."""
    return assisted_composition_enabled() and session_composition_armed(sess)


def arm_assisted_composition_window(
    sess: Any,
    *,
    max_calls: int = 1,
    arm_secret: Optional[str] = None,
) -> tuple[bool, str]:
    """Server-authorized arm. Returns (ok, reason). Never triggered by prompt text.

    Requires ENABLE_ASSISTED + ALLOW_SESSION_ARM + matching ASSISTED_ARM_SECRET.
    Body flag alone is insufficient (Phase 7.4M).
    Rejects replay after this session already consumed a paid authorization (7.4N).
    """
    if not assisted_composition_enabled():
        return False, "assisted_composition_disabled"
    if not session_arm_allowed():
        return False, "session_arm_not_allowed"
    if not assisted_arm_secret_configured():
        return False, "assisted_arm_secret_not_configured"
    if not verify_assisted_arm_secret(arm_secret):
        return False, "assisted_arm_secret_invalid"
    with _AUTH_LOCK:
        if session_composition_armed(sess):
            return False, "assisted_arm_already_active"
        if int(getattr(sess, "assisted_composition_attempts", 0) or 0) > 0:
            return False, "assisted_arm_already_consumed"
        n = max(1, min(int(max_calls or 1), 3))  # hard cap 3 attempts per arm
        sess.assisted_composition_armed = True
        sess.assisted_composition_remaining = n
        return True, f"armed_remaining_{n}"


def disarm_assisted_composition_window(sess: Any) -> None:
    with _AUTH_LOCK:
        sess.assisted_composition_armed = False
        sess.assisted_composition_remaining = 0


def consume_assisted_composition_attempt(sess: Any) -> None:
    """Decrement window after a composition attempt (success, reject, or timeout)."""
    remaining = int(getattr(sess, "assisted_composition_remaining", 0) or 0)
    remaining = max(0, remaining - 1)
    sess.assisted_composition_remaining = remaining
    if remaining <= 0:
        sess.assisted_composition_armed = False


def try_consume_assisted_composition_authorization(sess: Any) -> tuple[bool, str]:
    """Atomically consume one paid composition slot BEFORE dispatching Responses.

    Concurrent callers: at most one succeeds per remaining slot.
    Authorization expires on consume (success, failure, or timeout of the call).
    """
    with _AUTH_LOCK:
        if not assisted_composition_enabled():
            return False, "assisted_composition_disabled"
        if not session_composition_armed(sess):
            return False, "session_not_armed"
        consume_assisted_composition_attempt(sess)
        sess.assisted_composition_attempts = int(
            getattr(sess, "assisted_composition_attempts", 0) or 0
        ) + 1
        return True, "authorization_consumed"


@dataclass
class AssistedCompositionDigest:
    """Bounded structured facts the model may explain — not invent beyond."""

    request_kind: Optional[str] = None
    required_symbols: list[str] = field(default_factory=list)
    overall_status: Optional[str] = None
    comparison_status: Optional[str] = None
    data_mode: Optional[str] = None
    rows: list[dict[str, Any]] = field(default_factory=list)
    forbidden_claims: list[str] = field(default_factory=list)
    backend_markdown: str = ""
    note: str = (
        "Explain only these facts. Do not add tickers, headlines, prices, dates, "
        "eligibility, or risk statuses that are not listed."
    )

    def to_jsonable(self) -> dict[str, Any]:
        return {
            "request_kind": self.request_kind,
            "required_symbols": list(self.required_symbols),
            "overall_status": self.overall_status,
            "comparison_status": self.comparison_status,
            "data_mode": self.data_mode,
            "rows": list(self.rows),
            "forbidden_claims": list(self.forbidden_claims),
            "note": self.note,
        }


@dataclass
class AssistedCompositionVerdict:
    accepted: bool
    reasons: list[str] = field(default_factory=list)
    used_model_draft: bool = False


def build_news_compare_digest(
    *,
    accounting: dict[str, Any],
    backend_markdown: str,
    data_mode: Optional[str] = None,
) -> AssistedCompositionDigest:
    rows_out: list[dict[str, Any]] = []
    for r in accounting.get("rows") or []:
        if not isinstance(r, dict):
            continue
        rows_out.append(
            {
                "symbol": r.get("symbol"),
                "evidence_verified": bool(r.get("evidence_verified")),
                "evidence_verification_status": r.get("evidence_verification_status"),
                "tool_execution_status": r.get("tool_execution_status"),
                "as_of": r.get("as_of"),
                "latest_published_at": r.get("latest_published_at"),
                "missing_reason": r.get("missing_reason"),
            }
        )
    return AssistedCompositionDigest(
        request_kind="report_news_compare",
        required_symbols=list(accounting.get("requested_symbols") or []),
        overall_status=str(accounting.get("overall_report_status") or "") or None,
        comparison_status=str(accounting.get("comparison_status") or "") or None,
        data_mode=data_mode,
        rows=rows_out,
        forbidden_claims=[
            "current_entry_eligibility",
            "invented_headlines",
            "broker_mutations",
            "unsupported_numbers",
        ],
        backend_markdown=backend_markdown or "",
    )


_TICKER_RE = re.compile(r"\b([A-Z]{1,5})\b")
_HEADLINE_INVENT_RE = re.compile(
    r"\b("
    r"breaking\s*:|"
    r"according\s+to\s+(reuters|bloomberg|cnbc)|"
    r"headline\s*[:\"']|"
    r"article\s+titled"
    r")\b",
    re.I,
)
_CURRENT_ELIG_RE = re.compile(
    r"\b("
    r"current\s+(entry|trade)\s+(is\s+)?(valid|ready|triggered)|"
    r"live\s+eligibility|"
    r"enter\s+(long|short)\s+now|"
    r"buy\s+now"
    r")\b",
    re.I,
)
_RISK_FLIP_RE = re.compile(
    r"\b("
    r"risk\s+(pass|passed|all\s+clear)|"
    r"risk\s+check\s+(failed|blocked)"
    r")\b",
    re.I,
)


def validate_assisted_explanation(
    draft: str,
    digest: AssistedCompositionDigest,
    *,
    known_extra_symbols: Optional[list[str]] = None,
) -> AssistedCompositionVerdict:
    """Structural acceptance gate — not prompt-only.

    Rejects omitted required symbols, substituted tickers, invented headlines,
    current-eligibility claims, and unsupported risk flips.
    """
    text = draft or ""
    reasons: list[str] = []
    if not text.strip():
        return AssistedCompositionVerdict(accepted=False, reasons=["empty_model_draft"])

    required = [str(s).upper() for s in digest.required_symbols if s]
    upper = text.upper()
    for sym in required:
        # Require the ticker token to appear (table or prose)
        if not re.search(rf"\b{re.escape(sym)}\b", upper):
            reasons.append(f"omitted_required_symbol:{sym}")

    # Detect substituted / invented tickers that look like symbols in the draft
    # but are neither required nor listed in digest rows.
    allowed = set(required)
    for r in digest.rows:
        if isinstance(r, dict) and r.get("symbol"):
            allowed.add(str(r["symbol"]).upper())
    for s in known_extra_symbols or []:
        allowed.add(str(s).upper())
    # Common English false positives
    stop = {
        "I",
        "A",
        "AN",
        "THE",
        "AND",
        "OR",
        "FOR",
        "TO",
        "OF",
        "IN",
        "ON",
        "IS",
        "ARE",
        "WAS",
        "BE",
        "NOT",
        "NO",
        "YES",
        "OK",
        "ALL",
        "BOTH",
        "ONLY",
        "FROM",
        "WITH",
        "THIS",
        "THAT",
        "THESE",
        "THOSE",
        "NEWS",
        "SEC",
        "PASS",
        "RISK",
        "TOOL",
        "STATUS",
        "PARTIAL",
        "COMPLETED",
        "UNAVAILABLE",
        "VERIFIED",
        "EVIDENCE",
        "REPORT",
        "SOURCE",
        "MISSING",
        "TIMEOUT",
        "NOTES",
        "ITEMS",
        "LATEST",
        "AS",
        "OF",
        "N",
        "NA",
    }
    # Prefer marking strangers only when they look like bold/table tickers
    # that are known equities outside the digest — already gated below.
    mentioned = {
        m.group(1)
        for m in _TICKER_RE.finditer(upper)
        if m.group(1) not in stop and len(m.group(1)) >= 2
    }
    # Only flag tickers that are plausible symbols (2–5 letters) and not allowed,
    # and appear in a comparison-like context with multiple unknown names.
    strangers = sorted(s for s in mentioned if s not in allowed and s not in stop)
    # Conservative: if draft introduces a 2–5 letter token that matches a known
    # equity-like pattern AND is not in allowed AND appears as "**TICKER**" or table cell.
    for s in strangers:
        if re.search(rf"(\*\*{re.escape(s)}\*\*|\|\s*{re.escape(s)}\s*\|)", upper):
            reasons.append(f"substituted_or_extra_symbol:{s}")

    if _HEADLINE_INVENT_RE.search(text):
        reasons.append("invented_headline_language")
    if _CURRENT_ELIG_RE.search(text):
        reasons.append("invented_current_eligibility")
    # Risk flips only when digest has no risk rows — news compares should not claim risk PASS
    if digest.request_kind == "report_news_compare" and _RISK_FLIP_RE.search(text):
        reasons.append("invented_or_altered_risk_status")

    # Date rewrite: if digest has as_of values, reject clearly different ISO dates in prose
    known_dates = {
        str(r.get("as_of") or "")[:10]
        for r in digest.rows
        if isinstance(r, dict) and r.get("as_of")
    }
    known_dates |= {
        str(r.get("latest_published_at") or "")[:10]
        for r in digest.rows
        if isinstance(r, dict) and r.get("latest_published_at")
    }
    known_dates.discard("")
    if known_dates:
        for m in re.finditer(r"\b(20\d{2}-\d{2}-\d{2})\b", text):
            d = m.group(1)
            if d not in known_dates and d not in text:  # pragma: no cover - tautology guard
                pass
            if d not in known_dates:
                # Allow dates that appear only as substrings of longer digest stamps
                if not any(d in kd or kd in d for kd in known_dates):
                    reasons.append(f"unsupported_or_changed_date:{d}")

    if reasons:
        return AssistedCompositionVerdict(
            accepted=False, reasons=reasons, used_model_draft=False
        )
    return AssistedCompositionVerdict(accepted=True, reasons=[], used_model_draft=True)


def apply_assisted_composition(
    *,
    backend_markdown: str,
    model_draft: Optional[str],
    digest: AssistedCompositionDigest,
    enabled: Optional[bool] = None,
) -> tuple[str, AssistedCompositionVerdict]:
    """Return (final_markdown, verdict). Always falls back to backend on reject/disable."""
    if enabled is None:
        enabled = assisted_composition_enabled()
    if not enabled:
        return backend_markdown, AssistedCompositionVerdict(
            accepted=False,
            reasons=["assisted_composition_disabled"],
            used_model_draft=False,
        )
    if not model_draft:
        return backend_markdown, AssistedCompositionVerdict(
            accepted=False,
            reasons=["no_model_draft"],
            used_model_draft=False,
        )
    verdict = validate_assisted_explanation(model_draft, digest)
    if not verdict.accepted:
        return backend_markdown, verdict
    return model_draft.strip(), verdict
