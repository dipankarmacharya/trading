"""Entry / exit / budget / risk orchestration via original engine scripts.

Does not auto-chain stages. A risk PASS is only a rules PASS, not a strategy edge.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from .errors import ToolAPIError
from .paths import repo_root, workspace_dir
from .security import (
    assert_paper_only,
    normalize_symbol,
    safe_resolve_path,
    safe_workspace_write_path,
    sanitize_public_payload,
)
from .tool_runner import ToolRunner
from .workspace import ensure_workspace

STOP_METHODS = ("or-mid", "or-low")
# price:X, pct:X, atr:K also allowed as prefixes
TARGET_DEFAULTS = ("1R", "1.5R", "2R", "3R")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run_id() -> str:
    return str(uuid.uuid4())


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _resolve_path(root: Path, value: Optional[str], *, label: str = "path") -> Optional[str]:
    return safe_resolve_path(root, value, label=label)


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolAPIError(
            "invalid_json",
            f"{path} is not valid JSON: {exc}",
            status_code=422,
        ) from exc


def _envelope(
    *,
    what: str,
    why: str,
    data_used: dict[str, Any],
    unconfirmed: Sequence[str],
    run_id: str,
    input_fingerprint: str,
    tool_result: dict[str, Any],
    payload_key: str,
    payload: Any,
    wrote: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    return sanitize_public_payload(
        {
            "what": what,
            "why": why,
            "data_used": data_used,
            "unconfirmed": list(unconfirmed),
            "run_id": run_id,
            "input_fingerprint": input_fingerprint,
            "as_of": _utc_now(),
            "paper": True,
            "note": (
                "Upstream risk PASS / entry TRIGGERED are rules or bar-close signals, "
                "not proof of profitability. Stages are not auto-advanced."
            ),
            "tool": tool_result,
            "wrote": wrote,
            payload_key: payload,
        }
    )


def _run_tool(
    root: Path,
    tool: str,
    argv: list[str],
    *,
    timeout_sec: float,
    acquire_lock: bool,
    run_id: Optional[str] = None,
    input_fingerprint: Optional[str] = None,
    artifact_refs: Optional[list] = None,
) -> Any:
    runner = ToolRunner(root)
    result = runner.run(
        tool,
        argv,
        timeout_sec=timeout_sec,
        acquire_lock=acquire_lock,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=input_fingerprint,
        artifact_refs=artifact_refs,
    )
    return result


def _tool_meta(result: Any) -> dict[str, Any]:
    return {
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "argv": result.argv,
        "stderr": result.stderr,
        "timed_out": result.timed_out,
        "run_id": getattr(result, "run_id", None),
        "input_fingerprint": getattr(result, "input_fingerprint", None),
        "persisted": getattr(result, "persisted", False),
    }


# --- Entry -----------------------------------------------------------------------

def entry_check(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()

    symbol = normalize_symbol(str(options.get("symbol") or ""))

    setup = options.get("setup") or "orb"
    if setup not in ("orb", "level"):
        raise ToolAPIError(
            "unsupported_option",
            "entry setup must be orb or level (TOOL_CONTRACTS)",
            status_code=400,
        )
    if setup == "level" and options.get("level") is None:
        raise ToolAPIError(
            "prerequisite",
            "level setup requires --level PRICE",
            status_code=400,
            details={"needed": "level"},
        )

    side = options.get("side") or "buy"
    if side not in ("buy", "long"):
        raise ToolAPIError(
            "unsupported_option",
            "v2 entry plans longs only; short/sell is not supported here",
            status_code=400,
        )

    offline = _resolve_path(root, options.get("offline"), label="offline")
    argv = ["check", symbol, "--json", "--setup", setup, "--side", "buy"]
    if options.get("or_minutes") is not None:
        argv.extend(["--or-minutes", str(int(options["or_minutes"]))])
    if options.get("interval"):
        if options["interval"] not in ("5m", "1m"):
            raise ToolAPIError("unsupported_option", "interval must be 5m or 1m", status_code=400)
        argv.extend(["--interval", options["interval"]])
    if options.get("level") is not None:
        argv.extend(["--level", str(options["level"])])
    if options.get("min_volume_x") is not None:
        argv.extend(["--min-volume-x", str(options["min_volume_x"])])
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])
    if offline:
        argv.extend(["--offline", offline])
    if options.get("config"):
        cfg = safe_resolve_path(root, options["config"], label="config")
        argv.extend(["--config", str(cfg)])
    write = bool(options.get("write"))
    if write:
        argv.append("--write")

    fp = _fingerprint({"tool": "entry.check", "argv": argv})
    artifacts = []
    if write:
        artifacts.append({"path": "trader/entry.json", "kind": "entry"})
    result = _run_tool(
        root,
        "entry",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=write,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=artifacts,
    )
    # Domain: exit 0 triggered, 1 otherwise — both may return JSON.
    if result.timed_out:
        raise ToolAPIError("timeout", "entry check timed out", status_code=504)
    if result.parse_error or not isinstance(result.parsed_json, dict):
        msg = (result.stderr or result.parse_error or "entry returned no JSON").strip()
        raise ToolAPIError(
            "missing_data" if "no data" in msg.lower() or "no-data" in msg.lower() else "tool_refused",
            msg.splitlines()[-1] if msg else "entry check failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    payload = result.parsed_json
    if payload.get("symbol") and str(payload["symbol"]).upper() != symbol:
        raise ToolAPIError(
            "symbol_mismatch",
            f"entry result symbol {payload.get('symbol')} != requested {symbol}",
            status_code=409,
        )

    status = payload.get("status")
    forming = payload.get("forming")
    unconfirmed = list(result.unconfirmed)
    if forming:
        unconfirmed.append(
            "a forming/incomplete bar is present — upstream does not count it until it closes"
        )
    if status not in ("triggered",):
        unconfirmed.append(
            f"status is {status!r}; this is not a buy signal and does not advance the pipeline"
        )

    wrote = None
    if write and status == "triggered":
        entry_path = workspace_dir(root) / "entry.json"
        wrote = {"path": str(entry_path), "exists": entry_path.is_file()}
    elif write:
        wrote = {
            "path": str(workspace_dir(root) / "entry.json"),
            "exists": (workspace_dir(root) / "entry.json").is_file(),
            "note": "write requested; upstream writes on check --write regardless of status",
        }

    return _envelope(
        what=f"entry check for {symbol}",
        why="original trader-entry/entry.py check — bar-close rule only",
        data_used={
            "symbol": symbol,
            "setup": setup,
            "offline": offline,
            "now": options.get("now"),
            "data_time": payload.get("data_time"),
            "status": status,
            "phase": payload.get("phase"),
        },
        unconfirmed=unconfirmed,
        run_id=run_id,
        input_fingerprint=fp,
        tool_result=_tool_meta(result),
        payload_key="entry",
        payload=payload,
        wrote=wrote,
    )


# --- Exit ------------------------------------------------------------------------

def exit_plan(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    ws = workspace_dir(root)

    expect_symbol = normalize_symbol(options["symbol"]) if options.get("symbol") else None
    from_path = options.get("from_path") or options.get("from")
    entry_file = ws / "entry.json"

    # Symbol guard against consuming another ticker's entry.json
    if not from_path and entry_file.is_file() and expect_symbol:
        existing = _load_json(entry_file)
        if isinstance(existing, dict) and existing.get("symbol"):
            if str(existing["symbol"]).upper() != expect_symbol:
                raise ToolAPIError(
                    "symbol_mismatch",
                    f"trader/entry.json is for {existing.get('symbol')}, not {expect_symbol}",
                    status_code=409,
                    details={"entry_symbol": existing.get("symbol"), "requested": expect_symbol},
                )

    has_manual = options.get("entry") is not None
    if not has_manual and not from_path and not entry_file.is_file():
        raise ToolAPIError(
            "prerequisite",
            "exit plan needs trader/entry.json or explicit --entry / --from",
            status_code=409,
            details={"needed": ["entry.json or entry+levels"]},
        )

    stop = options.get("stop") or "or-mid"
    if stop not in STOP_METHODS and not (
        stop.startswith("price:") or stop.startswith("pct:") or stop.startswith("atr:")
    ):
        raise ToolAPIError(
            "unsupported_option",
            "stop must be or-mid, or-low, price:X, pct:X, or atr:K",
            status_code=400,
        )

    target = options.get("target") or "2R"
    if not (
        target in TARGET_DEFAULTS
        or target.endswith("R")
        or target.startswith("price:")
    ):
        raise ToolAPIError(
            "unsupported_option",
            "target must be like 1R/2R or price:X",
            status_code=400,
        )

    argv = ["plan", "--json", "--stop", str(stop), "--target", str(target)]
    if from_path:
        argv.extend(["--from", str(_resolve_path(root, from_path, label="from"))])
    if expect_symbol:
        argv.extend(["--symbol", expect_symbol])
    for flag, key in (
        ("--entry", "entry"),
        ("--or-high", "or_high"),
        ("--or-low", "or_low"),
        ("--or-minutes", "or_minutes"),
        ("--setup", "setup"),
        ("--date", "date"),
        ("--time", "time"),
        ("--entry-bar", "entry_bar"),
        ("--interval", "interval"),
        ("--flat-by", "flat_by"),
        ("--now", "now"),
    ):
        if options.get(key) is not None:
            argv.extend([flag, str(options[key])])
    if options.get("config"):
        argv.extend(["--config", str(safe_resolve_path(root, options["config"], label="config"))])
    if options.get("side"):
        if options["side"] not in ("buy", "long"):
            raise ToolAPIError("unsupported_option", "v2 exit plans longs only", status_code=400)
        argv.extend(["--side", "buy"])
    offline = _resolve_path(root, options.get("offline"), label="offline")
    if offline:
        if not str(stop).startswith("atr:"):
            raise ToolAPIError(
                "unsupported_option",
                "exit --offline is only used for atr:K stops; not inventing ATR without atr stop",
                status_code=400,
            )
        argv.extend(["--offline", offline])

    write = bool(options.get("write", True))
    if write:
        argv.append("--write")

    fp = _fingerprint({"tool": "exit.plan", "argv": argv})
    artifacts = [{"path": "trader/plan.json", "kind": "plan"}] if write else []
    result = _run_tool(
        root,
        "exit",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=write,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=artifacts,
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "exit plan timed out", status_code=504)
    if result.exit_code != 0 or result.parse_error or not isinstance(result.parsed_json, dict):
        msg = (result.stderr or result.parse_error or "exit plan refused").strip()
        raise ToolAPIError(
            "tool_refused",
            msg.splitlines()[-1] if msg else "exit plan refused",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )
    payload = result.parsed_json

    if expect_symbol and payload.get("symbol") and str(payload["symbol"]).upper() != expect_symbol:
        raise ToolAPIError(
            "symbol_mismatch",
            f"plan symbol {payload.get('symbol')} != requested {expect_symbol}",
            status_code=409,
        )

    wrote = None
    if write:
        plan_path = ws / "plan.json"
        wrote = {"path": str(plan_path), "exists": plan_path.is_file()}

    return _envelope(
        what=f"exit plan for {payload.get('symbol')}",
        why="original trader-exit/exit.py plan — stop/target arithmetic only",
        data_used={
            "stop": stop,
            "target": target,
            "from_entry_file": bool(not has_manual and entry_file.is_file()),
            "symbol": payload.get("symbol"),
        },
        unconfirmed=result.unconfirmed
        + [
            payload.get("note")
            or "A stop is a plan, not a guarantee",
        ],
        run_id=run_id,
        input_fingerprint=fp,
        tool_result=_tool_meta(result),
        payload_key="plan",
        payload=payload,
        wrote=wrote,
    )


def get_plan(*, root: Optional[Path] = None, expect_symbol: Optional[str] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    if expect_symbol:
        expect_symbol = normalize_symbol(expect_symbol)
    path = workspace_dir(root) / "plan.json"
    if not path.is_file():
        raise ToolAPIError(
            "prerequisite",
            "trader/plan.json does not exist — run POST /api/exit/plan first",
            status_code=404,
            details={"needed": "plan.json"},
        )
    data = _load_json(path)
    if not isinstance(data, dict):
        raise ToolAPIError("invalid_json", "plan.json must be an object", status_code=422)
    required = ("symbol", "entry", "stop", "target", "risk_per_share")
    missing = [k for k in required if k not in data]
    if missing:
        raise ToolAPIError(
            "invalid_json",
            f"plan.json missing fields: {', '.join(missing)}",
            status_code=422,
            details={"missing": missing},
        )
    if expect_symbol and str(data.get("symbol", "")).upper() != expect_symbol.upper():
        raise ToolAPIError(
            "symbol_mismatch",
            f"plan.json is for {data.get('symbol')}, not {expect_symbol}",
            status_code=409,
        )
    return {
        "what": "loaded trader/plan.json",
        "why": "validated workspace plan written by trader-exit",
        "data_used": {
            "path": str(path),
            "symbol": data.get("symbol"),
            "as_of": data.get("created_at"),
            "stop_rule": data.get("stop_rule"),
            "target_r": data.get("target_r"),
        },
        "unconfirmed": [
            data.get("note") or "A stop is a plan, not a guarantee",
            "plan may be stale relative to live quotes",
        ],
        "as_of": _utc_now(),
        "plan": data,
    }


# --- Budget ----------------------------------------------------------------------

def budget_size(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    ws = workspace_dir(root)

    if options.get("plan"):
        plan_resolved = safe_resolve_path(root, options["plan"], label="plan", must_exist=True)
        plan_path = Path(plan_resolved)  # type: ignore[arg-type]
    else:
        plan_path = ws / "plan.json"
    if not plan_path.is_file():
        raise ToolAPIError(
            "prerequisite",
            "budget sizing needs a plan.json from trader-exit",
            status_code=409,
            details={"needed": "plan.json", "path": str(plan_path)},
        )

    plan = _load_json(plan_path)
    if not isinstance(plan, dict):
        raise ToolAPIError("invalid_json", "plan.json must be an object", status_code=422)

    expect_symbol = normalize_symbol(options["symbol"]) if options.get("symbol") else None
    if expect_symbol and str(plan.get("symbol", "")).upper() != expect_symbol:
        raise ToolAPIError(
            "symbol_mismatch",
            f"plan.json is for {plan.get('symbol')}, not {expect_symbol}",
            status_code=409,
        )

    # Day-trade path only in Step 3 (weights mode is a different product path).
    if options.get("weights") or options.get("targets"):
        raise ToolAPIError(
            "unsupported_option",
            "weights/targets mode is not exposed in Step 3 day-trade API",
            status_code=400,
        )

    argv = ["--json", "--plan", str(plan_path)]
    config = options.get("config") or str(ws / "config.json")
    cfg_path = safe_resolve_path(root, config, label="config", must_exist=True)
    argv.extend(["--config", str(cfg_path)])
    if options.get("budget") is not None:
        argv.extend(["--budget", str(options["budget"])])
    if options.get("limit") is not None:
        # nargs='?' const='plan' — pass --limit or --limit PRICE
        if options["limit"] is True or options["limit"] == "plan":
            argv.append("--limit")
        else:
            argv.extend(["--limit", str(options["limit"])])
    if options.get("prices"):
        argv.extend(["--prices", str(_resolve_path(root, options["prices"], label="prices"))])
    if options.get("portfolio"):
        argv.extend(
            ["--portfolio", str(_resolve_path(root, options["portfolio"], label="portfolio"))]
        )
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])

    write = bool(options.get("write", True))
    if write:
        argv.append("--write")

    fp = _fingerprint({"tool": "budget.size", "argv": argv})
    artifacts = [{"path": "trader/orders.json", "kind": "orders"}] if write else []
    result = _run_tool(
        root,
        "budget",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=write,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=artifacts,
    )
    if result.exit_code != 0 or result.timed_out or not isinstance(result.parsed_json, dict):
        msg = (result.stderr or result.parse_error or "budget sizing refused").strip()
        raise ToolAPIError(
            "tool_refused",
            msg.splitlines()[-1] if msg else "budget failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    payload = result.parsed_json
    sizing = payload.get("sizing") if isinstance(payload.get("sizing"), dict) else payload
    order = None
    if isinstance(payload.get("order"), dict):
        order = payload["order"]
    elif isinstance(payload.get("orders"), list) and payload["orders"]:
        order = payload["orders"][0]

    # Labels for derived fields
    labeled = {
        "shares": None,
        "notional_usd": None,
        "planned_risk_usd": None,
        "binding_limit": None,
        "source_labels": {
            "shares": "upstream sizing.qty (or orders[].qty)",
            "notional_usd": "upstream sizing.cost when present, else qty * entry",
            "planned_risk_usd": "upstream sizing.max_loss / orders[].plan.max_loss",
        },
    }
    if isinstance(sizing, dict):
        shares = sizing.get("qty")
        if shares is not None:
            labeled["shares"] = int(float(shares))
        entry = sizing.get("entry") or sizing.get("entry_plan")
        if sizing.get("cost") is not None:
            labeled["notional_usd"] = sizing.get("cost")
        elif labeled["shares"] is not None and entry is not None:
            labeled["notional_usd"] = round(float(labeled["shares"]) * float(entry), 2)
        if sizing.get("max_loss") is not None:
            labeled["planned_risk_usd"] = sizing.get("max_loss")
        labeled["binding_limit"] = sizing.get("bound_by")
        if not labeled["binding_limit"]:
            for lim in sizing.get("limits") or []:
                if isinstance(lim, dict) and lim.get("binds"):
                    labeled["binding_limit"] = lim.get("name")
                    break
    if order and labeled["shares"] is None and order.get("qty") is not None:
        labeled["shares"] = int(float(order["qty"]))
    if order and isinstance(order.get("plan"), dict) and order["plan"].get("max_loss") is not None:
        labeled["planned_risk_usd"] = order["plan"]["max_loss"]

    wrote = None
    if write:
        op = ws / "orders.json"
        wrote = {"path": str(op), "exists": op.is_file()}

    return _envelope(
        what=f"budget size for {plan.get('symbol')}",
        why="original trader-budget/size.py — max-loss / cap / cash limits",
        data_used={
            "plan": str(plan_path),
            "symbol": plan.get("symbol"),
            "budget_override": options.get("budget"),
        },
        unconfirmed=result.unconfirmed
        + [
            "bracket why/plan notes are not sent to a broker",
            "a stop fill can be worse than the stop price",
        ],
        run_id=run_id,
        input_fingerprint=fp,
        tool_result=_tool_meta(result),
        payload_key="budget",
        payload={
            "upstream": payload,
            "labeled": labeled,
            "order": order,
        },
        wrote=wrote,
    )


# --- Risk ------------------------------------------------------------------------

def risk_check(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    ws = workspace_dir(root)

    if options.get("orders"):
        orders_resolved = safe_resolve_path(root, options["orders"], label="orders", must_exist=True)
        orders_path = Path(orders_resolved)  # type: ignore[arg-type]
    else:
        orders_path = ws / "orders.json"
    if not orders_path.is_file():
        raise ToolAPIError(
            "prerequisite",
            "risk check needs trader/orders.json from trader-budget",
            status_code=409,
            details={"needed": "orders.json", "path": str(orders_path)},
        )

    orders_doc = _load_json(orders_path)
    expect_symbol = normalize_symbol(options["symbol"]) if options.get("symbol") else None
    if expect_symbol:
        syms = []
        if isinstance(orders_doc, dict) and isinstance(orders_doc.get("orders"), list):
            syms = [str(o.get("symbol", "")).upper() for o in orders_doc["orders"] if isinstance(o, dict)]
        elif isinstance(orders_doc, list):
            syms = [str(o.get("symbol", "")).upper() for o in orders_doc if isinstance(o, dict)]
        if syms and expect_symbol not in syms:
            raise ToolAPIError(
                "symbol_mismatch",
                f"orders.json symbols {syms} do not include {expect_symbol}",
                status_code=409,
            )

    argv = ["--json", "--orders", str(orders_path)]
    config = options.get("config") or str(ws / "config.json")
    cfg_path = safe_resolve_path(root, config, label="config", must_exist=True)
    argv.extend(["--config", str(cfg_path)])
    if options.get("portfolio"):
        argv.extend(
            ["--portfolio", str(_resolve_path(root, options["portfolio"], label="portfolio"))]
        )
    if options.get("prices"):
        argv.extend(["--prices", str(_resolve_path(root, options["prices"], label="prices"))])
    if options.get("state"):
        argv.extend(["--state", str(_resolve_path(root, options["state"], label="state"))])
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])
    if options.get("today"):
        argv.extend(["--today", str(options["today"])])
    if options.get("out"):
        out_path = safe_workspace_write_path(
            root, options["out"], default_rel="state/risk.json", label="out"
        )
        argv.extend(["--out", out_path])
    no_write = bool(options.get("no_write", False))
    if no_write:
        argv.append("--no-write")

    fp = _fingerprint({"tool": "risk.check", "argv": argv})
    artifacts = (
        [{"path": "trader/state/risk.json", "kind": "risk_state"}] if not no_write else []
    )
    # Fail closed: lock when writing risk state
    result = _run_tool(
        root,
        "risk",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=not no_write,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=artifacts,
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "risk check timed out", status_code=504)
    if result.parse_error or not isinstance(result.parsed_json, dict):
        msg = (result.stderr or result.parse_error or "risk check failed").strip()
        # Missing inputs should fail closed
        raise ToolAPIError(
            "tool_refused",
            msg.splitlines()[-1] if msg else "risk check failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    payload = result.parsed_json
    results = payload.get("results") if isinstance(payload.get("results"), list) else []
    summary = {
        "pass": payload.get("pass"),
        "block": payload.get("block"),
        "all_pass": int(payload.get("block") or 0) == 0 and int(payload.get("pass") or 0) > 0,
        "verdicts": [
            {
                "index": r.get("index"),
                "symbol": r.get("symbol"),
                "verdict": r.get("verdict"),
                "reasons": r.get("reasons") or [],
                "warnings": r.get("warnings") or [],
                "info": r.get("info") or [],
                "fingerprint": r.get("fingerprint"),
                "max_loss": r.get("max_loss"),
                "reward_risk": r.get("reward_risk"),
            }
            for r in results
            if isinstance(r, dict)
        ],
    }

    return _envelope(
        what="risk check on proposed orders",
        why="original trader-risk/check.py — PASS is rules-only, not a trade recommendation",
        data_used={
            "orders": str(orders_path),
            "now": options.get("now"),
            "no_write": no_write,
        },
        unconfirmed=result.unconfirmed
        + [
            "PASS means the order may be shown for approval — not that the strategy is profitable",
            "prices older than 15 minutes are ignored by upstream risk rules",
        ],
        run_id=run_id,
        input_fingerprint=fp,
        tool_result=_tool_meta(result),
        payload_key="risk",
        payload={"upstream": payload, "summary": summary},
        wrote={
            "path": str(ws / "state" / "risk.json"),
            "written": not no_write and (ws / "state" / "risk.json").is_file(),
        },
    )
