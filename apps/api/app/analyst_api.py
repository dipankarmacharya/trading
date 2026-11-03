"""Company Analyst via original trader-analyst/facts.py (Phase 4.2).

Wraps SEC XBRL company facts + filings links. Does not invent ratings, fair
values, forecasts, or buy/sell recommendations. Margins / YoY / TTM / derived
quarters are engine-derived and labeled as such — never presented as raw SEC
line items.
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

from .errors import ToolAPIError
from .paths import repo_root, workspace_dir
from .db.redaction import redact_argv
from .local_env import sec_user_agent_configured
from .security import (
    assert_paper_only,
    normalize_symbol,
    safe_resolve_path,
    safe_workspace_write_path,
    sanitize_public_payload,
)
from .tool_runner import ToolRunner

ANALYST_LATEST_REL = "trader/analyst_latest.json"
STALE_AFTER_HOURS = 24.0  # fundamentals change slowly; still label age
SAFE_LINK_SCHEMES = frozenset({"http", "https"})
_CIK_RE = re.compile(r"^\d{1,10}$")

# Application catalog of how the *engine* produces each field (not invented metrics).
FIELD_CATALOG: dict[str, dict[str, str]] = {
    "revenue": {
        "label": "Revenue",
        "origin": "reported",
        "meaning": "Net sales / revenue tagged in SEC XBRL company facts (us-gaap concepts tried in order).",
    },
    "gross_profit": {
        "label": "Gross profit",
        "origin": "reported",
        "meaning": "Gross profit from XBRL when tagged; otherwise may be absent (e.g. banks).",
    },
    "operating_income": {
        "label": "Operating income",
        "origin": "reported",
        "meaning": "Operating income / loss from XBRL company facts.",
    },
    "net_income": {
        "label": "Net income",
        "origin": "reported",
        "meaning": "Net income attributable to the company from XBRL facts.",
    },
    "eps_diluted": {
        "label": "Diluted EPS",
        "origin": "reported",
        "meaning": "Diluted earnings per share from XBRL facts.",
    },
    "gross_margin": {
        "label": "Gross margin %",
        "origin": "derived",
        "meaning": "Computed by the original facts.py from gross profit ÷ revenue (blank if not applicable).",
    },
    "operating_margin": {
        "label": "Operating margin %",
        "origin": "derived",
        "meaning": "Computed by facts.py from operating income ÷ revenue.",
    },
    "net_margin": {
        "label": "Net margin %",
        "origin": "derived",
        "meaning": "Computed by facts.py from net income ÷ revenue.",
    },
    "revenue_yoy": {
        "label": "Revenue YoY %",
        "origin": "derived",
        "meaning": "Year-over-year change vs the same fiscal quarter a year earlier (facts.py).",
    },
    "net_income_yoy": {
        "label": "Net income YoY %",
        "origin": "derived",
        "meaning": "Year-over-year change in net income (facts.py).",
    },
    "eps_yoy": {
        "label": "EPS YoY %",
        "origin": "derived",
        "meaning": "Year-over-year change in diluted EPS (facts.py).",
    },
    "ttm_revenue": {
        "label": "TTM revenue",
        "origin": "derived",
        "meaning": "Trailing twelve months sum of the latest four quarters (facts.py).",
    },
    "ttm_net_income": {
        "label": "TTM net income",
        "origin": "derived",
        "meaning": "Trailing twelve months net income (facts.py).",
    },
    "ttm_eps_diluted": {
        "label": "TTM diluted EPS",
        "origin": "derived",
        "meaning": "Trailing twelve months diluted EPS (facts.py); derived Q4 EPS is approximate.",
    },
}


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
    return text


def _tool_meta(result: Any) -> dict[str, Any]:
    argv = list(result.argv or [])
    return {
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "argv": redact_argv(argv),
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


def _normalize_tickers(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [p for p in raw.replace(",", " ").split() if p.strip()]
    elif isinstance(raw, (list, tuple)):
        parts = [str(p).strip() for p in raw if str(p).strip()]
    else:
        raise ToolAPIError("invalid_option", "tickers must be a list or string", status_code=400)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        sym = normalize_symbol(p)
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def _normalize_cik(raw: Any) -> Optional[str]:
    if raw is None or raw == "":
        return None
    text = str(raw).strip()
    if not _CIK_RE.match(text):
        raise ToolAPIError(
            "invalid_option",
            "cik must be 1–10 digits",
            status_code=400,
        )
    return text.zfill(10)


def _sanitize_filing_block(block: Any) -> Optional[dict[str, Any]]:
    if not isinstance(block, dict):
        return None
    out: dict[str, Any] = {}
    for key in ("form", "filed", "period", "accession", "exhibit", "index"):
        if key in block and block[key] is not None:
            out[key] = block[key]
    if "url" in block:
        url = sanitize_source_url(block.get("url"))
        out["url"] = url
        out["url_invalid"] = bool(block.get("url")) and url is None
    if "exhibit" in block and isinstance(block.get("exhibit"), str):
        ex = sanitize_source_url(block.get("exhibit"))
        if ex:
            out["exhibit"] = ex
        elif block.get("exhibit"):
            out["exhibit"] = None
            out["exhibit_invalid"] = True
    return out


def _annotate_row(row: Any) -> Optional[dict[str, Any]]:
    if not isinstance(row, dict):
        return None
    out = dict(row)
    derived_q = bool(row.get("derived"))
    field_origins: dict[str, str] = {}
    for key in (
        "revenue",
        "gross_profit",
        "operating_income",
        "net_income",
        "eps_diluted",
        "gross_margin",
        "operating_margin",
        "net_margin",
        "revenue_yoy",
        "net_income_yoy",
        "eps_yoy",
    ):
        if key not in row:
            continue
        meta = FIELD_CATALOG.get(key)
        if meta:
            field_origins[key] = meta["origin"]
        elif key.endswith("_yoy") or key.endswith("_margin"):
            field_origins[key] = "derived"
        else:
            field_origins[key] = "reported"
    if derived_q:
        # Entire quarter dollar lines are engine-derived from annual − three quarters
        for key in ("revenue", "gross_profit", "operating_income", "net_income", "eps_diluted"):
            if key in field_origins:
                field_origins[key] = "derived"
    out["field_origins"] = field_origins
    out["quarter_derived"] = derived_q
    return out


def _shape_company(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    ticker = str(raw.get("ticker") or "").strip().upper() or None
    result = raw.get("result") if isinstance(raw.get("result"), dict) else {}
    filings_raw = raw.get("filings") if isinstance(raw.get("filings"), dict) else None
    changes = raw.get("changes") if isinstance(raw.get("changes"), list) else []
    note = raw.get("note")

    rows_in = result.get("rows") if isinstance(result.get("rows"), list) else []
    rows = [r for r in (_annotate_row(x) for x in rows_in) if r]

    ttm = result.get("ttm") if isinstance(result.get("ttm"), dict) else {}
    ttm_out = {
        "revenue": ttm.get("revenue"),
        "net_income": ttm.get("net_income"),
        "eps_diluted": ttm.get("eps_diluted"),
        "field_origins": {
            "revenue": "derived",
            "net_income": "derived",
            "eps_diluted": "derived",
        },
    }

    filings = None
    if filings_raw is not None:
        filings = {
            "report": _sanitize_filing_block(filings_raw.get("report")),
            "earnings_8k": _sanitize_filing_block(filings_raw.get("earnings_8k")),
        }

    concepts = result.get("concepts") if isinstance(result.get("concepts"), dict) else {}

    missing: list[str] = []
    if not rows:
        missing.append("No quarterly rows returned for this company")
    latest = rows[0] if rows else {}
    for key, label in (
        ("revenue", "revenue"),
        ("net_income", "net income"),
        ("eps_diluted", "diluted EPS"),
    ):
        if latest and latest.get(key) is None:
            missing.append(f"Latest quarter {label} unavailable in XBRL facts")
    if latest.get("gross_margin") is None and latest.get("revenue") is not None:
        missing.append(
            "Gross margin blank (engine leaves blank when not applicable — not zero)"
        )

    return {
        "ticker": ticker,
        "entity": result.get("entity"),
        "cik": result.get("cik"),
        "rows": rows,
        "ttm": ttm_out,
        "concepts": concepts,
        "filings": filings,
        "changes": [str(c) for c in changes if c is not None],
        "note": str(note) if note is not None else None,
        "missing": missing,
        "source": "SEC XBRL company facts (original facts.py)",
    }


def _shape_analyst_payload(
    raw: Any,
    *,
    requested_tickers: list[str],
    requested_cik: Optional[str],
    retrieved_at: str,
) -> dict[str, Any]:
    if not isinstance(raw, list):
        raise ToolAPIError(
            "invalid_json",
            "facts.py --json must return a JSON array of company results",
            status_code=422,
        )
    companies: list[dict[str, Any]] = []
    for item in raw:
        shaped = _shape_company(item)
        if shaped:
            companies.append(shaped)

    if requested_tickers:
        want = set(requested_tickers)
        for c in companies:
            t = str(c.get("ticker") or "").upper()
            if t and t not in want:
                raise ToolAPIError(
                    "symbol_mismatch",
                    f"analyst result ticker {t} not in requested {sorted(want)}",
                    status_code=409,
                    details={"result_ticker": t, "requested": sorted(want)},
                )

    return {
        "retrieved_at": retrieved_at,
        "tickers": requested_tickers,
        "cik": requested_cik,
        "companies": companies,
        "company_count": len(companies),
        "empty": len(companies) == 0,
        "field_catalog": FIELD_CATALOG,
        "note": (
            "Reported dollar/EPS fields come from SEC XBRL tags. Margins, YoY, TTM, and "
            "derived fiscal quarters are computed by original facts.py and labeled "
            "origin=derived. Missing values are unavailable — never treated as zero."
        ),
    }


def analyst_research(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Run original facts.py --json. Exit 0 = all ok; 1 = partial; 2 = no results / UA / args."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()

    tickers = _normalize_tickers(options.get("tickers") or options.get("symbol"))
    if options.get("symbol") and not options.get("tickers"):
        tickers = _normalize_tickers([options["symbol"]])
    cik = _normalize_cik(options.get("cik"))

    if not tickers and not cik:
        raise ToolAPIError(
            "prerequisite",
            "pass tickers (or symbol) or cik",
            status_code=400,
        )
    if tickers and cik:
        raise ToolAPIError(
            "invalid_option",
            "pass tickers or cik, not both",
            status_code=400,
        )

    quarters = options.get("quarters")
    if quarters is not None:
        try:
            quarters = int(quarters)
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "quarters must be an integer", status_code=400) from exc
        if quarters < 1 or quarters > 40:
            raise ToolAPIError("invalid_option", "quarters out of range (1–40)", status_code=400)

    no_filings = bool(options.get("no_filings"))
    persist = bool(options.get("persist", True))
    write_metrics = bool(options.get("write_metrics"))
    offline = (
        safe_resolve_path(root, options.get("offline"), label="offline")
        if options.get("offline")
        else None
    )

    argv: list[str] = []
    if cik:
        argv.extend(["--cik", cik])
    else:
        argv.extend(tickers)
    argv.append("--json")
    if quarters is not None:
        argv.extend(["--quarters", str(quarters)])
    if no_filings:
        argv.append("--no-filings")
    # Never accept contact identity from the browser/API body — facts.py reads
    # SEC_USER_AGENT (preferred) or trader/config.json sec_user_agent server-side.
    if options.get("config"):
        cfg = safe_resolve_path(root, options["config"], label="config")
        argv.extend(["--config", str(cfg)])
    if offline:
        argv.extend(["--offline", offline])
    elif not sec_user_agent_configured():
        raise ToolAPIError(
            "no_user_agent",
            "SEC User-Agent not configured. Set SEC_USER_AGENT in a local gitignored "
            ".env (preferred) or a real sec_user_agent in trader/config.json, then "
            "restart the API. Do not use the placeholder you@example.com.",
            status_code=400,
        )

    metrics_rel = None
    if write_metrics:
        metrics_abs = safe_workspace_write_path(
            root,
            options.get("metrics_path"),
            default_rel="trader/metrics.json",
            label="metrics",
        )
        # facts.py cwd = repo root; prefer repo-relative trader/metrics.json when under root
        try:
            metrics_rel = str(Path(metrics_abs).resolve().relative_to(root.resolve()))
        except ValueError:
            metrics_rel = metrics_abs
        argv.extend(["--metrics", metrics_rel])

    fp = _fingerprint({"tool": "analyst.research", "argv": argv})
    artifacts: list[dict[str, Any]] = []
    if write_metrics:
        artifacts.append({"path": "trader/metrics.json", "kind": "metrics"})
    if persist:
        artifacts.append({"path": ANALYST_LATEST_REL, "kind": "analyst_latest"})

    acquire_lock = write_metrics or persist
    timeout = float(options.get("timeout_sec") or 120)

    runner = ToolRunner(root)
    result = runner.run(
        "analyst",
        argv,
        timeout_sec=timeout,
        acquire_lock=acquire_lock,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=artifacts,
    )

    if result.timed_out:
        raise ToolAPIError("timeout", "analyst research timed out", status_code=504)

    stderr = (result.stderr or "").strip()
    if result.exit_code == 2:
        msg = stderr.splitlines()[-1] if stderr else "analyst research failed"
        code = "no_user_agent" if "User-Agent" in stderr or "user-agent" in stderr.lower() else "no_results"
        if "no SEC CIK" in stderr:
            code = "unknown_ticker"
        raise ToolAPIError(
            code,
            msg,
            status_code=400 if code in ("no_user_agent", "unknown_ticker") else 422,
            details={"exit_code": 2, "stderr": result.stderr},
        )

    if result.exit_code not in (0, 1):
        msg = stderr.splitlines()[-1] if stderr else "analyst research failed"
        raise ToolAPIError(
            "tool_refused",
            msg,
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    if result.parse_error or not isinstance(result.parsed_json, list):
        msg = (result.parse_error or stderr or "facts returned no JSON array").strip()
        raise ToolAPIError(
            "retrieval_failed",
            msg.splitlines()[-1] if msg else "analyst retrieval failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    analyst = _shape_analyst_payload(
        result.parsed_json,
        requested_tickers=tickers,
        requested_cik=cik,
        retrieved_at=retrieved_at,
    )

    if analyst["empty"] and result.exit_code != 0:
        raise ToolAPIError(
            "retrieval_failed",
            stderr.splitlines()[-1] if stderr else "no company facts returned",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    partial = result.exit_code == 1
    unconfirmed: list[str] = list(getattr(result, "unconfirmed", None) or [])
    unconfirmed.append(
        "Company analyst reports SEC-filed XBRL facts and engine-derived margins/YoY/TTM — "
        "not valuations, ratings, or trade recommendations"
    )
    unconfirmed.append(
        "Fundamental research does not change entry, exit, budget, or risk engine outputs"
    )
    if partial:
        unconfirmed.append(
            "Partial success: some requested companies failed — see stderr / missing notes"
        )
    if stderr:
        for line in stderr.splitlines()[:6]:
            if line.strip():
                unconfirmed.append(f"engine stderr: {line.strip()}")
    for co in analyst["companies"]:
        if co.get("note"):
            unconfirmed.append(f"data lag note ({co.get('ticker')}): {co['note']}")

    wrote = None
    if persist:
        latest_path = Path(
            safe_workspace_write_path(
                root, None, default_rel=ANALYST_LATEST_REL, label="analyst_latest"
            )
        )
        primary = tickers[0] if tickers else (analyst["companies"][0]["ticker"] if analyst["companies"] else None)
        snapshot = {
            "schema": "traderos.analyst_latest.v1",
            "run_id": run_id,
            "input_fingerprint": fp,
            "retrieved_at": retrieved_at,
            "tickers": tickers,
            "cik": cik,
            "primary_symbol": primary,
            "exit_code": result.exit_code,
            "partial": partial,
            "options": {
                "quarters": quarters,
                "no_filings": no_filings,
                "offline": offline,
                "write_metrics": write_metrics,
            },
            "analyst": analyst,
            "note": (
                "Snapshot of original facts.py --json shaped by TraderOS. "
                "Compare retrieved_at — not a silent new live check."
            ),
        }
        latest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = latest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
        tmp.replace(latest_path)
        wrote = {
            "path": ANALYST_LATEST_REL,
            "exists": latest_path.is_file(),
            "metrics": metrics_rel if write_metrics else None,
        }

    status = "partial" if partial else ("empty" if analyst["empty"] else "ok")
    what = (
        f"company analyst for {', '.join(tickers)}"
        if tickers
        else f"company analyst for CIK {cik}"
    )

    return sanitize_public_payload(
        {
            "what": what,
            "why": "original trader-analyst/facts.py — SEC XBRL facts, filings links, derived margins/YoY/TTM",
            "data_used": {
                "tickers": tickers or None,
                "cik": cik,
                "quarters": quarters,
                "no_filings": no_filings,
                "offline": offline,
                "write_metrics": write_metrics,
                "retrieved_at": retrieved_at,
                "company_count": analyst["company_count"],
                "status": status,
                "partial": partial,
            },
            "unconfirmed": unconfirmed,
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "note": (
                "No buy/sell, fair value, or analyst-rating fields exist in facts.py. "
                "Blank margins are not zeros. Derived quarters and TTM are engine math."
            ),
            "tool": _tool_meta(result),
            "wrote": wrote,
            "fresh": True,
            "from_cache": False,
            "partial": partial,
            "status": status,
            "analyst": analyst,
        }
    )


def load_latest_analyst(
    *,
    root: Optional[Path] = None,
    symbol: Optional[str] = None,
) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    path = workspace_dir(root) / "analyst_latest.json"
    if not path.is_file():
        raise ToolAPIError(
            "missing_data",
            "trader/analyst_latest.json not found — run POST /api/analyst/research first",
            status_code=404,
        )
    doc = _load_json(path)
    if not isinstance(doc, dict):
        raise ToolAPIError("invalid_json", "analyst_latest.json has unexpected shape", status_code=422)

    tickers = [str(t).upper() for t in (doc.get("tickers") or []) if t]
    primary = str(doc.get("primary_symbol") or (tickers[0] if tickers else "")).upper() or None
    want: Optional[str] = None
    if symbol:
        want = normalize_symbol(symbol)
        artifact_set = set(tickers) | ({primary} if primary else set())
        if artifact_set and want not in artifact_set:
            raise ToolAPIError(
                "symbol_mismatch",
                f"latest analyst research is for {sorted(artifact_set)}, not {want}",
                status_code=409,
                details={"artifact_tickers": sorted(artifact_set), "requested": want},
            )

    analyst = doc.get("analyst") if isinstance(doc.get("analyst"), dict) else {}
    companies = analyst.get("companies") if isinstance(analyst.get("companies"), list) else []
    if want:
        companies = [
            c
            for c in companies
            if isinstance(c, dict) and str(c.get("ticker") or "").upper() == want
        ]

    retrieved_at = doc.get("retrieved_at")
    stale = False
    age_hours: Optional[float] = None
    dt = _parse_iso(retrieved_at)
    if dt:
        age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        stale = age_hours > STALE_AFTER_HOURS

    shaped = {
        **analyst,
        "companies": companies,
        "company_count": len(companies),
        "empty": len(companies) == 0,
        "retrieved_at": retrieved_at,
        "field_catalog": FIELD_CATALOG,
    }

    return sanitize_public_payload(
        {
            "what": "loaded trader/analyst_latest.json",
            "why": "prior company-analyst snapshot — not a new live SEC check",
            "data_used": {
                "path": ANALYST_LATEST_REL,
                "tickers": tickers,
                "primary_symbol": primary,
                "filter_symbol": want,
                "retrieved_at": retrieved_at,
                "exit_code": doc.get("exit_code"),
                "age_hours": round(age_hours, 3) if age_hours is not None else None,
                "stale_after_hours": STALE_AFTER_HOURS,
            },
            "unconfirmed": [
                "This is a cached snapshot from a previous research run",
                *(
                    [
                        f"Snapshot is older than {STALE_AFTER_HOURS:g}h — re-run company research for freshness"
                    ]
                    if stale
                    else []
                ),
                "Fundamentals do not alter technical entry/risk signals",
            ],
            "run_id": doc.get("run_id"),
            "input_fingerprint": doc.get("input_fingerprint"),
            "as_of": _utc_now(),
            "paper": True,
            "fresh": not stale,
            "from_cache": True,
            "stale": stale,
            "status": "stale_cache" if stale else "cached",
            "analyst": shaped,
            "options": doc.get("options"),
            "note": doc.get("note"),
        }
    )
