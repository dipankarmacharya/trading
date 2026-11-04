"""Callable adapters — invoke existing FastAPI service functions only."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from ..charts import get_chart
from ..errors import ToolAPIError
from ..history import list_runs, list_scan_history
from ..jobs import JOB_QUEUE, JobNotFoundError
from ..paths import TOOL_SCRIPTS, engine_dir, list_skills, read_engine_sha, repo_root, workspace_dir
from ..scanner import ScannerAPIError, enqueue_scanner, load_universe, load_watchlist
from ..trade import budget_size, entry_check, exit_plan, get_plan, risk_check
from ..workspace import ensure_workspace
from .evidence import (
    assert_symbol_match,
    build_evidence,
    classify_mode,
    fingerprint_file,
)
from .permissions import AgentPermissionError, assert_tool_executable
from .registry import get_tool
from .types import FreshnessClass, SourceType, ToolInvokeResult


def _session_date_from_now(now: Optional[str]) -> Optional[str]:
    if not now:
        return None
    # "2026-10-19 10:15" or ISO
    return now.strip()[:10] or None


def _wait_job(job_id: str, *, timeout_sec: float) -> dict[str, Any]:
    deadline = time.time() + timeout_sec
    last = None
    while time.time() < deadline:
        try:
            job = JOB_QUEUE.get(job_id)
        except JobNotFoundError as exc:
            raise AgentPermissionError("job_not_found", str(exc), tool_id="job_get") from exc
        last = job.as_dict()
        if last.get("status") in {"completed", "failed", "cancelled", "interrupted"}:
            return last
        time.sleep(0.05)
    raise AgentPermissionError(
        "tool_timeout",
        f"Job {job_id} did not finish within {timeout_sec}s",
        tool_id="job_get",
    )


def invoke_tool(tool_id: str, params: Optional[dict[str, Any]] = None) -> ToolInvokeResult:
    """Execute an allowlisted tool or raise AgentPermissionError / ToolAPIError."""
    params = dict(params or {})
    spec = get_tool(tool_id)
    assert_tool_executable(spec)
    adapter = ADAPTERS.get(spec.adapter_name or "")
    if adapter is None:
        raise AgentPermissionError(
            "agent_tool_not_callable",
            f"No adapter for {tool_id}",
            tool_id=tool_id,
        )
    try:
        return adapter(params)
    except AgentPermissionError:
        raise
    except ToolAPIError as exc:
        ev = build_evidence(
            tool_registry_id=tool_id,
            engine_skill=spec.engine_skill,
            api_route=spec.api_route,
            symbol=params.get("symbol"),
            input_parameters=params,
            result={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
            errors=[exc.message],
            result_status="error",
            http_status=exc.status_code,
        )
        return ToolInvokeResult(
            ok=False,
            tool_id=tool_id,
            evidence=ev,
            data={},
            error_code=exc.code,
            error_message=exc.message,
        )
    except ScannerAPIError as exc:
        ev = build_evidence(
            tool_registry_id=tool_id,
            engine_skill=spec.engine_skill,
            api_route=spec.api_route,
            input_parameters=params,
            result={"error": {"code": exc.code, "message": exc.message}},
            errors=[exc.message],
            result_status="error",
            http_status=exc.status_code,
        )
        return ToolInvokeResult(
            ok=False,
            tool_id=tool_id,
            evidence=ev,
            error_code=exc.code,
            error_message=exc.message,
        )


# ----- adapters -----------------------------------------------------------------

def health_get(params: dict[str, Any]) -> ToolInvokeResult:
    root = repo_root()
    skills = list_skills(root)
    body = {
        "ok": True,
        "engine_present": engine_dir(root).is_dir(),
        "engine_sha": read_engine_sha(root),
        "skills_found": skills,
        "skills_expected": len(TOOL_SCRIPTS),
        "tools_registered": sorted(TOOL_SCRIPTS.keys()),
    }
    ev = build_evidence(
        tool_registry_id="health_get",
        api_route="GET /api/health",
        result=body,
        source_type=SourceType.APP_DERIVED,
        freshness_class=FreshnessClass.LIVE,
        calculated_values={"skills_found_count": len(skills)},
    )
    return ToolInvokeResult(ok=True, tool_id="health_get", evidence=ev, data=body)


def workspace_get(params: dict[str, Any]) -> ToolInvokeResult:
    status = ensure_workspace(repo_root())
    data = status.as_dict() if hasattr(status, "as_dict") else dict(status.__dict__)
    ev = build_evidence(
        tool_registry_id="workspace_get",
        api_route="GET /api/workspace",
        result=data,
        source_type=SourceType.WORKSPACE_ARTIFACT,
    )
    return ToolInvokeResult(ok=True, tool_id="workspace_get", evidence=ev, data=data)


def universe_get(params: dict[str, Any]) -> ToolInvokeResult:
    data = load_universe()
    ev = build_evidence(
        tool_registry_id="universe_get",
        engine_skill="scanner",
        api_route="GET /api/universe",
        result=data,
        source_type=SourceType.WORKSPACE_ARTIFACT,
        calculated_values={"count": data.get("count"), "favorites": len(data.get("favorites") or [])},
        artifact_paths=["trader/universe.txt", "trader/favorites.txt"],
    )
    return ToolInvokeResult(ok=True, tool_id="universe_get", evidence=ev, data=data)


def watchlist_get(params: dict[str, Any]) -> ToolInvokeResult:
    data = load_watchlist()
    hits = data.get("hits") if isinstance(data.get("hits"), list) else []
    ev = build_evidence(
        tool_registry_id="watchlist_get",
        engine_skill="scanner",
        api_route="GET /api/watchlist",
        data_as_of=data.get("as_of") if isinstance(data.get("as_of"), str) else None,
        result={"watchlist": data},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        freshness_class=FreshnessClass.STALE_ARTIFACT,
        calculated_values={"hit_count": len(hits)},
        artifact_paths=["trader/watchlist.json"],
        artifact_fingerprint=fingerprint_file(workspace_dir() / "watchlist.json"),
        warnings=["watchlist may be stale — re-run scanner for a fresh scan"],
    )
    return ToolInvokeResult(ok=True, tool_id="watchlist_get", evidence=ev, data={"watchlist": data})


def plan_get(params: dict[str, Any]) -> ToolInvokeResult:
    symbol = params.get("symbol")
    data = get_plan(expect_symbol=symbol)
    plan = data.get("plan") if isinstance(data, dict) else None
    plan_sym = plan.get("symbol") if isinstance(plan, dict) else None
    if symbol:
        assert_symbol_match(str(symbol), plan_sym, ctx="plan_get")
    calc = {}
    if isinstance(plan, dict):
        for k in ("entry", "stop", "target", "risk_per_share", "flat_by"):
            if k in plan:
                calc[k] = plan[k]
    ev = build_evidence(
        tool_registry_id="plan_get",
        engine_skill="exit",
        api_route="GET /api/plan",
        symbol=symbol or plan_sym,
        result=data if isinstance(data, dict) else {},
        calculated_values=calc,
        source_type=SourceType.WORKSPACE_ARTIFACT,
        artifact_paths=["trader/plan.json"],
        artifact_fingerprint=fingerprint_file(workspace_dir() / "plan.json"),
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="plan_get", evidence=ev, data=data if isinstance(data, dict) else {})


def charts_get(params: dict[str, Any]) -> ToolInvokeResult:
    symbol = str(params.get("symbol") or "").upper()
    if not symbol:
        raise AgentPermissionError("invalid_input", "charts_get requires symbol", tool_id="charts_get")
    offline = params.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline)
    data = get_chart(
        symbol,
        interval=str(params.get("interval") or "5m"),
        range_=params.get("range"),
        offline=offline,
        include_incomplete=bool(params.get("include_incomplete", False)),
        include_workspace_overlays=bool(params.get("include_overlays", True)),
    )
    # chart payload shape varies — keep full result
    as_of = None
    if isinstance(data, dict):
        as_of = data.get("as_of") or data.get("data_as_of")
        if data.get("source") == "offline":
            src, fresh = SourceType.FIXTURE, FreshnessClass.HISTORICAL_FIXTURE
            actual = "offline_fixture"
    ev = build_evidence(
        tool_registry_id="charts_get",
        api_route="GET /api/charts/{symbol}",
        symbol=symbol,
        timeframe=str(params.get("interval") or "5m"),
        source_type=src,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        data_as_of=as_of if isinstance(as_of, str) else None,
        market_session_date=_session_date_from_now(params.get("now")),
        input_parameters=params,
        result=data if isinstance(data, dict) else {"chart": data},
    )
    return ToolInvokeResult(ok=True, tool_id="charts_get", evidence=ev, data=data if isinstance(data, dict) else {})


def entry_check_adapter(params: dict[str, Any]) -> ToolInvokeResult:
    symbol = str(params.get("symbol") or "").upper()
    offline = params.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline)
    opts = {
        "symbol": symbol,
        "offline": offline,
        "now": params.get("now"),
        "setup": params.get("setup") or "orb",
        "write": bool(params.get("write", False)),
        "timeout_sec": float(params.get("timeout_sec") or 60),
    }
    if params.get("level") is not None:
        opts["level"] = params["level"]
    data = entry_check(opts)
    entry = data.get("entry") if isinstance(data, dict) else None
    status = entry.get("status") if isinstance(entry, dict) else None
    calc: dict[str, Any] = {"entry_status": status}
    if isinstance(entry, dict):
        if entry.get("setup") is not None:
            calc["setup"] = entry.get("setup")
        opening_range = (
            entry.get("opening_range") if isinstance(entry.get("opening_range"), dict) else {}
        )
        trigger = entry.get("trigger") if isinstance(entry.get("trigger"), dict) else {}
        if opening_range.get("high") is not None:
            calc["or_high"] = opening_range.get("high")
            calc["opening_range_high"] = opening_range.get("high")
        if opening_range.get("low") is not None:
            calc["or_low"] = opening_range.get("low")
            calc["opening_range_low"] = opening_range.get("low")
        if opening_range.get("minutes") is not None:
            calc["opening_range_minutes"] = opening_range.get("minutes")
        if trigger.get("price") is not None:
            calc["trigger_price"] = trigger.get("price")
        trigger_time = trigger.get("time") or trigger.get("close_time")
        if trigger_time is not None:
            calc["trigger_time"] = trigger_time
    ev = build_evidence(
        tool_registry_id="entry_check",
        engine_skill="entry",
        engine_script="trader-entry/entry.py",
        api_route="POST /api/entry/check",
        symbol=symbol,
        timeframe="5m",
        market_session_date=_session_date_from_now(params.get("now")),
        source_type=src,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        data_as_of=params.get("now"),
        input_parameters=opts,
        input_fingerprint=data.get("input_fingerprint") if isinstance(data, dict) else None,
        result=data if isinstance(data, dict) else {},
        calculated_values=calc,
        artifact_paths=["trader/entry.json"] if opts["write"] else [],
    )
    return ToolInvokeResult(ok=True, tool_id="entry_check", evidence=ev, data=data if isinstance(data, dict) else {})


def exit_plan_adapter(params: dict[str, Any]) -> ToolInvokeResult:
    symbol = str(params.get("symbol") or "").upper() or None
    opts: dict[str, Any] = {
        "symbol": symbol,
        "now": params.get("now"),
        "write": bool(params.get("write", True)),
        "stop": params.get("stop") or "or-mid",
        "target": params.get("target") or "1R",
        "timeout_sec": float(params.get("timeout_sec") or 60),
    }
    for k in ("entry", "or_high", "or_low", "from"):
        if params.get(k) is not None:
            opts["from" if k == "from" else k] = params[k]
    if params.get("from_path"):
        opts["from"] = params["from_path"]
    # Prefer writing into agent research dir when provided
    if params.get("write_path"):
        opts["write"] = True
        # trade.exit_plan uses --write without custom path via bool; path support via write flag only
        # Keep default plan.json unless callers copy — Phase 6.1 uses isolated TRADEROS_ROOT in tests.
    data = exit_plan(opts)
    plan = data.get("plan") if isinstance(data, dict) else None
    if symbol and isinstance(plan, dict):
        assert_symbol_match(symbol, plan.get("symbol"), ctx="exit_plan")
    calc = {}
    if isinstance(plan, dict):
        for k in ("entry", "stop", "target", "risk_per_share", "stop_rule", "flat_by"):
            if k in plan:
                calc[k] = plan[k]
    offline = params.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline or "fixture_levels")
    if offline:
        pass
    else:
        # levels often from prior offline entry — mark as app/workspace
        src, fresh = SourceType.WORKSPACE_ARTIFACT, FreshnessClass.HISTORICAL_FIXTURE
        actual = params.get("actual_data_mode") or "derived_from_entry_or_inline"
    ev = build_evidence(
        tool_registry_id="exit_plan",
        engine_skill="exit",
        engine_script="trader-exit/exit.py",
        api_route="POST /api/exit/plan",
        symbol=symbol,
        market_session_date=_session_date_from_now(params.get("now")),
        source_type=src,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        data_as_of=params.get("now"),
        input_parameters=opts,
        input_fingerprint=data.get("input_fingerprint") if isinstance(data, dict) else None,
        result=data if isinstance(data, dict) else {},
        calculated_values=calc,
        artifact_paths=["trader/plan.json"] if opts.get("write") else [],
        artifact_fingerprint=fingerprint_file(workspace_dir() / "plan.json") if opts.get("write") else None,
    )
    return ToolInvokeResult(ok=True, tool_id="exit_plan", evidence=ev, data=data if isinstance(data, dict) else {})


def budget_size_adapter(params: dict[str, Any]) -> ToolInvokeResult:
    opts = {
        "symbol": params.get("symbol"),
        "now": params.get("now"),
        "write": bool(params.get("write", True)),
        "plan": params.get("plan"),
        "budget": params.get("budget"),
        "timeout_sec": float(params.get("timeout_sec") or 60),
    }
    data = budget_size(opts)
    labeled = {}
    if isinstance(data, dict):
        budget = data.get("budget") or {}
        if isinstance(budget, dict):
            labeled = budget.get("labeled") or {}
    calc = {}
    if isinstance(labeled, dict):
        for k in ("shares", "planned_risk_usd", "notional_usd"):
            if k in labeled:
                calc[k] = labeled[k]
    ev = build_evidence(
        tool_registry_id="budget_size",
        engine_skill="budget",
        engine_script="trader-budget/size.py",
        api_route="POST /api/budget/size",
        symbol=params.get("symbol"),
        market_session_date=_session_date_from_now(params.get("now")),
        source_type=SourceType.WORKSPACE_ARTIFACT,
        freshness_class=FreshnessClass.HISTORICAL_FIXTURE
        if params.get("now")
        else FreshnessClass.UNKNOWN,
        data_as_of=params.get("now"),
        input_parameters=opts,
        input_fingerprint=data.get("input_fingerprint") if isinstance(data, dict) else None,
        result=data if isinstance(data, dict) else {},
        calculated_values=calc,
        artifact_paths=["trader/orders.json"] if opts["write"] else [],
        artifact_fingerprint=fingerprint_file(workspace_dir() / "orders.json") if opts["write"] else None,
    )
    return ToolInvokeResult(ok=True, tool_id="budget_size", evidence=ev, data=data if isinstance(data, dict) else {})


def risk_check_adapter(params: dict[str, Any]) -> ToolInvokeResult:
    opts = {
        "symbol": params.get("symbol"),
        "now": params.get("now"),
        "no_write": bool(params.get("no_write", False)),
        "orders": params.get("orders"),
        "timeout_sec": float(params.get("timeout_sec") or 60),
    }
    data = risk_check(opts)
    risk = data.get("risk") if isinstance(data, dict) else None
    calc: dict[str, Any] = {}
    all_pass = None
    if isinstance(risk, dict):
        summary = risk.get("summary") if isinstance(risk.get("summary"), dict) else {}
        all_pass = summary.get("all_pass")
        calc["all_pass"] = all_pass
        verdicts = summary.get("verdicts") if isinstance(summary.get("verdicts"), list) else []
        if verdicts and isinstance(verdicts[0], dict) and verdicts[0].get("fingerprint"):
            calc["fingerprint"] = verdicts[0]["fingerprint"]
    if "fingerprint" not in calc and isinstance(data, dict):
        for key in ("fingerprint", "orders_fingerprint"):
            if key in data:
                calc[key] = data[key]
    ev = build_evidence(
        tool_registry_id="risk_check",
        engine_skill="risk",
        engine_script="trader-risk/check.py",
        api_route="POST /api/risk/check",
        symbol=params.get("symbol"),
        market_session_date=_session_date_from_now(params.get("now")),
        source_type=SourceType.WORKSPACE_ARTIFACT,
        data_as_of=params.get("now"),
        input_parameters=opts,
        input_fingerprint=data.get("input_fingerprint") if isinstance(data, dict) else None,
        result=data if isinstance(data, dict) else {},
        calculated_values=calc,
        artifact_paths=[] if opts["no_write"] else ["trader/state/risk.json"],
    )
    return ToolInvokeResult(ok=True, tool_id="risk_check", evidence=ev, data=data if isinstance(data, dict) else {})


def _enqueue_scanner(mode: str, params: dict[str, Any]) -> ToolInvokeResult:
    tool_id = "scanner_daily" if mode == "daily" else "scanner_orb"
    opts = {k: v for k, v in params.items() if v is not None}
    timeout = float(opts.pop("timeout_sec", 120) or 120)
    wait = bool(opts.pop("wait", True))
    offline = opts.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline)
    job = enqueue_scanner(mode, opts)
    job_dict = job.as_dict()
    result: dict[str, Any] = {"job": job_dict, "job_id": job.id}
    warnings: list[str] = []
    calc: dict[str, Any] = {}
    if wait:
        finished = _wait_job(job.id, timeout_sec=timeout)
        result["job"] = finished
        if finished.get("status") != "completed":
            ev = build_evidence(
                tool_registry_id=tool_id,
                engine_skill="scanner",
                api_route=f"POST /api/scanner/{mode}",
                market_session_date=_session_date_from_now(params.get("now")),
                source_type=src,
                freshness_class=fresh,
                requested_data_mode=req,
                actual_data_mode=actual,
                data_as_of=params.get("now"),
                input_parameters=opts,
                result=result,
                errors=[f"job status {finished.get('status')}"],
                result_status="error",
                job_id=job.id,
            )
            return ToolInvokeResult(
                ok=False,
                tool_id=tool_id,
                evidence=ev,
                data=result,
                error_code="job_failed",
                error_message=str(finished.get("error") or finished.get("status")),
            )
        # Prefer scan document from job result
        jr = finished.get("result") if isinstance(finished.get("result"), dict) else {}
        scan = jr.get("scan") if isinstance(jr, dict) else None
        if isinstance(scan, dict):
            hits = scan.get("hits") if isinstance(scan.get("hits"), list) else []
            calc["hit_count"] = len(hits)
            calc["setups"] = sorted(
                {
                    s
                    for h in hits
                    if isinstance(h, dict)
                    for s in (h.get("setups") or [])
                    if isinstance(s, str)
                }
            )
            if jr.get("partial"):
                warnings.append("PARTIAL confirmation — treat unconfirmed names as incomplete")
            if jr.get("zero_matches"):
                warnings.append("zero matches")
            result["scan"] = scan
            result["promote"] = jr.get("promote")
            result["partial"] = jr.get("partial")
            result["zero_matches"] = jr.get("zero_matches")
    ev = build_evidence(
        tool_registry_id=tool_id,
        engine_skill="scanner",
        engine_script="trader-scanner/scan.py",
        api_route=f"POST /api/scanner/{mode}",
        market_session_date=_session_date_from_now(params.get("now")),
        source_type=src,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        data_as_of=(result.get("scan") or {}).get("as_of")
        if isinstance(result.get("scan"), dict)
        else params.get("now"),
        input_parameters=opts,
        result=result,
        calculated_values=calc,
        warnings=warnings,
        job_id=job.id,
        artifact_paths=["trader/watchlist.json"] if not opts.get("no_write") else [],
    )
    return ToolInvokeResult(ok=True, tool_id=tool_id, evidence=ev, data=result)


def scanner_daily(params: dict[str, Any]) -> ToolInvokeResult:
    return _enqueue_scanner("daily", params)


def scanner_orb(params: dict[str, Any]) -> ToolInvokeResult:
    return _enqueue_scanner("orb", params)


def job_get(params: dict[str, Any]) -> ToolInvokeResult:
    job_id = str(params.get("job_id") or "")
    if not job_id:
        raise AgentPermissionError("invalid_input", "job_id required", tool_id="job_get")
    job = JOB_QUEUE.get(job_id)
    data = {"job": job.as_dict()}
    ev = build_evidence(
        tool_registry_id="job_get",
        api_route="GET /api/jobs/{job_id}",
        result=data,
        job_id=job_id,
        input_parameters=params,
        source_type=SourceType.APP_DERIVED,
    )
    return ToolInvokeResult(ok=True, tool_id="job_get", evidence=ev, data=data)


def job_cancel(params: dict[str, Any]) -> ToolInvokeResult:
    job_id = str(params.get("job_id") or "")
    if not job_id:
        raise AgentPermissionError("invalid_input", "job_id required", tool_id="job_cancel")
    job = JOB_QUEUE.request_cancel(job_id)
    data = {"job": job.as_dict()}
    ev = build_evidence(
        tool_registry_id="job_cancel",
        api_route="POST /api/jobs/{job_id}/cancel",
        result=data,
        job_id=job_id,
        input_parameters=params,
        source_type=SourceType.APP_DERIVED,
    )
    return ToolInvokeResult(ok=True, tool_id="job_cancel", evidence=ev, data=data)


def timemachine_run(params: dict[str, Any]) -> ToolInvokeResult:
    from ..timemachine_api import enqueue_timemachine

    opts = {k: v for k, v in params.items() if v is not None and k not in {"wait", "timeout_sec"}}
    timeout = float(params.get("timeout_sec") or 300)
    wait = bool(params.get("wait", True))
    offline = opts.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline)
    job = enqueue_timemachine(opts)
    result: dict[str, Any] = {"job_id": job.id, "job": job.as_dict()}
    if wait:
        finished = _wait_job(job.id, timeout_sec=timeout)
        result["job"] = finished
        ok = finished.get("status") == "completed"
        ev = build_evidence(
            tool_registry_id="timemachine_run",
            engine_skill="timemachine",
            api_route="POST /api/timemachine/run",
            symbol=params.get("symbol"),
            source_type=src,
            freshness_class=fresh,
            requested_data_mode=req,
            actual_data_mode=actual,
            data_as_of=params.get("now"),
            market_session_date=_session_date_from_now(params.get("now")),
            input_parameters=opts,
            result=result,
            result_status="ok" if ok else "error",
            errors=[] if ok else [str(finished.get("error") or finished.get("status"))],
            job_id=job.id,
            warnings=["Keep mc and history separate — do not conflate"],
        )
        return ToolInvokeResult(
            ok=ok,
            tool_id="timemachine_run",
            evidence=ev,
            data=result,
            error_code=None if ok else "job_failed",
            error_message=None if ok else str(finished.get("status")),
        )
    ev = build_evidence(
        tool_registry_id="timemachine_run",
        engine_skill="timemachine",
        api_route="POST /api/timemachine/run",
        symbol=params.get("symbol"),
        source_type=src,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        input_parameters=opts,
        result=result,
        job_id=job.id,
    )
    return ToolInvokeResult(ok=True, tool_id="timemachine_run", evidence=ev, data=result)


def timemachine_latest(params: dict[str, Any]) -> ToolInvokeResult:
    from ..timemachine_api import load_latest_timemachine

    symbol = params.get("symbol")
    data = load_latest_timemachine(symbol=symbol)
    # load_latest may return envelope
    doc = data.get("timemachine") if isinstance(data, dict) and "timemachine" in data else data
    if symbol and isinstance(doc, dict):
        plan = doc.get("plan") if isinstance(doc.get("plan"), dict) else {}
        assert_symbol_match(str(symbol), plan.get("symbol") or doc.get("symbol"), ctx="timemachine_latest")
    ev = build_evidence(
        tool_registry_id="timemachine_latest",
        engine_skill="timemachine",
        api_route="GET /api/timemachine/latest",
        symbol=symbol,
        result=data if isinstance(data, dict) else {"timemachine": data},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        artifact_paths=["trader/timemachine.json"],
        warnings=["mc ≠ history"],
        input_parameters=params,
    )
    return ToolInvokeResult(
        ok=True,
        tool_id="timemachine_latest",
        evidence=ev,
        data=data if isinstance(data, dict) else {},
    )


def news_check(params: dict[str, Any]) -> ToolInvokeResult:
    from ..news_api import news_check as _news_check

    symbol = str(params.get("symbol") or "").upper()
    opts = {
        "tickers": [symbol] if symbol else None,
        "offline": params.get("offline"),
        "now": params.get("now"),
        "hours": params.get("hours"),
        "persist": bool(params.get("persist", False)),
        "dry_run": bool(params.get("dry_run", True)),
    }
    opts = {k: v for k, v in opts.items() if v is not None}
    data = _news_check(opts)
    offline = params.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline)
    ev = build_evidence(
        tool_registry_id="news_check",
        engine_skill="news",
        api_route="POST /api/news/check",
        symbol=symbol or None,
        source_type=src if offline else SourceType.YAHOO_DELAYED,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        data_as_of=params.get("now"),
        input_parameters=opts,
        result=data if isinstance(data, dict) else {},
        warnings=["News is context only — not an entry signal", "Yahoo feed ticker ≠ verified subject"],
    )
    return ToolInvokeResult(ok=True, tool_id="news_check", evidence=ev, data=data if isinstance(data, dict) else {})


def news_latest(params: dict[str, Any]) -> ToolInvokeResult:
    from ..news_api import load_latest_news

    symbol = params.get("symbol")
    data = load_latest_news(symbol=symbol) if symbol else load_latest_news()
    ev = build_evidence(
        tool_registry_id="news_latest",
        engine_skill="news",
        api_route="GET /api/news/latest",
        symbol=symbol,
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        freshness_class=FreshnessClass.STALE_ARTIFACT,
        warnings=["snapshot may be stale"],
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="news_latest", evidence=ev, data=data if isinstance(data, dict) else {})


def analyst_research(params: dict[str, Any]) -> ToolInvokeResult:
    from ..analyst_api import analyst_research as _analyst_research

    symbol = str(params.get("symbol") or "").upper()
    body = {
        "symbol": symbol,
        "offline": params.get("offline"),
        "quarters": params.get("quarters"),
        "persist": bool(params.get("persist", False)),
    }
    body = {k: v for k, v in body.items() if v is not None}
    data = _analyst_research(body)
    offline = params.get("offline")
    req, actual, src, fresh = classify_mode(offline=offline)
    ev = build_evidence(
        tool_registry_id="analyst_research",
        engine_skill="analyst",
        api_route="POST /api/analyst/research",
        symbol=symbol,
        source_type=SourceType.SEC if not offline else SourceType.FIXTURE,
        freshness_class=fresh,
        requested_data_mode=req,
        actual_data_mode=actual,
        input_parameters=body,
        result=data if isinstance(data, dict) else {},
        warnings=["Fundamentals never override entry math", "No ratings/fair value from engine"],
    )
    return ToolInvokeResult(ok=True, tool_id="analyst_research", evidence=ev, data=data if isinstance(data, dict) else {})


def analyst_latest(params: dict[str, Any]) -> ToolInvokeResult:
    from ..analyst_api import load_latest_analyst

    symbol = params.get("symbol")
    data = load_latest_analyst(symbol=symbol) if symbol else load_latest_analyst()
    ev = build_evidence(
        tool_registry_id="analyst_latest",
        engine_skill="analyst",
        api_route="GET /api/analyst/latest",
        symbol=symbol,
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="analyst_latest", evidence=ev, data=data if isinstance(data, dict) else {})


def congress_research(params: dict[str, Any]) -> ToolInvokeResult:
    from ..congress_api import congress_research as _congress_research

    body = {k: v for k, v in params.items() if v is not None}
    data = _congress_research(body)
    ev = build_evidence(
        tool_registry_id="congress_research",
        engine_skill="pelosi",
        api_route="POST /api/congress/research",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.FIXTURE if params.get("offline") else SourceType.APP_DERIVED,
        input_parameters=body,
        warnings=["Disclosures are not trade signals", "Amounts are ranges"],
    )
    return ToolInvokeResult(ok=True, tool_id="congress_research", evidence=ev, data=data if isinstance(data, dict) else {})


def congress_latest(params: dict[str, Any]) -> ToolInvokeResult:
    from ..congress_api import load_latest_congress

    data = load_latest_congress()
    ev = build_evidence(
        tool_registry_id="congress_latest",
        engine_skill="pelosi",
        api_route="GET /api/congress/latest",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        input_parameters=params,
        warnings=["Disclosures are not trade signals"],
    )
    return ToolInvokeResult(ok=True, tool_id="congress_latest", evidence=ev, data=data if isinstance(data, dict) else {})


def alerts_list(params: dict[str, Any]) -> ToolInvokeResult:
    from ..alerts_api import load_alerts

    data = load_alerts()
    ev = build_evidence(
        tool_registry_id="alerts_list",
        engine_skill="alerts",
        api_route="GET /api/alerts",
        result=data if isinstance(data, dict) else {"alerts": data},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="alerts_list", evidence=ev, data=data if isinstance(data, dict) else {})


def alerts_clock(params: dict[str, Any]) -> ToolInvokeResult:
    from ..alerts_api import alerts_clock as _clock

    data = _clock({"now": params.get("now")} if params.get("now") else {})
    ev = build_evidence(
        tool_registry_id="alerts_clock",
        engine_skill="alerts",
        api_route="GET /api/alerts/clock",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.APP_DERIVED,
        data_as_of=params.get("now"),
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="alerts_clock", evidence=ev, data=data if isinstance(data, dict) else {})


def tickets_preview(params: dict[str, Any]) -> ToolInvokeResult:
    from ..tickets_api import tickets_show as _show

    body = {k: v for k, v in params.items() if v is not None}
    body.setdefault("persist", False)
    data = _show(body)
    ev = build_evidence(
        tool_registry_id="tickets_preview",
        engine_skill="broker",
        api_route="POST /api/tickets/preview",
        symbol=params.get("symbol"),
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        input_parameters=body,
        warnings=["Preview only — approve/submit prohibited for agent"],
        data_as_of=params.get("now"),
    )
    return ToolInvokeResult(ok=True, tool_id="tickets_preview", evidence=ev, data=data if isinstance(data, dict) else {})


def tickets_show(params: dict[str, Any]) -> ToolInvokeResult:
    from ..tickets_api import tickets_show as _show

    body = {
        "symbol": params.get("symbol"),
        "now": params.get("now"),
        "persist": False,
    }
    body = {k: v for k, v in body.items() if v is not None}
    data = _show(body)
    ev = build_evidence(
        tool_registry_id="tickets_show",
        engine_skill="broker",
        api_route="GET /api/tickets",
        symbol=params.get("symbol"),
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.WORKSPACE_ARTIFACT,
        input_parameters=params,
        warnings=["Read-only ticket state"],
    )
    return ToolInvokeResult(ok=True, tool_id="tickets_show", evidence=ev, data=data if isinstance(data, dict) else {})


def broker_status(params: dict[str, Any]) -> ToolInvokeResult:
    from ..broker.service import broker_status as _status

    data = _status()
    ev = build_evidence(
        tool_registry_id="broker_status",
        api_route="GET /api/broker/status",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.APP_DERIVED,
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="broker_status", evidence=ev, data=data if isinstance(data, dict) else {})


def broker_mock_journal_get(params: dict[str, Any]) -> ToolInvokeResult:
    from ..broker.mock_ledger import load_ledger

    hist = bool(params.get("historical_simulation", False))
    data = load_ledger(historical=hist)
    # load_ledger may return path-oriented structure — normalize
    payload = data if isinstance(data, dict) else {"ledger": data}
    ev = build_evidence(
        tool_registry_id="broker_mock_journal_get",
        api_route="GET /api/broker/mock/journal",
        result=payload,
        source_type=SourceType.MOCK_LEDGER,
        freshness_class=FreshnessClass.HISTORICAL_FIXTURE if hist else FreshnessClass.UNKNOWN,
        input_parameters=params,
        warnings=[
            "SIMULATED fills only",
            "historical_simulation=" + str(hist),
            "Do not mix hist/live ledgers",
        ],
    )
    return ToolInvokeResult(ok=True, tool_id="broker_mock_journal_get", evidence=ev, data=payload)


def broker_mock_account_get(params: dict[str, Any]) -> ToolInvokeResult:
    from ..broker.mock_execution import mock_account

    hist = bool(params.get("historical_simulation", False))
    data = mock_account({"historical_simulation": hist})
    ev = build_evidence(
        tool_registry_id="broker_mock_account_get",
        api_route="GET /api/broker/mock/account",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.MOCK_LEDGER,
        input_parameters=params,
        warnings=["Ledger-scoped cash — hist vs live isolated"],
    )
    return ToolInvokeResult(ok=True, tool_id="broker_mock_account_get", evidence=ev, data=data if isinstance(data, dict) else {})


def history_runs(params: dict[str, Any]) -> ToolInvokeResult:
    limit = int(params.get("limit") or 20)
    data = list_runs(limit=limit)
    ev = build_evidence(
        tool_registry_id="history_runs",
        api_route="GET /api/history/runs",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.APP_DERIVED,
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="history_runs", evidence=ev, data=data if isinstance(data, dict) else {})


def history_scans(params: dict[str, Any]) -> ToolInvokeResult:
    limit = int(params.get("limit") or 20)
    data = list_scan_history(limit=limit)
    ev = build_evidence(
        tool_registry_id="history_scans",
        engine_skill="scanner",
        api_route="GET /api/history/scans",
        result=data if isinstance(data, dict) else {},
        source_type=SourceType.APP_DERIVED,
        input_parameters=params,
    )
    return ToolInvokeResult(ok=True, tool_id="history_scans", evidence=ev, data=data if isinstance(data, dict) else {})


def tools_list(params: dict[str, Any]) -> ToolInvokeResult:
    data = {"tools": sorted(TOOL_SCRIPTS.keys())}
    ev = build_evidence(
        tool_registry_id="tools_list",
        api_route="GET /api/tools",
        result=data,
        source_type=SourceType.APP_DERIVED,
    )
    return ToolInvokeResult(ok=True, tool_id="tools_list", evidence=ev, data=data)


ADAPTERS: dict[str, Callable[[dict[str, Any]], ToolInvokeResult]] = {
    "health_get": health_get,
    "workspace_get": workspace_get,
    "universe_get": universe_get,
    "watchlist_get": watchlist_get,
    "plan_get": plan_get,
    "charts_get": charts_get,
    "entry_check": entry_check_adapter,
    "exit_plan": exit_plan_adapter,
    "budget_size": budget_size_adapter,
    "risk_check": risk_check_adapter,
    "scanner_daily": scanner_daily,
    "scanner_orb": scanner_orb,
    "job_get": job_get,
    "job_cancel": job_cancel,
    "timemachine_run": timemachine_run,
    "timemachine_latest": timemachine_latest,
    "news_check": news_check,
    "news_latest": news_latest,
    "analyst_research": analyst_research,
    "analyst_latest": analyst_latest,
    "congress_research": congress_research,
    "congress_latest": congress_latest,
    "alerts_list": alerts_list,
    "alerts_clock": alerts_clock,
    "tickets_preview": tickets_preview,
    "tickets_show": tickets_show,
    "broker_status": broker_status,
    "broker_mock_journal_get": broker_mock_journal_get,
    "broker_mock_account_get": broker_mock_account_get,
    "history_runs": history_runs,
    "history_scans": history_scans,
    "tools_list": tools_list,
}
