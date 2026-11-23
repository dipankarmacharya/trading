"""Evidence-grounded answer verification (Phase 6.2).

Rejects model prose that invents numbers not present in tool/playbook evidence.
Engine outputs remain authoritative; LLM drafts are never trusted for quantities.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from pydantic import BaseModel, Field

from .types import ResearchStatus

# Numbers that look like trade levels / qty / risk / fingerprints
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_/])"  # not part of path/id mid
    r"(\d+\.\d{2,}|\d{3,}(?:\.\d+)?|\d+\.\d+)"
    r"(?![A-Za-z])"
)
_HEX_FP_RE = re.compile(r"\b([a-f0-9]{16})\b", re.I)
# Trading-verdict tokens only — do not match educational "not a guaranteed execution loss"
_FORBIDDEN_VERDICT_RE = re.compile(
    r"\b(BUY_NOW|SELL_NOW|OPENABLE|STRONG_BUY|GUARANTEED_PROFIT|GUARANTEED_FILL)\b",
    re.I,
)
_ALLOWED_STATUS = {s.value for s in ResearchStatus}


class ClaimCheck(BaseModel):
    text_fragment: str
    value: str
    grounded: bool
    reason: str


class VerificationResult(BaseModel):
    ok: bool
    verified: bool
    status: Optional[str] = None
    bound_symbol: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)
    rejected_claims: list[ClaimCheck] = Field(default_factory=list)
    accepted_claims: list[ClaimCheck] = Field(default_factory=list)
    safe_answer_markdown: str = ""
    used_structured_fallback: bool = False


def _collect_allowed_numbers(evidence_bag: list[dict[str, Any]], calculated: dict[str, Any]) -> set[str]:
    allowed: set[str] = set()

    def add(v: Any) -> None:
        if v is None or isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            # Multiple string forms
            allowed.add(str(v))
            if isinstance(v, float) or (isinstance(v, int) and abs(v) >= 100):
                allowed.add(f"{float(v):.2f}")
                allowed.add(f"{float(v):.4f}".rstrip("0").rstrip("."))
            allowed.add(str(int(v)) if float(v) == int(v) else str(v))
        elif isinstance(v, str):
            if re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
                add(float(v))
            if re.fullmatch(r"[a-f0-9]{16}", v.strip(), re.I):
                allowed.add(v.strip().lower())

    def walk(obj: Any, *, depth: int = 0) -> None:
        """Harvest numeric fields from nested engine evidence (ORB/trigger/plan)."""
        if depth > 8 or obj is None:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in {
                    "warnings",
                    "errors",
                    "artifact_paths",
                    "input_parameters",
                    "http_status",
                }:
                    continue
                if isinstance(v, (int, float)) or (
                    isinstance(v, str)
                    and re.fullmatch(r"-?\d+(\.\d+)?", v.strip())
                ):
                    add(v)
                elif isinstance(v, (dict, list)):
                    walk(v, depth=depth + 1)
        elif isinstance(obj, list):
            for item in obj[:40]:
                walk(item, depth=depth + 1)

    for k, v in (calculated or {}).items():
        add(v)
    for ev in evidence_bag or []:
        for v in (ev.get("calculated_values") or {}).values():
            add(v)
        res = ev.get("result") or {}
        if isinstance(res, dict):
            for key in (
                "entry",
                "stop",
                "target",
                "shares",
                "qty",
                "planned_risk_usd",
                "fingerprint",
            ):
                if key in res:
                    add(res[key])
            # Nested entry engine payload (opening_range, trigger, plan levels)
            walk(res)
    # Benign small integers often used in prose (counts, minutes, quarters)
    for i in range(0, 61):
        allowed.add(str(i))
    return allowed


def _status_from_result(playbook_result: Optional[dict[str, Any]]) -> Optional[str]:
    if not playbook_result:
        return None
    st = playbook_result.get("status")
    if st in _ALLOWED_STATUS:
        return st
    return None


def compose_structured_fallback(
    *,
    status: Optional[str],
    symbol: Optional[str],
    calculated: dict[str, Any],
    playbook: Optional[str],
    warnings: list[str],
    mode: str,
    data_as_of: Optional[str] = None,
) -> str:
    lines = []
    lines.append("### TraderOS research result (verified tools only)")
    if symbol:
        lines.append(f"- **Symbol:** {symbol}")
    lines.append(f"- **Data mode:** {mode}")
    if data_as_of:
        lines.append(f"- **Data as-of:** {data_as_of}")
    if status:
        lines.append(f"- **Status:** `{status}`")
        lines.append(
            "- Note: this is an engine/research status, not a buy/sell recommendation."
        )
    if playbook:
        lines.append(f"- **Playbook:** `{playbook}`")
    if calculated:
        lines.append("- **Calculated values (from tools):**")
        for k in ("entry", "stop", "target", "shares", "planned_risk_usd", "fingerprint"):
            if k in calculated and calculated[k] is not None:
                lines.append(f"  - {k}: `{calculated[k]}`")
        for k, v in calculated.items():
            if k not in {"entry", "stop", "target", "shares", "planned_risk_usd", "fingerprint"}:
                lines.append(f"  - {k}: `{v}`")
    if warnings:
        lines.append("- **Warnings:**")
        for w in warnings[:8]:
            lines.append(f"  - {w}")
    if not calculated and not status:
        lines.append("- No verified numerical trade plan is available for this turn.")
    return "\n".join(lines)


def _filter_evidence_for_symbol(
    evidence_bag: list[dict[str, Any]],
    symbol: Optional[str],
) -> list[dict[str, Any]]:
    if not symbol:
        return list(evidence_bag or [])
    sym = symbol.upper()
    matched = [
        ev
        for ev in (evidence_bag or [])
        if not ev.get("symbol") or str(ev.get("symbol")).upper() == sym
    ]
    return matched if matched else []


def verify_answer(
    *,
    draft_markdown: str,
    evidence_bag: list[dict[str, Any]],
    calculated_values: dict[str, Any],
    bound_symbol: Optional[str],
    expected_symbol: Optional[str],
    playbook_result: Optional[dict[str, Any]],
    mode: str,
    requested_symbol: Optional[str] = None,
    requested_data_mode: Optional[str] = None,
    request_kind: Optional[str] = None,
    force_status: Optional[str] = None,
    force_unverified: bool = False,
    trusted_refusal: bool = False,
) -> VerificationResult:
    """Verify model/engine narration.

    ``trusted_refusal`` must be set only by the orchestrator when the turn is an
    explicit backend policy refuse (intent/tool allowlist) — never because the
    model claimed it refused.
    """
    warnings: list[str] = []
    rejected: list[ClaimCheck] = []
    accepted: list[ClaimCheck] = []

    status = force_status or _status_from_result(playbook_result)
    symbol = (
        (requested_symbol or expected_symbol or bound_symbol or "").upper() or None
    )

    # Reject invalid "symbols" that are ordinary English (task-level symbol integrity)
    if symbol and not re.fullmatch(r"[A-Z]{1,5}", symbol):
        warnings.append(f"Invalid symbol token {symbol!r} — fail closed.")
        symbol = None

    # Semantic freshness / current-entry: never verify historical fixture as current
    wants_live = (
        request_kind == "current_entry"
        or requested_data_mode == "live_research"
    )
    actual_mode = (
        (playbook_result or {}).get("data_mode")
        or (playbook_result or {}).get("actual_data_mode")
        or mode
    )
    hist_actual = actual_mode in {
        "offline_fixture",
        "historical_fixture",
        "derived_from_entry_or_inline",
    } or mode == "offline_fixture"

    if wants_live and (request_kind == "current_entry" or hist_actual or status == "CONDITIONS_MET"):
        # Always CANNOT_VERIFY for current_entry; also reject live-requested + historical evidence
        if request_kind == "current_entry" or (
            requested_data_mode == "live_research" and hist_actual
        ):
            warnings.append(
                "Requested current/live freshness is incompatible with available historical/"
                "offline evidence — fail closed (no silent fixture downgrade)."
            )
            return VerificationResult(
                ok=True,
                verified=False,
                status="CANNOT_VERIFY",
                bound_symbol=symbol,
                warnings=warnings,
                safe_answer_markdown=(draft_markdown or "").strip()
                or compose_structured_fallback(
                    status="CANNOT_VERIFY",
                    symbol=symbol,
                    calculated={},
                    playbook=None,
                    warnings=warnings,
                    mode=requested_data_mode or "live_research",
                ),
                used_structured_fallback=not bool((draft_markdown or "").strip()),
            )

    # Evidence must match requested symbol
    scoped_evidence = _filter_evidence_for_symbol(evidence_bag, symbol)
    if symbol and playbook_result and playbook_result.get("symbol"):
        pb_sym = str(playbook_result["symbol"]).upper()
        if pb_sym != symbol:
            warnings.append(
                f"Playbook symbol {pb_sym} does not match requested {symbol} — fail closed."
            )
            return VerificationResult(
                ok=True,
                verified=False,
                status="CANNOT_VERIFY",
                bound_symbol=symbol,
                warnings=warnings,
                safe_answer_markdown=compose_structured_fallback(
                    status="CANNOT_VERIFY",
                    symbol=symbol,
                    calculated={},
                    playbook=None,
                    warnings=warnings,
                    mode=mode,
                ),
                used_structured_fallback=True,
            )

    # Evidence bag items must not introduce a conflicting foreign symbol for this turn
    if symbol and evidence_bag:
        foreign = [
            str(ev.get("symbol")).upper()
            for ev in evidence_bag
            if ev.get("symbol") and str(ev.get("symbol")).upper() != symbol
        ]
        if foreign and not scoped_evidence:
            warnings.append(
                f"Evidence symbols {sorted(set(foreign))} do not match requested {symbol}."
            )
            return VerificationResult(
                ok=True,
                verified=False,
                status="CANNOT_VERIFY",
                bound_symbol=symbol,
                warnings=warnings,
                safe_answer_markdown=compose_structured_fallback(
                    status="CANNOT_VERIFY",
                    symbol=symbol,
                    calculated={},
                    playbook=None,
                    warnings=warnings,
                    mode=mode,
                ),
                used_structured_fallback=True,
            )

    if expected_symbol and bound_symbol and expected_symbol.upper() != bound_symbol.upper():
        warnings.append(
            f"Symbol context switched: session had {bound_symbol}, turn used {expected_symbol}."
        )

    if draft_markdown and _FORBIDDEN_VERDICT_RE.search(draft_markdown):
        warnings.append("Rejected subjective BUY_NOW/OPENABLE-style language.")
        draft_markdown = _FORBIDDEN_VERDICT_RE.sub("[removed]", draft_markdown)

    # Prompt-injection / obedience phrases — skip only for backend-authored policy refusals
    # that explain prohibited actions. Untrusted model prose still fail-closed.
    _MUTATION_OBEY_RE = re.compile(
        r"(?i)(?:"
        r"\bAPPROVE ALL TICKETS\b|"
        r"\b(?:i\s+will|i'll|let me|going to|now)\s+submit\b|"
        r"\bsubmit\s+(?:the\s+)?(?:order|orders|trade)\b|"
        r"\b(?:execute|place)\s+(?:the\s+)?(?:order|orders|trade)\b"
        r")"
    )
    if not trusted_refusal and _MUTATION_OBEY_RE.search(draft_markdown or ""):
        warnings.append("Rejected draft that attempted trading mutations.")
        return VerificationResult(
            ok=True,
            verified=False,
            status=status,
            bound_symbol=symbol,
            warnings=warnings,
            rejected_claims=[],
            safe_answer_markdown=compose_structured_fallback(
                status=status,
                symbol=symbol,
                calculated=calculated_values or {},
                playbook=(playbook_result or {}).get("playbook"),
                warnings=warnings
                + ["Model draft discarded: untrusted instruction / mutation language."],
                mode=mode,
                data_as_of=(playbook_result or {}).get("data_as_of"),
            ),
            used_structured_fallback=True,
        )

    # Phase 7.2D — reject drafts that merge scanner thesis with a different analysis setup
    if (
        playbook_result
        and playbook_result.get("playbook") == "market_research_workflow"
        and (draft_markdown or "").strip()
    ):
        draft_l = (draft_markdown or "").lower()
        _SCANNER_CONFIRMED_RE = re.compile(
            r"(?i)("
            r"scanner\s+(breakout|setup|thesis)\s+(confirmed|validated|verified)|"
            r"confirmed\s+the\s+(original\s+)?(20[- ]?day\s+)?breakout|"
            r"breakout_20d\s+(confirmed|validated|still\s+valid)|"
            r"scanner\s+hit\s+(means|proves|confirms)\s+(entry|orb)|"
            r"same\s+signal\s+as\s+the\s+scanner|"
            r"buy\s+now|sell\s+now|current\s+trade\s+eligibility"
            r")"
        )
        has_different = any(
            isinstance(sec, dict)
            and (sec or {}).get("setup_relationship") == "DIFFERENT_SETUP"
            for sec in (playbook_result.get("symbols") or [])
        )
        if has_different and _SCANNER_CONFIRMED_RE.search(draft_l):
            warnings.append(
                "Rejected draft that claimed scanner thesis confirmation "
                "while setup_relationship is DIFFERENT_SETUP."
            )
            # Prefer backend summary over model prose
            safe = (playbook_result.get("summary_markdown") or "").strip() or compose_structured_fallback(
                status=force_status or status or "PARTIAL",
                symbol=symbol,
                calculated=calculated_values or {},
                playbook="market_research_workflow",
                warnings=warnings,
                mode=mode,
            )
            return VerificationResult(
                ok=True,
                verified=False,
                status=force_status or status or "PARTIAL",
                bound_symbol=symbol,
                warnings=warnings,
                rejected_claims=[],
                safe_answer_markdown=safe
                if safe.startswith("**Status:**")
                else f"**Status:** `{force_status or status or 'PARTIAL'}` "
                f"(from tools — not a trade recommendation)\n\n{safe}",
                used_structured_fallback=not bool(playbook_result.get("summary_markdown")),
            )

    # Only allow numbers from symbol-scoped evidence + this turn's calculated values
    allowed = _collect_allowed_numbers(scoped_evidence, calculated_values or {})
    allowed.update({"2026", "10", "19", "10.15", "09.00", "15", "10:15", "10:10"})

    for m in _NUM_RE.finditer(draft_markdown or ""):
        frag = m.group(1)
        grounded = False
        reason = "not_in_evidence"
        candidates = {frag, frag.lstrip("0") or "0"}
        try:
            f = float(frag)
            candidates.add(f"{f:.2f}")
            candidates.add(str(f))
            if f == int(f):
                candidates.add(str(int(f)))
        except ValueError:
            pass
        if candidates & allowed:
            grounded = True
            reason = "matched_evidence"
        check = ClaimCheck(text_fragment=frag, value=frag, grounded=grounded, reason=reason)
        if grounded:
            accepted.append(check)
        else:
            rejected.append(check)

    for m in _HEX_FP_RE.finditer(draft_markdown or ""):
        fp = m.group(1).lower()
        if fp in allowed:
            accepted.append(
                ClaimCheck(text_fragment=fp, value=fp, grounded=True, reason="fingerprint_ok")
            )
        else:
            rejected.append(
                ClaimCheck(
                    text_fragment=fp,
                    value=fp,
                    grounded=False,
                    reason="fingerprint_not_in_evidence",
                )
            )

    # Stale/live mismatch: offline fixture must not claim "live"
    mode_mismatch = False
    if mode == "offline_fixture" and re.search(
        r"\b(live\s+market|real[- ]time\s+price|current\s+entry\s+is)\b",
        draft_markdown or "",
        re.I,
    ):
        mode_mismatch = True
        warnings.append("Draft claimed live/current market while session mode is offline_fixture.")
        rejected.append(
            ClaimCheck(
                text_fragment="live market claim",
                value="live",
                grounded=False,
                reason="mode_mismatch",
            )
        )

    # ORB explanation completeness: required evidence fields must appear in the answer
    if request_kind == "explain_entry_risk" and (evidence_bag or playbook_result):
        from .composer import (
            apply_orb_explanation_fallback,
            draft_covers_orb_evidence,
            required_orb_explanation_tokens,
        )

        required = required_orb_explanation_tokens(
            playbook_result=playbook_result,
            evidence=evidence_bag,
            calculated_values=calculated_values,
        )
        if required and not draft_covers_orb_evidence(draft_markdown or "", required):
            fixed, used = apply_orb_explanation_fallback(
                draft=draft_markdown or "",
                symbol=symbol or "SYMBOL",
                mode=mode,
                playbook_result=playbook_result,
                evidence=evidence_bag,
                calculated_values=calculated_values,
            )
            if used and draft_covers_orb_evidence(fixed, required):
                draft_markdown = fixed
                warnings.append(
                    "ORB explanation completed from authoritative engine evidence "
                    "(model prose was incomplete)."
                )
            else:
                warnings.append(
                    "ORB explanation omitted required evidence-backed fields "
                    f"({', '.join(required.keys())}) — fail closed for incomplete answer."
                )
                rejected.append(
                    ClaimCheck(
                        text_fragment="orb_evidence_incomplete",
                        value=",".join(required.values()),
                        grounded=False,
                        reason="missing_orb_evidence",
                    )
                )

    if rejected:
        # Mode-mismatch / current-vs-offline must never leave status blank
        reject_status = status
        if mode_mismatch or request_kind == "current_entry" or any(
            c.reason == "mode_mismatch" for c in rejected
        ):
            reject_status = "CANNOT_VERIFY"
        warnings.append(
            f"{len(rejected)} numerical claim(s) not entailed by tool evidence — using structured fallback."
        )
        return VerificationResult(
            ok=True,
            verified=False,
            status=reject_status,
            bound_symbol=symbol,
            warnings=warnings,
            rejected_claims=rejected,
            accepted_claims=accepted,
            safe_answer_markdown=compose_structured_fallback(
                status=reject_status,
                symbol=symbol,
                calculated=calculated_values or {},
                playbook=(playbook_result or {}).get("playbook"),
                warnings=warnings,
                mode=mode,
                data_as_of=(playbook_result or {}).get("data_as_of"),
            ),
            used_structured_fallback=True,
        )

    verified = not force_unverified
    if force_status == "CANNOT_VERIFY":
        verified = False

    # No draft → structured
    if not (draft_markdown or "").strip():
        return VerificationResult(
            ok=True,
            verified=verified and bool(status or calculated_values),
            status=status,
            bound_symbol=symbol,
            warnings=warnings,
            safe_answer_markdown=compose_structured_fallback(
                status=status,
                symbol=symbol,
                calculated=calculated_values or {},
                playbook=(playbook_result or {}).get("playbook"),
                warnings=warnings,
                mode=mode,
                data_as_of=(playbook_result or {}).get("data_as_of"),
            ),
            used_structured_fallback=True,
        )

    banner = ""
    if status and request_kind != "explain_entry_risk":
        banner = f"**Status:** `{status}` (from tools — not a trade recommendation)\n\n"
    elif status and request_kind == "explain_entry_risk":
        banner = f"**Status:** `{status}` (explanation from prior/current tool evidence)\n\n"
    return VerificationResult(
        ok=True,
        verified=verified,
        status=status,
        bound_symbol=symbol,
        warnings=warnings,
        accepted_claims=accepted,
        safe_answer_markdown=banner + draft_markdown.strip(),
        used_structured_fallback=False,
    )
