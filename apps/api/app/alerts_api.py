"""Alerts & Monitoring via original trader-alerts/alerts.py (Phase 4.3).

Manual checks only — no always-on monitor, no external notifications, no
broker actions. An alert ring is information, never an order.

Engine subcommands wrapped: clock, quote, check, add, list (via file read),
reset. There is no delete subcommand — do not invent one.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .db.redaction import redact_argv
from .errors import ToolAPIError
from .paths import repo_root
from .security import (
    assert_paper_only,
    normalize_symbol,
    safe_resolve_path,
    safe_workspace_write_path,
    sanitize_public_payload,
)
from .tool_runner import ToolRunner

RULES_REL = "trader/alerts.json"
STATE_REL = "trader/state/alerts.json"
PRICES_REL = "trader/prices.json"
CHECK_LATEST_REL = "trader/alerts_check_latest.json"
CHECK_HISTORY_REL = "trader/alerts_check_history.json"
HISTORY_MAX = 40
STALE_AFTER_HOURS = 6.0

RULE_TYPES = frozenset(
    {"above", "below", "stop", "target", "pct_move", "time", "opening_bell"}
)
_HHMM = re.compile(r"^\d{1,2}:\d{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run_id() -> str:
    return str(uuid.uuid4())


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _parse_iso(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _tool_meta(result: Any) -> dict[str, Any]:
    return {
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "argv": redact_argv(list(result.argv or [])),
        "stderr": result.stderr,
        "timed_out": result.timed_out,
        "run_id": getattr(result, "run_id", None),
        "input_fingerprint": getattr(result, "input_fingerprint", None),
        "persisted": getattr(result, "persisted", False),
    }


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolAPIError(
            "invalid_json",
            f"{path} is not valid JSON: {exc}",
            status_code=422,
        ) from exc


def _atomic_write(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _shape_rule(raw: Any, rung: dict[str, Any]) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    rid = str(raw.get("id") or "").strip()
    if not rid:
        return None
    rtype = str(raw.get("type") or "").strip()
    symbol = str(raw.get("symbol") or "").strip().upper() or None
    rung_at = rung.get(rid)
    status = "triggered" if rung_at else "armed"
    out = {
        "id": rid,
        "type": rtype,
        "symbol": symbol,
        "price": raw.get("price"),
        "pct": raw.get("pct"),
        "direction": raw.get("direction"),
        "at": raw.get("at"),
        "label": raw.get("label"),
        "before_close": bool(raw.get("before_close")) if "before_close" in raw else None,
        "date": raw.get("date"),
        "rearm": bool(raw.get("rearm")) if "rearm" in raw else None,
        "note": raw.get("note"),
        "status": status,
        "rung_at": rung_at,
        "engine_fields": {k: v for k, v in raw.items() if k != "id"},
    }
    return out


def load_alerts(
    *,
    root: Optional[Path] = None,
    symbol: Optional[str] = None,
) -> dict[str, Any]:
    """Read trader/alerts.json + state/alerts.json (list has no --json)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    rules_path = root / "trader" / "alerts.json"
    state_path = root / "trader" / "state" / "alerts.json"
    retrieved_at = _utc_now()

    rules_doc: dict[str, Any] = {"rules": []}
    if rules_path.is_file():
        raw = _load_json(rules_path)
        if isinstance(raw, dict):
            rules_doc = raw
        else:
            raise ToolAPIError("invalid_json", "alerts.json has unexpected shape", status_code=422)

    state: dict[str, Any] = {}
    if state_path.is_file():
        loaded = _load_json(state_path)
        if isinstance(loaded, dict):
            state = loaded

    rung = state.get("rung") if isinstance(state.get("rung"), dict) else {}
    rules_in = rules_doc.get("rules") if isinstance(rules_doc.get("rules"), list) else []
    rules = [r for r in (_shape_rule(x, rung) for x in rules_in) if r]

    want: Optional[str] = None
    if symbol:
        # Cross-symbol isolation: only rules bound to this ticker (opening_bell has no
        # symbol and is omitted under a symbol filter).
        want = normalize_symbol(symbol)
        rules = [r for r in rules if (r.get("symbol") or "").upper() == want]

    triggered = [r for r in rules if r["status"] == "triggered"]
    return sanitize_public_payload(
        {
            "what": "loaded trader/alerts.json + trader/state/alerts.json",
            "why": "original alerts.py list semantics — file read (list has no --json)",
            "data_used": {
                "rules_path": RULES_REL,
                "state_path": STATE_REL,
                "filter_symbol": want,
                "rule_count": len(rules),
                "triggered_count": len(triggered),
                "retrieved_at": retrieved_at,
            },
            "unconfirmed": [
                "Listing reads workspace files — not a new market check",
                "An alert is information, never an order or trade approval",
                "Engine has no delete subcommand — use reset to re-arm a rung rule",
            ],
            "as_of": retrieved_at,
            "paper": True,
            "alerts": {
                "rules": rules,
                "rule_count": len(rules),
                "triggered_count": len(triggered),
                "empty": len(rules) == 0,
                "rung": {str(k): v for k, v in rung.items()},
                "retrieved_at": retrieved_at,
                "note": (
                    "Configured rules from trader/alerts.json. rung timestamps come from "
                    "original trader/state/alerts.json (each rule rings once unless reset/rearm)."
                ),
            },
            "status": "empty" if not rules else "ok",
        }
    )


def alerts_clock(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    argv = ["clock", "--json"]
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])
    fp = _fingerprint({"tool": "alerts.clock", "argv": argv})
    result = ToolRunner(root).run(
        "alerts",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 30),
        acquire_lock=False,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "alerts clock timed out", status_code=504)
    if result.parse_error or not isinstance(result.parsed_json, dict):
        raise ToolAPIError(
            "tool_refused",
            (result.stderr or result.parse_error or "clock returned no JSON").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )
    market = result.parsed_json
    return sanitize_public_payload(
        {
            "what": "NYSE clock via original alerts.py clock --json",
            "why": "session open/closed from engine calendar — not a price alert",
            "data_used": {
                "now": options.get("now"),
                "open": market.get("open"),
                "evaluated_at": _utc_now(),
                "market_now_new_york": market.get("now_new_york"),
            },
            "unconfirmed": [
                "Exit 0 = open, exit 1 = closed — both are valid clock answers",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": _utc_now(),
            "paper": True,
            "market": market,
            "status": "open" if market.get("open") else "closed",
            "tool": _tool_meta(result),
        }
    )


def _validate_add_options(options: dict[str, Any]) -> None:
    if options.get("from_plan"):
        return
    if options.get("opening_bell"):
        return
    if options.get("at"):
        at = str(options["at"]).strip()
        if not _HHMM.match(at):
            raise ToolAPIError("invalid_option", "--at wants HH:MM New York time", status_code=400)
        return
    sym = options.get("symbol")
    if not sym:
        raise ToolAPIError(
            "prerequisite",
            "pass symbol with a level, or --from-plan / --opening-bell / --at",
            status_code=400,
        )
    normalize_symbol(str(sym))
    kinds = sum(
        1
        for k in ("above", "below", "stop", "target", "pct")
        if options.get(k) is not None
    )
    if kinds != 1:
        raise ToolAPIError(
            "invalid_option",
            "give exactly one of above, below, stop, target, or pct",
            status_code=400,
        )
    if options.get("direction") and options.get("pct") is None:
        raise ToolAPIError("invalid_option", "direction only applies to pct_move", status_code=400)
    if options.get("date") and not _DATE.match(str(options["date"])):
        raise ToolAPIError("invalid_option", "date must be YYYY-MM-DD", status_code=400)
    if options.get("id") and not _ID_RE.match(str(options["id"])):
        raise ToolAPIError("invalid_option", "invalid alert id", status_code=400)


def alerts_add(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    _validate_add_options(options)
    run_id = _run_id()
    retrieved_at = _utc_now()

    argv: list[str] = ["add"]
    if options.get("from_plan"):
        argv.append("--from-plan")
        if options.get("plan"):
            plan = safe_resolve_path(root, options["plan"], label="plan", must_exist=True)
            argv.extend(["--plan", plan])
        if options.get("config"):
            cfg = safe_resolve_path(root, options["config"], label="config")
            argv.extend(["--config", str(cfg)])
    elif options.get("opening_bell"):
        argv.append("--opening-bell")
        if options.get("id"):
            argv.extend(["--id", str(options["id"])])
    elif options.get("at"):
        argv.extend(["--at", str(options["at"]).strip()])
        if options.get("label"):
            argv.extend(["--label", str(options["label"])])
        if options.get("before_close"):
            argv.append("--before-close")
        if options.get("symbol"):
            argv.extend(["--symbol", normalize_symbol(str(options["symbol"]))])
        if options.get("id"):
            argv.extend(["--id", str(options["id"])])
    else:
        argv.extend(["--symbol", normalize_symbol(str(options["symbol"]))])
        for flag, key in (
            ("--above", "above"),
            ("--below", "below"),
            ("--stop", "stop"),
            ("--target", "target"),
            ("--pct", "pct"),
        ):
            if options.get(key) is not None:
                argv.extend([flag, str(options[key])])
        if options.get("direction"):
            argv.extend(["--direction", str(options["direction"])])
        if options.get("rearm"):
            argv.append("--rearm")
        if options.get("note"):
            argv.extend(["--note", str(options["note"])])
        if options.get("id"):
            argv.extend(["--id", str(options["id"])])

    if options.get("date") and not options.get("from_plan"):
        argv.extend(["--date", str(options["date"])])

    # Keep writes inside workspace defaults (cwd = repo root)
    argv.extend(["--rules", RULES_REL, "--state", STATE_REL])

    fp = _fingerprint({"tool": "alerts.add", "argv": argv})
    result = ToolRunner(root).run(
        "alerts",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": RULES_REL, "kind": "alerts_rules"}],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "alerts add timed out", status_code=504)
    stderr = (result.stderr or "").strip()
    if result.exit_code != 0:
        msg = stderr.splitlines()[-1] if stderr else (result.stdout or "alerts add failed")
        code = "duplicate_rule" if "already exists" in msg else "tool_refused"
        if "no plan" in msg:
            code = "missing_plan"
        raise ToolAPIError(
            code,
            msg.splitlines()[-1],
            status_code=409 if code == "duplicate_rule" else 422,
            details={"exit_code": result.exit_code, "stderr": result.stderr, "stdout": result.stdout},
        )

    listing = load_alerts(root=root, symbol=options.get("symbol") if not options.get("from_plan") else None)
    return sanitize_public_payload(
        {
            "what": "added alert rule(s) via original alerts.py add",
            "why": "writes trader/alerts.json — information only, not an order",
            "data_used": {
                "from_plan": bool(options.get("from_plan")),
                "opening_bell": bool(options.get("opening_bell")),
                "symbol": options.get("symbol"),
                "retrieved_at": retrieved_at,
            },
            "unconfirmed": [
                "Alert rules do not place, cancel, or approve trades",
                "Run POST /api/alerts/check manually — no continuous monitor in Phase 4.3",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "stdout": (result.stdout or "").strip()[:2000],
            "alerts": listing.get("alerts"),
            "status": "ok",
            "tool": _tool_meta(result),
        }
    )


def alerts_check(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    evaluated_at = _utc_now()
    no_write = bool(options.get("no_write"))
    persist_snapshot = bool(options.get("persist", True))

    argv: list[str] = ["check", "--json", "--rules", RULES_REL, "--state", STATE_REL]
    if options.get("source"):
        src = str(options["source"])
        if src not in ("yahoo", "stooq"):
            raise ToolAPIError("invalid_option", "source must be yahoo or stooq", status_code=400)
        argv.extend(["--source", src])
    if options.get("offline"):
        offline = safe_resolve_path(root, options["offline"], label="offline", must_exist=True)
        argv.extend(["--offline", offline])
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])
    if no_write:
        argv.append("--no-write")
    else:
        argv.extend(["--prices-out", PRICES_REL])

    fp = _fingerprint({"tool": "alerts.check", "argv": argv})
    result = ToolRunner(root).run(
        "alerts",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 90),
        acquire_lock=not no_write,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=(
            []
            if no_write
            else [
                {"path": STATE_REL, "kind": "alerts_state"},
                {"path": PRICES_REL, "kind": "prices"},
            ]
        ),
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "alerts check timed out", status_code=504)

    stderr = (result.stderr or "").strip()
    if result.exit_code not in (0, 1):
        raise ToolAPIError(
            "tool_refused",
            stderr.splitlines()[-1] if stderr else "alerts check failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )
    if result.parse_error or not isinstance(result.parsed_json, dict):
        # no rules → exit 1 with stderr, no JSON
        if "no rules" in stderr:
            raise ToolAPIError(
                "missing_data",
                stderr.splitlines()[-1],
                status_code=404,
                details={"exit_code": result.exit_code, "stderr": result.stderr},
            )
        raise ToolAPIError(
            "retrieval_failed",
            (result.parse_error or stderr or "check returned no JSON").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    payload = result.parsed_json
    rings = payload.get("rings") if isinstance(payload.get("rings"), list) else []
    errors = payload.get("errors") if isinstance(payload.get("errors"), list) else []
    quotes = payload.get("quotes") if isinstance(payload.get("quotes"), dict) else {}
    market = payload.get("market") if isinstance(payload.get("market"), dict) else {}

    # Optional symbol filter for presentation only (engine still evaluated all active rules)
    filter_sym = None
    if options.get("symbol"):
        filter_sym = normalize_symbol(str(options["symbol"]))
        rings_view = [
            r
            for r in rings
            if isinstance(r, dict)
            and (
                not str(r.get("symbol") or "").strip()
                or str(r.get("symbol") or "").upper() == filter_sym
            )
        ]
        quotes_view = {
            k: v for k, v in quotes.items() if str(k).upper() == filter_sym
        }
    else:
        rings_view = rings
        quotes_view = quotes

    rang = result.exit_code == 0 and len(rings) > 0
    status = "triggered" if rang else ("errors" if errors and not rings else "clear")

    check_doc = {
        "schema": "traderos.alerts_check.v1",
        "run_id": run_id,
        "input_fingerprint": fp,
        "evaluated_at": evaluated_at,
        "market_now_new_york": market.get("now_new_york"),
        "market_date": market.get("date"),
        "filter_symbol": filter_sym,
        "exit_code": result.exit_code,
        "status": status,
        "ring_count": len(rings),
        "rings": rings,
        "rings_view": rings_view,
        "errors": [str(e) for e in errors],
        "quotes": quotes,
        "quotes_view": quotes_view,
        "market": market,
        "offline": options.get("offline"),
        "source": options.get("source") or "yahoo",
        "no_write": no_write,
        "note": (
            "Original alerts.py check --json. Exit 0 = something rang this run; "
            "exit 1 = nothing hit (not a hard failure). Free quotes are delayed."
        ),
    }

    if persist_snapshot and not no_write:
        latest = Path(
            safe_workspace_write_path(
                root, None, default_rel=CHECK_LATEST_REL, label="alerts_check_latest"
            )
        )
        _atomic_write(latest, check_doc)
        hist_path = Path(
            safe_workspace_write_path(
                root, None, default_rel=CHECK_HISTORY_REL, label="alerts_check_history"
            )
        )
        hist: list[Any] = []
        if hist_path.is_file():
            try:
                prev = _load_json(hist_path)
                if isinstance(prev, dict) and isinstance(prev.get("checks"), list):
                    hist = list(prev["checks"])
            except ToolAPIError:
                hist = []
        hist.insert(
            0,
            {
                "run_id": run_id,
                "evaluated_at": evaluated_at,
                "status": status,
                "ring_count": len(rings),
                "ring_ids": [r.get("id") for r in rings if isinstance(r, dict)],
                "market_now_new_york": market.get("now_new_york"),
                "filter_symbol": filter_sym,
                "offline": bool(options.get("offline")),
            },
        )
        _atomic_write(
            hist_path,
            {
                "schema": "traderos.alerts_check_history.v1",
                "note": "Application-recorded check summaries only — not invented rings",
                "checks": hist[:HISTORY_MAX],
            },
        )

    return sanitize_public_payload(
        {
            "what": "manual alerts check via original alerts.py check --json",
            "why": "evaluates configured rules against delayed quotes / clock — not continuous monitoring",
            "data_used": {
                "evaluated_at": evaluated_at,
                "market_now_new_york": market.get("now_new_york"),
                "market_date": market.get("date"),
                "source": options.get("source") or "yahoo",
                "offline": options.get("offline"),
                "no_write": no_write,
                "filter_symbol": filter_sym,
                "ring_count": len(rings),
                "status": status,
            },
            "unconfirmed": [
                "Free quotes are delayed and unofficial — not broker fill prices",
                "A price can pass a level between two manual checks",
                "Rings are information only — never auto-trade or approve tickets",
                "Phase 4.3 has no background scheduler or external notifications",
                *[f"quote error: {e}" for e in errors[:6]],
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": evaluated_at,
            "paper": True,
            "fresh": True,
            "from_cache": False,
            "status": status,
            "rang": rang,
            "check": {
                "evaluated_at": evaluated_at,
                "market": market,
                "rings": rings_view,
                "rings_all": rings,
                "ring_count": len(rings),
                "errors": [str(e) for e in errors],
                "quotes": quotes_view,
                "quotes_all": quotes,
                "empty_rings": len(rings) == 0,
                "note": check_doc["note"],
            },
            "tool": _tool_meta(result),
        }
    )


def alerts_reset(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    rid = str(options.get("id") or "").strip()
    if not rid or not _ID_RE.match(rid):
        raise ToolAPIError("invalid_option", "alert id required", status_code=400)
    run_id = _run_id()
    argv = ["reset", rid, "--state", STATE_REL]
    fp = _fingerprint({"tool": "alerts.reset", "argv": argv})
    result = ToolRunner(root).run(
        "alerts",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 30),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": STATE_REL, "kind": "alerts_state"}],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "alerts reset timed out", status_code=504)
    if result.exit_code != 0:
        msg = ((result.stdout or result.stderr) or "reset failed").strip()
        raise ToolAPIError(
            "not_rung" if "has not rung" in msg else "tool_refused",
            msg.splitlines()[-1],
            status_code=404 if "has not rung" in msg else 422,
            details={"exit_code": result.exit_code, "stdout": result.stdout},
        )
    return sanitize_public_payload(
        {
            "what": f"re-armed alert {rid} via alerts.py reset",
            "why": "clears rung state so the rule can ring again — does not delete the rule",
            "data_used": {"id": rid},
            "unconfirmed": [
                "Original engine has no delete command; reset only clears rung state",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": _utc_now(),
            "paper": True,
            "status": "rearmed",
            "stdout": (result.stdout or "").strip()[:500],
            "tool": _tool_meta(result),
        }
    )


def alerts_quote(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    symbols = options.get("symbols") or options.get("tickers") or []
    if isinstance(symbols, str):
        symbols = [s for s in symbols.replace(",", " ").split() if s.strip()]
    syms = [normalize_symbol(str(s)) for s in symbols]
    argv: list[str] = ["quote", "--json"]
    argv.extend(syms)
    if options.get("holdings"):
        argv.append("--holdings")
    if options.get("source"):
        src = str(options["source"])
        if src not in ("yahoo", "stooq"):
            raise ToolAPIError("invalid_option", "source must be yahoo or stooq", status_code=400)
        argv.extend(["--source", src])
    if options.get("offline"):
        offline = safe_resolve_path(root, options["offline"], label="offline", must_exist=True)
        argv.extend(["--offline", offline])
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])
    write = bool(options.get("write"))
    if write:
        argv.extend(["--write", PRICES_REL])
    if not syms and not options.get("holdings"):
        raise ToolAPIError("prerequisite", "pass symbols or holdings=true", status_code=400)

    fp = _fingerprint({"tool": "alerts.quote", "argv": argv})
    result = ToolRunner(root).run(
        "alerts",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=write,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": PRICES_REL, "kind": "prices"}] if write else [],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "alerts quote timed out", status_code=504)
    if result.parse_error or not isinstance(result.parsed_json, dict):
        raise ToolAPIError(
            "retrieval_failed",
            (result.stderr or result.parse_error or "quote returned no JSON").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )
    body = result.parsed_json
    quotes = body.get("quotes") if isinstance(body.get("quotes"), dict) else {}
    errors = body.get("errors") if isinstance(body.get("errors"), list) else []
    return sanitize_public_payload(
        {
            "what": "delayed quotes via original alerts.py quote --json",
            "why": "same quote path alerts check uses — unofficial / delayed",
            "data_used": {
                "symbols": syms,
                "holdings": bool(options.get("holdings")),
                "write": write,
                "offline": options.get("offline"),
                "quote_count": len(quotes),
                "retrieved_at": _utc_now(),
            },
            "unconfirmed": [
                "Quotes are free, delayed and unofficial",
                *[str(e) for e in errors[:6]],
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": _utc_now(),
            "paper": True,
            "quotes": quotes,
            "errors": [str(e) for e in errors],
            "status": "ok" if quotes else "empty",
            "tool": _tool_meta(result),
        }
    )


def load_alerts_history(*, root: Optional[Path] = None, symbol: Optional[str] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    want = normalize_symbol(symbol) if symbol else None

    # Engine rung log
    state_path = root / "trader" / "state" / "alerts.json"
    rung: dict[str, Any] = {}
    if state_path.is_file():
        st = _load_json(state_path)
        if isinstance(st, dict) and isinstance(st.get("rung"), dict):
            rung = st["rung"]

    rules_path = root / "trader" / "alerts.json"
    id_to_sym: dict[str, Optional[str]] = {}
    if rules_path.is_file():
        doc = _load_json(rules_path)
        if isinstance(doc, dict):
            for r in doc.get("rules") or []:
                if isinstance(r, dict) and r.get("id"):
                    id_to_sym[str(r["id"])] = (
                        str(r["symbol"]).upper() if r.get("symbol") else None
                    )

    engine_events = []
    for rid, when in rung.items():
        sym = id_to_sym.get(str(rid))
        if want and sym and sym != want:
            continue
        if want and sym is None and str(rid) != "opening-bell":
            # unknown / global — skip under symbol filter except we already skipped non-matching
            continue
        if want and sym is None:
            continue
        engine_events.append(
            {
                "source": "engine_state",
                "id": str(rid),
                "symbol": sym,
                "rung_at": when,
            }
        )

    hist_path = root / "trader" / "alerts_check_history.json"
    app_checks: list[Any] = []
    if hist_path.is_file():
        hist = _load_json(hist_path)
        if isinstance(hist, dict) and isinstance(hist.get("checks"), list):
            for c in hist["checks"]:
                if not isinstance(c, dict):
                    continue
                if want and c.get("filter_symbol") and str(c["filter_symbol"]).upper() != want:
                    # Keep checks that weren't filtered, or matched
                    pass
                if want:
                    ids = c.get("ring_ids") or []
                    # include if any ring id maps to want, or filter_symbol matches
                    if c.get("filter_symbol") and str(c["filter_symbol"]).upper() == want:
                        app_checks.append(c)
                    elif any(id_to_sym.get(str(i)) == want for i in ids):
                        app_checks.append(c)
                else:
                    app_checks.append(c)

    latest_path = root / "trader" / "alerts_check_latest.json"
    latest = None
    stale = False
    age_hours = None
    if latest_path.is_file():
        latest = _load_json(latest_path)
        if isinstance(latest, dict):
            dt = _parse_iso(latest.get("evaluated_at"))
            if dt:
                age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
                stale = age_hours > STALE_AFTER_HOURS

    return sanitize_public_payload(
        {
            "what": "alert history (engine rung + application check log)",
            "why": "engine state/alerts.json rung map + TraderOS check snapshots — not invented events",
            "data_used": {
                "engine_rung_count": len(engine_events),
                "app_check_count": len(app_checks),
                "filter_symbol": want,
                "stale_after_hours": STALE_AFTER_HOURS,
                "latest_age_hours": round(age_hours, 3) if age_hours is not None else None,
            },
            "unconfirmed": [
                "Application history only contains checks TraderOS actually ran",
                "Engine rung entries are original once-per-rule timestamps",
                *(
                    [f"Latest check snapshot older than {STALE_AFTER_HOURS:g}h"]
                    if stale
                    else []
                ),
            ],
            "as_of": _utc_now(),
            "paper": True,
            "fresh": not stale if latest else False,
            "stale": stale,
            "history": {
                "engine_rung_events": engine_events,
                "app_checks": app_checks,
                "latest_check": latest if isinstance(latest, dict) else None,
            },
            "status": "stale_cache" if stale else ("ok" if (engine_events or app_checks or latest) else "empty"),
        }
    )


def load_latest_check(
    *,
    root: Optional[Path] = None,
    symbol: Optional[str] = None,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    path = root / "trader" / "alerts_check_latest.json"
    if not path.is_file():
        raise ToolAPIError(
            "missing_data",
            "trader/alerts_check_latest.json not found — run POST /api/alerts/check first",
            status_code=404,
        )
    doc = _load_json(path)
    if not isinstance(doc, dict):
        raise ToolAPIError("invalid_json", "alerts_check_latest unexpected shape", status_code=422)

    want = normalize_symbol(symbol) if symbol else None
    rings = doc.get("rings") if isinstance(doc.get("rings"), list) else []
    quotes = doc.get("quotes") if isinstance(doc.get("quotes"), dict) else {}
    if want:
        rings = [
            r
            for r in rings
            if isinstance(r, dict)
            and str(r.get("symbol") or "").upper() == want
        ]
        quotes = {k: v for k, v in quotes.items() if str(k).upper() == want}

    evaluated_at = doc.get("evaluated_at")
    stale = False
    age_hours = None
    dt = _parse_iso(evaluated_at)
    if dt:
        age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        stale = age_hours > STALE_AFTER_HOURS

    return sanitize_public_payload(
        {
            "what": "loaded trader/alerts_check_latest.json",
            "why": "prior manual check snapshot — not a new evaluation",
            "data_used": {
                "path": CHECK_LATEST_REL,
                "evaluated_at": evaluated_at,
                "filter_symbol": want,
                "age_hours": round(age_hours, 3) if age_hours is not None else None,
                "stale_after_hours": STALE_AFTER_HOURS,
            },
            "unconfirmed": [
                "Cached check — re-run Check Alerts for freshness",
                *(
                    [f"Snapshot older than {STALE_AFTER_HOURS:g}h"]
                    if stale
                    else []
                ),
            ],
            "as_of": _utc_now(),
            "paper": True,
            "fresh": not stale,
            "from_cache": True,
            "stale": stale,
            "status": "stale_cache" if stale else "cached",
            "rang": bool(rings),
            "check": {
                "evaluated_at": evaluated_at,
                "market": doc.get("market"),
                "rings": rings,
                "ring_count": len(rings),
                "errors": doc.get("errors") or [],
                "quotes": quotes,
                "empty_rings": len(rings) == 0,
                "note": doc.get("note"),
            },
        }
    )
