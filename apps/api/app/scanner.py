"""Scanner orchestration around original trader-scanner/scan.py via ToolRunner."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

from .db.connection import get_db
from .db.repository import insert_scan_history, write_scan_snapshot_file
from .jobs import JOB_QUEUE, Job, JobConflictError
from .lock import WorkspaceLock
from .paths import repo_root, workspace_dir
from .security import assert_paper_only, normalize_symbols, safe_resolve_path
from .tool_runner import ToolRunner
from .workspace import ensure_workspace


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


class ScannerAPIError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


def _classify_stderr(stderr: str, *, timed_out: bool, cancelled: bool, parse_error: str | None) -> dict[str, Any] | None:
    if cancelled:
        return {"code": "cancelled", "message": "scanner job cancelled", "details": {}}
    if timed_out:
        return {"code": "scan_timeout", "message": "scanner process timed out", "details": {}}
    if parse_error:
        return {"code": "invalid_json", "message": parse_error, "details": {}}
    text = (stderr or "").strip()
    if not text:
        return None
    low = text.lower()
    if "no trader/universe" in low or "run `scan.py universe`" in low or "no file at trader/universe" in low:
        return {
            "code": "missing_universe",
            "message": text.splitlines()[-1],
            "details": {"hint": "POST /api/scanner/universe first, or pass symbols"},
        }
    if "could not reach" in low or "yahoo answered" in low or "nasdaqtrader.com" in low:
        return {
            "code": "yahoo_connectivity" if "yahoo" in low or "spark" in low else "data_connectivity",
            "message": text.splitlines()[-1],
            "details": {},
        }
    if "no symbols" in low or "not valid" in low and "symbol" in low:
        return {"code": "invalid_symbols", "message": text.splitlines()[-1], "details": {}}
    if text.startswith("scan.py:"):
        return {"code": "scan_failed", "message": text.splitlines()[-1], "details": {}}
    return {"code": "scan_failed", "message": text.splitlines()[-1], "details": {}}


def _is_hard_failure(run_exit: int, parsed: Any, stderr: str, timed_out: bool, cancelled: bool, parse_error: str | None) -> bool:
    if timed_out or cancelled or parse_error:
        return True
    if parsed is None and stderr.strip():
        return True
    if parsed is None:
        return True
    # Domain exit 1 with valid JSON doc is often zero matches — not hard failure.
    if isinstance(parsed, dict) and ("hits" in parsed or "count" in parsed):
        return False
    return run_exit not in (0, 1)


def _parse_symbol_name_file(path: Path) -> list[dict[str, str]]:
    """Parse SYMBOL|Name lines; skip blanks/comments; dedupe by symbol."""
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ScannerAPIError(
            "universe_unreadable",
            f"{path.name} could not be read: {exc}",
            status_code=500,
        ) from exc
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            sym_raw, name = line.split("|", 1)
        else:
            sym_raw, name = line, ""
        sym = sym_raw.strip().upper()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        rows.append({"symbol": sym, "name": name.strip()})
    return rows


def load_universe(root: Path | None = None) -> dict[str, Any]:
    """Read trader/universe.txt + pinned trader/favorites.txt + recent watchlist hits.

    Favorites always surface for UI pickers (mega-caps like NVDA) even if universe is
    a tiny classroom file. Missing favorites are merged into the returned symbols list
    (does not rewrite disk here — workspace favorites.txt is the seed).
    """
    root = (root or repo_root()).resolve()
    ws = workspace_dir(root)
    path = ws / "universe.txt"
    fav_path = ws / "favorites.txt"
    favorites = _parse_symbol_name_file(fav_path)
    symbols = _parse_symbol_name_file(path)
    exists = path.is_file()

    # Ensure favorites appear in the flat symbols list for scanners / consumers.
    have = {row["symbol"] for row in symbols}
    for row in favorites:
        if row["symbol"] not in have:
            symbols.append(dict(row))
            have.add(row["symbol"])

    recent: list[dict[str, str]] = []
    recent_seen: set[str] = set()
    try:
        wl = load_watchlist(root)
    except ScannerAPIError:
        wl = None
    if isinstance(wl, dict):
        hits = wl.get("hits") if isinstance(wl.get("hits"), list) else []
        name_by = {row["symbol"]: row["name"] for row in symbols}
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            sym = str(hit.get("symbol") or "").strip().upper()
            if not sym or sym in recent_seen:
                continue
            recent_seen.add(sym)
            recent.append({"symbol": sym, "name": name_by.get(sym, "")})

    return {
        "path": "trader/universe.txt",
        "favorites_path": "trader/favorites.txt",
        "exists": exists or bool(favorites),
        "count": len(symbols),
        "symbols": symbols,
        "favorites": favorites,
        "recent": recent,
    }


def load_watchlist(root: Path | None = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    path = workspace_dir(root) / "watchlist.json"
    if not path.is_file():
        raise ScannerAPIError(
            "watchlist_missing",
            "trader/watchlist.json does not exist yet",
            status_code=404,
        )
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ScannerAPIError(
            "invalid_json",
            f"trader/watchlist.json is not valid JSON: {exc}",
            status_code=422,
        ) from exc
    if not isinstance(data, dict):
        raise ScannerAPIError(
            "invalid_json",
            "trader/watchlist.json must be a JSON object",
            status_code=422,
        )
    if "hits" in data and not isinstance(data["hits"], list):
        raise ScannerAPIError(
            "invalid_json",
            "trader/watchlist.json hits must be a list",
            status_code=422,
        )
    return data


def _prior_has_hits(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    hits = data.get("hits") if isinstance(data, dict) else None
    return isinstance(hits, list) and len(hits) > 0


def promote_watchlist(root: Path, doc: dict[str, Any], *, api_no_write: bool) -> dict[str, Any]:
    """Write trader/watchlist.json only when the scan is usable.

    Never overwrite a prior successful (non-empty hits) watchlist with empty or failed output.
    """
    path = workspace_dir(root) / "watchlist.json"
    if api_no_write:
        return {"written": False, "path": str(path), "reason": "no_write"}
    hits = doc.get("hits")
    if not isinstance(hits, list):
        return {"written": False, "path": str(path), "reason": "invalid_document"}
    if not hits and _prior_has_hits(path):
        return {
            "written": False,
            "path": str(path),
            "reason": "preserved_existing_successful_watchlist",
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    # Persist scanner document fields only (drop ephemeral counts/seconds if present — keep them
    # since upstream writes the same doc without counts to disk; JSON stdout adds counts.
    # Mirror upstream write_json(doc) shape used before counts merge:
    disk_doc = {k: v for k, v in doc.items() if k not in ("counts", "seconds")}
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(disk_doc, fh, indent=2)
        fh.write("\n")
    tmp.replace(path)
    return {
        "written": True,
        "path": str(path),
        "reason": "updated",
        "hit_count": len(hits),
    }


def build_scanner_argv(mode: str, options: dict[str, Any]) -> list[str]:
    """Build argv from verified TOOL_CONTRACTS flags only."""
    if mode not in ("universe", "daily", "orb"):
        raise ScannerAPIError("invalid_mode", f"unknown scanner mode {mode}", status_code=400)

    args: list[str] = [mode, "--json"]
    # Always --no-write at CLI; API promotes deliberately.
    args.append("--no-write")

    if mode == "universe":
        if options.get("offline"):
            args.extend(["--offline", str(options["offline"])])
        if options.get("pause") is not None:
            args.extend(["--pause", str(options["pause"])])
        if options.get("out"):
            args.extend(["--out", str(options["out"])])
        return args

    # mutual exclusion: symbols XOR watchlist
    symbols = options.get("symbols")
    watchlist = options.get("watchlist")
    if symbols and watchlist:
        raise ScannerAPIError(
            "invalid_symbols",
            "pass symbols or watchlist, not both (scanner CLI mutual exclusion)",
            status_code=400,
        )
    if symbols:
        try:
            symbols = normalize_symbols(symbols)
        except Exception as exc:  # ToolAPIError
            from .errors import ToolAPIError

            if isinstance(exc, ToolAPIError):
                raise ScannerAPIError(exc.code, exc.message, status_code=exc.status_code, details=exc.details) from exc
            raise
        args.extend(["--symbols", str(symbols)])
    elif watchlist:
        args.extend(["--watchlist", str(watchlist)])

    if options.get("universe"):
        args.extend(["--universe", str(options["universe"])])
    if options.get("limit") is not None:
        args.extend(["--limit", str(int(options["limit"]))])
    if options.get("min_price") is not None:
        args.extend(["--min-price", str(options["min_price"])])
    if options.get("min_volume") is not None:
        args.extend(["--min-volume", str(int(options["min_volume"]))])
    if options.get("offline"):
        args.extend(["--offline", str(options["offline"])])
    if options.get("now"):
        args.extend(["--now", str(options["now"])])
    if options.get("pause") is not None:
        args.extend(["--pause", str(options["pause"])])
    if options.get("show") is not None:
        args.extend(["--show", str(int(options["show"]))])
    if options.get("quiet"):
        args.append("--quiet")

    if mode == "orb":
        if options.get("or_minutes") is not None:
            args.extend(["--or-minutes", str(int(options["or_minutes"]))])
        if options.get("max_confirm") is not None:
            args.extend(["--max-confirm", str(int(options["max_confirm"]))])
        if options.get("at"):
            args.extend(["--at", str(options["at"])])
        if options.get("until"):
            args.extend(["--until", str(options["until"])])
        if options.get("config"):
            args.extend(["--config", str(options["config"])])

    return args


def _resolve_offline(root: Path, offline: str | None) -> str | None:
    try:
        return safe_resolve_path(root, offline, label="offline")
    except Exception as exc:
        from .errors import ToolAPIError

        if isinstance(exc, ToolAPIError):
            raise ScannerAPIError(exc.code, exc.message, status_code=exc.status_code, details=exc.details) from exc
        raise


def enqueue_scanner(mode: str, options: dict[str, Any], *, root: Path | None = None) -> Job:
    root = (root or repo_root()).resolve()
    try:
        assert_paper_only(root)
    except Exception as exc:
        from .errors import ToolAPIError

        if isinstance(exc, ToolAPIError):
            raise ScannerAPIError(exc.code, exc.message, status_code=exc.status_code, details=exc.details) from exc
        raise

    opts = dict(options)
    if opts.get("offline"):
        opts["offline"] = _resolve_offline(root, opts["offline"])

    def _safe_opt(key: str, label: str) -> None:
        if not opts.get(key):
            return
        try:
            opts[key] = safe_resolve_path(root, opts[key], label=label)
        except Exception as exc:
            from .errors import ToolAPIError

            if isinstance(exc, ToolAPIError):
                raise ScannerAPIError(
                    exc.code, exc.message, status_code=exc.status_code, details=exc.details
                ) from exc
            raise

    _safe_opt("watchlist", "watchlist")
    _safe_opt("universe", "universe")
    _safe_opt("config", "config")
    api_no_write = bool(opts.pop("no_write", False))
    timeout_sec = float(opts.pop("timeout_sec", 600.0))

    argv = build_scanner_argv(mode, opts)
    input_fp = _fingerprint({"tool": "scanner", "mode": mode, "argv": argv})
    request = {
        "mode": mode,
        "argv": argv,
        "api_no_write": api_no_write,
        "timeout_sec": timeout_sec,
        "input_fingerprint": input_fp,
        "options": {k: v for k, v in opts.items() if v is not None},
    }

    def worker(job: Job) -> None:
        runner = ToolRunner(root)
        managed = None
        scan_id = str(uuid.uuid4())
        db = get_db(root)
        try:
            # Lock during the whole scanner process so watchlist/universe writers serialize.
            managed = runner.start(
                "scanner",
                argv,
                acquire_lock=True,
                lock_timeout_sec=0.0,
                parse_json=True,
                job_id=job.id,
                input_fingerprint=input_fp,
            )
            JOB_QUEUE.attach_managed(job.id, managed)
            run = managed.wait(timeout_sec=timeout_sec)
        except Exception as exc:  # noqa: BLE001
            err = {"code": "scan_failed", "message": str(exc), "details": {}}
            insert_scan_history(
                db,
                scan_id=scan_id,
                job_id=job.id,
                mode=mode,
                status="cancelled" if job.cancel_requested else "failed",
                input_fingerprint=input_fp,
                argv=argv,
                error=err,
                finished_at=None,
            )
            JOB_QUEUE.mark_finished(
                job.id,
                status="cancelled" if job.cancel_requested else "failed",
                error=err,
            )
            return

        # Process has exited (or been killed) before we mark terminal status.
        warnings: list[str] = list(run.unconfirmed)
        err = _classify_stderr(
            run.stderr,
            timed_out=run.timed_out,
            cancelled=run.cancelled or job.cancel_requested,
            parse_error=run.parse_error,
        )
        parsed = run.parsed_json if isinstance(run.parsed_json, dict) else None
        hard = _is_hard_failure(
            run.exit_code, parsed, run.stderr, run.timed_out, run.cancelled, run.parse_error
        )
        data_as_of = None
        if isinstance(parsed, dict):
            data_as_of = parsed.get("as_of") or parsed.get("data_time")

        def _record_scan(
            *,
            status: str,
            zero_hits: bool = False,
            hit_count: int | None = None,
            partial: bool = False,
            snapshot: dict | None = None,
            promote: dict | None = None,
            error: dict | None = None,
        ) -> None:
            snap_path = None
            if snapshot is not None:
                snap_path = write_scan_snapshot_file(root, scan_id, snapshot)
            insert_scan_history(
                db,
                scan_id=scan_id,
                job_id=job.id,
                tool_run_id=run.run_id,
                mode=mode,
                status=status,
                zero_hits=zero_hits,
                hit_count=hit_count,
                partial=partial,
                input_fingerprint=input_fp,
                data_as_of=str(data_as_of) if data_as_of else None,
                argv=argv,
                snapshot=snapshot,
                snapshot_path=snap_path,
                promote=promote,
                error=error,
                finished_at=run.finished_at,
            )

        if run.cancelled or job.cancel_requested:
            _record_scan(
                status="cancelled",
                error=err or {"code": "cancelled", "message": "cancelled", "details": {}},
            )
            JOB_QUEUE.mark_finished(
                job.id,
                status="cancelled",
                error=err or {"code": "cancelled", "message": "cancelled", "details": {}},
                duration_ms=run.duration_ms,
                warnings=warnings,
                tool_run_id=run.run_id,
            )
            return

        if hard or parsed is None:
            fail_err = err or {"code": "scan_failed", "message": "scanner failed", "details": {}}
            _record_scan(status="failed", error=fail_err)
            JOB_QUEUE.mark_finished(
                job.id,
                status="failed",
                error=fail_err,
                result={
                    "exit_code": run.exit_code,
                    "stdout_tail": run.stdout[-2000:],
                    "stderr": run.stderr,
                    "scan_id": scan_id,
                },
                duration_ms=run.duration_ms,
                warnings=warnings,
                tool_run_id=run.run_id,
            )
            return

        partial = False
        if mode == "orb":
            unconfirmed = int(parsed.get("unconfirmed") or 0)
            if unconfirmed > 0:
                partial = True
                warnings.append(
                    f"PARTIAL: {unconfirmed} candidates not confirmed (max-confirm cap)"
                )

        promote_info: dict[str, Any]
        if mode == "universe":
            # Write universe by a locked write pass when allowed.
            if api_no_write:
                promote_info = {"written": False, "reason": "no_write"}
            else:
                write_args = ["universe", "--json"]
                if opts.get("offline"):
                    write_args.extend(["--offline", str(opts["offline"])])
                write_run = ToolRunner(root).run(
                    "scanner",
                    write_args,
                    timeout_sec=timeout_sec,
                    acquire_lock=True,
                    parse_json=True,
                    job_id=job.id,
                )
                promote_info = {
                    "written": bool(
                        write_run.ok_process
                        and isinstance(write_run.parsed_json, dict)
                        and int(write_run.parsed_json.get("count") or 0) > 0
                        and (workspace_dir(root) / "universe.txt").is_file()
                    ),
                    "path": str(workspace_dir(root) / "universe.txt"),
                    "reason": "updated" if (workspace_dir(root) / "universe.txt").is_file() else "write_failed",
                    "count": (write_run.parsed_json or {}).get("count") if isinstance(write_run.parsed_json, dict) else None,
                }
        else:
            if hard:
                promote_info = {"written": False, "reason": "hard_failure"}
            else:
                with WorkspaceLock(root).hold(timeout_sec=5):
                    promote_info = promote_watchlist(root, parsed, api_no_write=api_no_write)

        zero_matches = mode != "universe" and isinstance(parsed.get("hits"), list) and len(parsed["hits"]) == 0
        hit_count = len(parsed["hits"]) if isinstance(parsed.get("hits"), list) else (
            int(parsed.get("count") or 0) if mode == "universe" else None
        )
        outcome = {
            "what": f"scanner {mode} finished",
            "why": "ToolRunner invoked original scan.py; exit code is a domain signal",
            "data_used": {
                "argv": argv,
                "offline": opts.get("offline"),
                "engine": "trader-scanner/scan.py",
                "input_fingerprint": input_fp,
            },
            "unconfirmed": warnings,
            "exit_code": run.exit_code,
            "zero_matches": zero_matches,
            "partial": partial,
            "scan": parsed,
            "scan_id": scan_id,
            "promote": promote_info,
            "duration_ms": run.duration_ms,
        }

        # Zero matches is completed (not failed) when JSON is valid.
        status = "completed"
        error = None
        if partial:
            # Partial is a completed scan with warning — not a hard failure.
            error = {
                "code": "partial_scan",
                "message": "scan completed but some ORB candidates were not confirmed",
                "details": {"unconfirmed": parsed.get("unconfirmed")},
            }

        _record_scan(
            status=status,
            zero_hits=zero_matches,
            hit_count=hit_count,
            partial=partial,
            snapshot=parsed,
            promote=promote_info,
            error=error,
        )
        JOB_QUEUE.mark_finished(
            job.id,
            status=status,
            result=outcome,
            error=error,
            warnings=warnings,
            duration_ms=run.duration_ms,
            tool_run_id=run.run_id,
        )

    try:
        return JOB_QUEUE.submit(f"scanner.{mode}", request, worker, refuse_if_scanner_active=True)
    except JobConflictError as exc:
        raise ScannerAPIError(
            "concurrent_scanner",
            str(exc),
            status_code=409,
            details={"active_job_id": exc.active_job_id},
        ) from exc
