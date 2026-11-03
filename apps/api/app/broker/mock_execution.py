"""Phase 5.3 mock execution service — confirmation-bound SIMULATED submits.

General /api/broker/submit remains disabled. Alpaca stays read-only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from ..errors import ToolAPIError
from ..paths import repo_root
from ..security import assert_paper_only, normalize_symbol, sanitize_public_payload
from ..tickets_api import tickets_show
from .config import load_broker_config
from .factory import get_broker_adapter
from .mock import MockPaperBroker, make_confirmation_token
from .types import OrderPreviewRequest, ProviderKind
from .validation import _approved_today, _risk_meta
from ..historical_sim import (
    FIXTURE_NOW,
    HIST_BROKER_REL,
    HIST_RISK_REL,
    ensure_historical_sim_workspace,
    historical_ticket_options,
)


def _ny_today() -> str:
    try:
        return datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _require_mock_provider() -> None:
    cfg = load_broker_config()
    if cfg.provider != ProviderKind.MOCK:
        raise ToolAPIError(
            "mock_only",
            "mock execution endpoints require TRADEROS_BROKER_PROVIDER=mock",
            status_code=403,
        )


def get_mock_broker(*, root: Path, historical: bool = False) -> MockPaperBroker:
    _require_mock_provider()
    cfg = load_broker_config()
    return MockPaperBroker(cfg, root=root, historical=historical)


def _ticket_and_gates(
    options: dict[str, Any],
    *,
    root: Path,
    historical: bool,
) -> dict[str, Any]:
    """Validate ticket/risk gates. Historical mode allows pinned fixture day."""
    filter_sym = normalize_symbol(str(options["symbol"])) if options.get("symbol") else None
    try:
        index_i = int(options.get("index") or 1)
    except (TypeError, ValueError) as exc:
        raise ToolAPIError("invalid_option", "index must be an integer", status_code=400) from exc

    pin_now = options.get("now")
    pin_today = options.get("today")
    real_today = _ny_today()
    blocked: list[str] = []
    warnings: list[str] = []

    show_opts: dict[str, Any] = {
        "index": index_i,
        "symbol": filter_sym,
        "persist": False,
        "timeout_sec": options.get("timeout_sec"),
    }
    eval_today = real_today
    approval_ledger = "trader/state/broker.json"
    risk_rel = "trader/state/risk.json"
    if historical:
        ensure_historical_sim_workspace(root)
        # Force isolated hist paths + fixture clock (ignore production ledgers)
        hist_opts = historical_ticket_options(
            {
                "index": index_i,
                "symbol": filter_sym,
                "now": pin_now or FIXTURE_NOW,
                "today": pin_today,
                "persist": False,
                "timeout_sec": options.get("timeout_sec"),
            },
            root=root,
        )
        show_opts.update(
            {
                "orders": hist_opts["orders"],
                "risk": hist_opts["risk"],
                "state": hist_opts["state"],
                "config": hist_opts["config"],
                "now": hist_opts["now"],
                "today": hist_opts.get("today"),
            }
        )
        eval_today = str(hist_opts["now"])[:10]
        approval_ledger = HIST_BROKER_REL
        risk_rel = HIST_RISK_REL
        warnings.append(
            "HISTORICAL SIMULATION — reads isolated historical_simulation/ ledgers only"
        )
    else:
        if pin_now or pin_today:
            blocked.append("pinned clock not allowed for normal mock submission")

    show = tickets_show(show_opts, root=root)
    tickets = show.get("tickets", {}).get("tickets") or []
    ticket = next((t for t in tickets if t.get("index") == index_i), None) or (
        tickets[0] if tickets else None
    )
    if not ticket:
        raise ToolAPIError("not_found", "no ticket for mock preview", status_code=404)
    if filter_sym and ticket.get("symbol") != filter_sym:
        raise ToolAPIError("symbol_mismatch", "ticket symbol mismatch", status_code=409)

    fp = str(ticket.get("fingerprint") or "")
    tool_input = ticket.get("tool_input") if isinstance(ticket.get("tool_input"), dict) else {}
    risk = _risk_meta(root, risk_rel=risk_rel)

    # Mock submit requires an explicit ticket yes for eval day — not engine READY
    # (READY means waiting for yes; after approve the ticket is APPROVED / not ready).
    if not historical:
        if ticket.get("historical_fixture"):
            blocked.append("HISTORICAL FIXTURE READY is not eligible for current mock submission")
        if str(risk.get("date")) != real_today:
            blocked.append(f"stale risk: risk.date={risk.get('date')} ≠ {real_today}")
        # Production ledger only — never historical_simulation/broker.json
        approved = _approved_today(root, fp, real_today) if fp else None
    else:
        if not risk.get("exists"):
            blocked.append(
                f"historical risk missing at {HIST_RISK_REL} — run historical prepare first"
            )
        elif str(risk.get("date")) != eval_today:
            blocked.append(
                f"historical risk date {risk.get('date')} ≠ evaluation day {eval_today}"
            )
        approved = (
            _approved_today(root, fp, eval_today, state_rel=approval_ledger) if fp else None
        )
        st = str(ticket.get("status") or "").lower()
        if not approved and not ticket.get("ready") and "approved" not in st:
            blocked.append(f"historical ticket not approved/READY: {ticket.get('status')}")

    if not risk.get("exists"):
        blocked.append("risk.json missing")
    elif not risk.get("pass"):
        blocked.append("risk is not PASS")
    fingerprint_match = bool(fp and fp in (risk.get("fingerprints") or []))
    if not fingerprint_match:
        blocked.append("fingerprint mismatch vs risk results")
    if not approved:
        if historical:
            blocked.append(
                f"no explicit ticket approval for fingerprint on evaluation day {eval_today} "
                f"in {approval_ledger} — use HISTORICAL SIMULATION ticket approve "
                "(not production /tickets ledger)"
            )
        else:
            blocked.append(
                f"no explicit ticket approval for fingerprint on evaluation day {eval_today}"
            )

    qty = tool_input.get("qty")
    side = tool_input.get("side")
    otype = tool_input.get("type")
    oclass = tool_input.get("order_class")
    tp = tool_input.get("take_profit_limit_price")
    sl = tool_input.get("stop_loss_stop_price")
    if not qty or not side or not otype:
        blocked.append("incomplete tool_input")
    if oclass == "bracket" and (not tp or not sl):
        blocked.append("bracket missing stop/target")

    order_req = OrderPreviewRequest(
        symbol=str(ticket.get("symbol") or ""),
        side=str(side or ""),
        qty=str(qty or ""),
        type=str(otype or "market"),
        time_in_force=str(tool_input.get("time_in_force") or "day"),
        order_class=str(oclass) if oclass else None,
        take_profit_limit_price=str(tp) if tp is not None else None,
        stop_loss_stop_price=str(sl) if sl is not None else None,
        client_order_id=options.get("client_order_id"),
        fingerprint=fp,
    )
    return {
        "ticket": ticket,
        "tool_input": tool_input,
        "order_req": order_req,
        "fingerprint": fp,
        "risk": risk,
        "approved": approved,
        "fingerprint_match": fingerprint_match,
        "blocked": blocked,
        "warnings": warnings,
        "eval_today": eval_today,
        "real_today": real_today,
        "historical": historical,
        "entry": ticket.get("entry"),
        "stop": ticket.get("stop"),
        "target": ticket.get("target"),
        "max_loss": ticket.get("max_loss"),
        "approval_ledger": approval_ledger,
        "risk_ledger": risk_rel,
    }


def mock_preview(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    historical = bool(options.get("historical_simulation"))
    gates = _ticket_and_gates(options, root=root, historical=historical)
    broker = get_mock_broker(root=root, historical=historical)
    bp = broker.preview_order(gates["order_req"])
    blocked = list(gates["blocked"])
    if not bp.supported or bp.reasons:
        blocked.extend(bp.reasons)
    if bp.buying_power_ok is False:
        blocked.append("SIMULATED buying power insufficient")

    eligible = not blocked and bp.eligible
    token = None
    expected = {
        "fingerprint": gates["fingerprint"],
        "symbol": gates["order_req"].symbol,
        "side": gates["order_req"].side,
        "qty": gates["order_req"].qty,
        "type": gates["order_req"].type,
        "order_class": gates["order_req"].order_class,
        "take_profit_limit_price": gates["order_req"].take_profit_limit_price,
        "stop_loss_stop_price": gates["order_req"].stop_loss_stop_price,
        "account_id": broker.status().account_id,
        "historical": historical,
        "eval_today": gates["eval_today"],
        "entry": gates["entry"],
        "execution_mode": options.get("execution_mode") or "fill_parent",
        "client_order_id": options.get("client_order_id"),
    }
    if eligible:
        token = make_confirmation_token(
            gates["fingerprint"],
            str(gates["order_req"].qty),
            str(gates["order_req"].side),
            gates["eval_today"],
            "hist" if historical else "live",
        )
        broker.store_confirmation(
            token,
            {
                **expected,
                "index": options.get("index") or 1,
                "symbol_filter": options.get("symbol"),
                "now": options.get("now"),
                "today": options.get("today"),
            },
        )

    acct = broker.get_account()
    return sanitize_public_payload(
        {
            "status": "mock_preview",
            "phase": "5.3",
            "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
            "eligible": eligible,
            "confirmation_token": token,
            "confirmation_expires_sec": 300 if token else None,
            "blocked_reasons": blocked,
            "warnings": gates["warnings"] + list(bp.warnings or []),
            "proposed": {
                "account_id": acct.account_id,
                "symbol": gates["order_req"].symbol,
                "side": gates["order_req"].side,
                "qty": gates["order_req"].qty,
                "type": gates["order_req"].type,
                "order_class": gates["order_req"].order_class,
                "entry": gates["entry"],
                "stop": gates["stop"],
                "target": gates["target"],
                "max_loss": gates["max_loss"],
                "fingerprint": gates["fingerprint"],
                "execution_mode": expected["execution_mode"],
            },
            "engine": {
                "ticket_ready": gates["ticket"].get("ready"),
                "historical_fixture": gates["ticket"].get("historical_fixture"),
                "risk_pass": bool(gates["risk"].get("pass")),
                "risk_date": gates["risk"].get("date"),
                "fingerprint_match": gates["fingerprint_match"],
                "ticket_approved": gates["approved"] is not None,
                "eval_today": gates["eval_today"],
                "real_today_ny": gates["real_today"],
                "approval_ledger": gates.get("approval_ledger"),
                "risk_ledger": gates.get("risk_ledger"),
            },
            "account": acct.to_public(),
            "broker_preview": bp.to_public(),
            "expected_state_changes": [
                "Create SIMULATED parent order on mock ledger",
                "If fill_parent: debit cash, open/update position, record fill",
                "If bracket: arm OCO stop + take-profit children after parent fill",
            ],
            "note": (
                "Ticket approval ≠ mock submission authorization. "
                "Confirm with the same confirmation_token. No external broker HTTP."
            ),
            "as_of": _utc_now(),
        }
    )


def mock_submit(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    if not bool(options.get("confirm")):
        raise ToolAPIError(
            "confirmation_required",
            "mock submit requires confirm=true",
            status_code=400,
        )
    if not bool(options.get("acknowledge_mock_execution")):
        raise ToolAPIError(
            "acknowledgement_required",
            "set acknowledge_mock_execution=true — this is SIMULATED execution only",
            status_code=400,
        )
    token = str(options.get("confirmation_token") or "").strip()
    if not token:
        raise ToolAPIError("confirmation_required", "confirmation_token required", status_code=400)

    historical = bool(options.get("historical_simulation"))
    broker = get_mock_broker(root=root, historical=historical)
    payload = broker.consume_confirmation(token)

    # Bind: re-validate gates match token
    gates = _ticket_and_gates(
        {
            "index": payload.get("index") or options.get("index") or 1,
            "symbol": payload.get("symbol_filter") or options.get("symbol"),
            "now": payload.get("now") or options.get("now"),
            "today": payload.get("today") or options.get("today"),
            "client_order_id": payload.get("client_order_id") or options.get("client_order_id"),
        },
        root=root,
        historical=bool(payload.get("historical")),
    )
    if gates["fingerprint"] != payload.get("fingerprint"):
        raise ToolAPIError("stale_confirmation", "fingerprint changed since preview", status_code=409)
    if str(gates["order_req"].qty) != str(payload.get("qty")) or gates["order_req"].side != payload.get(
        "side"
    ):
        raise ToolAPIError("stale_confirmation", "order parameters changed since preview", status_code=409)
    if gates["blocked"]:
        raise ToolAPIError(
            "not_eligible",
            "; ".join(gates["blocked"]),
            status_code=409,
            details={"blocked": gates["blocked"]},
        )

    mode = str(options.get("execution_mode") or payload.get("execution_mode") or "fill_parent")
    entry = gates["entry"]
    try:
        entry_f = float(entry) if entry is not None else None
    except (TypeError, ValueError):
        entry_f = None

    # Optional client id for idempotency
    order_req = gates["order_req"]
    if payload.get("client_order_id"):
        order_req.client_order_id = str(payload["client_order_id"])
    elif options.get("client_order_id"):
        order_req.client_order_id = str(options["client_order_id"])
    else:
        order_req.client_order_id = f"tos-{gates['fingerprint']}-{gates['eval_today']}"

    result = broker.submit_simulated(
        order_req,
        execution_mode=mode,
        entry_price=entry_f,
        fingerprint=gates["fingerprint"],
        reject_reason=options.get("reject_reason"),
    )
    return sanitize_public_payload(
        {
            "status": "mock_submitted",
            "phase": "5.3",
            "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
            "simulated": True,
            "result": result,
            "note": "SIMULATED execution recorded on mock ledger only — not a real broker fill",
            "as_of": _utc_now(),
        }
    )


def mock_cancel(order_id: str, options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    if not bool(options.get("confirm")):
        raise ToolAPIError("confirmation_required", "cancel requires confirm=true", status_code=400)
    historical = bool(options.get("historical_simulation"))
    broker = get_mock_broker(root=root, historical=historical)
    order = broker.cancel_simulated(order_id)
    return sanitize_public_payload(
        {
            "status": "mock_cancelled",
            "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
            "order": order.to_public(),
            "as_of": _utc_now(),
        }
    )


def mock_simulate_fill(order_id: str, options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    if not bool(options.get("confirm")):
        raise ToolAPIError("confirmation_required", "simulate-fill requires confirm=true", status_code=400)
    historical = bool(options.get("historical_simulation"))
    broker = get_mock_broker(root=root, historical=historical)
    qty = options.get("qty")
    price = options.get("price")
    result = broker.simulate_fill(
        order_id,
        qty=float(qty) if qty is not None else None,
        price=float(price) if price is not None else None,
    )
    return sanitize_public_payload(
        {
            "status": "mock_fill_applied",
            "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
            "simulated": True,
            "result": result,
            "as_of": _utc_now(),
        }
    )


def mock_account(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Account from the selected mock ledger (live vs historical)."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    historical = bool(options.get("historical_simulation"))
    broker = get_mock_broker(root=root, historical=historical)
    snap = broker.account_snapshot()
    return sanitize_public_payload(
        {
            "status": "ok",
            "paper": True,
            "simulated": True,
            "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
            "historical_simulation": historical,
            "account": snap["account"],
            "ledger": snap["ledger"],
            "realized_pnl": snap["realized_pnl"],
            "as_of": snap["account"].get("as_of"),
            "source": "MockPaperBroker ledger — not /api/broker/account factory adapter",
            "note": (
                "Use this endpoint for /broker balances. "
                "Generic /api/broker/account always reads the live/default adapter ledger."
            ),
        }
    )


def mock_list(kind: str, options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    historical = bool(options.get("historical_simulation"))
    broker = get_mock_broker(root=root, historical=historical)
    symbol = options.get("symbol")
    if kind == "orders":
        rows = broker.list_orders(status=str(options.get("status") or "all"), limit=int(options.get("limit") or 50))
        if symbol:
            sym = normalize_symbol(symbol)
            rows = [o for o in rows if o.symbol == sym]
        data = [o.to_public() for o in rows]
    elif kind == "fills":
        data = broker.list_fills(symbol=symbol, limit=int(options.get("limit") or 100))
    elif kind == "positions":
        rows = broker.list_positions()
        if symbol:
            sym = normalize_symbol(symbol)
            rows = [p for p in rows if p.symbol == sym]
        data = [p.to_public() for p in rows]
    elif kind == "journal":
        data = broker.journal_entries(limit=int(options.get("limit") or 100))
        if symbol:
            sym = normalize_symbol(symbol)
            data = [j for j in data if str(j.get("symbol") or "").upper() == sym]
    elif kind == "reconcile":
        data = broker.reconcile()
        return sanitize_public_payload(
            {
                "status": "ok",
                "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
                "reconcile": data,
                "as_of": _utc_now(),
            }
        )
    else:
        raise ToolAPIError("invalid_option", f"unknown list kind {kind}", status_code=400)
    return sanitize_public_payload(
        {
            "status": "ok",
            "label": "HISTORICAL SIMULATION" if historical else "SIMULATED",
            "simulated": True,
            kind: data,
            "count": len(data) if isinstance(data, list) else None,
            "as_of": _utc_now(),
            "source": "MockPaperBroker ledger — not ticket.py / not real broker",
        }
    )
