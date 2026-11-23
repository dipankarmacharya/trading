"""Deterministic research playbooks (Phase 6.1 — no LLM)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from .adapters import invoke_tool
from .evidence import assert_symbol_match
from .permissions import AgentPermissionError
from .types import ResearchStatus, ToolInvokeResult


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[4]
    / "engine"
    / "day-trader-skill"
    / "tests"
    / "fixtures"
)
ENTRY_FIXTURE = FIXTURE_ROOT / "trader-entry" / "TSLA-2026-10-19-5m.json"
DAILY_FIXTURE = FIXTURE_ROOT / "trader-scanner" / "daily-spark-2026-10-19.json"
NEWS_OFFLINE = FIXTURE_ROOT / "trader-news"
ANALYST_OFFLINE = FIXTURE_ROOT / "trader-analyst"

# Canonical Oct 19 2026 classroom reel (fixture only — never live defaults)
TSLA_FIXTURE_EXPECT = {
    "entry": 364.18,
    "stop": 358.32,
    "target": 370.04,
    "shares": 8,
    "planned_risk_usd": 46.88,
    "fingerprint": "c38dc9bf3e621b26",
}


def _ev_list(results: list[ToolInvokeResult]) -> list[dict[str, Any]]:
    return [r.evidence.model_dump() for r in results]


def _status_from_chain(
    *,
    entry_status: Optional[str],
    risk_all_pass: Optional[bool],
    had_tool_error: bool,
    incomplete: bool,
) -> ResearchStatus:
    if had_tool_error:
        return ResearchStatus.TOOL_ERROR
    if incomplete:
        return ResearchStatus.CANNOT_VERIFY
    if risk_all_pass is False:
        return ResearchStatus.RISK_BLOCKED
    if entry_status == "triggered" and risk_all_pass is True:
        return ResearchStatus.CONDITIONS_MET
    if entry_status in {"waiting", "expired"} or risk_all_pass is True:
        return ResearchStatus.CONDITIONS_NOT_MET
    return ResearchStatus.CANNOT_VERIFY


def playbook_market_scan(params: dict[str, Any]) -> dict[str, Any]:
    """A. Market scan — daily or orb."""
    mode = str(params.get("mode") or "daily").lower()
    if mode not in {"daily", "orb"}:
        raise AgentPermissionError("invalid_input", "mode must be daily|orb")
    offline = params.get("offline")
    if params.get("data_mode") == "offline_fixture" and not offline:
        offline = str(DAILY_FIXTURE)
    tool_id = "scanner_daily" if mode == "daily" else "scanner_orb"
    invoke_params = {
        "symbols": params.get("symbols"),
        "offline": offline,
        "now": params.get("now"),
        "limit": params.get("limit"),
        "min_price": params.get("min_price"),
        "min_volume": params.get("min_volume"),
        "no_write": bool(params.get("no_write", False)),
        "at": params.get("at"),
        "or_minutes": params.get("or_minutes"),
        "max_confirm": params.get("max_confirm"),
        "wait": True,
        "timeout_sec": float(params.get("timeout_sec") or 180),
    }
    invoke_params = {k: v for k, v in invoke_params.items() if v is not None}
    result = invoke_tool(tool_id, invoke_params)
    scan = (result.data or {}).get("scan") if result.ok else None
    hits = scan.get("hits") if isinstance(scan, dict) else []
    status = (
        ResearchStatus.TOOL_ERROR
        if not result.ok
        else ResearchStatus.CONDITIONS_MET
        if hits
        else ResearchStatus.CONDITIONS_NOT_MET
    )
    data_mode = params.get("data_mode")
    if not data_mode:
        data_mode = "offline_fixture" if offline else "live_research"
    # Provenance from tool evidence (never upgrade delayed → current)
    ev = result.evidence
    freshness_raw = getattr(ev, "freshness_class", None)
    if hasattr(freshness_raw, "value"):
        freshness_raw = freshness_raw.value
    freshness_class = str(freshness_raw or "").lower()
    source_type = getattr(ev, "source_type", None)
    if hasattr(source_type, "value"):
        source_type = source_type.value
    source_type_s = str(source_type or "").lower()
    if data_mode == "offline_fixture" or "fixture" in freshness_class:
        data_freshness_label = "HISTORICAL"
        scan_source = "daily_spark_fixture" if mode == "daily" and offline else "fixture"
    elif "delay" in freshness_class or "delay" in source_type_s or "yahoo" in source_type_s:
        data_freshness_label = "DELAYED"
        scan_source = str((scan or {}).get("source") or "yahoo_delayed")
    elif freshness_class in {"current", "realtime", "real_time", "live"}:
        data_freshness_label = "CURRENT"
        scan_source = str((scan or {}).get("source") or "scanner")
    else:
        data_freshness_label = "DELAYED" if data_mode == "live_research" else "HISTORICAL"
        scan_source = str((scan or {}).get("source") or ("scanner" if data_mode == "live_research" else "fixture"))
    return {
        "playbook": "market_scan",
        "status": status.value,
        "mode": mode,
        "data_mode": data_mode,
        "requested_data_mode": params.get("requested_data_mode") or data_mode,
        "hit_count": len(hits) if isinstance(hits, list) else 0,
        "hits": hits if isinstance(hits, list) else [],
        "partial": bool((result.data or {}).get("partial")),
        "zero_matches": bool((result.data or {}).get("zero_matches")),
        "data_as_of": result.evidence.data_as_of,
        "freshness_class": freshness_class or None,
        "data_freshness_label": data_freshness_label,
        "scan_source": scan_source,
        "source_type": source_type_s or None,
        "warnings": result.evidence.warnings,
        "errors": result.evidence.errors,
        "evidence": _ev_list([result]),
        "calculated_values": result.evidence.calculated_values,
        "note": "Scanner matches are chart-rule hits, not buy signals.",
    }


def playbook_stock_analysis(params: dict[str, Any]) -> dict[str, Any]:
    """B. Single-stock analysis — entry → exit → size → risk (+ optional chart/TM)."""
    symbol = str(params.get("symbol") or "").strip().upper()
    if not symbol:
        raise AgentPermissionError("invalid_input", "symbol required")
    now = params.get("now") or "2026-10-19 10:15"
    offline = params.get("offline")
    data_mode = params.get("data_mode") or ("offline_fixture" if offline else None)
    if data_mode == "offline_fixture" and not offline:
        if symbol != "TSLA":
            raise AgentPermissionError(
                "cannot_verify",
                "offline_fixture stock_analysis without explicit offline path "
                "is only wired for TSLA classroom reel",
            )
        offline = str(ENTRY_FIXTURE)

    results: list[ToolInvokeResult] = []
    errors: list[str] = []
    incomplete = False

    # 1) Entry
    entry_res = invoke_tool(
        "entry_check",
        {
            "symbol": symbol,
            "offline": offline,
            "now": now,
            "write": True,
            "setup": params.get("setup") or "orb",
        },
    )
    results.append(entry_res)
    if not entry_res.ok:
        return {
            "playbook": "stock_analysis",
            "status": ResearchStatus.TOOL_ERROR.value,
            "symbol": symbol,
            "evidence": _ev_list(results),
            "errors": [entry_res.error_message or "entry failed"],
            "note": "Stopped — will not invent a plan without entry engine output.",
        }

    entry = (entry_res.data or {}).get("entry") or {}
    entry_status = entry.get("status")
    trigger = entry.get("trigger") if isinstance(entry.get("trigger"), dict) else {}
    opening_range = (
        entry.get("opening_range") if isinstance(entry.get("opening_range"), dict) else {}
    )

    # Gate: only build plan when triggered (or explicit allow_waiting_plan)
    if entry_status != "triggered" and not params.get("allow_plan_without_trigger"):
        return {
            "playbook": "stock_analysis",
            "status": ResearchStatus.CONDITIONS_NOT_MET.value,
            "symbol": symbol,
            "entry_status": entry_status,
            "evidence": _ev_list(results),
            "calculated_values": entry_res.evidence.calculated_values,
            "note": "Entry engine did not report triggered — no manufactured plan/size/risk.",
            "data_mode": entry_res.evidence.actual_data_mode,
            "data_as_of": now,
        }

    entry_px = trigger.get("price")
    or_high = opening_range.get("high")
    or_low = opening_range.get("low")
    if entry_px is None:
        incomplete = True
        errors.append("missing trigger price")
        return {
            "playbook": "stock_analysis",
            "status": ResearchStatus.CANNOT_VERIFY.value,
            "symbol": symbol,
            "evidence": _ev_list(results),
            "errors": errors,
        }

    # 2) Exit plan from engine levels
    exit_res = invoke_tool(
        "exit_plan",
        {
            "symbol": symbol,
            "entry": entry_px,
            "or_high": or_high,
            "or_low": or_low,
            "stop": params.get("stop") or "or-mid",
            "target": params.get("target") or "1R",
            "now": now,
            "write": True,
            "actual_data_mode": entry_res.evidence.actual_data_mode,
        },
    )
    results.append(exit_res)
    if not exit_res.ok:
        return {
            "playbook": "stock_analysis",
            "status": ResearchStatus.TOOL_ERROR.value,
            "symbol": symbol,
            "evidence": _ev_list(results),
            "errors": [exit_res.error_message or "exit failed"],
        }
    plan = (exit_res.data or {}).get("plan") or {}
    assert_symbol_match(symbol, plan.get("symbol"), ctx="stock_analysis.plan")

    # 3) Budget
    budget_res = invoke_tool(
        "budget_size",
        {"symbol": symbol, "now": now, "write": True},
    )
    results.append(budget_res)
    if not budget_res.ok:
        return {
            "playbook": "stock_analysis",
            "status": ResearchStatus.TOOL_ERROR.value,
            "symbol": symbol,
            "evidence": _ev_list(results),
            "errors": [budget_res.error_message or "budget failed"],
            "plan": plan,
        }

    # 4) Risk
    risk_res = invoke_tool(
        "risk_check",
        {"symbol": symbol, "now": now, "no_write": False},
    )
    results.append(risk_res)
    risk_all_pass = None
    fingerprint = None
    if risk_res.ok:
        risk_all_pass = risk_res.evidence.calculated_values.get("all_pass")
        fingerprint = risk_res.evidence.calculated_values.get("fingerprint")
        # dig deeper in result if needed
        risk_doc = (risk_res.data or {}).get("risk") or {}
        if risk_all_pass is None and isinstance(risk_doc, dict):
            summary = risk_doc.get("summary") or {}
            if isinstance(summary, dict):
                risk_all_pass = summary.get("all_pass")
        if fingerprint is None:
            fingerprint = _find_fingerprint(risk_res.data)

    # 5) Optional chart (read-only)
    if params.get("include_chart", True) and offline:
        chart_res = invoke_tool(
            "charts_get",
            {
                "symbol": symbol,
                "offline": offline,
                "interval": "5m",
                "include_overlays": True,
            },
        )
        results.append(chart_res)

    # 6) Optional TM latest only (full 10k run opt-in)
    if params.get("include_timemachine_run"):
        tm = invoke_tool(
            "timemachine_run",
            {
                "symbol": symbol,
                "offline": params.get("tm_offline"),
                "now": params.get("tm_now") or "2026-10-19 10:50",
                "replays": int(params.get("replays") or 100),
                "seed": 19,
                "write": True,
                "wait": True,
                "timeout_sec": float(params.get("tm_timeout_sec") or 120),
            },
        )
        results.append(tm)
        if not tm.ok:
            errors.append(tm.error_message or "timemachine failed")

    status = _status_from_chain(
        entry_status=entry_status,
        risk_all_pass=bool(risk_all_pass) if risk_all_pass is not None else None,
        had_tool_error=any(not r.ok for r in results),
        incomplete=incomplete or risk_all_pass is None,
    )
    # Fix: when risk_all_pass is None after successful risk call missing field → CANNOT_VERIFY
    if risk_res.ok and risk_all_pass is None:
        status = ResearchStatus.CANNOT_VERIFY

    labeled = ((budget_res.data or {}).get("budget") or {}).get("labeled") or {}
    calculated = {
        "entry": plan.get("entry", entry_px),
        "stop": plan.get("stop"),
        "target": plan.get("target"),
        "shares": labeled.get("shares"),
        "planned_risk_usd": labeled.get("planned_risk_usd"),
        "fingerprint": fingerprint,
        "entry_status": entry_status,
        "risk_all_pass": risk_all_pass,
        # ORB pedagogy fields — keep in calculated_values so hosted digests retain them
        "or_high": or_high if or_high is not None else opening_range.get("high"),
        "or_low": or_low if or_low is not None else opening_range.get("low"),
        "opening_range_high": opening_range.get("high"),
        "opening_range_low": opening_range.get("low"),
        "opening_range_minutes": opening_range.get("minutes"),
        "trigger_time": trigger.get("time") or trigger.get("close_time"),
        "trigger_price": trigger.get("price") or entry_px,
        "setup": entry.get("setup") or params.get("setup") or "orb",
    }

    verification = []
    if params.get("verify_tsla_fixture") and symbol == "TSLA":
        verification = _verify_tsla_fixture(results, calculated)

    return {
        "playbook": "stock_analysis",
        "status": status.value,
        "symbol": symbol,
        "data_mode": entry_res.evidence.actual_data_mode,
        "requested_data_mode": data_mode or entry_res.evidence.requested_data_mode,
        "data_as_of": now,
        "market_session_date": now[:10],
        "entry_status": entry_status,
        "plan": {
            "entry": plan.get("entry"),
            "stop": plan.get("stop"),
            "target": plan.get("target"),
            "risk_per_share": plan.get("risk_per_share"),
            "stop_rule": plan.get("stop_rule"),
            "flat_by": plan.get("flat_by"),
        },
        "sizing": {
            "shares": labeled.get("shares"),
            "planned_risk_usd": labeled.get("planned_risk_usd"),
            "notional_usd": labeled.get("notional_usd"),
        },
        "risk_all_pass": risk_all_pass,
        "fingerprint": fingerprint,
        "calculated_values": calculated,
        "fixture_verification": verification,
        "warnings": [w for r in results for w in r.evidence.warnings],
        "errors": errors + [e for r in results for e in r.evidence.errors],
        "evidence": _ev_list(results),
        "note": (
            "Statuses are engine-grounded. CONDITIONS_MET ≠ authorization to trade. "
            "Risk PASS ≠ ticket approve. Fixture values are not current market."
        ),
    }


def _find_fingerprint(data: Any) -> Optional[str]:
    if not isinstance(data, dict):
        return None
    risk = data.get("risk")
    if isinstance(risk, dict):
        summary = risk.get("summary") if isinstance(risk.get("summary"), dict) else {}
        for v in summary.get("verdicts") or []:
            if isinstance(v, dict) and isinstance(v.get("fingerprint"), str):
                return v["fingerprint"]
        upstream = risk.get("upstream") if isinstance(risk.get("upstream"), dict) else {}
        for r in upstream.get("results") or []:
            if isinstance(r, dict) and isinstance(r.get("fingerprint"), str):
                return r["fingerprint"]
    return None


def _verify_tsla_fixture(
    results: list[ToolInvokeResult],
    calculated: dict[str, Any],
) -> list[dict[str, Any]]:
    checks = []
    expect = TSLA_FIXTURE_EXPECT
    for key, exp in expect.items():
        if key == "fingerprint":
            # soft-check: include if present
            act = calculated.get("fingerprint")
            checks.append(
                {
                    "field": key,
                    "expected": exp,
                    "actual": act,
                    "ok": act == exp if act is not None else False,
                    "note": "fingerprint from risk/orders when available",
                }
            )
            continue
        act = calculated.get(key)
        ok = act == exp
        if isinstance(exp, float) and isinstance(act, (int, float)):
            ok = abs(float(act) - float(exp)) < 1e-9
        checks.append({"field": key, "expected": exp, "actual": act, "ok": ok})
    return checks


def playbook_research_summary(params: dict[str, Any]) -> dict[str, Any]:
    """C. News / analyst / congress — context only."""
    symbol = str(params.get("symbol") or "").strip().upper() or None
    results: list[ToolInvokeResult] = []
    sections: dict[str, Any] = {}

    if params.get("include_news", True) and symbol:
        offline = params.get("news_offline")
        if params.get("data_mode") == "offline_fixture" and not offline and NEWS_OFFLINE.is_dir():
            offline = str(NEWS_OFFLINE)
        r = invoke_tool(
            "news_check",
            {
                "symbol": symbol,
                "offline": offline,
                "now": params.get("now"),
                "persist": False,
                "dry_run": True,
            },
        )
        results.append(r)
        sections["news"] = {
            "ok": r.ok,
            "supports": "Yahoo headlines + SEC 8-Ks; feed ticker ≠ verified subject",
            "is_trade_signal": False,
            "data": r.data if r.ok else {"error": r.error_message},
            "evidence_id": r.evidence.evidence_id,
        }

    if params.get("include_analyst", True) and symbol:
        offline = params.get("analyst_offline")
        if params.get("data_mode") == "offline_fixture" and not offline and ANALYST_OFFLINE.is_dir():
            offline = str(ANALYST_OFFLINE)
        r = invoke_tool(
            "analyst_research",
            {
                "symbol": symbol,
                "offline": offline,
                "persist": False,
                "quarters": params.get("quarters") or 4,
            },
        )
        results.append(r)
        sections["analyst"] = {
            "ok": r.ok,
            "supports": "SEC XBRL facts; no ratings/fair value",
            "is_trade_signal": False,
            "data": r.data if r.ok else {"error": r.error_message},
            "evidence_id": r.evidence.evidence_id,
        }

    if params.get("include_congress", False):
        r = invoke_tool(
            "congress_research",
            {
                "offline": params.get("congress_offline"),
                "member": params.get("member"),
                "year": params.get("year"),
                "persist": False,
            },
        )
        results.append(r)
        sections["congress"] = {
            "ok": r.ok,
            "supports": "House PTR disclosures; amounts are ranges",
            "is_trade_signal": False,
            "data": r.data if r.ok else {"error": r.error_message},
            "evidence_id": r.evidence.evidence_id,
        }

    any_ok = any(r.ok for r in results)
    any_error = any(not r.ok for r in results)
    # Request completeness: every requested sub-leg must succeed. A transport-level
    # playbook invoke is not enough for CONDITIONS_MET / verified eligibility.
    if not results:
        status = ResearchStatus.CANNOT_VERIFY.value
    elif any_error and not any_ok:
        status = ResearchStatus.TOOL_ERROR.value
    elif any_error and any_ok:
        status = ResearchStatus.PARTIAL.value
    else:
        status = ResearchStatus.CONDITIONS_MET.value
    return {
        "playbook": "research_summary",
        "status": status,
        "symbol": symbol,
        "sections": sections,
        "section_ok": {k: bool(v.get("ok")) for k, v in sections.items()},
        "request_complete": bool(results) and not any_error,
        "evidence": _ev_list(results),
        "note": "Research context only — never treated as automatic trade signals.",
        # Desk verification: partial / failed sub-legs are never "verified complete".
        "force_unverified": bool(any_error or not results),
    }


def playbook_diagnostics(params: dict[str, Any]) -> dict[str, Any]:
    """D. System diagnostics — read-only."""
    results = [
        invoke_tool("health_get", {}),
        invoke_tool("workspace_get", {}),
        invoke_tool("tools_list", {}),
        invoke_tool("history_runs", {"limit": int(params.get("limit") or 10)}),
        invoke_tool("history_scans", {"limit": int(params.get("limit") or 5)}),
    ]
    if params.get("job_id"):
        results.append(invoke_tool("job_get", {"job_id": params["job_id"]}))
    return {
        "playbook": "diagnostics",
        "status": ResearchStatus.CONDITIONS_MET.value
        if all(r.ok for r in results[:3])
        else ResearchStatus.TOOL_ERROR.value,
        "evidence": _ev_list(results),
        "health": results[0].data,
        "workspace": results[1].data,
        "tools": results[2].data,
        "note": "No shell access. Errors come from structured API/tool envelopes.",
    }


def playbook_account_ticket_explain(params: dict[str, Any]) -> dict[str, Any]:
    """E. Read-only tickets + mock broker explanation."""
    hist = bool(params.get("historical_simulation", False))
    results = [
        invoke_tool("broker_status", {}),
        invoke_tool(
            "tickets_preview",
            {k: v for k, v in {
                "symbol": params.get("symbol"),
                "now": params.get("now"),
            }.items() if v is not None},
        ),
        invoke_tool("broker_mock_account_get", {"historical_simulation": hist}),
        invoke_tool("broker_mock_journal_get", {"historical_simulation": hist}),
    ]
    return {
        "playbook": "account_ticket_explain",
        "status": ResearchStatus.CONDITIONS_MET.value,
        "historical_simulation": hist,
        "broker_status": results[0].data,
        "tickets": results[1].data if results[1].ok else {"error": results[1].error_message},
        "mock_account": results[2].data,
        "mock_journal": results[3].data,
        "evidence": _ev_list(results),
        "note": (
            "Read-only. Approve/submit/cancel/fill are prohibited. "
            f"Ledger mode historical_simulation={hist}."
        ),
    }


def playbook_market_research_workflow(params: dict[str, Any]) -> dict[str, Any]:
    """F. Scan → select ≤3 → isolated per-symbol analysis (Phase 7.2B)."""
    from .research_workflow import playbook_market_research_workflow as _impl

    return _impl(params)


PLAYBOOKS = {
    "market_scan": playbook_market_scan,
    "stock_analysis": playbook_stock_analysis,
    "research_summary": playbook_research_summary,
    "diagnostics": playbook_diagnostics,
    "account_ticket_explain": playbook_account_ticket_explain,
    "market_research_workflow": playbook_market_research_workflow,
}


def run_playbook(name: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    if name not in PLAYBOOKS:
        raise AgentPermissionError("unknown_playbook", f"Unknown playbook {name!r}")
    return PLAYBOOKS[name](dict(params or {}))
