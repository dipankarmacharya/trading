"""Phase 5.3.1: mock account ledger mapping + OCO bracket integrity."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ORDERS_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-risk" / "orders-tsla.json"
PLAN_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-budget" / "plan-tsla.json"
NOW = "2026-10-19 10:15"
EXPECT_FP = "c38dc9bf3e621b26"
EXPECT_CASH_AFTER_BUY = 97086.56
PROD = (
    REPO / "trader" / "orders.json",
    REPO / "trader" / "state" / "risk.json",
    REPO / "trader" / "state" / "broker.json",
    REPO / "trader" / "state" / "mock_broker.json",
    REPO / "trader" / "state" / "mock_broker_historical.json",
)


def _sha(p: Path) -> Optional[str]:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def _isolate() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-531-")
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


class MockAccountingOcoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod = {str(p): _sha(p) for p in PROD}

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
        for p in PROD:
            self.assertEqual(_sha(p), self.prod[str(p)], f"production mutated: {p}")

    def _approve_and_fill_parent(self, *, client_order_id: str = "hist-acct-1"):
        prep = self.client.post("/api/tickets/historical/prepare", json={"symbol": "TSLA"})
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
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "index": 1,
                "historical_simulation": True,
                "now": NOW,
                "execution_mode": "fill_parent",
                "client_order_id": client_order_id,
            },
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        self.assertTrue(prev.json()["eligible"], prev.json())
        token = prev.json()["confirmation_token"]
        sub = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
                "client_order_id": client_order_id,
            },
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        return sub.json()

    def test_buy_cash_deduction_and_buying_power(self):
        body = self._approve_and_fill_parent()
        acct = body["result"]["account"]
        self.assertAlmostEqual(float(acct["cash"]), EXPECT_CASH_AFTER_BUY, places=2)
        self.assertAlmostEqual(float(acct["buying_power"]), EXPECT_CASH_AFTER_BUY, places=2)
        ledger = json.loads(
            (self.root / "trader" / "state" / "mock_broker_historical.json").read_text()
        )
        self.assertAlmostEqual(float(ledger["cash"]), EXPECT_CASH_AFTER_BUY, places=2)
        self.assertAlmostEqual(float(ledger["buying_power"]), EXPECT_CASH_AFTER_BUY, places=2)
        self.assertFalse((self.root / "trader" / "state" / "mock_broker.json").is_file())

    def test_historical_account_api_mapping(self):
        self._approve_and_fill_parent()
        hist = self.client.get("/api/broker/mock/account?historical_simulation=true")
        self.assertEqual(hist.status_code, 200, hist.text)
        h = hist.json()
        self.assertEqual(h["label"], "HISTORICAL SIMULATION")
        self.assertTrue(h["historical_simulation"])
        self.assertAlmostEqual(float(h["account"]["cash"]), EXPECT_CASH_AFTER_BUY, places=2)
        self.assertEqual(h["ledger"]["path"], "trader/state/mock_broker_historical.json")
        self.assertEqual(
            h["ledger"]["buying_power_model"],
            "cash_equals_buying_power_no_margin_no_child_reservation",
        )

        live = self.client.get("/api/broker/mock/account")
        self.assertEqual(live.status_code, 200, live.text)
        # Live ledger untouched — still starting cash when empty
        self.assertAlmostEqual(float(live.json()["account"]["cash"]), 100000.0, places=2)
        self.assertEqual(live.json()["ledger"]["mode"], "live_mock")

        # Generic factory account must NOT show hist cash (mapping bug regression)
        factory = self.client.get("/api/broker/account")
        self.assertEqual(factory.status_code, 200)
        self.assertAlmostEqual(float(factory.json()["account"]["cash"]), 100000.0, places=2)

    def test_bracket_parent_children_oco_roles(self):
        body = self._approve_and_fill_parent()
        parent = body["result"]["order"]
        children = body["result"]["children"]
        self.assertEqual(parent["status"], "filled")
        self.assertEqual(len(children), 2)
        roles = {c.get("child_role") for c in children}
        self.assertEqual(roles, {"stop_loss", "take_profit"})
        for c in children:
            self.assertEqual(c["parent_id"], parent["id"])
            self.assertEqual(c["oco_group"], f"oco-{parent['id']}")
            self.assertEqual(c["side"], "sell")
            self.assertEqual(float(c["qty"]), 8.0)
            self.assertEqual(c["status"], "accepted")
        stop = next(c for c in children if c["child_role"] == "stop_loss")
        tp = next(c for c in children if c["child_role"] == "take_profit")
        self.assertEqual(str(stop["stop_price"]), "358.32")
        self.assertEqual(str(tp["limit_price"]), "370.04")

    def test_take_profit_fill_cancels_stop_and_realized_pnl(self):
        self._approve_and_fill_parent(client_order_id="tp-fill")
        orders = self.client.get(
            "/api/broker/mock/orders?status=all&historical_simulation=true"
        ).json()["orders"]
        tp = next(o for o in orders if o.get("child_role") == "take_profit")
        stop = next(o for o in orders if o.get("child_role") == "stop_loss")
        fill = self.client.post(
            f"/api/broker/mock/orders/{tp['id']}/simulate-fill",
            json={"confirm": True, "historical_simulation": True, "price": 370.04},
        )
        self.assertEqual(fill.status_code, 200, fill.text)
        stop2 = self.client.get(
            f"/api/broker/mock/orders/{stop['id']}?historical_simulation=true"
        ).json()["order"]
        self.assertEqual(stop2["status"], "cancelled")
        acct = self.client.get("/api/broker/mock/account?historical_simulation=true").json()
        # Cash: 97086.56 + 8*370.04 = 100046.88
        self.assertAlmostEqual(float(acct["account"]["cash"]), 100046.88, places=2)
        self.assertAlmostEqual(float(acct["ledger"]["realized_pnl_sum"]), round((370.04 - 364.18) * 8, 2), places=2)
        pos = self.client.get("/api/broker/mock/positions?historical_simulation=true").json()
        self.assertEqual(pos["count"], 0)
        recon = self.client.get("/api/broker/mock/reconcile?historical_simulation=true").json()
        self.assertTrue(recon["reconcile"]["ok"], recon)

    def test_stop_fill_cancels_take_profit(self):
        self._approve_and_fill_parent(client_order_id="sl-fill")
        orders = self.client.get(
            "/api/broker/mock/orders?status=all&historical_simulation=true"
        ).json()["orders"]
        stop = next(o for o in orders if o.get("child_role") == "stop_loss")
        tp = next(o for o in orders if o.get("child_role") == "take_profit")
        fill = self.client.post(
            f"/api/broker/mock/orders/{stop['id']}/simulate-fill",
            json={"confirm": True, "historical_simulation": True, "price": 358.32},
        )
        self.assertEqual(fill.status_code, 200, fill.text)
        tp2 = self.client.get(
            f"/api/broker/mock/orders/{tp['id']}?historical_simulation=true"
        ).json()["order"]
        self.assertEqual(tp2["status"], "cancelled")
        acct = self.client.get("/api/broker/mock/account?historical_simulation=true").json()
        self.assertAlmostEqual(float(acct["account"]["cash"]), round(97086.56 + 8 * 358.32, 2), places=2)
        self.assertAlmostEqual(float(acct["ledger"]["realized_pnl_sum"]), round((358.32 - 364.18) * 8, 2), places=2)

    def test_partial_exit_syncs_sibling_qty(self):
        self._approve_and_fill_parent(client_order_id="partial-exit")
        orders = self.client.get(
            "/api/broker/mock/orders?status=all&historical_simulation=true"
        ).json()["orders"]
        tp = next(o for o in orders if o.get("child_role") == "take_profit")
        stop = next(o for o in orders if o.get("child_role") == "stop_loss")
        part = self.client.post(
            f"/api/broker/mock/orders/{tp['id']}/simulate-fill",
            json={
                "confirm": True,
                "historical_simulation": True,
                "qty": 3,
                "price": 370.04,
            },
        )
        self.assertEqual(part.status_code, 200, part.text)
        stop2 = self.client.get(
            f"/api/broker/mock/orders/{stop['id']}?historical_simulation=true"
        ).json()["order"]
        self.assertEqual(stop2["status"], "accepted")
        self.assertEqual(float(stop2["qty"]), 5.0)
        pos = self.client.get("/api/broker/mock/positions?historical_simulation=true").json()
        self.assertEqual(float(pos["positions"][0]["qty"]), 5.0)

    def test_no_double_exit_and_duplicate_fill_blocked(self):
        self._approve_and_fill_parent(client_order_id="no-double")
        orders = self.client.get(
            "/api/broker/mock/orders?status=all&historical_simulation=true"
        ).json()["orders"]
        tp = next(o for o in orders if o.get("child_role") == "take_profit")
        stop = next(o for o in orders if o.get("child_role") == "stop_loss")
        self.assertEqual(
            self.client.post(
                f"/api/broker/mock/orders/{tp['id']}/simulate-fill",
                json={"confirm": True, "historical_simulation": True, "price": 370.04},
            ).status_code,
            200,
        )
        # Sibling cancelled — cannot fill
        bad = self.client.post(
            f"/api/broker/mock/orders/{stop['id']}/simulate-fill",
            json={"confirm": True, "historical_simulation": True, "price": 358.32},
        )
        self.assertEqual(bad.status_code, 409, bad.text)
        # Duplicate fill on already-filled child
        dup = self.client.post(
            f"/api/broker/mock/orders/{tp['id']}/simulate-fill",
            json={"confirm": True, "historical_simulation": True, "price": 370.04},
        )
        self.assertEqual(dup.status_code, 409, dup.text)

    def test_cancelled_cannot_fill(self):
        self._approve_and_fill_parent(client_order_id="cancel-fill")
        orders = self.client.get(
            "/api/broker/mock/orders?status=all&historical_simulation=true"
        ).json()["orders"]
        tp = next(o for o in orders if o.get("child_role") == "take_profit")
        self.client.post(
            f"/api/broker/mock/orders/{tp['id']}/cancel",
            json={"confirm": True, "historical_simulation": True},
        )
        bad = self.client.post(
            f"/api/broker/mock/orders/{tp['id']}/simulate-fill",
            json={"confirm": True, "historical_simulation": True, "price": 370.04},
        )
        self.assertEqual(bad.status_code, 409, bad.text)

    def test_partial_parent_and_restart_persistence(self):
        prep = self.client.post("/api/tickets/historical/prepare", json={"symbol": "TSLA"})
        self.assertEqual(prep.status_code, 200)
        self.client.post(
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
        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "historical_simulation": True,
                "now": NOW,
                "execution_mode": "partial_parent",
                "client_order_id": "partial-parent",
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
                "execution_mode": "partial_parent",
                "client_order_id": "partial-parent",
            },
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        parent = sub.json()["result"]["order"]
        self.assertEqual(parent["status"], "partially_filled")
        self.assertEqual(float(parent["filled_qty"]), 4.0)
        self.assertAlmostEqual(float(sub.json()["result"]["account"]["cash"]), 100000 - 4 * 364.18, places=2)
        children = sub.json()["result"]["children"]
        self.assertEqual(len(children), 2)
        for c in children:
            self.assertEqual(float(c["qty"]), 4.0)

        path = self.root / "trader" / "state" / "mock_broker_historical.json"
        before = path.read_text(encoding="utf-8")

        import importlib
        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        from app.broker.factory import set_adapter_override
        import app.jobs as jobs_mod

        self.client.close()
        set_adapter_override(None)
        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(self.main_mod)
        self.client = TestClient(self.main_mod.app)
        self.assertEqual(path.read_text(encoding="utf-8"), before)
        acct = self.client.get("/api/broker/mock/account?historical_simulation=true").json()
        self.assertAlmostEqual(float(acct["account"]["cash"]), 100000 - 4 * 364.18, places=2)
        recon = self.client.get("/api/broker/mock/reconcile?historical_simulation=true").json()
        self.assertTrue(recon["reconcile"]["ok"], recon)

    def test_no_real_broker_http_and_submit_disabled(self):
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.client.get("/api/broker/mock/account?historical_simulation=true")
            self.client.post("/api/broker/submit", json={})
            urlopen.assert_not_called()
        self.assertEqual(self.client.post("/api/broker/submit", json={}).status_code, 403)

    def test_hist_fill_does_not_touch_live_ledger(self):
        self._approve_and_fill_parent(client_order_id="iso-live")
        self.assertTrue((self.root / "trader" / "state" / "mock_broker_historical.json").is_file())
        self.assertFalse((self.root / "trader" / "state" / "mock_broker.json").is_file())
        live = self.client.get("/api/broker/mock/account").json()
        self.assertAlmostEqual(float(live["account"]["cash"]), 100000.0, places=2)


if __name__ == "__main__":
    unittest.main()
