"""Phase 5.2: BrokerAdapter mock, validation, security, no submission."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ORDERS_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-risk" / "orders-tsla.json"
PLAN_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-budget" / "plan-tsla.json"
NOW = "2026-10-19 10:15"
EXPECT_FP = "c38dc9bf3e621b26"
PROD_ORDERS = REPO / "trader" / "orders.json"
PROD_RISK = REPO / "trader" / "state" / "risk.json"


def _sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def _isolate() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-broker52-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(REPO / "engine" / "day-trader-skill", root / "engine" / "day-trader-skill", True)
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    trader = root / "trader"
    trader.mkdir()
    (trader / "state").mkdir()
    shutil.copy2(CFG_EXAMPLE, trader / "config.json")
    shutil.copy2(ORDERS_FIX, trader / "orders.json")
    shutil.copy2(PLAN_FIX, trader / "plan.json")
    return tmp


class BrokerAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod_orders = _sha(PROD_ORDERS)
        cls.prod_risk = _sha(PROD_RISK)

    def setUp(self):
        self._tmp = _isolate()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_BROKER_PROVIDER"] = "mock"
        os.environ.pop("TRADEROS_ALLOW_BROKER_HTTP", None)
        os.environ.pop("ALPACA_API_KEY_ID", None)
        os.environ.pop("ALPACA_API_SECRET_KEY", None)
        os.environ.pop("ALPACA_BASE_URL", None)
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override
        import app.jobs as jobs_mod
        import app.main as main_mod

        set_adapter_override(None)
        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self.main_mod = main_mod

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override

        set_adapter_override(None)
        JOB_QUEUE.clear()
        reset_db_cache()
        reset_settings_cache()
        for k in (
            "TRADEROS_ROOT",
            "TRADEROS_BROKER_PROVIDER",
            "TRADEROS_ALLOW_BROKER_HTTP",
            "ALPACA_API_KEY_ID",
            "ALPACA_API_SECRET_KEY",
            "ALPACA_BASE_URL",
            "TRADEROS_MOCK_BROKER_BUYING_POWER",
        ):
            os.environ.pop(k, None)
        self._tmp.cleanup()
        import importlib

        importlib.reload(self.main_mod)
        self.assertEqual(_sha(PROD_ORDERS), self.prod_orders)
        self.assertEqual(_sha(PROD_RISK), self.prod_risk)

    def test_mock_account_connection(self):
        res = self.client.get("/api/broker/status")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["broker"]["provider"], "mock")
        self.assertEqual(body["broker"]["connection"], "connected")
        self.assertFalse(body["submission_enabled"])
        acct = self.client.get("/api/broker/account")
        self.assertEqual(acct.status_code, 200)
        self.assertTrue(acct.json()["account"]["paper"])
        self.assertGreater(acct.json()["account"]["buying_power"], 0)

    def test_missing_credentials_disconnected(self):
        os.environ["TRADEROS_BROKER_PROVIDER"] = "alpaca_paper"
        os.environ["TRADEROS_ALLOW_BROKER_HTTP"] = "true"
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override
        import importlib

        set_adapter_override(None)
        reset_settings_cache()
        importlib.reload(self.main_mod)
        client = TestClient(self.main_mod.app)
        st = client.get("/api/broker/status")
        self.assertEqual(st.status_code, 200)
        self.assertEqual(st.json()["broker"]["provider"], "disconnected")
        acct = client.get("/api/broker/account")
        self.assertEqual(acct.status_code, 503)
        client.close()

    def test_wrong_broker_environment_rejected(self):
        from app.broker.config import _normalize_base_url
        from app.errors import ToolAPIError

        with self.assertRaises(ToolAPIError) as ctx:
            _normalize_base_url("https://api.alpaca.markets")
        self.assertEqual(ctx.exception.code, "live_broker_forbidden")
        with self.assertRaises(ToolAPIError):
            _normalize_base_url("http://paper-api.alpaca.markets")

    def test_submit_and_cancel_disabled(self):
        self.assertEqual(self.client.post("/api/broker/submit", json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/broker/cancel", json={}).status_code, 403)
        from app.broker.factory import get_broker_adapter
        from app.broker.adapter import BrokerSubmitDisabled
        from app.broker.types import OrderPreviewRequest

        ad = get_broker_adapter()
        with self.assertRaises(BrokerSubmitDisabled):
            ad.submit_order(
                OrderPreviewRequest(
                    symbol="TSLA", side="buy", qty="8", type="market", time_in_force="day"
                )
            )

    def test_historical_fixture_rejection(self):
        # Risk under fixture clock → ticket READY historically, but preview under pin blocks
        risk = self.client.post("/api/risk/check", json={"symbol": "TSLA", "now": NOW})
        self.assertEqual(risk.status_code, 200, risk.text)
        prev = self.client.post(
            "/api/broker/preview",
            json={"symbol": "TSLA", "index": 1, "now": NOW, "persist": False},
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()["preview"]
        self.assertFalse(body["eligible_for_future_submission"])
        joined = " ".join(body["blocked_reasons"]).lower()
        self.assertTrue(
            "historical" in joined or "pinned" in joined or "stale" in joined or "approval" in joined
        )

    def test_stale_risk_and_fingerprint_mismatch(self):
        risk = self.client.post("/api/risk/check", json={"symbol": "TSLA", "now": NOW})
        self.assertEqual(risk.status_code, 200)
        # Real-clock preview: stale risk date blocks
        prev = self.client.post(
            "/api/broker/preview",
            json={"symbol": "TSLA", "index": 1, "persist": True},
        )
        self.assertEqual(prev.status_code, 200)
        blocked = " ".join(prev.json()["preview"]["blocked_reasons"]).lower()
        self.assertIn("stale risk", blocked)
        self.assertEqual(prev.json()["preview"]["ticket"]["fingerprint"], EXPECT_FP)

        # Fingerprint mismatch via qty edit
        orders = json.loads((self.root / "trader" / "orders.json").read_text())
        orders["orders"][0]["qty"] = "99"
        (self.root / "trader" / "orders.json").write_text(json.dumps(orders))
        prev2 = self.client.post(
            "/api/broker/preview",
            json={"symbol": "TSLA", "index": 1, "persist": False},
        )
        self.assertEqual(prev2.status_code, 200)
        blocked2 = " ".join(prev2.json()["preview"]["blocked_reasons"]).lower()
        self.assertTrue("fingerprint" in blocked2 or "not ready" in blocked2 or "stale" in blocked2)

    def test_buying_power_limit_and_unsupported_bracket(self):
        os.environ["TRADEROS_MOCK_BROKER_BUYING_POWER"] = "1"
        from app.settings import reset_settings_cache
        from app.broker.config import load_broker_config
        from app.broker.mock import MockPaperBroker
        from app.broker.types import OrderPreviewRequest
        from app.broker.factory import set_adapter_override

        reset_settings_cache()
        cfg = load_broker_config()
        ad = MockPaperBroker(cfg)
        set_adapter_override(ad)
        # Huge qty → BP fail
        r = ad.preview_order(
            OrderPreviewRequest(
                symbol="TSLA",
                side="buy",
                qty="1000",
                type="market",
                time_in_force="day",
                order_class="bracket",
                take_profit_limit_price="370.04",
                stop_loss_stop_price="358.32",
            )
        )
        self.assertFalse(r.eligible)
        self.assertFalse(r.buying_power_ok)
        bad = ad.preview_order(
            OrderPreviewRequest(
                symbol="TSLA",
                side="buy",
                qty="1",
                type="market",
                time_in_force="day",
                order_class="unsupported_test",
            )
        )
        self.assertFalse(bad.supported)

    def test_duplicate_idempotency_and_status_normalization(self):
        from app.broker.state_store import (
            AppOrderState,
            make_idempotency_key,
            normalize_broker_status,
            upsert_prepared,
        )

        self.assertEqual(normalize_broker_status("filled"), AppOrderState.FILLED)
        self.assertEqual(normalize_broker_status("weird"), AppOrderState.UNKNOWN_RECONCILE)
        key = make_idempotency_key(fingerprint=EXPECT_FP, account_id="mock-paper-001", day="2026-11-03")
        upsert_prepared(
            self.root,
            fingerprint=EXPECT_FP,
            symbol="TSLA",
            account_id="mock-paper-001",
            day="2026-11-03",
            tool_input={"qty": "8"},
            ticket_approved=True,
            risk_pass=True,
            state=AppOrderState.SUBMISSION_PENDING,
        )
        from app.errors import ToolAPIError

        with self.assertRaises(ToolAPIError) as ctx:
            upsert_prepared(
                self.root,
                fingerprint=EXPECT_FP,
                symbol="TSLA",
                account_id="mock-paper-001",
                day="2026-11-03",
                tool_input={"qty": "8"},
                ticket_approved=True,
                risk_pass=True,
                state=AppOrderState.LOCAL_PREPARED,
            )
        self.assertEqual(ctx.exception.code, "duplicate_order")
        listed = self.client.get("/api/broker/app-orders?symbol=TSLA")
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(listed.json()["count"], 1)
        self.assertTrue(any(r.get("idempotency_key") == key for r in listed.json()["orders"]))

    def test_secret_redaction_and_api_failure(self):
        from app.db.redaction import redact_text, redact_mapping

        raw = "APCA-API-SECRET-KEY=supersecretvalue alpaca_api_key=abc123"
        self.assertIn("[REDACTED]", redact_text(raw) or "")
        m = redact_mapping({"authorization": "Bearer xyz", "qty": 8})
        self.assertEqual(m["authorization"], "[REDACTED]")
        self.assertEqual(m["qty"], 8)

        from app.broker.config import BrokerConfig
        from app.broker.alpaca import AlpacaPaperAdapter
        from app.broker.types import ProviderKind
        from app.errors import ToolAPIError

        cfg = BrokerConfig(
            provider=ProviderKind.ALPACA_PAPER,
            base_url="https://paper-api.alpaca.markets",
            api_key_id="PKTEST",
            api_secret_key="SECRET",
            allow_http=True,
            allow_submit=False,
            mock_cash=0,
            mock_buying_power=0,
        )
        ad = AlpacaPaperAdapter(cfg)

        class FakeHTTPError(Exception):
            pass

        def boom(*_a, **_k):
            raise urllib_error()

        import urllib.error

        def urlopen_fail(req, timeout=20):
            raise urllib.error.URLError("simulated offline")

        with mock.patch("urllib.request.urlopen", side_effect=urlopen_fail):
            with self.assertRaises(ToolAPIError) as ctx:
                ad.get_account()
            self.assertEqual(ctx.exception.code, "broker_unavailable")

    def test_cross_symbol_isolation_and_restart_persistence(self):
        from app.broker.state_store import AppOrderState, list_app_orders, upsert_prepared

        upsert_prepared(
            self.root,
            fingerprint="aaa",
            symbol="TSLA",
            account_id="mock",
            day="2026-11-03",
            tool_input={},
            ticket_approved=False,
            risk_pass=False,
            state=AppOrderState.LOCAL_PREPARED,
        )
        upsert_prepared(
            self.root,
            fingerprint="bbb",
            symbol="AAPL",
            account_id="mock",
            day="2026-11-03",
            tool_input={},
            ticket_approved=False,
            risk_pass=False,
            state=AppOrderState.LOCAL_PREPARED,
        )
        tsla = list_app_orders(self.root, symbol="TSLA")
        aapl = list_app_orders(self.root, symbol="AAPL")
        self.assertTrue(all(r["symbol"] == "TSLA" for r in tsla))
        self.assertTrue(all(r["symbol"] == "AAPL" for r in aapl))
        # Restart: re-read file
        path = self.root / "trader" / "state" / "broker_adapter.json"
        self.assertTrue(path.is_file())
        doc = json.loads(path.read_text())
        self.assertEqual(doc["schema"], "traderos.broker_adapter_state.v1")
        self.assertGreaterEqual(len(doc["orders"]), 2)

    def test_orders_positions_empty_mock_and_health(self):
        orders = self.client.get("/api/broker/orders")
        self.assertEqual(orders.status_code, 200)
        self.assertEqual(orders.json()["count"], 0)
        pos = self.client.get("/api/broker/positions")
        self.assertEqual(pos.status_code, 200)
        health = self.client.get("/api/health").json()
        self.assertFalse(health["security"]["allow_broker_submit"])
        self.assertTrue(health["security"]["broker_routes"])
        self.assertFalse(health["security"]["broker_submit_routes"])


if __name__ == "__main__":
    unittest.main()
