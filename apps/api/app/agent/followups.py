"""Phase 7.3B — natural follow-ups over trusted ResearchMemory.

Decisions: ANSWER_FROM_MEMORY | NEW_RESEARCH_REQUIRED | CANNOT_VERIFY | CLARIFICATION_REQUIRED
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

from .llm.base import PlannedAction
from .llm.intent import (
    _KNOWN_SYMBOLS,
    extract_symbol,
    is_current_entry_request,
    normalize_intent_text,
    requested_freshness,
)
from .research_memory import ResearchEpisode, ResearchMemory

# --- Intent patterns (follow-ups) ---
_WHY_COMPLETED_RE = re.compile(
    r"\b("
    r"why\b.{0,80}\b(only|completed|complete|finished|partial)|"
    r"why\b.{0,40}\b(was|were)\b.{0,40}\b(completed|complete|finished)|"
    r"why\b.{0,40}\bonly\b"
    r")\b",
    re.I | re.S,
)
_MISSING_RE = re.compile(
    r"\b("
    r"what('?s|\s+is|\s+are)?\s+missing|"
    r"what\s+was\s+missing|"
    r"missing\s+(for|from|on|evidence|prereq)|"
    r"could\s+not\s+be\s+verified|"
    r"what\s+(could|did)\s+not\s+(complete|finish)|"
    r"what\s+failed|"
    r"other\s+two|remaining\s+(two|symbols|stocks)"
    r")\b",
    re.I,
)
_COMPARE_SETUPS_RE = re.compile(
    r"\b("
    r"compare\b.{0,60}\b(scanner\s+)?setups?|"
    r"compare\b.{0,40}\b(their|these|those|the)|"
    r"scanner\s+setups?\b|"
    r"(their|these|those)\s+scanner\s+setups?"
    r")\b",
    re.I | re.S,
)
_THOSE_STOCKS_RE = re.compile(
    r"\b("
    r"those\s+stocks?|these\s+stocks?|them\b|"
    r"those\b|these\b|"
    r"tell\s+me\s+more\s+about\s+(those|them|these)|"
    r"the\s+(three|selected)\s+stocks?|"
    r"what\s+about\s+(the\s+)?(others?|rest|remaining)|"
    r"the\s+(others?|rest|remaining(?:\s+stocks?)?)"
    r")\b",
    re.I,
)
_OTHER_TWO_RE = re.compile(
    r"\b("
    r"the\s+other\s+two|other\s+two|"
    r"remaining\s+(two|ones?|stocks?|symbols?)|"
    r"the\s+remaining\s+stocks?"
    r")\b",
    re.I,
)
_INCOMPLETE_STOCKS_RE = re.compile(
    r"\b("
    r"the\s+incomplete\s+stocks|"
    r"incomplete\s+stocks|"
    r"what\s+about\s+(the\s+)?incomplete"
    r")\b",
    re.I,
)
_COMPLETED_ONE_RE = re.compile(
    r"\b("
    r"the\s+completed\s+(one|stock|symbol)|"
    r"the\s+one\s+that\s+(finished|completed)|"
    r"only\s+completed|"
    r"completed\s+stock"
    r")\b",
    re.I,
)
_INCOMPLETE_ONE_RE = re.compile(
    r"\b("
    r"the\s+incomplete\s+(one|stock|symbol)|"
    r"incomplete\s+stock\b|"
    r"the\s+partial\s+(one|stock)"
    r")\b",
    re.I,
)
_WAITING_STOCK_RE = re.compile(
    r"\b("
    r"the\s+waiting\s+(one|stock|symbol)|"
    r"waiting\s+stock|"
    r"stocks?\s+still\s+waiting|"
    r"entry\s+waiting"
    r")\b",
    re.I,
)
_FIRST_ONE_RE = re.compile(r"\bthe\s+first\s+(one|stock|symbol)\b", re.I)
_SECOND_ONE_RE = re.compile(
    r"\b("
    r"the\s+second\s+(one|stock|symbol)|"
    r"what\s+about\s+(the\s+)?second\s+(one|stock|symbol)|"
    r"second\s+stock"
    r")\b",
    re.I,
)
_LAST_ONE_RE = re.compile(r"\bthe\s+last\s+(one|stock|symbol)\b", re.I)
_BOTH_RE = re.compile(r"\b(both(?:\s+(?:of\s+them|stocks?|symbols?))?)\b", re.I)
_NEWS_COMPLETED_RE = re.compile(
    r"\b("
    r"which\s+(news\s+)?checks?\s+completed|"
    r"which\s+news\s+(checks?|results?|symbols?|stocks?)?\s*(completed|finished|succeeded)|"
    r"which\s+(stocks?|symbols?)\s+(had|have|got)\s+news|"
    r"which\s+stocks?\s+had\s+news\s+available|"
    r"news\s+checks?\s+completed|"
    r"what\s+news\s+checks?\s+completed|"
    r"which\s+of\s+(these|those)\s+news"
    r")\b",
    re.I,
)
_COMPARE_NEWS_RE = re.compile(
    r"\b("
    r"compare\b.{0,80}\bnews|"
    r"compare\b.{0,40}\b(those|these|their)\s+news|"
    r"news\s+(findings?|results?|checks?)\b.{0,40}\bcompar|"
    r"compare\s+those\s+news|"
    r"explain\s+the\s+differences|"
    r"differences?\s+simply|"
    r"what\s+(are|were)\s+the\s+differences"
    r")\b",
    re.I | re.S,
)
_MISSING_INFO_STOCK_RE = re.compile(
    r"\b("
    r"which\s+stock\s+had\s+missing|"
    r"which\s+(stock|symbol)\s+(is|was)\s+missing|"
    r"which\s+.+\bmissing\s+information|"
    r"stock\s+had\s+missing\s+information"
    r")\b",
    re.I,
)
_NEWS_FAILED_RE = re.compile(
    r"\b("
    r"what\s+failed|"
    r"what\s+(is|was)\s+missing\s+for\s+(the\s+)?others?|"
    r"missing\s+for\s+(the\s+)?others?|"
    r"unavailable\s+news|"
    r"tell\s+me\s+more\s+about\s+(the\s+)?unavailable\s+news|"
    r"what\s+about\s+(the\s+)?unavailable"
    r")\b",
    re.I,
)
_NEWS_CURRENT_RE = re.compile(
    r"\b("
    r"which\s+of\s+(these|those)\s+results?\s+is\s+current|"
    r"(are|is)\s+(these|those|this|the)\s+news\s+(results?\s+)?current|"
    r"current\s+news\s+results?"
    r")\b",
    re.I,
)
_IT_PRONOUN_RE = re.compile(
    r"\b(it|that\s+stock|this\s+stock|that\s+one|this\s+one|that|this)\b",
    re.I,
)
# Natural explanation / pronoun follow-ups that must hit ResearchMemory
_EXPLAIN_REFERENT_RE = re.compile(
    r"\b("
    r"tell\s+me\s+(more\s+)?about\s+(it|that|this|them|those|these|"
    r"the\s+completed|the\s+incomplete|the\s+waiting|the\s+first|the\s+last)|"
    r"tell\s+me\s+more\s+about\s+(those|them|these|it|that)|"
    r"explain\s+(it|that|this|them|those|these)\b|"
    r"what\s+happened\s+to\s+(it|that|this|them|those)|"
    r"what\s+about\s+(it|that|this|them|those|these|"
    r"the\s+completed|the\s+incomplete|the\s+waiting|the\s+first|the\s+last)|"
    r"why\s+did\s+it\s+(fail|stop|stall|miss)|"
    r"why\s+was\s+it\s+(completed|finished|partial)"
    r")\b",
    re.I,
)
# Entry/ORB explanation — must NOT be stolen by ResearchMemory summarize
_ENTRY_EXPLAIN_RE = re.compile(
    r"\b("
    r"why\s+did\s+it\s+trigger|"
    r"why\s+(did\s+)?(the\s+)?(orb|entry)\b|"
    r"why\s+(did\s+)?(orb|entry)\s+trigger|"
    r"explain\s+why\s+conditions|"
    r"why\s+conditions\s+passed|"
    r"conditions\s+passed\s+for\s+that|"
    r"why\s+orb\s+triggered"
    r")\b",
    re.I,
)
_STRUCTURAL_REF_RE = re.compile(
    r"\b("
    r"the\s+completed\s+(one|stock|symbol)|"
    r"the\s+incomplete\s+(one|stock|symbol|stocks)|"
    r"the\s+waiting\s+(one|stock|symbol|stocks)|"
    r"the\s+remaining\s+stocks?|"
    r"the\s+other\s+two|"
    r"both\s+stocks?"
    r")\b",
    re.I,
)
# Explicit NEW execution — must beat ResearchMemory referent / "tell me" follow-ups.
# Keep separate from prior-report questions ("explain my previous scan").
_SCAN_AGAIN_RE = re.compile(
    r"\b("
    r"scan\s+again|fresh\s+(scan|run)|re-?scan|new\s+(scan|market\s+scan)|"
    r"run\s+(a\s+)?(fresh\s+)?(scan|scanner|workflow)(?:\s+again)?|"
    r"run\s+(a\s+)?(new\s+)?market\s+scan|"
    r"refresh\s+(the\s+)?(scan|scanner|market\s+scan|research|report)|"
    r"scan\s+(the\s+)?market|"
    r"market\s+scan|"
    r"scan\s+using\b|"
    r"using\s+(the\s+)?latest\s+available\s+data|"
    r"latest\s+available\s+(market\s+)?data|"
    r"find\s+stocks?\s+worth\s+research(?:ing)?|"
    r"stocks?\s+worth\s+(further\s+)?research(?:ing)?|"
    r"analyze\s+(the\s+)?latest\s+available\s+market|"
    r"scan\s+and\s+(analy[sz]e|explain)"
    r")\b",
    re.I,
)
_PREVIOUS_REPORT_QUESTION_RE = re.compile(
    r"\b("
    r"(my\s+|the\s+)?previous\s+(market\s+)?(scan|report|research)|"
    r"(my\s+|the\s+)?prior\s+(market\s+)?(scan|report)|"
    r"explain\s+(my\s+|the\s+)?(previous|prior|last)\s+(market\s+)?(scan|report)|"
    r"explain\s+the\s+scan\s+you\s+(just\s+)?ran|"
    r"from\s+(that|the|my)\s+(saved\s+)?(research\s+)?report|"
    r"selected\s+earlier|"
    r"you\s+selected\s+earlier|"
    r"stocks?\s+you\s+selected"
    r")\b",
    re.I,
)
_ANALYZE_INSTEAD_RE = re.compile(
    r"\b("
    r"(analy[sz]e|switch\s+to|look\s+at)\s+\$?[A-Za-z]{1,5}\s+instead|"
    r"switch\s+to\s+\$?[A-Za-z]{1,5}|"
    r"analy[sz]e\s+\$?[A-Za-z]{1,5}\b"
    r")\b",
    re.I,
)
# Questions about an existing report — not a command to re-scan
_REPORT_QUESTION_RE = re.compile(
    r"\b(why|what|which|how|compare|tell|missing|completed|partial|setup|"
    r"about|others?|rest|remaining|explain|date|fingerprint|confirm|"
    r"strategy|evaluated|strongest|findings?)\b",
    re.I,
)
_SCANNER_DATE_RE = re.compile(
    r"\b("
    r"(scanner|scan)\s+(date|as[- ]?of|session|day)|"
    r"what\s+was\s+the\s+scanner\s+date|"
    r"when\s+(was|did)\s+(the\s+)?(scan|scanner)"
    r")\b",
    re.I,
)
_THESIS_CONFIRM_RE = re.compile(
    r"\b("
    r"(scanner\s+)?thesis\s+(get\s+)?confirm|"
    r"confirm(ed|s)?\s+(its\s+|the\s+)?scanner|"
    r"did\s+(that|it|any).{0,40}confirm|"
    r"any\s+scanner\s+thesis"
    r")\b",
    re.I | re.S,
)
_STRATEGY_SETUP_RE = re.compile(
    r"\b("
    r"which\s+(strategy|setup)\s+(did|was)|"
    r"what\s+(strategy|setup)\s+(did|was)|"
    r"setup\s+was\s+evaluated|"
    r"strategy\s+did\s+\w+\s+actually|"
    r"actually\s+have\s+analyzed|"
    r"analyzed\s+(with|using)|"
    r"analysis\s+setup"
    r")\b",
    re.I,
)
_STRONG_SCANNER_RE = re.compile(
    r"\b("
    r"strongest\s+scanner|"
    r"best\s+scanner\s+setup|"
    r"which.{0,40}strongest"
    r")\b",
    re.I | re.S,
)
_FINGERPRINT_RE = re.compile(r"\bfingerprint\b", re.I)
_RISK_BUY_RE = re.compile(
    r"\b(risk\b.{0,40}\bbuy\s+signal|buy\s+signal.{0,40}\brisk|was\s+risk\s+a\s+buy)\b",
    re.I | re.S,
)
_NOT_SELECTED_RE = re.compile(
    r"\b(not\s+selected|weren'?t\s+selected|which\s+symbols\s+were\s+not)\b",
    re.I,
)
_WHY_SELECTED_RE = re.compile(
    r"\b("
    r"why\s+(was|were)\s+\$?[A-Za-z]{1,5}\s+selected|"
    r"why\s+was\s+\w+\s+selected|"
    r"why\s+(did\s+you\s+)?select|"
    r"why\s+.{0,40}?\s+selected|"
    r"selection\s+reason|"
    r"how\s+(were|was)\s+.{0,40}?\s+selected"
    r")\b",
    re.I | re.S,
)
_EXPLAIN_FINDINGS_RE = re.compile(
    r"\b("
    r"explain\s+(those|these|their|the)\s+scanner|"
    r"scanner\s+findings|"
    r"explain\s+those\s+stocks"
    r")\b",
    re.I,
)
_LIVE_ABOUT_REPORT_RE = re.compile(
    r"\b("
    r"which\s+of\s+(these|those|them).{0,60}\blive\b|"
    r"\blive\s+setups?\b|"
    r"current\s+(market\s+)?opportunity|"
    r"still\s+valid\s+today|"
    r"orb\s+still\s+valid|"
    r"is\s+this\s+a\s+current"
    r")\b",
    re.I | re.S,
)
_BARE_FOCUS_RE = re.compile(
    r"^\s*("
    r"those(\s+stocks?)?|these(\s+stocks?)?|them|"
    r"the\s+first\s+(one|stock|symbol)|the\s+last\s+(one|stock|symbol)|"
    r"both(\s+(of\s+them|stocks?|symbols?))?|"
    r"the\s+(others?|rest|remaining(?:\s+stocks?)?)|"
    r"the\s+completed\s+(one|stock|symbol)|"
    r"the\s+incomplete\s+(one|stock|symbol|stocks)|"
    r"the\s+waiting\s+(one|stock|symbol|stocks)|"
    r"incomplete\s+stocks?|"
    r"completed\s+stock|"
    r"waiting\s+stock|"
    r"what\s+about\s+(the\s+)?(others?|rest|incomplete|completed|waiting)|"
    r"tell\s+me\s+about\s+(it|that|this|them|those)|"
    r"explain\s+(it|that|this)"
    r")\s*[.?!]?\s*$",
    re.I,
)


@dataclass
class FollowupDecision:
    decision: str  # ANSWER_FROM_MEMORY | NEW_RESEARCH_REQUIRED | CANNOT_VERIFY | CLARIFICATION_REQUIRED
    intent: str
    draft_markdown: str
    episode_id: Optional[str] = None
    report_id: Optional[str] = None
    symbols: list[str] | None = None
    params: dict[str, Any] | None = None
    warnings: list[str] | None = None


def _status_of(sec: dict[str, Any]) -> str:
    return str(
        sec.get("analysis_status")
        or sec.get("tool_chain_status")
        or sec.get("status")
        or "UNKNOWN"
    ).upper()


def _is_completed(sec: dict[str, Any]) -> bool:
    st = _status_of(sec)
    if st in {"COMPLETED", "CONDITIONS_MET", "ANALYSIS_TOOLS_COMPLETED"}:
        return True
    # Composite news rows: verified evidence counts as completed news check
    if sec.get("evidence_verified") is True and st not in {
        "CANNOT_VERIFY",
        "FAILED",
        "SKIPPED",
        "UNAVAILABLE",
    }:
        return True
    return False


def _is_news_episode(ep: Optional[ResearchEpisode]) -> bool:
    if ep is None:
        return False
    if ep.playbook in {"composite_news_research", "research_summary"}:
        return True
    for sec in _sections(ep):
        if "news_ok" in sec or str(sec.get("completion_label") or "").startswith("news_"):
            return True
    return False


def extract_all_known_symbols(
    text: str, *, candidate_symbols: Optional[list[str]] = None
) -> list[str]:
    """All known tickers named in text (order preserved). Unlike extract_symbol (first only)."""
    raw = normalize_intent_text(text or "")
    known = set(_KNOWN_SYMBOLS) | {
        str(s).upper() for s in (candidate_symbols or []) if s
    }
    out: list[str] = []
    for tok in re.findall(r"\b([A-Za-z]{1,5})\b", raw.upper()):
        if tok in known and tok not in out:
            out.append(tok)
    return out


def resolve_news_compare_symbols(
    text: str,
    memory: ResearchMemory,
    ep: ResearchEpisode,
    *,
    bound_symbol: Optional[str] = None,
) -> tuple[list[str], Optional[str]]:
    """Requested comparison scope: every explicit ticker, else full report selection.

    Never silently shrinks to the first extracted ticker when multiple are named.
    """
    raw = normalize_intent_text(text or "")
    known = set(ep.selected_symbols) | set(memory.candidate_symbols()) | set(_KNOWN_SYMBOLS)
    named = extract_all_known_symbols(raw, candidate_symbols=list(known))
    # Drop pronoun/stopword false positives
    stop = {
        "THEM",
        "THIS",
        "THAT",
        "BOTH",
        "REST",
        "OTHER",
        "OTHERS",
        "ONES",
        "ONE",
        "STOCK",
        "STOCKS",
        "IT",
        "AND",
        "FOR",
        "THE",
        "ONLY",
        "USING",
        "WITH",
    }
    named = [s for s in named if s not in stop]
    if named:
        # Explicit override: every named ticker stays in scope (never first-only).
        return named, None
    # Structural / those / these / differences — always the full news report
    # selection. Do NOT reuse resolve_reference discourse focus (e.g. after
    # "which stock had missing" narrowed to JPM); comparison must retain every
    # selected symbol, including unavailable rows.
    selected = list(ep.selected_symbols) or [
        str(s.get("symbol") or "").upper() for s in _sections(ep) if s.get("symbol")
    ]
    if selected:
        return selected, None
    # Last resort: memory candidates (still multi-symbol when available)
    focus = list(memory.candidate_symbols())
    if focus:
        return focus, None
    if bound_symbol:
        return [bound_symbol.upper()], None
    return [], "no_news_symbols_for_compare"


def _is_waiting(sec: dict[str, Any]) -> bool:
    entry = sec.get("entry") if isinstance(sec.get("entry"), dict) else {}
    est = str(entry.get("status") or "").lower()
    if est in {"waiting", "not_triggered", "pending"}:
        return True
    miss = sec.get("missing_prerequisites") or []
    if isinstance(miss, list) and any(
        "waiting" in str(m).lower() or "entry_not_triggered" in str(m).lower() for m in miss
    ):
        return True
    return False


def _sections(ep: ResearchEpisode) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for sec in ep.report.get("symbols") or []:
        if isinstance(sec, dict) and sec.get("symbol"):
            out.append(sec)
    return out


def _narrow_focus(memory: ResearchMemory, symbols: list[str]) -> None:
    """After resolving a singular structural/pronoun referent, tighten discourse focus."""
    cleaned = [str(s).upper() for s in symbols if s]
    if not cleaned:
        return
    memory.focus.focus_symbols = list(cleaned)
    memory.focus.primary_symbol = cleaned[0] if len(cleaned) == 1 else None


def _focus_is_singular(memory: ResearchMemory) -> bool:
    focus = list(memory.focus.focus_symbols or [])
    return len(focus) == 1 or (
        bool(memory.focus.primary_symbol)
        and memory.focus.last_user_intent
        in {
            "report_summarize_focus",
            "report_why_status",
            "report_missing",
            "report_strategy_setup",
        }
        and len(focus) <= 1
    )


def resolve_reference(
    text: str,
    memory: ResearchMemory,
    *,
    bound_symbol: Optional[str] = None,
) -> tuple[Optional[list[str]], Optional[str]]:
    """Return (symbols, ambiguity_reason). symbols=None + reason → clarify."""
    raw = normalize_intent_text(text or "")
    ep = memory.active_workflow_episode(require_fresh=True)
    focus = list(memory.candidate_symbols())
    candidates = focus or (list(ep.selected_symbols) if ep else [])

    # Explicit ticker (including episode symbols)
    known = set(candidates)
    known |= {
        "TSLA",
        "NVDA",
        "AAPL",
        "MSFT",
        "AMZN",
        "META",
        "GOOGL",
        "AMD",
        "NFLX",
        "JPM",
        "BAC",
        "XOM",
        "KO",
        "GE",
        "HD",
        "MS",
        "BLK",
        "RCL",
        "BA",
        "DIS",
        "INTC",
    }
    # Pronoun / ordinal / plural references first — avoid mistaking THEM/THIS as tickers
    _ref_stop = {
        "THEM",
        "THIS",
        "THAT",
        "BOTH",
        "REST",
        "OTHER",
        "OTHERS",
        "ONES",
        "ONE",
        "STOCK",
        "STOCKS",
        "IT",
    }

    # Singular structural refs before plural "other/remaining" buckets
    if _COMPLETED_ONE_RE.search(raw):
        if not ep:
            return None, "no_active_research_report"
        completed = [
            str(s["symbol"]).upper() for s in _sections(ep) if _is_completed(s)
        ]
        if len(completed) == 1:
            return completed, None
        if len(completed) == 0:
            return None, "no_completed_symbol_in_report"
        return None, "multiple_completed_symbols"

    if _INCOMPLETE_ONE_RE.search(raw):
        if not ep:
            return None, "no_active_research_report"
        incomplete = [
            str(s["symbol"]).upper() for s in _sections(ep) if not _is_completed(s)
        ]
        if len(incomplete) == 1:
            return incomplete, None
        if len(incomplete) == 0:
            return None, "no_incomplete_symbols"
        return None, "multiple_incomplete_symbols"

    if _WAITING_STOCK_RE.search(raw):
        if not ep:
            return None, "no_active_research_report"
        waiting = [
            str(s["symbol"]).upper() for s in _sections(ep) if _is_waiting(s)
        ]
        if len(waiting) == 1:
            return waiting, None
        if len(waiting) == 0:
            return None, "no_waiting_symbol_in_report"
        if re.search(r"\bwaiting\s+stocks\b|\bstocks?\s+still\s+waiting\b", raw, re.I):
            return waiting, None
        return None, "multiple_waiting_symbols"

    if _INCOMPLETE_STOCKS_RE.search(raw) or re.search(
        r"\bincomplete\s+stocks\b", raw, re.I
    ):
        if not ep:
            return None, "no_active_research_report"
        incomplete = [
            str(s["symbol"]).upper() for s in _sections(ep) if not _is_completed(s)
        ]
        if incomplete:
            return incomplete, None
        return None, "no_incomplete_symbols"

    if _OTHER_TWO_RE.search(raw) or (
        (_MISSING_RE.search(raw) or _NEWS_FAILED_RE.search(raw))
        and re.search(r"\bothers?\b|\bremaining\b", raw, re.I)
    ):
        if not ep:
            return None, "no_active_research_report"
        secs = _sections(ep)
        completed = [str(s["symbol"]).upper() for s in secs if _is_completed(s)]
        selected = [str(s["symbol"]).upper() for s in secs] or list(ep.selected_symbols)
        others = [s for s in selected if s not in completed]
        if len(others) >= 1:
            return others, None
        if selected and len(completed) == len(selected):
            return [], "all_symbols_complete_no_others"
        return None, "could_not_resolve_other_symbols"

    # Ordinals / both use the ResearchReport selection order (not a narrowed discourse focus)
    report_order = (
        list(ep.selected_symbols)
        if ep and ep.selected_symbols
        else list(candidates)
    )

    if _FIRST_ONE_RE.search(raw):
        if report_order:
            return [report_order[0]], None
        return None, "no_focus_symbols"

    if _SECOND_ONE_RE.search(raw):
        if len(report_order) >= 2:
            return [report_order[1]], None
        if len(report_order) == 1:
            return None, "no_second_symbol_in_report"
        return None, "no_focus_symbols"

    if _LAST_ONE_RE.search(raw):
        if report_order:
            return [report_order[-1]], None
        return None, "no_focus_symbols"

    if _BOTH_RE.search(raw):
        both_pool = report_order if len(report_order) >= 2 else list(candidates)
        if len(both_pool) == 2:
            return list(both_pool), None
        if len(both_pool) > 2:
            return None, "ambiguous_both_more_than_two_symbols"
        if len(both_pool) == 1:
            return None, "ambiguous_both_only_one_symbol"
        return None, "no_focus_symbols"

    if _THOSE_STOCKS_RE.search(raw):
        # "others/rest/remaining" → non-completed when available
        if re.search(r"\b(others?|rest|remaining)\b", raw, re.I) and ep:
            selected = [str(s["symbol"]).upper() for s in _sections(ep)] or list(
                ep.selected_symbols
            )
            completed = [
                str(s["symbol"]).upper() for s in _sections(ep) if _is_completed(s)
            ]
            others = [s for s in selected if s not in completed]
            if others:
                return others, None
            if selected and len(completed) == len(selected):
                return [], "all_symbols_complete_no_others"
        if len(candidates) >= 1:
            return list(candidates), None
        return None, "no_focus_symbols"

    if _IT_PRONOUN_RE.search(raw) or _EXPLAIN_REFERENT_RE.search(raw):
        if bound_symbol:
            return [bound_symbol.upper()], None
        if len(candidates) == 1:
            return [candidates[0]], None
        # Singular discourse focus from a prior resolved follow-up
        if memory.focus.primary_symbol and _focus_is_singular(memory):
            return [memory.focus.primary_symbol], None
        if memory.focus.primary_symbol and len(memory.focus.focus_symbols or []) == 1:
            return [memory.focus.primary_symbol], None
        # Prefer single completed symbol for completion / failure asks
        if ep:
            completed = [
                str(s["symbol"]).upper() for s in _sections(ep) if _is_completed(s)
            ]
            if len(completed) == 1 and (
                _WHY_COMPLETED_RE.search(raw)
                or _STRATEGY_SETUP_RE.search(raw)
                or re.search(r"\b(fail|failed|finished|completed|partial)\b", raw, re.I)
            ):
                return completed, None
        if len(candidates) > 1:
            return None, "ambiguous_pronoun_multiple_symbols"
        return None, "ambiguous_pronoun_no_symbol"

    # "Tell me about XOM" / "explain BAC" — explicit override after structural refs
    about_sym = _tell_about_explicit_symbol(raw)
    if about_sym:
        return [about_sym], None

    # Explicit ticker(s) after structural refs — keep ALL named tickers (Phase 7.4J).
    # extract_symbol() returns only the first match and caused BAC-only news compares.
    explicits = [
        s
        for s in extract_all_known_symbols(raw, candidate_symbols=list(known))
        if s not in _ref_stop
    ]
    if explicits:
        return explicits, None

    return [], None


def _tell_about_explicit_symbol(raw: str) -> Optional[str]:
    """Detect bare 'tell me about XOM' / 'explain BAC' overrides.

    Requires the ticker to be the sole object of the ask so educational
    phrases like 'Explain risk PASS' are not mistaken for a symbol.
    """
    m = re.search(
        r"^(?:tell\s+me\s+(?:more\s+)?about|explain|what\s+about)\s+\$?([A-Za-z]{1,5})"
        r"(?:\s+(?:please|thanks|thank\s+you))?\s*[.?!]?\s*$",
        raw,
        re.I,
    )
    if not m:
        return None
    sym = m.group(1).upper()
    if sym in {
        "IT",
        "THAT",
        "THIS",
        "THEM",
        "THOSE",
        "THESE",
        "BOTH",
        "STOCK",
        "STOCKS",
        "ABOUT",
        "THE",
        "ONE",
        "RISK",
        "PASS",
        "FAIL",
        "ORB",
        "ENTRY",
        "SETUP",
        "PRICE",
        "STOP",
        "BUY",
        "SELL",
        "LONG",
        "SHORT",
        "TRADE",
        "SCAN",
        "NEWS",
        "WHY",
        "HOW",
        "WHAT",
        "LIVE",
        "DATA",
        "BARS",
        "MODE",
        "SCORE",
        "MISS",
        "REST",
        "LAST",
        "FIRST",
    }:
        return None
    return sym


def _fmt_missing(sec: dict[str, Any]) -> list[str]:
    missing = sec.get("missing_prerequisites") or sec.get("missing") or []
    if isinstance(missing, list):
        return [str(m) for m in missing if m]
    return []


def answer_news_completion(ep: ResearchEpisode) -> str:
    """Which news checks completed / had available evidence — memory only."""
    secs = _sections(ep)
    completed = [s for s in secs if _is_completed(s)]
    incomplete = [s for s in secs if not _is_completed(s)]
    lines: list[str] = []
    if completed and not incomplete:
        names = ", ".join(str(s.get("symbol") or "").upper() for s in completed)
        lines.append(
            f"**Bottom line:** News checks with verified evidence completed for **{names}**."
        )
    elif completed:
        cnames = ", ".join(str(s.get("symbol") or "").upper() for s in completed)
        inames = ", ".join(str(s.get("symbol") or "").upper() for s in incomplete)
        lines.append(
            f"**Bottom line:** News evidence verified for **{cnames}**. "
            f"Unavailable or incomplete for **{inames}**."
        )
    else:
        lines.append(
            "**Bottom line:** No symbol in this news report has verified news evidence yet."
        )
    lines.append("")
    lines.append(
        f"**Overall report status:** `{ep.overall_status or ep.report.get('overall_status') or 'n/a'}` "
        f"(tool completion ≠ current trade entry)."
    )
    lines.append(f"**Report:** `{ep.report_id or ep.episode_id}` · playbook `{ep.playbook}`")
    if ep.data_mode:
        lines.append(f"**Data mode:** `{ep.data_mode}` (not live brokerage eligibility).")
    lines.append("")
    for s in secs:
        sym = str(s.get("symbol") or "").upper()
        lines.append(f"### {sym}")
        lines.append(f"- Requested ticker: `{s.get('requested_symbol') or sym}`")
        lines.append(
            f"- Tool input ticker: `{s.get('tool_input_symbol') or sym}`"
        )
        lines.append(
            f"- Tool execution status: **{s.get('tool_execution_status') or _status_of(s)}**"
        )
        lines.append(
            f"- Evidence verification: **{s.get('evidence_verification_status') or ('VERIFIED_EVIDENCE' if s.get('evidence_verified') else 'UNAVAILABLE')}**"
        )
        label = s.get("completion_label")
        if label:
            lines.append(f"- Completion label: {label}")
        ts = s.get("source_timestamps") if isinstance(s.get("source_timestamps"), dict) else {}
        if ts.get("latest_published_at") or ts.get("as_of"):
            lines.append(
                f"- Source timestamps: as_of=`{ts.get('as_of') or 'n/a'}` · "
                f"latest_published=`{ts.get('latest_published_at') or 'n/a'}`"
            )
        if s.get("item_count") is not None:
            lines.append(f"- Item count recorded: `{s.get('item_count')}`")
        refs = (s.get("summary_evidence_ref") or {}).get("evidence_ids") or s.get(
            "evidence_ids"
        ) or []
        if refs:
            lines.append(f"- Evidence refs: {', '.join(str(x) for x in refs[:6])}")
        miss = _fmt_missing(s)
        if miss:
            lines.append(f"- Missing / failure: {'; '.join(miss)}")
        lines.append("- News is **context only** — not a current trading entry.")
        lines.append("")
    lines.append(
        "*Source: trusted ResearchMemory (news tools were **not** re-run for this answer).*"
    )
    return "\n".join(lines).strip()


def build_news_compare_accounting(
    ep: ResearchEpisode, symbols: Optional[list[str]] = None
) -> dict[str, Any]:
    """Per-requested-symbol news comparison rows — never drop a requested ticker."""
    requested = [str(s).upper() for s in (symbols or ep.selected_symbols or []) if s]
    if not requested:
        requested = [
            str(s.get("symbol") or "").upper() for s in _sections(ep) if s.get("symbol")
        ]
    # De-dupe preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for s in requested:
        if s and s not in seen:
            seen.add(s)
            ordered.append(s)

    rows: list[dict[str, Any]] = []
    for sym in ordered:
        sec = ep.symbol_section(sym)
        if sec is None:
            rows.append(
                {
                    "symbol": sym,
                    "requested_symbol": sym,
                    "in_report": False,
                    "tool_execution_status": "MISSING",
                    "evidence_verification_status": "UNAVAILABLE",
                    "evidence_verified": False,
                    "item_count": None,
                    "latest_published_at": None,
                    "as_of": None,
                    "missing_reason": (
                        f"{sym} was requested for comparison but is not present "
                        "in the saved news ResearchMemory episode."
                    ),
                }
            )
            continue
        ts = sec.get("source_timestamps") if isinstance(sec.get("source_timestamps"), dict) else {}
        miss = _fmt_missing(sec)
        reason = sec.get("failure_reason") or ("; ".join(miss) if miss else None)
        verified = bool(sec.get("evidence_verified")) or (
            _is_completed(sec) and sec.get("evidence_verification_status") == "VERIFIED_EVIDENCE"
        )
        rows.append(
            {
                "symbol": sym,
                "requested_symbol": str(sec.get("requested_symbol") or sym).upper(),
                "tool_input_symbol": str(sec.get("tool_input_symbol") or sym).upper(),
                "in_report": True,
                "tool_execution_status": sec.get("tool_execution_status") or _status_of(sec),
                "evidence_verification_status": sec.get("evidence_verification_status")
                or ("VERIFIED_EVIDENCE" if verified else "UNAVAILABLE"),
                "evidence_verified": verified,
                "item_count": sec.get("item_count"),
                "latest_published_at": ts.get("latest_published_at"),
                "as_of": ts.get("as_of") or sec.get("available_at"),
                "missing_reason": None if verified else (reason or "News evidence unavailable."),
                "evidence_ids": list(sec.get("evidence_ids") or [])[:8],
            }
        )

    verified_n = sum(1 for r in rows if r.get("evidence_verified"))
    unavailable_n = len(rows) - verified_n
    if not rows:
        comparison_status = "CANNOT_VERIFY"
        comparison_complete = False
    elif unavailable_n == 0:
        comparison_status = "COMPLETED"
        comparison_complete = True
    elif verified_n == 0:
        comparison_status = "CANNOT_VERIFY"
        comparison_complete = False
    else:
        comparison_status = "PARTIAL"
        comparison_complete = False

    return {
        "requested_symbols": ordered,
        "rows": rows,
        "comparison_status": comparison_status,
        "comparison_complete": comparison_complete,
        "verified": bool(comparison_complete),
        "counts": {
            "requested": len(ordered),
            "evidence_verified": verified_n,
            "unavailable": unavailable_n,
        },
        "report_id": ep.report_id or ep.episode_id,
        "overall_report_status": ep.overall_status,
    }


def answer_news_compare(ep: ResearchEpisode, symbols: Optional[list[str]] = None) -> str:
    acct = build_news_compare_accounting(ep, symbols)
    status = acct["comparison_status"]
    lines = [
        "**Bottom line:** Comparison of **saved** per-symbol news evidence "
        "(no new news/check calls).",
        "",
        f"**Report:** `{acct['report_id']}` · report overall `{acct['overall_report_status']}` · "
        f"**comparison status:** `{status}`",
        "",
        "| Symbol | Tool status | Evidence | Items | Latest published | As-of | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in acct["rows"]:
        note = "verified" if r.get("evidence_verified") else (r.get("missing_reason") or "unavailable")
        # Keep table cells compact
        note_cell = str(note).replace("|", "/")[:80]
        lines.append(
            "| {sym} | `{tool}` | `{ev}` | `{n}` | `{pub}` | `{asof}` | {note} |".format(
                sym=r["symbol"],
                tool=r.get("tool_execution_status") or "n/a",
                ev=r.get("evidence_verification_status") or "n/a",
                n=r.get("item_count") if r.get("item_count") is not None else "n/a",
                pub=r.get("latest_published_at") or "n/a",
                asof=r.get("as_of") or "n/a",
                note=note_cell,
            )
        )
    lines.append("")
    if not acct["comparison_complete"]:
        missing = [r["symbol"] for r in acct["rows"] if not r.get("evidence_verified")]
        lines.append(
            f"**Overall comparison:** `{status}` — requested symbol(s) without verified "
            f"usable news evidence: **{', '.join(missing) or 'n/a'}**. "
            "This comparison is **not** fully verified."
        )
        lines.append("")
    lines.append(
        "Headlines and conclusions are **not invented** here — only structured "
        "statuses and timestamps from the prior tool results. "
        "Requested symbols are never dropped from the table when evidence is missing."
    )
    lines.append(
        "*Source: trusted ResearchMemory — **news/check was not re-run**.*"
    )
    return "\n".join(lines).strip()


def answer_news_freshness(ep: ResearchEpisode) -> str:
    lines = [
        "**Bottom line:** I **cannot** certify these news results as current live "
        "market eligibility from ResearchMemory alone.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}` · data_mode `{ep.data_mode or 'n/a'}`",
        "",
        "Recorded freshness markers from the prior news checks:",
        "",
    ]
    for s in _sections(ep):
        sym = str(s.get("symbol") or "").upper()
        fresh = s.get("freshness") if isinstance(s.get("freshness"), dict) else {}
        ts = s.get("source_timestamps") if isinstance(s.get("source_timestamps"), dict) else {}
        lines.append(f"### {sym}")
        lines.append(
            f"- Evidence verification: **{s.get('evidence_verification_status') or 'n/a'}**"
        )
        lines.append(
            f"- as_of / available_at: `{ts.get('as_of') or s.get('available_at') or fresh.get('as_of') or 'n/a'}`"
        )
        lines.append(
            f"- latest_published_at: `{ts.get('latest_published_at') or fresh.get('latest_published_at') or 'n/a'}`"
        )
        lines.append(
            "- Status: `CANNOT_VERIFY` for **current** entry / live news claims "
            "without an explicit refresh."
        )
        lines.append("")
    lines.append(
        "Ask explicitly to refresh news if you need a new bounded check with fresh timestamps."
    )
    lines.append(
        "*Source: ResearchMemory freshness markers only — no live eligibility claim.*"
    )
    return "\n".join(lines).strip()


def answer_why_completed(ep: ResearchEpisode, *, focus: Optional[list[str]] = None) -> str:
    if _is_news_episode(ep):
        return answer_news_completion(ep)
    secs = _sections(ep)
    completed = [s for s in secs if _is_completed(s)]
    partial = [s for s in secs if not _is_completed(s)]
    selected = [str(s.get("symbol") or "").upper() for s in secs]

    lines: list[str] = []
    if len(completed) == 1 and partial:
        c = completed[0]
        csym = str(c.get("symbol") or "").upper()
        lines.append(
            f"**Bottom line:** Only **{csym}** finished the downstream analysis tool chain "
            f"in this research report. The other selected name(s) stopped earlier."
        )
    elif not completed:
        lines.append(
            "**Bottom line:** None of the selected symbols finished a full downstream "
            "tool chain in this research report."
        )
    else:
        names = ", ".join(str(s.get("symbol") or "").upper() for s in completed)
        lines.append(
            f"**Bottom line:** Completed tool chains: **{names}**. "
            f"This is tool-chain completion — not scanner-thesis confirmation."
        )

    lines.append("")
    lines.append("**Selected stocks in this report:** " + (", ".join(selected) or "(none)"))
    scan = ep.report.get("scan") or {}
    if scan.get("data_as_of"):
        lines.append(f"**Scanner session / as-of:** `{scan.get('data_as_of')}`")
    if ep.clock_now:
        lines.append(f"**Analysis clock (when used):** `{ep.clock_now}`")
    lines.append(f"**Report:** `{ep.report_id or ep.episode_id}` · playbook `{ep.playbook}`")
    lines.append("")

    for s in secs:
        sym = str(s.get("symbol") or "").upper()
        st = _status_of(s)
        rel = s.get("setup_relationship") or "UNKNOWN"
        label = s.get("completion_label") or st
        lines.append(f"### {sym}")
        lines.append(
            f"- Analysis / tool-chain status: **{st}**"
            + (f" ({label})" if label and label != st else "")
        )
        lines.append(
            f"- Scanner setup: `{s.get('scanner_setup') or 'n/a'}` "
            f"(session `{s.get('scanner_session_date') or scan.get('data_as_of') or 'n/a'}`)"
        )
        lines.append(
            f"- Analysis setup: `{s.get('analysis_setup') or 'n/a'}` "
            f"(session `{s.get('analysis_session_date') or ep.clock_now or 'n/a'}`)"
        )
        confirmed = bool(s.get("scanner_thesis_confirmed"))
        lines.append(
            f"- Setup relationship: **`{rel}`** "
            f"(scanner thesis match recorded as `{confirmed}` — not a buy signal)"
        )
        if _is_completed(s):
            steps = [
                str(st.get("name"))
                for st in (s.get("steps") or [])
                if isinstance(st, dict) and st.get("status") == "COMPLETED"
            ]
            if steps:
                lines.append(f"- Tools/steps completed: {', '.join(steps)}")
            lines.append(
                "- A finished ORB (or other) tool path does **not** by itself confirm a "
                "different scanner setup."
            )
        else:
            miss = _fmt_missing(s)
            entry = s.get("entry") if isinstance(s.get("entry"), dict) else {}
            if entry.get("status"):
                lines.append(f"- Entry engine status: `{entry.get('status')}`")
            if miss:
                lines.append(f"- Missing / skipped: {', '.join(miss)}")
            else:
                lines.append("- Downstream exit/size/risk were not produced (entry not complete).")
        lines.append("")

    lines.append(
        "*Source: trusted ResearchMemory (no new scanner or analysis tools were run for this answer).*"
    )
    return "\n".join(lines).strip()


def answer_missing(ep: ResearchEpisode, symbols: list[str]) -> str:
    lines = [
        "**Bottom line:** Here is what was still missing for the requested symbol(s) "
        "in the saved research report.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        "",
    ]
    for sym in symbols:
        sec = ep.symbol_section(sym)
        if not sec:
            lines.append(f"### {sym}")
            lines.append("- Not found in the active research report.")
            lines.append("")
            continue
        lines.append(f"### {sym}")
        lines.append(f"- Status: **{_status_of(sec)}**")
        if _is_news_episode(ep):
            lines.append(
                f"- Tool execution: `{sec.get('tool_execution_status') or 'n/a'}`"
            )
            lines.append(
                f"- Evidence verification: "
                f"**{sec.get('evidence_verification_status') or 'n/a'}**"
            )
            if sec.get("failure_reason"):
                lines.append(f"- Failure reason: `{sec.get('failure_reason')}`")
        miss = _fmt_missing(sec)
        if miss:
            for m in miss:
                lines.append(f"- Missing: `{m}`")
        else:
            # Derive from steps
            skipped = [
                f"{st.get('name')}: {st.get('detail') or st.get('status')}"
                for st in (sec.get("steps") or [])
                if isinstance(st, dict) and st.get("status") in {"SKIPPED", "FAILED", "CANNOT_VERIFY"}
            ]
            if skipped:
                for m in skipped:
                    lines.append(f"- {m}")
            elif _is_completed(sec):
                lines.append("- Nothing missing for this symbol in the saved report.")
            else:
                lines.append("- No additional missing-prerequisite list was recorded.")
        entry = sec.get("entry") if isinstance(sec.get("entry"), dict) else {}
        if entry.get("status") == "waiting":
            lines.append(
                "- Entry was still **waiting** (not triggered), so exit/size/risk were not manufactured."
            )
        if sec.get("setup_relationship") == "DIFFERENT_SETUP":
            lines.append(
                f"- Reminder: scanner `{sec.get('scanner_setup')}` ≠ analysis "
                f"`{sec.get('analysis_setup')}` (`DIFFERENT_SETUP`)."
            )
        lines.append("")
    lines.append(
        "*Source: trusted ResearchMemory (no new tools run).*"
    )
    return "\n".join(lines).strip()


def answer_compare_setups(ep: ResearchEpisode, *, include_bottom_line: bool = True) -> str:
    secs = _sections(ep)
    scan = ep.report.get("scan") or {}
    lines = []
    if include_bottom_line:
        lines += [
            "**Bottom line:** Scanner setups from the **existing** research report "
            "(no new market scan).",
            "",
        ]
    lines += [
        f"**Scanner as-of:** `{scan.get('data_as_of') or 'n/a'}` · "
        f"source `{scan.get('source') or 'n/a'}`",
        f"**Analysis clock (when used):** `{ep.clock_now or 'n/a'}`",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        "",
        "| Symbol | Scanner setup | Scanner session | Analysis setup | Analysis session | Relationship |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for s in secs:
        sym = str(s.get("symbol") or "").upper()
        lines.append(
            "| {sym} | `{ss}` | `{sd}` | `{aso}` | `{asd}` | `{rel}` |".format(
                sym=sym,
                ss=s.get("scanner_setup") or "n/a",
                sd=s.get("scanner_session_date") or scan.get("data_as_of") or "n/a",
                aso=s.get("analysis_setup") or "n/a",
                asd=s.get("analysis_session_date") or ep.clock_now or "n/a",
                rel=s.get("setup_relationship") or "n/a",
            )
        )
    lines.append("")
    lines.append(
        "Different scanner vs analysis setups mean a completed tool chain is **independent** "
        "research — it does **not** confirm the scanner thesis."
    )
    lines.append("")
    lines.append(
        "*Source: trusted ResearchMemory — **market_scan was not re-run**.*"
    )
    return "\n".join(lines).strip()


def answer_summarize_focus(ep: ResearchEpisode, symbols: list[str]) -> str:
    if _is_news_episode(ep):
        # Ordinal / "second stock" / unavailable news follow-ups
        return answer_news_compare(ep, symbols)

    label = (
        f"**{symbols[0]}** from the saved research report"
        if len(symbols) == 1
        else "the selected stocks from the saved research report"
    )
    lines = [
        f"**Bottom line:** Summary of {label}.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}` · status `{ep.overall_status}`",
        "",
    ]
    for sym in symbols:
        sec = ep.symbol_section(sym)
        if not sec:
            continue
        lines.append(f"### {sym}")
        lines.append(f"- Analysis / tool-chain status: **{_status_of(sec)}**")
        lines.append(
            f"- Scanner: `{sec.get('scanner_setup')}` @ `{sec.get('scanner_session_date')}`"
        )
        lines.append(
            f"- Analysis: `{sec.get('analysis_setup')}` @ `{sec.get('analysis_session_date')}` "
            f"({sec.get('setup_relationship')})"
        )
        if sec.get("setup_relationship") == "DIFFERENT_SETUP":
            lines.append(
                "- Reminder: a completed ORB (or other) tool chain does **not** confirm "
                "a different scanner setup."
            )
        thesis = sec.get("thesis_plain_english")
        if thesis:
            lines.append(f"- {thesis}")
        miss = _fmt_missing(sec)
        if miss and not _is_completed(sec):
            lines.append(f"- Still missing: {', '.join(f'`{m}`' for m in miss)}")
        lines.append("")
    lines.append("*Source: trusted ResearchMemory (no new tools run).*")
    return "\n".join(lines).strip()


def answer_no_memory(
    *,
    reason: str,
    expired: bool = False,
    candidates: Optional[list[str]] = None,
) -> str:
    if expired:
        return (
            "**I no longer have a fresh research report in this chat.**\n\n"
            "Earlier research evidence expired or was cleared. "
            "I will **not** invent remembered prices or setups.\n\n"
            "**Next step:** Ask me to scan and analyze up to three stocks again "
            '(for example: “Scan the market and investigate up to three matching stocks.”).'
        )
    if reason == "no_active_research_report":
        return (
            "**I don’t have a research report in this conversation yet.**\n\n"
            "Ask me to scan and analyze up to three stocks first, then I can explain "
            "completions, missing steps, or compare scanner setups from that report."
        )
    cand = [str(c).upper() for c in (candidates or []) if c]
    cand_line = (
        f" Candidates in the current report: **{', '.join(cand)}**."
        if cand
        else ""
    )
    friendly = {
        "ambiguous_pronoun_multiple_symbols": (
            "**Which stock do you mean by “it/that/this”?**\n\n"
            "Several symbols are in focus"
            + (f" ({', '.join(cand)})" if cand else "")
            + ". Name a ticker, or say “the completed stock” / “the incomplete stocks”."
        ),
        "multiple_completed_symbols": (
            "**Several stocks completed the tool chain.**\n\n"
            "Which completed stock should I explain"
            + (f" — {', '.join(cand)}?" if cand else "?")
        ),
        "multiple_incomplete_symbols": (
            "**Several stocks are still incomplete.**\n\n"
            "Which one should I explain"
            + (f" — {', '.join(cand)}?" if cand else "?")
            + ' Or ask “what about the incomplete stocks?” for all of them.'
        ),
        "multiple_waiting_symbols": (
            "**Several stocks are still waiting on entry.**\n\n"
            "Which waiting stock should I explain"
            + (f" — {', '.join(cand)}?" if cand else "?")
        ),
        "ambiguous_both_more_than_two_symbols": (
            "**“Both” is ambiguous here** — more than two stocks are in the report."
            + cand_line
            + "\n\nName the two tickers, or say “the other two” / “the incomplete stocks”."
        ),
        "no_completed_symbol_in_report": (
            "**No stock in the saved report has a COMPLETED analysis tool-chain.**\n\n"
            "I can summarize those stocks or explain what is still missing."
        ),
        "no_incomplete_symbols": (
            "**Every selected stock in the saved report already completed its tool chain.**"
        ),
        "no_waiting_symbol_in_report": (
            "**No selected stock is currently marked as entry-waiting in the saved report.**"
        ),
    }
    if reason in friendly:
        return friendly[reason]
    return (
        f"**I need a clearer reference** (`{reason}`).\n\n"
        "Tell me which ticker you mean"
        + (f" (for example {', '.join(cand)})" if cand else "")
        + ', or ask about “those stocks” / “the other two” / “the completed stock” '
        "after a multi-stock research report."
    )


def _episode_is_historical(ep: ResearchEpisode) -> bool:
    mode = str(ep.data_mode or ep.report.get("data_mode") or "").lower()
    if mode in {"offline_fixture", "historical", "classroom", "fixture"}:
        return True
    scan = ep.report.get("scan") if isinstance(ep.report.get("scan"), dict) else {}
    src = str(scan.get("source") or "").lower()
    return "fixture" in src or "historical" in src or "classroom" in src


def answer_not_live_from_memory(ep: ResearchEpisode, *, session_mode: str) -> str:
    scan = ep.report.get("scan") or {}
    symbols = [str(s.get("symbol") or "").upper() for s in _sections(ep)]
    lines = [
        "**Bottom line:** I **cannot** treat any of these remembered setups as a "
        "**live / current** trading setup.",
        "",
        f"Status: `CANNOT_VERIFY`.",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        f"**Session mode:** `{session_mode}`",
        f"**Evidence data mode:** `{ep.data_mode or scan.get('data_mode') or 'historical/offline'}`",
        f"**Scanner as-of:** `{scan.get('data_as_of') or 'n/a'}` · source `{scan.get('source') or 'n/a'}`",
        f"**Symbols in report:** {', '.join(symbols) or '(none)'}",
        "",
        "Historical / classroom `CONDITIONS_MET` (or a finished ORB tool chain) is **not** "
        "current-entry eligibility. I will **not** re-run the scanner just because the "
        "question said “live”.",
        "",
        "What would be required for a live answer:",
        "1. Live research session mode with fresh market bars.",
        "2. A new original-tool evaluation against that live clock.",
        "3. Verified data-as-of / source provenance for those bars.",
        "",
        "*Source: trusted ResearchMemory + backend live-safety gate (no market_scan rerun).*",
    ]
    return "\n".join(lines)


def answer_scanner_date(ep: ResearchEpisode) -> str:
    scan = ep.report.get("scan") or {}
    return (
        "**Bottom line:** Scanner date from the **saved** research report "
        "(no new market scan).\n\n"
        f"**Scanner session / as-of:** `{scan.get('data_as_of') or 'n/a'}`\n"
        f"**Scanner source:** `{scan.get('source') or 'n/a'}`\n"
        f"**Analysis clock (when used):** `{ep.clock_now or 'n/a'}`\n"
        f"**Report:** `{ep.report_id or ep.episode_id}`\n\n"
        "*Source: trusted ResearchMemory — market_scan was not re-run.*"
    )


def answer_thesis_confirmation(ep: ResearchEpisode) -> str:
    secs = _sections(ep)
    confirmed = [s for s in secs if bool(s.get("scanner_thesis_confirmed"))]
    lines = [
        "**Bottom line:** Scanner-thesis confirmation is **independent** of tool-chain "
        "completion.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        f"**Symbols with scanner thesis confirmed:** "
        + (
            ", ".join(str(s.get("symbol")).upper() for s in confirmed)
            if confirmed
            else "**none (0)**"
        ),
        "",
    ]
    for s in secs:
        sym = str(s.get("symbol") or "").upper()
        lines.append(
            f"- **{sym}:** relationship `{s.get('setup_relationship') or 'n/a'}` · "
            f"scanner `{s.get('scanner_setup')}` @ `{s.get('scanner_session_date')}` · "
            f"analysis `{s.get('analysis_setup')}` @ `{s.get('analysis_session_date')}` · "
            f"thesis_confirmed=`{bool(s.get('scanner_thesis_confirmed'))}`"
        )
    lines.append("")
    lines.append(
        "A completed ORB (or other) path does **not** confirm a different scanner setup."
    )
    lines.append("")
    lines.append("*Source: trusted ResearchMemory (no new tools run).*")
    return "\n".join(lines)


def answer_strategy_for_symbols(ep: ResearchEpisode, symbols: list[str]) -> str:
    lines = [
        "**Bottom line:** Analysis setup actually evaluated in the saved report "
        "(not a new scan).",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        "",
    ]
    for sym in symbols:
        sec = ep.symbol_section(sym)
        if not sec:
            lines.append(f"### {sym}")
            lines.append("- Not found in the active research report.")
            lines.append("")
            continue
        lines.append(f"### {sym}")
        lines.append(
            f"- **Analysis setup evaluated:** `{sec.get('analysis_setup') or 'n/a'}` "
            f"(session `{sec.get('analysis_session_date') or ep.clock_now or 'n/a'}`)"
        )
        lines.append(
            f"- Scanner setup (separate): `{sec.get('scanner_setup') or 'n/a'}` "
            f"(session `{sec.get('scanner_session_date') or 'n/a'}`)"
        )
        lines.append(
            f"- Relationship: **`{sec.get('setup_relationship') or 'n/a'}`** "
            f"(thesis_confirmed=`{bool(sec.get('scanner_thesis_confirmed'))}`)"
        )
        lines.append(f"- Tool-chain status: **{_status_of(sec)}**")
        lines.append("")
    lines.append("*Source: trusted ResearchMemory — market_scan was not re-run.*")
    return "\n".join(lines)


def answer_scanner_evidence_no_rank(ep: ResearchEpisode) -> str:
    """Explain scanner evidence without inventing subjective strength scores."""
    lines = [
        "**Bottom line:** I can show the **original scanner setups** from the saved "
        "report (no new market scan). I will **not** invent an AI “strongest” "
        "trading score.",
        "",
        answer_compare_setups(ep, include_bottom_line=False),
    ]
    return "\n".join(lines).strip()


def answer_fingerprint(ep: ResearchEpisode, symbols: list[str]) -> str:
    lines = [
        "**Bottom line:** Fingerprints from the saved research report only.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        "",
    ]
    for sym in symbols:
        sec = ep.symbol_section(sym)
        lines.append(f"### {sym}")
        if not sec:
            lines.append("- Not found in the active research report.")
            lines.append("")
            continue
        entry = sec.get("entry") if isinstance(sec.get("entry"), dict) else {}
        calcs = (
            sec.get("calculated_values")
            if isinstance(sec.get("calculated_values"), dict)
            else {}
        )
        fp = (
            sec.get("fingerprint")
            or entry.get("fingerprint")
            or calcs.get("fingerprint")
        )
        if fp:
            lines.append(f"- Fingerprint: `{fp}`")
        else:
            lines.append("- Fingerprint: **not available** in this report section.")
        lines.append("")
    lines.append("*Source: trusted ResearchMemory (no invented fingerprints).*")
    return "\n".join(lines)


def answer_risk_not_buy(ep: ResearchEpisode, symbols: list[str]) -> str:
    lines = [
        "**Bottom line:** Risk **PASS** (when present) is **not** a buy signal or "
        "authorization to trade.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        "",
    ]
    for sym in symbols:
        sec = ep.symbol_section(sym)
        lines.append(f"### {sym}")
        if not sec:
            lines.append("- Not in report.")
            lines.append("")
            continue
        risk = sec.get("risk") if isinstance(sec.get("risk"), dict) else {}
        lines.append(f"- Tool-chain status: **{_status_of(sec)}**")
        if risk:
            lines.append(
                f"- Risk step status: `{risk.get('status') or risk.get('result') or 'n/a'}`"
            )
        lines.append(
            "- Even a completed risk check is research-only — not permission to enter."
        )
        lines.append("")
    lines.append("*Source: trusted ResearchMemory.*")
    return "\n".join(lines)


def answer_not_selected(ep: ResearchEpisode) -> str:
    sel = ep.report.get("selection") if isinstance(ep.report.get("selection"), dict) else {}
    not_sel = sel.get("not_selected") or sel.get("excluded") or []
    lines = [
        "**Bottom line:** Symbols that matched the scanner but were **not selected** "
        "for downstream analysis (cap / policy).",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        f"**Selected:** {', '.join(ep.selected_symbols) or '(none)'}",
        "",
    ]
    if not not_sel:
        lines.append("No `not_selected` list was recorded on this report.")
    else:
        for item in not_sel[:20]:
            if isinstance(item, dict):
                lines.append(
                    f"- `{item.get('symbol')}` — {item.get('reason') or item.get('detail') or 'not selected'}"
                )
            else:
                lines.append(f"- `{item}`")
    lines.append("")
    lines.append("*Source: trusted ResearchMemory (no new scan).*")
    return "\n".join(lines)


def answer_why_selected(
    ep: ResearchEpisode, symbols: Optional[list[str]] = None
) -> str:
    """Explain selection using saved report fields only (not live ranking)."""
    sel = ep.report.get("selection") if isinstance(ep.report.get("selection"), dict) else {}
    scan = ep.report.get("scan") if isinstance(ep.report.get("scan"), dict) else {}
    wanted = [str(s).upper() for s in (symbols or ep.selected_symbols or []) if s]
    lines = [
        "**Bottom line:** Selection came from the **saved research report** "
        "(scanner + selection policy) — not a new ranking and not live eligibility.",
        "",
        f"**Report:** `{ep.report_id or ep.episode_id}`",
        f"**Captured:** `{ep.captured_at}`",
        f"**Data mode:** `{ep.data_mode or 'n/a'}`",
    ]
    if scan.get("data_as_of") or scan.get("source"):
        lines.append(
            f"**Scanner as-of:** `{scan.get('data_as_of') or 'n/a'}` · "
            f"source `{scan.get('source') or 'n/a'}`"
        )
    method = sel.get("method") or sel.get("rationale") or sel.get("policy")
    if method:
        lines.append(f"**Selection method:** {method}")
    lines.append(f"**Selected symbols:** {', '.join(ep.selected_symbols) or '(none)'}")
    lines.append("")
    selected_rows = sel.get("selected") or []
    by_sym: dict[str, dict[str, Any]] = {}
    for item in selected_rows:
        if isinstance(item, dict) and item.get("symbol"):
            by_sym[str(item["symbol"]).upper()] = item
    for sym in wanted:
        lines.append(f"### {sym}")
        row = by_sym.get(sym)
        sec = ep.symbol_section(sym)
        if row:
            reason = (
                row.get("reason")
                or row.get("rationale")
                or row.get("detail")
                or row.get("why")
            )
            if reason:
                lines.append(f"- Selection note: {reason}")
            for key in ("rank", "score", "setup", "scanner_setup"):
                if row.get(key) is not None:
                    lines.append(f"- `{key}`: `{row.get(key)}`")
        if sec:
            if sec.get("scanner_setup"):
                lines.append(f"- Scanner setup on report: `{sec.get('scanner_setup')}`")
            if sec.get("scanner_session_date"):
                lines.append(
                    f"- Scanner session date: `{sec.get('scanner_session_date')}`"
                )
            st = sec.get("analysis_status") or sec.get("tool_chain_status") or sec.get("status")
            if st:
                lines.append(f"- Analysis status on report: **{st}**")
        if not row and not sec:
            lines.append("- No per-symbol selection detail was stored; it is in the selected set.")
        lines.append("")
    lines.append(
        "*Source: trusted ResearchMemory (tools were not re-run). "
        "Restored evidence is not automatically current-market eligibility.*"
    )
    return "\n".join(lines)


def _memory_decision(
    *,
    decision: str,
    intent: str,
    draft: str,
    ep: Optional[ResearchEpisode] = None,
    symbols: Optional[list[str]] = None,
    warnings: Optional[list[str]] = None,
    extra: Optional[dict[str, Any]] = None,
) -> FollowupDecision:
    params: dict[str, Any] = {
        "request_kind": intent,
        "memory_decision": decision,
        "answer_source": (
            "research_memory"
            if decision == "ANSWER_FROM_MEMORY"
            else "research_memory_unavailable"
        ),
        "reuse": decision == "ANSWER_FROM_MEMORY",
        "tools_rerun": False,
    }
    if decision == "CANNOT_VERIFY":
        params["semantic_status"] = "CANNOT_VERIFY"
        params["verified"] = False
    if ep is not None:
        params["episode_id"] = ep.episode_id
        params["report_id"] = ep.report_id
    if extra:
        params.update(extra)
    return FollowupDecision(
        decision=decision,
        intent=intent,
        draft_markdown=draft,
        episode_id=ep.episode_id if ep else None,
        report_id=ep.report_id if ep else None,
        symbols=symbols,
        params=params,
        warnings=warnings,
    )


def try_followup(
    text: str,
    memory: ResearchMemory,
    *,
    bound_symbol: Optional[str] = None,
    mode: str = "offline_fixture",
) -> Optional[FollowupDecision]:
    """If this is a research-memory follow-up, return a decision; else None."""
    raw = normalize_intent_text(text or "")
    if not raw:
        return None

    # Explicit NEW scan / refresh / latest-data execution must beat ResearchMemory.
    # Exception: "explain my previous market scan" matches "market scan" tokens but is
    # a prior-report question — keep those on the memory path.
    wants_new_execution = bool(_SCAN_AGAIN_RE.search(raw))
    wants_previous_report = bool(_PREVIOUS_REPORT_QUESTION_RE.search(raw))
    force_new_execution = bool(
        re.search(
            r"\b("
            r"refresh|again|re-?scan|new\s+scan|fresh\s+scan|"
            r"latest|today|using\s+(the\s+)?latest|"
            r"scan\s+the\s+market|find\s+stocks?\s+worth\s+research(?:ing)?"
            r")\b",
            raw,
            re.I,
        )
    )
    if wants_new_execution and (force_new_execution or not wants_previous_report):
        return None

    # Entry/ORB "why did it trigger" explanations — deterministic explain path owns these
    if _ENTRY_EXPLAIN_RE.search(raw):
        return None
    # "Analyze TSLA instead" / switch — not a memory Q&A
    if _ANALYZE_INSTEAD_RE.search(raw) and not _COMPARE_SETUPS_RE.search(raw):
        if re.search(r"\b(analy[sz]e|switch\s+to)\b", raw, re.I):
            return None

    # Prefer multi-stock research workflow; fall back to latest stock_analysis episode
    # so one-symbol "Tell me about it" works after Analyze TSLA.
    ep = memory.active_workflow_episode(require_fresh=True)
    if ep is None:
        ep = memory.active_episode(playbook="stock_analysis", require_fresh=True)
    if ep is None:
        ep = memory.active_episode(require_fresh=True)
    expired_ep = memory.active_workflow_episode(require_fresh=False)
    if expired_ep is None:
        expired_ep = memory.active_episode(require_fresh=False)
    has_expired_only = ep is None and expired_ep is not None and expired_ep.is_expired()

    # Explicit questions about a previous/prior scan or selected-earlier stocks.
    if wants_previous_report and not force_new_execution:
        if has_expired_only:
            return _memory_decision(
                decision="CANNOT_VERIFY",
                intent="report_summarize_focus",
                draft=answer_no_memory(reason="expired", expired=True),
            )
        if ep is None:
            return _memory_decision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_summarize_focus",
                draft=answer_no_memory(reason="no_active_research_report"),
            )
        return _memory_decision(
            decision="ANSWER_FROM_MEMORY",
            intent="report_summarize_focus",
            draft=answer_summarize_focus(ep, list(ep.selected_symbols)),
            ep=ep,
            symbols=list(ep.selected_symbols),
            warnings=[
                "ANSWER_FROM_MEMORY: previous-scan explanation from ResearchReport."
            ],
        )

    # Live / current eligibility about remembered historical report — never re-scan
    if _LIVE_ABOUT_REPORT_RE.search(raw) or (
        is_current_entry_request(raw)
        and re.search(r"\b(these|those|them|this|that|it)\b", raw, re.I)
        and ep is not None
    ):
        if has_expired_only:
            return _memory_decision(
                decision="CANNOT_VERIFY",
                intent="report_live_eligibility",
                draft=answer_no_memory(reason="expired", expired=True),
            )
        if ep is not None and (
            _episode_is_historical(ep) or mode == "offline_fixture"
        ):
            return _memory_decision(
                decision="CANNOT_VERIFY",
                intent="report_live_eligibility",
                draft=answer_not_live_from_memory(ep, session_mode=mode),
                ep=ep,
                symbols=list(ep.selected_symbols),
                warnings=[
                    "CANNOT_VERIFY: historical ResearchMemory is not live eligibility; "
                    "market_scan was not re-run."
                ],
            )
        # No episode: fall through so offline current-entry gate can still fire

    # Current-entry asks without memory live-about handling → orchestrator gate
    if is_current_entry_request(raw):
        return None

    # --- Report Q&A (must win over generic scan keywords) ---
    if ep is not None or has_expired_only:
        # News completion / availability (Phase 7.4H) — never re-run news/check
        if _NEWS_COMPLETED_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_news_completion",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            if _is_news_episode(ep):
                return FollowupDecision(
                    decision="ANSWER_FROM_MEMORY",
                    intent="report_news_completion",
                    draft_markdown=answer_news_completion(ep),
                    episode_id=ep.episode_id,
                    report_id=ep.report_id,
                    symbols=list(ep.selected_symbols),
                    params={
                        "request_kind": "report_news_completion",
                        "memory_decision": "ANSWER_FROM_MEMORY",
                        "answer_source": "research_memory",
                        "episode_id": ep.episode_id,
                        "report_id": ep.report_id,
                        "reuse": True,
                        "tools_rerun": False,
                    },
                    warnings=[
                        "ANSWER_FROM_MEMORY: news completion from ResearchMemory; "
                        "news/check was not re-run."
                    ],
                )
            return FollowupDecision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_news_completion",
                draft_markdown=answer_no_memory(reason="no_active_research_report"),
                params={
                    "request_kind": "report_news_completion",
                    "memory_decision": "CLARIFICATION_REQUIRED",
                    "answer_source": "research_memory_unavailable",
                },
            )

        if _COMPARE_NEWS_RE.search(raw) and (ep is not None or has_expired_only):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_news_compare",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            if _is_news_episode(ep):
                symbols, ambiguity = resolve_news_compare_symbols(
                    raw, memory, ep, bound_symbol=bound_symbol
                )
                if ambiguity and not symbols:
                    return FollowupDecision(
                        decision="CLARIFICATION_REQUIRED",
                        intent="report_news_compare",
                        draft_markdown=answer_no_memory(reason=ambiguity),
                        episode_id=ep.episode_id,
                        params={
                            "request_kind": "report_news_compare",
                            "memory_decision": "CLARIFICATION_REQUIRED",
                            "answer_source": "research_memory",
                        },
                    )
                acct = build_news_compare_accounting(ep, symbols)
                return FollowupDecision(
                    decision="ANSWER_FROM_MEMORY",
                    intent="report_news_compare",
                    draft_markdown=answer_news_compare(ep, symbols),
                    episode_id=ep.episode_id,
                    report_id=ep.report_id,
                    symbols=list(acct["requested_symbols"]),
                    params={
                        "request_kind": "report_news_compare",
                        "memory_decision": "ANSWER_FROM_MEMORY",
                        "answer_source": "research_memory",
                        "reuse": True,
                        "tools_rerun": False,
                        "requested_symbols": list(acct["requested_symbols"]),
                        "comparison_complete": bool(acct["comparison_complete"]),
                        "comparison_status": acct["comparison_status"],
                        # Always surface comparison status (incl. COMPLETED) for GUI/API.
                        "semantic_status": acct["comparison_status"],
                        "verified": bool(acct["verified"]),
                        "news_compare_accounting": {
                            "counts": acct["counts"],
                            "rows": [
                                {
                                    "symbol": r["symbol"],
                                    "evidence_verified": r.get("evidence_verified"),
                                    "evidence_verification_status": r.get(
                                        "evidence_verification_status"
                                    ),
                                    "missing_reason": r.get("missing_reason"),
                                }
                                for r in acct["rows"]
                            ],
                        },
                    },
                    warnings=[
                        "ANSWER_FROM_MEMORY: compared news evidence without re-running news/check.",
                        *(
                            [
                                f"COMPARISON_{acct['comparison_status']}: "
                                "not every requested symbol has verified usable news evidence."
                            ]
                            if not acct["comparison_complete"]
                            else []
                        ),
                    ],
                )

        # "Which stock had missing information?" after multi-news
        if _MISSING_INFO_STOCK_RE.search(raw) and (ep is not None or has_expired_only):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_missing",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            incomplete = [
                str(s["symbol"]).upper() for s in _sections(ep) if not _is_completed(s)
            ]
            if not incomplete and _is_news_episode(ep):
                # Also treat evidence_verified=False as missing
                incomplete = [
                    str(s.get("symbol") or "").upper()
                    for s in _sections(ep)
                    if s.get("evidence_verified") is False
                ]
            if not incomplete:
                return FollowupDecision(
                    decision="ANSWER_FROM_MEMORY",
                    intent="report_missing",
                    draft_markdown=(
                        "**Bottom line:** No selected symbol in the saved report is marked "
                        "missing/unavailable.\n\n"
                        f"**Report:** `{ep.report_id or ep.episode_id}`\n\n"
                        "*Source: trusted ResearchMemory (no new tools run).*"
                    ),
                    episode_id=ep.episode_id,
                    report_id=ep.report_id,
                    symbols=list(ep.selected_symbols),
                    params={
                        "request_kind": "report_missing",
                        "memory_decision": "ANSWER_FROM_MEMORY",
                        "answer_source": "research_memory",
                        "reuse": True,
                        "tools_rerun": False,
                        "verified": True,
                    },
                )
            _narrow_focus(memory, incomplete)
            return FollowupDecision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_missing",
                draft_markdown=answer_missing(ep, incomplete),
                episode_id=ep.episode_id,
                report_id=ep.report_id,
                symbols=incomplete,
                params={
                    "request_kind": "report_missing",
                    "memory_decision": "ANSWER_FROM_MEMORY",
                    "answer_source": "research_memory",
                    "requested_symbols": incomplete,
                    "reuse": True,
                    "tools_rerun": False,
                    "verified": True,
                },
                warnings=["ANSWER_FROM_MEMORY: missing information from ResearchReport."],
            )

        if _NEWS_CURRENT_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_news_freshness",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            return FollowupDecision(
                decision="CANNOT_VERIFY",
                intent="report_news_freshness",
                draft_markdown=answer_news_freshness(ep)
                if _is_news_episode(ep)
                else answer_not_live_from_memory(ep, session_mode=mode),
                episode_id=ep.episode_id,
                report_id=ep.report_id,
                symbols=list(ep.selected_symbols),
                params={
                    "request_kind": "report_news_freshness",
                    "memory_decision": "CANNOT_VERIFY",
                    "semantic_status": "CANNOT_VERIFY",
                    "verified": False,
                    "answer_source": "research_memory",
                    "reuse": True,
                    "tools_rerun": False,
                },
                warnings=[
                    "CANNOT_VERIFY: ResearchMemory news timestamps are not live current eligibility."
                ],
            )

        if _SCANNER_DATE_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_scanner_date",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_scanner_date",
                draft=answer_scanner_date(ep),
                ep=ep,
                warnings=["ANSWER_FROM_MEMORY: scanner date from ResearchReport."],
            )
        if _THESIS_CONFIRM_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_thesis_confirmation",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_thesis_confirmation",
                draft=answer_thesis_confirmation(ep),
                ep=ep,
                warnings=["ANSWER_FROM_MEMORY: thesis confirmation from ResearchReport."],
            )
        if _STRONG_SCANNER_RE.search(raw) or _EXPLAIN_FINDINGS_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_scanner_evidence",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_scanner_evidence",
                draft=answer_scanner_evidence_no_rank(ep),
                ep=ep,
                symbols=list(ep.selected_symbols),
                warnings=["ANSWER_FROM_MEMORY: scanner evidence without inventing scores."],
            )
        if _STRATEGY_SETUP_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_strategy",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            symbols, ambiguity = resolve_reference(raw, memory, bound_symbol=bound_symbol)
            if ambiguity:
                return _memory_decision(
                    decision="CLARIFICATION_REQUIRED",
                    intent="report_strategy",
                    draft=answer_no_memory(reason=ambiguity),
                    ep=ep,
                )
            if not symbols:
                # Default to completed-only if unique, else all selected
                completed = [
                    str(s["symbol"]).upper() for s in _sections(ep) if _is_completed(s)
                ]
                symbols = completed if len(completed) == 1 else list(ep.selected_symbols)
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_strategy",
                draft=answer_strategy_for_symbols(ep, symbols),
                ep=ep,
                symbols=symbols,
                warnings=["ANSWER_FROM_MEMORY: analysis setup from ResearchReport."],
            )
        if _FINGERPRINT_RE.search(raw) and ep is not None:
            symbols, ambiguity = resolve_reference(raw, memory, bound_symbol=bound_symbol)
            if ambiguity:
                return _memory_decision(
                    decision="CLARIFICATION_REQUIRED",
                    intent="report_fingerprint",
                    draft=answer_no_memory(reason=ambiguity),
                    ep=ep,
                )
            if not symbols:
                symbols = list(ep.selected_symbols)[:1] or []
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_fingerprint",
                draft=answer_fingerprint(ep, symbols or list(ep.selected_symbols)),
                ep=ep,
                symbols=symbols,
            )
        if _RISK_BUY_RE.search(raw) and ep is not None:
            symbols, _amb = resolve_reference(raw, memory, bound_symbol=bound_symbol)
            symbols = symbols or list(ep.selected_symbols)
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_risk_not_buy",
                draft=answer_risk_not_buy(ep, symbols),
                ep=ep,
                symbols=symbols,
            )
        if _NOT_SELECTED_RE.search(raw) and ep is not None:
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_not_selected",
                draft=answer_not_selected(ep),
                ep=ep,
            )
        if _WHY_SELECTED_RE.search(raw):
            if has_expired_only or ep is None:
                return _memory_decision(
                    decision="CANNOT_VERIFY",
                    intent="report_why_selected",
                    draft=answer_no_memory(
                        reason="expired" if has_expired_only else "no_active_research_report",
                        expired=has_expired_only,
                    ),
                )
            symbols, ambiguity = resolve_reference(raw, memory, bound_symbol=bound_symbol)
            # Common company-name → ticker for beginner questions ("Why was Tesla selected?")
            name_map = {
                "TESLA": "TSLA",
                "APPLE": "AAPL",
                "AMAZON": "AMZN",
                "GOOGLE": "GOOGL",
                "ALPHABET": "GOOGL",
                "MICROSOFT": "MSFT",
                "NVIDIA": "NVDA",
                "META": "META",
            }
            if not symbols:
                upper = raw.upper()
                guessed = [
                    ticker
                    for name, ticker in name_map.items()
                    if name in upper and ticker in set(ep.selected_symbols)
                ]
                symbols = guessed or list(ep.selected_symbols)
            if ambiguity and not symbols:
                return _memory_decision(
                    decision="CLARIFICATION_REQUIRED",
                    intent="report_why_selected",
                    draft=answer_no_memory(reason=ambiguity, candidates=ep.selected_symbols),
                    ep=ep,
                )
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_why_selected",
                draft=answer_why_selected(ep, symbols),
                ep=ep,
                symbols=list(symbols or ep.selected_symbols),
                warnings=["ANSWER_FROM_MEMORY: selection rationale from ResearchReport."],
            )

    # Compare setups — must win over scan keyword
    if _COMPARE_SETUPS_RE.search(raw):
        if has_expired_only:
            return FollowupDecision(
                decision="CANNOT_VERIFY",
                intent="report_compare",
                draft_markdown=answer_no_memory(reason="expired", expired=True),
                params={
                    "request_kind": "report_compare",
                    "memory_decision": "CANNOT_VERIFY",
                    "semantic_status": "CANNOT_VERIFY",
                    "verified": False,
                    "answer_source": "research_memory_unavailable",
                },
            )
        if not ep:
            return FollowupDecision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_compare",
                draft_markdown=answer_no_memory(reason="no_active_research_report"),
                params={
                    "request_kind": "report_compare",
                    "memory_decision": "CLARIFICATION_REQUIRED",
                    "answer_source": "research_memory_unavailable",
                    "semantic_status": "CANNOT_VERIFY",
                    "verified": False,
                    "comparison_complete": False,
                },
            )
        return FollowupDecision(
            decision="ANSWER_FROM_MEMORY",
            intent="report_compare",
            draft_markdown=answer_compare_setups(ep),
            episode_id=ep.episode_id,
            report_id=ep.report_id,
            symbols=list(ep.selected_symbols),
            params={
                "request_kind": "report_compare",
                "memory_decision": "ANSWER_FROM_MEMORY",
                "answer_source": "research_memory",
                "episode_id": ep.episode_id,
                "report_id": ep.report_id,
                "reuse": True,
                "tools_rerun": False,
            },
            warnings=["ANSWER_FROM_MEMORY: compared scanner setups without re-running market_scan."],
        )

    # Why completed / only one finished
    if _WHY_COMPLETED_RE.search(raw):
        if has_expired_only:
            return FollowupDecision(
                decision="CANNOT_VERIFY",
                intent="report_why_status",
                draft_markdown=answer_no_memory(reason="expired", expired=True),
                params={
                    "request_kind": "report_why_status",
                    "memory_decision": "CANNOT_VERIFY",
                    "semantic_status": "CANNOT_VERIFY",
                    "verified": False,
                    "answer_source": "research_memory_unavailable",
                },
            )
        if not ep:
            return FollowupDecision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_why_status",
                draft_markdown=answer_no_memory(reason="no_active_research_report"),
                params={
                    "request_kind": "report_why_status",
                    "memory_decision": "CLARIFICATION_REQUIRED",
                    "answer_source": "research_memory_unavailable",
                },
            )
        completed_syms = [
            str(s["symbol"]).upper() for s in _sections(ep) if _is_completed(s)
        ]
        if completed_syms:
            _narrow_focus(memory, completed_syms)
        return FollowupDecision(
            decision="ANSWER_FROM_MEMORY",
            intent="report_why_status",
            draft_markdown=answer_why_completed(ep),
            episode_id=ep.episode_id,
            report_id=ep.report_id,
            symbols=list(ep.selected_symbols),
            params={
                "request_kind": "report_why_status",
                "memory_decision": "ANSWER_FROM_MEMORY",
                "answer_source": "research_memory",
                "episode_id": ep.episode_id,
                "report_id": ep.report_id,
                "reuse": True,
                "tools_rerun": False,
            },
            warnings=["ANSWER_FROM_MEMORY: completion explanation from ResearchReport."],
        )

    # Missing evidence / the other two / what failed (incl. news)
    if (
        _MISSING_RE.search(raw) or _NEWS_FAILED_RE.search(raw)
    ) and (
        ep
        or has_expired_only
        or _OTHER_TWO_RE.search(raw)
        or re.search(r"\bmissing\b", raw, re.I)
        or _NEWS_FAILED_RE.search(raw)
    ):
        # Avoid stealing pure educational "what is missing for a current entry" without report —
        # but "what's missing for the other two" needs memory.
        if has_expired_only and (
            _OTHER_TWO_RE.search(raw) or ep is None or _NEWS_FAILED_RE.search(raw)
        ):
            return FollowupDecision(
                decision="CANNOT_VERIFY",
                intent="report_missing",
                draft_markdown=answer_no_memory(reason="expired", expired=True),
                params={
                    "request_kind": "report_missing",
                    "memory_decision": "CANNOT_VERIFY",
                    "semantic_status": "CANNOT_VERIFY",
                    "verified": False,
                    "answer_source": "research_memory_unavailable",
                },
            )
        if not ep:
            # If wording is clearly about "the other two" / report missing → clarify
            if (
                _OTHER_TWO_RE.search(raw)
                or re.search(r"\bmissing\s+for\b", raw, re.I)
                or _NEWS_FAILED_RE.search(raw)
            ):
                return FollowupDecision(
                    decision="CLARIFICATION_REQUIRED",
                    intent="report_missing",
                    draft_markdown=answer_no_memory(reason="no_active_research_report"),
                    params={
                        "request_kind": "report_missing",
                        "memory_decision": "CLARIFICATION_REQUIRED",
                        "answer_source": "research_memory_unavailable",
                    },
                )
            return None

        symbols, ambiguity = resolve_reference(raw, memory, bound_symbol=bound_symbol)
        # All symbols completed → "others" / missing-for-others is an empty set
        if ambiguity in {
            "all_symbols_complete_no_others",
            "could_not_resolve_other_symbols",
        }:
            secs = _sections(ep)
            incomplete = [
                str(s["symbol"]).upper() for s in secs if not _is_completed(s)
            ]
            if not incomplete:
                return FollowupDecision(
                    decision="ANSWER_FROM_MEMORY",
                    intent="report_missing",
                    draft_markdown=(
                        "**Bottom line:** Nothing was missing for “the others” — "
                        "every requested symbol in this report completed with verified evidence "
                        f"({', '.join(ep.selected_symbols)}).\n\n"
                        f"**Report:** `{ep.report_id or ep.episode_id}`\n\n"
                        "*Source: trusted ResearchMemory (research tools were not re-run).*"
                    ),
                    episode_id=ep.episode_id,
                    report_id=ep.report_id,
                    symbols=list(ep.selected_symbols),
                    params={
                        "request_kind": "report_missing",
                        "memory_decision": "ANSWER_FROM_MEMORY",
                        "answer_source": "research_memory",
                        "reuse": True,
                        "tools_rerun": False,
                    },
                    warnings=[
                        "ANSWER_FROM_MEMORY: all symbols complete; nothing missing for others."
                    ],
                )
        if ambiguity:
            return FollowupDecision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_missing",
                draft_markdown=answer_no_memory(reason=ambiguity),
                episode_id=ep.episode_id,
                params={
                    "request_kind": "report_missing",
                    "memory_decision": "CLARIFICATION_REQUIRED",
                    "answer_source": "research_memory",
                    "episode_id": ep.episode_id,
                },
            )
        # Default: non-completed selected symbols
        if not symbols:
            secs = _sections(ep)
            symbols = [
                str(s["symbol"]).upper() for s in secs if not _is_completed(s)
            ] or list(ep.selected_symbols)
        return FollowupDecision(
            decision="ANSWER_FROM_MEMORY",
            intent="report_missing",
            draft_markdown=answer_missing(ep, symbols),
            episode_id=ep.episode_id,
            report_id=ep.report_id,
            symbols=symbols,
            params={
                "request_kind": "report_missing",
                "memory_decision": "ANSWER_FROM_MEMORY",
                "answer_source": "research_memory",
                "episode_id": ep.episode_id,
                "report_id": ep.report_id,
                "requested_symbols": symbols,
                "reuse": True,
                "tools_rerun": False,
            },
            warnings=["ANSWER_FROM_MEMORY: missing prerequisites from ResearchReport."],
        )

    # Those / these / others / bare ordinals / pronouns / structural refs —
    # summarize from memory (question verb not always required).
    referent_followup = bool(
        _THOSE_STOCKS_RE.search(raw)
        or _BARE_FOCUS_RE.search(raw)
        or _FIRST_ONE_RE.search(raw)
        or _SECOND_ONE_RE.search(raw)
        or _LAST_ONE_RE.search(raw)
        or _BOTH_RE.search(raw)
        or _COMPLETED_ONE_RE.search(raw)
        or _INCOMPLETE_ONE_RE.search(raw)
        or _INCOMPLETE_STOCKS_RE.search(raw)
        or _WAITING_STOCK_RE.search(raw)
        or _OTHER_TWO_RE.search(raw)
        or _EXPLAIN_REFERENT_RE.search(raw)
        or _STRUCTURAL_REF_RE.search(raw)
        or _tell_about_explicit_symbol(raw)
        or (
            _IT_PRONOUN_RE.search(raw)
            and re.search(
                r"\b(tell|about|happen|fail|failed|complete|completed|incomplete)\b",
                raw,
                re.I,
            )
            and not _ENTRY_EXPLAIN_RE.search(raw)
        )
    )
    if referent_followup and (
        ep is not None
        or has_expired_only
        or _REPORT_QUESTION_RE.search(raw)
        or _BARE_FOCUS_RE.search(raw)
        or _EXPLAIN_REFERENT_RE.search(raw)
        or _STRUCTURAL_REF_RE.search(raw)
    ):
        cand_syms = list(
            (ep.selected_symbols if ep else [])
            or memory.candidate_symbols()
        )
        if has_expired_only:
            return _memory_decision(
                decision="CANNOT_VERIFY",
                intent="report_summarize_focus",
                draft=answer_no_memory(reason="expired", expired=True),
            )
        if not ep:
            return _memory_decision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_summarize_focus",
                draft=answer_no_memory(reason="no_active_research_report"),
            )
        symbols, ambiguity = resolve_reference(raw, memory, bound_symbol=bound_symbol)
        if ambiguity:
            clarify_cands = cand_syms
            if ambiguity == "multiple_completed_symbols":
                clarify_cands = [
                    str(s["symbol"]).upper()
                    for s in _sections(ep)
                    if _is_completed(s)
                ]
            elif ambiguity in {
                "multiple_incomplete_symbols",
                "could_not_resolve_other_symbols",
            }:
                clarify_cands = [
                    str(s["symbol"]).upper()
                    for s in _sections(ep)
                    if not _is_completed(s)
                ]
            elif ambiguity == "multiple_waiting_symbols":
                clarify_cands = [
                    str(s["symbol"]).upper()
                    for s in _sections(ep)
                    if _is_waiting(s)
                ]
            return _memory_decision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_summarize_focus",
                draft=answer_no_memory(reason=ambiguity, candidates=clarify_cands),
                ep=ep,
            )
        if not symbols:
            return _memory_decision(
                decision="CLARIFICATION_REQUIRED",
                intent="report_summarize_focus",
                draft=answer_no_memory(
                    reason="no_focus_symbols", candidates=cand_syms
                ),
                ep=ep,
            )
        # Narrow discourse focus for subsequent "it/that" follow-ups
        _narrow_focus(memory, symbols)
        # Others/rest/incomplete/waiting → missing-style answer when appropriate
        if re.search(
            r"\b(others?|rest|remaining|incomplete|waiting|fail|failed|missing)\b",
            raw,
            re.I,
        ) and not _COMPLETED_ONE_RE.search(raw):
            return _memory_decision(
                decision="ANSWER_FROM_MEMORY",
                intent="report_missing",
                draft=answer_missing(ep, symbols),
                ep=ep,
                symbols=symbols,
                warnings=[
                    "ANSWER_FROM_MEMORY: remaining/incomplete/waiting symbols from report."
                ],
            )
        # "Why was it completed?" already handled above; keep summarize for tell/explain
        return _memory_decision(
            decision="ANSWER_FROM_MEMORY",
            intent="report_summarize_focus",
            draft=answer_summarize_focus(ep, symbols),
            ep=ep,
            symbols=symbols,
            warnings=[
                "ANSWER_FROM_MEMORY: summarized focus symbols from ResearchReport."
            ],
        )

    return None


def followup_to_action(decision: FollowupDecision) -> PlannedAction:
    """Map a memory decision to a PlannedAction (no tools)."""
    if decision.decision == "NEW_RESEARCH_REQUIRED":
        # Signal orchestrator/planner — empty draft; caller should continue to normal plan
        return PlannedAction(
            kind="respond",
            name="new_research_required",
            draft_text=None,
            params={
                "request_kind": decision.intent,
                "memory_decision": "NEW_RESEARCH_REQUIRED",
                "force_new_research": True,
            },
            reasoning="followup_new_research_required",
        )
    status = None
    verified = True
    if decision.decision in {"CANNOT_VERIFY"}:
        status = "CANNOT_VERIFY"
        verified = False
    elif decision.decision == "CLARIFICATION_REQUIRED":
        verified = True
    params = dict(decision.params or {})
    params.setdefault("memory_decision", decision.decision)
    params.setdefault("request_kind", decision.intent)
    if status:
        params.setdefault("semantic_status", status)
    # Decision params may already set verified=false for PARTIAL comparisons (7.4J)
    if "verified" in (decision.params or {}):
        params["verified"] = bool(decision.params.get("verified"))
    else:
        params["verified"] = verified
    if params.get("semantic_status") in {"PARTIAL", "CANNOT_VERIFY"}:
        params["verified"] = False
    return PlannedAction(
        kind="respond",
        name="answer_from_memory",
        draft_text=decision.draft_markdown,
        params=params,
        reasoning=f"followup_{decision.intent}_{decision.decision}",
    )


def enhance_current_entry_symbol(
    text: str,
    memory: ResearchMemory,
    *,
    bound_symbol: Optional[str] = None,
) -> Optional[str]:
    """Resolve ticker for current-entry gate using memory candidates."""
    known = memory.candidate_symbols()
    sym = extract_symbol(
        text,
        fallback=bound_symbol or memory.focus.primary_symbol,
        candidate_symbols=known,
    )
    return sym
