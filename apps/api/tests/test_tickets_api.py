"""Phase 5.1: tickets API wrap of original trader-broker/ticket.py (no broker HTTP)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ORDERS_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-risk" / "orders-tsla.json"
PLAN_FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures" / "trader-budget" / "plan-tsla.json"
NOW = "2026-10-19 10:15"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-tickets-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(
        REPO / "engine" / "day-trader-skill",
        root / "engine" / "day-trader-skill",
        target_is_directory=True,
    )
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    trader = root / "trader"
    trader.mkdir()
    (trader / "state").mkdir()
    shutil.copy2(CFG_EXAMPLE, trader / "config.json")
    shutil.copy2(ORDERS_FIX, trader / "orders.json")
    shutil.copy2(PLAN_FIX, trader / "plan.json")
    return tmp


class TicketsApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        import importlib

        from app.db.connection import reset_db_cache
        import app.jobs as jobs_mod
        import app.main as main_mod

        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE

        JOB_QUEUE.clear()
        reset_db_cache()
        os.environ.pop("TRADEROS_ROOT", None)
        self._tmp.cleanup()
        import importlib
        import app.main as main_mod

        importlib.reload(main_mod)

    def _run_risk(self):
        res = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "now": NOW, "no_write": False},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body.get("risk", {}).get("summary", {}).get("all_pass") or body.get("status") == "ok")
        return body

    def test_show_not_ready_without_risk(self):
        res = self.client.get("/api/tickets?symbol=TSLA&now=" + NOW.replace(" ", "%20"))
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["tickets"]["ticket_count"], 1)
        self.assertEqual(body["tickets"]["ready_count"], 0)
        t = body["tickets"]["tickets"][0]
        self.assertFalse(t["ready"])
        self.assertEqual(t["symbol"], "TSLA")
        self.assertEqual(t["qty"], 8.0)
        self.assertEqual(t["stop"], 358.32)
        self.assertEqual(t["target"], 370.04)
        self.assertEqual(t["entry"], 364.18)
        self.assertEqual(t["max_loss"], 46.88)

    def test_preview_ready_after_risk_matches_engine(self):
        self._run_risk()
        res = self.client.post(
            "/api/tickets/preview",
            json={"symbol": "TSLA", "now": NOW, "persist": True},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["status"], "historical_fixture_ready")
        self.assertEqual(body["tickets"]["ready_count"], 1)
        self.assertEqual(body["tickets"]["historical_fixture_count"], 1)
        self.assertEqual(body["tickets"]["live_ready_count"], 0)
        t = body["tickets"]["tickets"][0]
        self.assertTrue(t["ready"])
        self.assertTrue(t["historical_fixture"])
        self.assertFalse(t["live_ready"])
        self.assertEqual(t["lifecycle"], "historical_fixture_ready")
        self.assertIn("HISTORICAL FIXTURE READY", t["status_display"])
        self.assertTrue(t["fingerprint_match_risk"])
        self.assertEqual(t["tool_input"]["qty"], "8")
        self.assertEqual(t["tool_input"]["stop_loss_stop_price"], "358.32")
        self.assertNotIn("why", t["tool_input"])
        self.assertNotIn("plan", t["tool_input"])
        self.assertFalse(body.get("broker_http"))
        self.assertEqual(body["tickets"]["clock"]["evaluation_today"], "2026-10-19")
        self.assertEqual(body["tickets"]["clock"]["risk_date"], "2026-10-19")
        self.assertTrue(body["tickets"]["clock"]["clock_pinned"])

        from app.tool_runner import ToolRunner

        raw = ToolRunner(self.root).run(
            "broker",
            [
                "show",
                "--json",
                "--orders",
                "trader/orders.json",
                "--config",
                "trader/config.json",
                "--risk",
                "trader/state/risk.json",
                "--state",
                "trader/state/broker.json",
                "--now",
                NOW,
            ],
            timeout_sec=60,
            acquire_lock=False,
            parse_json=True,
        )
        self.assertEqual(raw.exit_code, 0)
        eng = raw.parsed_json[0]
        self.assertEqual(t["fingerprint"], eng["fingerprint"])
        self.assertEqual(t["max_loss"], eng["max_loss"])

    def test_real_clock_rejects_stale_risk_without_mutating_orders(self):
        self._run_risk()
        before = (self.root / "trader" / "orders.json").read_text(encoding="utf-8")
        res = self.client.post(
            "/api/tickets/preview",
            json={"symbol": "TSLA", "persist": False},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["status"], "not_ready")
        t = body["tickets"]["tickets"][0]
        self.assertFalse(t["ready"])
        self.assertFalse(t["live_ready"])
        self.assertFalse(t["historical_fixture"])
        self.assertIn("not today", t["status"].lower())
        self.assertTrue(t["fingerprint_match_risk"])
        self.assertEqual(
            (self.root / "trader" / "orders.json").read_text(encoding="utf-8"),
            before,
        )

    def test_approve_requires_confirm_and_explicit_yes(self):
        self._run_risk()
        no_confirm = self.client.post(
            "/api/tickets/approve",
            json={"index": 1, "reply": "yes", "confirm": False},
        )
        self.assertEqual(no_confirm.status_code, 400)

        bad = self.client.post(
            "/api/tickets/approve",
            json={"index": 1, "reply": "sure", "confirm": True, "now": NOW},
        )
        self.assertEqual(bad.status_code, 422)

        # Fixture clock READY requires explicit historical ack (not live-ready)
        blocked = self.client.post(
            "/api/tickets/approve",
            json={"index": 1, "reply": "yes", "confirm": True, "symbol": "TSLA", "now": NOW},
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["detail"]["error"]["code"], "historical_fixture")

        ok = self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "acknowledge_historical_fixture": True,
                "symbol": "TSLA",
                "now": NOW,
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["status"], "approved_recorded")
        self.assertTrue((self.root / "trader" / "state" / "broker.json").is_file())

        dup = self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "acknowledge_historical_fixture": True,
                "now": NOW,
            },
        )
        # Engine refuses second yes (APPROVED / not ready) — 409 or 422
        self.assertIn(dup.status_code, (409, 422), dup.text)

    def test_decline_and_cancel_alias(self):
        self._run_risk()
        res = self.client.post(
            "/api/tickets/decline",
            json={"index": 1, "confirm": True, "reply": "no thanks", "now": NOW},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["status"], "declined")

    def test_symbol_mismatch_and_missing_orders(self):
        bad = self.client.get("/api/tickets?symbol=KO&now=" + NOW.replace(" ", "%20"))
        self.assertEqual(bad.status_code, 409)
        (self.root / "trader" / "orders.json").unlink()
        miss = self.client.get("/api/tickets")
        self.assertEqual(miss.status_code, 409)

    def test_edited_qty_not_ready(self):
        self._run_risk()
        orders = json.loads((self.root / "trader" / "orders.json").read_text())
        orders["orders"][0]["qty"] = "9"
        (self.root / "trader" / "orders.json").write_text(json.dumps(orders), encoding="utf-8")
        res = self.client.post(
            "/api/tickets/preview",
            json={"now": NOW, "persist": False},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["tickets"]["ready_count"], 0)
        self.assertIn(
            "was not in the last risk check",
            res.json()["tickets"]["tickets"][0]["status"],
        )

    def test_flatten_backup_and_confirmation(self):
        no = self.client.post(
            "/api/tickets/flatten",
            json={"symbol": "TSLA", "qty": 8, "confirm": True, "confirm_replace_orders": False, "now": NOW},
        )
        self.assertEqual(no.status_code, 400)
        ok = self.client.post(
            "/api/tickets/flatten",
            json={
                "symbol": "TSLA",
                "qty": 8,
                "confirm": True,
                "confirm_replace_orders": True,
                "now": NOW,
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["status"], "orders_replaced")
        self.assertTrue(ok.json()["effects"]["backup"])
        orders = json.loads((self.root / "trader" / "orders.json").read_text())
        self.assertEqual(orders["orders"][0]["side"], "sell")
        self.assertEqual(orders["orders"][0]["qty"], "8")

    def test_result_requires_ack_and_evidence(self):
        self._run_risk()
        self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "acknowledge_historical_fixture": True,
                "now": NOW,
            },
        )
        bare = self.client.post(
            "/api/tickets/result",
            json={"index": 1, "status": "placed", "confirm": True, "acknowledge_no_broker": True},
        )
        self.assertEqual(bare.status_code, 400)
        denied = self.client.post(
            "/api/tickets/result",
            json={
                "index": 1,
                "status": "denied",
                "confirm": True,
                "acknowledge_no_broker": True,
                "now": NOW,
            },
        )
        self.assertEqual(denied.status_code, 200, denied.text)

    def test_log_and_history(self):
        self._run_risk()
        self.client.post(
            "/api/tickets/approve",
            json={
                "index": 1,
                "reply": "yes",
                "confirm": True,
                "acknowledge_historical_fixture": True,
                "now": NOW,
            },
        )
        log = self.client.get("/api/tickets/log?now=" + NOW.replace(" ", "%20"))
        self.assertEqual(log.status_code, 200)
        self.assertGreaterEqual(len(log.json()["log"]["records"]), 1)
        hist = self.client.get("/api/tickets/history?symbol=TSLA")
        self.assertEqual(hist.status_code, 200)
        self.assertGreaterEqual(len(hist.json()["history"]["runs"]), 1)

    def test_no_legacy_broker_mutation_routes(self):
        for path in ("/api/broker/approve", "/api/broker/flatten", "/api/orders/place"):
            res = self.client.post(path, json={})
            self.assertEqual(res.status_code, 404, path)
        # Phase 5.2 exposes read/preview broker routes; submit stays disabled
        submit = self.client.post("/api/broker/submit", json={})
        self.assertEqual(submit.status_code, 403, submit.text)
        health = self.client.get("/api/health").json()
        self.assertFalse(health["security"]["allow_broker_http"])
        self.assertFalse(health["security"]["allow_broker_submit"])
        self.assertTrue(health["security"]["broker_routes"])
        self.assertFalse(health["security"]["broker_submit_routes"])


if __name__ == "__main__":
    unittest.main()
