"""Paper ticket management via original trader-broker/ticket.py (Phase 5.1).

ticket.py never talks to a broker. TraderOS records show/approve/decline/log
and optional flatten/result/fill ledger updates — no live order HTTP.
A risk PASS is not authorization; approve requires an explicit typed yes.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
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

ORDERS_REL = "trader/orders.json"
RISK_REL = "trader/state/risk.json"
BROKER_STATE_REL = "trader/state/broker.json"
PLAN_REL = "trader/plan.json"
PORTFOLIO_REL = "trader/portfolio.json"
CONFIG_REL = "trader/config.json"
HISTORY_REL = "trader/tickets_history.json"
LATEST_REL = "trader/tickets_latest.json"
ORDERS_BACKUP_DIR = "trader/state/orders_backups"
HISTORY_MAX = 80

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NOW_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
_REPLY_MAX = 500


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run_id() -> str:
    return str(uuid.uuid4())


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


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


def _require_confirm(options: dict[str, Any], *, label: str) -> None:
    if not bool(options.get("confirm")):
        raise ToolAPIError(
            "confirmation_required",
            f"{label} requires confirm=true — risk PASS alone is not authorization",
            status_code=400,
        )


def _normalize_now(raw: Any) -> Optional[str]:
    if raw is None or raw == "":
        return None
    text = str(raw).strip()
    if not _NOW_RE.match(text):
        raise ToolAPIError(
            "invalid_option",
            'now must be "YYYY-MM-DD HH:MM" (New York clock pin)',
            status_code=400,
        )
    return text


def _normalize_today(raw: Any) -> Optional[str]:
    if raw is None or raw == "":
        return None
    text = str(raw).strip()
    if not _DATE_RE.match(text):
        raise ToolAPIError("invalid_option", "today must be YYYY-MM-DD", status_code=400)
    return text


def _normalize_index(raw: Any) -> int:
    try:
        idx = int(raw)
    except (TypeError, ValueError) as exc:
        raise ToolAPIError("invalid_option", "index must be an integer >= 1", status_code=400) from exc
    if idx < 1 or idx > 100:
        raise ToolAPIError("invalid_option", "index out of range", status_code=400)
    return idx


def _normalize_reply(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ToolAPIError("invalid_option", "reply must be a string", status_code=400)
    text = raw.strip()
    if not text:
        raise ToolAPIError("invalid_option", "reply must be non-empty", status_code=400)
    if "\x00" in text:
        raise ToolAPIError("invalid_option", "reply must not contain NUL", status_code=400)
    if len(text) > _REPLY_MAX:
        raise ToolAPIError("invalid_option", "reply too long", status_code=400)
    return text


def _orders_list(doc: Any) -> list[dict[str, Any]]:
    if isinstance(doc, dict) and isinstance(doc.get("orders"), list):
        return [o for o in doc["orders"] if isinstance(o, dict)]
    if isinstance(doc, list):
        return [o for o in doc if isinstance(o, dict)]
    return []


def _order_plan(order: dict[str, Any]) -> dict[str, Any]:
    plan = order.get("plan")
    return plan if isinstance(plan, dict) else {}


def _ny_today() -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def _evaluation_today(options: dict[str, Any]) -> tuple[str, bool, Optional[str]]:
    """Return (evaluation_today, clock_pinned, pinned_now).

    ticket.py uses --today if set, else the calendar date of --now, else real NY today.
    """
    pinned_now = _normalize_now(options.get("now")) if options.get("now") else None
    pinned_today = _normalize_today(options.get("today")) if options.get("today") else None
    real = _ny_today()
    if pinned_today:
        return pinned_today, True, pinned_now
    if pinned_now:
        return pinned_now[:10], True, pinned_now
    return real, False, None


def _risk_meta(risk_path: Path) -> dict[str, Any]:
    if not risk_path.is_file():
        return {"exists": False, "date": None, "now_new_york": None, "fingerprints": []}
    doc = _load_json(risk_path)
    if not isinstance(doc, dict):
        return {"exists": True, "date": None, "now_new_york": None, "fingerprints": [], "invalid": True}
    fps = []
    for r in doc.get("results") or []:
        if isinstance(r, dict) and r.get("fingerprint"):
            fps.append(str(r["fingerprint"]))
    return {
        "exists": True,
        "date": doc.get("date"),
        "now_new_york": doc.get("now_new_york"),
        "checked_at": doc.get("checked_at"),
        "pass": doc.get("pass"),
        "block": doc.get("block"),
        "fingerprints": fps,
    }


def _shape_ticket(
    raw: Any,
    *,
    orders_by_index: dict[int, dict[str, Any]],
    clock: dict[str, Any],
    risk_meta: dict[str, Any],
) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    try:
        index = int(raw.get("index") or 0)
    except (TypeError, ValueError):
        index = 0
    tool_input = raw.get("tool_input") if isinstance(raw.get("tool_input"), dict) else {}
    order = orders_by_index.get(index) or {}
    plan = _order_plan(order)
    qty_raw = tool_input.get("qty") or order.get("qty")
    try:
        qty = float(qty_raw) if qty_raw is not None else None
    except (TypeError, ValueError):
        qty = None
    entry = plan.get("entry")
    try:
        entry_f = float(entry) if entry is not None else None
    except (TypeError, ValueError):
        entry_f = None
    notional = None
    if qty is not None and entry_f is not None:
        notional = round(qty * entry_f, 2)
    status = str(raw.get("status") or "")
    ready = bool(raw.get("ready"))
    lifecycle = "ready" if ready else "not_ready"
    low = status.lower()
    if "done:" in low or "placed" in low or "declined" in low or "approved" in low:
        if "declined" in low:
            lifecycle = "declined"
        elif "placed" in low or "done" in low:
            lifecycle = "done"
        elif "approved" in low:
            lifecycle = "approved"
    elif "blocked" in low:
        lifecycle = "blocked"

    fp = str(raw.get("fingerprint") or "")
    risk_fps = set(risk_meta.get("fingerprints") or [])
    fingerprint_match = bool(fp) and fp in risk_fps
    eval_today = str(clock.get("evaluation_today") or "")
    real_today = str(clock.get("real_today_ny") or "")
    risk_date = risk_meta.get("date")
    # READY under a pinned historical clock (or risk.date ≠ real NY today) is not live-ready
    historical_fixture = bool(
        ready
        and (
            clock.get("clock_pinned")
            and eval_today != real_today
            or (risk_date and str(risk_date) != real_today)
        )
    )
    live_ready = bool(ready and not historical_fixture and str(risk_date) == real_today)
    if historical_fixture:
        lifecycle = "historical_fixture_ready"
        status_display = (
            f"HISTORICAL FIXTURE READY (risk date {risk_date}; evaluation day {eval_today}; "
            f"real NY today {real_today}) — not a live {real_today} approval"
        )
    else:
        status_display = status

    return {
        "index": index,
        "ready": ready,
        "live_ready": live_ready,
        "historical_fixture": historical_fixture,
        "lifecycle": lifecycle,
        "status": status,
        "status_display": status_display,
        "plain": raw.get("plain"),
        "fingerprint": raw.get("fingerprint"),
        "fingerprint_match_risk": fingerprint_match,
        "paper": bool(raw.get("paper", True)),
        "broker_label": raw.get("broker"),  # config label only — not connectivity
        "tool": raw.get("tool"),
        "tool_input": tool_input,
        "why": raw.get("why"),
        "bracket": bool(raw.get("bracket")),
        "symbol": (
            normalize_symbol(str(tool_input.get("symbol") or order.get("symbol")))
            if (tool_input.get("symbol") or order.get("symbol"))
            else None
        ),
        "side": tool_input.get("side") or order.get("side"),
        "qty": qty,
        "entry": entry_f,
        "stop": raw.get("stop") if raw.get("stop") is not None else plan.get("stop"),
        "target": plan.get("target") or _float_or_none(tool_input.get("take_profit_limit_price")),
        "max_loss": raw.get("max_loss") if raw.get("max_loss") is not None else plan.get("max_loss"),
        "notional_usd": notional,
        "setup": plan.get("setup"),
        "flat_by": plan.get("flat_by"),
        "risk_per_share": plan.get("risk_per_share"),
        "note": (
            "Ticket from original ticket.py show. Engine READY requires risk PASS for evaluation "
            "'today' and matching fingerprint. Historical fixture READY is not live-ready."
        ),
    }


def _float_or_none(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _append_history(root: Path, entry: dict[str, Any]) -> None:
    path = Path(safe_workspace_write_path(root, None, default_rel=HISTORY_REL, label="tickets_history"))
    runs: list[Any] = []
    if path.is_file():
        try:
            prev = _load_json(path)
            if isinstance(prev, dict) and isinstance(prev.get("runs"), list):
                runs = list(prev["runs"])
        except ToolAPIError:
            runs = []
    runs.insert(0, entry)
    _atomic_write(
        path,
        {
            "schema": "traderos.tickets_history.v1",
            "note": "Application ticket action log — not invented fills",
            "runs": runs[:HISTORY_MAX],
        },
    )


def _persist_latest(root: Path, snapshot: dict[str, Any]) -> None:
    path = Path(safe_workspace_write_path(root, None, default_rel=LATEST_REL, label="tickets_latest"))
    _atomic_write(path, snapshot)


def _workspace_paths(root: Path, options: dict[str, Any]) -> dict[str, Path]:
    orders = Path(
        safe_resolve_path(
            root,
            options.get("orders") or ORDERS_REL,
            label="orders",
            must_exist=False,
        )
    )
    risk = Path(
        safe_resolve_path(
            root,
            options.get("risk") or RISK_REL,
            label="risk",
            must_exist=False,
        )
    )
    state = Path(
        safe_resolve_path(
            root,
            options.get("state") or BROKER_STATE_REL,
            label="broker_state",
            must_exist=False,
        )
    )
    config = Path(
        safe_resolve_path(
            root,
            options.get("config") or CONFIG_REL,
            label="config",
            must_exist=True,
        )
    )
    return {"orders": orders, "risk": risk, "state": state, "config": config}


def _base_argv(paths: dict[str, Path], options: dict[str, Any]) -> list[str]:
    argv: list[str] = [
        "--orders",
        str(paths["orders"]),
        "--config",
        str(paths["config"]),
        "--risk",
        str(paths["risk"]),
        "--state",
        str(paths["state"]),
    ]
    now = _normalize_now(options.get("now"))
    today = _normalize_today(options.get("today"))
    if now:
        argv.extend(["--now", now])
    if today:
        argv.extend(["--today", today])
    return argv


def _assert_symbol_on_orders(orders_path: Path, symbol: Optional[str]) -> None:
    if not symbol:
        return
    if not orders_path.is_file():
        raise ToolAPIError(
            "prerequisite",
            "trader/orders.json missing — run budget size first",
            status_code=409,
            details={"needed": "orders.json"},
        )
    doc = _load_json(orders_path)
    want = normalize_symbol(symbol)
    syms = [normalize_symbol(str(o.get("symbol") or "")) for o in _orders_list(doc) if o.get("symbol")]
    if syms and want not in syms:
        raise ToolAPIError(
            "symbol_mismatch",
            f"orders.json symbols {syms} do not include {want}",
            status_code=409,
            details={"artifact_symbols": syms, "requested": want},
        )


def _effects_for_show(_paths: dict[str, Path]) -> dict[str, Any]:
    return {
        "mutates": [],
        "reads": [ORDERS_REL, RISK_REL, BROKER_STATE_REL, CONFIG_REL],
        "note": "show is read-only — no workspace writes",
    }


def tickets_show(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py show --json (read-only preview / list)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()
    paths = _workspace_paths(root, options)
    if not paths["orders"].is_file():
        raise ToolAPIError(
            "prerequisite",
            "trader/orders.json missing — complete budget sizing before tickets",
            status_code=409,
            details={"needed": "orders.json", "path": ORDERS_REL},
        )
    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    _assert_symbol_on_orders(paths["orders"], filter_sym)

    eval_today, clock_pinned, pinned_now = _evaluation_today(options)
    real_today = _ny_today()
    risk_meta = _risk_meta(paths["risk"])
    clock = {
        "clock_pinned": clock_pinned,
        "pinned_now": pinned_now,
        "pinned_today": options.get("today"),
        "evaluation_today": eval_today,
        "real_today_ny": real_today,
        "risk_date": risk_meta.get("date"),
        "risk_now_new_york": risk_meta.get("now_new_york"),
        "risk_checked_at": risk_meta.get("checked_at"),
    }

    argv = ["show", "--json", *_base_argv(paths, options)]
    if options.get("index") is not None:
        argv.extend(["--index", str(_normalize_index(options["index"]))])

    fp = _fingerprint({"tool": "tickets.show", "argv": argv})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=False,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "ticket show timed out", status_code=504)

    stderr = (result.stderr or "").strip()
    if result.exit_code not in (0, 1):
        raise ToolAPIError(
            "tool_refused",
            stderr.splitlines()[-1] if stderr else "ticket show failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    # show --json → list; show --json --index N → single object
    raw_list: list[Any]
    parsed = result.parsed_json
    if result.parse_error:
        if result.exit_code == 1 and not parsed:
            raw_list = []
        else:
            raise ToolAPIError(
                "invalid_json",
                (result.parse_error or stderr or "show returned no JSON").strip().splitlines()[-1],
                status_code=422,
                details={"exit_code": result.exit_code, "stderr": result.stderr},
            )
    elif isinstance(parsed, list):
        raw_list = parsed
    elif isinstance(parsed, dict):
        raw_list = [parsed]
    elif result.exit_code == 1 and not parsed:
        raw_list = []
    else:
        raise ToolAPIError(
            "invalid_json",
            (stderr or "show returned no JSON").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    orders_doc = _load_json(paths["orders"])
    by_index = {i + 1: o for i, o in enumerate(_orders_list(orders_doc))}
    tickets = [
        t
        for t in (
            _shape_ticket(x, orders_by_index=by_index, clock=clock, risk_meta=risk_meta)
            for x in raw_list
        )
        if t
    ]
    if filter_sym:
        tickets = [t for t in tickets if (t.get("symbol") or "") == filter_sym]

    ready_count = sum(1 for t in tickets if t.get("ready"))
    live_ready_count = sum(1 for t in tickets if t.get("live_ready"))
    historical_count = sum(1 for t in tickets if t.get("historical_fixture"))
    risk_exists = paths["risk"].is_file()
    plan_exists = (root / "trader" / "plan.json").is_file()

    prerequisites = {
        "orders": True,
        "risk_state": risk_exists,
        "plan": plan_exists,
        "paper_config": True,
        "note": (
            "Staging is trader-budget writing orders.json — ticket.py has no stage command. "
            "Engine READY requires risk PASS for evaluation 'today' and matching fingerprint. "
            "Pinned --now/--today can yield HISTORICAL FIXTURE READY only."
        ),
    }

    payload = {
        "kind": "show",
        "retrieved_at": retrieved_at,
        "tickets": tickets,
        "ticket_count": len(tickets),
        "ready_count": ready_count,
        "live_ready_count": live_ready_count,
        "historical_fixture_count": historical_count,
        "empty": len(tickets) == 0,
        "filter_symbol": filter_sym,
        "clock": clock,
        "prerequisites": prerequisites,
        "effects": _effects_for_show(paths),
        "orders_status": orders_doc.get("status") if isinstance(orders_doc, dict) else None,
        "orders_created_at": orders_doc.get("created_at") if isinstance(orders_doc, dict) else None,
        "orders_source": orders_doc.get("source") if isinstance(orders_doc, dict) else None,
        "note": (
            "Original ticket.py show --json. Never places orders. "
            "Alpaca/IBKR HTTP is out of scope for Phase 5.1."
        ),
    }

    if bool(options.get("persist", True)):
        snap = {
            "schema": "traderos.tickets_latest.v1",
            "run_id": run_id,
            "input_fingerprint": fp,
            "retrieved_at": retrieved_at,
            "kind": "show",
            "filter_symbol": filter_sym,
            "clock": clock,
            "tickets": payload,
            "exit_code": result.exit_code,
        }
        _persist_latest(root, snap)

    if live_ready_count:
        status = "ok"
    elif historical_count:
        status = "historical_fixture_ready"
    elif not tickets:
        status = "empty"
    else:
        status = "not_ready"

    unconfirmed = [
        "No brokerage connection — tickets are workspace proposals only",
        "READY ≠ filled; approve only records a yes in trader/state/broker.json",
        "Risk PASS is not authorization to trade",
    ]
    if historical_count:
        unconfirmed.insert(
            0,
            f"HISTORICAL FIXTURE READY under pinned clock / risk date {risk_meta.get('date')} "
            f"— not live-ready for NY {real_today}",
        )
    if clock_pinned:
        unconfirmed.append(f"Clock pinned: now={pinned_now!r} evaluation_today={eval_today}")

    return sanitize_public_payload(
        {
            "what": "paper order tickets via original ticket.py show --json",
            "why": "review READY vs BLOCKED proposals before any typed yes",
            "data_used": {
                "orders": ORDERS_REL,
                "risk": RISK_REL,
                "now": pinned_now,
                "evaluation_today": eval_today,
                "real_today_ny": real_today,
                "risk_date": risk_meta.get("date"),
                "clock_pinned": clock_pinned,
                "retrieved_at": retrieved_at,
                "ready_count": ready_count,
                "live_ready_count": live_ready_count,
                "historical_fixture_count": historical_count,
                "filter_symbol": filter_sym,
                "status": status,
            },
            "unconfirmed": unconfirmed,
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": status,
            "tickets": payload,
            "tool": _tool_meta(result),
        }
    )


def tickets_approve(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py approve --index --reply (records yes only — no broker HTTP)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    _require_confirm(options, label="approve")
    run_id = _run_id()
    retrieved_at = _utc_now()
    paths = _workspace_paths(root, options)
    if not paths["orders"].is_file():
        raise ToolAPIError("prerequisite", "orders.json missing", status_code=409)
    index = _normalize_index(options.get("index"))
    reply = _normalize_reply(options.get("reply"))
    # Mirror ticket.py parse_yes gate early so invalid replies never look like fixture/live conflicts.
    _words = re.findall(r"[a-z']+", reply.lower())
    if not _words or _words[0] not in ("yes", "y") or "?" in reply:
        raise ToolAPIError(
            "yes_not_accepted",
            'only a reply that starts with "yes" counts (not ok, sure, go, do it)',
            status_code=422,
        )
    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    _assert_symbol_on_orders(paths["orders"], filter_sym)

    # Preview readiness first (read-only)
    preview = tickets_show(
        {
            **{k: options.get(k) for k in ("orders", "risk", "state", "config", "now", "today")},
            "index": index,
            "symbol": filter_sym,
            "persist": False,
            "timeout_sec": options.get("timeout_sec"),
        },
        root=root,
    )
    tickets = preview.get("tickets", {}).get("tickets") or []
    match = next((t for t in tickets if t.get("index") == index), None)
    if not match:
        raise ToolAPIError("not_found", f"no ticket at index {index}", status_code=404)
    if filter_sym and match.get("symbol") != filter_sym:
        raise ToolAPIError(
            "symbol_mismatch",
            f"ticket {index} is {match.get('symbol')}, not {filter_sym}",
            status_code=409,
        )
    if not match.get("ready"):
        raise ToolAPIError(
            "not_ready",
            f"ticket {index} is not READY: {match.get('status')}",
            status_code=409,
            details={"ticket": match},
        )
    if match.get("historical_fixture") and not bool(options.get("acknowledge_historical_fixture")):
        raise ToolAPIError(
            "historical_fixture",
            "ticket is HISTORICAL FIXTURE READY only (pinned clock / stale risk date vs real NY today). "
            "Re-run risk for today, or set acknowledge_historical_fixture=true for offline demo ledger only.",
            status_code=409,
            details={
                "ticket": match,
                "clock": preview.get("tickets", {}).get("clock"),
            },
        )
    if not match.get("live_ready") and not match.get("historical_fixture"):
        raise ToolAPIError(
            "not_ready",
            f"ticket {index} is not live-ready: {match.get('status_display') or match.get('status')}",
            status_code=409,
            details={"ticket": match},
        )

    argv = ["approve", *_base_argv(paths, options), "--index", str(index), "--reply", reply]
    fp = _fingerprint({"tool": "tickets.approve", "argv": ["approve", "--index", str(index), "--reply", "***"]})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[
            {
                "path": str(options.get("state") or BROKER_STATE_REL),
                "kind": "broker_state",
            }
        ],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "ticket approve timed out", status_code=504)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if result.exit_code != 0:
        msg = (stderr or stdout or "approve refused").strip().splitlines()[-1]
        code = "duplicate_or_refused"
        if "not ready" in msg.lower():
            code = "not_ready"
        elif "not recorded" in msg.lower() or "Not recorded" in stdout:
            code = "yes_not_accepted"
        raise ToolAPIError(
            code,
            msg,
            status_code=422,
            details={"exit_code": result.exit_code, "stdout": stdout[:1500], "stderr": result.stderr},
        )

    state_rel = str(options.get("state") or BROKER_STATE_REL)
    orders_rel = str(options.get("orders") or ORDERS_REL)
    risk_rel = str(options.get("risk") or RISK_REL)
    is_hist_ledger = "historical_simulation" in state_rel.replace("\\", "/")
    effects = {
        "mutates": [state_rel],
        "reads": [orders_rel, risk_rel],
        "does_not": [
            "Call any brokerage HTTP API",
            "Place, cancel, or fill an order at a broker",
            "Modify trader/orders.json" if is_hist_ledger else "Submit to a brokerage",
        ],
        "recorded": (
            f"Explicit yes word-for-word in {state_rel} when engine accepts it"
        ),
    }
    if not is_hist_ledger:
        _append_history(
            root,
            {
                "run_id": run_id,
                "at": retrieved_at,
                "action": "approve",
                "index": index,
                "symbol": match.get("symbol"),
                "fingerprint": match.get("fingerprint"),
                "reply_len": len(reply),
                "exit_code": result.exit_code,
            },
        )
    return sanitize_public_payload(
        {
            "what": f"recorded yes for ticket {index} via ticket.py approve",
            "why": "explicit typed confirmation — still no broker HTTP in Phase 5.1",
            "data_used": {
                "index": index,
                "symbol": match.get("symbol"),
                "fingerprint": match.get("fingerprint"),
                "retrieved_at": retrieved_at,
            },
            "unconfirmed": [
                "Approval is a ledger entry only — Claude Allow-once / broker adapter is Phase 5.2+",
                "No fill was created by this call",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": "approved_recorded",
            "effects": effects,
            "ticket": match,
            "stdout": stdout[:2000],
            "tool": _tool_meta(result),
        }
    )


def tickets_decline(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py decline --index (engine has no cancel-order command)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    _require_confirm(options, label="decline")
    run_id = _run_id()
    retrieved_at = _utc_now()
    paths = _workspace_paths(root, options)
    if not paths["orders"].is_file():
        raise ToolAPIError("prerequisite", "orders.json missing", status_code=409)
    index = _normalize_index(options.get("index"))
    reply = _normalize_reply(options["reply"]) if options.get("reply") else None
    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    _assert_symbol_on_orders(paths["orders"], filter_sym)

    argv = ["decline", *_base_argv(paths, options), "--index", str(index)]
    if reply:
        argv.extend(["--reply", reply])
    fp = _fingerprint({"tool": "tickets.decline", "argv": ["decline", "--index", str(index)]})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": BROKER_STATE_REL, "kind": "broker_state"}],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "ticket decline timed out", status_code=504)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if result.exit_code != 0:
        raise ToolAPIError(
            "tool_refused",
            (stderr or stdout or "decline refused").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stdout": stdout[:1500]},
        )
    _append_history(
        root,
        {
            "run_id": run_id,
            "at": retrieved_at,
            "action": "decline",
            "index": index,
            "symbol": filter_sym,
            "exit_code": result.exit_code,
        },
    )
    return sanitize_public_payload(
        {
            "what": f"recorded decline for ticket {index}",
            "why": "explicit no — engine decline (not a live cancel_order)",
            "data_used": {"index": index, "retrieved_at": retrieved_at},
            "unconfirmed": [
                "Does not cancel resting broker orders — ticket.py has no cancel command",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": "declined",
            "effects": {
                "mutates": [BROKER_STATE_REL],
                "does_not": ["Cancel live/paper broker orders", "Call broker HTTP"],
            },
            "stdout": stdout[:2000],
            "tool": _tool_meta(result),
        }
    )


def tickets_flatten(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py flatten — replaces trader/orders.json with a market sell proposal."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    _require_confirm(options, label="flatten")
    if not bool(options.get("confirm_replace_orders")):
        raise ToolAPIError(
            "confirmation_required",
            "flatten replaces trader/orders.json — set confirm_replace_orders=true after reviewing effects",
            status_code=400,
        )
    run_id = _run_id()
    retrieved_at = _utc_now()
    symbol = normalize_symbol(str(options.get("symbol") or ""))
    if not symbol:
        raise ToolAPIError("invalid_option", "symbol required for flatten", status_code=400)

    orders_path = Path(safe_resolve_path(root, options.get("orders") or ORDERS_REL, label="orders", must_exist=False))
    config = Path(safe_resolve_path(root, options.get("config") or CONFIG_REL, label="config", must_exist=True))
    plan_path = root / "trader" / "plan.json"
    portfolio_path = root / "trader" / "portfolio.json"

    # Backup existing orders before destructive replace
    backup_rel = None
    if orders_path.is_file():
        backup_name = f"orders-{retrieved_at.replace(':', '').replace('-', '')}-{run_id[:8]}.json"
        backup_rel = f"{ORDERS_BACKUP_DIR}/{backup_name}"
        backup_path = Path(
            safe_workspace_write_path(root, None, default_rel=backup_rel, label="orders_backup")
        )
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(orders_path, backup_path)

    argv = [
        "flatten",
        "--symbol",
        symbol,
        "--orders",
        str(orders_path),
        "--config",
        str(config),
    ]
    if options.get("qty") is not None:
        try:
            qty = float(options["qty"])
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "qty must be a number", status_code=400) from exc
        if qty < 0:
            raise ToolAPIError("invalid_option", "qty must be >= 0", status_code=400)
        argv.extend(["--qty", str(qty)])
    if portfolio_path.is_file():
        argv.extend(["--portfolio", str(portfolio_path)])
    if plan_path.is_file():
        argv.extend(["--plan", str(plan_path)])
    now = _normalize_now(options.get("now"))
    today = _normalize_today(options.get("today"))
    if now:
        argv.extend(["--now", now])
    if today:
        argv.extend(["--today", today])

    fp = _fingerprint({"tool": "tickets.flatten", "argv": argv})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": ORDERS_REL, "kind": "orders"}],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "flatten timed out", status_code=504)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if result.exit_code != 0:
        raise ToolAPIError(
            "tool_refused",
            (stderr or stdout or "flatten refused").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stdout": stdout[:1500], "backup": backup_rel},
        )

    new_orders = _load_json(orders_path) if orders_path.is_file() else None
    _append_history(
        root,
        {
            "run_id": run_id,
            "at": retrieved_at,
            "action": "flatten",
            "symbol": symbol,
            "backup": backup_rel,
            "exit_code": result.exit_code,
        },
    )
    return sanitize_public_payload(
        {
            "what": f"wrote flatten sell proposal for {symbol} into orders.json",
            "why": "original ticket.py flatten — still needs risk check + typed yes before any placement",
            "data_used": {
                "symbol": symbol,
                "qty": options.get("qty"),
                "backup": backup_rel,
                "retrieved_at": retrieved_at,
            },
            "unconfirmed": [
                "Flatten only rewrote workspace proposals — no broker close_position call",
                "Re-run risk check; then approve with an explicit yes for the sell ticket",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": "orders_replaced",
            "effects": {
                "mutates": [ORDERS_REL],
                "backup": backup_rel,
                "does_not": ["Close a live/paper broker position", "Cancel bracket children at broker"],
            },
            "orders": new_orders,
            "stdout": stdout[:2000],
            "tool": _tool_meta(result),
        }
    )


def tickets_result(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py result — ledger only; does not contact a broker."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    _require_confirm(options, label="result")
    if not bool(options.get("acknowledge_no_broker")):
        raise ToolAPIError(
            "confirmation_required",
            "result does not call a broker — set acknowledge_no_broker=true to record a ledger status only",
            status_code=400,
        )
    run_id = _run_id()
    retrieved_at = _utc_now()
    paths = _workspace_paths(root, options)
    index = _normalize_index(options.get("index"))
    status = str(options.get("status") or "").strip().lower()
    if status not in {"placed", "denied", "failed"}:
        raise ToolAPIError(
            "invalid_option",
            "status must be placed|denied|failed",
            status_code=400,
        )
    if status == "placed" and not options.get("broker_id") and not options.get("filled_qty"):
        raise ToolAPIError(
            "prerequisite",
            "placed requires broker_id and/or filled evidence — do not invent fills",
            status_code=400,
        )

    argv = ["result", *_base_argv(paths, options), "--index", str(index), "--status", status]
    if options.get("broker_id"):
        bid = str(options["broker_id"]).strip()
        if not bid or len(bid) > 120 or "\x00" in bid:
            raise ToolAPIError("invalid_option", "invalid broker_id", status_code=400)
        argv.extend(["--broker-id", bid])
    if options.get("note"):
        note = str(options["note"]).strip()
        if len(note) > 500 or "\x00" in note:
            raise ToolAPIError("invalid_option", "invalid note", status_code=400)
        argv.extend(["--note", note])
    if options.get("filled_qty") is not None:
        argv.extend(["--filled-qty", str(float(options["filled_qty"]))])
    if options.get("filled_price") is not None:
        argv.extend(["--filled-price", str(float(options["filled_price"]))])
    portfolio = root / "trader" / "portfolio.json"
    if options.get("filled_qty") is not None:
        argv.extend(["--portfolio", str(portfolio)])

    fp = _fingerprint({"tool": "tickets.result", "argv": ["result", "--index", str(index), "--status", status]})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": BROKER_STATE_REL, "kind": "broker_state"}],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "ticket result timed out", status_code=504)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if result.exit_code != 0:
        raise ToolAPIError(
            "tool_refused",
            (stderr or stdout or "result refused").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stdout": stdout[:1500]},
        )
    _append_history(
        root,
        {
            "run_id": run_id,
            "at": retrieved_at,
            "action": "result",
            "index": index,
            "status": status,
            "exit_code": result.exit_code,
        },
    )
    return sanitize_public_payload(
        {
            "what": f"recorded result status={status} for ticket {index}",
            "why": "ledger update via ticket.py result — not a brokerage response",
            "data_used": {"index": index, "status": status, "retrieved_at": retrieved_at},
            "unconfirmed": [
                "TraderOS did not contact Alpaca/IBKR",
                "placed/filled here only means you supplied ledger evidence",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": f"result_{status}",
            "stdout": stdout[:2000],
            "tool": _tool_meta(result),
        }
    )


def tickets_fill(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py fill — updates portfolio ledger from user-supplied fill evidence."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    _require_confirm(options, label="fill")
    if not bool(options.get("acknowledge_no_broker")):
        raise ToolAPIError(
            "confirmation_required",
            "fill does not fetch broker fills — set acknowledge_no_broker=true with real fill evidence",
            status_code=400,
        )
    run_id = _run_id()
    retrieved_at = _utc_now()
    symbol = normalize_symbol(str(options.get("symbol") or ""))
    side = str(options.get("side") or "").strip().lower()
    if side not in {"buy", "sell"}:
        raise ToolAPIError("invalid_option", "side must be buy|sell", status_code=400)
    try:
        qty = float(options["qty"])
        price = float(options["price"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolAPIError("invalid_option", "qty and price required as numbers", status_code=400) from exc
    if qty <= 0 or price <= 0:
        raise ToolAPIError("invalid_option", "qty and price must be > 0", status_code=400)

    portfolio = Path(
        safe_workspace_write_path(root, None, default_rel=PORTFOLIO_REL, label="portfolio")
    )
    config = Path(safe_resolve_path(root, options.get("config") or CONFIG_REL, label="config", must_exist=True))
    state = Path(
        safe_resolve_path(root, options.get("state") or BROKER_STATE_REL, label="broker_state", must_exist=False)
    )
    argv = [
        "fill",
        "--symbol",
        symbol,
        "--side",
        side,
        "--qty",
        str(qty),
        "--price",
        str(price),
        "--portfolio",
        str(portfolio),
        "--config",
        str(config),
        "--state",
        str(state),
    ]
    now = _normalize_now(options.get("now"))
    if now:
        argv.extend(["--now", now])
    if options.get("date"):
        d = _normalize_today(options["date"])
        argv.extend(["--date", str(d)])

    fp = _fingerprint({"tool": "tickets.fill", "argv": argv})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[
            {"path": PORTFOLIO_REL, "kind": "portfolio"},
            {"path": BROKER_STATE_REL, "kind": "broker_state"},
        ],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "fill timed out", status_code=504)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if result.exit_code != 0:
        raise ToolAPIError(
            "tool_refused",
            (stderr or stdout or "fill refused").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code},
        )
    _append_history(
        root,
        {
            "run_id": run_id,
            "at": retrieved_at,
            "action": "fill",
            "symbol": symbol,
            "side": side,
            "qty": qty,
            "price": price,
            "exit_code": result.exit_code,
        },
    )
    return sanitize_public_payload(
        {
            "what": f"recorded {side} fill {qty} {symbol} @ {price} in portfolio ledger",
            "why": "user-supplied fill evidence via ticket.py fill — not a live broker query",
            "data_used": {
                "symbol": symbol,
                "side": side,
                "qty": qty,
                "price": price,
                "retrieved_at": retrieved_at,
            },
            "unconfirmed": ["No brokerage was queried for this fill"],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": "fill_recorded",
            "stdout": stdout[:2000],
            "tool": _tool_meta(result),
        }
    )


def tickets_log(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """ticket.py log (plain text; optional --all)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()
    state = Path(
        safe_resolve_path(root, options.get("state") or BROKER_STATE_REL, label="broker_state", must_exist=False)
    )
    argv = ["log", "--state", str(state)]
    now = _normalize_now(options.get("now"))
    today = _normalize_today(options.get("today"))
    if now:
        argv.extend(["--now", now])
    if today:
        argv.extend(["--today", today])
    if options.get("all"):
        argv.append("--all")

    fp = _fingerprint({"tool": "tickets.log", "argv": argv})
    result = ToolRunner(root).run(
        "broker",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 30),
        acquire_lock=False,
        parse_json=False,
        run_id=run_id,
        input_fingerprint=fp,
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "ticket log timed out", status_code=504)
    stdout = (result.stdout or "").strip()
    records: list[Any] = []
    if state.is_file():
        doc = _load_json(state)
        if isinstance(doc, dict) and isinstance(doc.get("orders"), list):
            records = doc["orders"]

    return sanitize_public_payload(
        {
            "what": "broker decision log via ticket.py log",
            "why": "original state/broker.json entries — not invented P&L",
            "data_used": {"state": BROKER_STATE_REL, "record_count": len(records), "retrieved_at": retrieved_at},
            "unconfirmed": ["Log text is engine-rendered; records are workspace ledger only"],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "broker_http": False,
            "status": "ok" if result.exit_code in (0, 1) else "error",
            "log": {"text": stdout[:8000], "records": records[-40:]},
            "tool": _tool_meta(result),
        }
    )


def tickets_history(*, root: Optional[Path] = None, symbol: Optional[str] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    want = normalize_symbol(symbol) if symbol else None
    path = root / "trader" / "tickets_history.json"
    runs: list[Any] = []
    if path.is_file():
        doc = _load_json(path)
        if isinstance(doc, dict) and isinstance(doc.get("runs"), list):
            for r in doc["runs"]:
                if not isinstance(r, dict):
                    continue
                if want and r.get("symbol") and str(r["symbol"]).upper() != want:
                    continue
                runs.append(r)
    return sanitize_public_payload(
        {
            "what": "application ticket action history",
            "why": "TraderOS confirmations — separate from engine broker.json",
            "data_used": {"run_count": len(runs), "filter_symbol": want},
            "unconfirmed": ["History only contains actions TraderOS actually ran"],
            "as_of": _utc_now(),
            "paper": True,
            "broker_http": False,
            "history": {"runs": runs},
            "status": "empty" if not runs else "ok",
        }
    )


def tickets_historical_prepare(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Ensure isolated hist workspace + risk PASS for fixture day (no production writes)."""
    from .historical_sim import (
        FIXTURE_NOW,
        HIST_BROKER_REL,
        HIST_ORDERS_REL,
        HIST_RISK_REL,
        ensure_historical_sim_workspace,
        historical_ticket_options,
    )
    from .trade import risk_check

    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    meta = ensure_historical_sim_workspace(root)
    opts = historical_ticket_options(options, root=root)
    risk_body = risk_check(
        {
            "symbol": options.get("symbol") or "TSLA",
            "orders": opts["orders"],
            "config": opts["config"],
            "now": opts["now"],
            "today": opts.get("today"),
            "out": HIST_RISK_REL,
            "no_write": False,
            "timeout_sec": options.get("timeout_sec") or 60,
        },
        root=root,
    )
    show = tickets_show(
        {
            **{k: opts[k] for k in ("orders", "risk", "state", "config", "now", "today")},
            "symbol": options.get("symbol") or "TSLA",
            "persist": False,
        },
        root=root,
    )
    return sanitize_public_payload(
        {
            "status": "historical_prepared",
            "label": "HISTORICAL SIMULATION",
            "workspace": meta,
            "risk": risk_body.get("risk"),
            "tickets": show.get("tickets"),
            "ticket_status": show.get("status"),
            "fixture_now": FIXTURE_NOW,
            "ledgers": {
                "orders": HIST_ORDERS_REL,
                "risk": HIST_RISK_REL,
                "broker_approvals": HIST_BROKER_REL,
            },
            "note": (
                "Risk/approvals write only under trader/state/historical_simulation/. "
                "Production trader/orders.json, risk.json, broker.json are untouched."
            ),
            "paper": True,
            "broker_http": False,
            "as_of": _utc_now(),
        }
    )


def tickets_historical_show(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    from .historical_sim import ensure_historical_sim_workspace, historical_ticket_options

    root = (root or repo_root()).resolve()
    ensure_historical_sim_workspace(root)
    opts = historical_ticket_options(options, root=root)
    opts["persist"] = False  # never write production tickets_latest.json
    out = tickets_show(opts, root=root)
    out["label"] = "HISTORICAL SIMULATION"
    out["historical_simulation"] = True
    out["note"] = (
        "Isolated historical ticket preview — approvals go to "
        "trader/state/historical_simulation/broker.json only"
    )
    return out


def tickets_historical_approve(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Explicit yes into isolated historical broker.json via ticket.py."""
    from .historical_sim import (
        HIST_BROKER_REL,
        ensure_historical_sim_workspace,
        historical_ticket_options,
    )

    root = (root or repo_root()).resolve()
    if not bool(options.get("acknowledge_historical_simulation")):
        raise ToolAPIError(
            "acknowledgement_required",
            "set acknowledge_historical_simulation=true — approval is HISTORICAL SIMULATION only "
            "and cannot authorize current-day mock submit",
            status_code=400,
        )
    # Force fixture acknowledgement for pinned-clock READY
    options = dict(options)
    options["acknowledge_historical_fixture"] = True
    ensure_historical_sim_workspace(root)
    opts = historical_ticket_options(options, root=root)
    # Ensure risk exists for fixture day
    if not Path(root / opts["risk"]).is_file():
        tickets_historical_prepare({"symbol": opts.get("symbol") or "TSLA"}, root=root)
    out = tickets_approve(opts, root=root)
    out["label"] = "HISTORICAL SIMULATION"
    out["historical_simulation"] = True
    out["approval_ledger"] = HIST_BROKER_REL
    out["authorizes"] = "historical_mock_submit_only"
    out["note"] = (
        "Approval recorded in isolated historical_simulation/broker.json. "
        "Does not modify production trader/state/broker.json. "
        "Does not authorize normal current-day mock submission."
    )
    return out
