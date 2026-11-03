"""Congressional Disclosures via original trader-pelosi/ptr.py (Phase 4.4).

House Clerk PTR index + optional PDF/text parse. Senate is manual (engine does
not automate the Senate agreement). Amounts stay ranges. No trade signals.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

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

LATEST_REL = "trader/congress_latest.json"
HISTORY_REL = "trader/congress_history.json"
STATE_REL = "trader/state/pelosi.json"
PDF_DIR_REL = "trader/state/ptr-pdfs"
TEXT_DIR_REL = "trader/state/ptr-text"
HISTORY_MAX = 40
STALE_AFTER_HOURS = 24.0
SAFE_LINK_SCHEMES = frozenset({"http", "https"})
_DOC_ID_RE = re.compile(r"^\d{5,12}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MEMBER_RE = re.compile(r"^[A-Za-z][A-Za-z .,'-]{0,79}$")
_YEAR_MIN, _YEAR_MAX = 2012, 2035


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


def sanitize_source_url(url: Any) -> Optional[str]:
    if url is None:
        return None
    text = str(url).strip()
    if not text or len(text) > 2048:
        return None
    try:
        parsed = urlparse(text)
    except Exception:
        return None
    if parsed.scheme.lower() not in SAFE_LINK_SCHEMES or not parsed.netloc:
        return None
    host = parsed.netloc.lower()
    # Clerk House disclosures only for engine-produced links
    if "house.gov" not in host and "senate.gov" not in host:
        # Still allow if https — mark but keep if absolute http(s)
        pass
    return text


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


def _normalize_members(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [raw]
    elif isinstance(raw, (list, tuple)):
        parts = [str(p) for p in raw]
    else:
        raise ToolAPIError("invalid_option", "members must be a list or string", status_code=400)
    out: list[str] = []
    for p in parts:
        s = " ".join(p.split()).strip()
        if not s:
            continue
        if not _MEMBER_RE.match(s):
            raise ToolAPIError(
                "invalid_option",
                f"invalid member filter {p!r}",
                status_code=400,
            )
        out.append(s)
    return out


def _normalize_doc_id(raw: Any) -> str:
    text = str(raw or "").strip()
    if not _DOC_ID_RE.match(text):
        raise ToolAPIError(
            "invalid_option",
            "doc_id must be 5–12 digits (House Clerk DocID)",
            status_code=400,
        )
    return text


def _normalize_year(raw: Any) -> Optional[int]:
    if raw is None or raw == "":
        return None
    try:
        y = int(raw)
    except (TypeError, ValueError) as exc:
        raise ToolAPIError("invalid_option", "year must be an integer", status_code=400) from exc
    if y < _YEAR_MIN or y > _YEAR_MAX:
        raise ToolAPIError("invalid_option", f"year out of range ({_YEAR_MIN}–{_YEAR_MAX})", status_code=400)
    return y


def _shape_filing(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    url = sanitize_source_url(raw.get("url"))
    return {
        "doc_id": str(raw.get("doc_id") or ""),
        "type": raw.get("type"),
        "type_name": raw.get("type_name"),
        "last": raw.get("last"),
        "first": raw.get("first"),
        "name": raw.get("name"),
        "district": raw.get("district"),
        "chamber": "House",  # engine index is House Clerk only
        "year": raw.get("year"),
        "filed": raw.get("filed"),
        "url": url,
        "url_invalid": bool(raw.get("url")) and url is None,
        "source": "House Clerk public disclosures (original ptr.py)",
    }


def _shape_row(raw: Any, *, filed: Optional[str] = None) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    ticker = raw.get("ticker")
    ticker_s = str(ticker).strip().upper() if ticker else None
    amount = raw.get("amount")
    out = {
        "owner": raw.get("owner"),
        "owner_name": raw.get("owner_name"),
        "type": raw.get("type"),
        "type_name": raw.get("type_name"),
        "date": raw.get("date"),  # transaction date
        "notified": raw.get("notified"),
        "filed": filed,  # filing date from report (separate)
        "amount": amount,  # exact range string from filing
        "amount_low": raw.get("amount_low"),
        "amount_high": raw.get("amount_high"),
        "status": raw.get("status"),
        "account": raw.get("account"),
        "description": raw.get("description"),
        "ticker": ticker_s,
        "ticker_verified": bool(ticker_s),  # engine extracted from PTR text — still filing text
        "asset_type": raw.get("asset_type"),
        "asset": raw.get("asset"),
        "shares": raw.get("shares"),
        "option": raw.get("option") if isinstance(raw.get("option"), dict) else None,
        "days_to_disclose": raw.get("days_to_disclose"),
        "late": raw.get("late"),
        "flagged": raw.get("flagged"),
        "note": (
            "Amount is a STOCK Act range from the PTR, not an exact dollar value. "
            "Transaction date ≠ filing date."
        ),
    }
    return out


def _shape_report(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    filed = raw.get("filed")
    rows_in = raw.get("rows") if isinstance(raw.get("rows"), list) else []
    rows = [r for r in (_shape_row(x, filed=str(filed) if filed else None) for x in rows_in) if r]
    return {
        "name": raw.get("name"),
        "status": raw.get("status"),
        "district": raw.get("district"),
        "chamber": "House",
        "doc_id": str(raw.get("doc_id") or ""),
        "filed": filed,
        "pdf": raw.get("pdf"),
        "url": sanitize_source_url(raw.get("url")),
        "rows": rows,
        "row_count": len(rows),
        "tickers": sorted({r["ticker"] for r in rows if r.get("ticker")}),
        "source": "House PTR parse (original ptr.py)",
    }


def _filter_rows_by_symbol(rows: list[dict[str, Any]], symbol: Optional[str]) -> list[dict[str, Any]]:
    if not symbol:
        return rows
    want = normalize_symbol(symbol)
    return [r for r in rows if (r.get("ticker") or "").upper() == want]


def _persist_snapshot(root: Path, snapshot: dict[str, Any]) -> None:
    latest = Path(
        safe_workspace_write_path(root, None, default_rel=LATEST_REL, label="congress_latest")
    )
    _atomic_write(latest, snapshot)
    hist_path = Path(
        safe_workspace_write_path(root, None, default_rel=HISTORY_REL, label="congress_history")
    )
    checks: list[Any] = []
    if hist_path.is_file():
        try:
            prev = _load_json(hist_path)
            if isinstance(prev, dict) and isinstance(prev.get("runs"), list):
                checks = list(prev["runs"])
        except ToolAPIError:
            checks = []
    checks.insert(
        0,
        {
            "run_id": snapshot.get("run_id"),
            "retrieved_at": snapshot.get("retrieved_at"),
            "kind": snapshot.get("kind"),
            "members": snapshot.get("members"),
            "filter_symbol": snapshot.get("filter_symbol"),
            "filing_count": snapshot.get("filing_count"),
            "row_count": snapshot.get("row_count"),
            "offline": snapshot.get("offline"),
        },
    )
    _atomic_write(
        hist_path,
        {
            "schema": "traderos.congress_history.v1",
            "note": "Application research run summaries only — not invented disclosures",
            "runs": checks[:HISTORY_MAX],
        },
    )


def congress_research(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Run ptr.py index --json (House Clerk yearly index)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()
    members = _normalize_members(options.get("members") or options.get("member"))
    year = _normalize_year(options.get("year"))
    since = options.get("since")
    if since and not _DATE_RE.match(str(since)):
        raise ToolAPIError("invalid_option", "since must be YYYY-MM-DD", status_code=400)
    limit = options.get("limit")
    if limit is not None:
        try:
            limit = int(limit)
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "limit must be an integer", status_code=400) from exc
        if limit < 1 or limit > 5000:
            raise ToolAPIError("invalid_option", "limit out of range", status_code=400)

    filing_type = options.get("filing_type", "P")
    if filing_type is None:
        filing_type = "P"

    argv: list[str] = ["index", "--json"]
    if year is not None:
        argv.extend(["--year", str(year)])
    for m in members:
        argv.extend(["--member", m])
    if filing_type == "":
        argv.extend(["--type", ""])
    elif filing_type:
        argv.extend(["--type", str(filing_type)])
    if since:
        argv.extend(["--since", str(since)])
    if limit is not None:
        argv.extend(["--limit", str(limit)])
    offline = None
    if options.get("offline"):
        offline = safe_resolve_path(root, options["offline"], label="offline", must_exist=True)
        argv.extend(["--offline", offline])

    fp = _fingerprint({"tool": "congress.research", "argv": argv})
    persist = bool(options.get("persist", True))
    result = ToolRunner(root).run(
        "pelosi",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 120),
        acquire_lock=False,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": LATEST_REL, "kind": "congress_latest"}] if persist else [],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "congress research timed out", status_code=504)

    stderr = (result.stderr or "").strip()
    if result.exit_code not in (0, 1):
        raise ToolAPIError(
            "tool_refused",
            stderr.splitlines()[-1] if stderr else "ptr index failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    if result.parse_error or not isinstance(result.parsed_json, list):
        if result.exit_code == 1 and not result.parsed_json:
            filings: list[dict[str, Any]] = []
        else:
            raise ToolAPIError(
                "retrieval_failed",
                (result.parse_error or stderr or "index returned no JSON").strip().splitlines()[-1],
                status_code=422,
                details={"exit_code": result.exit_code, "stderr": result.stderr},
            )
    else:
        filings = [f for f in (_shape_filing(x) for x in result.parsed_json) if f]

    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    # Index has no tickers — symbol filter cannot match filings; surface empty with note
    if filter_sym:
        unconfirmed_extra = [
            f"House index rows have no tickers — filter_symbol={filter_sym} cannot match until a PTR is parsed",
        ]
        filings_view: list[dict[str, Any]] = []
    else:
        unconfirmed_extra = []
        filings_view = filings

    empty = len(filings) == 0
    congress = {
        "kind": "index",
        "retrieved_at": retrieved_at,
        "members": members,
        "year": year,
        "since": since,
        "filing_type": filing_type,
        "filings": filings_view if filter_sym else filings,
        "filings_all": filings,
        "filing_count": len(filings_view if filter_sym else filings),
        "reports": [],
        "rows": [],
        "row_count": 0,
        "empty": empty or (bool(filter_sym) and not filings_view),
        "chamber": "House",
        "offline": offline,
        "note": (
            "House Clerk yearly FD index via original ptr.py. Senate EFD search is not automated "
            "(user must accept the Senate agreement manually). Filings list DocIDs — transaction "
            "rows require fetch/parse of a PTR PDF/text."
        ),
    }

    if persist:
        snap = {
            "schema": "traderos.congress_latest.v1",
            "run_id": run_id,
            "input_fingerprint": fp,
            "retrieved_at": retrieved_at,
            "kind": "index",
            "members": members,
            "filter_symbol": filter_sym,
            "filing_count": congress["filing_count"],
            "row_count": 0,
            "offline": offline,
            "congress": congress,
            "exit_code": result.exit_code,
        }
        _persist_snapshot(root, snap)

    return sanitize_public_payload(
        {
            "what": "House PTR index research via original ptr.py index --json",
            "why": "STOCK Act public disclosures — delayed, ranges, not trade signals",
            "data_used": {
                "members": members,
                "year": year,
                "since": since,
                "limit": limit,
                "offline": offline,
                "retrieved_at": retrieved_at,
                "filing_count": congress["filing_count"],
                "filter_symbol": filter_sym,
                "status": "empty" if congress["empty"] else "ok",
            },
            "unconfirmed": [
                "Disclosures arrive days/weeks after trades — not live tips",
                "Index rows are filings, not parsed transactions",
                "A congressional disclosure does not establish a present-day BUY/SELL",
                "Senate filings are not covered by this automated path",
                *unconfirmed_extra,
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "fresh": True,
            "from_cache": False,
            "status": "empty" if congress["empty"] else "ok",
            "congress": congress,
            "tool": _tool_meta(result),
            "note": (
                "Reported amounts in parsed PTRs are ranges only. Transaction date and filing "
                "date are separate fields."
            ),
        }
    )


def congress_new(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Run ptr.py new --json (new DocIDs since state)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()
    members = _normalize_members(options.get("members") or options.get("member"))
    year = _normalize_year(options.get("year"))
    today = options.get("today")
    if today and not _DATE_RE.match(str(today)):
        raise ToolAPIError("invalid_option", "today must be YYYY-MM-DD", status_code=400)

    argv: list[str] = ["new", "--json", "--state", STATE_REL]
    if year is not None:
        argv.extend(["--year", str(year)])
    for m in members:
        argv.extend(["--member", m])
    if today:
        argv.extend(["--today", str(today)])
    if options.get("dry_run"):
        argv.append("--dry-run")
    if options.get("read"):
        argv.append("--read")
        argv.extend(["--pdf-dir", PDF_DIR_REL])
    offline = None
    if options.get("offline"):
        offline = safe_resolve_path(root, options["offline"], label="offline", must_exist=True)
        argv.extend(["--offline", offline])
    tickers = options.get("tickers")
    if tickers:
        argv.append("--tickers")
        for t in tickers if isinstance(tickers, list) else [tickers]:
            argv.append(normalize_symbol(str(t)))
    if options.get("symbol") and not tickers:
        argv.extend(["--tickers", normalize_symbol(str(options["symbol"]))])

    fp = _fingerprint({"tool": "congress.new", "argv": argv})
    persist = bool(options.get("persist", True))
    acquire = not bool(options.get("dry_run"))
    result = ToolRunner(root).run(
        "pelosi",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 180),
        acquire_lock=acquire,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": STATE_REL, "kind": "pelosi_state"}] if acquire else [],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "congress new timed out", status_code=504)
    stderr = (result.stderr or "").strip()
    if result.exit_code not in (0, 1):
        raise ToolAPIError(
            "tool_refused",
            stderr.splitlines()[-1] if stderr else "ptr new failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )
    if result.parse_error or not isinstance(result.parsed_json, dict):
        if result.exit_code == 1:
            body = {"new": [], "reports": []}
        else:
            raise ToolAPIError(
                "retrieval_failed",
                (result.parse_error or stderr or "new returned no JSON").strip().splitlines()[-1],
                status_code=422,
                details={"exit_code": result.exit_code, "stderr": result.stderr},
            )
    else:
        body = result.parsed_json

    fresh = [_shape_filing(x) for x in (body.get("new") or []) if _shape_filing(x)]
    reports = []
    all_rows: list[dict[str, Any]] = []
    for item in body.get("reports") or []:
        if not isinstance(item, dict):
            continue
        report = _shape_report(item.get("report")) if item.get("report") else None
        if report:
            reports.append(report)
            all_rows.extend(report["rows"])

    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    rows_view = _filter_rows_by_symbol(all_rows, filter_sym)

    congress = {
        "kind": "new",
        "retrieved_at": retrieved_at,
        "members": members,
        "filings": fresh,
        "filing_count": len(fresh),
        "reports": reports,
        "rows": rows_view,
        "row_count": len(rows_view),
        "empty": len(fresh) == 0,
        "chamber": "House",
        "offline": offline,
        "dry_run": bool(options.get("dry_run")),
        "note": "New House PTRs since trader/state/pelosi.json (original ptr.py new).",
    }
    if persist:
        _persist_snapshot(
            root,
            {
                "schema": "traderos.congress_latest.v1",
                "run_id": run_id,
                "input_fingerprint": fp,
                "retrieved_at": retrieved_at,
                "kind": "new",
                "members": members,
                "filter_symbol": filter_sym,
                "filing_count": len(fresh),
                "row_count": len(rows_view),
                "offline": offline,
                "congress": congress,
                "exit_code": result.exit_code,
            },
        )

    return sanitize_public_payload(
        {
            "what": "new House PTRs via original ptr.py new --json",
            "why": "once-per-DocID state in trader/state/pelosi.json",
            "data_used": {
                "members": members,
                "today": today,
                "offline": offline,
                "retrieved_at": retrieved_at,
                "new_count": len(fresh),
                "status": "empty" if congress["empty"] else "ok",
            },
            "unconfirmed": [
                "Exit 1 / empty = nothing new — not a hard failure",
                "Disclosures are delayed public filings, not recommendations",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "fresh": True,
            "from_cache": False,
            "status": "empty" if congress["empty"] else "ok",
            "has_new": len(fresh) > 0,
            "congress": congress,
            "tool": _tool_meta(result),
        }
    )


def congress_parse(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Run ptr.py parse TEXT --json on an allowlisted text file."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()
    text_file = options.get("text_file") or options.get("path")
    if not text_file:
        raise ToolAPIError("prerequisite", "pass text_file (pdftotext -layout output)", status_code=400)
    path = safe_resolve_path(root, str(text_file), label="text_file", must_exist=True)
    # Extra: only allow under workspace ptr-text, fixtures, or trader/state
    resolved = Path(path).resolve()
    allowed = [
        (root / "trader" / "state").resolve(),
        (root / "engine" / "day-trader-skill" / "tests" / "fixtures").resolve(),
    ]
    if not any(str(resolved).startswith(str(a) + "/") or resolved == a or str(resolved).startswith(str(a)) for a in allowed):
        # startswith check for nested
        ok = False
        for a in allowed:
            try:
                resolved.relative_to(a)
                ok = True
                break
            except ValueError:
                continue
        if not ok:
            raise ToolAPIError(
                "path_denied",
                "text_file must be under trader/state/ or engine fixtures",
                status_code=400,
            )

    filed = options.get("filed")
    if filed and not _DATE_RE.match(str(filed)):
        raise ToolAPIError("invalid_option", "filed must be YYYY-MM-DD", status_code=400)

    argv: list[str] = ["parse", path, "--json"]
    if filed:
        argv.extend(["--filed", str(filed)])
    if options.get("tickers") or options.get("symbol"):
        argv.append("--tickers")
        if options.get("symbol"):
            argv.append(normalize_symbol(str(options["symbol"])))
        for t in options.get("tickers") or []:
            argv.append(normalize_symbol(str(t)))

    fp = _fingerprint({"tool": "congress.parse", "argv": argv})
    persist = bool(options.get("persist", True))
    result = ToolRunner(root).run(
        "pelosi",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 60),
        acquire_lock=False,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "congress parse timed out", status_code=504)
    stderr = (result.stderr or "").strip()
    if result.exit_code not in (0, 1):
        raise ToolAPIError(
            "tool_refused",
            stderr.splitlines()[-1] if stderr else "ptr parse failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )
    if result.parse_error or not isinstance(result.parsed_json, dict):
        raise ToolAPIError(
            "invalid_json",
            (result.parse_error or stderr or "parse returned no JSON").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    report = _shape_report(result.parsed_json)
    if not report:
        raise ToolAPIError("invalid_json", "parse JSON unexpected shape", status_code=422)

    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    rows = _filter_rows_by_symbol(report["rows"], filter_sym)
    report_view = {**report, "rows": rows, "row_count": len(rows)}

    congress = {
        "kind": "parse",
        "retrieved_at": retrieved_at,
        "filings": [],
        "filing_count": 0,
        "reports": [report_view],
        "rows": rows,
        "row_count": len(rows),
        "empty": len(rows) == 0,
        "chamber": "House",
        "text_file": str(Path(path).relative_to(root)) if str(path).startswith(str(root)) else path,
        "note": (
            "Parsed PTR text via original ptr.py parse. Amounts are ranges. "
            "Ticker comes from filing text when present — blank means uncertain/no ticker."
        ),
    }
    if persist:
        _persist_snapshot(
            root,
            {
                "schema": "traderos.congress_latest.v1",
                "run_id": run_id,
                "input_fingerprint": fp,
                "retrieved_at": retrieved_at,
                "kind": "parse",
                "members": [report.get("name")],
                "filter_symbol": filter_sym,
                "filing_count": 0,
                "row_count": len(rows),
                "offline": congress["text_file"],
                "congress": congress,
                "exit_code": result.exit_code,
            },
        )

    return sanitize_public_payload(
        {
            "what": "parsed House PTR text via original ptr.py parse --json",
            "why": "extract transaction rows from pdftotext -layout output",
            "data_used": {
                "text_file": congress["text_file"],
                "filed": filed,
                "retrieved_at": retrieved_at,
                "row_count": len(rows),
                "filter_symbol": filter_sym,
                "status": "empty" if congress["empty"] else "ok",
            },
            "unconfirmed": [
                "Ranges are not exact values",
                "Transaction date and filing date differ",
                "Missing ticker ≠ cash; it means the filing did not yield a ticker",
                "Not a trading recommendation",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "fresh": True,
            "from_cache": False,
            "status": "empty" if congress["empty"] else "ok",
            "congress": congress,
            "tool": _tool_meta(result),
        }
    )


def congress_fetch(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Run ptr.py fetch DOC_ID --json (live House PDF download)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()
    doc_id = _normalize_doc_id(options.get("doc_id"))
    year = _normalize_year(options.get("year"))
    filed = options.get("filed")
    if filed and not _DATE_RE.match(str(filed)):
        raise ToolAPIError("invalid_option", "filed must be YYYY-MM-DD", status_code=400)

    argv: list[str] = ["fetch", doc_id, "--json", "--pdf-dir", PDF_DIR_REL]
    if year is not None:
        argv.extend(["--year", str(year)])
    if filed:
        argv.extend(["--filed", str(filed)])

    fp = _fingerprint({"tool": "congress.fetch", "argv": argv})
    persist = bool(options.get("persist", True))
    result = ToolRunner(root).run(
        "pelosi",
        argv,
        timeout_sec=float(options.get("timeout_sec") or 120),
        acquire_lock=True,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=[{"path": PDF_DIR_REL, "kind": "ptr_pdfs"}],
    )
    if result.timed_out:
        raise ToolAPIError("timeout", "congress fetch timed out", status_code=504)
    stderr = (result.stderr or "").strip()
    stdout = (result.stdout or "").strip()

    # Without pdftotext, exit 0 with human message and no JSON
    if result.parse_error or not isinstance(result.parsed_json, dict):
        if "pdftotext" in stdout.lower() or "pdftotext" in stderr.lower():
            return sanitize_public_payload(
                {
                    "what": f"fetched PTR PDF {doc_id} (parse skipped — pdftotext missing)",
                    "why": "original ptr.py fetch saved PDF under trader/state/ptr-pdfs/",
                    "data_used": {"doc_id": doc_id, "year": year, "retrieved_at": retrieved_at},
                    "unconfirmed": [
                        "Install poppler (pdftotext) to parse rows, or paste pdftotext output via parse",
                    ],
                    "run_id": run_id,
                    "input_fingerprint": fp,
                    "as_of": retrieved_at,
                    "paper": True,
                    "status": "pdf_saved_unparsed",
                    "stdout": stdout[:1500],
                    "congress": {
                        "kind": "fetch",
                        "retrieved_at": retrieved_at,
                        "filings": [],
                        "reports": [],
                        "rows": [],
                        "row_count": 0,
                        "empty": True,
                        "doc_id": doc_id,
                        "note": "PDF may be saved; rows require pdftotext or manual parse",
                    },
                    "tool": _tool_meta(result),
                }
            )
        raise ToolAPIError(
            "retrieval_failed",
            (result.parse_error or stderr or stdout or "fetch failed").strip().splitlines()[-1],
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    report = _shape_report(result.parsed_json)
    if not report:
        raise ToolAPIError("invalid_json", "fetch JSON unexpected shape", status_code=422)
    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    rows = _filter_rows_by_symbol(report["rows"], filter_sym)
    report_view = {**report, "rows": rows, "row_count": len(rows)}
    congress = {
        "kind": "fetch",
        "retrieved_at": retrieved_at,
        "filings": [],
        "reports": [report_view],
        "rows": rows,
        "row_count": len(rows),
        "empty": len(rows) == 0,
        "doc_id": doc_id,
        "chamber": "House",
        "note": "Live House PTR fetch via original ptr.py (needs network + optional pdftotext).",
    }
    if persist:
        _persist_snapshot(
            root,
            {
                "schema": "traderos.congress_latest.v1",
                "run_id": run_id,
                "input_fingerprint": fp,
                "retrieved_at": retrieved_at,
                "kind": "fetch",
                "members": [report.get("name")],
                "filter_symbol": filter_sym,
                "filing_count": 0,
                "row_count": len(rows),
                "offline": None,
                "congress": congress,
                "exit_code": result.exit_code,
            },
        )
    return sanitize_public_payload(
        {
            "what": f"fetched/parsed House PTR {doc_id} via ptr.py fetch --json",
            "why": "Clerk PDF → rows (ranges preserved)",
            "data_used": {
                "doc_id": doc_id,
                "year": year,
                "retrieved_at": retrieved_at,
                "row_count": len(rows),
                "filter_symbol": filter_sym,
            },
            "unconfirmed": [
                "Live network path — offline fixtures preferred for CI",
                "Not a trading signal",
            ],
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "fresh": True,
            "from_cache": False,
            "status": "empty" if congress["empty"] else "ok",
            "congress": congress,
            "tool": _tool_meta(result),
        }
    )


def load_latest_congress(
    *,
    root: Optional[Path] = None,
    symbol: Optional[str] = None,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    path = root / "trader" / "congress_latest.json"
    if not path.is_file():
        raise ToolAPIError(
            "missing_data",
            "trader/congress_latest.json not found — run congress research first",
            status_code=404,
        )
    doc = _load_json(path)
    if not isinstance(doc, dict):
        raise ToolAPIError("invalid_json", "congress_latest unexpected shape", status_code=422)

    want = normalize_symbol(symbol) if symbol else None
    congress = doc.get("congress") if isinstance(doc.get("congress"), dict) else {}
    rows = congress.get("rows") if isinstance(congress.get("rows"), list) else []
    reports = congress.get("reports") if isinstance(congress.get("reports"), list) else []
    filings = congress.get("filings") if isinstance(congress.get("filings"), list) else []

    if want:
        # Cross-symbol: only rows for this ticker; index-only snapshots have no rows
        rows = [r for r in rows if isinstance(r, dict) and (r.get("ticker") or "").upper() == want]
        filtered_reports: list[dict[str, Any]] = []
        for rep in reports:
            if not isinstance(rep, dict):
                continue
            rrows = _filter_rows_by_symbol(
                [x for x in (rep.get("rows") or []) if isinstance(x, dict)],
                want,
            )
            if rrows:
                filtered_reports.append({**rep, "rows": rrows, "row_count": len(rrows)})
        reports = filtered_reports
        # Filings have no tickers — omit under symbol filter to prevent false association
        filings = []
        snap_filter = doc.get("filter_symbol")
        if snap_filter and str(snap_filter).upper() != want and not rows and not reports:
            raise ToolAPIError(
                "symbol_mismatch",
                f"latest congress snapshot filter is {snap_filter}, not {want}",
                status_code=409,
                details={"artifact_symbol": snap_filter, "requested": want},
            )

    retrieved_at = doc.get("retrieved_at")
    stale = False
    age_hours = None
    dt = _parse_iso(retrieved_at)
    if dt:
        age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        stale = age_hours > STALE_AFTER_HOURS

    shaped = {
        **congress,
        "filings": filings,
        "reports": reports,
        "rows": rows,
        "row_count": len(rows),
        "filing_count": len(filings),
        "empty": len(filings) == 0 and len(rows) == 0,
        "retrieved_at": retrieved_at,
    }

    return sanitize_public_payload(
        {
            "what": "loaded trader/congress_latest.json",
            "why": "prior research snapshot — not a new Clerk check",
            "data_used": {
                "path": LATEST_REL,
                "retrieved_at": retrieved_at,
                "filter_symbol": want,
                "age_hours": round(age_hours, 3) if age_hours is not None else None,
                "stale_after_hours": STALE_AFTER_HOURS,
                "kind": doc.get("kind"),
            },
            "unconfirmed": [
                "Cached snapshot — re-run research for freshness",
                *(
                    [f"Snapshot older than {STALE_AFTER_HOURS:g}h"]
                    if stale
                    else []
                ),
            ],
            "run_id": doc.get("run_id"),
            "input_fingerprint": doc.get("input_fingerprint"),
            "as_of": _utc_now(),
            "paper": True,
            "fresh": not stale,
            "from_cache": True,
            "stale": stale,
            "status": "stale_cache" if stale else "cached",
            "congress": shaped,
        }
    )


def load_congress_history(
    *,
    root: Optional[Path] = None,
    symbol: Optional[str] = None,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    want = normalize_symbol(symbol) if symbol else None
    path = root / "trader" / "congress_history.json"
    runs: list[Any] = []
    if path.is_file():
        doc = _load_json(path)
        if isinstance(doc, dict) and isinstance(doc.get("runs"), list):
            for r in doc["runs"]:
                if not isinstance(r, dict):
                    continue
                if want and r.get("filter_symbol") and str(r["filter_symbol"]).upper() != want:
                    continue
                runs.append(r)
    return sanitize_public_payload(
        {
            "what": "application congress research history",
            "why": "TraderOS run summaries — not invented filings",
            "data_used": {"run_count": len(runs), "filter_symbol": want},
            "unconfirmed": ["History only contains research TraderOS actually ran"],
            "as_of": _utc_now(),
            "paper": True,
            "history": {"runs": runs},
            "status": "empty" if not runs else "ok",
        }
    )


def import_ptr_text(
    options: dict[str, Any], *, root: Optional[Path] = None
) -> dict[str, Any]:
    """Save pasted pdftotext output under allowlisted trader/state/ptr-text/."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    text = options.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolAPIError("prerequisite", "pass non-empty text", status_code=400)
    if len(text) > 2_000_000:
        raise ToolAPIError("invalid_option", "text too large (max ~2MB)", status_code=400)
    if "\x00" in text:
        raise ToolAPIError("invalid_option", "text must not contain NUL", status_code=400)
    doc_id = options.get("doc_id")
    name = _normalize_doc_id(doc_id) if doc_id else f"import-{_run_id()[:8]}"
    rel = f"{TEXT_DIR_REL}/{name}.txt"
    path = Path(safe_workspace_write_path(root, None, default_rel=rel, label="ptr_text"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return sanitize_public_payload(
        {
            "what": "saved PTR text into allowlisted workspace path",
            "why": "safe input for ptr.py parse — no arbitrary filesystem paths from the client",
            "data_used": {"path": rel, "bytes": len(text.encode("utf-8"))},
            "unconfirmed": ["Text is untrusted filing content — treated as data only"],
            "as_of": _utc_now(),
            "paper": True,
            "path": rel,
            "status": "ok",
        }
    )
