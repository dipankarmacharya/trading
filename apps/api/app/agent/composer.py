"""Beginner-friendly narration from authoritative tool/playbook results."""

from __future__ import annotations

import re
from typing import Any, Optional, Tuple


def _entry_payload_from_evidence(evidence: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    for ev in evidence or []:
        if ev.get("tool_registry_id") != "entry_check":
            continue
        res = ev.get("result") or {}
        if isinstance(res, dict) and isinstance(res.get("entry"), dict):
            return res["entry"]
    return None


def _fmt(v: Any) -> str:
    if v is None:
        return "unavailable"
    return str(v)


def required_orb_explanation_tokens(
    *,
    playbook_result: Optional[dict[str, Any]] = None,
    evidence: Optional[list[dict[str, Any]]] = None,
    calculated_values: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    """Evidence-backed tokens that an ORB/risk explanation must surface when present."""
    calc = dict(calculated_values or {})
    if playbook_result and isinstance(playbook_result.get("calculated_values"), dict):
        calc = {**playbook_result["calculated_values"], **calc}
    entry = _entry_payload_from_evidence(list(evidence or [])) or {}
    if playbook_result and not entry:
        entry = _entry_payload_from_evidence(list(playbook_result.get("evidence") or [])) or {}
    opening_range = (
        entry.get("opening_range") if isinstance(entry.get("opening_range"), dict) else {}
    )
    trigger = entry.get("trigger") if isinstance(entry.get("trigger"), dict) else {}

    tokens: dict[str, str] = {}
    high = calc.get("or_high", calc.get("opening_range_high", opening_range.get("high")))
    low = calc.get("or_low", calc.get("opening_range_low", opening_range.get("low")))
    trig_time = calc.get("trigger_time") or trigger.get("time") or trigger.get("close_time")
    if high is not None:
        tokens["opening_range_high"] = str(high)
    if low is not None:
        tokens["opening_range_low"] = str(low)
    if trig_time is not None:
        # Prefer a stable substring like "10:15" so "10:15 AM" / "10:15 ET" both match
        m = re.search(r"\d{1,2}:\d{2}", str(trig_time))
        tokens["trigger_time"] = m.group(0) if m else str(trig_time)
    return tokens


def draft_covers_orb_evidence(draft: str, required: dict[str, str]) -> bool:
    text = draft or ""
    if not required:
        return True
    for value in required.values():
        if value and value not in text:
            return False
    return True


def apply_orb_explanation_fallback(
    *,
    draft: str,
    symbol: str,
    mode: str,
    playbook_result: Optional[dict[str, Any]] = None,
    evidence: Optional[list[dict[str, Any]]] = None,
    calculated_values: Optional[dict[str, Any]] = None,
) -> Tuple[str, bool]:
    """Replace incomplete model prose with evidence-backed ORB/risk narration.

    Returns (markdown, used_fallback).
    """
    ev = list(evidence or [])
    pb = dict(playbook_result or {})
    if not pb.get("evidence") and ev:
        pb = {**pb, "evidence": ev}
    if calculated_values and not pb.get("calculated_values"):
        pb = {**pb, "calculated_values": dict(calculated_values)}
    if not pb.get("data_as_of") and ev:
        for item in ev:
            if item.get("data_as_of"):
                pb = {**pb, "data_as_of": item.get("data_as_of")}
                break

    required = required_orb_explanation_tokens(
        playbook_result=pb,
        evidence=ev or list(pb.get("evidence") or []),
        calculated_values=calculated_values or pb.get("calculated_values"),
    )
    if not required:
        return draft, False
    if draft_covers_orb_evidence(draft, required):
        return draft, False
    fallback = narrate_entry_risk_explanation(
        symbol=symbol or str(pb.get("symbol") or "SYMBOL"),
        playbook_result=pb,
        mode=mode,
    )
    return fallback, True


def narrate_entry_risk_explanation(
    *,
    symbol: str,
    playbook_result: dict[str, Any],
    mode: str,
) -> str:
    """Explain ORB trigger + planned risk arithmetic from engine evidence only."""
    calc = dict(playbook_result.get("calculated_values") or {})
    evidence = list(playbook_result.get("evidence") or [])
    entry = _entry_payload_from_evidence(evidence) or {}
    trigger = entry.get("trigger") if isinstance(entry.get("trigger"), dict) else {}
    opening_range = (
        entry.get("opening_range") if isinstance(entry.get("opening_range"), dict) else {}
    )

    entry_px = calc.get("entry")
    stop_px = calc.get("stop")
    shares = calc.get("shares")
    planned = calc.get("planned_risk_usd")
    target_px = calc.get("target")

    lines: list[str] = []
    lines.append(f"### Why the **{symbol}** entry conditions passed (engine evidence)")
    lines.append(
        f"Data mode: **{'historical fixture / classroom' if mode == 'offline_fixture' else mode}** "
        f"(as-of `{_fmt(playbook_result.get('data_as_of'))}`)."
    )
    lines.append("")

    setup = entry.get("setup") or "orb"
    lines.append(f"- Setup: `{setup}`")
    lines.append(f"- Entry engine status: `{_fmt(entry.get('status') or calc.get('entry_status'))}`")

    if opening_range:
        lines.append(
            f"- Opening range ({_fmt(opening_range.get('minutes'))} minutes): "
            f"high `{_fmt(opening_range.get('high'))}`, low `{_fmt(opening_range.get('low'))}`"
            + (
                ", complete"
                if opening_range.get("complete")
                else ""
            )
        )
    else:
        lines.append("- Opening range details: unavailable in evidence (not invented).")

    if trigger:
        lines.append(
            f"- Trigger: bar close at `{_fmt(trigger.get('time') or trigger.get('close_time'))}` "
            f"with trigger price `{_fmt(trigger.get('price'))}` "
            f"(close `{_fmt(trigger.get('close'))}`)."
        )
        if trigger.get("price") is not None and opening_range.get("high") is not None:
            try:
                if float(trigger["price"]) > float(opening_range["high"]):
                    lines.append(
                        "- Rule (ORB long): trigger price is above the opening-range high "
                        "on a qualifying closed bar — that is why status is `triggered`."
                    )
            except (TypeError, ValueError):
                pass
    else:
        lines.append("- Trigger details: unavailable in evidence (not invented).")

    lines.append("")
    lines.append("### How planned risk was calculated")
    if entry_px is not None and stop_px is not None and shares is not None:
        try:
            e = float(entry_px)
            s = float(stop_px)
            q = float(shares)
            independent = round((e - s) * q, 2)
            lines.append(
                f"- Planned stop-loss risk arithmetic check: "
                f"(`{e}` − `{s}`) × `{int(q) if q == int(q) else q}` = `{independent}`."
            )
            if planned is not None:
                try:
                    engine_risk = float(planned)
                    if abs(engine_risk - independent) <= 0.02:
                        lines.append(
                            f"- Engine planned risk USD `{engine_risk}` matches that arithmetic."
                        )
                    else:
                        lines.append(
                            f"- Engine reported planned risk USD `{engine_risk}` "
                            f"(independent check `{independent}` — report both; engine remains authoritative)."
                        )
                except (TypeError, ValueError):
                    lines.append(f"- Engine planned risk USD: `{planned}`.")
            if target_px is not None:
                lines.append(f"- Take-profit / target from exit engine: `{target_px}`.")
        except (TypeError, ValueError):
            lines.append("- Risk arithmetic unavailable — numeric fields missing or non-numeric.")
    else:
        lines.append(
            "- Cannot show risk arithmetic: entry/stop/shares missing from verified tool output."
        )

    lines.append("")
    lines.append(
        "**Important:** planned stop-loss risk is a **paper sizing figure** from the budget/risk tools. "
        "It is **not** a guaranteed execution loss, fill price, or live brokerage outcome."
    )
    if mode == "offline_fixture":
        lines.append(
            "This explanation uses the **historical classroom fixture**, not current market data."
        )
    return "\n".join(lines)


def narrate_playbook_result(result: dict[str, Any], *, mode: str) -> str:
    pb = result.get("playbook") or "research"
    status = result.get("status") or "CANNOT_VERIFY"
    symbol = result.get("symbol")
    lines: list[str] = []

    if pb == "stock_analysis":
        lines.append(f"I ran the stock analysis playbook for **{symbol}**.")
        lines.append(f"Engine status: `{status}`.")
        entry_st = result.get("entry_status")
        if entry_st:
            lines.append(f"Entry engine status: `{entry_st}`.")
        calc = result.get("calculated_values") or {}
        if calc.get("entry") is not None:
            lines.append(
                f"From the tools (not my estimate): entry `{calc.get('entry')}`, "
                f"stop `{calc.get('stop')}`, target `{calc.get('target')}`, "
                f"shares `{calc.get('shares')}`, planned risk USD `{calc.get('planned_risk_usd')}`."
            )
            if calc.get("fingerprint"):
                lines.append(f"Orders fingerprint: `{calc['fingerprint']}`.")
        elif status == "CONDITIONS_NOT_MET":
            lines.append(
                "No complete trade plan was produced — the entry engine did not provide "
                "a triggered plan for this clock, so I did not invent levels."
            )
        if result.get("risk_all_pass") is False:
            lines.append("Risk check did **not** pass (RISK_BLOCKED / blocked rules).")
        elif result.get("risk_all_pass") is True:
            lines.append(
                "Risk rules passed for this plan — that is **not** approval to submit an order."
            )
        if mode == "offline_fixture":
            lines.append(
                "Data mode is **historical fixture / classroom** — not current market evidence."
            )
        for w in (result.get("warnings") or [])[:5]:
            lines.append(f"Warning: {w}")
        return "\n".join(lines)

    if pb == "market_scan":
        hits = result.get("hit_count") or 0
        freshness = str(result.get("data_freshness_label") or "").upper()
        if not freshness:
            if result.get("data_mode") == "offline_fixture" or mode == "offline_fixture":
                freshness = "HISTORICAL"
            else:
                freshness = "DELAYED"
        as_of = result.get("data_as_of") or "n/a"
        source = result.get("scan_source") or result.get("source") or "n/a"
        lines.append("### Market scan summary")
        lines.append("")
        lines.append(
            f"**Conclusion:** Scanner finished with status `{status}` and found "
            f"**{hits}** chart-pattern match(es). These are research hits — "
            "not buy signals or current trade eligibility."
        )
        lines.append("")
        lines.append(
            f"**How recent is this?** Data mode **`{freshness}`** · source `{source}` · "
            f"observation as-of **`{as_of}`** · "
            f"source_type `{result.get('source_type') or 'n/a'}` · "
            f"freshness_class `{result.get('freshness_class') or 'n/a'}`."
        )
        if freshness == "HISTORICAL":
            lines.append(
                "This run used a **historical / classroom fixture**, not present-day "
                "market prices."
            )
        elif freshness == "DELAYED":
            lines.append(
                "This is **delayed** market data (typically last available session close "
                "from Yahoo) — not NBBO / not a live trading feed. Known reporting delay: "
                "end-of-day / vendor delay; exact exchange latency is unknown."
            )
        else:
            lines.append(
                "Labeled CURRENT only when tool evidence reports realtime freshness — "
                "still research-only."
            )
        lines.append(
            "Original scanner filter rules were evaluated by the allowlisted scanner tool "
            f"(`{result.get('mode')}` mode). Results **cannot** by themselves authorize "
            "current trading."
        )
        if result.get("warnings"):
            for w in (result.get("warnings") or [])[:3]:
                lines.append(f"Warning: {w}")
        return "\n".join(lines)

    if pb == "market_research_workflow":
        summary = result.get("summary_markdown")
        if isinstance(summary, str) and summary.strip():
            return summary.strip()
        # Fallback if voice helpers were not applied
        from .research_workflow import build_concise_summary_markdown

        return build_concise_summary_markdown(result)

    if pb == "research_summary":
        lines.append(f"Research summary for **{symbol or 'desk'}** (context only).")
        sections = result.get("sections") or {}
        for name, sec in sections.items():
            ok = sec.get("ok")
            supports = sec.get("supports") or ""
            lines.append(f"- {name}: {'ok' if ok else 'failed'} — {supports}")
        if status == "PARTIAL" or result.get("request_complete") is False:
            failed = [
                name
                for name, sec in sections.items()
                if isinstance(sec, dict) and not sec.get("ok")
            ]
            lines.append(
                f"Request status: `PARTIAL` — completed some research legs"
                + (f" but not: {', '.join(failed)}" if failed else "")
                + ". This is **not** a fully verified research completion."
            )
        lines.append("News/SEC/congress are **not** automatic trade signals.")
        return "\n".join(lines)

    if pb == "diagnostics":
        lines.append(f"Diagnostics status: `{status}`.")
        lines.append("Health, workspace, and tool list were inspected (no shell access).")
        return "\n".join(lines)

    if pb == "account_ticket_explain":
        lines.append("Read-only ticket/account explanation.")
        lines.append(result.get("note") or "")
        lines.append(f"Status: `{status}`.")
        return "\n".join(lines)

    lines.append(f"Completed `{pb}` with status `{status}`.")
    return "\n".join(lines)


def narrate_cannot_verify_symbol(
    *,
    symbol: str,
    mode: str,
    error_message: Optional[str] = None,
) -> str:
    lines = [
        f"I cannot complete analysis for **{symbol}** with the current session data.",
        "Status: `CANNOT_VERIFY`.",
        f"Requested symbol: `{symbol}`.",
        f"Session data mode: `{mode}`.",
    ]
    if mode == "offline_fixture":
        lines.append(
            "Offline classroom mode is only wired with an automatic fixture path for **TSLA**. "
            "No NVDA (or other) classroom fixture is auto-selected, so I will not invent levels "
            "and I will not reuse another symbol's numbers."
        )
    if error_message:
        lines.append(f"Tool/playbook detail: {error_message}")
    lines.append("Provide an explicit offline fixture path for this symbol, or switch to live research.")
    return "\n".join(lines)


def narrate_tool_result(tool_id: str, data: dict[str, Any], *, ok: bool, error: Optional[str]) -> str:
    if not ok:
        return (
            f"Tool `{tool_id}` did not succeed. "
            f"{error or 'See structured errors.'} "
            "I will not invent a replacement result."
        )
    if tool_id == "timemachine_latest":
        return (
            f"Time Machine latest snapshot for the requested symbol was retrieved. "
            f"Treat Monte Carlo paths as simulations, not historical win rates. "
            f"Payload keys: {', '.join(list(data.keys())[:8]) or '(empty)'}."
        )
    return f"Tool `{tool_id}` completed successfully."
