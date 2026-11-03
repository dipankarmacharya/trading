"""Read-only OHLCV chart adapter (Phase 3.1).

Fetches Yahoo Finance v8 chart JSON — the same unofficial data family used by
trader-entry / trader-timemachine — without importing or modifying engine scripts.
Does not invent candles: null closes are dropped; incomplete bars optional.
"""

from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .errors import ToolAPIError
from .paths import repo_root, workspace_dir
from .security import (
    assert_paper_only,
    normalize_symbol,
    safe_resolve_path,
    sanitize_public_payload,
)
from .trade import _load_json

UA = "TraderOSAI/0.1 (paper research; chart adapter; +https://localhost)"
HOSTS = ("query2", "query1")
PAUSE = 0.35
BACKOFF = 1.0

# Intervals Yahoo exposes that the engine family already relies on.
ALLOWED: dict[str, tuple[str, ...]] = {
    "1m": ("1d", "5d"),
    "5m": ("1d", "5d", "1mo", "60d"),
    "15m": ("1d", "5d", "1mo", "60d"),
    "1d": ("1mo", "3mo", "6mo", "1y", "2y"),
}

DEFAULT_RANGE = {
    "1m": "1d",
    "5m": "1d",
    "15m": "5d",
    "1d": "3mo",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _yahoo_symbol(sym: str) -> str:
    return sym.upper().replace(".", "-")


def _open_url(url: str, timeout: float = 20.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def _yahoo_get(path: str) -> str:
    last = "no answer"
    for host in HOSTS:
        url = f"https://{host}.finance.yahoo.com{path}"
        for attempt in (0, 1):
            try:
                return _open_url(url)
            except urllib.error.HTTPError as exc:
                code = exc.code
                body = None
                try:
                    if code == 404:
                        body = exc.read().decode("utf-8", "replace")
                except Exception:
                    body = None
                finally:
                    try:
                        exc.close()
                    except Exception:
                        pass
                if code == 404:
                    if body:
                        return body
                    raise ToolAPIError(
                        "missing_data",
                        f"Yahoo has no chart at {url.split('?', 1)[0]} (HTTP 404)",
                        status_code=404,
                    )
                last = f"HTTP {code}"
                if code == 429 and attempt == 0:
                    time.sleep(BACKOFF)
                    continue
                if code == 429 or code >= 500:
                    break
                raise ToolAPIError(
                    "upstream_error",
                    f"Yahoo answered HTTP {code}",
                    status_code=502,
                )
            except urllib.error.URLError as exc:
                last = f"could not connect: {exc.reason}"
                break
            except OSError as exc:
                last = f"network error: {exc}"
                break
        time.sleep(PAUSE)
    raise ToolAPIError(
        "upstream_error",
        f"Yahoo did not answer ({last} on query2 and query1)",
        status_code=502,
    )


def _read_text(path: Path) -> str:
    if path.suffix == ".gz" or str(path).endswith(".json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    return path.read_text(encoding="utf-8")


_OFFLINE_BOOLEAN_FLAGS = frozenset(
    {"1", "0", "true", "false", "yes", "no", "on", "off", "t", "f"},
)

# Documented TSLA reel path for error hints (not auto-loaded from boolean flags).
_OFFLINE_FIXTURE_HINT = (
    "engine/day-trader-skill/tests/fixtures/trader-entry/TSLA-2026-10-19-5m.json"
)


def _resolve_offline(root: Path, offline: str, symbol: str) -> Path:
    raw = (offline or "").strip()
    if not raw:
        raise ToolAPIError("prerequisite", "offline path required", status_code=400)
    # Callers sometimes pass offline=1 / offline=true as a boolean flag.
    # That is not a fixture path — reject with a clear message (no path leakage).
    if raw.lower() in _OFFLINE_BOOLEAN_FLAGS:
        raise ToolAPIError(
            "prerequisite",
            "offline must be a fixture file path relative to the workspace "
            f"(example: {_OFFLINE_FIXTURE_HINT}), not a boolean flag like "
            f"offline={raw!r}",
            status_code=400,
        )
    resolved = safe_resolve_path(root, raw, label="offline", must_exist=False)
    if not resolved:
        raise ToolAPIError("prerequisite", "offline path required", status_code=400)
    path = Path(resolved)
    if path.is_dir():
        for name in (
            f"{symbol}.json",
            f"{symbol}.json.gz",
            f"{_yahoo_symbol(symbol)}.json",
            f"{_yahoo_symbol(symbol)}.json.gz",
            f"{symbol}-60d5m.json",
            f"{symbol}-60d5m.json.gz",
        ):
            cand = path / name
            if cand.is_file():
                return cand
        raise ToolAPIError(
            "missing_data",
            f"no offline chart file for {symbol} under the given offline directory",
            status_code=404,
        )
    if not path.is_file():
        raise ToolAPIError(
            "missing_data",
            "offline chart fixture not found for this request "
            "(pass a valid relative fixture path, not a boolean)",
            status_code=404,
        )
    return path


def _parse_yahoo_chart(text: str, expect_symbol: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
        res = data["chart"]["result"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ToolAPIError(
            "invalid_json",
            "Yahoo returned unexpected chart JSON",
            status_code=502,
            details={"error": str(exc)},
        ) from exc
    if not res:
        err = (data.get("chart") or {}).get("error") or {}
        raise ToolAPIError(
            "missing_data",
            f"Yahoo has no data for {expect_symbol}: {err.get('description') or 'unknown ticker'}",
            status_code=404,
        )
    r = res[0] or {}
    meta = r.get("meta") or {}
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}
    stamps = r.get("timestamp") or []

    def at(key: str, i: int) -> Any:
        arr = q.get(key) or []
        return arr[i] if i < len(arr) else None

    candles: list[dict[str, Any]] = []
    dropped = {"null_close": 0, "null_timestamp": 0}
    for i, ts in enumerate(stamps):
        close = at("close", i)
        if ts is None:
            dropped["null_timestamp"] += 1
            continue
        if close is None:
            dropped["null_close"] += 1
            continue
        o, h, lo = at("open", i), at("high", i), at("low", i)
        # Match entry.py: if OHLC partial, fall back to close (never invent new prices).
        o_f = float(close if o is None else o)
        h_f = float(close if h is None else h)
        l_f = float(close if lo is None else lo)
        c_f = float(close)
        candles.append(
            {
                "time": int(ts),
                "open": o_f,
                "high": h_f,
                "low": l_f,
                "close": c_f,
                "volume": int(at("volume", i) or 0),
            }
        )
    candles.sort(key=lambda c: c["time"])
    file_sym = str(meta.get("symbol") or expect_symbol).upper().replace(".", "-")
    return {
        "meta": meta,
        "candles": candles,
        "dropped": dropped,
        "file_symbol": file_sym,
        "prev_close": meta.get("previousClose") or meta.get("chartPreviousClose"),
        "data_time": meta.get("regularMarketTime"),
        "granularity": meta.get("dataGranularity"),
        "timezone": meta.get("exchangeTimezoneName") or meta.get("timezone") or "America/New_York",
    }


def _drop_incomplete(candles: list[dict[str, Any]], interval: str, as_of_epoch: int) -> tuple[list[dict[str, Any]], int]:
    """Drop the last bar when it has not finished (same idea as timemachine parse_bars)."""
    seconds = {"1m": 60, "5m": 300, "15m": 900, "1d": 86400}.get(interval)
    if not seconds or not candles:
        return candles, 0
    kept: list[dict[str, Any]] = []
    dropped = 0
    for c in candles:
        end = int(c["time"]) + seconds
        if end > as_of_epoch:
            dropped += 1
            continue
        kept.append(c)
    return kept, dropped


def _overlay_from_workspace(root: Path, symbol: str) -> dict[str, Any]:
    """Attach entry/plan levels when workspace artifacts match the symbol."""
    ws = workspace_dir(root)
    out: dict[str, Any] = {
        "entry": None,
        "plan": None,
        "levels": [],
        "notes": [],
    }
    entry_path = ws / "entry.json"
    plan_path = ws / "plan.json"
    entry_doc = None
    plan_doc = None
    if entry_path.is_file():
        try:
            entry_doc = _load_json(entry_path)
        except ToolAPIError:
            out["notes"].append("trader/entry.json present but not valid JSON")
            entry_doc = None
    if plan_path.is_file():
        try:
            plan_doc = _load_json(plan_path)
        except ToolAPIError:
            out["notes"].append("trader/plan.json present but not valid JSON")
            plan_doc = None

    if isinstance(entry_doc, dict) and str(entry_doc.get("symbol", "")).upper() == symbol:
        out["entry"] = {
            "status": entry_doc.get("status"),
            "reason": entry_doc.get("reason"),
            "setup": entry_doc.get("setup"),
            "trigger_price": (entry_doc.get("trigger") or {}).get("price")
            if isinstance(entry_doc.get("trigger"), dict)
            else entry_doc.get("price"),
            "trigger_time": (entry_doc.get("trigger") or {}).get("time")
            if isinstance(entry_doc.get("trigger"), dict)
            else entry_doc.get("time"),
            "bar_start": (entry_doc.get("trigger") or {}).get("bar_start")
            if isinstance(entry_doc.get("trigger"), dict)
            else entry_doc.get("bar_start"),
            "opening_range": entry_doc.get("opening_range"),
            "kind": "observed",
        }
        orng = entry_doc.get("opening_range") if isinstance(entry_doc.get("opening_range"), dict) else {}
        if orng.get("high") is not None:
            out["levels"].append(
                {"id": "or_high", "label": "OR high", "price": float(orng["high"]), "kind": "observed"}
            )
        if orng.get("low") is not None:
            out["levels"].append(
                {"id": "or_low", "label": "OR low", "price": float(orng["low"]), "kind": "observed"}
            )
        trig = out["entry"]["trigger_price"]
        if trig is not None:
            out["levels"].append(
                {"id": "entry", "label": "Entry trigger", "price": float(trig), "kind": "observed"}
            )
    elif isinstance(entry_doc, dict) and entry_doc.get("symbol"):
        out["notes"].append(
            f"trader/entry.json is for {entry_doc.get('symbol')}, not {symbol} — overlays omitted"
        )

    if isinstance(plan_doc, dict) and str(plan_doc.get("symbol", "")).upper() == symbol:
        out["plan"] = {
            "entry": plan_doc.get("entry"),
            "stop": plan_doc.get("stop"),
            "target": plan_doc.get("target"),
            "stop_label": plan_doc.get("stop_label") or plan_doc.get("stop_rule"),
            "target_label": plan_doc.get("target_label"),
            "risk_per_share": plan_doc.get("risk_per_share"),
            "flat_by": plan_doc.get("flat_by"),
            "kind": "proposed",
        }
        if plan_doc.get("stop") is not None:
            out["levels"].append(
                {
                    "id": "stop",
                    "label": "Stop-loss",
                    "price": float(plan_doc["stop"]),
                    "kind": "proposed",
                }
            )
        if plan_doc.get("target") is not None:
            out["levels"].append(
                {
                    "id": "target",
                    "label": "Take-profit",
                    "price": float(plan_doc["target"]),
                    "kind": "proposed",
                }
            )
    elif isinstance(plan_doc, dict) and plan_doc.get("symbol"):
        out["notes"].append(
            f"trader/plan.json is for {plan_doc.get('symbol')}, not {symbol} — plan overlays omitted"
        )

    return out


def get_chart(
    symbol: str,
    *,
    interval: str = "5m",
    range_: Optional[str] = None,
    offline: Optional[str] = None,
    include_incomplete: bool = False,
    include_workspace_overlays: bool = True,
    root: Optional[Path] = None,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    symbol = normalize_symbol(symbol)
    interval = (interval or "5m").strip().lower()
    if interval not in ALLOWED:
        raise ToolAPIError(
            "unsupported_option",
            f"interval must be one of {', '.join(ALLOWED)}",
            status_code=400,
            details={"allowed_intervals": list(ALLOWED)},
        )
    rng = (range_ or DEFAULT_RANGE[interval]).strip().lower()
    if rng not in ALLOWED[interval]:
        raise ToolAPIError(
            "unsupported_option",
            f"range {rng!r} not supported for interval {interval}; "
            f"allowed: {', '.join(ALLOWED[interval])}",
            status_code=400,
            details={"allowed_ranges": list(ALLOWED[interval])},
        )

    source = "yahoo"
    offline_label = None
    if offline:
        path = _resolve_offline(root, offline, symbol)
        text = _read_text(path)
        source = "offline"
        # Prefer relative-looking label for clients
        try:
            offline_label = str(path.relative_to(root))
        except ValueError:
            offline_label = path.name
    else:
        ysym = urllib.parse.quote(_yahoo_symbol(symbol))
        text = _yahoo_get(f"/v8/finance/chart/{ysym}?range={rng}&interval={interval}")

    parsed = _parse_yahoo_chart(text, symbol)
    if parsed["file_symbol"] not in (symbol, _yahoo_symbol(symbol)):
        raise ToolAPIError(
            "symbol_mismatch",
            f"chart data is for {parsed['file_symbol']}, not {symbol}",
            status_code=409,
        )
    gran = parsed.get("granularity")
    if gran and gran != interval and source == "offline":
        # Offline fixtures are authoritative for their own granularity.
        interval = str(gran)
        if interval not in ALLOWED:
            # Still serve the candles; report actual interval.
            pass

    as_of_epoch = int(time.time())
    if isinstance(parsed.get("data_time"), (int, float)):
        as_of_epoch = min(as_of_epoch, int(parsed["data_time"]))

    candles = parsed["candles"]
    incomplete_dropped = 0
    if not include_incomplete:
        candles, incomplete_dropped = _drop_incomplete(candles, interval, as_of_epoch)

    dropped = dict(parsed["dropped"])
    dropped["incomplete"] = incomplete_dropped

    overlays = (
        _overlay_from_workspace(root, symbol)
        if include_workspace_overlays
        else {"entry": None, "plan": None, "levels": [], "notes": []}
    )

    unconfirmed = [
        "Yahoo chart JSON is unofficial and may lag",
        "Null-close bars are dropped; no prices are invented",
        "Proposed stop/target overlays are plan arithmetic, not filled trades",
    ]
    if source == "offline":
        unconfirmed.append("Offline fixture replay — not live quotes")
    if not candles:
        unconfirmed.append("No complete candles in the requested window")

    return sanitize_public_payload(
        {
            "what": f"OHLCV chart for {symbol}",
            "why": "read-only Yahoo v8 adapter (same data family as trader-entry); no strategy math",
            "data_used": {
                "symbol": symbol,
                "interval": interval,
                "range": rng if source == "yahoo" else None,
                "source": source,
                "offline": offline_label,
                "include_incomplete": include_incomplete,
            },
            "unconfirmed": unconfirmed,
            "as_of": _utc_now(),
            "paper": True,
            "symbol": symbol,
            "interval": interval,
            "range": rng if source == "yahoo" else parsed.get("meta", {}).get("range"),
            "timezone": parsed["timezone"],
            "source": source,
            "offline": offline_label,
            "data_as_of": parsed.get("data_time"),
            "prev_close": parsed.get("prev_close"),
            "candle_count": len(candles),
            "dropped": dropped,
            "candles": candles,
            "overlays": overlays,
            "supported": {
                "intervals": {k: list(v) for k, v in ALLOWED.items()},
                "defaults": dict(DEFAULT_RANGE),
            },
        }
    )
