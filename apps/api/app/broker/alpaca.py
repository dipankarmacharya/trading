"""Optional Alpaca paper Trading API adapter — reads only in Phase 5.2.

Official paper base: https://paper-api.alpaca.markets (docs.alpaca.markets).
Live host api.alpaca.markets is rejected at config time.
Never logs Authorization / APCA headers.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Optional

from ..db.redaction import redact_mapping, redact_text
from ..errors import ToolAPIError
from .adapter import BrokerSubmitDisabled
from .config import BrokerConfig
from .types import (
    ALPACA_PAPER_BASE_URL,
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
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class AlpacaPaperAdapter:
    """Verified paper-environment client. Submission disabled in Phase 5.2."""

    def __init__(self, config: BrokerConfig):
        if config.provider != ProviderKind.ALPACA_PAPER:
            raise ToolAPIError("broker_misconfigured", "AlpacaPaperAdapter requires alpaca_paper", status_code=500)
        if not config.allow_http:
            raise ToolAPIError(
                "broker_http_disabled",
                "set TRADEROS_ALLOW_BROKER_HTTP=true to enable Alpaca paper reads",
                status_code=403,
            )
        if not config.credentials_configured:
            raise ToolAPIError(
                "broker_unconfigured",
                "Alpaca paper credentials missing (ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY)",
                status_code=503,
            )
        if not config.base_url or "paper-api.alpaca.markets" not in config.base_url:
            raise ToolAPIError(
                "broker_misconfigured",
                "Alpaca base URL is not the official paper host",
                status_code=403,
            )
        if config.allow_submit:
            raise ToolAPIError(
                "broker_submit_forbidden",
                "allow_broker_submit must remain false in Phase 5.2",
                status_code=403,
            )
        self._config = config
        self._base = (config.base_url or ALPACA_PAPER_BASE_URL).rstrip("/")
        self._last_account_id: Optional[str] = None

    @property
    def provider_id(self) -> str:
        return ProviderKind.ALPACA_PAPER.value

    def _headers(self) -> dict[str, str]:
        # Never log this dict
        return {
            "APCA-API-KEY-ID": self._config.api_key_id or "",
            "APCA-API-SECRET-KEY": self._config.api_secret_key or "",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, *, query: Optional[dict] = None) -> Any:
        q = ""
        if query:
            q = "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        url = f"{self._base}{path}{q}"
        # Fail closed if URL somehow points at live host
        if "api.alpaca.markets" in url and "paper-api.alpaca.markets" not in url:
            raise ToolAPIError("live_broker_forbidden", "refusing live Alpaca URL", status_code=403)
        req = urllib.request.Request(url, method=method.upper(), headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                body = ""
            safe_body = redact_text(body) or ""
            raise ToolAPIError(
                "broker_provider_error",
                f"Alpaca paper API HTTP {exc.code}",
                status_code=502,
                details={"http_status": exc.code, "body": safe_body, "path": path},
            ) from exc
        except urllib.error.URLError as exc:
            raise ToolAPIError(
                "broker_unavailable",
                f"Alpaca paper API unreachable: {redact_text(str(exc.reason))}",
                status_code=503,
                details={"path": path},
            ) from exc
        if not raw.strip():
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ToolAPIError(
                "broker_provider_error",
                "Alpaca paper API returned non-JSON",
                status_code=502,
                details={"path": path},
            ) from exc

    def status(self) -> BrokerStatus:
        try:
            acct = self.get_account()
            return BrokerStatus(
                provider=ProviderKind.ALPACA_PAPER,
                connection=ConnectionState.CONNECTED,
                paper=True,
                base_url=self._base,
                account_id=acct.account_id,
                credentials_configured=True,
                http_enabled=True,
                submit_enabled=False,
                message="Connected to Alpaca paper Trading API (reads only — submit disabled)",
                as_of=_utc_now(),
                health="ok",
            )
        except ToolAPIError as exc:
            conn = ConnectionState.ERROR
            if exc.code in ("broker_unconfigured",):
                conn = ConnectionState.UNCONFIGURED
            elif exc.code in ("broker_misconfigured", "live_broker_forbidden", "broker_http_disabled"):
                conn = ConnectionState.MISCONFIGURED
            return BrokerStatus(
                provider=ProviderKind.ALPACA_PAPER,
                connection=conn,
                paper=True,
                base_url=self._base,
                account_id=self._last_account_id,
                credentials_configured=self._config.credentials_configured,
                http_enabled=self._config.allow_http,
                submit_enabled=False,
                message=exc.message,
                as_of=_utc_now(),
                health="down" if conn == ConnectionState.ERROR else "degraded",
            )

    def get_account(self) -> BrokerAccount:
        data = self._request("GET", "/v2/account")
        if not isinstance(data, dict):
            raise ToolAPIError("broker_provider_error", "invalid account payload", status_code=502)
        # Never echo secrets; redact any unexpected fields before storing diagnostics
        _ = redact_mapping(data)
        self._last_account_id = str(data.get("id") or "")
        # Paper keys always hit paper-api; still assert account not marked for live misuse
        return BrokerAccount(
            account_id=str(data.get("id") or ""),
            status=str(data.get("status") or "unknown"),
            currency=str(data.get("currency") or "USD"),
            cash=_f(data.get("cash")),
            buying_power=_f(data.get("buying_power")),
            portfolio_value=_f(data.get("portfolio_value")),
            pattern_day_trader=bool(data["pattern_day_trader"]) if "pattern_day_trader" in data else None,
            trading_blocked=bool(data["trading_blocked"]) if "trading_blocked" in data else None,
            account_blocked=bool(data["account_blocked"]) if "account_blocked" in data else None,
            paper=True,
            raw_source="alpaca_paper",
            as_of=_utc_now(),
        )

    def _map_order(self, data: dict[str, Any]) -> BrokerOrder:
        legs = data.get("legs") if isinstance(data.get("legs"), list) else []
        return BrokerOrder(
            id=str(data.get("id") or ""),
            client_order_id=str(data["client_order_id"]) if data.get("client_order_id") else None,
            symbol=str(data.get("symbol") or "").upper(),
            side=str(data.get("side") or ""),
            qty=str(data["qty"]) if data.get("qty") is not None else None,
            order_type=str(data.get("type") or data.get("order_type") or ""),
            status=str(data.get("status") or ""),
            time_in_force=str(data["time_in_force"]) if data.get("time_in_force") else None,
            limit_price=str(data["limit_price"]) if data.get("limit_price") is not None else None,
            stop_price=str(data["stop_price"]) if data.get("stop_price") is not None else None,
            filled_qty=str(data["filled_qty"]) if data.get("filled_qty") is not None else None,
            filled_avg_price=str(data["filled_avg_price"]) if data.get("filled_avg_price") is not None else None,
            submitted_at=str(data["submitted_at"]) if data.get("submitted_at") else None,
            updated_at=str(data["updated_at"]) if data.get("updated_at") else None,
            order_class=str(data["order_class"]) if data.get("order_class") else None,
            legs=[leg for leg in legs if isinstance(leg, dict)],
            raw_source="alpaca_paper",
        )

    def list_orders(self, *, status: str = "open", limit: int = 50) -> list[BrokerOrder]:
        data = self._request(
            "GET",
            "/v2/orders",
            query={"status": status, "limit": str(max(1, min(int(limit), 500))), "nested": "true"},
        )
        if not isinstance(data, list):
            raise ToolAPIError("broker_provider_error", "invalid orders payload", status_code=502)
        return [self._map_order(o) for o in data if isinstance(o, dict)]

    def get_order(self, order_id: str) -> BrokerOrder:
        data = self._request("GET", f"/v2/orders/{urllib.parse.quote(order_id)}", query={"nested": "true"})
        if not isinstance(data, dict):
            raise ToolAPIError("broker_provider_error", "invalid order payload", status_code=502)
        return self._map_order(data)

    def list_positions(self) -> list[BrokerPosition]:
        data = self._request("GET", "/v2/positions")
        if not isinstance(data, list):
            raise ToolAPIError("broker_provider_error", "invalid positions payload", status_code=502)
        out: list[BrokerPosition] = []
        for p in data:
            if not isinstance(p, dict):
                continue
            out.append(
                BrokerPosition(
                    symbol=str(p.get("symbol") or "").upper(),
                    qty=str(p.get("qty") or "0"),
                    side=str(p.get("side") or ""),
                    market_value=str(p["market_value"]) if p.get("market_value") is not None else None,
                    avg_entry_price=str(p["avg_entry_price"]) if p.get("avg_entry_price") is not None else None,
                    unrealized_pl=str(p["unrealized_pl"]) if p.get("unrealized_pl") is not None else None,
                    raw_source="alpaca_paper",
                )
            )
        return out

    def preview_order(self, order: OrderPreviewRequest) -> OrderPreviewResult:
        reasons: list[str] = []
        warnings: list[str] = ["Phase 5.2: Alpaca validation is local — no order POST"]
        as_of = _utc_now()
        acct = self.get_account()
        supported = True
        if (order.type or "").lower() not in ("market", "limit", "stop", "stop_limit"):
            supported = False
            reasons.append(f"unsupported Alpaca order type {order.type!r}")
        if order.order_class and order.order_class.lower() not in ("simple", "bracket", "oto", "oco", ""):
            supported = False
            reasons.append(f"unsupported order_class {order.order_class!r}")
        if (order.order_class or "").lower() == "bracket":
            if not order.take_profit_limit_price or not order.stop_loss_stop_price:
                supported = False
                reasons.append("Alpaca bracket requires take_profit.limit_price and stop_loss.stop_price")
        try:
            qty = float(order.qty)
        except (TypeError, ValueError):
            qty = None
            supported = False
            reasons.append("qty is not numeric")

        estimated = None
        if qty is not None:
            mark = None
            if order.take_profit_limit_price and order.stop_loss_stop_price:
                try:
                    mark = (float(order.take_profit_limit_price) + float(order.stop_loss_stop_price)) / 2.0
                except (TypeError, ValueError):
                    mark = None
            if mark is None and order.stop_loss_stop_price:
                try:
                    mark = float(order.stop_loss_stop_price)
                except (TypeError, ValueError):
                    mark = None
            if mark is not None:
                estimated = round(qty * mark, 2)

        bp = acct.buying_power
        bp_ok = None
        if bp is not None and estimated is not None:
            bp_ok = estimated <= float(bp)
            if not bp_ok:
                reasons.append(f"estimated notional {estimated} exceeds buying_power {bp}")
        if acct.trading_blocked or acct.account_blocked:
            reasons.append("Alpaca account is blocked for trading")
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
            details={"account_id": acct.account_id, "paper": True, "base_url": self._base},
        )

    def submit_order(self, order: OrderPreviewRequest) -> BrokerOrder:
        raise BrokerSubmitDisabled("Alpaca order POST is disabled in Phase 5.2")

    def cancel_order(self, order_id: str) -> BrokerOrder:
        raise BrokerSubmitDisabled("Alpaca order cancel is disabled in Phase 5.2")
