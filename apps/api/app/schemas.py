"""Pydantic request bodies for Phase 1 APIs with Step 5 validation."""

from __future__ import annotations

import re
from typing import Any, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]{0,9}$")
_STOP_RE = re.compile(r"^(or-mid|or-low|price:\d+(\.\d+)?|pct:\d+(\.\d+)?|atr:\d+(\.\d+)?)$")
_TARGET_RE = re.compile(r"^(\d+(\.\d+)?R|price:\d+(\.\d+)?)$")


class UniverseScanRequest(BaseModel):
    offline: Optional[str] = None
    pause: Optional[float] = Field(default=None, ge=0)
    no_write: bool = False
    timeout_sec: float = Field(default=120.0, gt=0, le=3600)

    @field_validator("offline")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("path must not contain NUL")
        return v


class DailyScanRequest(BaseModel):
    symbols: Optional[Union[str, List[str]]] = None
    watchlist: Optional[str] = None
    universe: Optional[str] = None
    limit: Optional[int] = Field(default=None, ge=1)
    min_price: Optional[float] = None
    min_volume: Optional[int] = Field(default=None, ge=0)
    offline: Optional[str] = None
    now: Optional[str] = None
    pause: Optional[float] = Field(default=None, ge=0)
    show: Optional[int] = Field(default=None, ge=0)
    quiet: bool = False
    no_write: bool = False
    timeout_sec: float = Field(default=600.0, gt=0, le=7200)

    @model_validator(mode="after")
    def _symbols_xor_watchlist(self) -> "DailyScanRequest":
        if self.symbols is not None and self.watchlist is not None:
            raise ValueError("pass symbols or watchlist, not both")
        return self

    @field_validator("offline", "watchlist", "universe")
    @classmethod
    def _no_nul_paths(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("path must not contain NUL")
        return v


class OrbScanRequest(DailyScanRequest):
    or_minutes: Optional[int] = Field(default=None, ge=5, le=120)
    max_confirm: Optional[int] = Field(default=None, ge=0)
    at: Optional[str] = None
    until: Optional[str] = None
    config: Optional[str] = None


def request_to_options(body: BaseModel) -> dict[str, Any]:
    return body.model_dump(exclude_none=True)


# --- Phase 1 Step 3: entry / exit / budget / risk ---------------------------------


class EntryCheckRequest(BaseModel):
    symbol: str
    setup: str = "orb"
    or_minutes: Optional[int] = Field(default=None, ge=5, le=120)
    interval: Optional[str] = None
    level: Optional[float] = None
    min_volume_x: Optional[float] = None
    side: str = "buy"
    now: Optional[str] = None
    offline: Optional[str] = None
    config: Optional[str] = None
    write: bool = False
    timeout_sec: float = Field(default=60.0, gt=0, le=600)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: str) -> str:
        s = (v or "").strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("setup")
    @classmethod
    def _setup(cls, v: str) -> str:
        if v not in ("orb", "level"):
            raise ValueError("setup must be orb or level")
        return v

    @field_validator("interval")
    @classmethod
    def _interval(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in ("5m", "1m"):
            raise ValueError("interval must be 5m or 1m")
        return v

    @field_validator("side")
    @classmethod
    def _side(cls, v: str) -> str:
        if v not in ("buy", "long"):
            raise ValueError("v2 entry plans longs only")
        return v


class ExitPlanRequest(BaseModel):
    symbol: Optional[str] = None
    from_path: Optional[str] = Field(default=None, alias="from")
    entry: Optional[float] = None
    or_high: Optional[float] = None
    or_low: Optional[float] = None
    or_minutes: Optional[int] = None
    setup: Optional[str] = None
    date: Optional[str] = None
    time: Optional[str] = None
    entry_bar: Optional[int] = None
    interval: Optional[str] = None
    side: Optional[str] = None
    stop: Optional[str] = "or-mid"
    target: Optional[str] = "2R"
    flat_by: Optional[str] = None
    config: Optional[str] = None
    offline: Optional[str] = None
    now: Optional[str] = None
    write: bool = True
    timeout_sec: float = Field(default=60.0, gt=0, le=600)

    model_config = {"populate_by_name": True}

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("stop")
    @classmethod
    def _stop(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not _STOP_RE.match(v):
            raise ValueError("stop must be or-mid, or-low, price:X, pct:X, or atr:K")
        return v

    @field_validator("target")
    @classmethod
    def _target(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not _TARGET_RE.match(v) and not (v.endswith("R") and v[:-1].replace(".", "", 1).isdigit()):
            raise ValueError("target must be like 1R/2R or price:X")
        return v


class BudgetSizeRequest(BaseModel):
    symbol: Optional[str] = None
    plan: Optional[str] = None
    config: Optional[str] = None
    budget: Optional[float] = Field(default=None, gt=0)
    limit: Optional[Union[bool, float, str]] = None
    prices: Optional[str] = None
    portfolio: Optional[str] = None
    now: Optional[str] = None
    write: bool = True
    timeout_sec: float = Field(default=60.0, gt=0, le=600)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s


class RiskCheckRequest(BaseModel):
    symbol: Optional[str] = None
    orders: Optional[str] = None
    config: Optional[str] = None
    portfolio: Optional[str] = None
    prices: Optional[str] = None
    state: Optional[str] = None
    now: Optional[str] = None
    today: Optional[str] = None
    out: Optional[str] = None
    no_write: bool = False
    timeout_sec: float = Field(default=60.0, gt=0, le=600)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s


# --- Phase 4.4: Congressional Disclosures -----------------------------------------


class CongressResearchRequest(BaseModel):
    """ptr.py index flags."""

    members: Optional[List[str]] = None
    member: Optional[str] = None
    year: Optional[int] = Field(default=None, ge=2012, le=2035)
    since: Optional[str] = None
    filing_type: Optional[str] = "P"  # '' for all
    limit: Optional[int] = Field(default=50, ge=1, le=5000)
    offline: Optional[str] = None
    symbol: Optional[str] = None  # presentation note only for index
    persist: bool = True
    timeout_sec: float = Field(default=120.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("since", "offline", "member", "filing_type")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class CongressNewRequest(BaseModel):
    members: Optional[List[str]] = None
    member: Optional[str] = None
    year: Optional[int] = Field(default=None, ge=2012, le=2035)
    today: Optional[str] = None
    offline: Optional[str] = None
    dry_run: bool = False
    read: bool = False
    tickers: Optional[List[str]] = None
    symbol: Optional[str] = None
    persist: bool = True
    timeout_sec: float = Field(default=180.0, gt=0, le=600)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("tickers")
    @classmethod
    def _tickers(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        out: List[str] = []
        for raw in v:
            s = (raw or "").strip().upper()
            if not _SYMBOL_RE.match(s):
                raise ValueError(f"invalid ticker {raw!r}")
            out.append(s)
        return out


class CongressParseRequest(BaseModel):
    text_file: Optional[str] = None
    path: Optional[str] = None
    filed: Optional[str] = None
    tickers: Optional[List[str]] = None
    symbol: Optional[str] = None
    persist: bool = True
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("tickers")
    @classmethod
    def _tickers(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        out: List[str] = []
        for raw in v:
            s = (raw or "").strip().upper()
            if not _SYMBOL_RE.match(s):
                raise ValueError(f"invalid ticker {raw!r}")
            out.append(s)
        return out

    @field_validator("text_file", "path", "filed")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class CongressFetchRequest(BaseModel):
    doc_id: str
    year: Optional[int] = Field(default=None, ge=2012, le=2035)
    filed: Optional[str] = None
    symbol: Optional[str] = None
    persist: bool = True
    timeout_sec: float = Field(default=120.0, gt=0, le=300)

    @field_validator("doc_id")
    @classmethod
    def _doc(cls, v: str) -> str:
        s = (v or "").strip()
        if not re.fullmatch(r"\d{5,12}", s):
            raise ValueError("doc_id must be 5–12 digits")
        return s


class CongressImportTextRequest(BaseModel):
    text: str
    doc_id: Optional[str] = None


# --- Phase 5.1: Paper tickets (ticket.py — no broker HTTP) ------------------------


class TicketsShowRequest(BaseModel):
    symbol: Optional[str] = None
    index: Optional[int] = Field(default=None, ge=1, le=100)
    orders: Optional[str] = None
    risk: Optional[str] = None
    state: Optional[str] = None
    config: Optional[str] = None
    now: Optional[str] = None
    today: Optional[str] = None
    persist: bool = True
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("now", "today", "orders", "risk", "state", "config")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class TicketsApproveRequest(BaseModel):
    index: int = Field(ge=1, le=100)
    reply: str
    confirm: bool = False
    acknowledge_historical_fixture: bool = False
    symbol: Optional[str] = None
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)


class TicketsHistoricalPrepareRequest(BaseModel):
    """Prepare isolated historical_simulation risk + ticket preview (no production writes)."""

    symbol: Optional[str] = "TSLA"
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return "TSLA"
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s


class TicketsHistoricalShowRequest(BaseModel):
    symbol: Optional[str] = None
    index: Optional[int] = Field(default=None, ge=1, le=100)
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s


class TicketsHistoricalApproveRequest(BaseModel):
    """Explicit yes into trader/state/historical_simulation/broker.json only."""

    index: int = Field(ge=1, le=100)
    reply: str
    confirm: bool = False
    acknowledge_historical_simulation: bool = False
    symbol: Optional[str] = None
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("reply")
    @classmethod
    def _reply(cls, v: str) -> str:
        s = (v or "").strip()
        if not s or "\x00" in s:
            raise ValueError("reply required")
        if len(s) > 500:
            raise ValueError("reply too long")
        return s

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s


class TicketsDeclineRequest(BaseModel):
    index: int = Field(ge=1, le=100)
    confirm: bool = False
    reply: Optional[str] = None
    symbol: Optional[str] = None
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)


class TicketsFlattenRequest(BaseModel):
    symbol: str
    qty: Optional[float] = Field(default=None, ge=0)
    confirm: bool = False
    confirm_replace_orders: bool = False
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: str) -> str:
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s


class TicketsResultRequest(BaseModel):
    index: int = Field(ge=1, le=100)
    status: str
    confirm: bool = False
    acknowledge_no_broker: bool = False
    broker_id: Optional[str] = None
    note: Optional[str] = None
    filled_qty: Optional[float] = None
    filled_price: Optional[float] = None
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        s = (v or "").strip().lower()
        if s not in {"placed", "denied", "failed"}:
            raise ValueError("status must be placed|denied|failed")
        return s


class TicketsFillRequest(BaseModel):
    symbol: str
    side: str
    qty: float = Field(gt=0)
    price: float = Field(gt=0)
    confirm: bool = False
    acknowledge_no_broker: bool = False
    date: Optional[str] = None
    now: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: str) -> str:
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("side")
    @classmethod
    def _side(cls, v: str) -> str:
        s = (v or "").strip().lower()
        if s not in {"buy", "sell"}:
            raise ValueError("side must be buy|sell")
        return s


class TicketsLogRequest(BaseModel):
    all: bool = False
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=30.0, gt=0, le=120)


# --- Phase 5.2: Paper BrokerAdapter (reads + preview; no submit) ------------------


class BrokerPreviewRequest(BaseModel):
    """Combine ticket decision + risk + provider validation. Never submits."""

    index: int = Field(default=1, ge=1, le=100)
    symbol: Optional[str] = None
    persist: bool = True
    client_order_id: Optional[str] = None
    # Diagnostic only — eligibility uses real NY clock; pinning blocks eligibility
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _sym(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid symbol")
        return s

    @field_validator("client_order_id", "now", "today")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class MockBrokerPreviewRequest(BaseModel):
    index: int = Field(default=1, ge=1, le=100)
    symbol: Optional[str] = None
    client_order_id: Optional[str] = None
    execution_mode: str = "fill_parent"
    historical_simulation: bool = False
    now: Optional[str] = None
    today: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _sym(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid symbol")
        return s

    @field_validator("execution_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        allowed = {"fill_parent", "partial_parent", "accept", "reject"}
        if v not in allowed:
            raise ValueError(f"execution_mode must be one of {sorted(allowed)}")
        return v


class MockBrokerSubmitRequest(BaseModel):
    confirmation_token: str
    confirm: bool = False
    acknowledge_mock_execution: bool = False
    historical_simulation: bool = False
    execution_mode: Optional[str] = None
    client_order_id: Optional[str] = None
    reject_reason: Optional[str] = None
    index: Optional[int] = Field(default=None, ge=1, le=100)
    symbol: Optional[str] = None
    now: Optional[str] = None
    today: Optional[str] = None


class MockBrokerCancelRequest(BaseModel):
    confirm: bool = False
    historical_simulation: bool = False


class MockBrokerFillRequest(BaseModel):
    confirm: bool = False
    historical_simulation: bool = False
    qty: Optional[float] = Field(default=None, gt=0)
    price: Optional[float] = Field(default=None, gt=0)


# --- Phase 4.3: Alerts ------------------------------------------------------------


class AlertsClockRequest(BaseModel):
    now: Optional[str] = None
    timeout_sec: float = Field(default=30.0, gt=0, le=120)

    @field_validator("now")
    @classmethod
    def _no_nul_now(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class AlertsAddRequest(BaseModel):
    """Mirrors alerts.py add (TOOL_CONTRACTS). No delete — engine has none."""

    symbol: Optional[str] = None
    above: Optional[float] = None
    below: Optional[float] = None
    stop: Optional[float] = None
    target: Optional[float] = None
    pct: Optional[float] = Field(default=None, gt=0)
    opening_bell: bool = False
    at: Optional[str] = None
    from_plan: bool = False
    plan: Optional[str] = None
    config: Optional[str] = None
    label: Optional[str] = None
    before_close: bool = False
    date: Optional[str] = None
    direction: Optional[str] = None
    rearm: bool = False
    note: Optional[str] = None
    id: Optional[str] = None
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("direction")
    @classmethod
    def _direction(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in ("up", "down"):
            raise ValueError("direction must be up or down")
        return v

    @field_validator("plan", "config", "label", "note", "at", "date", "id")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class AlertsCheckRequest(BaseModel):
    source: Optional[str] = "yahoo"
    offline: Optional[str] = None
    now: Optional[str] = None
    no_write: bool = False
    persist: bool = True
    symbol: Optional[str] = None  # presentation filter only
    timeout_sec: float = Field(default=90.0, gt=0, le=300)

    @field_validator("source")
    @classmethod
    def _source(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return "yahoo"
        if v not in ("yahoo", "stooq"):
            raise ValueError("source must be yahoo or stooq")
        return v

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("offline", "now")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


class AlertsResetRequest(BaseModel):
    id: str
    timeout_sec: float = Field(default=30.0, gt=0, le=120)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        s = (v or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", s):
            raise ValueError("invalid alert id")
        return s


class AlertsQuoteRequest(BaseModel):
    symbols: Optional[List[str]] = None
    holdings: bool = False
    source: Optional[str] = "yahoo"
    offline: Optional[str] = None
    now: Optional[str] = None
    write: bool = False
    timeout_sec: float = Field(default=60.0, gt=0, le=300)

    @field_validator("symbols")
    @classmethod
    def _symbols(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        out: List[str] = []
        for raw in v:
            s = (raw or "").strip().upper()
            if not _SYMBOL_RE.match(s):
                raise ValueError(f"invalid ticker symbol {raw!r}")
            out.append(s)
        return out

    @field_validator("source")
    @classmethod
    def _source(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return "yahoo"
        if v not in ("yahoo", "stooq"):
            raise ValueError("source must be yahoo or stooq")
        return v

    @field_validator("offline", "now")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


# --- Phase 4.2: Company Analyst ---------------------------------------------------


class AnalystResearchRequest(BaseModel):
    """Flags mirror trader-analyst/facts.py (TOOL_CONTRACTS)."""

    tickers: Optional[List[str]] = None
    symbol: Optional[str] = None  # convenience single-ticker alias
    cik: Optional[str] = None
    quarters: Optional[int] = Field(default=6, ge=1, le=40)
    no_filings: bool = False
    write_metrics: bool = False
    metrics_path: Optional[str] = None
    user_agent: Optional[str] = None
    config: Optional[str] = None
    offline: Optional[str] = None
    persist: bool = True
    timeout_sec: float = Field(default=120.0, gt=0, le=600)

    @field_validator("tickers")
    @classmethod
    def _tickers(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        out: List[str] = []
        for raw in v:
            s = (raw or "").strip().upper()
            if not _SYMBOL_RE.match(s):
                raise ValueError(f"invalid ticker symbol {raw!r}")
            out.append(s)
        return out

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("cik")
    @classmethod
    def _cik(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        s = v.strip()
        if not re.fullmatch(r"\d{1,10}", s):
            raise ValueError("cik must be 1–10 digits")
        return s

    @field_validator("config", "offline", "metrics_path", "user_agent")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v

    @model_validator(mode="after")
    def _xor_tickers_cik(self) -> "AnalystResearchRequest":
        has_tick = bool(self.tickers) or bool(self.symbol)
        if has_tick and self.cik:
            raise ValueError("pass tickers/symbol or cik, not both")
        if not has_tick and not self.cik:
            raise ValueError("pass tickers, symbol, or cik")
        return self


# --- Phase 4.1: News --------------------------------------------------------------


class NewsCheckRequest(BaseModel):
    """Flags mirror trader-news/news.py (TOOL_CONTRACTS)."""

    tickers: Optional[List[str]] = None
    hours: Optional[float] = Field(default=None, gt=0, le=720)
    show_all: bool = False
    forms: Optional[str] = None
    no_sec: bool = False
    no_moves: bool = False
    move_pct: Optional[float] = Field(default=None, gt=0)
    user_agent: Optional[str] = None
    config: Optional[str] = None
    offline: Optional[str] = None
    now: Optional[str] = None
    dry_run: bool = False
    persist: bool = True
    portfolio: Optional[str] = None
    watchlist: Optional[str] = None
    plan: Optional[str] = None
    state: Optional[str] = None
    timeout_sec: float = Field(default=120.0, gt=0, le=600)

    @field_validator("tickers")
    @classmethod
    def _tickers(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        out: List[str] = []
        for raw in v:
            s = (raw or "").strip().upper()
            if not _SYMBOL_RE.match(s):
                raise ValueError(f"invalid ticker symbol {raw!r}")
            out.append(s)
        return out

    @field_validator(
        "config",
        "offline",
        "now",
        "portfolio",
        "watchlist",
        "plan",
        "state",
        "forms",
        "user_agent",
    )
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v


# --- Phase 3.2: Time Machine ------------------------------------------------------


class TimeMachineRunRequest(BaseModel):
    """Flags mirror trader-timemachine/timemachine.py run (TOOL_CONTRACTS)."""

    plan: Optional[str] = None
    symbol: Optional[str] = None
    side: str = "buy"
    date: Optional[str] = None
    entry: Optional[float] = None
    stop: Optional[float] = None
    target: Optional[float] = None
    entry_time: Optional[str] = None
    setup: Optional[str] = "orb"
    or_minutes: Optional[int] = Field(default=None, ge=5, le=120)
    stop_rule: Optional[str] = None
    replays: int = Field(default=10000, ge=1, le=10000)
    seed: int = Field(default=19)
    window: int = Field(default=2, ge=0, le=20)
    until: Optional[str] = None
    offline: Optional[str] = None
    now: Optional[str] = None
    write: bool = True
    write_path: Optional[str] = None
    use_workspace_plan: bool = True
    timeout_sec: Optional[float] = Field(default=None, gt=0, le=3600)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        s = v.strip().upper()
        if not _SYMBOL_RE.match(s):
            raise ValueError("invalid ticker symbol")
        return s

    @field_validator("plan", "offline", "write_path", "now", "until", "entry_time", "date")
    @classmethod
    def _no_nul(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and "\x00" in v:
            raise ValueError("must not contain NUL")
        return v
