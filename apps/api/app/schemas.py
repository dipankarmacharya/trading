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
