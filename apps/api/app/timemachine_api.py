"""Time Machine API — wraps original trader-timemachine/timemachine.py via ToolRunner.

Preserves upstream JSON exactly (mc vs history kept separate). Does not invent
statistics, probabilities, or simulation math.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .errors import ToolAPIError
from .jobs import JOB_QUEUE, Job, JobConflictError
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

STOP_RULES = frozenset({"auto", "or_mid", "or_low", "or_high", "pct"})
SIDES = frozenset({"buy", "sell"})
DEFAULT_REPLAYS = 10000
DEFAULT_SEED = 19
DEFAULT_WINDOW = 2
MAX_REPLAYS = 10000
MIN_REPLAYS = 1
# Upstream timemachine.py: when --until is omitted, replays end at session close.
ENGINE_DEFAULT_UNTIL = "16:00"
# Upstream exit.py DEFAULTS["flat_by"] — documented for mapping only; we never invent it.
EXIT_DEFAULT_FLAT_BY = "15:55"
OFFLINE_FIXTURE = (
    "engine/day-trader-skill/tests/fixtures/trader-timemachine/TSLA-60d5m.json.gz"
)


def resolve_timemachine_cutoff(
    *,
    requested_until: Optional[str],
    plan_flat_by: Optional[str],
) -> dict[str, Any]:
    """Resolve Time Machine cutoff without changing engine defaults.

    Semantics (upstream):
    - ``--until`` = clock when each MC replay stops; "neither" = still open then.
    - Engine default when flag omitted: session close ``16:00``.
    - Exit planner ``flat_by`` default: ``15:55`` (config / exit.py DEFAULTS).
    - SKILL.md: pass ``--until`` from plan flat_by so "neither" matches the exit.

    Priority: explicit request → plan flat_by → engine default (omit flag).
    """
    req = (str(requested_until).strip() if requested_until is not None else "") or None
    plan = (str(plan_flat_by).strip() if plan_flat_by is not None else "") or None
    if req:
        return {
            "engine_default": ENGINE_DEFAULT_UNTIL,
            "exit_default_flat_by": EXIT_DEFAULT_FLAT_BY,
            "plan_flat_by": plan,
            "requested_until": req,
            "effective_until": req,
            "argv_passes_until": True,
            "source": "explicit",
            "note": "Caller --until overrides plan flat_by and engine default 16:00",
        }
    if plan:
        return {
            "engine_default": ENGINE_DEFAULT_UNTIL,
            "exit_default_flat_by": EXIT_DEFAULT_FLAT_BY,
            "plan_flat_by": plan,
            "requested_until": None,
            "effective_until": plan,
            "argv_passes_until": True,
            "source": "plan_flat_by",
            "note": "Mapped plan flat_by → --until so neither matches exit flat-by (SKILL)",
        }
    return {
        "engine_default": ENGINE_DEFAULT_UNTIL,
        "exit_default_flat_by": EXIT_DEFAULT_FLAT_BY,
        "plan_flat_by": None,
        "requested_until": None,
        "effective_until": ENGINE_DEFAULT_UNTIL,
        "argv_passes_until": False,
        "source": "engine_default",
        "note": "No --until flag; timemachine.py uses session close 16:00",
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolAPIError(
            "invalid_json",
            f"{path} is not valid JSON: {exc}",
            status_code=422,
        ) from exc


def _active_timemachine() -> Optional[Job]:
    for job in JOB_QUEUE.list_jobs(kind_prefix="timemachine."):
        if job.status in ("queued", "running"):
            return job
    return None


def build_timemachine_argv(options: dict[str, Any]) -> list[str]:
    """Build argv for `timemachine.py run` — flags only from TOOL_CONTRACTS."""
    args: list[str] = ["run"]

    # Upstream: --plan OR inline --symbol/--entry/--stop/--target/--entry-time.
    # Passing --symbol alongside --plan without full inline levels makes it refuse.
    use_plan = bool(options.get("plan"))
    if use_plan:
        args.extend(["--plan", str(options["plan"])])
    else:
        if options.get("symbol"):
            args.extend(["--symbol", str(options["symbol"])])
        if options.get("side"):
            args.extend(["--side", str(options["side"])])
        if options.get("date"):
            args.extend(["--date", str(options["date"])])
        if options.get("entry") is not None:
            args.extend(["--entry", str(options["entry"])])
        if options.get("stop") is not None:
            args.extend(["--stop", str(options["stop"])])
        if options.get("target") is not None:
            args.extend(["--target", str(options["target"])])
        if options.get("entry_time"):
            args.extend(["--entry-time", str(options["entry_time"])])
        if options.get("setup"):
            args.extend(["--setup", str(options["setup"])])
        if options.get("or_minutes") is not None:
            args.extend(["--or-minutes", str(int(options["or_minutes"]))])
        if options.get("stop_rule"):
            args.extend(["--stop-rule", str(options["stop_rule"])])

    replays = int(options.get("replays", DEFAULT_REPLAYS))
    args.extend(["--replays", str(replays)])
    args.extend(["--seed", str(int(options.get("seed", DEFAULT_SEED)))])
    args.extend(["--window", str(int(options.get("window", DEFAULT_WINDOW)))])

    if options.get("until"):
        args.extend(["--until", str(options["until"])])
    if options.get("offline"):
        args.extend(["--offline", str(options["offline"])])
    if options.get("now"):
        args.extend(["--now", str(options["now"])])

    args.append("--json")

    if options.get("write"):
        write_path = options.get("write_path") or "trader/timemachine.json"
        args.extend(["--write", str(write_path)])

    return args


def validate_and_normalize_options(
    body: dict[str, Any],
    *,
    root: Path,
) -> dict[str, Any]:
    assert_paper_only(root)
    ensure_workspace(root)
    opts: dict[str, Any] = {}

    plan_path = body.get("plan")
    if plan_path:
        opts["plan"] = safe_resolve_path(root, str(plan_path), label="plan", must_exist=True)

    symbol = body.get("symbol")
    if symbol:
        opts["symbol"] = normalize_symbol(str(symbol))

    side = (body.get("side") or "buy").strip().lower()
    if side not in SIDES:
        raise ToolAPIError(
            "unsupported_option",
            f"side must be one of {sorted(SIDES)}",
            status_code=400,
        )
    opts["side"] = side

    for key in ("date", "entry_time", "setup", "until", "now"):
        if body.get(key) is not None and str(body.get(key)).strip():
            opts[key] = str(body[key]).strip()

    # Capture caller-requested until before plan flat_by mapping.
    requested_until = opts.get("until")

    for key in ("entry", "stop", "target"):
        if body.get(key) is not None:
            try:
                opts[key] = float(body[key])
            except (TypeError, ValueError) as exc:
                raise ToolAPIError(
                    "invalid_option",
                    f"{key} must be a number",
                    status_code=400,
                ) from exc

    if body.get("or_minutes") is not None:
        try:
            om = int(body["or_minutes"])
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "or_minutes must be an integer", status_code=400) from exc
        if om < 5 or om > 120:
            raise ToolAPIError("invalid_option", "or_minutes out of range (5–120)", status_code=400)
        opts["or_minutes"] = om

    stop_rule = body.get("stop_rule")
    if stop_rule is not None:
        sr = str(stop_rule).strip()
        # Accept exit-desk hyphen form for convenience; engine wants underscore.
        sr = sr.replace("-", "_")
        if sr not in STOP_RULES:
            raise ToolAPIError(
                "unsupported_option",
                f"stop_rule must be one of {sorted(STOP_RULES)}",
                status_code=400,
            )
        opts["stop_rule"] = sr

    try:
        replays = int(body.get("replays", DEFAULT_REPLAYS))
        seed = int(body.get("seed", DEFAULT_SEED))
        window = int(body.get("window", DEFAULT_WINDOW))
    except (TypeError, ValueError) as exc:
        raise ToolAPIError(
            "invalid_option",
            "replays, seed, and window must be integers",
            status_code=400,
        ) from exc
    if replays < MIN_REPLAYS or replays > MAX_REPLAYS:
        raise ToolAPIError(
            "unsupported_option",
            f"replays must be between {MIN_REPLAYS} and {MAX_REPLAYS}",
            status_code=400,
        )
    if window < 0 or window > 20:
        raise ToolAPIError("unsupported_option", "window must be between 0 and 20", status_code=400)
    opts["replays"] = replays
    opts["seed"] = seed
    opts["window"] = window

    offline = body.get("offline")
    if offline:
        opts["offline"] = safe_resolve_path(root, str(offline), label="offline", must_exist=True)

    write = body.get("write", True)
    opts["write"] = bool(write)
    if opts["write"]:
        write_path = body.get("write_path")
        opts["write_path"] = safe_workspace_write_path(
            root,
            str(write_path) if write_path else None,
            default_rel="timemachine.json",
            label="write",
        )

    timeout_sec = body.get("timeout_sec")
    if timeout_sec is not None:
        try:
            opts["timeout_sec"] = float(timeout_sec)
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "timeout_sec must be a number", status_code=400) from exc
    else:
        # Scale roughly with replays; 10k offline ~1–3s, live Yahoo slower.
        opts["timeout_sec"] = max(120.0, min(900.0, 60.0 + opts["replays"] * 0.05))

    # Plan source: workspace plan.json when no explicit plan/flags for levels.
    use_workspace_plan = bool(body.get("use_workspace_plan", True))
    plan_file = workspace_dir(root) / "plan.json"
    plan_doc: dict[str, Any] | None = None
    if use_workspace_plan and not opts.get("plan") and plan_file.is_file():
        try:
            loaded = _load_json(plan_file)
            plan_doc = loaded if isinstance(loaded, dict) else None
        except ToolAPIError:
            plan_doc = None
        if isinstance(plan_doc, dict) and plan_doc.get("symbol"):
            plan_sym = str(plan_doc["symbol"]).upper()
            if opts.get("symbol") and opts["symbol"] != plan_sym:
                raise ToolAPIError(
                    "symbol_mismatch",
                    f"request symbol {opts['symbol']} does not match trader/plan.json ({plan_sym})",
                    status_code=409,
                    details={"plan_symbol": plan_sym, "request_symbol": opts["symbol"]},
                )
            if not opts.get("symbol"):
                opts["symbol"] = normalize_symbol(plan_sym)
            # SKILL: when plan has flat_by, end "neither" at that clock unless caller set --until.
            if not opts.get("until") and plan_doc.get("flat_by"):
                opts["until"] = str(plan_doc["flat_by"])

            plan_flat_by = (
                str(plan_doc["flat_by"]).strip() if plan_doc.get("flat_by") is not None else None
            ) or None
            opts["_cutoff"] = resolve_timemachine_cutoff(
                requested_until=requested_until,
                plan_flat_by=plan_flat_by,
            )

            # Upstream normalize_plan requires entry_time or entry_bar. Some exit writes leave
            # entry_time null — recover only from request or matching entry.json (never invent).
            entry_time = opts.get("entry_time") or plan_doc.get("entry_time")
            entry_bar = plan_doc.get("entry_bar")
            if not entry_time and entry_bar is None:
                entry_path = workspace_dir(root) / "entry.json"
                if entry_path.is_file():
                    try:
                        entry_doc = _load_json(entry_path)
                    except ToolAPIError:
                        entry_doc = None
                    if (
                        isinstance(entry_doc, dict)
                        and str(entry_doc.get("symbol", "")).upper() == plan_sym
                    ):
                        trig = entry_doc.get("trigger") if isinstance(entry_doc.get("trigger"), dict) else {}
                        entry_time = trig.get("time") or entry_doc.get("time")
                        if entry_bar is None:
                            entry_bar = trig.get("bar") or entry_doc.get("entry_bar")
            if entry_time and not opts.get("entry_time"):
                opts["entry_time"] = str(entry_time)

            has_clock = bool(opts.get("entry_time") or entry_bar is not None)
            # Prefer --plan when the file already has a usable clock.
            if plan_doc.get("entry_time") or entry_bar is not None:
                opts["plan"] = safe_resolve_path(root, "trader/plan.json", label="plan", must_exist=True)
            elif has_clock and plan_doc.get("entry") is not None:
                # Inline flags mode — file missing clock; use plan levels + recovered entry_time.
                opts["entry"] = float(plan_doc["entry"])
                opts["stop"] = float(plan_doc["stop"])
                opts["target"] = float(plan_doc["target"])
                if plan_doc.get("date"):
                    opts["date"] = str(plan_doc["date"])
                if plan_doc.get("setup"):
                    opts["setup"] = str(plan_doc["setup"])
                if plan_doc.get("stop_rule") and not opts.get("stop_rule"):
                    sr = str(plan_doc["stop_rule"]).replace("-", "_")
                    if sr in STOP_RULES:
                        opts["stop_rule"] = sr
                orng = plan_doc.get("opening_range") if isinstance(plan_doc.get("opening_range"), dict) else {}
                if orng.get("minutes") is not None and opts.get("or_minutes") is None:
                    opts["or_minutes"] = int(orng["minutes"])
            else:
                raise ToolAPIError(
                    "prerequisite",
                    "plan.json needs entry_time or entry_bar (or pass entry_time / write entry.json)",
                    status_code=400,
                    details={"needed": ["entry_time", "entry_bar"]},
                )

    # Must have a plan file or enough inline fields.
    has_inline = (
        opts.get("symbol")
        and opts.get("entry") is not None
        and opts.get("stop") is not None
        and opts.get("target") is not None
        and opts.get("entry_time")
    )
    if not opts.get("plan") and not has_inline:
        raise ToolAPIError(
            "prerequisite",
            "need trader/plan.json (with entry_time/entry_bar) or symbol+entry+stop+target+entry_time",
            status_code=400,
        )

    if "_cutoff" not in opts:
        opts["_cutoff"] = resolve_timemachine_cutoff(
            requested_until=requested_until,
            plan_flat_by=None,
        )

    return opts


def _compact_upstream(doc: dict[str, Any]) -> dict[str, Any]:
    """Copy upstream JSON for job persistence — drop heavy path arrays."""
    out = dict(doc)
    mc = out.get("mc")
    if isinstance(mc, dict):
        mc2 = {k: v for k, v in mc.items() if k not in ("sample_paths", "bands", "band_times")}
        # Keep hist + odds; note dropped keys for honesty
        if "sample_paths" in mc or "bands" in mc:
            mc2["paths_omitted_from_job_meta"] = True
        out["mc"] = mc2
    hist = out.get("history")
    if isinstance(hist, dict) and isinstance(hist.get("trades"), list):
        hist2 = dict(hist)
        hist2["trades_count"] = len(hist["trades"])
        hist2.pop("trades", None)
        hist2["trades_omitted_from_job_meta"] = True
        out["history"] = hist2
    return out


def _envelope(
    *,
    upstream: dict[str, Any],
    opts: dict[str, Any],
    tool: dict[str, Any],
    job_id: str,
    input_fingerprint: str,
) -> dict[str, Any]:
    mc = upstream.get("mc") if isinstance(upstream.get("mc"), dict) else {}
    history = upstream.get("history") if isinstance(upstream.get("history"), dict) else {}
    unconfirmed = [
        "Monte Carlo replays sample the stock's own recent 5-minute bars — not predictions",
        "Never treat N simulated paths as N independent historical trades",
        "Yahoo 5m history is unofficial and can lag unless --offline",
        "history is a separate rule-replay on past sessions, not the same as mc",
    ]
    if upstream.get("source") == "offline" or opts.get("offline"):
        unconfirmed.append("Offline fixture replay — not live Yahoo quotes")
    if isinstance(upstream.get("warnings"), list):
        unconfirmed.extend(str(w) for w in upstream["warnings"][:8])

    return sanitize_public_payload(
        {
            "what": "Time Machine run via original timemachine.py",
            "why": "replay plan outcomes (mc) and past setup firings (history) before sizing",
            "data_used": {
                "symbol": (upstream.get("plan") or {}).get("symbol") if isinstance(upstream.get("plan"), dict) else opts.get("symbol"),
                "replays": mc.get("replays"),
                "seed": mc.get("seed"),
                "window": mc.get("window"),
                "until": mc.get("until"),
                "cutoff": {
                    "engine_default": ENGINE_DEFAULT_UNTIL,
                    "exit_default_flat_by": EXIT_DEFAULT_FLAT_BY,
                    "effective_executed": mc.get("until"),
                    "note": (
                        "mc.until is the clock actually used by timemachine.py for this run"
                    ),
                },
                "source": upstream.get("source"),
                "offline": opts.get("offline"),
                "plan": opts.get("plan"),
                "wrote": opts.get("write"),
            },
            "unconfirmed": unconfirmed,
            "as_of": _utc_now(),
            "paper": True,
            "job_id": job_id,
            "input_fingerprint": input_fingerprint,
            "note": (
                "mc odds are simulated path outcomes from the pool of past bars; "
                "history is the same rule on real past sessions. Simulation ≠ prediction."
            ),
            "tool": tool,
            "timemachine": {
                "plan": upstream.get("plan"),
                "mc": upstream.get("mc"),
                "history": upstream.get("history"),
                "verdict": upstream.get("verdict"),
                "verdict_notes": upstream.get("verdict_notes"),
                "source": upstream.get("source"),
                "data": upstream.get("data"),
                "created_at": upstream.get("created_at"),
                "created_by": upstream.get("created_by"),
                "note": upstream.get("note"),
                "warnings": upstream.get("warnings"),
            },
            # Convenience mirrors for UI without digging (still upstream values).
            "mc_summary": {
                "replays": mc.get("replays"),
                "seed": mc.get("seed"),
                "window": mc.get("window"),
                "until": mc.get("until"),
                "bars_left": mc.get("bars_left"),
                "pool_sessions": mc.get("pool_sessions"),
                "pool_from": mc.get("pool_from"),
                "pool_to": mc.get("pool_to"),
                "p_target": mc.get("p_target"),
                "p_stop": mc.get("p_stop"),
                "p_neither": mc.get("p_neither"),
                "p_green": mc.get("p_green"),
                "avg_R": mc.get("avg_R"),
                "median_close": mc.get("median_close"),
                "p5_close": mc.get("p5_close"),
                "p95_close": mc.get("p95_close"),
                "r_at_target": mc.get("r_at_target"),
                "hist": mc.get("hist"),
            },
            "history_summary": {
                "sessions": history.get("sessions"),
                "triggered": history.get("triggered"),
                "target": history.get("target"),
                "stop": history.get("stop"),
                "close": history.get("close"),
                "green": history.get("green"),
                "avg_R": history.get("avg_R"),
                "rule": history.get("rule"),
                "trade_count": len(history["trades"]) if isinstance(history.get("trades"), list) else None,
            },
            "verdict": upstream.get("verdict"),
            "verdict_notes": upstream.get("verdict_notes"),
        }
    )


def enqueue_timemachine(body: dict[str, Any], *, root: Path | None = None) -> Job:
    root = (root or repo_root()).resolve()
    opts = validate_and_normalize_options(body, root=root)
    timeout_sec = float(opts.pop("timeout_sec", 300.0))
    cutoff = opts.pop("_cutoff", None)
    argv = build_timemachine_argv(opts)
    input_fp = _fingerprint({"tool": "timemachine", "argv": argv})

    active = _active_timemachine()
    if active is not None:
        raise JobConflictError(
            f"timemachine job already {active.status}: {active.id}",
            active.id,
        )

    request = {
        "argv": argv,
        "options": {k: v for k, v in opts.items() if v is not None and not str(k).startswith("_")},
        "cutoff": cutoff,
        "timeout_sec": timeout_sec,
        "input_fingerprint": input_fp,
    }

    def worker(job: Job) -> None:
        runner = ToolRunner(root)
        managed = None
        try:
            managed = runner.start(
                "timemachine",
                argv,
                acquire_lock=bool(opts.get("write")),
                lock_timeout_sec=0.0,
                parse_json=True,
                job_id=job.id,
                input_fingerprint=input_fp,
            )
            JOB_QUEUE.attach_managed(job.id, managed)
            run = managed.wait(timeout_sec=timeout_sec)
        except Exception as exc:  # noqa: BLE001
            JOB_QUEUE.mark_finished(
                job.id,
                status="cancelled" if job.cancel_requested else "failed",
                error={"code": "timemachine_failed", "message": str(exc)},
                tool_run_id=managed.run_id if managed else None,
            )
            return

        tool_raw = run.as_dict()
        # Drop bulky stdout from public/job payloads (full JSON lives in timemachine artifact).
        tool_dict = {
            k: v
            for k, v in tool_raw.items()
            if k not in ("stdout", "stderr", "parsed_json")
        }
        tool_dict["stdout_len"] = len(run.stdout or "")
        tool_dict["stderr_tail"] = (run.stderr or "")[-500:]
        if job.cancel_requested or run.exit_code in (-9, -15) or run.cancelled:
            JOB_QUEUE.mark_finished(
                job.id,
                status="cancelled",
                error={"code": "cancelled", "message": "timemachine run cancelled"},
                duration_ms=run.duration_ms,
                tool_run_id=run.run_id,
            )
            return

        parsed = run.parsed_json if isinstance(run.parsed_json, dict) else None
        if run.exit_code != 0 or not parsed:
            msg = (run.stderr or run.stdout or "timemachine refused or failed").strip().splitlines()
            JOB_QUEUE.mark_finished(
                job.id,
                status="failed",
                error={
                    "code": "upstream_refuse" if run.exit_code == 1 else "timemachine_failed",
                    "message": msg[-1] if msg else f"exit {run.exit_code}",
                    "details": {"exit_code": run.exit_code},
                },
                duration_ms=run.duration_ms,
                tool_run_id=run.run_id,
            )
            return

        # Prefer written file when present (canonical artifact).
        upstream = parsed
        write_path = opts.get("write_path")
        if write_path:
            wp = Path(write_path)
            if wp.is_file():
                try:
                    upstream = _load_json(wp)
                except ToolAPIError:
                    upstream = parsed

        envelope = _envelope(
            upstream=upstream if isinstance(upstream, dict) else parsed,
            opts=opts,
            tool=tool_dict,
            job_id=job.id,
            input_fingerprint=input_fp,
        )
        # Compact for SQLite; full document remains on disk when --write.
        persistable = dict(envelope)
        if isinstance(persistable.get("timemachine"), dict):
            persistable["timemachine"] = _compact_upstream(persistable["timemachine"])
        JOB_QUEUE.mark_finished(
            job.id,
            status="completed",
            result=persistable,
            duration_ms=run.duration_ms,
            tool_run_id=run.run_id,
            warnings=list(envelope.get("unconfirmed") or [])[:6],
        )
        # Keep full envelope in memory for this process
        with JOB_QUEUE._lock:  # noqa: SLF001 — intentional live result upgrade
            live = JOB_QUEUE._jobs.get(job.id)
            if live is not None:
                live.result = envelope

    return JOB_QUEUE.submit(
        "timemachine.run",
        request,
        worker,
        refuse_if_scanner_active=False,
    )


def load_latest_timemachine(*, root: Path | None = None, symbol: Optional[str] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    path = workspace_dir(root) / "timemachine.json"
    if not path.is_file():
        raise ToolAPIError(
            "missing_data",
            "trader/timemachine.json not found — run POST /api/timemachine/run with write=true",
            status_code=404,
        )
    doc = _load_json(path)
    if not isinstance(doc, dict):
        raise ToolAPIError("invalid_json", "timemachine.json has unexpected shape", status_code=422)

    plan = doc.get("plan") if isinstance(doc.get("plan"), dict) else {}
    plan_sym = str(plan.get("symbol") or "").upper()
    if symbol:
        want = normalize_symbol(symbol)
        if plan_sym and plan_sym != want:
            raise ToolAPIError(
                "symbol_mismatch",
                f"trader/timemachine.json is for {plan_sym}, not {want}",
                status_code=409,
                details={"artifact_symbol": plan_sym, "requested": want},
            )

    mc = doc.get("mc") if isinstance(doc.get("mc"), dict) else {}
    history = doc.get("history") if isinstance(doc.get("history"), dict) else {}

    return sanitize_public_payload(
        {
            "what": "loaded trader/timemachine.json",
            "why": "latest Time Machine artifact from a prior --write run",
            "data_used": {
                "path": "trader/timemachine.json",
                "symbol": plan_sym or None,
                "source": doc.get("source"),
                "created_at": doc.get("created_at"),
                "seed": mc.get("seed"),
                "replays": mc.get("replays"),
                "until_effective": mc.get("until"),
                "cutoff": {
                    "engine_default": ENGINE_DEFAULT_UNTIL,
                    "exit_default_flat_by": EXIT_DEFAULT_FLAT_BY,
                    "plan_flat_by": plan.get("flat_by"),
                    "effective_executed": mc.get("until"),
                    "note": (
                        "Effective until comes from the saved mc block; "
                        "engine default is 16:00 when --until was omitted at run time"
                    ),
                },
            },
            "unconfirmed": [
                "Artifact may be stale relative to the current plan — re-run after plan changes",
                "mc and history are separate upstream sections",
            ],
            "as_of": _utc_now(),
            "paper": True,
            "timemachine": doc,
            "mc_summary": {
                "replays": mc.get("replays"),
                "seed": mc.get("seed"),
                "window": mc.get("window"),
                "until": mc.get("until"),
                "bars_left": mc.get("bars_left"),
                "p_target": mc.get("p_target"),
                "p_stop": mc.get("p_stop"),
                "p_neither": mc.get("p_neither"),
                "p_green": mc.get("p_green"),
                "avg_R": mc.get("avg_R"),
                "median_close": mc.get("median_close"),
                "p5_close": mc.get("p5_close"),
                "p95_close": mc.get("p95_close"),
                "pool_sessions": mc.get("pool_sessions"),
                "pool_from": mc.get("pool_from"),
                "pool_to": mc.get("pool_to"),
                "hist": mc.get("hist"),
            },
            "history_summary": {
                "sessions": history.get("sessions"),
                "triggered": history.get("triggered"),
                "target": history.get("target"),
                "stop": history.get("stop"),
                "close": history.get("close"),
                "green": history.get("green"),
                "avg_R": history.get("avg_R"),
                "rule": history.get("rule"),
                "trade_count": len(history["trades"]) if isinstance(history.get("trades"), list) else None,
            },
            "verdict": doc.get("verdict"),
            "verdict_notes": doc.get("verdict_notes"),
            "offline_fixture_hint": OFFLINE_FIXTURE,
        }
    )
