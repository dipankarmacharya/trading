"""Phase 5.3: Mock SIMULATED execution, historical isolation, journal."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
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
PROD_MOCK = REPO / "trader" / "state" / "mock_broker.json"


def _sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def _isolate() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-mock53-")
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


class MockExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod = {
            "orders": _sha(PROD_ORDERS),
            "risk": _sha(PROD_RISK),
            "mock": _sha(PROD_MOCK),
        }

    def setUp(self):
        self._tmp = _isolate()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_BROKER_PROVIDER"] = "mock"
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
        for k in ("TRADEROS_ROOT", "TRADEROS_BROKER_PROVIDER"):
            os.environ.pop(k, None)
        self._tmp.cleanup()
        import importlib

        importlib.reload(self.main_mod)
        self.assertEqual(_sha(PROD_ORDERS), self.prod["orders"])
        self.assertEqual(_sha(PROD_RISK), self.prod["risk"])
        self.assertEqual(_sha(PROD_MOCK), self.prod["mock"])

    def _approve_hist(self):
        prep = self.client.post(
            "/api/tickets/historical/prepare",
            json={"symbol": "TSLA"},
        )
        self.assertEqual(prep.status_code, 200, prep.text)
        ok = self.client.post(
            "/api/tickets/historical/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "acknowledge_historical_simulation": True,
                "symbol": "TSLA",
                "now": NOW,
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json().get("approval_ledger"), "trader/state/historical_simulation/broker.json")

    def test_generic_submit_still_disabled_and_no_external_http(self):
        self.assertEqual(self.client.post("/api/broker/submit", json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/broker/cancel", json={}).status_code, 403)
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.client.get("/api/broker/mock/orders")
            urlopen.assert_not_called()

    def test_historical_rejected_in_normal_mode(self):
        self._approve_hist()
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={"symbol": "TSLA", "index": 1, "historical_simulation": False},
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()
        self.assertFalse(body["eligible"])
        joined = " ".join(body["blocked_reasons"]).lower()
        self.assertTrue("stale" in joined or "historical" in joined or "approval" in joined)

    def test_historical_simulation_submit_fill_bracket_and_journal(self):
        self._approve_hist()
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "index": 1,
                "historical_simulation": True,
                "now": NOW,
                "execution_mode": "fill_parent",
            },
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()
        self.assertEqual(body["label"], "HISTORICAL SIMULATION")
        self.assertTrue(body["eligible"], body)
        token = body["confirmation_token"]
        self.assertTrue(token)
        self.assertEqual(body["proposed"]["fingerprint"], EXPECT_FP)
        self.assertEqual(float(body["proposed"]["qty"]), 8.0)

        # Reject without ack
        bad = self.client.post(
            "/api/broker/mock/submit",
            json={"confirmation_token": token, "confirm": True, "historical_simulation": True},
        )
        self.assertEqual(bad.status_code, 400)

        # Fresh token after failed attempt — preview again
        prev2 = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "index": 1,
                "historical_simulation": True,
                "now": NOW,
                "execution_mode": "fill_parent",
                "client_order_id": "hist-tsla-1",
            },
        )
        token = prev2.json()["confirmation_token"]
        sub = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
                "client_order_id": "hist-tsla-1",
            },
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        res = sub.json()["result"]
        parent = res["order"]
        self.assertEqual(parent["status"], "filled")
        self.assertEqual(parent["filled_avg_price"], "364.18")
        self.assertEqual(len(res["children"]), 2)
        self.assertTrue((self.root / "trader" / "state" / "mock_broker_historical.json").is_file())
        self.assertFalse((self.root / "trader" / "state" / "mock_broker.json").is_file())

        # Duplicate client id / token
        dup = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
            },
        )
        self.assertIn(dup.status_code, (409, 400), dup.text)

        # Positions + journal historical only
        pos = self.client.get("/api/broker/mock/positions?historical_simulation=true")
        self.assertEqual(pos.status_code, 200)
        self.assertEqual(pos.json()["count"], 1)
        self.assertEqual(pos.json()["positions"][0]["symbol"], "TSLA")
        live_pos = self.client.get("/api/broker/mock/positions")
        self.assertEqual(live_pos.json()["count"], 0)

        journal = self.client.get("/api/broker/mock/journal?historical_simulation=true")
        self.assertEqual(journal.status_code, 200)
        self.assertGreaterEqual(journal.json()["count"], 1)
        self.assertEqual(journal.json()["journal"][0]["label"], "HISTORICAL SIMULATION")

        # Fill take-profit child → close position + realized PnL + OCO cancel stop
        children = res["children"]
        tp = next(c for c in children if float(c.get("limit_price") or 0) > 360)
        fill = self.client.post(
            f"/api/broker/mock/orders/{tp['id']}/simulate-fill",
            json={"confirm": True, "historical_simulation": True, "price": 370.04},
        )
        self.assertEqual(fill.status_code, 200, fill.text)
        pos2 = self.client.get("/api/broker/mock/positions?historical_simulation=true")
        self.assertEqual(pos2.json()["count"], 0)
        orders = self.client.get("/api/broker/mock/orders?status=all&historical_simulation=true")
        statuses = {o["id"]: o["status"] for o in orders.json()["orders"]}
        stop = next(c for c in children if c["id"] != tp["id"])
        self.assertEqual(statuses[tp["id"]], "filled")
        self.assertEqual(statuses[stop["id"]], "cancelled")

        recon = self.client.get("/api/broker/mock/reconcile?historical_simulation=true")
        self.assertTrue(recon.json()["reconcile"]["ok"])

    def test_reject_mode_and_partial_and_cancel(self):
        self._approve_hist()
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "now": NOW,
                "historical_simulation": True,
                "execution_mode": "reject",
                "client_order_id": "rej-1",
            },
        )
        token = prev.json()["confirmation_token"]
        sub = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
                "execution_mode": "reject",
                "client_order_id": "rej-1",
            },
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        self.assertEqual(sub.json()["result"]["order"]["status"], "rejected")

        prev_p = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "now": NOW,
                "historical_simulation": True,
                "execution_mode": "partial_parent",
                "client_order_id": "part-1",
            },
        )
        token = prev_p.json()["confirmation_token"]
        sub_p = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
                "execution_mode": "partial_parent",
                "client_order_id": "part-1",
            },
        )
        self.assertEqual(sub_p.status_code, 200, sub_p.text)
        parent = sub_p.json()["result"]["order"]
        self.assertEqual(parent["status"], "partially_filled")
        self.assertEqual(float(parent["filled_qty"]), 4.0)

        # Cancel remaining
        can = self.client.post(
            f"/api/broker/mock/orders/{parent['id']}/cancel",
            json={"confirm": True, "historical_simulation": True},
        )
        self.assertEqual(can.status_code, 200, can.text)
        self.assertEqual(can.json()["order"]["status"], "cancelled")

    def test_unsupported_order_and_fingerprint_mismatch(self):
        from app.broker.config import load_broker_config
        from app.broker.mock import MockPaperBroker
        from app.broker.types import OrderPreviewRequest

        cfg = load_broker_config()
        broker = MockPaperBroker(cfg, root=self.root, historical=True)
        bad = broker.preview_order(
            OrderPreviewRequest(
                symbol="TSLA",
                side="buy",
                qty="1",
                type="market",
                time_in_force="day",
                order_class="oco",
            )
        )
        self.assertFalse(bad.supported)

        self._approve_hist()
        hist_orders = self.root / "trader" / "state" / "historical_simulation" / "orders.json"
        orders = json.loads(hist_orders.read_text())
        orders["orders"][0]["qty"] = "99"
        hist_orders.write_text(json.dumps(orders))
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={"symbol": "TSLA", "now": NOW, "historical_simulation": True},
        )
        self.assertEqual(prev.status_code, 200)
        self.assertFalse(prev.json()["eligible"])

    def test_concurrent_submits_preserve_cash(self):
        # Use accept then fill manually to control concurrency on cash
        from app.broker.config import load_broker_config
        from app.broker.mock import MockPaperBroker
        from app.broker.types import OrderPreviewRequest

        cfg = load_broker_config()
        # Lower cash
        os.environ["TRADEROS_MOCK_BROKER_CASH"] = "5000"
        os.environ["TRADEROS_MOCK_BROKER_BUYING_POWER"] = "5000"
        from app.settings import reset_settings_cache

        reset_settings_cache()
        cfg = load_broker_config()
        broker = MockPaperBroker(cfg, root=self.root, historical=False)
        errors = []

        def one(i: int):
            try:
                broker.submit_simulated(
                    OrderPreviewRequest(
                        symbol="AAPL",
                        side="buy",
                        qty="10",
                        type="market",
                        time_in_force="day",
                        order_class="simple",
                        client_order_id=f"c-{i}",
                        fingerprint=f"fp{i}",
                    ),
                    execution_mode="fill_parent",
                    entry_price=100.0,
                    fingerprint=f"fp{i}",
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))

        threads = [threading.Thread(target=one, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        acct = broker.get_account()
        # 5000 cash / 1000 notional => at most 5 fills
        filled = len([o for o in broker.list_orders(status="all", limit=50) if o.status == "filled"])
        self.assertLessEqual(filled, 5)
        self.assertGreaterEqual(float(acct.cash or 0), 0)
        self.assertEqual(filled + len(errors), 8)
        os.environ.pop("TRADEROS_MOCK_BROKER_CASH", None)
        os.environ.pop("TRADEROS_MOCK_BROKER_BUYING_POWER", None)
        reset_settings_cache()

    def test_stale_confirmation(self):
        self._approve_hist()
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={"symbol": "TSLA", "now": NOW, "historical_simulation": True, "client_order_id": "stale-1"},
        )
        token = prev.json()["confirmation_token"]
        # Mutate isolated hist orders after preview (production orders.json is unused)
        hist_orders = self.root / "trader" / "state" / "historical_simulation" / "orders.json"
        orders = json.loads(hist_orders.read_text())
        orders["orders"][0]["qty"] = "7"
        hist_orders.write_text(json.dumps(orders))
        # Re-prepare hist risk so fingerprint no longer matches the token binding
        self.client.post("/api/tickets/historical/prepare", json={"symbol": "TSLA"})
        sub = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
            },
        )
        self.assertIn(sub.status_code, (409, 400), sub.text)


if __name__ == "__main__":
    unittest.main()
