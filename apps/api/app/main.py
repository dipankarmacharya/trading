"""TraderOS API — Phase 1 Step 5: security hardening + verification.

No broker HTTP. No frontend GUI. Paper mode only. Localhost by default.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from .db.connection import get_db
from .db.repository import set_meta
from .errors import ToolAPIError
from .history import get_run, get_scan_history, list_runs, list_scan_history
from .jobs import JOB_QUEUE, JobConflictError, JobNotFoundError
from .lock import WorkspaceLock
from .paths import TOOL_SCRIPTS, engine_dir, list_skills, read_engine_sha, repo_root
from .agent.routes import router as agent_router
from .scanner import ScannerAPIError, enqueue_scanner, load_universe, load_watchlist
from .schemas import (
    AlertsAddRequest,
    AlertsCheckRequest,
    AlertsClockRequest,
    AlertsQuoteRequest,
    AlertsResetRequest,
    AnalystResearchRequest,
    CongressFetchRequest,
    CongressImportTextRequest,
    CongressNewRequest,
    CongressParseRequest,
    CongressResearchRequest,
    BrokerPreviewRequest,
    MockBrokerCancelRequest,
    MockBrokerFillRequest,
    MockBrokerPreviewRequest,
    MockBrokerSubmitRequest,
    TicketsApproveRequest,
    TicketsDeclineRequest,
    TicketsFillRequest,
    TicketsFlattenRequest,
    TicketsHistoricalApproveRequest,
    TicketsHistoricalPrepareRequest,
    TicketsHistoricalShowRequest,
    TicketsLogRequest,
    TicketsResultRequest,
    TicketsShowRequest,
    BudgetSizeRequest,
    DailyScanRequest,
    EntryCheckRequest,
    ExitPlanRequest,
    NewsCheckRequest,
    OrbScanRequest,
    RiskCheckRequest,
    TimeMachineRunRequest,
    UniverseScanRequest,
    request_to_options,
)
from .security import assert_paper_only, sanitize_public_payload
from .settings import get_settings
from .tool_runner import ToolRunner, ToolRunnerError
from .charts import get_chart
from .alerts_api import (
    alerts_add,
    alerts_check,
    alerts_clock,
    alerts_quote,
    alerts_reset,
    load_alerts,
    load_alerts_history,
    load_latest_check,
)
from .congress_api import (
    congress_fetch,
    congress_new,
    congress_parse,
    congress_research,
    import_ptr_text,
    load_congress_history,
    load_latest_congress,
)
from .tickets_api import (
    tickets_approve,
    tickets_decline,
    tickets_fill,
    tickets_flatten,
    tickets_historical_approve,
    tickets_historical_prepare,
    tickets_historical_show,
    tickets_history,
    tickets_log,
    tickets_result,
    tickets_show,
)
from .broker.service import (
    broker_account,
    broker_app_orders,
    broker_cancel_disabled,
    broker_order,
    broker_orders,
    broker_positions,
    broker_preview,
    broker_status,
    broker_submit_disabled,
)
from .broker.mock_execution import (
    mock_account,
    mock_cancel,
    mock_list,
    mock_preview,
    mock_simulate_fill,
    mock_submit,
)
from .analyst_api import analyst_research, load_latest_analyst
from .local_env import load_local_env, sec_user_agent_configured, sec_user_agent_source
from .news_api import load_latest_news, news_check
from .timemachine_api import enqueue_timemachine, load_latest_timemachine
from .trade import budget_size, entry_check, exit_plan, get_plan, risk_check
from .workspace import ensure_workspace

# Prefer gitignored .env SEC_USER_AGENT before any tool subprocess inherits os.environ.
load_local_env()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    root = repo_root()
    load_local_env()
    settings = get_settings()
    ensure_workspace(root, force_paper=True, create_config=True)
    assert_paper_only(root)
    db = get_db(root)
    interrupted = JOB_QUEUE.bind(root, reconcile=True)
    set_meta(
        db,
        "boot",
        {
            "phase1_step": 5,
            "paper": True,
            "paper_only": settings.paper_only,
            "allow_broker_http": settings.allow_broker_http,
            "interrupted_jobs": interrupted,
            "note": "interrupted jobs are never auto-replayed",
        },
    )
    yield
    # Cancel active work; leftovers become interrupted on next boot
    JOB_QUEUE.shutdown(wait_sec=1.0)
    JOB_QUEUE.clear()


_settings = get_settings()

app = FastAPI(
    title="TraderOS AI",
    description=(
        "Paper-first trading research API wrapping day-trader-skill. "
        "Development server is localhost-only by default and is NOT ready "
        "for public internet exposure without authentication and deployment security."
    ),
    version="0.1.0-step5",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(_settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Accept",
        # Phase 7.4M — ops arm secret for assisted composition (value never logged)
        "X-TraderOS-Assisted-Arm-Secret",
    ],
)

# Phase 6.1 — deterministic agent registry + playbooks (no LLM / no chat UI)
app.include_router(agent_router)


def _http_tool_error(exc: ToolAPIError | ScannerAPIError, what: str) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={
            "error": exc.as_dict(),
            "what": what,
            "why": exc.message,
            "unconfirmed": [],
        },
    )


def _http_scanner_error(exc: ScannerAPIError) -> HTTPException:
    return _http_tool_error(exc, "scanner request rejected or failed validation")


@app.get("/")
def root() -> dict[str, str]:
    return {
        "name": "TraderOS AI",
        "docs": "/docs",
        "health": "/api/health",
        "phase1_step": "5",
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    root = repo_root()
    settings = get_settings()
    skills = list_skills(root)
    ws = ensure_workspace(root, force_paper=True, create_config=True)
    lock = WorkspaceLock(root).status()
    eng = engine_dir(root)
    active = JOB_QUEUE.active_scanner_job()
    db = get_db(root)
    db_ok = db.path.is_file()
    paper_ok = (
        ws.paper is True
        and settings.paper_only
        and not settings.allow_broker_submit
    )
    ok = eng.is_dir() and len(skills) == 11 and ws.config_exists and paper_ok and db_ok
    return {
        "ok": ok,
        "service": "traderos-api",
        "phase": 5.4,
        "phase1_step": 5,
        "paper_default": True,
        "engine_path": str(eng),
        "engine_present": eng.is_dir(),
        "engine_sha": read_engine_sha(root),
        "skills_found": skills,
        "skills_expected": 11,
        "tools_registered": sorted(TOOL_SCRIPTS),
        "workspace": ws.as_dict(),
        "database": {
            "path": str(db.path),
            "exists": db_ok,
            "wal": True,
        },
        "lock": {
            "path": lock.path,
            "held_by_this_process": lock.held,
            "owner_pid": lock.owner_pid,
        },
        "security": {
            "paper_only": settings.paper_only,
            "allow_broker_http": settings.allow_broker_http,
            "allow_broker_submit": settings.allow_broker_submit,
            "broker_provider": settings.broker_provider,
            "broker_routes": True,
            "broker_submit_routes": False,
            "mock_execution_routes": True,
            "public_ready": settings.public_ready,
            "bind_host_default": settings.host,
            "cors_origins": list(settings.cors_origins),
            "notes": settings.security_notes,
            # Boolean / source label only — never the contact string.
            "sec_user_agent_configured": sec_user_agent_configured(),
            "sec_user_agent_source": sec_user_agent_source(),
        },
        "active_scanner_job_id": active.id if active else None,
        "note": (
            "Phase 1 Step 5 complete for core trade pipeline. "
            "Localhost/paper-only. No broker HTTP. Not public-internet ready."
        ),
    }


@app.get("/api/workspace")
def workspace_status() -> dict[str, Any]:
    return ensure_workspace(force_paper=True, create_config=False).as_dict()


@app.post("/api/workspace/init")
def workspace_init() -> dict[str, Any]:
    status = ensure_workspace(force_paper=True, create_config=True)
    return {
        "what": "workspace initialized or verified",
        "why": "ToolRunner requires trader/config.json with paper trading default",
        "data_used": "engine/day-trader-skill/trader-budget/config.example.json",
        "unconfirmed": [
            "SEC user-agent may still be a placeholder",
            "no live market data was fetched during init",
        ],
        "workspace": status.as_dict(),
    }


@app.get("/api/tools")
def tools_list() -> dict[str, Any]:
    runner = ToolRunner()
    return {
        "tools": runner.known_tools(),
        "scripts": {
            name: {
                "skill": skill,
                "script": script,
                "path": str(runner.resolve(name)),
            }
            for name, (skill, script) in TOOL_SCRIPTS.items()
        },
        "note": "Invoke only through ToolRunner with argv from TOOL_CONTRACTS.md",
    }


@app.post("/api/tools/smoke")
def tools_smoke() -> dict[str, Any]:
    runner = ToolRunner()
    try:
        result = runner.run(
            "alerts",
            ["clock", "--json", "--now", "2026-10-19 10:15"],
            timeout_sec=30.0,
            acquire_lock=False,
            parse_json=True,
        )
    except ToolRunnerError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    payload = {
        "what": "ran trader-alerts clock via ToolRunner",
        "why": "verify engine invocation, cwd, JSON capture, without network",
        "data_used": {
            "tool": "alerts",
            "argv": ["clock", "--json", "--now", "2026-10-19 10:15"],
            "cwd": result.cwd,
            "run_id": result.run_id,
        },
        "unconfirmed": result.unconfirmed,
        "result": result.as_dict(),
    }
    return sanitize_public_payload(payload)


# --- Phase 1 Step 2: scanner + jobs -------------------------------------------------

@app.post("/api/scanner/universe")
def scanner_universe(body: Optional[UniverseScanRequest] = None) -> dict[str, Any]:
    body = body or UniverseScanRequest()
    try:
        job = enqueue_scanner("universe", request_to_options(body))
    except ScannerAPIError as exc:
        raise _http_scanner_error(exc) from exc
    return {
        "what": "queued scanner universe job",
        "why": "full-universe Nasdaq download can take time; run asynchronously",
        "data_used": job.request,
        "unconfirmed": ["live Nasdaq fetch may lag or rate-limit unless offline"],
        "job_id": job.id,
        "status": job.status,
        "job": job.as_dict(),
    }


@app.post("/api/scanner/daily")
def scanner_daily(body: Optional[DailyScanRequest] = None) -> dict[str, Any]:
    body = body or DailyScanRequest()
    try:
        job = enqueue_scanner("daily", request_to_options(body))
    except ScannerAPIError as exc:
        raise _http_scanner_error(exc) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    return {
        "what": "queued scanner daily job",
        "why": "daily spark scans can be long; overlapping scanner jobs are refused",
        "data_used": job.request,
        "unconfirmed": ["Yahoo spark is unofficial and can lag unless --offline"],
        "job_id": job.id,
        "status": job.status,
        "job": job.as_dict(),
    }


@app.post("/api/scanner/orb")
def scanner_orb(body: Optional[OrbScanRequest] = None) -> dict[str, Any]:
    body = body or OrbScanRequest()
    try:
        job = enqueue_scanner("orb", request_to_options(body))
    except ScannerAPIError as exc:
        raise _http_scanner_error(exc) from exc
    return {
        "what": "queued scanner orb job",
        "why": "ORB confirmation can fetch many v8 charts; runs as a background job",
        "data_used": job.request,
        "unconfirmed": [
            "stage-2 may be PARTIAL when max-confirm caps candidates",
            "Yahoo 5m history is short unless offline fixtures are used",
        ],
        "job_id": job.id,
        "status": job.status,
        "job": job.as_dict(),
    }


@app.get("/api/watchlist")
def get_watchlist() -> dict[str, Any]:
    try:
        data = load_watchlist()
    except ScannerAPIError as exc:
        raise _http_scanner_error(exc) from exc
    hits = data.get("hits") if isinstance(data.get("hits"), list) else []
    return {
        "what": "loaded trader/watchlist.json",
        "why": "scanner daily/orb promote successful scan documents into the workspace",
        "data_used": {
            "path": "trader/watchlist.json",
            "mode": data.get("mode"),
            "as_of": data.get("as_of"),
            "universe": data.get("universe"),
            "scanned": data.get("scanned"),
            "failed": data.get("failed"),
            "unconfirmed": data.get("unconfirmed"),
            "hit_count": len(hits),
        },
        "unconfirmed": [
            data.get("note") or "A scan is a list of charts that match a rule, not a buy list.",
            "watchlist may be stale — re-run scanner before acting",
        ],
        "watchlist": data,
    }


@app.get("/api/universe")
def get_universe() -> dict[str, Any]:
    """Symbol list for UI pickers — from trader/universe.txt (+ recent watchlist hits)."""
    try:
        data = load_universe()
    except ScannerAPIError as exc:
        raise _http_scanner_error(exc) from exc
    unconfirmed: list[str] = [
        "Symbols come from the original scanner universe file, not TradingView.",
    ]
    if not data.get("exists") or int(data.get("count") or 0) == 0:
        unconfirmed.append("Universe empty — run Refresh stock universe on /scanner (or offline fixture).")
    return {
        "what": "loaded trader/universe.txt for symbol pickers",
        "why": "UI dropdowns should list project universe tickers instead of free-typed guesses",
        "data_used": {
            "path": data.get("path"),
            "favorites_path": data.get("favorites_path"),
            "exists": data.get("exists"),
            "count": data.get("count"),
            "favorites_count": len(data.get("favorites") or []),
            "recent_count": len(data.get("recent") or []),
        },
        "unconfirmed": unconfirmed,
        "universe": data,
    }


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    try:
        job = JOB_QUEUE.get(job_id)
    except JobNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "job_not_found",
                    "message": f"no job with id {job_id}",
                    "details": {},
                }
            },
        ) from exc
    return {
        "what": "job status snapshot",
        "why": "background ToolRunner work reports completion only after process exit; jobs survive restarts as interrupted when cut off",
        "data_used": {"job_id": job_id},
        "unconfirmed": job.warnings,
        "job": job.as_dict(),
    }


@app.get("/api/jobs")
def list_jobs(kind_prefix: Optional[str] = None) -> dict[str, Any]:
    jobs = JOB_QUEUE.list_jobs(kind_prefix=kind_prefix)
    return {
        "what": "listed jobs",
        "why": "operator visibility into scanner queue (SQLite-backed)",
        "data_used": {"kind_prefix": kind_prefix, "count": len(jobs)},
        "unconfirmed": [],
        "jobs": [j.as_dict() for j in jobs],
    }


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    try:
        job = JOB_QUEUE.request_cancel(job_id)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"error": {"code": "job_not_found", "message": str(exc)}}) from exc
    return {
        "what": "cancel requested",
        "why": "sends SIGTERM to the scanner process group when running",
        "data_used": {"job_id": job_id},
        "unconfirmed": [
            "cancellation is best-effort; status becomes cancelled only after process exit",
        ],
        "job": job.as_dict(),
    }


# --- Phase 1 Step 3: entry / exit / budget / risk ---------------------------------

@app.post("/api/entry/check")
def api_entry_check(body: EntryCheckRequest) -> dict[str, Any]:
    try:
        return entry_check(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "entry check rejected or failed") from exc


@app.post("/api/exit/plan")
def api_exit_plan(body: Optional[ExitPlanRequest] = None) -> dict[str, Any]:
    body = body or ExitPlanRequest()
    try:
        return exit_plan(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "exit plan rejected or failed") from exc


@app.get("/api/plan")
def api_get_plan(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return get_plan(expect_symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "plan read rejected or failed") from exc


@app.post("/api/budget/size")
def api_budget_size(body: Optional[BudgetSizeRequest] = None) -> dict[str, Any]:
    body = body or BudgetSizeRequest()
    try:
        return budget_size(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "budget sizing rejected or failed") from exc


@app.post("/api/risk/check")
def api_risk_check(body: Optional[RiskCheckRequest] = None) -> dict[str, Any]:
    body = body or RiskCheckRequest()
    try:
        return risk_check(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "risk check rejected or failed") from exc


# --- Phase 3.1: read-only charts --------------------------------------------------

@app.get("/api/charts/{symbol}")
def api_chart(
    symbol: str,
    interval: str = Query(default="5m"),
    range: Optional[str] = Query(default=None, alias="range"),
    offline: Optional[str] = Query(default=None),
    include_incomplete: bool = Query(default=False),
    include_overlays: bool = Query(default=True),
) -> dict[str, Any]:
    try:
        return get_chart(
            symbol,
            interval=interval,
            range_=range,
            offline=offline,
            include_incomplete=include_incomplete,
            include_workspace_overlays=include_overlays,
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "chart request rejected or failed") from exc


# --- Phase 3.2: Time Machine ------------------------------------------------------

@app.post("/api/timemachine/run")
def api_timemachine_run(body: Optional[TimeMachineRunRequest] = None) -> dict[str, Any]:
    body = body or TimeMachineRunRequest()
    try:
        job = enqueue_timemachine(request_to_options(body))
    except JobConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "job_conflict",
                    "message": str(exc),
                    "details": {"active_job_id": exc.active_job_id},
                },
                "what": "timemachine already running",
                "why": "only one Time Machine job at a time (CPU-heavy, shared workspace write)",
            },
        ) from exc
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "timemachine run rejected or failed validation") from exc
    return {
        "what": "queued Time Machine job",
        "why": "default 10k replays are CPU-heavy; run asynchronously with workspace lock on --write",
        "data_used": job.request,
        "unconfirmed": [
            "Monte Carlo paths are simulated from the stock's own bars, not independent historical trades",
            "Yahoo 5m data may lag unless offline fixture is used",
        ],
        "job_id": job.id,
        "status": job.status,
        "job": job.as_dict(),
    }


@app.get("/api/timemachine/latest")
def api_timemachine_latest(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_latest_timemachine(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "timemachine latest read rejected or failed") from exc


# --- Phase 4.1: News & catalysts --------------------------------------------------

@app.post("/api/news/check")
def api_news_check(body: Optional[NewsCheckRequest] = None) -> dict[str, Any]:
    body = body or NewsCheckRequest()
    try:
        return news_check(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "news check rejected or failed") from exc


@app.post("/api/news/research")
def api_news_research(body: Optional[NewsCheckRequest] = None) -> dict[str, Any]:
    """Alias for /api/news/check — same original news.py wrap."""
    return api_news_check(body)


@app.get("/api/news/latest")
def api_news_latest(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_latest_news(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "news latest read rejected or failed") from exc


# --- Phase 4.2: Company Analyst ---------------------------------------------------

@app.post("/api/analyst/research")
def api_analyst_research(body: AnalystResearchRequest) -> dict[str, Any]:
    try:
        return analyst_research(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "analyst research rejected or failed") from exc


@app.get("/api/analyst/latest")
def api_analyst_latest(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_latest_analyst(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "analyst latest read rejected or failed") from exc


@app.get("/api/analyst/{symbol}")
def api_analyst_symbol(symbol: str) -> dict[str, Any]:
    """Convenience: research one symbol (same as POST /api/analyst/research)."""
    try:
        return analyst_research({"symbol": symbol, "persist": True})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "analyst research rejected or failed") from exc


# --- Phase 4.3: Alerts (manual check only — no continuous monitor) ----------------

@app.get("/api/alerts")
def api_alerts_list(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_alerts(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts list rejected or failed") from exc


@app.post("/api/alerts")
def api_alerts_add(body: AlertsAddRequest) -> dict[str, Any]:
    try:
        return alerts_add(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts add rejected or failed") from exc


@app.post("/api/alerts/from-plan")
def api_alerts_from_plan(body: Optional[AlertsAddRequest] = None) -> dict[str, Any]:
    opts = request_to_options(body) if body else {}
    opts["from_plan"] = True
    try:
        return alerts_add(opts)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts from-plan rejected or failed") from exc


@app.post("/api/alerts/check")
def api_alerts_check(body: Optional[AlertsCheckRequest] = None) -> dict[str, Any]:
    try:
        return alerts_check(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts check rejected or failed") from exc


@app.post("/api/alerts/reset")
def api_alerts_reset(body: AlertsResetRequest) -> dict[str, Any]:
    try:
        return alerts_reset(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts reset rejected or failed") from exc


@app.get("/api/alerts/history")
def api_alerts_history(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_alerts_history(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts history rejected or failed") from exc


@app.get("/api/alerts/check/latest")
def api_alerts_check_latest(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_latest_check(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts check latest rejected or failed") from exc


@app.get("/api/alerts/clock")
def api_alerts_clock_get(now: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return alerts_clock({"now": now} if now else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts clock rejected or failed") from exc


@app.post("/api/alerts/clock")
def api_alerts_clock_post(body: Optional[AlertsClockRequest] = None) -> dict[str, Any]:
    try:
        return alerts_clock(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts clock rejected or failed") from exc


@app.post("/api/alerts/quote")
def api_alerts_quote(body: AlertsQuoteRequest) -> dict[str, Any]:
    try:
        return alerts_quote(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "alerts quote rejected or failed") from exc


# --- Phase 4.4: Congressional Disclosures (House Clerk PTRs) ----------------------

@app.post("/api/congress/research")
def api_congress_research(body: CongressResearchRequest) -> dict[str, Any]:
    try:
        return congress_research(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress research rejected or failed") from exc


@app.post("/api/congress/new")
def api_congress_new(body: Optional[CongressNewRequest] = None) -> dict[str, Any]:
    try:
        return congress_new(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress new rejected or failed") from exc


@app.post("/api/congress/parse")
def api_congress_parse(body: CongressParseRequest) -> dict[str, Any]:
    try:
        return congress_parse(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress parse rejected or failed") from exc


@app.post("/api/congress/fetch")
def api_congress_fetch(body: CongressFetchRequest) -> dict[str, Any]:
    try:
        return congress_fetch(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress fetch rejected or failed") from exc


@app.post("/api/congress/import-text")
def api_congress_import_text(body: CongressImportTextRequest) -> dict[str, Any]:
    try:
        return import_ptr_text(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress import-text rejected or failed") from exc


@app.get("/api/congress/latest")
def api_congress_latest(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_latest_congress(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress latest rejected or failed") from exc


@app.get("/api/congress/history")
def api_congress_history(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return load_congress_history(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "congress history rejected or failed") from exc


# --- Phase 5.1: Paper tickets (ticket.py — no broker HTTP) ------------------------

@app.get("/api/tickets")
def api_tickets_get(
    symbol: Optional[str] = Query(default=None),
    index: Optional[int] = Query(default=None, ge=1, le=100),
    now: Optional[str] = Query(default=None),
    today: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    try:
        return tickets_show(
            {
                "symbol": symbol,
                "index": index,
                "now": now,
                "today": today,
                "persist": True,
            }
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets show rejected or failed") from exc


@app.post("/api/tickets/preview")
def api_tickets_preview(body: Optional[TicketsShowRequest] = None) -> dict[str, Any]:
    try:
        opts = request_to_options(body) if body else {}
        opts["persist"] = opts.get("persist", True)
        return tickets_show(opts)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets preview rejected or failed") from exc


@app.post("/api/tickets/approve")
def api_tickets_approve(body: TicketsApproveRequest) -> dict[str, Any]:
    try:
        return tickets_approve(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets approve rejected or failed") from exc


@app.post("/api/tickets/historical/prepare")
def api_tickets_historical_prepare(
    body: Optional[TicketsHistoricalPrepareRequest] = None,
) -> dict[str, Any]:
    """Isolated HISTORICAL SIMULATION risk+ticket prepare — never touches production ledgers."""
    try:
        return tickets_historical_prepare(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "historical tickets prepare rejected or failed") from exc


@app.post("/api/tickets/historical/show")
def api_tickets_historical_show(
    body: Optional[TicketsHistoricalShowRequest] = None,
) -> dict[str, Any]:
    try:
        return tickets_historical_show(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "historical tickets show rejected or failed") from exc


@app.post("/api/tickets/historical/approve")
def api_tickets_historical_approve(body: TicketsHistoricalApproveRequest) -> dict[str, Any]:
    """Explicit typed yes into trader/state/historical_simulation/broker.json only."""
    try:
        return tickets_historical_approve(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "historical tickets approve rejected or failed") from exc


@app.post("/api/tickets/decline")
def api_tickets_decline(body: TicketsDeclineRequest) -> dict[str, Any]:
    try:
        return tickets_decline(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets decline rejected or failed") from exc


@app.post("/api/tickets/cancel")
def api_tickets_cancel(body: TicketsDeclineRequest) -> dict[str, Any]:
    """Alias of decline — ticket.py has no live cancel_order command."""
    try:
        return tickets_decline(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets cancel/decline rejected or failed") from exc


@app.post("/api/tickets/flatten")
def api_tickets_flatten(body: TicketsFlattenRequest) -> dict[str, Any]:
    try:
        return tickets_flatten(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets flatten rejected or failed") from exc


@app.post("/api/tickets/result")
def api_tickets_result(body: TicketsResultRequest) -> dict[str, Any]:
    try:
        return tickets_result(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets result rejected or failed") from exc


@app.post("/api/tickets/fill")
def api_tickets_fill(body: TicketsFillRequest) -> dict[str, Any]:
    try:
        return tickets_fill(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets fill rejected or failed") from exc


@app.get("/api/tickets/log")
def api_tickets_log_get(
    all: bool = Query(default=False),
    now: Optional[str] = Query(default=None),
    today: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    try:
        return tickets_log({"all": all, "now": now, "today": today})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets log rejected or failed") from exc


@app.post("/api/tickets/log")
def api_tickets_log_post(body: Optional[TicketsLogRequest] = None) -> dict[str, Any]:
    try:
        return tickets_log(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets log rejected or failed") from exc


@app.get("/api/tickets/history")
def api_tickets_history(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return tickets_history(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "tickets history rejected or failed") from exc


# --- Phase 5.2: Paper BrokerAdapter (reads + preview; submit disabled) ------------

@app.get("/api/broker/status")
def api_broker_status() -> dict[str, Any]:
    try:
        return broker_status()
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker status rejected or failed") from exc


@app.get("/api/broker/account")
def api_broker_account() -> dict[str, Any]:
    try:
        return broker_account()
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker account rejected or failed") from exc


@app.get("/api/broker/orders")
def api_broker_orders(
    status: str = Query(default="open"),
    limit: int = Query(default=50, ge=1, le=500),
    symbol: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    try:
        return broker_orders(status=status, limit=limit, symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker orders rejected or failed") from exc


@app.get("/api/broker/orders/{order_id}")
def api_broker_order(order_id: str) -> dict[str, Any]:
    try:
        return broker_order(order_id)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker order rejected or failed") from exc


@app.get("/api/broker/positions")
def api_broker_positions(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return broker_positions(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker positions rejected or failed") from exc


@app.get("/api/broker/app-orders")
def api_broker_app_orders(symbol: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        return broker_app_orders(symbol=symbol)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker app-orders rejected or failed") from exc


@app.post("/api/broker/preview")
def api_broker_preview(body: Optional[BrokerPreviewRequest] = None) -> dict[str, Any]:
    try:
        return broker_preview(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker preview rejected or failed") from exc


@app.post("/api/broker/submit")
def api_broker_submit() -> dict[str, Any]:
    """Real/generic provider submit — always disabled. Use /api/broker/mock/submit."""
    try:
        return broker_submit_disabled()
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker submit disabled") from exc


@app.post("/api/broker/cancel")
def api_broker_cancel() -> dict[str, Any]:
    """Real/generic provider cancel — always disabled. Use /api/broker/mock/.../cancel."""
    try:
        return broker_cancel_disabled()
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "broker cancel disabled") from exc


# --- Phase 5.3: Mock SIMULATED execution (mock provider only) ---------------------

@app.get("/api/broker/mock/account")
def api_broker_mock_account(
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    """SIMULATED account from live or historical mock ledger (Phase 5.3.1)."""
    try:
        return mock_account({"historical_simulation": historical_simulation})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock broker account rejected or failed") from exc


@app.post("/api/broker/mock/preview")
def api_broker_mock_preview(body: Optional[MockBrokerPreviewRequest] = None) -> dict[str, Any]:
    try:
        return mock_preview(request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock preview rejected or failed") from exc


@app.post("/api/broker/mock/submit")
def api_broker_mock_submit(body: MockBrokerSubmitRequest) -> dict[str, Any]:
    try:
        return mock_submit(request_to_options(body))
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock submit rejected or failed") from exc


@app.post("/api/broker/mock/orders/{order_id}/cancel")
def api_broker_mock_cancel(order_id: str, body: Optional[MockBrokerCancelRequest] = None) -> dict[str, Any]:
    try:
        return mock_cancel(order_id, request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock cancel rejected or failed") from exc


@app.post("/api/broker/mock/orders/{order_id}/simulate-fill")
def api_broker_mock_fill(order_id: str, body: Optional[MockBrokerFillRequest] = None) -> dict[str, Any]:
    try:
        return mock_simulate_fill(order_id, request_to_options(body) if body else {})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock simulate-fill rejected or failed") from exc


@app.get("/api/broker/mock/orders")
def api_broker_mock_orders(
    status: str = Query(default="all"),
    limit: int = Query(default=50, ge=1, le=500),
    symbol: Optional[str] = Query(default=None),
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        return mock_list(
            "orders",
            {
                "status": status,
                "limit": limit,
                "symbol": symbol,
                "historical_simulation": historical_simulation,
            },
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock orders rejected or failed") from exc


@app.get("/api/broker/mock/orders/{order_id}")
def api_broker_mock_order(
    order_id: str,
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        from .broker.mock_execution import get_mock_broker
        from .paths import repo_root as _rr
        from .security import assert_paper_only as _apo

        root = _rr()
        _apo(root)
        broker = get_mock_broker(root=root, historical=historical_simulation)
        order = broker.get_order(order_id)
        return sanitize_public_payload(
            {
                "status": "ok",
                "label": "HISTORICAL SIMULATION" if historical_simulation else "SIMULATED",
                "order": order.to_public(),
            }
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock order rejected or failed") from exc


@app.get("/api/broker/mock/fills")
def api_broker_mock_fills(
    symbol: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        return mock_list(
            "fills",
            {"symbol": symbol, "limit": limit, "historical_simulation": historical_simulation},
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock fills rejected or failed") from exc


@app.get("/api/broker/mock/positions")
def api_broker_mock_positions(
    symbol: Optional[str] = Query(default=None),
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        return mock_list(
            "positions",
            {"symbol": symbol, "historical_simulation": historical_simulation},
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock positions rejected or failed") from exc


@app.get("/api/broker/mock/journal")
def api_broker_mock_journal(
    symbol: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        return mock_list(
            "journal",
            {"symbol": symbol, "limit": limit, "historical_simulation": historical_simulation},
        )
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock journal rejected or failed") from exc


@app.get("/api/broker/mock/reconcile")
def api_broker_mock_reconcile(
    historical_simulation: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        return mock_list("reconcile", {"historical_simulation": historical_simulation})
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "mock reconcile rejected or failed") from exc


# --- Phase 1 Step 4: history ------------------------------------------------------

@app.get("/api/history/runs")
def api_history_runs(
    tool: Optional[str] = None,
    classification: Optional[str] = None,
    job_id: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return list_runs(
        tool=tool,
        classification=classification,
        job_id=job_id,
        limit=limit,
        offset=offset,
    )


@app.get("/api/history/runs/{run_id}")
def api_history_run(run_id: str) -> dict[str, Any]:
    try:
        return get_run(run_id)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "history run not found or failed") from exc


@app.get("/api/history/scans")
def api_history_scans(
    mode: Optional[str] = None,
    status: Optional[str] = None,
    zero_hits: Optional[bool] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return list_scan_history(
        mode=mode,
        status=status,
        zero_hits=zero_hits,
        limit=limit,
        offset=offset,
    )


@app.get("/api/history/scans/{scan_id}")
def api_history_scan(scan_id: str) -> dict[str, Any]:
    try:
        return get_scan_history(scan_id)
    except ToolAPIError as exc:
        raise _http_tool_error(exc, "history scan not found or failed") from exc
