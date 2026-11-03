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
from .scanner import ScannerAPIError, enqueue_scanner, load_watchlist
from .schemas import (
    BudgetSizeRequest,
    DailyScanRequest,
    EntryCheckRequest,
    ExitPlanRequest,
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
from .timemachine_api import enqueue_timemachine, load_latest_timemachine
from .trade import budget_size, entry_check, exit_plan, get_plan, risk_check
from .workspace import ensure_workspace


@asynccontextmanager
async def lifespan(_app: FastAPI):
    root = repo_root()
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
    allow_headers=["Authorization", "Content-Type", "Accept"],
)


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
    paper_ok = ws.paper is True and settings.paper_only and not settings.allow_broker_http
    ok = eng.is_dir() and len(skills) == 11 and ws.config_exists and paper_ok and db_ok
    return {
        "ok": ok,
        "service": "traderos-api",
        "phase": 1,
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
            "broker_routes": False,
            "public_ready": settings.public_ready,
            "bind_host_default": settings.host,
            "cors_origins": list(settings.cors_origins),
            "notes": settings.security_notes,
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
