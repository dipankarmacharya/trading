"""Paper order preview validation (Phase 5.2).

Combines original-engine ticket decision + risk fingerprint with broker
capability / buying-power checks. Never submits. Never treats local yes as
brokerage authorization.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from ..errors import ToolAPIError
from ..paths import repo_root
from ..security import normalize_symbol, safe_resolve_path
from ..tickets_api import tickets_show
from .adapter import BrokerAdapter
from .factory import get_broker_adapter
from .state_store import make_idempotency_key, upsert_prepared
from .types import AppOrderState, OrderPreviewRequest


def _ny_today() -> str:
    try:
        return datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _risk_meta(root: Path, risk_rel: str = "trader/state/risk.json") -> dict[str, Any]:
    path = Path(safe_resolve_path(root, risk_rel, label="risk", must_exist=False) or root / risk_rel)
    doc = _load_json(path)
    if not isinstance(doc, dict):
        return {"exists": False}
    fps = []
    by_fp: dict[str, dict] = {}
    for r in doc.get("results") or []:
        if isinstance(r, dict) and r.get("fingerprint"):
            fp = str(r["fingerprint"])
            fps.append(fp)
            by_fp[fp] = r
    return {
        "exists": True,
        "date": doc.get("date"),
        "pass": doc.get("pass"),
        "now_new_york": doc.get("now_new_york"),
        "checked_at": doc.get("checked_at"),
        "fingerprints": fps,
        "by_fp": by_fp,
    }


def _approved_today(
    root: Path,
    fingerprint: str,
    today: str,
    *,
    state_rel: str = "trader/state/broker.json",
) -> Optional[dict[str, Any]]:
    path = Path(
        safe_resolve_path(root, state_rel, label="broker_state", must_exist=False)
        or root / state_rel
    )
    doc = _load_json(path)
    if not isinstance(doc, dict):
        return None
    latest = None
    for rec in doc.get("orders") or []:
        if not isinstance(rec, dict):
            continue
        if rec.get("fingerprint") != fingerprint:
            continue
        day = str(rec.get("date") or str(rec.get("at", ""))[:10])
        if day != today:
            continue
        latest = rec
    if latest and latest.get("status") == "approved":
        return latest
    return None


def build_order_preview(
    options: dict[str, Any],
    *,
    root: Optional[Path] = None,
    adapter: Optional[BrokerAdapter] = None,
) -> dict[str, Any]:
    """Full eligibility preview — persist prepared row optionally."""
    root = (root or repo_root()).resolve()
    adapter = adapter or get_broker_adapter()
    real_today = _ny_today()
    # Preview must use real market clock for risk day — reject pinned fixture for eligibility
    pin_now = options.get("now")
    pin_today = options.get("today")
    clock_pinned = bool(pin_now or pin_today)

    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    index = options.get("index")
    try:
        index_i = int(index) if index is not None else 1
    except (TypeError, ValueError) as exc:
        raise ToolAPIError("invalid_option", "index must be an integer", status_code=400) from exc

    # Ticket show under real clock for live eligibility; also fetch pinned for diagnostics
    show_opts: dict[str, Any] = {
        "index": index_i,
        "symbol": filter_sym,
        "persist": False,
        "timeout_sec": options.get("timeout_sec"),
    }
    live_show = tickets_show(show_opts, root=root)
    live_tickets = live_show.get("tickets", {}).get("tickets") or []
    ticket = next((t for t in live_tickets if t.get("index") == index_i), None)
    if not ticket and live_tickets:
        ticket = live_tickets[0]
    if not ticket:
        raise ToolAPIError("not_found", "no ticket available for preview", status_code=404)

    if filter_sym and ticket.get("symbol") != filter_sym:
        raise ToolAPIError(
            "symbol_mismatch",
            f"ticket symbol {ticket.get('symbol')} != {filter_sym}",
            status_code=409,
        )

    fp = str(ticket.get("fingerprint") or "")
    tool_input = ticket.get("tool_input") if isinstance(ticket.get("tool_input"), dict) else {}
    risk = _risk_meta(root)
    blocked: list[str] = []
    warnings: list[str] = []

    # 1–4. Ticket approval + current-day risk + fingerprint + reject historical fixture
    if ticket.get("historical_fixture") or ticket.get("lifecycle") == "historical_fixture_ready":
        blocked.append("HISTORICAL FIXTURE READY is not eligible for paper broker submission")
    if clock_pinned:
        blocked.append("pinned --now/--today is not allowed for live paper eligibility (fixture clock)")
    if ticket.get("live_ready"):
        warnings.append("engine live_ready under real clock — still requires broker checks")
    if not ticket.get("ready") and not ticket.get("historical_fixture"):
        # under real clock not ready
        blocked.append(f"original ticket not READY: {ticket.get('status')}")

    risk_date = risk.get("date")
    if not risk.get("exists"):
        blocked.append("risk.json missing — run check.py / POST /api/risk/check")
    elif str(risk_date) != real_today:
        blocked.append(
            f"stale risk: risk.date={risk_date} ≠ real NY today {real_today}"
        )
    elif not risk.get("pass"):
        blocked.append("risk check is not PASS")

    risk_row = (risk.get("by_fp") or {}).get(fp) if fp else None
    fingerprint_match = bool(fp and fp in (risk.get("fingerprints") or []))
    if not fingerprint_match:
        blocked.append("risk fingerprint does not match proposed order")
    elif risk_row and str(risk_row.get("verdict") or "").upper() != "PASS":
        blocked.append(f"risk verdict for fingerprint is {risk_row.get('verdict')}")

    approved = _approved_today(root, fp, real_today) if fp else None
    # Historical fixture approvals are on fixture day — not real_today
    approved_fixture = None
    if not approved and fp and clock_pinned:
        # diagnostic only
        pass
    if not approved:
        # Also check approval on risk_date for messaging
        if fp and risk_date:
            approved_fixture = _approved_today(root, fp, str(risk_date))
        blocked.append(
            "no explicit ticket approval for this fingerprint on real NY today "
            f"({real_today}) — local fixture yes is not brokerage authorization"
        )

    # 5. Quantity / direction / type / brackets
    qty = tool_input.get("qty")
    side = tool_input.get("side")
    otype = tool_input.get("type")
    tif = tool_input.get("time_in_force")
    oclass = tool_input.get("order_class")
    tp = tool_input.get("take_profit_limit_price")
    sl = tool_input.get("stop_loss_stop_price")
    if not qty or not side or not otype:
        blocked.append("incomplete tool_input (qty/side/type)")
    if oclass == "bracket" and (not tp or not sl):
        blocked.append("bracket order missing take_profit or stop_loss")

    # Distinguish engine vs broker acceptance
    engine_ok = (
        bool(ticket.get("ready"))
        and not ticket.get("historical_fixture")
        and fingerprint_match
        and str(risk_date) == real_today
        and bool(risk.get("pass"))
        and approved is not None
    )

    order_req = OrderPreviewRequest(
        symbol=str(ticket.get("symbol") or ""),
        side=str(side or ""),
        qty=str(qty or ""),
        type=str(otype or "market"),
        time_in_force=str(tif or "day"),
        order_class=str(oclass) if oclass else None,
        take_profit_limit_price=str(tp) if tp is not None else None,
        stop_loss_stop_price=str(sl) if sl is not None else None,
        client_order_id=options.get("client_order_id"),
        fingerprint=fp,
    )

    broker_status = adapter.status()
    broker_preview = adapter.preview_order(order_req)
    if not broker_preview.supported:
        blocked.extend(broker_preview.reasons or ["provider does not support this order shape"])
    elif broker_preview.reasons:
        blocked.extend(list(broker_preview.reasons))
    if broker_preview.buying_power_ok is False:
        if "buying_power" not in " ".join(blocked):
            blocked.append("buying power check failed")

    # Duplicate / prior submission via app state
    account_id = broker_status.account_id or "unknown"
    idem = make_idempotency_key(fingerprint=fp or "none", account_id=account_id, day=real_today)
    from .state_store import get_by_idempotency

    prior = get_by_idempotency(root, idem)
    if prior and prior.get("state") in {
        AppOrderState.SUBMISSION_PENDING.value,
        AppOrderState.BROKER_ACCEPTED.value,
        AppOrderState.PARTIALLY_FILLED.value,
        AppOrderState.FILLED.value,
        AppOrderState.UNKNOWN_RECONCILE.value,
    }:
        blocked.append(f"duplicate idempotency key already in state {prior.get('state')}")

    eligible = engine_ok and broker_preview.eligible and not blocked
    # Engine ok already implies many blocked empty — but blocked list is source of truth
    if blocked:
        eligible = False

    persist = bool(options.get("persist", True))
    app_row = None
    if persist and fp:
        state = AppOrderState.LOCALLY_APPROVED if approved else AppOrderState.LOCAL_PREPARED
        if ticket.get("historical_fixture"):
            state = AppOrderState.LOCAL_PREPARED
        try:
            app_row = upsert_prepared(
                root,
                fingerprint=fp,
                symbol=str(ticket.get("symbol") or ""),
                account_id=account_id,
                day=real_today,
                tool_input=tool_input,
                ticket_approved=bool(approved),
                risk_pass=bool(risk.get("pass") and str(risk_date) == real_today),
                state=state,
                notes=list(blocked)[:12],
            )
        except ToolAPIError:
            raise

    return {
        "schema": "traderos.broker_order_preview.v1",
        "as_of": _utc_now(),
        "eligible_for_future_submission": eligible,
        "submission_enabled": False,
        "phase": "5.2",
        "blocked_reasons": blocked,
        "warnings": warnings + list(broker_preview.warnings or []),
        "clock": {
            "real_today_ny": real_today,
            "clock_pinned": clock_pinned,
            "risk_date": risk_date,
        },
        "ticket": {
            "index": ticket.get("index"),
            "symbol": ticket.get("symbol"),
            "ready": ticket.get("ready"),
            "live_ready": ticket.get("live_ready"),
            "historical_fixture": ticket.get("historical_fixture"),
            "status": ticket.get("status"),
            "status_display": ticket.get("status_display"),
            "fingerprint": fp,
            "qty": ticket.get("qty"),
            "entry": ticket.get("entry"),
            "stop": ticket.get("stop"),
            "target": ticket.get("target"),
            "max_loss": ticket.get("max_loss"),
            "tool_input": tool_input,
        },
        "engine_risk": {
            "accepted": engine_ok,
            "risk_pass": bool(risk.get("pass")),
            "risk_date": risk_date,
            "fingerprint_match": fingerprint_match,
            "approved_today": approved,
            "approved_on_risk_date_only": approved_fixture,
        },
        "broker": {
            "accepted": bool(broker_preview.eligible) and not broker_preview.reasons,
            "provider": broker_status.provider.value
            if hasattr(broker_status.provider, "value")
            else str(broker_status.provider),
            "connection": broker_status.connection.value
            if hasattr(broker_status.connection, "value")
            else str(broker_status.connection),
            "account_id": account_id,
            "preview": broker_preview.to_public(),
            "status_message": broker_status.message,
        },
        "idempotency_key": idem,
        "app_order": app_row,
        "note": (
            "Broker preview is not order submission. Local ticket yes ≠ brokerage authorization. "
            "Submit Order is reserved for Phase 5.3."
        ),
    }
