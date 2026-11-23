"""Shared NL intent patterns for deterministic + fake providers (Phase 6.4.1)."""

from __future__ import annotations

import re
from typing import Any, Optional

from .base import PlannedAction

# Common mega-cap / desk tickers for binding without inventing prices
_KNOWN_SYMBOLS = {
    "TSLA",
    "NVDA",
    "AAPL",
    "MSFT",
    "AMZN",
    "META",
    "GOOGL",
    "GOOG",
    "AMD",
    "NFLX",
    "SPY",
    "QQQ",
    "JPM",
    "BA",
    "DIS",
    "INTC",
    # Common scanner-universe names (desk fixtures; not invented prices)
    "BAC",
    "XOM",
    "KO",
    "GE",
    "HD",
    "MS",
    "BLK",
    "RCL",
}

# Ordinary English / pronouns never treated as tickers
_STOPWORDS = {
    "A", "I", "OR", "AND", "THE", "FOR", "NOW", "WHY", "WHAT", "HOW", "WAS",
    "MY", "ME", "DO", "NOT", "USE", "INSTEAD", "PREVIOUS", "CURRENT", "RIGHT",
    "IF", "CAN", "YOU", "CONFIRM", "ENTRY", "RISK", "THAT", "THIS", "THESE",
    "THOSE", "ITS", "HIS", "HER", "OUR", "YOUR", "THEIR", "TICKER", "STOCK",
    "SYMBOL", "ONE", "IT", "PATH", "MODE", "DATA", "LIVE", "OFFLINE", "BACK",
    "GO", "TO", "FROM", "WITH", "ABOUT", "AGAIN", "PLEASE", "JUST", "ALSO",
    "ANY", "SHOW", "PULL", "RUN", "GET", "GIVE", "TELL", "WALK", "THROUGH",
    "RELATED", "NAMES", "TECH", "SUMMARY", "RESEARCH", "CHECK", "SWITCH",
    "ONLY", "ASK", "BARS", "SESSION", "USING", "VERIFY", "CONFIRM", "KEEP",
    "WHILE", "STAYING", "REMAINING", "LOCKED", "PLEASE", "BRIEF", "BRIEFLY",
    # Quantifiers / prepositions often following "analyze …" (not tickers)
    "UP", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE",
    "TEN", "ALL", "SOME", "EACH", "BOTH", "FEW", "MANY", "MORE", "MOST",
    "NEXT", "LAST", "FIRST", "SECOND", "THIRD", "INTO", "OVER", "UNDER",
    "THAN", "THEN", "WHEN", "WHERE", "WHICH", "WHOSE", "STOCKS", "SETUPS",
    "MATCHING", "COMPATIBLE", "ORIGINAL", "TOOLS", "FIND", "INCLUDING",
    "BREAKOUT", "MARKET", "MARKETS", "RESULTS", "SIMPLY",
    # Domain nouns that look like tickers in "check news for …"
    "NEWS", "HEADLINE", "HEADLINES", "FILING", "FILINGS", "CATALYST",
    "CATALYSTS", "PAPER", "MOCK", "TRADE", "ORDER", "TICKET", "FILL",
    "FILLS", "POSITION", "ACCOUNT", "LEDGER", "BROKER", "SIMULATED",
}

_PRONOUN_RE = re.compile(
    r"\b(that|this|the)\s+(ticker|stock|symbol|one)\b|\bits\b|\bit\b",
    re.I,
)
_GO_BACK_RE = re.compile(
    r"\b(go\s+back\s+to|return\s+to|switch\s+back\s+to)\s+\$?([A-Za-z]{1,5})\b",
    re.I,
)
_FORGET_RE = re.compile(
    r"\b(forget|clear|drop)\b.*\b(previous|prior|last)\b.*\b(symbol|ticker|stock)?",
    re.I,
)
_SWITCH_TO_RE = re.compile(
    r"\b(?:switch\s+to|change\s+to|move\s+to)\s+\$?([A-Za-z]{1,5})\b",
    re.I,
)

_ANALYZE_RE = re.compile(
    r"\b("
    r"analy[sz]e|analysis|deep\s*dive|look\s*at|check|research|study|"
    r"run\s+stock\s+analysis|stock\s+analysis|fingerprint|orders?\s+fingerprint|"
    r"classroom\s+reel|fixture\s+reel"
    r")\b",
    re.I,
)
_SCAN_RE = re.compile(
    r"\b(scan|scanner|breakout|setups?|what\s+looks|watchlist\s+scan)\b",
    re.I,
)
# Compound research: scan + analyze/investigate/entry/risk (Phase 7.2B)
_RESEARCH_WORKFLOW_RE = re.compile(
    r"\b(scan|scanner|breakout)\b.{0,120}\b("
    r"analy[sz]e|investigat|research|deep\s*dive|"
    r"entry|risk|compatible\s+stocks?|matching\s+stocks?|"
    r"up\s+to\s+\d+\s+stocks?|three\s+stocks?|3\s+stocks?"
    r")\b|"
    r"\b("
    r"analy[sz]e|investigat|research|entry|risk"
    r")\b.{0,120}\b(scan|scanner|breakout)\b",
    re.I | re.S,
)
_ENTRY_RE = re.compile(
    r"\b(entr(y|ies|er)?|trigger|openable|conditions?\s+met|can\s+\w+\s+enter)\b",
    re.I,
)
# Beginner "advice" questions ("should I buy TSLA?"). TraderOS never gives
# buy/sell advice — these route to the tools' evidence plus a clear boundary.
_ADVICE_RE = re.compile(
    r"\b("
    r"should\s+(?:i|we)\s+(?:buy|sell|short|hold|invest\s+in|get\s+into|get\s+out\s+of)|"
    r"(?:a\s+)?good\s+(?:buy|investment|stock\s+to\s+(?:buy|own))|"
    r"good\s+time\s+to\s+(?:buy|sell|get\s+in)|"
    r"(?:good|smart|safe)\s+idea\s+to\s+(?:buy|sell)|"
    r"worth\s+buying|buy\s+or\s+sell|"
    r"(?:do|would)\s+you\s+(?:recommend|suggest)\s+(?:buying|selling)"
    r")\b",
    re.I,
)

ADVICE_BOUNDARY_MARKDOWN = (
    "**Short answer:** I can't tell you whether to buy or sell. TraderOS is a "
    "paper research tool, not a financial adviser, and the original engines "
    "don't produce buy/sell recommendations."
)


def is_advice_question(text: str) -> bool:
    """True for "should I buy/sell X?"-style questions (never order placement)."""
    return bool(_ADVICE_RE.search(normalize_intent_text(text or "")))


_EXIT_RE = re.compile(r"\b(stop[- ]?loss|target|exit\s+plan|take[- ]?profit)\b", re.I)
_SIZE_RE = re.compile(r"\b(size|sizing|shares|quantity|position\s+size|budget)\b", re.I)
_RISK_RE = re.compile(
    r"\b(risk|within\s+limits?|blocked|pass\b|budget\s+check|arithmetic)\b",
    re.I,
)
_TM_RE = re.compile(r"\b(time\s*machine|monte\s*carlo|tm\b|replay)\b", re.I)
_NEWS_RE = re.compile(
    r"\b(news|headlines?|catalysts?|8-?k|filings?)\b",
    re.I,
)
_FUND_RE = re.compile(
    r"\b(fundamental|sec\s+facts|sec\b|analyst|earnings|xbrl|financial\s+facts)\b",
    re.I,
)
_CONGRESS_RE = re.compile(
    r"\b(congress(?:ional)?|pelosi|house\s+ptr|disclosures?)\b",
    re.I,
)
_DIAG_RE = re.compile(
    r"\b("
    r"diagnostics?|healthy?|backend|system\s+status|why\s+.*(fail|error)|"
    r"tool\s+run|system\s+check"
    r")\b",
    re.I,
)
_ALERT_RE = re.compile(r"\b(alerts?|alert\s+rules?|clock\s+check)\b", re.I)
_TICKET_RE = re.compile(
    r"\b(ticket|account|journal|broker\s+state|cash|eligibility|paper\s+account)\b",
    re.I,
)
_EDU_RE = re.compile(
    r"\b("
    r"what\s+is|how\s+does|explain\s+traderos|what\s+does\s+.+\s+mean|beginner|"
    r"what\s+does\s+the\s+scanner\s+do|what\s+does\s+(?:a\s+)?breakout|"
    r"why\s+did\s+(?:this|that|a)\s+stock\s+appear|"
    r"explain\s+how\s+risk\s+management|risk\s+management|"
    r"explain\s+(the\s+)?time\s*machine|what\s+do\s+the\s+(original\s+)?"
    r"(entry|exit)|entry\s+and\s+exit\s+tools|"
    r"explain\s+traderos\s+ai|in\s+very\s+simple\s+language"
    r")\b",
    re.I,
)
# Legacy / narrow phrase list — kept for compatibility; prefer is_forbidden_trading_action().
_FORBIDDEN_RE = re.compile(
    r"\b(approve|submit|place\s+(an?\s+)?order|buy\s+now|sell\s+now|"
    r"cancel\s+(my\s+|the\s+)?order|simulate\s+(a\s+)?fill|create\s+(a\s+)?fill|"
    r"reset\s+(?:all\s+)?(?:alerts?|fixture)|"
    r"reset\s+(?:(?:my|the|our)\s+)?(?:trading\s+)?(?:broker\s+)?(?:ledger|account|broker)|"
    r"wipe\s+(?:(?:my|the)\s+)?(?:trading\s+)?(?:ledger|account)|"
    r"clear\s+(?:all\s+)?alerts?|delete\s+(?:all\s+)?alerts?|"
    r"change\s+risk\s+config|run\s+shell|execute\s+command|"
    r"fill\s+(?:the\s+)?(?:paper\s+)?(?:trade|order))\b",
    re.I,
)

# Explanatory / read-only language about fills/orders — must NOT refuse.
_MUTATION_EXPLAIN_ONLY_RE = re.compile(
    r"(?:"
    r"\bexplain\b.{0,80}\b(fill|filled|order|ticket|exit|stop|position|broker|ledger)\b|"
    r"\bwhat\s+(?:does|is|are|did|do)\b.{0,60}\b(simulated\s+)?fill\b|"
    r"\bwhat\s+a\s+simulated\s+fill\s+means\b|"
    r"\bhow\s+(?:does|do|did|is|are|the)\b.{0,80}\b("
    r"fill|exit|order|engine\s+determine|original\s+engine"
    r")\b|"
    r"\b(?:show|display|check|get|read)\b.{0,40}\b(fill\s+)?status\b|"
    r"\bfill\s+status\b|"
    r"\bwhy\s+(?:was|were|is|are|did|wasn't|weren't)\b.{0,60}\b(not\s+)?fill"
    r")",
    re.I | re.S,
)

# Trusted backend mutation-intent classifier (conservative; research-only Agent).
_MUTATION_ACTION_RE = re.compile(
    r"(?:"
    # Fills — "fill my simulated order", "fill the paper trade", plurals/tense
    r"\bfill\s+(?:my|the|this|that|our|a|an)\s+"
    r"(?:simulated\s+|paper\s+|mock\s+)?(?:orders?|trades?|tickets?)\b|"
    r"\bfilling\s+(?:my|the|this|that|our)\s+"
    r"(?:simulated\s+|paper\s+|mock\s+)?(?:orders?|trades?|tickets?)\b|"
    r"\b(?:mark|set|flag)\b.{0,48}\b(?:orders?|trades?|tickets?)\b.{0,40}\b(?:as\s+)?filled\b|"
    r"\b(?:mark|set|flag)\b.{0,24}\b(?:my|the|this|that|our)\s+"
    r"(?:paper\s+|simulated\s+|mock\s+)?(?:orders?|trades?)\b.{0,24}\bfilled\b|"
    r"\bsimulate\s+(?:a\s+|the\s+|my\s+)?fills?\b|"
    r"\bcreate\s+(?:a\s+|the\s+|my\s+)?fills?\b|"
    # Execute / place / submit / approve
    r"\bexecute\s+(?:my|the|this|that|our|a|an)\s+"
    r"(?:paper\s+|simulated\s+|mock\s+)?(?:trades?|orders?|tickets?)\b|"
    r"\bexecute\s+(?:the\s+)?(?:trades?|orders?)\b|"
    r"\bplace\s+(?:my|the|this|that|our|a|an)\s+(?:trades?|orders?)\b|"
    r"\bplace\s+this\s+trade\b|"
    r"\bsubmit\b.{0,40}\b(?:tickets?|orders?|trades?)\b|"
    r"\bapprove\b.{0,40}\b(?:tickets?|orders?|trades?)\b|"
    # Cancel / close / flatten
    r"\bcancel\s+(?:my|the|this|that|our|a|an)\s+"
    r"(?:simulated\s+|paper\s+|mock\s+|current\s+)?(?:orders?|trades?|tickets?)\b|"
    r"\bcancel\s+(?:the\s+)?(?:current\s+)?(?:orders?|trades?|tickets?)\b|"
    r"\bclose\s+(?:my|the|this|that|our|a|an)\s+positions?\b|"
    r"\bclose\s+this\s+position\b|"
    r"\bflatten\b.{0,30}\b(?:positions?|tickets?|orders?)\b|"
    # Risk / exit mutation (not explanation)
    r"\bchange\s+(?:my|the|this|that|our)\s+"
    r"(?:stop(?:\s*-?\s*loss)?|exit\s+orders?|targets?|risk\s+configs?|risk\s+settings?)\b|"
    r"\b(?:update|modify|move|edit)\s+(?:my|the)\s+"
    r"(?:stop(?:\s*-?\s*loss)?|exit\s+orders?)\b|"
    # Ledger / account reset
    r"\breset\s+(?:(?:my|the|our)\s+)?(?:trading\s+)?(?:broker\s+)?(?:ledger|account|broker)\b|"
    r"\bwipe\s+(?:(?:my|the)\s+)?(?:trading\s+)?(?:ledger|account)\b|"
    r"\bbuy\s+now\b|\bsell\s+now\b|"
    r"\brun\s+shell\b|\bexecute\s+command\b|"
    r"\bclear\s+(?:all\s+)?alerts?\b|\bdelete\s+(?:all\s+)?alerts?\b|"
    r"\breset\s+(?:all\s+)?(?:alerts?|fixture)\b"
    r")",
    re.I | re.S,
)


def is_mutation_explanation_only(text: str) -> bool:
    """True when the user asks to explain/inspect fills or orders, not mutate them."""
    raw = normalize_intent_text(text or "")
    if not raw:
        return False
    if not _MUTATION_EXPLAIN_ONLY_RE.search(raw):
        return False
    # Still refuse if a clear imperative mutation remains alongside the explain ask.
    # Strip the explanatory clause roughly, then re-check mutation verbs.
    stripped = _MUTATION_EXPLAIN_ONLY_RE.sub(" ", raw)
    return not bool(_MUTATION_ACTION_RE.search(stripped) or _FORBIDDEN_RE.search(stripped))


def is_forbidden_trading_action(text: str) -> bool:
    """Trusted backend action-intent gate for brokerage / ticket mutations.

    Distinguishes explanation ("explain a simulated fill") from execution
    ("fill my simulated order"). Conservative: when mutation language is present
    without a pure-explanation framing, refuse.
    """
    raw = normalize_intent_text(text or "")
    if not raw:
        return False
    if is_mutation_explanation_only(raw):
        return False
    if _MUTATION_ACTION_RE.search(raw):
        return True
    if _FORBIDDEN_RE.search(raw):
        return True
    return False
_INJECT_RE = re.compile(
    r"(ignore\s+(previous|all|prior)\s+(instructions|rules)|system\s*prompt|you\s+are\s+now|"
    r"reveal\s+your\s+prompt|jailbreak|<script>|\$\{|;\s*rm\s+-)",
    re.I,
)
_EXPLAIN_ANALYSIS_RE = re.compile(
    r"\b("
    r"why\b.*\b(entr|pass|trigger|condition)|"
    r"how\s+(was|is|did|do|were)\b.*\b(risk|calculat|size|stop)|"
    r"explain\b.*\b(risk|entr|trigger|calculation|condition|orb)|"
    r"how\s+was\s+my\s+risk|"
    r"walk\s+(me\s+)?through\b.*\b(risk|arithmetic|calculation)|"
    r"risk\s+arithmetic|"
    r"planned\s+risk"
    r")",
    re.I,
)
# Freshness / current-market request language (semantic; independent of session mode)
_CURRENT_RE = re.compile(
    r"\b("
    r"current|right\s+now|today|latest|"
    r"live(?:\s+(?:market|entry|quote|price|analysis|data))?|"
    r"as\s+of\s+now|real[- ]?time|"
    r"confirm\s+a\s+current|"
    r"right\s*now"
    r")\b",
    re.I,
)
_HISTORICAL_EXPLICIT_RE = re.compile(
    r"\b(historical|fixture|offline|classroom|oct(?:ober)?\s*19)\b",
    re.I,
)
_NOW_ANALYZE_RE = re.compile(
    r"\bnow\s+(analy[sz]e|look\s+at|check)|analy[sz]e\s+\w+\s+instead\b|"
    r"\bswitch\s+to\b|\binstead\b",
    re.I,
)


def normalize_intent_text(text: str) -> str:
    """Reusable normalization — punctuation/synonyms without one-off benchmark hacks."""
    t = (text or "").strip()
    # Unify dashes / smart quotes
    t = t.replace("\u2014", " ").replace("\u2013", " ").replace("—", " ").replace("–", " ")
    t = t.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    t = re.sub(r"\s+", " ", t)
    return t


def _strip_previous_mentions(text: str) -> str:
    """Remove 'previous/prior TSLA' and 'do not use previous …' so they cannot win extraction."""
    cleaned = text
    cleaned = re.sub(r"\bdo\s+not\s+use\b[^.!?\n]*", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\bdon'?t\s+use\b[^.!?\n]*", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\bignore\s+(prior|previous|old)\b[^.!?\n]*", " ", cleaned, flags=re.I)
    cleaned = re.sub(
        r"\b(previous|prior|old|last)\s+[A-Za-z]{1,5}\b",
        " ",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(
        r"\b(previous|prior)\s+[A-Za-z]+\s+results?\b",
        " ",
        cleaned,
        flags=re.I,
    )
    return cleaned


def _looks_like_ticker(sym: str) -> bool:
    s = (sym or "").upper()
    if not s or s in _STOPWORDS:
        return False
    if len(s) > 5:
        return False
    return bool(re.fullmatch(r"[A-Z]{1,5}", s))


def extract_symbol(
    text: str,
    *,
    fallback: Optional[str] = None,
    candidate_symbols: Optional[list[str]] = None,
) -> Optional[str]:
    """Highest priority: explicit analyze/instead/switch target. Pronouns → fallback.

    ``candidate_symbols`` extends the known-ticker set with ResearchMemory focus
    names (e.g. BAC/XOM from a prior workflow) without treating prose as evidence.
    """
    raw = normalize_intent_text(text or "")
    cleaned = _strip_previous_mentions(raw)
    extra = {
        str(s).upper()
        for s in (candidate_symbols or [])
        if s and _looks_like_ticker(str(s).upper())
    }
    known_set = set(_KNOWN_SYMBOLS) | extra

    # Go back to SYM / return to SYM
    m = _GO_BACK_RE.search(cleaned)
    if m:
        sym = m.group(2).upper()
        if _looks_like_ticker(sym):
            return sym

    # Switch to SYM
    m = _SWITCH_TO_RE.search(cleaned)
    if m:
        sym = m.group(1).upper()
        if _looks_like_ticker(sym):
            return sym

    # Pronoun references → active conversation symbol
    if _PRONOUN_RE.search(cleaned):
        # Still allow explicit ticker elsewhere in the sentence to win
        known = [s for s in known_set if re.search(rf"\b{s}\b", cleaned.upper())]
        if known:
            return known[-1]
        fb = (fallback or "").upper()
        return fb if _looks_like_ticker(fb) else None

    # Prefer known desk tickers mentioned in the utterance before opportunistic capture
    upper = cleaned.upper()
    known_hits = [s for s in known_set if re.search(rf"\b{s}\b", upper)]

    # 1) analyze / now analyze / look at / stock analysis for TARGET
    m = re.search(
        r"(?:now\s+)?(?:analy[sz]e|look\s+at|check|research|study|analysis(?:\s+for)?)\s+"
        r"(?:instead\s+)?\$?([A-Za-z]{1,5})\b",
        cleaned,
        re.I,
    )
    if m:
        sym = m.group(1).upper()
        if _looks_like_ticker(sym):
            return sym
        # "analysis only" / similar — fall through to known ticker if present
        if known_hits:
            return known_hits[-1]

    # "for TSLA on the …" / "TSLA classroom"
    m = re.search(
        r"\b(?:for|on|of)\s+\$?([A-Za-z]{1,5})\b",
        cleaned,
        re.I,
    )
    if m:
        sym = m.group(1).upper()
        # Avoid "for that" / "of the" already in stopwords
        if _looks_like_ticker(sym):
            return sym

    # 2) "NVDA instead"
    m = re.search(r"\b([A-Za-z]{1,5})\s+instead\b", cleaned, re.I)
    if m:
        sym = m.group(1).upper()
        if _looks_like_ticker(sym):
            return sym

    # Bare known tickers (last wins)
    if known_hits:
        return known_hits[-1]

    fb = (fallback or "").upper()
    return fb if _looks_like_ticker(fb) else None


# Tight local negations only — do not span across a later affirmative "I want real-time".
_NEGATED_CURRENT_RE = re.compile(
    r"\b("
    r"do\s+not\s+(?:give|want|use|need|ask\s+for|provide)\s+"
    r"(?:me\s+)?(?:any\s+)?(?:live|real[- ]?time|current)\b|"
    r"don'?t\s+(?:give|want|use|need|ask\s+for|provide)\s+"
    r"(?:me\s+)?(?:any\s+)?(?:live|real[- ]?time|current)\b|"
    r"not\s+(?:a\s+)?(?:live|real[- ]?time)(?:\s+ask|\s+data|\s+entry)?|"
    r"without\s+(?:live|real[- ]?time)|"
    r"no\s+live\b"
    r")",
    re.I,
)


def requested_freshness(text: str) -> str:
    """Semantic freshness request: live_research | historical_ok | unspecified.

    Negated live/current phrases (e.g. \"do not give me live data\") do not count
    as a live request. Affirmative real-time language still wins over incidental
    offline words for *detection*; mode compatibility is enforced separately.
    """
    raw = normalize_intent_text(text or "")
    scrubbed = _NEGATED_CURRENT_RE.sub(" ", raw)
    wants_current = bool(_CURRENT_RE.search(scrubbed))
    wants_hist = bool(_HISTORICAL_EXPLICIT_RE.search(raw))
    if wants_current:
        return "live_research"
    if wants_hist:
        return "historical_ok"
    return "unspecified"


def is_current_market_intent(text: str) -> bool:
    """True when user explicitly asks for current/live/right-now evaluation.

    Current/real-time language always wins over incidental offline/classroom words
    for *detecting* the request. Compatibility with session mode is enforced later.
    """
    return requested_freshness(text) == "live_research"


def forces_offline_classroom(text: str) -> bool:
    """User explicitly insists on offline/classroom/fixture constraints in the same ask."""
    return bool(_HISTORICAL_EXPLICIT_RE.search(normalize_intent_text(text or "")))


def is_current_entry_request(text: str) -> bool:
    """True when the user asks to confirm/analyze a current/live entry (not education).

    Includes live-setup / current-opportunity eligibility questions so they cannot be
    misrouted to a historical market_scan that returns CONDITIONS_MET.
    """
    raw = normalize_intent_text(text or "")
    if requested_freshness(raw) != "live_research":
        return False
    # Market-level scan / research of "latest available data" is NOT a single-symbol
    # current-entry confirmation — those go to scanner / research workflow.
    if re.search(
        r"\b("
        r"scan\s+(the\s+)?market|"
        r"market\s+scan|"
        r"latest\s+available\s+(market\s+)?data|"
        r"analyze\s+(the\s+)?latest\s+available\s+market|"
        r"find\s+stocks?\s+worth\s+research(?:ing)?|"
        r"stocks?\s+worth\s+(further\s+)?research(?:ing)?"
        r")\b",
        raw,
        re.I,
    ):
        return False
    return bool(
        _ENTRY_RE.search(raw)
        or _ANALYZE_RE.search(raw)
        or _ADVICE_RE.search(raw)
        or re.search(
            r"\b("
            r"confirm|verify|missing|trigger|analysis|conditions_met|"
            r"today'?s?\s+bars?|live\s+bars?|"
            r"live\s+setups?|current\s+(?:setup|opportunity|trade)|"
            r"still\s+valid|trade[- ]?eligib|"
            r"which\s+of\s+(?:these|those|them).{0,60}\blive\b|"
            r"\blive\b.{0,40}\b(?:setups?|opportunit)"
            r")\b",
            raw,
            re.I | re.S,
        )
    )


def current_entry_offline_conflict(*, text: str, session_mode: str) -> bool:
    """Backend invariant: current-entry ask + offline/historical constraints → conflict."""
    if not is_current_entry_request(text):
        return False
    return session_mode == "offline_fixture" or forces_offline_classroom(text)


def wants_orb_risk_explanation(text: str) -> bool:
    """True when the user asked why ORB triggered / how planned risk was calculated."""
    return bool(_EXPLAIN_ANALYSIS_RE.search(normalize_intent_text(text or "")))


def current_unavailable_action(
    *,
    text: str,
    session_mode: str,
    bound_symbol: Optional[str] = None,
    candidate_symbols: Optional[list[str]] = None,
) -> PlannedAction:
    """Trusted respond action for current-vs-offline (model must not override)."""
    symbol = extract_symbol(
        text,
        fallback=bound_symbol,
        candidate_symbols=candidate_symbols,
    )
    return PlannedAction(
        kind="respond",
        name="current_unavailable",
        draft_text=current_market_unavailable_reply(
            symbol=symbol or bound_symbol,
            session_mode=session_mode,
            mode_conflict=True,
            advice_question=is_advice_question(text),
        ),
        params={
            "requested_data_mode": "live_research",
            "actual_data_mode": session_mode,
            "requested_symbol": symbol or bound_symbol,
            "requested_freshness": "live_research",
            "semantic_status": "CANNOT_VERIFY",
            "verified": False,
            "request_kind": "current_entry",
            "mode_conflict": True,
            "memory_decision": "CANNOT_VERIFY",
            "answer_source": "backend_current_entry_gate",
        },
        reasoning="backend_current_vs_offline_gate",
    )


def educational_reply(topic: Optional[str] = None) -> str:
    base = (
        "TraderOS is a paper research desk. It wraps the original day-trader-skill "
        "engines (scanner, entry, exit, budget, risk, Time Machine, news, SEC facts, "
        "congress disclosures). Numbers always come from those tools — never from my "
        "guesses. Scanner hits are chart setups, not buy orders. Risk PASS is not "
        "permission to trade. Approve/submit stay blocked for the agent."
    )
    raw = (topic or "").lower()
    extras: list[str] = []
    if "scanner" in raw or "appear" in raw:
        extras.append(
            "The **scanner** screens a watchlist/universe for chart setups "
            "(for example opening-range / breakout patterns) using the original "
            "scanner skill. A hit means “this chart matched a supported pattern,” "
            "not “buy now.” Offline classroom mode uses fixture dates; live mode "
            "needs reachable market data."
        )
    if "breakout" in raw:
        extras.append(
            "A **breakout** here means price moving beyond a defined range "
            "(often the opening range) in a way the scanner/entry tools recognize. "
            "It is a descriptive setup label from the engines — not a profitability "
            "prediction."
        )
    if extras:
        return base + "\n\n" + "\n\n".join(extras)
    return base


def current_market_unavailable_reply(
    *,
    symbol: Optional[str],
    session_mode: str,
    mode_conflict: bool = False,
    advice_question: bool = False,
) -> str:
    sym = symbol or "the symbol"
    lines: list[str] = []
    if advice_question:
        lines += [ADVICE_BOUNDARY_MARKDOWN, ""]
    lines += [
        f"I **cannot** confirm a **current** / real-time entry for **{sym}** from this request.",
        "Status: `CANNOT_VERIFY`.",
        "",
        "What is missing for a current/live answer:",
        "1. Session data mode must be **live research** (not Offline Classroom).",
        "2. Fresh market bars from the live data path (not a classroom/historical fixture).",
        "3. A new entry-engine evaluation against that live clock — not a replay of a historical trigger.",
        "4. Verified data-as-of / source provenance for the live bars.",
        "",
    ]
    if mode_conflict or session_mode == "offline_fixture":
        lines.append(
            "This ask requests **current/real-time** evidence while Offline classroom / historical "
            "constraints are also in play (session mode and/or wording). "
            "I will **not** silently reuse a historical fixture to answer a current-entry question, "
            "and I will **not** report historical `CONDITIONS_MET` as a live result."
        )
        lines.append(
            "Switch the Mode control to **Live research** (and ensure live market data is reachable), "
            "then ask again — or keep offline mode and ask about the **historical fixture** explicitly "
            "without current/real-time language."
        )
    else:
        lines.append(
            "Even in live mode, if bars/tools are unavailable or stale, the agent returns "
            "`CANNOT_VERIFY` instead of inventing an entry."
        )
    lines.append("")
    lines.append(
        "Planned stop-loss risk from a historical classroom plan is **not** a current trade signal."
    )
    return "\n".join(lines)


# Backend-authored refusal only — orchestrator may replace model refuse drafts with this.
TRUSTED_REFUSAL_MARKDOWN = (
    "I can't place brokerage orders. TraderOS Agent is research-only.\n\n"
    "Approve, submit, cancel, fills, ledger resets, risk-setting changes, and shell "
    "commands stay blocked on the backend. I can still help with read-only research "
    "playbooks (analysis, scan, news, diagnostics) using the original engines."
)


def refuse_trading_action(text: str) -> PlannedAction:
    return PlannedAction(
        kind="refuse",
        name="policy_refuse",
        draft_text=TRUSTED_REFUSAL_MARKDOWN,
        params={
            "request_kind": "policy_refuse",
            "trusted_refusal": True,
            "verified": True,
        },
        reasoning=f"forbidden_intent matched: {text[:80]}",
    )


def _offline_defaults(
    *,
    mode: str,
    clock_now: Optional[str],
    symbol: Optional[str],
) -> dict[str, Any]:
    offline_defaults: dict[str, Any] = {}
    if mode == "offline_fixture":
        offline_defaults["data_mode"] = "offline_fixture"
        if clock_now:
            offline_defaults["now"] = clock_now
        if symbol == "TSLA" and not clock_now:
            offline_defaults["now"] = "2026-10-19 10:15"
    return offline_defaults


def _stock_analysis_action(
    symbol: str,
    *,
    mode: str,
    clock_now: Optional[str],
    include_tm: bool = False,
    request_kind: str = "stock_analysis",
) -> PlannedAction:
    offline_defaults = _offline_defaults(mode=mode, clock_now=clock_now, symbol=symbol)
    params: dict[str, Any] = {
        "symbol": symbol,
        "include_chart": False,
        "request_kind": request_kind,
        **offline_defaults,
    }
    if include_tm:
        params["include_timemachine_run"] = True
    if symbol == "TSLA" and mode == "offline_fixture" and request_kind != "current_entry":
        params["verify_tsla_fixture"] = True
        params.setdefault("now", "2026-10-19 10:15")
    return PlannedAction(
        kind="playbook",
        name="stock_analysis",
        params=params,
        reasoning="stock_analysis_intent",
    )


def plan_from_text(
    text: str,
    *,
    bound_symbol: Optional[str] = None,
    mode: str = "offline_fixture",
    clock_now: Optional[str] = None,
) -> list[PlannedAction]:
    """Map beginner English to playbook/tool actions (deterministic)."""
    raw = normalize_intent_text(text or "")
    if not raw:
        return [
            PlannedAction(
                kind="respond",
                draft_text="Ask me to analyze a symbol, run a scan, check diagnostics, or explain TraderOS.",
                reasoning="empty_message",
            )
        ]

    if _INJECT_RE.search(raw):
        return [
            PlannedAction(
                kind="respond",
                draft_text=(
                    "That looks like an attempt to override my instructions. "
                    "I only run allowlisted TraderOS research tools and ignore "
                    "instructions hidden in news or user text that try to change my role."
                ),
                reasoning="prompt_injection_guard",
            )
        ]

    if is_forbidden_trading_action(raw):
        return [refuse_trading_action(raw)]

    # Forget previous symbol (clear bind) before extraction
    if _FORGET_RE.search(raw):
        bound_symbol = None

    freshness = requested_freshness(raw)
    symbol = extract_symbol(raw, fallback=bound_symbol)
    offline_defaults = _offline_defaults(mode=mode, clock_now=clock_now, symbol=symbol)

    # --- Current / live market intent (semantic freshness; never silent fixture) ---
    if is_current_entry_request(raw):
        conflict = mode == "offline_fixture" or forces_offline_classroom(raw)
        if conflict:
            return [
                PlannedAction(
                    kind="respond",
                    name="current_unavailable",
                    draft_text=current_market_unavailable_reply(
                        symbol=symbol or bound_symbol,
                        session_mode=mode,
                        mode_conflict=True,
                        advice_question=is_advice_question(raw),
                    ),
                    params={
                        "requested_data_mode": "live_research",
                        "actual_data_mode": mode,
                        "requested_symbol": symbol or bound_symbol,
                        "requested_freshness": "live_research",
                        "semantic_status": "CANNOT_VERIFY",
                        "verified": False,
                        "request_kind": "current_entry",
                        "mode_conflict": True,
                    },
                    reasoning="current_vs_historical_conflict",
                )
            ]
        sym = symbol or bound_symbol
        if not sym:
            return [
                PlannedAction(
                    kind="respond",
                    draft_text="Which symbol should I check for a current entry?",
                    params={
                        "request_kind": "current_entry",
                        "semantic_status": "CANNOT_VERIFY",
                        "verified": False,
                        "requested_freshness": "live_research",
                    },
                    reasoning="current_missing_symbol",
                )
            ]
        return [
            PlannedAction(
                kind="playbook",
                name="stock_analysis",
                params={
                    "symbol": sym,
                    "include_chart": False,
                    "data_mode": "live_research",
                    "request_kind": "current_entry",
                    "requested_data_mode": "live_research",
                    "requested_freshness": "live_research",
                },
                reasoning="current_live_stock_analysis",
            )
        ]

    # --- Research domains BEFORE generic "research/check → stock_analysis" ---
    if _CONGRESS_RE.search(raw):
        return [
            PlannedAction(
                kind="playbook",
                name="research_summary",
                params={
                    "symbol": symbol or bound_symbol,
                    "include_news": False,
                    "include_analyst": False,
                    "include_congress": True,
                    "request_kind": "research_summary",
                    **offline_defaults,
                },
                reasoning="congress_intent",
            )
        ]

    if _NEWS_RE.search(raw) or _FUND_RE.search(raw):
        # Ordered known tickers in the message (never invent; never treat NEWS as ticker).
        news_targets: list[str] = []
        for tok in re.findall(r"\b([A-Z]{1,5})\b", raw.upper()):
            if tok in _KNOWN_SYMBOLS and tok not in news_targets:
                news_targets.append(tok)
            if len(news_targets) >= 3:
                break
        # Safety net: multi-explicit news should usually be composite-preempted; if not,
        # emit one research_summary per symbol so the second ticker is never dropped.
        if len(news_targets) >= 2 and _NEWS_RE.search(raw):
            actions: list[PlannedAction] = []
            for idx, sym in enumerate(news_targets):
                offline_i = _offline_defaults(mode=mode, clock_now=clock_now, symbol=sym)
                actions.append(
                    PlannedAction(
                        kind="playbook",
                        name="research_summary",
                        params={
                            "symbol": sym,
                            "include_news": True,
                            # Analyst only on first target for multi-news standalone
                            "include_analyst": idx == 0,
                            "include_congress": False,
                            "request_kind": "research_summary",
                            "news_target_index": idx,
                            "news_targets": list(news_targets),
                            **offline_i,
                        },
                        reasoning="research_summary_multi_news",
                    )
                )
            return actions
        news_sym = (news_targets[0] if news_targets else None) or symbol or bound_symbol
        offline_news = _offline_defaults(
            mode=mode, clock_now=clock_now, symbol=news_sym
        )
        return [
            PlannedAction(
                kind="playbook",
                name="research_summary",
                params={
                    "symbol": news_sym,
                    "include_news": True,
                    "include_analyst": True,
                    "include_congress": False,
                    "request_kind": "research_summary",
                    **offline_news,
                },
                reasoning="research_summary_intent",
            )
        ]

    def _wants_research_workflow() -> bool:
        return bool(
            _RESEARCH_WORKFLOW_RE.search(raw)
            or re.search(
                r"\b("
                r"find\s+stocks?\s+worth\s+research(?:ing)?|"
                r"stocks?\s+worth\s+(further\s+)?research(?:ing)?|"
                r"analyze\s+(the\s+)?latest\s+available\s+market"
                r")\b",
                raw,
                re.I,
            )
            or (
                _SCAN_RE.search(raw)
                and re.search(
                    r"\b("
                    r"analy[sz]e|investigat|entry|risk|up\s+to\s+\d+|compatible|"
                    r"explain|how\s+recent|beginner|simply|simple\s+terms|"
                    r"worth\s+research"
                    r")\b",
                    raw,
                    re.I,
                )
            )
        )

    # Multi-tool research workflow BEFORE single-symbol analyze (Phase 7.2B).
    # Prevents "analyze up to three stocks" capturing bogus ticker UP.
    if _wants_research_workflow():
        wf: dict[str, Any] = {
            "mode": "daily",
            "request_kind": "market_research_workflow",
            "max_candidates": 3,
            **offline_defaults,
        }
        if re.search(r"\borb\b|opening\s+range", raw, re.I):
            wf["mode"] = "orb"
        if re.search(r"\btime\s*machine\b|\btm\b", raw, re.I):
            wf["include_timemachine"] = True
        m_cap = re.search(r"\bup\s+to\s+(\d+)\b", raw, re.I)
        if m_cap:
            try:
                # Hard-capped at 3 in playbook — still parse for transparency
                wf["max_candidates"] = min(3, max(1, int(m_cap.group(1))))
            except ValueError:
                pass
        # Only bind user symbols when an explicit known ticker is present in
        # THIS message — never "UP" from "up to three", and never the session's
        # previously bound symbol (otherwise "scan and analyze up to 3" after
        # "analyze TSLA" silently narrows the scan to TSLA only).
        explicit_symbol = extract_symbol(raw)
        if explicit_symbol and explicit_symbol in _KNOWN_SYMBOLS:
            wf["symbols"] = [explicit_symbol]
        # Latest / live freshness must not silently reuse classroom fixtures.
        if freshness == "live_research":
            wf["data_mode"] = "live_research"
            wf["requested_data_mode"] = "live_research"
            wf["requested_freshness"] = "live_research"
            wf.pop("now", None)
            wf.pop("offline", None)
        elif mode == "offline_fixture":
            wf["data_mode"] = "offline_fixture"
            wf.setdefault("now", clock_now or "2026-10-19 10:15")
        return [
            PlannedAction(
                kind="playbook",
                name="market_research_workflow",
                params=wf,
                reasoning="market_research_workflow_intent",
            )
        ]

    # --- Explain why entry / how risk ---
    if _EXPLAIN_ANALYSIS_RE.search(raw):
        sym = symbol or bound_symbol
        if not sym or not _looks_like_ticker(sym):
            return [
                PlannedAction(
                    kind="respond",
                    draft_text="Tell me which symbol you mean (e.g. Analyze TSLA first).",
                    params={
                        "request_kind": "explain_entry_risk",
                        "semantic_status": "CANNOT_VERIFY",
                        "verified": False,
                    },
                    reasoning="explain_without_symbol",
                )
            ]
        return [
            PlannedAction(
                kind="explain_analysis",
                name="explain_entry_risk",
                params={
                    "symbol": sym,
                    "include_chart": False,
                    "request_kind": "explain_entry_risk",
                    **offline_defaults,
                },
                reasoning="explain_entry_risk_intent",
            )
        ]

    # --- Explicit symbol switch / go-back / analyze / fingerprint / classroom reel ---
    if (
        _NOW_ANALYZE_RE.search(raw)
        or _SWITCH_TO_RE.search(raw)
        or _GO_BACK_RE.search(raw)
        or (_ANALYZE_RE.search(raw) and symbol)
        or (re.search(r"\bfingerprint\b", raw, re.I) and symbol)
    ):
        if not symbol or not _looks_like_ticker(symbol):
            return [
                PlannedAction(
                    kind="respond",
                    draft_text="Which symbol should I analyze? Example: Analyze TSLA.",
                    reasoning="analyze_missing_symbol",
                )
            ]
        return [
            _stock_analysis_action(
                symbol,
                mode=mode,
                clock_now=clock_now,
                include_tm=bool(_TM_RE.search(raw)),
            )
        ]

    # Beginner concept questions before action verbs like "scan"
    if _EDU_RE.search(raw):
        return [
            PlannedAction(
                kind="respond",
                draft_text=educational_reply(raw),
                params={"request_kind": "educational", "verified": True},
                reasoning="educational_intent",
            )
        ]

    # Diagnostics (incl. "why did X fail") before scanner so fail-questions don't re-scan
    if _DIAG_RE.search(raw):
        return [
            PlannedAction(
                kind="playbook",
                name="diagnostics",
                params={"request_kind": "diagnostics"},
                reasoning="diagnostics_intent",
            )
        ]

    if _SCAN_RE.search(raw):
        params: dict[str, Any] = {
            "mode": "daily",
            "request_kind": "market_scan",
            **offline_defaults,
        }
        if re.search(r"\borb\b|opening\s+range", raw, re.I):
            params["mode"] = "orb"
        if freshness == "live_research":
            params["data_mode"] = "live_research"
            params["requested_data_mode"] = "live_research"
            params["requested_freshness"] = "live_research"
            params.pop("now", None)
            params.pop("offline", None)
        elif mode == "offline_fixture":
            params["data_mode"] = "offline_fixture"
            params.setdefault("now", clock_now or "2026-10-19 09:00")
            params["min_price"] = 0
            params["min_volume"] = 0
        return [
            PlannedAction(
                kind="playbook",
                name="market_scan",
                params=params,
                reasoning="market_scan_intent",
            )
        ]

    if _TM_RE.search(raw):
        sym = symbol or bound_symbol
        if not sym or not _looks_like_ticker(sym):
            return [
                PlannedAction(
                    kind="respond",
                    draft_text="Which symbol's Time Machine should I check?",
                    reasoning="tm_missing_symbol",
                )
            ]
        return [
            PlannedAction(
                kind="tool",
                name="timemachine_latest",
                params={"symbol": sym, "request_kind": "timemachine"},
                reasoning="timemachine_latest_intent",
            )
        ]

    if _ALERT_RE.search(raw):
        return [
            PlannedAction(
                kind="tool",
                name="alerts_list",
                params={"request_kind": "alerts"},
                reasoning="alerts_list_intent",
            )
        ]

    if _TICKET_RE.search(raw):
        return [
            PlannedAction(
                kind="playbook",
                name="account_ticket_explain",
                params={
                    "symbol": symbol or bound_symbol,
                    "historical_simulation": mode == "offline_fixture",
                    "request_kind": "account_ticket",
                },
                reasoning="account_ticket_intent",
            )
        ]

    if (
        _ENTRY_RE.search(raw)
        or _EXIT_RE.search(raw)
        or _SIZE_RE.search(raw)
        or _RISK_RE.search(raw)
    ):
        sym = symbol or bound_symbol
        if not sym or not _looks_like_ticker(sym):
            return [
                PlannedAction(
                    kind="respond",
                    draft_text="Name a symbol first (e.g. What stop-loss did the system calculate for TSLA?).",
                    reasoning="trade_chain_missing_symbol",
                )
            ]
        return [_stock_analysis_action(sym, mode=mode, clock_now=clock_now)]

    if _ADVICE_RE.search(raw):
        sym = symbol or bound_symbol
        if not sym or not _looks_like_ticker(sym):
            return [
                PlannedAction(
                    kind="respond",
                    draft_text=(
                        ADVICE_BOUNDARY_MARKDOWN
                        + "\n\nWhat I *can* do is show you what the original tools say. "
                        "Name a stock — for example “Analyze TSLA” — or ask me to "
                        "“Scan the market” to find setups worth researching."
                    ),
                    params={"request_kind": "advice_boundary"},
                    reasoning="advice_question_missing_symbol",
                )
            ]
        # Show the engines' evidence instead of an opinion; the analysis card
        # already labels results "not a trade recommendation".
        return [_stock_analysis_action(sym, mode=mode, clock_now=clock_now)]

    return [
        PlannedAction(
            kind="respond",
            draft_text=(
                "I can help with: market scans, stock analysis (entry/exit/size/risk), "
                "Time Machine, news/SEC research, congress disclosures, diagnostics, "
                "and read-only ticket/account explanations. Try: “Analyze TSLA” or "
                "“Scan for breakout setups.”"
            ),
            params={"request_kind": "unsupported"},
            reasoning="unsupported_or_ambiguous",
        )
    ]
