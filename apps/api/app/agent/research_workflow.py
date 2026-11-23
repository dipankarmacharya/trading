"""Trusted market_research_workflow — scan → select ≤3 unique → isolated analyze.

Backend-controlled; the LLM may select this playbook or summarize its report,
but must not invent tool results. Scanner thesis and analysis thesis are
recorded separately (Phase 7.2D).
"""

from __future__ import annotations

from typing import Any, Optional

from .permissions import AgentPermissionError
from .playbooks import (
    DAILY_FIXTURE,
    playbook_market_scan,
    playbook_stock_analysis,
)
from .research_isolation import (
    isolated_research_root,
    resolve_offline_chart_for_symbol,
)
from .types import ResearchStatus

DEFAULT_MAX_CANDIDATES = 3
HARD_MAX_CANDIDATES = 3  # user text cannot exceed this

# Trusted setup-relationship classifications (backend only — never model-inferred)
SETUP_SAME = "SAME_SETUP"
SETUP_DIFFERENT = "DIFFERENT_SETUP"
SETUP_CANNOT_VERIFY = "CANNOT_VERIFY"

# Tool-chain labels — do NOT imply scanner thesis confirmation
STATUS_ANALYSIS_TOOLS_COMPLETED = "ANALYSIS_TOOLS_COMPLETED"
STATUS_SCANNER_THESIS_UNCONFIRMED = "SCANNER_THESIS_UNCONFIRMED"


def _clamp_max_candidates(raw: Any) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = DEFAULT_MAX_CANDIDATES
    if n < 1:
        n = 1
    return min(n, HARD_MAX_CANDIDATES)


def _normalize_ticker(raw: Any) -> Optional[str]:
    """Case-insensitive ticker normalization (project convention: upper A–Z)."""
    sym = str(raw or "").strip().upper()
    if not sym or not sym.isalpha() or len(sym) > 5:
        return None
    return sym


def _hit_symbol(hit: Any) -> Optional[str]:
    if not isinstance(hit, dict):
        return None
    return _normalize_ticker(hit.get("symbol"))


def _setups_from_hit(hit: Optional[dict[str, Any]]) -> list[str]:
    if not isinstance(hit, dict):
        return []
    setups = hit.get("setups")
    if isinstance(setups, list):
        return [str(s) for s in setups if s is not None and str(s).strip()]
    if hit.get("setup"):
        return [str(hit.get("setup"))]
    return []


def _primary_scanner_setup(hits: list[dict[str, Any]]) -> Optional[str]:
    for h in hits:
        setups = _setups_from_hit(h)
        if setups:
            return setups[0]
    return None


def _normalize_setup_token(raw: Optional[str]) -> str:
    s = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    return s


def classify_setup_relationship(
    *,
    scanner_setups: list[str],
    analysis_setup: Optional[str],
    scanner_session_date: Optional[str],
    analysis_session_date: Optional[str],
) -> dict[str, Any]:
    """Trusted classification — SAME_SETUP only with matching setup tokens + session date."""
    analysis = _normalize_setup_token(analysis_setup)
    if not analysis or not scanner_setups:
        return {
            "setup_relationship": SETUP_CANNOT_VERIFY,
            "reason": "missing_scanner_or_analysis_setup",
        }
    scan_norms = {_normalize_setup_token(s) for s in scanner_setups}
    # Map common aliases: orb / opening_range_breakout
    aliases = {
        "orb": {"orb", "opening_range", "opening_range_breakout", "orb_long"},
    }
    analysis_family = {analysis}
    for canon, group in aliases.items():
        if analysis in group:
            analysis_family |= group | {canon}

    overlap = scan_norms & analysis_family
    if not overlap:
        return {
            "setup_relationship": SETUP_DIFFERENT,
            "reason": "scanner_and_analysis_setup_tokens_differ",
            "scanner_setups": list(scanner_setups),
            "analysis_setup": analysis_setup,
        }

    # Same family tokens still need session agreement for SAME_SETUP
    scan_day = (scanner_session_date or "").strip()[:10]
    anal_day = (analysis_session_date or "").strip()[:10]
    if not scan_day or not anal_day:
        return {
            "setup_relationship": SETUP_CANNOT_VERIFY,
            "reason": "missing_session_date_for_same_setup_claim",
        }
    if scan_day != anal_day:
        return {
            "setup_relationship": SETUP_DIFFERENT,
            "reason": "same_setup_family_but_different_session_dates",
            "scanner_session_date": scanner_session_date,
            "analysis_session_date": analysis_session_date,
        }
    return {
        "setup_relationship": SETUP_SAME,
        "reason": "matching_setup_family_and_session_date",
        "matched_tokens": sorted(overlap),
    }


def select_candidates(
    hits: list[Any],
    *,
    scan_mode: str,
    max_candidates: int,
    user_symbols: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Deterministic selection — unique tickers, first-seen order, no AI scores."""
    max_n = _clamp_max_candidates(max_candidates)
    raw_hits = list(hits or [])
    dropped_ineligible: list[dict[str, Any]] = []
    for h in raw_hits:
        if _hit_symbol(h):
            continue
        raw_sym = None
        if isinstance(h, dict):
            raw_sym = h.get("symbol")
        dropped_ineligible.append(
            {
                "symbol": raw_sym,
                "reason": "unsupported_ticker_format_for_agent_selection",
                "detail": (
                    "Scanner returned this hit, but the agent selection layer only "
                    "accepts plain A–Z tickers (length ≤ 5). Not altered in the "
                    "scanner output — excluded from eligible unique counts only."
                ),
            }
        )
    hit_list = [h for h in raw_hits if _hit_symbol(h)]
    total_hits = len(hit_list)
    raw_hit_count = len(raw_hits)

    # Group hits by symbol preserving first-seen order of symbols in hit stream
    by_sym: dict[str, list[dict[str, Any]]] = {}
    symbol_order: list[str] = []
    for h in hit_list:
        sym = _hit_symbol(h)
        if not sym:
            continue
        if sym not in by_sym:
            by_sym[sym] = []
            symbol_order.append(sym)
        by_sym[sym].append(h)

    duplicate_hit_count = total_hits - len(symbol_order)
    not_selected: list[dict[str, Any]] = []

    def _pack(sym: str, reason: str, *, in_scan: bool) -> dict[str, Any]:
        hits_for = list(by_sym.get(sym) or [])
        return {
            "symbol": sym,
            "reason": reason,
            "in_scan_hits": in_scan,
            "scan_hit": hits_for[0] if hits_for else None,  # primary / first-seen
            "scan_hits": hits_for,  # all setup records retained
            "scanner_setups": [
                s for h in hits_for for s in _setups_from_hit(h)
            ],
            "hit_count_for_symbol": len(hits_for),
        }

    if user_symbols:
        wanted: list[str] = []
        seen: set[str] = set()
        for s in user_symbols:
            sym = _normalize_ticker(s)
            if not sym or sym in seen:
                continue
            seen.add(sym)
            wanted.append(sym)
        rule = "user_specified_unique_symbols_order_capped"
        selected = []
        for sym in wanted[:max_n]:
            selected.append(_pack(sym, "user_requested", in_scan=sym in by_sym))
        for sym in wanted[max_n:]:
            not_selected.append({"symbol": sym, "reason": "over_max_candidates_cap"})
        for sym in symbol_order:
            if sym not in seen:
                not_selected.append(
                    {
                        "symbol": sym,
                        "reason": "not_in_user_symbol_list",
                        "scan_hits": by_sym.get(sym),
                    }
                )
        return {
            "rule": rule,
            "max_symbols": max_n,
            "selected": selected,
            "not_selected": not_selected[:50],
            "raw_scanner_hits": raw_hit_count,
            "total_matches": total_hits,
            "eligible_setup_hits": total_hits,
            "unique_eligible_symbols": len(symbol_order),
            "duplicate_hit_count": duplicate_hit_count,
            "dropped_ineligible_hits": dropped_ineligible,
            "selected_unique_symbols": [x["symbol"] for x in selected],
        }

    # Order unique symbols: daily = first-seen in hit list; orb = best pct_over per symbol then sort
    if scan_mode == "orb":

        def _best_pct(sym: str) -> float:
            best = -1e9
            for h in by_sym.get(sym) or []:
                try:
                    pct = float(
                        h.get("pct_over") if h.get("pct_over") is not None else -1e9
                    )
                except (TypeError, ValueError):
                    pct = -1e9
                if pct > best:
                    best = pct
            return best

        ordered_syms = sorted(symbol_order, key=lambda s: (-_best_pct(s), s))
        rule = "orb_unique_symbols_by_pct_over_desc_then_symbol"
    else:
        ordered_syms = list(symbol_order)
        rule = "scanner_unique_symbol_order_preserved_capped"

    selected = []
    for sym in ordered_syms[:max_n]:
        selected.append(_pack(sym, rule, in_scan=True))
    for sym in ordered_syms[max_n:]:
        not_selected.append(
            {
                "symbol": sym,
                "reason": "over_max_candidates_cap",
                "scan_hits": by_sym.get(sym),
                "hit_count_for_symbol": len(by_sym.get(sym) or []),
            }
        )
    # Note duplicate collapse for transparency
    if duplicate_hit_count:
        not_selected.insert(
            0,
            {
                "symbol": None,
                "reason": "duplicate_ticker_hits_collapsed",
                "duplicate_hit_count": duplicate_hit_count,
                "detail": (
                    f"{duplicate_hit_count} extra hit(s) shared a ticker with an "
                    "earlier hit; retained as scan_hits on the selected symbol, "
                    "not as separate candidates."
                ),
            },
        )

    return {
        "rule": rule,
        "max_symbols": max_n,
        "selected": selected,
        "not_selected": not_selected[:50],
        "raw_scanner_hits": raw_hit_count,
        "total_matches": total_hits,
        "eligible_setup_hits": total_hits,
        "unique_eligible_symbols": len(symbol_order),
        "duplicate_hit_count": duplicate_hit_count,
        "dropped_ineligible_hits": dropped_ineligible,
        "selected_unique_symbols": [x["symbol"] for x in selected],
    }


def _step(
    name: str,
    status: str,
    *,
    tool: Optional[str] = None,
    detail: Optional[str] = None,
    evidence_ids: Optional[list[str]] = None,
    outputs: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,  # COMPLETED | SKIPPED | CANNOT_VERIFY | FAILED
        "tool_registry_id": tool,
        "detail": detail,
        "evidence_ids": list(evidence_ids or []),
        "outputs": dict(outputs or {}),
    }


def _session_day_from_clock(now: Optional[str]) -> Optional[str]:
    if not now:
        return None
    text = str(now).strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return text or None


def _attach_thesis_fields(
    section: dict[str, Any],
    *,
    scan_hits: list[dict[str, Any]],
    scan_meta: dict[str, Any],
    analysis_setup: str,
    analysis_session_date: Optional[str],
    analysis_timeframe: str,
    analysis_source: str,
) -> None:
    scanner_setups = [s for h in scan_hits for s in _setups_from_hit(h)]
    # Prefer close_date from first hit; fall back to scan meta as-of
    scanner_session = None
    for h in scan_hits:
        scanner_session = h.get("close_date") or h.get("date") or h.get("session_date")
        if scanner_session:
            break
    if not scanner_session:
        scanner_session = scan_meta.get("data_as_of")

    scanner_setup = _primary_scanner_setup(scan_hits)
    rel = classify_setup_relationship(
        scanner_setups=scanner_setups or ([scanner_setup] if scanner_setup else []),
        analysis_setup=analysis_setup,
        scanner_session_date=str(scanner_session) if scanner_session else None,
        analysis_session_date=analysis_session_date,
    )

    section["scanner_setup"] = scanner_setup
    section["scanner_setups"] = scanner_setups
    section["scanner_session_date"] = scanner_session
    section["scanner_timeframe"] = scan_meta.get("timeframe") or (
        "daily" if scan_meta.get("mode") == "daily" else scan_meta.get("mode")
    )
    section["scanner_source"] = scan_meta.get("source")
    section["analysis_setup"] = analysis_setup
    section["analysis_session_date"] = analysis_session_date
    section["analysis_timeframe"] = analysis_timeframe
    section["analysis_source"] = analysis_source
    section["setup_relationship"] = rel["setup_relationship"]
    section["setup_relationship_detail"] = rel
    section["scanner_thesis_confirmed"] = False  # never true unless SAME_SETUP path sets it
    if rel["setup_relationship"] == SETUP_SAME:
        # Still require explicit later confirmation only when analysis tools
        # evaluated that same setup — set by caller after tool success.
        section["scanner_thesis_confirmed"] = False  # tools confirm analysis setup only
    section["thesis_plain_english"] = None  # filled after analysis status known


def plain_missing_reason(code: Optional[str]) -> str:
    """Beginner-facing explanation for missing_prerequisites codes."""
    raw = str(code or "").strip()
    mapping = {
        "live_or_unspecified_mode_no_auto_fixture": (
            "No compatible recent analysis chart was available for a deeper check"
        ),
        "entry_not_triggered": "The entry trigger never fired on the analysis chart",
        "offline_fixture_stock_analysis without explicit offline path "
        "is only wired for TSLA classroom reel": (
            "Classroom analysis charts are only auto-wired for the TSLA demo reel"
        ),
    }
    if raw in mapping:
        return mapping[raw]
    if not raw:
        return "Additional evidence was not available"
    # Keep unknown codes readable without dumping them as the only explanation.
    return f"Additional evidence was not available ({raw})"


def plain_analysis_status(status: Optional[str]) -> str:
    s = str(status or "").upper()
    return {
        "SKIPPED": "Additional analysis not run",
        "PARTIAL": "Deeper analysis only partly finished",
        "COMPLETED": "Deeper analysis tools finished",
        "CONDITIONS_MET": "Deeper analysis tools finished",
        "FAILED": "Deeper analysis failed",
        "CANNOT_VERIFY": "Could not verify deeper analysis",
    }.get(s, s or "Analysis status unknown")


def plain_setup_relationship(rel: Optional[str]) -> str:
    r = str(rel or "")
    return {
        SETUP_SAME: "Scanner pattern and later analysis matched",
        SETUP_DIFFERENT: "A different trading pattern was analyzed afterward",
        SETUP_CANNOT_VERIFY: "Could not link scanner pattern to a completed analysis",
    }.get(r, r or "Setup link unknown")


def _thesis_plain_english(section: dict[str, Any]) -> str:
    sym = section.get("symbol") or "Symbol"
    scan_setup = section.get("scanner_setup") or "an unspecified scanner setup"
    scan_date = section.get("scanner_session_date") or "an unknown scanner session"
    anal_setup = section.get("analysis_setup") or "a downstream analysis setup"
    anal_date = section.get("analysis_session_date") or "an unknown analysis session"
    rel = section.get("setup_relationship") or SETUP_CANNOT_VERIFY
    status = str(section.get("analysis_status") or "").upper()

    # SKIPPED / never executed — never imply ORB or other tools ran.
    if status in {"SKIPPED", "NOT_STARTED"}:
        missing = section.get("missing_prerequisites") or []
        why = plain_missing_reason(missing[0] if missing else None)
        return (
            f"{sym} matched the scanner for a **{scan_setup}** pattern "
            f"(recorded `{scan_date}`). {why}, so **no** entry, exit, sizing, or "
            f"risk tools were run. The original scanner pattern has **not** been "
            f"independently confirmed."
        )

    if rel == SETUP_DIFFERENT:
        return (
            f"{sym} was selected because the scanner found a **{scan_setup}** setup "
            f"(session `{scan_date}`). Available data allowed a **separate** "
            f"**{anal_setup}** evaluation (session `{anal_date}`). "
            f"That downstream tool result does **not**, by itself, confirm the "
            f"original scanner **{scan_setup}** setup."
        )
    if rel == SETUP_SAME:
        return (
            f"{sym} was selected for scanner setup **{scan_setup}** "
            f"(session `{scan_date}`). Downstream analysis also used **{anal_setup}** "
            f"on the same session date. Tool completion still does **not** mean "
            f"current trade eligibility."
        )
    return (
        f"{sym}: scanner setup and analysis setup relationship is "
        f"**{SETUP_CANNOT_VERIFY}** — do not treat tool results as confirmation "
        f"of the scanner thesis."
    )


def _analyze_symbol_isolated(
    *,
    symbol: str,
    scan_hit: Optional[dict[str, Any]],
    scan_hits: Optional[list[dict[str, Any]]],
    selection_reason: str,
    params: dict[str, Any],
    scan_meta: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run stock_analysis inside an isolated TRADEROS_ROOT for this symbol only."""
    data_mode = params.get("data_mode")
    # Never invent a classroom analysis clock for live / unspecified modes.
    if "now" in params and params.get("now"):
        now = params.get("now")
    elif data_mode == "offline_fixture":
        now = "2026-10-19 10:15"
    else:
        now = None
    include_tm = bool(params.get("include_timemachine"))
    analysis_setup = str(params.get("setup") or "orb")
    scan_meta = dict(scan_meta or {})
    hits = list(scan_hits or ([] if not scan_hit else [scan_hit]))
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    missing: list[str] = []

    section: dict[str, Any] = {
        "symbol": symbol,
        "selection_reason": selection_reason,
        "scanner": {
            "hit": hits[0] if hits else scan_hit,
            "hits": hits,
            "setups": [s for h in hits for s in _setups_from_hit(h)]
            or (
                (scan_hit or {}).get("setups") if isinstance(scan_hit, dict) else None
            ),
            "price": (hits[0] if hits else scan_hit or {}).get("price")
            if isinstance((hits[0] if hits else scan_hit), dict)
            else None,
            "close_date": (hits[0] if hits else scan_hit or {}).get("close_date")
            if isinstance((hits[0] if hits else scan_hit), dict)
            else None,
        },
        "steps": steps,
        "analysis_status": "CANNOT_VERIFY",
        "tool_chain_status": "NOT_STARTED",
        "entry": None,
        "exit": None,
        "sizing": None,
        "risk": None,
        "timemachine": None,
        "missing_prerequisites": missing,
        "warnings": warnings,
        "verification_status": "CANNOT_VERIFY",
        "freshness_class": "historical_fixture"
        if data_mode == "offline_fixture"
        else "unknown",
        "data_as_of": now,
        "calculated_values": {},
        "evidence": [],
        "tools_executed": [],
        "scanner_thesis_confirmed": False,
    }
    _attach_thesis_fields(
        section,
        scan_hits=hits,
        scan_meta=scan_meta,
        analysis_setup=analysis_setup,
        analysis_session_date=_session_day_from_clock(str(now) if now else None),
        analysis_timeframe="5m",
        analysis_source="pending",
    )

    with isolated_research_root(label=f"sym-{symbol.lower()}") as root:
        from ..paths import workspace_dir

        trader = workspace_dir(root)
        offline, offline_reason = resolve_offline_chart_for_symbol(
            symbol,
            isolated_trader=trader,
            data_mode=data_mode,
            explicit_offline=params.get("offline"),
        )
        if not offline:
            steps.append(
                _step(
                    "data_compatibility",
                    "SKIPPED",
                    detail=f"No compatible offline intraday path ({offline_reason}).",
                )
            )
            missing.append(offline_reason)
            section["analysis_status"] = "SKIPPED"
            section["tool_chain_status"] = "SKIPPED"
            section["verification_status"] = "CANNOT_VERIFY"
            # Clear phantom analysis provenance — tools did not run.
            section["analysis_setup"] = None
            section["analysis_session_date"] = None
            section["analysis_timeframe"] = None
            section["analysis_source"] = offline_reason
            section["setup_relationship"] = SETUP_CANNOT_VERIFY
            section["setup_relationship_detail"] = {
                "setup_relationship": SETUP_CANNOT_VERIFY,
                "reason": "analysis_tools_not_executed",
            }
            section["data_as_of"] = None
            warnings.append(
                f"{symbol}: skipped analysis — {offline_reason}. "
                "Did not substitute another symbol's fixture."
            )
            section["thesis_plain_english"] = _thesis_plain_english(section)
            return section

        section["analysis_source"] = offline_reason
        steps.append(
            _step(
                "data_compatibility",
                "COMPLETED",
                detail=f"offline={offline_reason}",
                outputs={"offline_path_kind": offline_reason},
            )
        )

        try:
            analysis_args: dict[str, Any] = {
                "symbol": symbol,
                "offline": offline,
                "data_mode": data_mode,
                "setup": analysis_setup,
                "include_chart": False,
                "include_timemachine_run": include_tm,
                "verify_tsla_fixture": symbol == "TSLA",
            }
            if now:
                analysis_args["now"] = now
            analysis = playbook_stock_analysis(analysis_args)
        except AgentPermissionError as exc:
            steps.append(
                _step(
                    "stock_analysis",
                    "CANNOT_VERIFY" if exc.code == "cannot_verify" else "FAILED",
                    detail=exc.message,
                )
            )
            missing.append(exc.message)
            section["analysis_status"] = steps[-1]["status"]
            section["tool_chain_status"] = steps[-1]["status"]
            section["thesis_plain_english"] = _thesis_plain_english(section)
            return section
        except Exception as exc:  # noqa: BLE001
            steps.append(_step("stock_analysis", "FAILED", detail=str(exc)[:400]))
            section["analysis_status"] = "FAILED"
            section["tool_chain_status"] = "FAILED"
            warnings.append(str(exc)[:400])
            section["thesis_plain_english"] = _thesis_plain_english(section)
            return section

        ev = list(analysis.get("evidence") or [])
        section["evidence"] = ev
        ev_by_tool: dict[str, list[Any]] = {}
        for item in ev:
            tid = item.get("tool_registry_id")
            if tid:
                ev_by_tool.setdefault(tid, []).append(item.get("evidence_id"))

        def _ids(tool: str) -> list[str]:
            return [i for i in ev_by_tool.get(tool, []) if i]

        entry_status = analysis.get("entry_status")
        calc = dict(analysis.get("calculated_values") or {})
        section["calculated_values"] = calc
        section["entry"] = {
            "status": entry_status,
            "trigger_time": calc.get("trigger_time"),
            "trigger_price": calc.get("trigger_price"),
            "or_high": calc.get("or_high"),
            "or_low": calc.get("or_low"),
        }
        pb_status = analysis.get("status")

        if ev_by_tool.get("entry_check"):
            steps.append(
                _step(
                    "entry_check",
                    "COMPLETED" if entry_status else "FAILED",
                    tool="entry_check",
                    evidence_ids=_ids("entry_check"),
                    outputs={"entry_status": entry_status},
                    detail=f"entry_status={entry_status}",
                )
            )

        if entry_status != "triggered":
            for name, tool in (
                ("exit_plan", "exit_plan"),
                ("budget_size", "budget_size"),
                ("risk_check", "risk_check"),
            ):
                steps.append(
                    _step(
                        name,
                        "SKIPPED",
                        tool=tool,
                        detail="Entry not triggered — plan/size/risk not manufactured.",
                    )
                )
            if include_tm:
                steps.append(
                    _step(
                        "timemachine_run",
                        "SKIPPED",
                        tool="timemachine_run",
                        detail="Requires triggered plan prerequisites.",
                    )
                )
            section["analysis_status"] = "PARTIAL"
            section["tool_chain_status"] = "PARTIAL"
            section["verification_status"] = pb_status or "CONDITIONS_NOT_MET"
            section["missing_prerequisites"].append("entry_not_triggered")
            if section.get("setup_relationship") == SETUP_DIFFERENT:
                warnings.append(
                    f"{symbol}: {analysis_setup.upper()} tool path did not complete "
                    f"with a trigger — scanner thesis still unconfirmed."
                )
            section["thesis_plain_english"] = _thesis_plain_english(section)
            return section

        for name, tool, _payload_key in (
            ("exit_plan", "exit_plan", "plan"),
            ("budget_size", "budget_size", "sizing"),
            ("risk_check", "risk_check", "risk"),
        ):
            if ev_by_tool.get(tool):
                steps.append(
                    _step(
                        name,
                        "COMPLETED",
                        tool=tool,
                        evidence_ids=_ids(tool),
                        outputs={
                            "plan": analysis.get("plan") if tool == "exit_plan" else None,
                            "sizing": analysis.get("sizing") if tool == "budget_size" else None,
                            "risk_all_pass": calc.get("risk_all_pass")
                            if tool == "risk_check"
                            else None,
                            "fingerprint": calc.get("fingerprint")
                            if tool == "risk_check"
                            else None,
                        },
                    )
                )
            else:
                steps.append(
                    _step(
                        name,
                        "SKIPPED"
                        if pb_status == ResearchStatus.CONDITIONS_NOT_MET.value
                        else "FAILED",
                        tool=tool,
                        detail="Tool evidence missing from playbook result.",
                    )
                )

        section["exit"] = analysis.get("plan")
        section["sizing"] = analysis.get("sizing")
        section["risk"] = {
            "risk_all_pass": calc.get("risk_all_pass"),
            "fingerprint": calc.get("fingerprint"),
            "status": pb_status,
        }

        if include_tm:
            if ev_by_tool.get("timemachine_run"):
                steps.append(
                    _step(
                        "timemachine_run",
                        "COMPLETED",
                        tool="timemachine_run",
                        evidence_ids=_ids("timemachine_run"),
                    )
                )
                section["timemachine"] = {"status": "COMPLETED"}
            else:
                steps.append(
                    _step(
                        "timemachine_run",
                        "SKIPPED",
                        tool="timemachine_run",
                        detail="Time Machine not present in evidence (failed or not run).",
                    )
                )
                section["timemachine"] = {"status": "SKIPPED"}

        tools_ok = pb_status in {
            ResearchStatus.CONDITIONS_MET.value,
            ResearchStatus.RISK_BLOCKED.value,
            ResearchStatus.CONDITIONS_NOT_MET.value,
        }
        section["analysis_status"] = "COMPLETED" if tools_ok else (pb_status or "CANNOT_VERIFY")
        section["tool_chain_status"] = (
            "COMPLETED"
            if pb_status == ResearchStatus.CONDITIONS_MET.value
            else "PARTIAL"
            if tools_ok
            else (pb_status or "CANNOT_VERIFY")
        )

        # Honest labels: tool completion ≠ scanner thesis confirmation
        rel = section.get("setup_relationship")
        if pb_status == ResearchStatus.CONDITIONS_MET.value:
            section["verification_status"] = STATUS_ANALYSIS_TOOLS_COMPLETED
            if rel == SETUP_DIFFERENT:
                section["verification_status"] = STATUS_ANALYSIS_TOOLS_COMPLETED
                warnings.append(
                    f"{symbol}: {analysis_setup.upper()} tool analysis completed. "
                    f"This does **not** confirm scanner setup "
                    f"`{section.get('scanner_setup')}`."
                )
                section["completion_label"] = (
                    f"{analysis_setup.upper()} tool analysis completed"
                )
            elif rel == SETUP_SAME:
                section["completion_label"] = (
                    f"{analysis_setup.upper()} tool analysis completed "
                    "(same setup family/session — still not trade authorization)"
                )
            else:
                section["completion_label"] = (
                    f"{analysis_setup.upper()} tool analysis completed "
                    f"({STATUS_SCANNER_THESIS_UNCONFIRMED})"
                )
            section["scanner_thesis_confirmed"] = False
        elif pb_status == ResearchStatus.RISK_BLOCKED.value:
            section["verification_status"] = "PARTIAL"
            section["completion_label"] = (
                f"{analysis_setup.upper()} tools ran; risk blocked — research only"
            )
            warnings.append(f"{symbol}: risk did not pass (RISK_BLOCKED) — research only.")
            section["scanner_thesis_confirmed"] = False
        else:
            section["verification_status"] = pb_status or "PARTIAL"
            section["completion_label"] = f"{analysis_setup.upper()} tools incomplete"
            section["scanner_thesis_confirmed"] = False

        for w in analysis.get("warnings") or []:
            warnings.append(str(w))
        for e in analysis.get("errors") or []:
            warnings.append(str(e))

        section["tools_executed"] = [
            {"tool_registry_id": t, "evidence_ids": ids} for t, ids in ev_by_tool.items()
        ]
        section["thesis_plain_english"] = _thesis_plain_english(section)
        return section


def wants_beginner_explanation(message: Optional[str]) -> bool:
    """True when the user asked for a new-to-trading / plain-English explanation."""
    import re

    text = str(message or "").lower()
    if not text.strip():
        return False
    patterns = (
        r"new\s+to\s+trading",
        r"like\s+i['’]?m\s+new",
        r"explain\s+like\s+i",
        r"explain\s+like\s+a\s+beginner",
        r"like\s+a\s+beginner",
        r"for\s+a\s+beginner",
        r"as\s+a\s+beginner",
        r"beginner[- ]friendly",
        r"simple\s+terms",
        r"explain\s+.{0,40}\bsimply\b",
        r"\bsimply\b",
        r"plain\s+english",
        r"eli5",
    )
    return any(re.search(p, text) for p in patterns)


def _enumish(raw: Any) -> str:
    if raw is None:
        return ""
    if hasattr(raw, "value"):
        raw = raw.value
    return str(raw).strip().lower()


def _freshness_class_from_scan(scan: dict[str, Any]) -> str:
    """Extract trusted freshness_class from scan meta or nested evidence."""
    direct = _enumish(scan.get("freshness_class"))
    if direct:
        return direct
    for ev in scan.get("evidence") or []:
        if not isinstance(ev, dict):
            continue
        fc = _enumish(ev.get("freshness_class"))
        st = _enumish(ev.get("source_type"))
        if fc:
            return fc
        if "delay" in st or "yahoo" in st:
            return "delayed"
        if "fixture" in st or "offline" in st or "historical" in st:
            return "historical_fixture"
    return ""


def data_freshness_label(report: dict[str, Any]) -> str:
    """Trusted provenance label for UX (never upgrades historical/delayed → current)."""
    mode = str(report.get("data_mode") or "")
    scan = report.get("scan") or {}
    source = str(scan.get("source") or "").lower()
    if mode == "offline_fixture" or "fixture" in source:
        return "HISTORICAL"
    freshness = _freshness_class_from_scan(scan) or str(
        report.get("freshness_class") or ""
    ).lower()
    if "historic" in freshness or "fixture" in freshness or "offline" in freshness:
        return "HISTORICAL"
    if "delay" in freshness:
        return "DELAYED"
    if mode == "live_research":
        # Yahoo / delayed online scans must not be labeled CURRENT merely because
        # an as-of timestamp exists. Only explicit current/realtime freshness qualifies.
        if freshness in {"current", "realtime", "real_time", "live"}:
            return "CURRENT"
        # Operational live_research path with unknown/partial provenance → DELAYED.
        return "DELAYED"
    return "HISTORICAL"


def _selection_is_unranked(sel: dict[str, Any]) -> bool:
    rule = str(sel.get("rule") or "").lower()
    return any(
        token in rule
        for token in ("scan_order", "scanner_order", "first", "order", "cap")
    ) or "rank" not in rule


def report_count_snapshot(report: dict[str, Any]) -> dict[str, Any]:
    """Canonical counts shared by chat narrative and structured UI."""
    scan = report.get("scan") or {}
    sel = report.get("selection") or {}
    counts = report.get("counts") or {}
    raw = int(
        counts.get("raw_scanner_hits")
        if counts.get("raw_scanner_hits") is not None
        else scan.get("raw_hit_count")
        if scan.get("raw_hit_count") is not None
        else scan.get("hit_count")
        if scan.get("hit_count") is not None
        else sel.get("raw_scanner_hits")
        if sel.get("raw_scanner_hits") is not None
        else 0
    )
    eligible = int(
        counts.get("eligible_setup_hits")
        if counts.get("eligible_setup_hits") is not None
        else counts.get("total_matches")
        if counts.get("total_matches") is not None
        else sel.get("eligible_setup_hits")
        if sel.get("eligible_setup_hits") is not None
        else sel.get("total_matches")
        if sel.get("total_matches") is not None
        else raw
    )
    unique = int(
        counts.get("unique_eligible_symbols")
        if counts.get("unique_eligible_symbols") is not None
        else sel.get("unique_eligible_symbols")
        if sel.get("unique_eligible_symbols") is not None
        else 0
    )
    dup = int(
        counts.get("duplicate_hit_count")
        if counts.get("duplicate_hit_count") is not None
        else sel.get("duplicate_hit_count")
        if sel.get("duplicate_hit_count") is not None
        else 0
    )
    dropped = list(
        counts.get("dropped_ineligible_hits")
        or sel.get("dropped_ineligible_hits")
        or scan.get("dropped_ineligible_hits")
        or []
    )
    selected_n = int(
        counts.get("selected")
        if counts.get("selected") is not None
        else len(sel.get("selected") or report.get("symbols") or [])
    )
    return {
        "raw_scanner_hits": raw,
        "eligible_setup_hits": eligible,
        "unique_eligible_symbols": unique,
        "duplicate_hit_count": dup,
        "dropped_ineligible_hits": dropped,
        "selected": selected_n,
        "tool_chains_completed": int(counts.get("tool_chains_completed") or 0),
        "scanner_theses_confirmed": int(counts.get("scanner_theses_confirmed") or 0),
        "skipped": int(counts.get("skipped") or 0),
    }


def _symbol_one_liner(sec: dict[str, Any], *, beginner: bool) -> str:
    sym = str(sec.get("symbol") or "?").upper()
    thesis = (sec.get("thesis_plain_english") or "").strip()
    rel = sec.get("setup_relationship") or "CANNOT_VERIFY"
    confirmed = bool(sec.get("scanner_thesis_confirmed"))
    analysis = sec.get("analysis_status") or "n/a"
    risk = sec.get("risk") or {}
    missing = list(sec.get("missing_prerequisites") or [])

    bits: list[str] = [f"**{sym}**"]
    if thesis:
        bits.append(thesis.rstrip("."))
    else:
        bits.append(
            f"scanner setup `{sec.get('scanner_setup') or 'n/a'}` "
            f"on `{sec.get('scanner_session_date') or 'n/a'}`"
        )
    if beginner:
        # Thesis already explains SKIPPED; avoid repeating internal codes.
        if str(analysis).upper() not in {"SKIPPED", "NOT_STARTED"}:
            bits.append(plain_setup_relationship(str(rel)))
            if confirmed:
                bits.append("scanner reason and later analysis matched")
            else:
                bits.append("the original pattern has **not** been independently confirmed")
            bits.append(plain_analysis_status(str(analysis)))
            if risk.get("risk_all_pass") is False:
                bits.append("risk checks did **not** all pass")
            elif risk.get("risk_all_pass") is True:
                bits.append("paper risk checks passed (still not a trade approval)")
            if missing:
                bits.append(plain_missing_reason(missing[0]))
    else:
        bits.append(
            f"relationship `{rel}`; thesis_confirmed=`{confirmed}`; "
            f"analysis `{analysis}`"
        )
    return " — ".join(bits) + "."


def build_concise_summary_markdown(report: dict[str, Any]) -> str:
    """Default chat summary: short, no #### dumps, no fingerprints."""
    scan = report.get("scan") or {}
    sel = report.get("selection") or {}
    symbols = report.get("symbols") or []
    freshness = data_freshness_label(report)
    snap = report_count_snapshot(report)
    selected_n = snap["selected"]
    thesis_confirmed = snap["scanner_theses_confirmed"]

    lines: list[str] = []
    lines.append("### Research summary")
    lines.append("")
    if snap["raw_scanner_hits"] != snap["eligible_setup_hits"] or snap[
        "raw_scanner_hits"
    ] != snap["unique_eligible_symbols"]:
        lines.append(
            f"**Conclusion:** Scanner returned **{snap['raw_scanner_hits']}** raw "
            f"setup hit(s); **{snap['eligible_setup_hits']}** eligible after ticker "
            f"normalization "
            f"(**{snap['unique_eligible_symbols']}** unique symbols"
            + (
                f"; **{snap['duplicate_hit_count']}** duplicate ticker hit(s) collapsed"
                if snap["duplicate_hit_count"]
                else ""
            )
            + (
                f"; **{len(snap['dropped_ineligible_hits'])}** unsupported ticker "
                f"format(s) excluded from selection"
                if snap["dropped_ineligible_hits"]
                else ""
            )
            + f"). Examined **{selected_n}** example candidate(s). "
            f"**{thesis_confirmed}** original scanner setup(s) independently confirmed. "
            "This is research only — not a ranked buy list."
        )
    else:
        lines.append(
            f"**Conclusion:** Found **{snap['eligible_setup_hits']}** scanner matches "
            f"({snap['unique_eligible_symbols']} unique symbols). Examined "
            f"**{selected_n}** example candidate(s). "
            f"**{thesis_confirmed}** original scanner setup(s) independently confirmed. "
            "This is research only — not a ranked buy list."
        )
    lines.append("")
    lines.append(
        f"**Data mode:** `{freshness}` · scanner as-of `{scan.get('data_as_of') or 'n/a'}` · "
        f"analysis clock `{report.get('clock_now') or 'n/a'}` · source `{scan.get('source') or 'n/a'}`."
    )
    if freshness == "HISTORICAL":
        lines.append(
            "These figures come from a **historical / classroom fixture**, "
            "not present-day market prices or trade eligibility."
        )
    lines.append("")
    rule = sel.get("rule") or "n/a"
    if _selection_is_unranked(sel):
        lines.append(
            f"**Selection:** `{rule}` (scan order / cap — **not** a priority ranking). "
            "Treat the names below as examples to investigate."
        )
    else:
        lines.append(f"**Selection:** `{rule}`.")
    lines.append("")
    lines.append("**Candidates:**")
    for sec in symbols:
        if isinstance(sec, dict):
            lines.append(f"- {_symbol_one_liner(sec, beginner=False)}")
    if not symbols:
        lines.append("- No candidates were selected for deeper analysis.")
    lines.append("")
    lines.append(
        f"**Overall workflow status:** `{report.get('overall_status')}` — "
        "research snapshot only; not present-day trading eligibility. "
        "Open Technical details for full tool evidence."
    )
    return "\n".join(lines)


def build_beginner_summary_markdown(report: dict[str, Any]) -> str:
    """Plain-English summary for 'explain like I'm new to trading' requests."""
    scan = report.get("scan") or {}
    sel = report.get("selection") or {}
    symbols = report.get("symbols") or []
    freshness = data_freshness_label(report)
    snap = report_count_snapshot(report)
    selected_n = snap["selected"]
    thesis_confirmed = snap["scanner_theses_confirmed"]
    example_sym = None
    for sec in symbols:
        if isinstance(sec, dict) and sec.get("symbol"):
            example_sym = str(sec.get("symbol")).upper()
            break

    lines: list[str] = []
    lines.append("### Simple research summary")
    lines.append("")
    if snap["raw_scanner_hits"] != snap["unique_eligible_symbols"]:
        lines.append(
            f"**Bottom line:** The scanner returned **{snap['raw_scanner_hits']}** "
            f"chart-pattern hits. After keeping only supported tickers, that is "
            f"**{snap['unique_eligible_symbols']}** unique symbols. I looked more "
            f"closely at **{selected_n}** of them. **{thesis_confirmed}** of those "
            "still match the scanner's original reason after a separate check. "
            "None of this is a recommendation to buy or sell."
        )
    else:
        lines.append(
            f"**Bottom line:** The scanner found **{snap['unique_eligible_symbols']}** "
            f"unique chart-pattern matches. I looked more closely at **{selected_n}** "
            f"of them. **{thesis_confirmed}** of those still match the scanner's "
            "original reason after a separate check. None of this is a recommendation "
            "to buy or sell."
        )
    lines.append("")
    if freshness == "HISTORICAL":
        lines.append(
            f"**What data is this?** Historical classroom data (as-of "
            f"**{scan.get('data_as_of') or report.get('clock_now') or 'n/a'}**). "
            "It is **not** today's prices and does **not** mean present-day "
            "trade eligibility."
        )
    elif freshness == "DELAYED":
        lines.append(
            f"**What data is this?** Delayed / incomplete research path "
            f"(as-of **{scan.get('data_as_of') or 'n/a'}**)."
        )
    else:
        lines.append(
            f"**What data is this?** Current-research path "
            f"(as-of **{scan.get('data_as_of') or 'n/a'}**). Still research-only — "
            "not an order ticket."
        )
    lines.append("")
    lines.append(
        "**Quick terms:** A *scanner hit* means a chart rule matched — like a highlighter, "
        "not a buy button. An *ORB* (opening-range breakout) plan uses the morning's first "
        "price range; finishing that math does **not** prove a different daily scanner setup. "
        "A *stop loss* is the planned exit if the idea is wrong; *planned risk* is about how "
        "much the paper plan would lose if that stop is hit — not permission to trade."
    )
    lines.append("")
    if _selection_is_unranked(sel):
        lines.append(
            "**Why these stocks?** They were next in scanner order (not a score-based ranking). "
            "Think of them as homework examples, not a top picks list."
        )
    else:
        lines.append(f"**Why these stocks?** Selection rule: `{sel.get('rule')}`.")
    lines.append("")
    lines.append("**Each candidate:**")
    for sec in symbols:
        if isinstance(sec, dict):
            lines.append(f"- {_symbol_one_liner(sec, beginner=True)}")
    if not symbols:
        lines.append("- No deeper candidates were available from this scan.")
    lines.append("")
    # Missing evidence rollup
    missing_bits: list[str] = []
    for sec in symbols:
        if not isinstance(sec, dict):
            continue
        sym = str(sec.get("symbol") or "?").upper()
        for m in sec.get("missing_prerequisites") or []:
            missing_bits.append(f"{sym}: {m}")
        status = str(sec.get("analysis_status") or "").upper()
        if status in {"SKIPPED", "NOT_STARTED"}:
            for m in sec.get("missing_prerequisites") or []:
                missing_bits.append(f"{sym}: {plain_missing_reason(m)}")
            missing_bits.append(
                f"{sym}: original scanner pattern has not been independently confirmed"
            )
            continue
        if sec.get("setup_relationship") == SETUP_DIFFERENT:
            missing_bits.append(
                f"{sym}: {plain_setup_relationship(SETUP_DIFFERENT).lower()}"
            )
        if not sec.get("scanner_thesis_confirmed"):
            missing_bits.append(
                f"{sym}: the original pattern has not been independently confirmed"
            )
    # de-dupe while preserving order
    seen: set[str] = set()
    uniq_missing: list[str] = []
    for m in missing_bits:
        if m not in seen:
            seen.add(m)
            uniq_missing.append(m)
    lines.append("**What is still missing or incomplete:**")
    if uniq_missing:
        for m in uniq_missing[:8]:
            lines.append(f"- {m}")
    else:
        lines.append("- No extra missing-prerequisite notes were recorded.")
    lines.append("")
    if example_sym:
        lines.append(
            f"**Next step:** Ask about one of the selected tickers "
            f"(for example: “What’s missing for {example_sym}?”) — or run an "
            "explicit historical classroom scan if you want the offline demo reel. "
            "Do not treat this as trade readiness."
        )
    else:
        lines.append(
            "**Next step:** Ask for another scan, or switch to an explicit historical "
            "classroom scan if you want the offline demo reel. Do not treat this as "
            "trade readiness."
        )
    return "\n".join(lines)


def build_technical_summary_markdown(report: dict[str, Any]) -> str:
    """Full audit-oriented summary (fingerprints, codes) for expandable evidence."""
    lines: list[str] = []
    scan = report.get("scan") or {}
    sel = report.get("selection") or {}
    symbols = report.get("symbols") or []
    lines.append("### Market research summary (technical)")
    lines.append("")
    lines.append(
        f"Scanner mode `{scan.get('mode')}` · as-of `{scan.get('data_as_of') or 'n/a'}` · "
        f"clock `{report.get('clock_now') or 'n/a'}` · status `{scan.get('status')}` · "
        f"hits **{scan.get('hit_count', 0)}** · unique "
        f"**{sel.get('unique_eligible_symbols', 'n/a')}** · duplicates collapsed "
        f"**{sel.get('duplicate_hit_count', 0)}**."
    )
    lines.append(
        f"Selection rule `{sel.get('rule')}` · max {sel.get('max_symbols', HARD_MAX_CANDIDATES)} · "
        f"selected **{len(sel.get('selected') or [])}**."
    )
    lines.append("")
    for sec in symbols:
        sym = sec.get("symbol")
        lines.append(f"**{sym}**")
        if sec.get("thesis_plain_english"):
            lines.append(f"- {sec.get('thesis_plain_english')}")
        lines.append(
            f"- Scanner: setup `{sec.get('scanner_setup')}`, session `{sec.get('scanner_session_date')}`, "
            f"timeframe `{sec.get('scanner_timeframe')}`, source `{sec.get('scanner_source')}`."
        )
        lines.append(
            f"- Analysis: setup `{sec.get('analysis_setup')}`, session `{sec.get('analysis_session_date')}`, "
            f"timeframe `{sec.get('analysis_timeframe')}`, source `{sec.get('analysis_source')}`."
        )
        lines.append(
            f"- Setup relationship: **`{sec.get('setup_relationship')}`** "
            f"(scanner thesis confirmed: `{bool(sec.get('scanner_thesis_confirmed'))}`)."
        )
        if sec.get("completion_label"):
            lines.append(f"- Completion label: {sec.get('completion_label')}.")
        lines.append(
            f"- Selection: {sec.get('selection_reason')}; "
            f"analysis `{sec.get('analysis_status')}`; "
            f"tool chain `{sec.get('tool_chain_status')}`; "
            f"verification `{sec.get('verification_status')}`."
        )
        entry = sec.get("entry") or {}
        if entry.get("status"):
            lines.append(f"- Entry engine status: `{entry.get('status')}`.")
            if entry.get("or_high") is not None:
                lines.append(
                    f"- Opening range: high `{entry.get('or_high')}`, low `{entry.get('or_low')}`."
                )
            if entry.get("trigger_time"):
                lines.append(
                    f"- Trigger time: `{entry.get('trigger_time')}` "
                    f"price `{entry.get('trigger_price')}`."
                )
        calc = sec.get("calculated_values") or {}
        if calc.get("entry") is not None:
            lines.append(
                f"- From tools: entry `{calc.get('entry')}`, stop `{calc.get('stop')}`, "
                f"target `{calc.get('target')}`, shares `{calc.get('shares')}`, "
                f"planned risk USD `{calc.get('planned_risk_usd')}`."
            )
            if calc.get("fingerprint"):
                lines.append(f"- Orders fingerprint: `{calc.get('fingerprint')}`.")
        risk = sec.get("risk") or {}
        if risk.get("risk_all_pass") is False:
            lines.append("- Risk check: **did not pass**.")
        elif risk.get("risk_all_pass") is True:
            lines.append("- Risk rules passed for this paper plan — still not submit approval.")
        for m in sec.get("missing_prerequisites") or []:
            lines.append(f"- Missing / skipped: {m}")
        for w in (sec.get("warnings") or [])[:4]:
            lines.append(f"- Warning: {w}")
        lines.append("")
    lines.append(
        f"**Overall workflow status:** `{report.get('overall_status')}` — "
        "research snapshot only; not current trading eligibility."
    )
    if report.get("data_mode") == "offline_fixture":
        lines.append(
            "Data mode is **historical / classroom fixture** — not present-day "
            "market evidence or trade eligibility."
        )
    return "\n".join(lines)


def build_summary_markdown(report: dict[str, Any], *, beginner: bool = False) -> str:
    """User-facing chat summary (concise or beginner). Technical copy stored separately."""
    if beginner:
        return build_beginner_summary_markdown(report)
    return build_concise_summary_markdown(report)


def apply_summary_voice(report: dict[str, Any], *, message: Optional[str] = None) -> dict[str, Any]:
    """Attach concise/beginner chat summary + technical audit summary on a report."""
    if not isinstance(report, dict) or report.get("playbook") != "market_research_workflow":
        return report
    technical = report.get("summary_markdown_technical")
    if not isinstance(technical, str) or not technical.strip():
        # Prefer regenerating from structured fields; fall back to prior long summary.
        technical = build_technical_summary_markdown(report)
    report["summary_markdown_technical"] = technical
    beginner = wants_beginner_explanation(message)
    report["summary_voice"] = "beginner" if beginner else "concise"
    report["data_freshness_label"] = data_freshness_label(report)
    report["display_counts"] = report_count_snapshot(report)
    report["summary_markdown"] = build_summary_markdown(report, beginner=beginner)
    return report


def playbook_market_research_workflow(params: dict[str, Any]) -> dict[str, Any]:
    """Scan → unique ≤3 → serial isolated stock_analysis → ResearchReport."""
    data_mode = params.get("data_mode")
    mode = str(params.get("mode") or "daily").lower()
    if mode not in {"daily", "orb"}:
        raise AgentPermissionError("invalid_input", "mode must be daily|orb")
    max_candidates = _clamp_max_candidates(params.get("max_candidates"))
    # Live / latest-data runs must not inherit a classroom reel clock.
    if data_mode == "live_research":
        clock = params.get("now")  # only if caller explicitly set a live clock
    else:
        clock = params.get("now") or (
            "2026-10-19 10:15" if data_mode == "offline_fixture" else None
        )
    user_symbols = params.get("symbols")
    if isinstance(user_symbols, str):
        user_symbols = [user_symbols]
    if user_symbols:
        # Dedupe + normalize user list before selection
        cleaned: list[str] = []
        seen_u: set[str] = set()
        for s in user_symbols:
            sym = _normalize_ticker(s)
            if sym and sym not in seen_u:
                seen_u.add(sym)
                cleaned.append(sym)
        user_symbols = cleaned

    scan_now = params.get("scan_now")
    if scan_now is None and data_mode == "offline_fixture":
        scan_now = "2026-10-19 09:00"
    elif scan_now is None and data_mode != "live_research":
        scan_now = clock
    scan_params = {
        "mode": mode,
        "data_mode": data_mode,
        "now": scan_now,
        "min_price": params.get("min_price", 0 if data_mode == "offline_fixture" else None),
        "min_volume": params.get("min_volume", 0 if data_mode == "offline_fixture" else None),
        "limit": params.get("scan_limit"),
        "offline": params.get("scan_offline")
        or (str(DAILY_FIXTURE) if data_mode == "offline_fixture" and mode == "daily" else None),
        "no_write": True,
        "timeout_sec": float(params.get("scan_timeout_sec") or 180),
    }
    scan_params = {k: v for k, v in scan_params.items() if v is not None}

    scan_result = playbook_market_scan(scan_params)
    hits = list(scan_result.get("hits") or [])
    selection = select_candidates(
        hits,
        scan_mode=mode,
        max_candidates=max_candidates,
        user_symbols=user_symbols,
    )

    scan_source = (
        "daily_spark_fixture"
        if data_mode == "offline_fixture" and mode == "daily"
        else "scanner"
    )
    scan_freshness = (
        "historical_fixture"
        if data_mode == "offline_fixture"
        else _freshness_class_from_scan(
            {
                "evidence": scan_result.get("evidence") or [],
                "freshness_class": scan_result.get("freshness_class"),
            }
        )
        or "delayed"
    )
    scan_meta = {
        "mode": mode,
        "data_as_of": scan_result.get("data_as_of"),
        "source": scan_source,
        "timeframe": "daily" if mode == "daily" else "orb_intraday",
        "freshness_class": scan_freshness,
    }

    analysis_setup = str(params.get("setup") or "orb")
    symbol_sections: list[dict[str, Any]] = []
    analyzed_syms: set[str] = set()
    for item in selection.get("selected") or []:
        sym = _normalize_ticker(item.get("symbol"))
        if not sym:
            continue
        if sym in analyzed_syms:
            # Hard invariant: never double-invoke stock_analysis for one symbol
            continue
        analyzed_syms.add(sym)
        scan_hits = item.get("scan_hits")
        if not isinstance(scan_hits, list):
            primary = item.get("scan_hit")
            scan_hits = [primary] if isinstance(primary, dict) else []
        analysis_params: dict[str, Any] = {
            "data_mode": data_mode,
            "include_timemachine": bool(params.get("include_timemachine")),
            "setup": analysis_setup,
            "offline": params.get("offline"),
        }
        if clock:
            analysis_params["now"] = clock
        elif data_mode == "offline_fixture":
            analysis_params["now"] = "2026-10-19 10:15"
        section = _analyze_symbol_isolated(
            symbol=sym,
            scan_hit=scan_hits[0] if scan_hits else None,
            scan_hits=scan_hits,
            selection_reason=str(item.get("reason") or selection.get("rule")),
            params=analysis_params,
            scan_meta=scan_meta,
        )
        symbol_sections.append(section)

    tools_completed = sum(
        1
        for s in symbol_sections
        if s.get("verification_status") == STATUS_ANALYSIS_TOOLS_COMPLETED
        or s.get("tool_chain_status") == "COMPLETED"
    )
    partial = sum(
        1
        for s in symbol_sections
        if s.get("analysis_status") in {"PARTIAL", "COMPLETED"}
        and s.get("verification_status") != STATUS_ANALYSIS_TOOLS_COMPLETED
        and s.get("analysis_status") != "SKIPPED"
    )
    skipped = sum(1 for s in symbol_sections if s.get("analysis_status") == "SKIPPED")
    failed = sum(1 for s in symbol_sections if s.get("analysis_status") == "FAILED")
    different_setups = sum(
        1
        for s in symbol_sections
        if s.get("setup_relationship") == SETUP_DIFFERENT
        and str(s.get("analysis_status") or "").upper()
        not in {"SKIPPED", "NOT_STARTED"}
    )
    thesis_confirmed = sum(
        1 for s in symbol_sections if s.get("scanner_thesis_confirmed")
    )
    raw_hit_count = int(scan_result.get("hit_count") or len(hits) or 0)
    dropped = list(selection.get("dropped_ineligible_hits") or [])
    eligible_hits = int(selection.get("eligible_setup_hits") or selection.get("total_matches") or 0)

    if scan_result.get("status") == ResearchStatus.TOOL_ERROR.value:
        overall = "FAILED"
    elif not hits and not user_symbols:
        overall = "COMPLETED_SCAN_ONLY"
    elif (
        tools_completed
        and not partial
        and not skipped
        and not failed
        and different_setups == 0
        and thesis_confirmed == tools_completed
    ):
        # Only "COMPLETED" when tools done AND no different-setup gap
        overall = "COMPLETED"
    elif symbol_sections:
        overall = "PARTIAL"
    else:
        overall = "COMPLETED_SCAN_ONLY"

    # Never advertise VERIFIED_TOOLS when scanner thesis unconfirmed / different setup
    if overall == "COMPLETED" and tools_completed == len(symbol_sections) and tools_completed > 0:
        report_verification = STATUS_ANALYSIS_TOOLS_COMPLETED
    elif symbol_sections or hits:
        report_verification = "PARTIAL"
    else:
        report_verification = "CANNOT_VERIFY"

    report: dict[str, Any] = {
        "playbook": "market_research_workflow",
        "report_id": f"rr_{scan_result.get('data_as_of') or 'na'}_{mode}",
        "data_mode": data_mode,
        "clock_now": clock,
        "scan": {
            "mode": mode,
            "status": scan_result.get("status"),
            # Preserve raw tool hit_count; UI/narrative use labeled canonical counts.
            "hit_count": raw_hit_count,
            "raw_hit_count": raw_hit_count,
            "eligible_hit_count": eligible_hits,
            "unique_eligible_symbols": selection.get("unique_eligible_symbols"),
            "dropped_ineligible_hits": dropped,
            "data_as_of": scan_result.get("data_as_of"),
            "source": scan_source,
            "timeframe": scan_meta["timeframe"],
            "freshness_class": scan_freshness,
            "partial": scan_result.get("partial"),
            "zero_matches": scan_result.get("zero_matches"),
            "evidence": scan_result.get("evidence"),
            "tool_registry_ids": [
                "scanner_daily" if mode == "daily" else "scanner_orb"
            ],
        },
        "selection": selection,
        "symbols": symbol_sections,
        "counts": {
            "raw_scanner_hits": raw_hit_count,
            "eligible_setup_hits": eligible_hits,
            # total_matches == eligible setup hits (canonical for selection math)
            "total_matches": eligible_hits,
            "unique_eligible_symbols": selection.get("unique_eligible_symbols"),
            "duplicate_hit_count": selection.get("duplicate_hit_count"),
            "dropped_ineligible_hits": dropped,
            "selected": len(selection.get("selected") or []),
            "tool_chains_completed": tools_completed,
            "fully_analyzed": tools_completed,  # backward-compatible alias (tools only)
            "scanner_theses_confirmed": thesis_confirmed,
            "different_setup_count": different_setups,
            "partially_analyzed": partial,
            "skipped": skipped,
            "failed": failed,
        },
        "overall_status": overall,
        "verification_status": report_verification,
        "status": report_verification,
        "warnings": [
            "Scanner hits are not buy signals.",
            "Downstream tool completion does not confirm a different scanner setup.",
            "Risk PASS is not approval to submit orders.",
            "Per-symbol analysis used isolated temporary workspaces "
            "(no bleed into saved broker ledgers).",
        ],
        "errors": list(scan_result.get("errors") or []),
        "evidence": list(scan_result.get("evidence") or [])
        + [ev for sec in symbol_sections for ev in (sec.get("evidence") or [])],
        "calculated_values": {},
        "note": (
            "Research workflow report — faithful original-engine execution only. "
            "Scanner thesis and analysis thesis are recorded separately."
        ),
        "request_kind": "market_research_workflow",
        "default_analysis_setup": analysis_setup,
    }
    # Cross-layer count honesty notes (never rewrite scanner hits to force equality).
    if raw_hit_count != eligible_hits:
        report["warnings"].append(
            f"Raw scanner hits ({raw_hit_count}) differ from eligible selection hits "
            f"({eligible_hits}) — usually unsupported ticker formats (e.g. BRK.B) "
            "excluded from unique-symbol selection."
        )
    for sec in symbol_sections:
        if str(sec.get("analysis_status") or "").upper() != "SKIPPED":
            continue
        if sec.get("analysis_session_date") or sec.get("entry") or sec.get("risk"):
            report["warnings"].append(
                "INCOMPLETE_REPORT: skipped symbol still carries analysis evidence — "
                "fail-closed display should prefer structured SKIPPED status."
            )
            break
    report["summary_markdown_technical"] = build_technical_summary_markdown(report)
    # Default concise chat summary; orchestrator may switch to beginner voice.
    report["summary_markdown"] = build_concise_summary_markdown(report)
    report["summary_voice"] = "concise"
    report["data_freshness_label"] = data_freshness_label(report)
    report["display_counts"] = report_count_snapshot(report)
    return report
