"""Phase 7.4B — trusted composite research planning (no silent task omission).

Backend-owned: detects multi-domain NL requests, builds an inspectable plan,
maps steps to allowlisted playbooks/tools, and produces a beginner summary
header that accounts for every requested task.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from .llm.base import PlannedAction
from .llm.intent import (
    _ALERT_RE,
    _ANALYZE_RE,
    _CONGRESS_RE,
    _DIAG_RE,
    _EDU_RE,
    _FUND_RE,
    _KNOWN_SYMBOLS,
    _NEWS_RE,
    _RISK_RE,
    _SCAN_RE,
    _TICKET_RE,
    _TM_RE,
    extract_symbol,
    is_current_entry_request,
    is_forbidden_trading_action,
    normalize_intent_text,
    refuse_trading_action,
)

StepStatus = Literal["PLANNED", "COMPLETED", "SKIPPED", "CANNOT_VERIFY", "FAILED"]

MAX_COMPOSITE_OPS = 5
MAX_COMPOSITE_SYMBOLS = 3

_TM_RUN_RE = re.compile(
    r"\b("
    r"run\s+(?:a\s+)?(?:fresh\s+)?(?:time\s*machine|tm)|"
    r"fresh\s+(?:time\s*machine|tm|backtest|simulation)|"
    r"time\s*machine\s+(?:run|backtest|simulation)|"
    r"rerun\s+(?:the\s+)?(?:time\s*machine|tm|simulation)"
    r")\b",
    re.I,
)
_TM_LATEST_RE = re.compile(
    r"\b("
    r"latest\s+(?:time\s*machine|tm|simulation)|"
    r"(?:time\s*machine|tm|simulation)\s+results?|"
    r"what\s+did\s+the\s+simulation\s+show|"
    r"limitations?\s+of\s+(?:this\s+)?simulation|"
    r"explain\s+(?:my\s+)?(?:latest\s+)?(?:time\s*machine|tm)"
    r")\b",
    re.I,
)
_TICKET_EXPAND_RE = re.compile(
    r"\b("
    r"tickets?|simulated\s+ticket|paper\s+ticket|stop[- ]?loss\s+on\s+(?:my\s+)?ticket|"
    r"ticket\s+status|status\s+of\s+my\s+(?:simulated\s+)?ticket|"
    r"broker\s+status|paper\s+broker|journal|"
    r"what\s+tickets?\s+(?:do\s+i\s+have|are\s+there)|"
    r"explain\s+(?:this\s+|my\s+)?ticket"
    r")\b",
    re.I,
)
_ALERT_MUTATE_RE = re.compile(
    r"\b(add|create|set|reset|clear|delete|remove)\b.{0,24}\balerts?\b|"
    r"\balerts?\b.{0,24}\b(add|create|reset|clear|delete)\b",
    re.I,
)
_COMPARE_RE = re.compile(
    r"\b(compare|versus|vs\.?|difference\s+between)\b",
    re.I,
)
_WITH_AND_RE = re.compile(r"\b(with|and|plus|including|also)\b", re.I)


SymbolResolutionSource = Literal[
    "message_explicit",
    "message_task_local",
    "workflow_selected",
    "research_memory",
    "bound_symbol",
    "unresolved",
]
RiskProvenance = Literal["DIRECT_TOOL", "NESTED_TOOL", "VERIFIED_REUSE", "NONE"]


class CompositeStep(BaseModel):
    step_id: str
    intent: str
    tool_or_playbook: Optional[str] = None
    symbol: Optional[str] = None
    requested_symbols: list[str] = Field(default_factory=list)
    symbol_resolution_source: Optional[SymbolResolutionSource] = None
    data_mode: Optional[str] = None
    depends_on: list[str] = Field(default_factory=list)
    status: StepStatus = "PLANNED"
    evidence_refs: list[str] = Field(default_factory=list)
    skip_reason: Optional[str] = None
    params: dict[str, Any] = Field(default_factory=dict)
    reuse: bool = False
    risk_provenance: Optional[RiskProvenance] = None
    evidence_symbol: Optional[str] = None


class CompositeResearchPlan(BaseModel):
    plan_id: str
    requested_tasks: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    symbol_resolution_source: Optional[SymbolResolutionSource] = None
    data_mode: str = "offline_fixture"
    steps: list[CompositeStep] = Field(default_factory=list)
    max_operations: int = MAX_COMPOSITE_OPS
    notes: list[str] = Field(default_factory=list)

    def to_public_dict(self) -> dict[str, Any]:
        return self.model_dump()


def _sid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def extract_explicit_symbols(raw: str) -> list[str]:
    """Tickers explicitly present in the current message (never from memory)."""
    out: list[str] = []
    for tok in re.findall(r"\b([A-Z]{1,5})\b", (raw or "").upper()):
        if tok in _KNOWN_SYMBOLS and tok not in out:
            out.append(tok)
        if len(out) >= MAX_COMPOSITE_SYMBOLS:
            break
    return out


def _news_symbol_chunk_tokens(chunk: str) -> list[str]:
    out: list[str] = []
    for tok in re.findall(r"\b([A-Za-z]{1,5})\b", (chunk or "").upper()):
        if tok in _KNOWN_SYMBOLS and tok not in out:
            out.append(tok)
        if len(out) >= MAX_COMPOSITE_SYMBOLS:
            break
    return out


def news_symbols_from_message(raw: str) -> list[str]:
    """Ordered explicit news targets from the current message (≤ MAX_COMPOSITE_SYMBOLS).

    Prefers tickers grammatically tied to news/SEC language. Never invents symbols
    and never pulls from ResearchMemory. Duplicate mentions collapse to first-seen order.
    """
    text = raw or ""

    # "news/headlines/filings for BAC and JPM" / "news for BAC, JPM, AAPL"
    m = re.search(
        r"\b(?:news|headlines?|filings?|catalysts?|sec(?:\s+facts)?|fundamentals?)\s+"
        r"(?:for|on|about|regarding)\s+(.+?)(?=(?:\.\s|\n|$|\bthen\b|\band then\b|"
        r"\busing\b|\bwith\b\s+risk|\band\s+(?:analy|scan|risk|submit|fill|cancel)))",
        text,
        re.I | re.S,
    )
    if m:
        found = _news_symbol_chunk_tokens(m.group(1))
        if found:
            return found

    # "for BAC and JPM … news"
    m = re.search(
        r"\b(?:for|on|about)\s+((?:[A-Za-z]{1,5}\s*(?:and|,|/|&)\s*)*[A-Za-z]{1,5})\b"
        r".{0,40}\b(?:news|headlines?|filings?|sec)\b",
        text,
        re.I | re.S,
    )
    if m:
        found = _news_symbol_chunk_tokens(m.group(1))
        if found:
            return found

    # "BAC and JPM news"
    m = re.search(
        r"\b((?:[A-Za-z]{1,5}\s*(?:and|,|/|&)\s*)*[A-Za-z]{1,5})\s+"
        r"(?:news|headlines?|filings?)\b",
        text,
        re.I,
    )
    if m:
        found = _news_symbol_chunk_tokens(m.group(1))
        if found:
            return found

    # Single-ticker grammatical fallbacks
    patterns = (
        r"\b(?:news|headlines?|filings?|catalysts?|sec(?:\s+facts)?|fundamentals?)"
        r"\s+(?:for|on|about|regarding)\s+([A-Za-z]{1,5})\b",
        r"\b(?:for|on|about)\s+([A-Za-z]{1,5})\b.{0,24}\b(?:news|headlines?|filings?|sec)\b",
        r"\b([A-Za-z]{1,5})\s+(?:news|headlines?|filings?)\b",
    )
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if not m:
            continue
        tok = m.group(1).upper()
        if tok in _KNOWN_SYMBOLS:
            return [tok]
    return []


def news_symbol_from_message(raw: str) -> Optional[str]:
    """First ticker grammatically tied to news/SEC language in the current message."""
    multi = news_symbols_from_message(raw)
    return multi[0] if multi else None


def wants_selected_candidate_news(raw: str) -> bool:
    """True when news should follow workflow-selected candidates, not a remembered ticker."""
    return bool(
        re.search(
            r"\b("
            r"selected\s+stocks?|selected\s+candidates?|matching\s+stocks?|"
            r"related\s+news|relevant\s+news|news\s+for\s+(?:the\s+)?(?:selected|winners|picks|candidates)|"
            r"include\s+(?:relevant\s+)?news"
            r")\b",
            raw or "",
            re.I,
        )
    )


def resolve_plan_symbols(
    raw: str,
    *,
    bound_symbol: Optional[str] = None,
    memory_symbols: Optional[list[str]] = None,
) -> tuple[list[str], SymbolResolutionSource]:
    """Authoritative precedence: message explicit > memory > bound > unresolved."""
    explicit = extract_explicit_symbols(raw)
    if explicit:
        return explicit, "message_explicit"
    mem = [str(s).upper() for s in (memory_symbols or []) if str(s).upper() in _KNOWN_SYMBOLS]
    if mem:
        return mem[:MAX_COMPOSITE_SYMBOLS], "research_memory"
    if bound_symbol and str(bound_symbol).upper() in _KNOWN_SYMBOLS:
        return [str(bound_symbol).upper()], "bound_symbol"
    return [], "unresolved"


def _offline_defaults(
    *, mode: str, clock_now: Optional[str], symbol: Optional[str]
) -> dict[str, Any]:
    """Match intent._offline_defaults — never set offline=True (must be a path or absent)."""
    out: dict[str, Any] = {}
    if mode == "offline_fixture":
        out["data_mode"] = "offline_fixture"
        out["now"] = clock_now or "2026-10-19 10:15"
    return out


def _evidence_has_risk_check(pb: dict[str, Any], *, symbol: Optional[str]) -> dict[str, Any]:
    """Prove nested/original risk_check evidence for a playbook result."""
    out: dict[str, Any] = {
        "ok": False,
        "provenance": "NONE",
        "fingerprint": None,
        "risk_all_pass": None,
        "evidence_ids": [],
        "evidence_symbol": None,
    }
    if not isinstance(pb, dict):
        return out
    pb_sym = str(pb.get("symbol") or "").upper() or None
    if symbol and pb_sym and pb_sym != symbol.upper():
        return out
    for ev in pb.get("evidence") or []:
        if not isinstance(ev, dict):
            continue
        tool_id = str(ev.get("tool_registry_id") or ev.get("tool_id") or "")
        if tool_id != "risk_check":
            continue
        ev_sym = str(ev.get("symbol") or "").upper() or None
        if symbol and ev_sym and ev_sym != symbol.upper():
            continue
        out["ok"] = True
        out["provenance"] = "NESTED_TOOL"
        out["evidence_symbol"] = ev_sym or pb_sym or symbol
        if ev.get("evidence_id"):
            out["evidence_ids"].append(str(ev["evidence_id"]))
        calc = ev.get("calculated_values") if isinstance(ev.get("calculated_values"), dict) else {}
        if calc.get("fingerprint"):
            out["fingerprint"] = calc.get("fingerprint")
        if "all_pass" in calc:
            out["risk_all_pass"] = calc.get("all_pass")
    if out["ok"]:
        if pb.get("fingerprint") and not out["fingerprint"]:
            out["fingerprint"] = pb.get("fingerprint")
        if pb.get("risk_all_pass") is not None and out["risk_all_pass"] is None:
            out["risk_all_pass"] = pb.get("risk_all_pass")
        return out
    # Workflow: search per-symbol sections
    for sec in pb.get("symbols") or []:
        if not isinstance(sec, dict):
            continue
        sec_sym = str(sec.get("symbol") or "").upper() or None
        if symbol and sec_sym and sec_sym != symbol.upper():
            continue
        nested = _evidence_has_risk_check(sec, symbol=sec_sym or symbol)
        if nested["ok"]:
            return nested
        # Some workflow sections expose risk fields without nested evidence list
        if sec.get("fingerprint") or sec.get("risk_all_pass") is not None:
            if symbol and sec_sym and sec_sym != symbol.upper():
                continue
            # Require an actual risk tool id in section evidence when present
            for ev in sec.get("evidence") or []:
                if isinstance(ev, dict) and str(ev.get("tool_registry_id") or "") == "risk_check":
                    return {
                        "ok": True,
                        "provenance": "NESTED_TOOL",
                        "fingerprint": sec.get("fingerprint") or ev.get("calculated_values", {}).get("fingerprint")
                        if isinstance(ev.get("calculated_values"), dict)
                        else sec.get("fingerprint"),
                        "risk_all_pass": sec.get("risk_all_pass"),
                        "evidence_ids": [str(ev["evidence_id"])] if ev.get("evidence_id") else [],
                        "evidence_symbol": sec_sym or symbol,
                    }
    return out


def detect_requested_tasks(raw: str) -> list[str]:
    """Ordered unique task ids inferred from natural language (not first-match only)."""
    tasks: list[str] = []

    def add(t: str) -> None:
        if t not in tasks:
            tasks.append(t)

    if _SCAN_RE.search(raw) and (
        re.search(r"\b(analy[sz]e|investigat|entry|risk|up\s+to\s+\d+|compatible)\b", raw, re.I)
        or re.search(r"\b(scan.{0,40}(analy|investigat|news|risk))", raw, re.I)
    ):
        add("workflow")
    elif _SCAN_RE.search(raw):
        add("scan")

    # Strong analyze verbs only — bare "check" must not steal news/SEC-only asks
    wants_analyze = bool(
        re.search(
            r"\b(analy[sz]e|analysis|investigat\w*|deep\s*dive|stock\s+analysis|"
            r"look\s*at|study|run\s+stock\s+analysis)\b",
            raw,
            re.I,
        )
    ) or bool(re.search(r"\bcheck\s+(?:the\s+)?(?:entry|risk)\b", raw, re.I))
    if wants_analyze and "workflow" not in tasks:
        add("analyze")

    if _NEWS_RE.search(raw):
        add("news")
    if _FUND_RE.search(raw):
        add("fundamentals")
    if _CONGRESS_RE.search(raw):
        add("congress")
    if _RISK_RE.search(raw) or re.search(
        r"\bevaluate\s+risk|check\s+risk|risk\s+checks?\b", raw, re.I
    ):
        add("risk")
    if _TM_RUN_RE.search(raw):
        add("timemachine_run")
    elif _TM_LATEST_RE.search(raw) or _TM_RE.search(raw):
        add("timemachine_latest")
    if _TICKET_EXPAND_RE.search(raw) or _TICKET_RE.search(raw):
        add("ticket")
    if _COMPARE_RE.search(raw):
        add("compare")
    if _DIAG_RE.search(raw):
        add("diagnostics")
    if _ALERT_MUTATE_RE.search(raw):
        add("alert_mutate")
    elif _ALERT_RE.search(raw):
        add("alerts_list")

    return tasks


def is_composite_request(text: str) -> bool:
    raw = normalize_intent_text(text or "")
    if not raw or is_forbidden_trading_action(raw) or is_current_entry_request(raw):
        return False
    if _EDU_RE.search(raw) and not (
        _NEWS_RE.search(raw) or _ANALYZE_RE.search(raw) or _SCAN_RE.search(raw)
    ):
        return False
    tasks = detect_requested_tasks(raw)
    # Preserve the trusted market_research_workflow path for scan→analyze→risk
    # without extra domains (Phase 7.2). Composite only when additional surfaces
    # (news/SEC/TM/ticket/compare/…) are requested alongside.
    if tasks == ["workflow"] or set(tasks) == {"workflow", "risk"}:
        return False
    if len(tasks) >= 2:
        return True
    # Single domain that still needs improved routing (TM run / tickets)
    if tasks == ["timemachine_run"] or tasks == ["timemachine_latest"]:
        return True
    if tasks == ["ticket"]:
        return True
    if tasks == ["alert_mutate"]:
        return True
    if tasks == ["compare"]:
        return True
    # Multi-explicit news targets need per-symbol accounting (Phase 7.4F)
    if "news" in tasks and len(news_symbols_from_message(raw)) >= 2:
        return True
    # analyze+risk is often one phrase — treat as composite accounting when "and/with"
    if tasks == ["analyze"] and _WITH_AND_RE.search(raw) and _RISK_RE.search(raw):
        return True
    return False


def build_composite_plan(
    text: str,
    *,
    bound_symbol: Optional[str] = None,
    mode: str = "offline_fixture",
    clock_now: Optional[str] = None,
    memory_symbols: Optional[list[str]] = None,
    memory_can_reuse_workflow: bool = False,
    memory_report_id: Optional[str] = None,
) -> Optional[CompositeResearchPlan]:
    """Build a structured plan or None if single-intent router should handle it."""
    raw = normalize_intent_text(text or "")
    if not raw:
        return None
    if is_forbidden_trading_action(raw):
        return None
    if is_current_entry_request(raw):
        return None

    tasks = detect_requested_tasks(raw)
    # Expand analyze+risk wording into explicit risk task for accounting
    if "analyze" in tasks and _RISK_RE.search(raw) and "risk" not in tasks:
        tasks.append("risk")
    if "workflow" in tasks and _RISK_RE.search(raw) and "risk" not in tasks:
        tasks.append("risk")
    if "workflow" in tasks and _NEWS_RE.search(raw) and "news" not in tasks:
        tasks.append("news")

    # Do not steal the existing market_research_workflow playbook for scan→risk-only
    if tasks == ["workflow"] or set(tasks) == {"workflow", "risk"}:
        return None

    news_targets = news_symbols_from_message(raw)
    multi_news = "news" in tasks and len(news_targets) >= 2

    # Need composite accounting when ≥2 tasks OR special single-task improvements
    special_single = tasks in (
        ["timemachine_run"],
        ["timemachine_latest"],
        ["ticket"],
        ["alert_mutate"],
        ["compare"],
    ) or (tasks == ["news"] and multi_news)
    if len(tasks) < 2 and not special_single:
        return None
    # Avoid stealing pure educational risk essays
    if tasks == ["risk"] and _EDU_RE.search(raw) and not _ANALYZE_RE.search(raw):
        return None

    symbols, plan_sym_source = resolve_plan_symbols(
        raw, bound_symbol=bound_symbol, memory_symbols=memory_symbols
    )
    # Pronoun / ambiguous conflict: message has no ticker but also no safe contextual bind
    ambiguous_ref = bool(
        re.search(r"\b(it|that|this|them|those|these|the\s+stock)\b", raw, re.I)
    ) and plan_sym_source == "unresolved"

    data_mode = "offline_fixture" if mode == "offline_fixture" else "live_research"
    plan = CompositeResearchPlan(
        plan_id=_sid("cplan"),
        requested_tasks=list(tasks),
        symbols=symbols,
        symbol_resolution_source=plan_sym_source,
        data_mode=data_mode,
        max_operations=MAX_COMPOSITE_OPS,
    )
    if ambiguous_ref:
        plan.notes.append(
            "Ambiguous pronoun reference with no safely resolved symbol — "
            "clarification required (will not guess a ticker)."
        )
    offline = _offline_defaults(mode=mode, clock_now=clock_now, symbol=symbols[0] if symbols else None)
    steps: list[CompositeStep] = []

    def add_step(
        intent: str,
        tool: Optional[str],
        *,
        params: Optional[dict[str, Any]] = None,
        depends: Optional[list[str]] = None,
        status: StepStatus = "PLANNED",
        reason: Optional[str] = None,
        sym: Optional[str] = None,
        reuse: bool = False,
        requested: Optional[list[str]] = None,
        resolution: Optional[SymbolResolutionSource] = None,
        risk_provenance: Optional[RiskProvenance] = None,
    ) -> CompositeStep:
        # Do not inherit plan-level tickers onto scan/workflow (scope is market-wide /
        # selected candidates — per-task news/analyze symbols stay distinct).
        if sym is not None:
            resolved = sym
        elif intent in {"workflow", "scan", "diagnostics", "alerts_list", "alert_mutate"}:
            resolved = None
        else:
            resolved = symbols[0] if symbols else None
        req = list(requested) if requested is not None else ([resolved] if resolved else [])
        st = CompositeStep(
            step_id=_sid("step"),
            intent=intent,
            tool_or_playbook=tool,
            symbol=resolved,
            requested_symbols=req,
            symbol_resolution_source=resolution or (
                plan_sym_source if resolved else (
                    "workflow_selected" if intent in {"workflow", "scan"} else "unresolved"
                )
            ),
            data_mode=data_mode,
            depends_on=list(depends or []),
            status=status,
            skip_reason=reason,
            params=dict(params or {}),
            reuse=reuse,
            risk_provenance=risk_provenance,
        )
        steps.append(st)
        return st

    # --- Alert mutation refuse (still account other requested research tasks) ---
    if "alert_mutate" in tasks:
        add_step(
            "alert_mutate",
            None,
            status="SKIPPED",
            reason="Alert create/reset/delete is prohibited for the Agent (read-only alerts_list only).",
        )
        plan.notes.append("Alert mutations are blocked; research-only Agent.")
        if "alerts_list" in tasks:
            add_step(
                "alerts_list",
                "alerts_list",
                params={"request_kind": "alerts"},
            )

    # --- Workflow / scan ---
    wf_step: Optional[CompositeStep] = None
    if "workflow" in tasks:
        if memory_can_reuse_workflow and not re.search(
            r"\b(scan\s+again|rescan|fresh\s+scan|new\s+scan)\b", raw, re.I
        ):
            wf_step = add_step(
                "workflow",
                "market_research_workflow",
                status="SKIPPED",
                reason=f"Reusing session ResearchReport {memory_report_id or '(active)'}; no automatic rescan.",
                reuse=True,
                params={"request_kind": "market_research_workflow", "reuse": True},
            )
        else:
            wf: dict[str, Any] = {
                "mode": "daily",
                "request_kind": "market_research_workflow",
                "max_candidates": 3,
                **offline,
            }
            m_cap = re.search(r"\b(?:up\s+to|investigate)\s+(\d+)\b", raw, re.I)
            if m_cap:
                try:
                    wf["max_candidates"] = min(3, max(1, int(m_cap.group(1))))
                except ValueError:
                    pass
            if mode == "offline_fixture":
                wf["data_mode"] = "offline_fixture"
            wf_step = add_step("workflow", "market_research_workflow", params=wf)
    elif "scan" in tasks:
        params = {
            "mode": "daily",
            "request_kind": "market_scan",
            **offline,
        }
        if mode == "offline_fixture":
            params["data_mode"] = "offline_fixture"
            params.setdefault("now", clock_now or "2026-10-19 09:00")
            params["min_price"] = 0
            params["min_volume"] = 0
        add_step("scan", "market_scan", params=params)

    # --- Analyze ---
    analyze_step: Optional[CompositeStep] = None
    if "analyze" in tasks and "workflow" not in tasks:
        sym = symbols[0] if symbols else None
        if not sym:
            analyze_step = add_step(
                "analyze",
                "stock_analysis",
                status="CANNOT_VERIFY",
                reason="No symbol provided for analysis.",
            )
        elif mode == "offline_fixture" and sym != "TSLA" and not offline.get("offline"):
            # Offline classroom stock_analysis is TSLA-wired without explicit offline path
            analyze_step = add_step(
                "analyze",
                "stock_analysis",
                status="CANNOT_VERIFY",
                reason=(
                    f"Offline classroom stock_analysis without an explicit offline path "
                    f"is only wired for TSLA (requested {sym})."
                ),
                sym=sym,
            )
        else:
            params = {
                "symbol": sym,
                "include_chart": False,
                "request_kind": "stock_analysis",
                **offline,
            }
            if sym == "TSLA" and mode == "offline_fixture":
                params["verify_tsla_fixture"] = True
            if "timemachine_run" in tasks or "timemachine_latest" in tasks:
                params["include_timemachine_run"] = "timemachine_run" in tasks
            analyze_step = add_step("analyze", "stock_analysis", params=params, sym=sym)

    # --- Risk (accounted separately; COMPLETED only with proven nested/direct evidence) ---
    if "risk" in tasks:
        dep = []
        if analyze_step:
            dep = [analyze_step.step_id]
        elif wf_step:
            dep = [wf_step.step_id]
        risk_sym = symbols[0] if symbols else None
        if analyze_step or wf_step:
            add_step(
                "risk",
                None,
                depends=dep,
                status="PLANNED",
                reason=None,
                sym=risk_sym,
                requested=[risk_sym] if risk_sym else list(symbols),
                resolution=plan_sym_source if risk_sym else "unresolved",
                risk_provenance="NONE",
                params={
                    # Candidate parent only — completion requires nested risk_check proof
                    "requires_risk_evidence_from": "stock_analysis"
                    if analyze_step
                    else "market_research_workflow",
                    "request_kind": "risk_account",
                },
            )
        else:
            if not risk_sym:
                add_step(
                    "risk",
                    None,
                    status="CANNOT_VERIFY",
                    reason="Risk evaluation needs a symbol or prior analysis.",
                    resolution="unresolved",
                    risk_provenance="NONE",
                )
            else:
                add_step(
                    "risk",
                    "stock_analysis",
                    params={
                        "symbol": risk_sym,
                        "request_kind": "stock_analysis",
                        **offline,
                    },
                    sym=risk_sym,
                    resolution=plan_sym_source,
                    risk_provenance="DIRECT_TOOL",
                )

    # --- News / fundamentals / congress ---
    research_bits = [t for t in ("news", "fundamentals", "congress") if t in tasks]
    if research_bits:
        dep = []
        if wf_step:
            dep = [wf_step.step_id]
        elif analyze_step:
            dep = [analyze_step.step_id]

        news_locals = news_symbols_from_message(raw)
        news_local = news_locals[0] if news_locals else None
        explicit = extract_explicit_symbols(raw)
        selected_news = wants_selected_candidate_news(raw) and "workflow" in tasks
        # Precedence: task-local news ticker(s) > message explicit > (workflow bind) >
        # research_memory only when message has no explicit override.
        research_syms: list[str] = []
        research_source: SymbolResolutionSource = "unresolved"
        bind_from_wf = False

        if news_locals:
            research_syms = list(news_locals[:MAX_COMPOSITE_SYMBOLS])
            research_source = "message_task_local"
        elif selected_news:
            # Scope resolved AFTER scan from bounded selected set — do not invent.
            bind_from_wf = True
            research_source = "workflow_selected"
        elif explicit and "workflow" in tasks and not selected_news:
            # e.g. "scan … and check news for XOM" — honor explicit news/target ticker
            research_syms = [news_local or explicit[-1]]
            research_source = "message_explicit"
        elif explicit:
            # Analyze NVDA with news → NVDA, never memory TSLA
            research_syms = [explicit[0]]
            research_source = "message_explicit"
        elif "workflow" in tasks:
            bind_from_wf = True
            research_source = "workflow_selected"
        elif plan_sym_source == "research_memory" and symbols:
            research_syms = [symbols[0]]
            research_source = "research_memory"
        elif plan_sym_source == "bound_symbol" and symbols:
            research_syms = [symbols[0]]
            research_source = "bound_symbol"

        if bind_from_wf:
            primary_bit = "news" if "news" in research_bits else research_bits[0]
            primary = add_step(
                primary_bit,
                "research_summary",
                depends=dep,
                resolution=research_source,
                requested=[],
                params={
                    "include_news": "news" in research_bits,
                    "include_analyst": "fundamentals" in research_bits,
                    "include_congress": "congress" in research_bits,
                    "request_kind": "research_summary",
                    "bind_from_workflow": True,
                    "max_news_symbols": MAX_COMPOSITE_SYMBOLS,
                    **offline,
                },
            )
            for bit in research_bits:
                if bit == primary_bit:
                    continue
                add_step(
                    bit,
                    "research_summary",
                    depends=[primary.step_id],
                    status="PLANNED",
                    params={
                        "covered_by_step": primary.step_id,
                        "request_kind": "research_summary",
                        "bind_from_workflow": True,
                    },
                    resolution=research_source,
                )
        elif not research_syms:
            for bit in research_bits:
                add_step(
                    bit,
                    "research_summary",
                    status="CANNOT_VERIFY" if not ambiguous_ref else "CANNOT_VERIFY",
                    reason=(
                        "Ambiguous symbol reference — name the ticker for "
                        f"{bit} research."
                        if ambiguous_ref
                        else f"No safely resolved symbol for {bit} research."
                    ),
                    resolution="unresolved",
                )
        else:
            # One accounted news target per explicit symbol (never silently drop #2+).
            # Cap at MAX_COMPOSITE_SYMBOLS; extras become explicit CANNOT_VERIFY notes.
            planned_syms = research_syms[:MAX_COMPOSITE_SYMBOLS]
            overflow = research_syms[MAX_COMPOSITE_SYMBOLS:]
            primary_bit = research_bits[0]
            primary = None
            for idx, research_sym in enumerate(planned_syms):
                step = add_step(
                    primary_bit if idx == 0 else "news",
                    "research_summary",
                    depends=dep if idx == 0 else ([primary.step_id] if primary else dep),
                    params={
                        "symbol": research_sym,
                        "include_news": "news" in research_bits,
                        # Fundamentals/congress attach to the first news target only
                        "include_analyst": bool(
                            "fundamentals" in research_bits and idx == 0
                        ),
                        "include_congress": bool(
                            "congress" in research_bits and idx == 0
                        ),
                        "request_kind": "research_summary",
                        "news_target_index": idx,
                        "news_targets": list(planned_syms),
                        **offline,
                    },
                    sym=research_sym,
                    requested=[research_sym],
                    resolution=research_source,
                )
                if idx == 0:
                    primary = step
            # Secondary research bits (fundamentals/congress) covered by first invoke
            if primary is not None:
                for bit in research_bits[1:]:
                    add_step(
                        bit,
                        "research_summary",
                        depends=[primary.step_id],
                        status="PLANNED",
                        params={
                            "covered_by_step": primary.step_id,
                            "request_kind": "research_summary",
                        },
                        sym=planned_syms[0],
                        requested=[planned_syms[0]],
                        resolution=research_source,
                    )
            for extra_sym in overflow:
                add_step(
                    "news",
                    "research_summary",
                    status="CANNOT_VERIFY",
                    reason=(
                        f"News target {extra_sym} not executed — exceeded max "
                        f"{MAX_COMPOSITE_SYMBOLS} news symbols for this turn."
                    ),
                    sym=extra_sym,
                    requested=[extra_sym],
                    resolution=research_source,
                )

    # --- Time Machine ---
    if "timemachine_run" in tasks:
        sym = symbols[0] if symbols else bound_symbol
        if not sym:
            add_step(
                "timemachine_run",
                "timemachine_run",
                status="CANNOT_VERIFY",
                reason="Which symbol should I run Time Machine for?",
            )
        else:
            add_step(
                "timemachine_run",
                "timemachine_run",
                params={"symbol": sym, "request_kind": "timemachine_run"},
                sym=sym,
            )
    elif "timemachine_latest" in tasks:
        # load_latest_timemachine accepts optional symbol — prefer scoped, else latest artifact
        sym = symbols[0] if symbols else bound_symbol
        params_tm: dict[str, Any] = {"request_kind": "timemachine"}
        if sym:
            params_tm["symbol"] = sym
        add_step(
            "timemachine_latest",
            "timemachine_latest",
            params=params_tm,
            sym=sym,
        )
        if not sym:
            plan.notes.append(
                "No symbol in the request — explaining the latest Time Machine artifact "
                "available in the workspace (not a fresh simulation run)."
            )

    # --- Tickets ---
    if "ticket" in tasks:
        add_step(
            "ticket",
            "account_ticket_explain",
            params={
                "symbol": symbols[0] if symbols else bound_symbol,
                "historical_simulation": mode == "offline_fixture",
                "request_kind": "account_ticket",
            },
        )

    # --- Multi-symbol: account secondary tickers when compare/analyze asked ---
    if "compare" in tasks and len(symbols) >= 2 and analyze_step and analyze_step.status == "PLANNED":
        for extra_sym in symbols[1:MAX_COMPOSITE_SYMBOLS]:
            if mode == "offline_fixture" and extra_sym != "TSLA":
                add_step(
                    "analyze",
                    "stock_analysis",
                    status="CANNOT_VERIFY",
                    reason=(
                        f"Offline classroom stock_analysis without an explicit offline path "
                        f"is only wired for TSLA (requested {extra_sym} for comparison)."
                    ),
                    sym=extra_sym,
                )
            else:
                # Bound by MAX_COMPOSITE_OPS — may become SKIPPED later
                add_step(
                    "analyze",
                    "stock_analysis",
                    params={
                        "symbol": extra_sym,
                        "include_chart": False,
                        "request_kind": "stock_analysis",
                        **_offline_defaults(mode=mode, clock_now=clock_now, symbol=extra_sym),
                    },
                    sym=extra_sym,
                )

    # --- Compare: honest accounting — never a silent desk VERIFIED badge ---
    if "compare" in tasks:
        ranking_ask = bool(
            re.search(
                r"\b(rank|ranking|best\s+opportunity|opportunity\s+score|which\s+is\s+better\s+to\s+buy)\b",
                raw,
                re.I,
            )
        )
        if ranking_ask:
            add_step(
                "compare",
                None,
                status="CANNOT_VERIFY",
                reason=(
                    "Unsupported comparison criteria: Agent does not produce AI rankings "
                    "or subjective opportunity scores."
                ),
                requested=list(symbols),
                resolution=plan_sym_source,
                params={
                    "request_kind": "report_compare",
                    "symbols": symbols,
                    "unsupported_ranking": True,
                    "verified": False,
                    "semantic_status": "CANNOT_VERIFY",
                },
            )
        elif memory_can_reuse_workflow or len(symbols) >= 2:
            add_step(
                "compare",
                None,
                status="PLANNED",
                params={
                    "request_kind": "report_compare",
                    "symbols": symbols,
                    "verified": False,
                    "semantic_status": "PARTIAL",
                },
                reason=None,
                requested=list(symbols),
                resolution=plan_sym_source,
            )
        else:
            add_step(
                "compare",
                None,
                status="CANNOT_VERIFY",
                reason="Comparison needs a prior research report or two explicit symbols.",
                requested=list(symbols),
                resolution=plan_sym_source,
                params={"request_kind": "report_compare", "verified": False},
            )

    if "diagnostics" in tasks and len(tasks) > 1:
        add_step("diagnostics", "diagnostics", params={"request_kind": "diagnostics"})

    if "alerts_list" in tasks and "alert_mutate" not in tasks:
        add_step("alerts_list", "alerts_list", params={"request_kind": "alerts"})

    # Cap planned executable ops
    exec_steps = [s for s in steps if s.status == "PLANNED" and s.tool_or_playbook]
    if len(exec_steps) > MAX_COMPOSITE_OPS:
        for extra in exec_steps[MAX_COMPOSITE_OPS:]:
            extra.status = "SKIPPED"
            extra.skip_reason = (
                f"Exceeded composite operation budget ({MAX_COMPOSITE_OPS})."
            )
            extra.tool_or_playbook = None

    plan.steps = steps
    # Ensure every requested task has a step
    covered = {s.intent for s in steps}
    for t in tasks:
        if t not in covered:
            add_step(
                t,
                None,
                status="CANNOT_VERIFY",
                reason=f"No approved tool mapping for requested task '{t}'.",
            )
    plan.steps = steps
    return plan


def plan_to_actions(plan: CompositeResearchPlan) -> list[PlannedAction]:
    """Convert PLANNED executable steps into orchestrator actions (dependency order)."""
    actions: list[PlannedAction] = []
    by_id = {s.step_id: s for s in plan.steps}

    # Topological-ish: steps with deps first after dependencies appear
    ordered: list[CompositeStep] = []
    seen: set[str] = set()

    def visit(s: CompositeStep) -> None:
        if s.step_id in seen:
            return
        for d in s.depends_on:
            if d in by_id:
                visit(by_id[d])
        seen.add(s.step_id)
        ordered.append(s)

    for s in plan.steps:
        visit(s)

    # Deduplicate covered_by research bits — only execute primary research_summary
    skip_ids = {
        s.step_id
        for s in ordered
        if (s.params or {}).get("covered_by_step")
    }

    for s in ordered:
        if s.step_id in skip_ids:
            continue
        if s.status != "PLANNED":
            continue
        if (s.params or {}).get("requires_risk_evidence_from") and not s.tool_or_playbook:
            # Risk accounted via sibling playbook — no separate action until proof
            continue
        # Legacy alias
        if (s.params or {}).get("satisfied_by") and not s.tool_or_playbook:
            continue
        if (s.params or {}).get("request_kind") == "report_compare" and not s.tool_or_playbook:
            # Handled in narration / memory path — leave for summary
            continue
        tool = s.tool_or_playbook
        if not tool:
            continue
        params = dict(s.params or {})
        params["composite_step_id"] = s.step_id
        params["composite_intent"] = s.intent
        params["composite_plan_id"] = plan.plan_id
        if s.symbol:
            params.setdefault("symbol", s.symbol)
        if s.symbol_resolution_source:
            params["symbol_resolution_source"] = s.symbol_resolution_source
        params.setdefault("request_kind", params.get("request_kind") or s.intent)
        if tool in {
            "market_scan",
            "stock_analysis",
            "research_summary",
            "diagnostics",
            "account_ticket_explain",
            "market_research_workflow",
        }:
            actions.append(
                PlannedAction(
                    kind="playbook",
                    name=tool,
                    params=params,
                    reasoning=f"composite:{s.intent}",
                )
            )
        else:
            actions.append(
                PlannedAction(
                    kind="tool",
                    name=tool,
                    params=params,
                    reasoning=f"composite:{s.intent}",
                )
            )
    return actions


def _pb_for_step(
    step: CompositeStep, playbook_results: list[dict[str, Any]]
) -> Optional[dict[str, Any]]:
    """Pick the playbook result that matches this step's tool and symbol scope."""
    matches: list[dict[str, Any]] = []
    for pb in playbook_results:
        if not isinstance(pb, dict):
            continue
        if pb.get("playbook") != step.tool_or_playbook and not (
            step.tool_or_playbook == "stock_analysis" and pb.get("playbook") == "stock_analysis"
        ):
            continue
        pb_sym = str(pb.get("symbol") or "").upper() or None
        if step.symbol and pb_sym and pb_sym != step.symbol.upper():
            continue
        matches.append(pb)
    if not matches:
        # Fall back to first matching playbook name (workflow has no single symbol)
        for pb in playbook_results:
            if isinstance(pb, dict) and pb.get("playbook") == step.tool_or_playbook:
                return pb
        return None
    return matches[-1]


def update_plan_after_execution(
    plan: CompositeResearchPlan,
    *,
    tools_executed: list[Any],
    playbook_results: list[dict[str, Any]],
    memory_risk_evidence: Optional[dict[str, Any]] = None,
) -> CompositeResearchPlan:
    """Mark steps COMPLETED / FAILED / CANNOT_VERIFY from trusted execution records."""
    exec_records = [
        t
        for t in tools_executed
        if getattr(t, "kind", None) in ("playbook", "tool")
    ]
    pending = [
        s
        for s in plan.steps
        if s.status == "PLANNED"
        and s.tool_or_playbook
        and not (s.params or {}).get("covered_by_step")
        and not (s.params or {}).get("requires_risk_evidence_from")
        and not (s.params or {}).get("satisfied_by")
    ]
    for s, rec in zip(pending, exec_records):
        ok = bool(getattr(rec, "ok", False))
        name = getattr(rec, "name", None)
        if name and s.tool_or_playbook and name != s.tool_or_playbook:
            pass
        # Capture actual tool input symbol when present on the record
        rec_params = getattr(rec, "params", None) or {}
        if isinstance(rec_params, dict) and rec_params.get("symbol"):
            tool_sym = str(rec_params["symbol"]).upper()
            if s.symbol and tool_sym != s.symbol.upper():
                s.status = "CANNOT_VERIFY"
                s.skip_reason = (
                    f"Tool input symbol {tool_sym} does not match intended scope {s.symbol}."
                )
                continue
            s.evidence_symbol = tool_sym
        if ok:
            s.status = "COMPLETED"
            pb = _pb_for_step(s, playbook_results)
            if pb is not None:
                pb_sym = str(pb.get("symbol") or "").upper() or None
                if pb_sym:
                    s.evidence_symbol = pb_sym
                # Never silently accept evidence under the wrong ticker
                if s.symbol and pb_sym and pb_sym != s.symbol.upper():
                    s.status = "CANNOT_VERIFY"
                    s.skip_reason = (
                        f"Evidence symbol {pb_sym} does not match intended scope {s.symbol}."
                    )
                    continue
                st = str(pb.get("status") or "")
                if st in {"CONDITIONS_NOT_MET", "CANNOT_VERIFY", "TOOL_ERROR", "PARTIAL"}:
                    if s.intent == "analyze" and st == "CONDITIONS_NOT_MET":
                        s.status = "COMPLETED"
                        s.skip_reason = (
                            s.skip_reason
                            or "Analysis tools ran; entry not triggered — plan/risk incomplete."
                        )
                    elif st in {"CANNOT_VERIFY", "TOOL_ERROR"} and s.intent in {
                        "news",
                        "fundamentals",
                        "congress",
                    }:
                        s.status = "CANNOT_VERIFY"
                        s.skip_reason = (
                            s.skip_reason
                            or f"{s.intent} tools did not return usable data."
                        )
                sections = pb.get("sections") if isinstance(pb.get("sections"), dict) else {}
                if s.intent == "news" and sections.get("news"):
                    nd = sections["news"]
                    if isinstance(nd, dict) and not nd.get("ok"):
                        s.status = "CANNOT_VERIFY"
                        s.skip_reason = (
                            "News tool failed or returned no usable headlines/SEC items."
                        )
                    elif isinstance(nd, dict):
                        data = nd.get("data") if isinstance(nd.get("data"), dict) else {}
                        items = (
                            data.get("items") or data.get("headlines") or data.get("results")
                        )
                        if items is not None and len(items) == 0:
                            s.skip_reason = (
                                s.skip_reason
                                or "News tool ran; no headlines/SEC items available "
                                "for this symbol/window."
                            )
                if s.intent == "fundamentals" and sections.get("analyst"):
                    ad = sections["analyst"]
                    if isinstance(ad, dict) and not ad.get("ok"):
                        s.status = "CANNOT_VERIFY"
                        s.skip_reason = (
                            "SEC fundamentals tool failed or returned no usable facts."
                        )
                for ev in pb.get("evidence") or []:
                    if isinstance(ev, dict) and ev.get("evidence_id"):
                        s.evidence_refs.append(str(ev["evidence_id"]))
                # Direct risk via stock_analysis playbook
                if s.intent == "risk" and s.tool_or_playbook == "stock_analysis":
                    proof = _evidence_has_risk_check(pb, symbol=s.symbol)
                    if proof["ok"]:
                        s.risk_provenance = "DIRECT_TOOL"
                        s.params = {
                            **(s.params or {}),
                            "risk_fingerprint": proof.get("fingerprint"),
                            "risk_all_pass": proof.get("risk_all_pass"),
                            "risk_provenance": "DIRECT_TOOL",
                        }
                    else:
                        s.status = "CANNOT_VERIFY"
                        s.risk_provenance = "NONE"
                        s.skip_reason = (
                            "stock_analysis completed without demonstrable risk_check evidence."
                        )
        else:
            s.status = "FAILED"
            s.skip_reason = getattr(rec, "error_message", None) or "Tool/playbook failed."

    # Risk nested / reuse — require original risk_check evidence, matching symbol + fingerprint
    for s in plan.steps:
        parent_name = (s.params or {}).get("requires_risk_evidence_from") or (
            s.params or {}
        ).get("satisfied_by")
        if s.intent == "risk" and parent_name and s.status == "PLANNED":
            parents = [
                p
                for p in plan.steps
                if p.tool_or_playbook == parent_name or p.intent in ("analyze", "workflow")
            ]
            proof: dict[str, Any] = {"ok": False}
            for pb in playbook_results:
                if not isinstance(pb, dict):
                    continue
                if pb.get("playbook") not in {
                    parent_name,
                    "stock_analysis",
                    "market_research_workflow",
                }:
                    continue
                proof = _evidence_has_risk_check(pb, symbol=s.symbol)
                if proof["ok"]:
                    break
            if proof.get("ok"):
                # Fingerprint mismatch vs requested (when step carries expected fp)
                expected_fp = (s.params or {}).get("expected_fingerprint")
                if expected_fp and proof.get("fingerprint") and expected_fp != proof.get(
                    "fingerprint"
                ):
                    s.status = "CANNOT_VERIFY"
                    s.risk_provenance = "NONE"
                    s.skip_reason = (
                        "Risk fingerprint does not match the requested plan fingerprint."
                    )
                else:
                    s.status = "COMPLETED"
                    s.risk_provenance = "NESTED_TOOL"  # type: ignore[assignment]
                    s.evidence_symbol = proof.get("evidence_symbol") or s.symbol
                    s.evidence_refs.extend(
                        [str(x) for x in (proof.get("evidence_ids") or []) if x]
                    )
                    s.params = {
                        **(s.params or {}),
                        "risk_fingerprint": proof.get("fingerprint"),
                        "risk_all_pass": proof.get("risk_all_pass"),
                        "risk_provenance": "NESTED_TOOL",
                    }
                    s.skip_reason = (
                        "Risk evaluation proven via nested risk_check inside "
                        f"{parent_name} (provenance=NESTED_TOOL). "
                        "Risk PASS ≠ trading authorization."
                    )
            elif any(p.status == "SKIPPED" and p.reuse for p in parents) and memory_risk_evidence:
                mem_proof = _evidence_has_risk_check(
                    memory_risk_evidence, symbol=s.symbol
                )
                if mem_proof.get("ok"):
                    s.status = "COMPLETED"
                    s.risk_provenance = "VERIFIED_REUSE"  # type: ignore[assignment]
                    s.evidence_symbol = mem_proof.get("evidence_symbol") or s.symbol
                    s.params = {
                        **(s.params or {}),
                        "risk_fingerprint": mem_proof.get("fingerprint"),
                        "risk_all_pass": mem_proof.get("risk_all_pass"),
                        "risk_provenance": "VERIFIED_REUSE",
                    }
                    s.skip_reason = (
                        "Compatible verified risk evidence reused from ResearchMemory "
                        "(provenance=VERIFIED_REUSE). Risk PASS ≠ trading authorization."
                    )
                else:
                    s.status = "CANNOT_VERIFY"
                    s.risk_provenance = "NONE"
                    s.skip_reason = (
                        "Prior ResearchReport reuse did not include proven risk_check "
                        "evidence for this symbol."
                    )
            elif any(p.status in {"FAILED", "CANNOT_VERIFY"} for p in parents):
                s.status = "CANNOT_VERIFY"
                s.risk_provenance = "NONE"
                s.skip_reason = (
                    "Risk could not be fully evaluated because analysis prerequisites "
                    "were incomplete (e.g. entry not triggered) — no nested risk_check proof."
                )
            elif any(p.status == "COMPLETED" for p in parents):
                # Parent ran but no risk_check evidence → do NOT mark COMPLETED
                s.status = "CANNOT_VERIFY"
                s.risk_provenance = "NONE"
                s.skip_reason = (
                    f"Parent playbook `{parent_name}` completed without demonstrable "
                    "original risk_check execution for this symbol "
                    "(satisfied_by without proof is not enough)."
                )
            elif any(p.status == "SKIPPED" and p.reuse for p in parents):
                s.status = "CANNOT_VERIFY"
                s.risk_provenance = "NONE"
                s.skip_reason = (
                    "Workflow reused from memory but no verified risk_check evidence "
                    "was supplied for this symbol."
                )
            else:
                s.status = "CANNOT_VERIFY"
                s.risk_provenance = "NONE"
                s.skip_reason = "Risk step waiting on analysis/workflow evidence."

        # covered_by research bits
        cov = (s.params or {}).get("covered_by_step")
        if cov:
            parent = next((p for p in plan.steps if p.step_id == cov), None)
            if parent and parent.status == "COMPLETED":
                s.status = "COMPLETED"
                s.symbol = s.symbol or parent.symbol
                s.evidence_symbol = parent.evidence_symbol or parent.symbol
                s.symbol_resolution_source = (
                    s.symbol_resolution_source or parent.symbol_resolution_source
                )
            elif parent and parent.status == "FAILED":
                s.status = "FAILED"
                s.skip_reason = parent.skip_reason
            elif parent and parent.status == "CANNOT_VERIFY":
                s.status = "CANNOT_VERIFY"
                s.skip_reason = parent.skip_reason

        if s.intent == "compare" and s.status == "PLANNED":
            syms = list((s.params or {}).get("symbols") or s.requested_symbols or plan.symbols)
            if (s.params or {}).get("unsupported_ranking"):
                s.status = "CANNOT_VERIFY"
            elif len(syms) < 2 and not any(
                p.reuse or p.intent == "workflow" for p in plan.steps
            ):
                s.status = "CANNOT_VERIFY"
                s.skip_reason = (
                    s.skip_reason
                    or "Comparison needs two explicit symbols or a prior research report."
                )
            else:
                # Partial: underlying evidence may exist, but a completed side-by-side
                # comparison of all requested criteria is not claimed as VERIFIED.
                s.status = "CANNOT_VERIFY"
                s.skip_reason = s.skip_reason or (
                    "PARTIAL comparison only — individual verified findings may exist, "
                    "but a complete compatible comparison of all requested criteria was "
                    "not established this turn. Not a current trade eligibility result."
                )
                s.params = {
                    **(s.params or {}),
                    "semantic_status": "PARTIAL",
                    "verified": False,
                    "comparison_complete": False,
                }

    # Any still PLANNED without tool → CANNOT_VERIFY
    for s in plan.steps:
        if s.status == "PLANNED" and not s.tool_or_playbook:
            s.status = "CANNOT_VERIFY"
            s.skip_reason = s.skip_reason or "Step was not executed."

    return plan


def narrate_composite_header(plan: CompositeResearchPlan) -> str:
    """Beginner-facing task accounting — never claims COMPLETE if gaps remain."""
    lines: list[str] = []
    lines.append("### Composite research plan")
    lines.append(
        f"I treated your message as **{len(plan.requested_tasks)}** requested research task(s): "
        + ", ".join(f"`{t}`" for t in plan.requested_tasks)
        + "."
    )
    if plan.symbols:
        src = plan.symbol_resolution_source or "unresolved"
        lines.append(
            "Symbols in scope: "
            + ", ".join(f"**{s}**" for s in plan.symbols)
            + f" (resolution=`{src}`)."
        )
    elif plan.symbol_resolution_source == "workflow_selected":
        lines.append(
            "Symbols for some steps resolve from workflow-selected candidates after scan."
        )
    lines.append(f"Data mode: `{plan.data_mode}`.")
    lines.append("")
    lines.append("| Task | Symbol | Status | Detail |")
    lines.append("| --- | --- | --- | --- |")
    for s in plan.steps:
        detail = s.skip_reason or (
            f"tool `{s.tool_or_playbook}`" if s.tool_or_playbook else "—"
        )
        if s.reuse:
            detail = f"reused memory — {detail}"
        if s.risk_provenance and s.risk_provenance != "NONE":
            detail = f"provenance={s.risk_provenance}; {detail}"
        sym_cell = s.evidence_symbol or s.symbol or "—"
        if s.symbol_resolution_source:
            sym_cell = f"{sym_cell} (`{s.symbol_resolution_source}`)"
        lines.append(f"| `{s.intent}` | {sym_cell} | **{s.status}** | {detail} |")

    completed = sum(1 for s in plan.steps if s.status == "COMPLETED")
    gaps = [
        s
        for s in plan.steps
        if s.status in {"SKIPPED", "CANNOT_VERIFY", "FAILED"} and not s.reuse
    ]
    reused = [s for s in plan.steps if s.reuse]
    lines.append("")
    if gaps:
        lines.append(
            f"**Overall:** **PARTIAL** — {completed} step(s) completed; "
            f"{len(gaps)} requested item(s) unavailable, failed, or skipped with reasons above. "
            "This is **not** a VERIFIED trade recommendation."
        )
    elif reused and completed == 0:
        lines.append(
            "**Overall:** **PARTIAL** — reused prior research without re-running tools for every task."
        )
    else:
        lines.append(
            f"**Overall:** All {completed} planned executable accounting step(s) completed "
            "from trusted tools (still research-only; not live brokerage approval)."
        )
    lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def try_composite_plan(
    text: str,
    *,
    bound_symbol: Optional[str] = None,
    mode: str = "offline_fixture",
    clock_now: Optional[str] = None,
    memory_symbols: Optional[list[str]] = None,
    memory_can_reuse_workflow: bool = False,
    memory_report_id: Optional[str] = None,
) -> Optional[tuple[CompositeResearchPlan, list[PlannedAction]]]:
    """If this is a composite/special NL request, return plan + actions."""
    raw = normalize_intent_text(text or "")
    if is_forbidden_trading_action(raw):
        return None
    if not is_composite_request(raw) and not detect_requested_tasks(raw):
        return None
    # Still build for special singles even if is_composite_request is True only for those
    plan = build_composite_plan(
        text,
        bound_symbol=bound_symbol,
        mode=mode,
        clock_now=clock_now,
        memory_symbols=memory_symbols,
        memory_can_reuse_workflow=memory_can_reuse_workflow,
        memory_report_id=memory_report_id,
    )
    if plan is None:
        return None
    # If only educational single-task slipped through empty steps
    if not plan.steps:
        return None
    actions = plan_to_actions(plan)
    # Alert mutate with only SKIPPED → respond explaining
    if plan.requested_tasks == ["alert_mutate"] or (
        "alert_mutate" in plan.requested_tasks and not actions
    ):
        actions = [
            PlannedAction(
                kind="respond",
                draft_text=(
                    "I can **list** existing alerts (read-only). "
                    "Adding, resetting, or deleting alerts is **blocked** for the Agent — "
                    "use the Alerts screen if you need to change rules."
                ),
                params={
                    "request_kind": "alerts_refuse_mutate",
                    "semantic_status": "CANNOT_VERIFY",
                    "verified": False,
                    "composite_plan_id": plan.plan_id,
                },
                reasoning="composite_alert_mutate_refuse",
            )
        ]
    # Standalone / composite compare with no executable tools — honest partial respond
    if "compare" in plan.requested_tasks and not actions:
        compare_step = next((s for s in plan.steps if s.intent == "compare"), None)
        ranking = bool((compare_step.params or {}).get("unsupported_ranking")) if compare_step else False
        syms = list(plan.symbols)
        if ranking:
            draft = (
                "I can compare **compatible verified findings** (data dates, setups, sources) "
                "when evidence exists, but I do **not** produce AI rankings or subjective "
                "opportunity scores. Comparison status: **CANNOT_VERIFY** for unsupported ranking criteria."
            )
            sem = "CANNOT_VERIFY"
        elif len(syms) >= 2:
            draft = (
                f"Requested comparison of {', '.join(syms)}. "
                "Without a completed side-by-side of compatible verified evidence for every "
                "requested criterion this turn, status is **PARTIAL / CANNOT_VERIFY** — "
                "not a desk VERIFIED result and not current trade eligibility. "
                "Ask after a research report exists, or request analysis per symbol first."
            )
            sem = "PARTIAL"
        else:
            draft = (
                "Comparison needs two explicit symbols or a prior ResearchReport. "
                "Status: **CANNOT_VERIFY**."
            )
            sem = "CANNOT_VERIFY"
        actions = [
            PlannedAction(
                kind="respond",
                draft_text=draft,
                params={
                    "request_kind": "report_compare",
                    "semantic_status": sem,
                    "verified": False,
                    "requested_symbols": syms,
                    "composite_plan_id": plan.plan_id,
                    "comparison_complete": False,
                },
                reasoning="composite_compare_honest_partial",
            )
        ]
    return plan, actions


def _news_section_snapshot(
    *,
    requested_symbol: str,
    tool_input_symbol: Optional[str],
    step_status: str,
    skip_reason: Optional[str],
    pb: Optional[dict[str, Any]],
    evidence_refs: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Trusted per-symbol news evidence row (no LLM prose)."""
    req = str(requested_symbol or "").upper()
    tool_sym = str(tool_input_symbol or "").upper() or req
    sections = pb.get("sections") if isinstance(pb, dict) else None
    news = (
        sections.get("news")
        if isinstance(sections, dict) and isinstance(sections.get("news"), dict)
        else None
    )
    news_ok = bool(news.get("ok")) if news else False
    data = news.get("data") if news and isinstance(news.get("data"), dict) else {}
    items = data.get("items") or data.get("headlines") or data.get("results")
    item_count: Optional[int] = None
    if isinstance(items, list):
        item_count = len(items)
    elif isinstance(data.get("item_count"), int):
        item_count = int(data["item_count"])

    # Timestamps / freshness from tool payload only
    source_timestamps: dict[str, Any] = {}
    for key in ("as_of", "retrieved_at", "generated_at", "window_start", "window_end"):
        if data.get(key):
            source_timestamps[key] = data.get(key)
    latest_pub = None
    if isinstance(items, list):
        pubs = []
        for it in items:
            if not isinstance(it, dict):
                continue
            for pk in ("published_at", "pubDate", "published", "date"):
                if it.get(pk):
                    pubs.append(str(it[pk]))
                    break
        if pubs:
            latest_pub = max(pubs)
            source_timestamps["latest_published_at"] = latest_pub

    eids: list[str] = []
    if news and news.get("evidence_id"):
        eids.append(str(news["evidence_id"]))
    for eid in evidence_refs or []:
        if eid and eid not in eids:
            eids.append(str(eid))
    if isinstance(pb, dict):
        for ev in pb.get("evidence") or []:
            if isinstance(ev, dict) and ev.get("evidence_id"):
                eid = str(ev["evidence_id"])
                if eid not in eids:
                    eids.append(eid)

    empty_items = item_count == 0
    tool_ran = step_status in {"COMPLETED", "CANNOT_VERIFY", "FAILED"} or bool(pb)
    evidence_verified = bool(
        news_ok and not empty_items and step_status == "COMPLETED"
    )
    if step_status == "COMPLETED" and news_ok and empty_items:
        # Tool ran; no available headlines — not verified news evidence
        evidence_verified = False
        analysis_status = "CANNOT_VERIFY"
        evidence_verification_status = "UNAVAILABLE"
        completion_label = "news_check ran; no items available"
    elif step_status == "COMPLETED" and news_ok:
        analysis_status = "COMPLETED"
        evidence_verification_status = "VERIFIED_EVIDENCE"
        completion_label = "news_check completed"
    elif step_status == "COMPLETED" and not news_ok:
        analysis_status = "CANNOT_VERIFY"
        evidence_verification_status = "UNAVAILABLE"
        completion_label = "news_check unavailable"
    elif step_status in {"CANNOT_VERIFY", "FAILED", "SKIPPED"}:
        analysis_status = step_status
        evidence_verification_status = "UNAVAILABLE"
        completion_label = "news_check unavailable"
    else:
        analysis_status = step_status or "UNKNOWN"
        evidence_verification_status = "UNVERIFIED"
        completion_label = "news_check incomplete"

    missing: list[str] = []
    failure_reason = skip_reason
    if not news_ok:
        err = None
        if isinstance(data, dict):
            err = data.get("error") or data.get("message")
        missing.append(
            str(err or failure_reason or "News evidence unavailable for this symbol.")
        )
        failure_reason = failure_reason or (str(err) if err else "news_unavailable")
    elif empty_items:
        missing.append(
            "News tool ran; no headlines/SEC items available for this symbol/window."
        )
        failure_reason = failure_reason or "news_empty"

    freshness = {
        "data_mode": (pb or {}).get("data_mode") if isinstance(pb, dict) else None,
        "is_live_eligibility": False,
        "latest_published_at": latest_pub,
        "as_of": source_timestamps.get("as_of"),
    }

    return {
        "symbol": req,
        "requested_symbol": req,
        "tool_input_symbol": tool_sym,
        "tool_execution_status": step_status,
        "tool_status": "ok" if news_ok else "failed_or_unavailable",
        "news_ok": news_ok,
        "evidence_verified": evidence_verified,
        "evidence_verification_status": evidence_verification_status,
        "analysis_status": analysis_status,
        "status": analysis_status,
        "completion_label": completion_label,
        "source_timestamps": source_timestamps,
        "available_at": source_timestamps.get("as_of")
        or source_timestamps.get("retrieved_at"),
        "item_count": item_count,
        "evidence_ids": eids[:MAX_COMPOSITE_OPS * 4],
        "summary_evidence_ref": {
            "evidence_ids": eids[:8],
            "item_count": item_count,
            "supports": (news or {}).get("supports") if news else None,
            "is_trade_signal": False,
        },
        "missing_prerequisites": missing,
        "failure_reason": failure_reason,
        "freshness": freshness,
        "is_trade_signal": False,
        "tool_ran": tool_ran,
    }


def build_composite_news_memory_report(
    plan: Optional[CompositeResearchPlan],
    playbook_results: list[dict[str, Any]],
    *,
    tools_executed: Optional[list[Any]] = None,
) -> Optional[dict[str, Any]]:
    """Aggregate verified per-symbol news results for ResearchMemory.

    Never treats a successful batch/composite shell as proof every ticker has
    verified news evidence. Does not store LLM prose.
    """
    symbols_out: list[dict[str, Any]] = []
    all_eids: list[str] = []

    if plan is not None:
        news_steps = [s for s in plan.steps if s.intent == "news"]
        if not news_steps:
            return None
        for s in news_steps:
            req = str(s.symbol or "").upper()
            if not req:
                continue
            pb = _pb_for_step(s, playbook_results)
            tool_sym = s.evidence_symbol or (
                str((s.params or {}).get("symbol") or "").upper() or None
            )
            # Prefer actual tool-record params when available
            if tools_executed:
                for rec in tools_executed:
                    if getattr(rec, "name", None) != "research_summary":
                        continue
                    rp = getattr(rec, "params", None) or {}
                    if isinstance(rp, dict) and str(rp.get("symbol") or "").upper() == req:
                        tool_sym = str(rp.get("symbol") or "").upper()
                        break
            snap = _news_section_snapshot(
                requested_symbol=req,
                tool_input_symbol=tool_sym,
                step_status=str(s.status or "UNKNOWN"),
                skip_reason=s.skip_reason,
                pb=pb,
                evidence_refs=list(s.evidence_refs or []),
            )
            symbols_out.append(snap)
            for eid in snap.get("evidence_ids") or []:
                if eid not in all_eids:
                    all_eids.append(eid)
    else:
        # Standalone research_summary results (no composite plan)
        seen: set[str] = set()
        for pb in playbook_results:
            if not isinstance(pb, dict) or pb.get("playbook") != "research_summary":
                continue
            sym = str(pb.get("symbol") or "").upper()
            if not sym or sym in seen:
                continue
            seen.add(sym)
            sections = pb.get("sections") if isinstance(pb.get("sections"), dict) else {}
            news = sections.get("news") if isinstance(sections.get("news"), dict) else None
            if news is None and not pb.get("section_ok", {}).get("news"):
                # Still record when news was requested via default include_news
                pass
            st = str(pb.get("status") or "")
            news_ok = bool(news and news.get("ok"))
            if news_ok and st not in {"TOOL_ERROR", "CANNOT_VERIFY"}:
                step_st = "COMPLETED"
            elif st in {"TOOL_ERROR", "CANNOT_VERIFY"} or (news and not news.get("ok")):
                step_st = "CANNOT_VERIFY"
            else:
                step_st = "COMPLETED" if news_ok else "CANNOT_VERIFY"
            snap = _news_section_snapshot(
                requested_symbol=sym,
                tool_input_symbol=sym,
                step_status=step_st,
                skip_reason=None
                if news_ok
                else "News tool failed or returned no usable headlines/SEC items.",
                pb=pb,
            )
            symbols_out.append(snap)
            for eid in snap.get("evidence_ids") or []:
                if eid not in all_eids:
                    all_eids.append(eid)

    if not symbols_out:
        return None

    verified_n = sum(1 for s in symbols_out if s.get("evidence_verified"))
    completed_tool_n = sum(
        1 for s in symbols_out if s.get("tool_execution_status") == "COMPLETED"
    )
    unavailable_n = len(symbols_out) - verified_n
    if verified_n == len(symbols_out) and verified_n > 0:
        overall = "COMPLETED"
        verification_status = "NEWS_EVIDENCE_VERIFIED"
    elif verified_n > 0:
        overall = "PARTIAL"
        verification_status = "PARTIAL"
    elif completed_tool_n > 0 and unavailable_n > 0:
        overall = "PARTIAL"
        verification_status = "PARTIAL"
    else:
        overall = "CANNOT_VERIFY"
        verification_status = "CANNOT_VERIFY"

    data_mode = None
    clock_now = None
    if plan is not None:
        data_mode = plan.data_mode
        clock_now = getattr(plan, "clock_now", None)
    for pb in playbook_results:
        if isinstance(pb, dict):
            data_mode = data_mode or pb.get("data_mode")
            clock_now = clock_now or pb.get("clock_now") or pb.get("now")

    report_id = None
    if plan is not None:
        report_id = f"news_{plan.plan_id}"
    else:
        report_id = f"news_{uuid.uuid4().hex[:12]}"

    return {
        "playbook": "composite_news_research",
        "report_id": report_id,
        "status": overall,
        "overall_status": overall,
        "verification_status": verification_status,
        "data_mode": data_mode,
        "clock_now": clock_now,
        "symbols": symbols_out,
        "selected_symbols": [str(s["symbol"]).upper() for s in symbols_out],
        "counts": {
            "requested": len(symbols_out),
            "tool_completed": completed_tool_n,
            "evidence_verified": verified_n,
            "unavailable": unavailable_n,
        },
        "composite_plan_id": plan.plan_id if plan is not None else None,
        "evidence": [{"evidence_id": eid} for eid in all_eids[:MAX_EVIDENCE_CAP]],
        "note": (
            "Per-symbol news evidence snapshot. Successful composite accounting "
            "does not imply every ticker has verified headlines. Not a trade signal."
        ),
        # News context is never a desk VERIFIED trade badge.
        "force_unverified": True,
        "is_trade_signal": False,
    }


# Cap evidence rows on the aggregate report (local to this module)
MAX_EVIDENCE_CAP = 64
