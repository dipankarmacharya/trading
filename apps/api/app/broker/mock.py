"""Deterministic MockPaperBroker with SIMULATED execution (Phase 5.3).

Labeled SIMULATED / HISTORICAL SIMULATION — never real broker fills.
Bracket: parent market entry + OCO stop/take-profit children after parent fill.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from ..errors import ToolAPIError
from ..paths import repo_root
from .adapter import BrokerSubmitDisabled
from .config import BrokerConfig
from .mock_ledger import append_event, with_ledger
from .types import (
    BrokerAccount,
    BrokerOrder,
    BrokerPosition,
    BrokerStatus,
    ConnectionState,
    OrderPreviewRequest,
    OrderPreviewResult,
    ProviderKind,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _f(v: Any) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class MockPaperBroker:
    """Persistent simulated paper account. No network."""

    def __init__(
        self,
        config: BrokerConfig,
        *,
        root: Optional[Path] = None,
        historical: bool = False,
        account_id: Optional[str] = None,
    ):
        self._config = config
        self._root = (root or repo_root()).resolve()
        self._historical = bool(historical)
        self._account_id = account_id or (
            "mock-hist-001" if historical else "mock-paper-001"
        )

    @property
    def provider_id(self) -> str:
        return ProviderKind.MOCK.value

    @property
    def historical(self) -> bool:
        return self._historical

    def _ctx(self):
        return with_ledger(
            self._root,
            historical=self._historical,
            cash=float(self._config.mock_cash),
            buying_power=float(self._config.mock_buying_power),
            account_id=self._account_id,
        )

    def status(self) -> BrokerStatus:
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
        label = doc.get("label") or "SIMULATED"
        return BrokerStatus(
            provider=ProviderKind.MOCK,
            connection=ConnectionState.CONNECTED,
            paper=True,
            base_url=None,
            account_id=self._account_id,
            credentials_configured=False,
            http_enabled=False,
            submit_enabled=True,  # mock-only submit paths; general /api/broker/submit stays 403
            message=(
                f"{label} mock paper broker — deterministic simulation, no external broker HTTP"
            ),
            as_of=_utc_now(),
            health="ok",
        )

    def get_account(self) -> BrokerAccount:
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            cash = float(doc.get("cash") or 0)
            bp = float(doc.get("buying_power") or cash)
            # portfolio = cash + cost basis of positions (not MTM without a mark)
            pos_cost = 0.0
            for p in (doc.get("positions") or {}).values():
                if isinstance(p, dict):
                    q = _f(p.get("qty")) or 0.0
                    avg = _f(p.get("avg_entry_price")) or 0.0
                    pos_cost += abs(q) * avg
            return BrokerAccount(
                account_id=self._account_id,
                status="ACTIVE",
                currency="USD",
                cash=cash,
                buying_power=bp,
                portfolio_value=round(cash + pos_cost, 2),
                pattern_day_trader=False,
                trading_blocked=False,
                account_blocked=False,
                paper=True,
                raw_source="mock_simulated",
                as_of=_utc_now(),
            )

    def _to_broker_order(self, rec: dict[str, Any]) -> BrokerOrder:
        qty = _f(rec.get("qty"))
        filled = _f(rec.get("filled_qty")) or 0.0
        remaining = None
        if qty is not None:
            rem = max(0.0, qty - filled)
            remaining = str(self._trim(rem))
        return BrokerOrder(
            id=str(rec["id"]),
            client_order_id=rec.get("client_order_id"),
            symbol=str(rec.get("symbol") or "").upper(),
            side=str(rec.get("side") or ""),
            qty=str(rec["qty"]) if rec.get("qty") is not None else None,
            order_type=str(rec.get("type") or rec.get("order_type") or ""),
            status=str(rec.get("status") or ""),
            time_in_force=rec.get("time_in_force"),
            limit_price=str(rec["limit_price"]) if rec.get("limit_price") is not None else None,
            stop_price=str(rec["stop_price"]) if rec.get("stop_price") is not None else None,
            filled_qty=str(rec["filled_qty"]) if rec.get("filled_qty") is not None else None,
            filled_avg_price=str(rec["filled_avg_price"])
            if rec.get("filled_avg_price") is not None
            else None,
            submitted_at=rec.get("submitted_at"),
            updated_at=rec.get("updated_at"),
            order_class=rec.get("order_class"),
            legs=list(rec.get("legs") or []),
            raw_source="mock_simulated",
            role=rec.get("role"),
            child_role=rec.get("child_role"),
            parent_id=rec.get("parent_id"),
            oco_group=rec.get("oco_group"),
            remaining_qty=remaining,
        )

    def account_snapshot(self) -> dict[str, Any]:
        """Public account + ledger provenance (no invented marks)."""
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
        acct = self.get_account()
        realized_rows = [r for r in (doc.get("realized_pnl") or []) if isinstance(r, dict)]
        realized_sum = round(sum(float(r.get("realized_pnl") or 0) for r in realized_rows), 2)
        return {
            "account": acct.to_public(),
            "ledger": {
                "mode": "historical_simulation" if self._historical else "live_mock",
                "label": str(doc.get("label") or ("HISTORICAL SIMULATION" if self._historical else "SIMULATED")),
                "path": "trader/state/mock_broker_historical.json"
                if self._historical
                else "trader/state/mock_broker.json",
                "starting_cash": doc.get("starting_cash"),
                "cash": doc.get("cash"),
                "buying_power": doc.get("buying_power"),
                "buying_power_model": "cash_equals_buying_power_no_margin_no_child_reservation",
                "realized_pnl_sum": realized_sum,
                "realized_pnl_rows": len(realized_rows),
                "open_position_cost_basis": round(
                    (acct.portfolio_value or 0) - (acct.cash or 0), 2
                ),
                "note": (
                    "Portfolio value = cash + position cost basis (not mark-to-market). "
                    "Pending OCO children do not reserve extra buying power."
                ),
            },
            "realized_pnl": realized_rows[:40],
        }

    def list_orders(self, *, status: str = "open", limit: int = 50) -> list[BrokerOrder]:
        open_statuses = {"new", "accepted", "pending_new", "partially_filled", "held"}
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            rows = [r for r in doc.get("orders") or [] if isinstance(r, dict)]
        if status == "open":
            rows = [o for o in rows if o.get("status") in open_statuses]
        elif status == "closed":
            rows = [o for o in rows if o.get("status") not in open_statuses]
        # status == "all" → no filter
        return [self._to_broker_order(o) for o in rows[: max(1, min(limit, 500))]]

    def get_order(self, order_id: str) -> BrokerOrder:
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            for r in doc.get("orders") or []:
                if isinstance(r, dict) and r.get("id") == order_id:
                    return self._to_broker_order(r)
        raise ToolAPIError("not_found", f"mock order {order_id!r} not found", status_code=404)

    def list_positions(self) -> list[BrokerPosition]:
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            out = []
            for sym, p in (doc.get("positions") or {}).items():
                if not isinstance(p, dict):
                    continue
                out.append(
                    BrokerPosition(
                        symbol=str(sym).upper(),
                        qty=str(p.get("qty") or "0"),
                        side=str(p.get("side") or ""),
                        market_value=None,  # no MTM without mark
                        avg_entry_price=str(p["avg_entry_price"])
                        if p.get("avg_entry_price") is not None
                        else None,
                        unrealized_pl=None,
                        raw_source="mock_simulated",
                    )
                )
            return out

    def list_fills(self, *, symbol: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            rows = [f for f in doc.get("fills") or [] if isinstance(f, dict)]
        if symbol:
            sym = symbol.upper()
            rows = [f for f in rows if str(f.get("symbol") or "").upper() == sym]
        return rows[: max(1, min(limit, 500))]

    def journal_entries(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Journal from saved simulated orders/fills — not invented closed trades."""
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            orders = [o for o in doc.get("orders") or [] if isinstance(o, dict)]
            fills = [f for f in doc.get("fills") or [] if isinstance(f, dict)]
            pnl = [p for p in doc.get("realized_pnl") or [] if isinstance(p, dict)]
            label = str(doc.get("label") or ("HISTORICAL SIMULATION" if self._historical else "SIMULATED"))
        entries = []
        for o in orders:
            if o.get("role") == "child" and o.get("status") not in ("filled", "partially_filled"):
                continue
            oid = o.get("id")
            ofills = [f for f in fills if f.get("order_id") == oid]
            entries.append(
                {
                    "order_id": oid,
                    "symbol": o.get("symbol"),
                    "side": o.get("side"),
                    "qty": o.get("qty"),
                    "status": o.get("status"),
                    "order_class": o.get("order_class"),
                    "submitted_at": o.get("submitted_at"),
                    "updated_at": o.get("updated_at"),
                    "filled_qty": o.get("filled_qty"),
                    "filled_avg_price": o.get("filled_avg_price"),
                    "fingerprint": o.get("fingerprint"),
                    "fills": ofills,
                    "realized_pnl": [
                        p for p in pnl if p.get("order_id") == oid or p.get("symbol") == o.get("symbol")
                    ],
                    "label": label,
                    "mode": "historical_simulation" if self._historical else "live_mock",
                }
            )
        return entries[:limit]

    def preview_order(self, order: OrderPreviewRequest) -> OrderPreviewResult:
        reasons: list[str] = []
        warnings: list[str] = [
            "SIMULATED preview — not a real brokerage quote",
        ]
        as_of = _utc_now()
        acct = self.get_account()
        supported = True
        oclass = (order.order_class or "simple").lower()
        if (order.type or "").lower() not in ("market", "limit", "stop", "stop_limit"):
            supported = False
            reasons.append(f"unsupported order type {order.type!r}")
        if oclass not in ("simple", "bracket"):
            supported = False
            reasons.append(
                f"UNSUPPORTED order_class {order.order_class!r} — mock supports simple|bracket only"
            )
        if oclass == "bracket":
            if not order.take_profit_limit_price or not order.stop_loss_stop_price:
                supported = False
                reasons.append("bracket requires take_profit_limit_price and stop_loss_stop_price")
            if (order.type or "").lower() != "market":
                supported = False
                reasons.append("mock bracket parent must be market type")
        if oclass == "unsupported_test":
            supported = False
            reasons.append("unsupported bracket/order class")

        qty = _f(order.qty)
        if qty is None or qty <= 0:
            reasons.append("qty must be a positive number")
            supported = False

        mark = self._estimate_mark(order)
        estimated = round(qty * mark, 2) if qty is not None else None
        bp = acct.buying_power
        bp_ok: Optional[bool] = None
        if bp is not None and estimated is not None and (order.side or "").lower() == "buy":
            bp_ok = estimated <= float(bp)
            if not bp_ok:
                reasons.append(f"estimated notional {estimated} exceeds SIMULATED buying_power {bp}")

        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            if order.client_order_id and order.client_order_id in (doc.get("client_order_ids") or []):
                reasons.append("duplicate client_order_id already on SIMULATED ledger")

        eligible = supported and not reasons
        return OrderPreviewResult(
            eligible=eligible,
            reasons=reasons,
            warnings=warnings,
            provider=self.provider_id,
            estimated_notional=estimated,
            buying_power=bp,
            buying_power_ok=bp_ok,
            supported=supported,
            as_of=as_of,
            details={
                "account_id": self._account_id,
                "paper": True,
                "label": "HISTORICAL SIMULATION" if self._historical else "SIMULATED",
                "bracket_supported": True,
            },
        )

    def _estimate_mark(self, order: OrderPreviewRequest) -> float:
        if order.take_profit_limit_price and order.stop_loss_stop_price:
            a, b = _f(order.take_profit_limit_price), _f(order.stop_loss_stop_price)
            if a is not None and b is not None:
                return (a + b) / 2.0
        if order.stop_loss_stop_price:
            s = _f(order.stop_loss_stop_price)
            if s is not None:
                return s
        if order.limit_price:
            lp = _f(order.limit_price)
            if lp is not None:
                return lp
        return 100.0

    def submit_order(self, order: OrderPreviewRequest) -> BrokerOrder:
        """Reserved generic adapter path — use submit_simulated with explicit modes."""
        raise BrokerSubmitDisabled(
            "use POST /api/broker/mock/submit with confirmation — generic submit disabled"
        )

    def cancel_order(self, order_id: str) -> BrokerOrder:
        return self.cancel_simulated(order_id)

    def submit_simulated(
        self,
        order: OrderPreviewRequest,
        *,
        execution_mode: str = "fill_parent",
        entry_price: Optional[float] = None,
        fingerprint: Optional[str] = None,
        reject_reason: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create SIMULATED order(s). execution_mode: accept|fill_parent|partial_parent|reject."""
        prev = self.preview_order(order)
        if not prev.eligible and execution_mode != "reject":
            raise ToolAPIError(
                "not_eligible",
                "; ".join(prev.reasons) or "order not eligible",
                status_code=409,
                details={"reasons": prev.reasons},
            )
        mode = (execution_mode or "fill_parent").lower()
        if mode not in ("accept", "fill_parent", "partial_parent", "reject"):
            raise ToolAPIError("invalid_option", f"unknown execution_mode {execution_mode!r}", status_code=400)

        lock, _, load, save = self._ctx()
        with lock:
            doc = load()
            if order.client_order_id and order.client_order_id in (doc.get("client_order_ids") or []):
                raise ToolAPIError(
                    "duplicate_order",
                    "duplicate client_order_id",
                    status_code=409,
                )
            doc["seq"] = int(doc.get("seq") or 0) + 1
            oid = f"mock-ord-{doc['seq']:06d}"
            now = _utc_now()
            qty = _f(order.qty) or 0.0
            mark = entry_price if entry_price is not None else self._estimate_mark(order)
            oclass = (order.order_class or "simple").lower()

            if mode == "reject":
                rec = self._new_order_rec(
                    oid=oid,
                    order=order,
                    status="rejected",
                    now=now,
                    fingerprint=fingerprint,
                    mark=mark,
                )
                rec["reject_reason"] = reject_reason or "deterministic mock rejection"
                doc["orders"].insert(0, rec)
                if order.client_order_id:
                    doc["client_order_ids"].append(order.client_order_id)
                append_event(doc, "order_rejected", {"order_id": oid, "reason": rec["reject_reason"]})
                save(doc)
                return {"order": self._to_broker_order(rec).to_public(), "children": [], "fills": []}

            status = "accepted" if mode == "accept" else "accepted"
            rec = self._new_order_rec(
                oid=oid,
                order=order,
                status=status,
                now=now,
                fingerprint=fingerprint,
                mark=mark,
            )
            rec["role"] = "parent"
            doc["orders"].insert(0, rec)
            if order.client_order_id:
                doc["client_order_ids"].append(order.client_order_id)
            append_event(doc, "order_accepted", {"order_id": oid, "mode": mode})

            fills: list[dict[str, Any]] = []
            children: list[dict[str, Any]] = []

            if mode == "accept":
                # held as accepted — not filled
                save(doc)
                return {"order": self._to_broker_order(rec).to_public(), "children": [], "fills": []}

            fill_qty = qty * 0.5 if mode == "partial_parent" else qty
            fills.extend(self._apply_fill(doc, rec, fill_qty=fill_qty, price=mark, now=now))

            if oclass == "bracket" and float(rec.get("filled_qty") or 0) > 0:
                children = self._spawn_bracket_children(doc, rec, order, now=now)
                # If parent fully filled, children active; if partial, sync qty
                for ch in children:
                    ch["qty"] = str(rec.get("filled_qty"))
                    self._upsert_order(doc, ch)

            save(doc)
            return {
                "order": self._to_broker_order(rec).to_public(),
                "children": [self._to_broker_order(c).to_public() for c in children],
                "fills": fills,
                "account": self.get_account().to_public(),
            }

    def _new_order_rec(
        self,
        *,
        oid: str,
        order: OrderPreviewRequest,
        status: str,
        now: str,
        fingerprint: Optional[str],
        mark: float,
    ) -> dict[str, Any]:
        return {
            "id": oid,
            "client_order_id": order.client_order_id,
            "symbol": order.symbol.upper(),
            "side": (order.side or "").lower(),
            "qty": str(order.qty),
            "type": (order.type or "market").lower(),
            "order_type": (order.type or "market").lower(),
            "status": status,
            "time_in_force": order.time_in_force or "day",
            "limit_price": order.limit_price,
            "stop_price": order.stop_loss_stop_price,
            "take_profit_limit_price": order.take_profit_limit_price,
            "filled_qty": "0",
            "filled_avg_price": None,
            "submitted_at": now,
            "updated_at": now,
            "order_class": (order.order_class or "simple").lower(),
            "legs": [],
            "fingerprint": fingerprint or order.fingerprint,
            "ref_price": mark,
            "label": "HISTORICAL SIMULATION" if self._historical else "SIMULATED",
            "events": [{"at": now, "status": status}],
        }

    def _upsert_order(self, doc: dict[str, Any], rec: dict[str, Any]) -> None:
        orders = doc.setdefault("orders", [])
        for i, o in enumerate(orders):
            if isinstance(o, dict) and o.get("id") == rec.get("id"):
                orders[i] = rec
                return
        orders.insert(0, rec)

    def _spawn_bracket_children(
        self,
        doc: dict[str, Any],
        parent: dict[str, Any],
        order: OrderPreviewRequest,
        *,
        now: str,
    ) -> list[dict[str, Any]]:
        oco = f"oco-{parent['id']}"
        children = []
        for role, typ, price_key, price in (
            ("take_profit", "limit", "limit_price", order.take_profit_limit_price),
            ("stop_loss", "stop", "stop_price", order.stop_loss_stop_price),
        ):
            doc["seq"] = int(doc.get("seq") or 0) + 1
            cid = f"mock-ord-{doc['seq']:06d}"
            side = "sell" if (order.side or "").lower() == "buy" else "buy"
            ch = {
                "id": cid,
                "client_order_id": None,
                "symbol": order.symbol.upper(),
                "side": side,
                "qty": str(parent.get("filled_qty") or order.qty),
                "type": typ,
                "order_type": typ,
                "status": "accepted",
                "time_in_force": "day",
                "limit_price": price if typ == "limit" else None,
                "stop_price": price if typ == "stop" else None,
                "filled_qty": "0",
                "filled_avg_price": None,
                "submitted_at": now,
                "updated_at": now,
                "order_class": "oco",
                "role": "child",
                "child_role": role,
                "parent_id": parent["id"],
                "oco_group": oco,
                "legs": [],
                "fingerprint": parent.get("fingerprint"),
                "label": parent.get("label"),
                "events": [{"at": now, "status": "accepted", "note": f"bracket {role} armed"}],
            }
            doc["orders"].insert(0, ch)
            children.append(ch)
            parent.setdefault("legs", []).append({"id": cid, "role": role, "status": "accepted"})
        append_event(doc, "bracket_children_armed", {"parent_id": parent["id"], "oco": oco})
        return children

    def _apply_fill(
        self,
        doc: dict[str, Any],
        rec: dict[str, Any],
        *,
        fill_qty: float,
        price: float,
        now: str,
    ) -> list[dict[str, Any]]:
        if fill_qty <= 0:
            raise ToolAPIError("invalid_option", "fill_qty must be positive", status_code=400)
        order_qty = _f(rec.get("qty")) or 0.0
        already = _f(rec.get("filled_qty")) or 0.0
        remaining = order_qty - already
        if fill_qty > remaining + 1e-9:
            raise ToolAPIError(
                "invalid_fill",
                f"fill_qty {fill_qty} exceeds remaining {remaining}",
                status_code=409,
            )
        # Cash / position
        side = (rec.get("side") or "").lower()
        notional = round(fill_qty * price, 2)
        cash = float(doc.get("cash") or 0)
        if side == "buy":
            if notional > cash + 1e-9:
                raise ToolAPIError("insufficient_cash", "SIMULATED cash insufficient", status_code=409)
            cash -= notional
            self._position_buy(doc, rec["symbol"], fill_qty, price)
        elif side == "sell":
            cash += notional
            self._position_sell(doc, rec["symbol"], fill_qty, price, order_id=str(rec.get("id")))
        else:
            raise ToolAPIError("invalid_option", f"unknown side {side}", status_code=400)

        new_filled = already + fill_qty
        # VWAP
        if already <= 0:
            avg = price
        else:
            prev_avg = _f(rec.get("filled_avg_price")) or price
            avg = (prev_avg * already + price * fill_qty) / new_filled
        rec["filled_qty"] = str(self._trim(new_filled))
        rec["filled_avg_price"] = str(round(avg, 4))
        rec["updated_at"] = now
        if new_filled + 1e-9 >= order_qty:
            rec["status"] = "filled"
        else:
            rec["status"] = "partially_filled"
        rec.setdefault("events", []).append({"at": now, "status": rec["status"], "fill_qty": fill_qty, "price": price})

        fill_id = f"mock-fill-{doc['seq']:06d}-{len(doc.get('fills') or [])+1}"
        fill = {
            "id": fill_id,
            "order_id": rec["id"],
            "symbol": rec["symbol"],
            "side": side,
            "qty": str(self._trim(fill_qty)),
            "price": str(price),
            "notional": notional,
            "at": now,
            "label": rec.get("label") or "SIMULATED",
            "simulated": True,
        }
        doc.setdefault("fills", []).insert(0, fill)
        doc["cash"] = round(cash, 2)
        # Buying power ≈ cash for this simulator (no margin)
        doc["buying_power"] = round(cash, 2)
        append_event(doc, "fill", fill)
        self._upsert_order(doc, rec)
        return [fill]

    def _trim(self, n: float) -> float:
        if abs(n - round(n)) < 1e-9:
            return float(int(round(n)))
        return round(n, 6)

    def _position_buy(self, doc: dict[str, Any], symbol: str, qty: float, price: float) -> None:
        sym = symbol.upper()
        positions = doc.setdefault("positions", {})
        cur = positions.get(sym) if isinstance(positions.get(sym), dict) else None
        if not cur or abs(_f(cur.get("qty")) or 0) < 1e-12:
            positions[sym] = {
                "symbol": sym,
                "qty": str(self._trim(qty)),
                "side": "long",
                "avg_entry_price": str(price),
            }
            return
        cq = _f(cur.get("qty")) or 0.0
        avg = _f(cur.get("avg_entry_price")) or price
        if cq < 0:
            # cover short
            cover = min(qty, abs(cq))
            # realized on cover handled in sell path typically; simplify: reduce short
            new_q = cq + qty
            if abs(new_q) < 1e-12:
                positions.pop(sym, None)
            elif new_q > 0:
                positions[sym] = {"symbol": sym, "qty": str(self._trim(new_q)), "side": "long", "avg_entry_price": str(price)}
            else:
                cur["qty"] = str(self._trim(new_q))
            return
        new_avg = (avg * cq + price * qty) / (cq + qty)
        cur["qty"] = str(self._trim(cq + qty))
        cur["avg_entry_price"] = str(round(new_avg, 4))
        cur["side"] = "long"

    def _position_sell(
        self, doc: dict[str, Any], symbol: str, qty: float, price: float, *, order_id: str
    ) -> None:
        sym = symbol.upper()
        positions = doc.setdefault("positions", {})
        cur = positions.get(sym) if isinstance(positions.get(sym), dict) else None
        cq = _f(cur.get("qty")) if cur else 0.0
        cq = cq or 0.0
        if cq <= 0:
            raise ToolAPIError("no_position", f"no long position to sell for {sym}", status_code=409)
        if qty > cq + 1e-9:
            raise ToolAPIError("over_sell", f"sell qty {qty} > position {cq}", status_code=409)
        avg = _f(cur.get("avg_entry_price")) or price
        realized = round((price - avg) * qty, 2)
        doc.setdefault("realized_pnl", []).insert(
            0,
            {
                "at": _utc_now(),
                "symbol": sym,
                "qty": str(self._trim(qty)),
                "exit_price": str(price),
                "avg_entry_price": str(avg),
                "realized_pnl": realized,
                "order_id": order_id,
                "label": "SIMULATED",
                "simulated": True,
            },
        )
        new_q = cq - qty
        if new_q <= 1e-12:
            positions.pop(sym, None)
        else:
            cur["qty"] = str(self._trim(new_q))

    def simulate_fill(
        self,
        order_id: str,
        *,
        qty: Optional[float] = None,
        price: Optional[float] = None,
    ) -> dict[str, Any]:
        """Advance SIMULATED fill for accepted/partial parent or OCO child."""
        lock, _, load, save = self._ctx()
        with lock:
            doc = load()
            rec = next((o for o in doc.get("orders") or [] if isinstance(o, dict) and o.get("id") == order_id), None)
            if not rec:
                raise ToolAPIError("not_found", f"order {order_id} not found", status_code=404)
            if rec.get("status") in ("filled", "cancelled", "canceled", "rejected"):
                raise ToolAPIError("invalid_state", f"order is {rec.get('status')}", status_code=409)
            order_qty = _f(rec.get("qty")) or 0.0
            already = _f(rec.get("filled_qty")) or 0.0
            remaining = order_qty - already
            fill_qty = qty if qty is not None else remaining
            px = price if price is not None else _f(rec.get("ref_price")) or _f(rec.get("limit_price")) or _f(rec.get("stop_price"))
            if px is None:
                raise ToolAPIError("invalid_option", "price required for fill", status_code=400)
            now = _utc_now()
            fills = self._apply_fill(doc, rec, fill_qty=fill_qty, price=float(px), now=now)

            # OCO integrity: full child fill cancels sibling; partial reduces sibling remaining
            if rec.get("oco_group"):
                self._sync_oco_after_child_fill(doc, rec, now=now)

            # Parent partial → sync child qty to filled parent qty (protect only what is open)
            if rec.get("role") == "parent" and rec.get("order_class") == "bracket":
                for o in doc.get("orders") or []:
                    if (
                        isinstance(o, dict)
                        and o.get("parent_id") == order_id
                        and o.get("status") in ("accepted", "new", "partially_filled")
                    ):
                        o["qty"] = str(rec.get("filled_qty"))
                        o["updated_at"] = now

            save(doc)
            return {"order": self._to_broker_order(rec).to_public(), "fills": fills, "account": self.get_account().to_public()}

    def _sync_oco_after_child_fill(
        self, doc: dict[str, Any], filled_child: dict[str, Any], *, now: str
    ) -> None:
        """Cancel or shrink OCO siblings so exits cannot over-close the position."""
        group = filled_child.get("oco_group")
        if not group:
            return
        sym = str(filled_child.get("symbol") or "").upper()
        pos = (doc.get("positions") or {}).get(sym)
        pos_qty = abs(_f(pos.get("qty")) or 0.0) if isinstance(pos, dict) else 0.0

        if filled_child.get("status") == "filled":
            for o in list(doc.get("orders") or []):
                if not isinstance(o, dict):
                    continue
                if o.get("oco_group") != group or o.get("id") == filled_child.get("id"):
                    continue
                if o.get("status") in ("accepted", "new", "partially_filled"):
                    o["status"] = "cancelled"
                    o["updated_at"] = now
                    o.setdefault("events", []).append(
                        {"at": now, "status": "cancelled", "note": "OCO sibling filled"}
                    )
                    append_event(
                        doc, "oco_cancel", {"cancelled": o["id"], "because": filled_child.get("id")}
                    )
            return

        # Partial exit: sibling remaining qty must not exceed open position
        for o in list(doc.get("orders") or []):
            if not isinstance(o, dict):
                continue
            if o.get("oco_group") != group or o.get("id") == filled_child.get("id"):
                continue
            if o.get("status") not in ("accepted", "new", "partially_filled"):
                continue
            sib_filled = _f(o.get("filled_qty")) or 0.0
            # Cap total sibling size to already-filled + remaining position
            new_qty = sib_filled + pos_qty
            if new_qty <= 1e-12:
                o["status"] = "cancelled"
                o["updated_at"] = now
                o.setdefault("events", []).append(
                    {"at": now, "status": "cancelled", "note": "OCO sibling cancelled — position flat"}
                )
                append_event(
                    doc,
                    "oco_cancel",
                    {"cancelled": o["id"], "because": filled_child.get("id"), "reason": "position_flat"},
                )
            else:
                prev = _f(o.get("qty")) or 0.0
                if abs(prev - new_qty) > 1e-9:
                    o["qty"] = str(self._trim(new_qty))
                    o["updated_at"] = now
                    o.setdefault("events", []).append(
                        {
                            "at": now,
                            "status": o.get("status"),
                            "note": "OCO sibling qty synced to remaining position",
                            "qty": o["qty"],
                        }
                    )
                    append_event(
                        doc,
                        "oco_qty_sync",
                        {
                            "sibling": o["id"],
                            "because": filled_child.get("id"),
                            "qty": o["qty"],
                            "position_qty": pos_qty,
                        },
                    )

    def cancel_simulated(self, order_id: str) -> BrokerOrder:
        lock, _, load, save = self._ctx()
        with lock:
            doc = load()
            rec = next((o for o in doc.get("orders") or [] if isinstance(o, dict) and o.get("id") == order_id), None)
            if not rec:
                raise ToolAPIError("not_found", f"order {order_id} not found", status_code=404)
            if rec.get("status") in ("filled", "cancelled", "canceled", "rejected"):
                raise ToolAPIError("invalid_state", f"cannot cancel {rec.get('status')}", status_code=409)
            now = _utc_now()
            # Race: if partially filled, cancel remaining only
            rec["status"] = "cancelled"
            rec["updated_at"] = now
            rec.setdefault("events", []).append({"at": now, "status": "cancelled"})
            if rec.get("oco_group"):
                for o in doc.get("orders") or []:
                    if isinstance(o, dict) and o.get("oco_group") == rec.get("oco_group") and o.get("id") != order_id:
                        if o.get("status") in ("accepted", "new", "partially_filled"):
                            o["status"] = "cancelled"
                            o["updated_at"] = now
            # Cancel bracket children if cancelling unfilled parent
            if rec.get("role") == "parent":
                for o in doc.get("orders") or []:
                    if isinstance(o, dict) and o.get("parent_id") == order_id and o.get("status") in ("accepted", "new"):
                        o["status"] = "cancelled"
                        o["updated_at"] = now
            append_event(doc, "order_cancelled", {"order_id": order_id})
            save(doc)
            return self._to_broker_order(rec)

    def reconcile(self) -> dict[str, Any]:
        """Compare projections with saved events — flag inconsistencies."""
        lock, _, load, _ = self._ctx()
        with lock:
            doc = load()
            issues = []
            fill_by_order: dict[str, float] = {}
            for f in doc.get("fills") or []:
                if not isinstance(f, dict):
                    continue
                oid = str(f.get("order_id") or "")
                fill_by_order[oid] = fill_by_order.get(oid, 0.0) + (_f(f.get("qty")) or 0.0)
            for o in doc.get("orders") or []:
                if not isinstance(o, dict):
                    continue
                oid = str(o.get("id"))
                claimed = _f(o.get("filled_qty")) or 0.0
                summed = fill_by_order.get(oid, 0.0)
                if abs(claimed - summed) > 1e-6 and claimed > 0:
                    issues.append(
                        {
                            "order_id": oid,
                            "issue": "filled_qty_mismatch",
                            "claimed": claimed,
                            "sum_fills": summed,
                        }
                    )
                if o.get("status") == "unknown_reconcile_required":
                    issues.append({"order_id": oid, "issue": "marked_unknown"})
            # Reconstruct cash from starting_cash ± fill notionals (no fees)
            start = float(doc.get("starting_cash") if doc.get("starting_cash") is not None else 100_000.0)
            expected_cash = start
            for f in doc.get("fills") or []:
                if not isinstance(f, dict):
                    continue
                side = str(f.get("side") or "").lower()
                notional = float(f.get("notional") or 0)
                if side == "buy":
                    expected_cash -= notional
                elif side == "sell":
                    expected_cash += notional
            expected_cash = round(expected_cash, 2)
            actual_cash = round(float(doc.get("cash") or 0), 2)
            if abs(expected_cash - actual_cash) > 0.01:
                issues.append(
                    {
                        "issue": "cash_mismatch",
                        "expected_from_fills": expected_cash,
                        "actual": actual_cash,
                        "starting_cash": start,
                    }
                )
            bp = round(float(doc.get("buying_power") or 0), 2)
            if abs(bp - actual_cash) > 0.01:
                issues.append(
                    {
                        "issue": "buying_power_mismatch",
                        "buying_power": bp,
                        "cash": actual_cash,
                        "model": "cash_equals_buying_power_no_margin_no_child_reservation",
                    }
                )
            # OCO: at most one child in a group may be filled; no two open children with oversize qty
            groups: dict[str, list[dict[str, Any]]] = {}
            for o in doc.get("orders") or []:
                if isinstance(o, dict) and o.get("oco_group"):
                    groups.setdefault(str(o["oco_group"]), []).append(o)
            for gid, members in groups.items():
                filled_children = [m for m in members if m.get("status") == "filled"]
                open_children = [
                    m
                    for m in members
                    if m.get("status") in ("accepted", "new", "partially_filled")
                ]
                if len(filled_children) > 1:
                    issues.append({"issue": "oco_double_fill", "oco_group": gid})
                if filled_children and open_children:
                    issues.append(
                        {
                            "issue": "oco_sibling_still_open_after_fill",
                            "oco_group": gid,
                            "open": [m.get("id") for m in open_children],
                        }
                    )
            return {
                "ok": len(issues) == 0,
                "issues": issues,
                "as_of": _utc_now(),
                "label": doc.get("label"),
                "orders": len(doc.get("orders") or []),
                "fills": len(doc.get("fills") or []),
                "cash": doc.get("cash"),
                "buying_power": doc.get("buying_power"),
                "expected_cash_from_fills": expected_cash,
            }

    def store_confirmation(self, token: str, payload: dict[str, Any], *, ttl_sec: int = 300) -> None:
        lock, _, load, save = self._ctx()
        with lock:
            doc = load()
            exp = (datetime.now(timezone.utc) + timedelta(seconds=ttl_sec)).replace(microsecond=0)
            doc.setdefault("pending_confirmations", {})[token] = {
                "payload": payload,
                "expires_at": exp.isoformat().replace("+00:00", "Z"),
                "used": False,
            }
            # prune
            pend = doc["pending_confirmations"]
            if len(pend) > 50:
                items = sorted(pend.items(), key=lambda kv: kv[1].get("expires_at") or "")
                for k, _ in items[:-40]:
                    pend.pop(k, None)
            save(doc)

    def consume_confirmation(self, token: str) -> dict[str, Any]:
        lock, _, load, save = self._ctx()
        with lock:
            doc = load()
            pend = doc.setdefault("pending_confirmations", {})
            row = pend.get(token)
            if not row:
                raise ToolAPIError("invalid_confirmation", "confirmation token unknown", status_code=409)
            if row.get("used"):
                raise ToolAPIError("stale_confirmation", "confirmation already used", status_code=409)
            exp = str(row.get("expires_at") or "")
            if exp and exp < _utc_now():
                raise ToolAPIError("stale_confirmation", "confirmation expired", status_code=409)
            row["used"] = True
            save(doc)
            return dict(row.get("payload") or {})


def doc_label(doc: dict[str, Any]) -> str:
    return str(doc.get("label") or "SIMULATED")


def make_confirmation_token(*parts: str) -> str:
    raw = "|".join(parts) + "|" + secrets.token_hex(8)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]
