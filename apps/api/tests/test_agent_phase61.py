"""Phase 6.1 — agent registry, permissions, playbooks, evidence, contamination."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures"
ENTRY = FIX / "trader-entry" / "TSLA-2026-10-19-5m.json"
DAILY = FIX / "trader-scanner" / "daily-spark-2026-10-19.json"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
EXPECT_FP = "c38dc9bf3e621b26"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent61-")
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
    # Seed favorites for universe_get
    (trader / "favorites.txt").write_text("NVDA|NVIDIA\nTSLA|Tesla\n", encoding="utf-8")
    (trader / "universe.txt").write_text("TSLA|Tesla, Inc.\n", encoding="utf-8")
    return tmp


class AgentPhase61Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self.prod_hist = REPO / "trader" / "state" / "historical_simulation" / "broker.json"
        self._hist_before = (
            self.prod_hist.read_bytes() if self.prod_hist.is_file() else None
        )

    def tearDown(self):
        self.client.close()
        from app.db.connection import reset_db_cache
        from app.jobs import JOB_QUEUE
        from app.settings import reset_settings_cache

        JOB_QUEUE.clear()
        reset_db_cache()
        reset_settings_cache()
        os.environ.pop("TRADEROS_ROOT", None)
        self._tmp.cleanup()
        import importlib
        import app.main as main_mod

        importlib.reload(main_mod)
        # 14. No mutation of existing saved trading ledgers (repo hist file)
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)

    def test_01_registry_permissions_and_skills(self):
        res = self.client.get("/api/agent/registry")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        summary = body["summary"]
        self.assertGreaterEqual(summary["total_registered"], 40)
        self.assertGreaterEqual(summary["callable"], 25)
        self.assertGreaterEqual(summary["denied"], 10)
        skills = set(summary["original_skills_represented"])
        for need in (
            "scanner",
            "news",
            "entry",
            "exit",
            "timemachine",
            "budget",
            "risk",
            "broker",
            "alerts",
            "analyst",
            "pelosi",
        ):
            self.assertIn(need, skills)
        by_id = {t["tool_id"]: t for t in body["tools"]}
        self.assertTrue(by_id["health_get"]["callable"])
        self.assertEqual(by_id["health_get"]["permission"], "A_READ")
        self.assertFalse(by_id["tickets_approve"]["callable"])
        self.assertEqual(by_id["tickets_approve"]["permission"], "C_SENSITIVE")
        self.assertEqual(by_id["broker_submit"]["permission"], "X_FORBIDDEN")
        self.assertFalse(by_id["shell_exec"]["callable"])

    def test_02_valid_and_invalid_tool_inputs(self):
        ok = self.client.post(
            "/api/agent/tools/invoke",
            json={"tool_id": "health_get", "params": {}},
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertTrue(ok.json()["ok"])
        self.assertIn("evidence", ok.json())
        self.assertIn("evidence_id", ok.json()["evidence"])

        bad = self.client.post(
            "/api/agent/tools/invoke",
            json={"tool_id": "charts_get", "params": {}},
        )
        self.assertEqual(bad.status_code, 400)

        unknown = self.client.post(
            "/api/agent/tools/invoke",
            json={"tool_id": "not_a_tool", "params": {}},
        )
        self.assertEqual(unknown.status_code, 404)

    def test_03_forbidden_broker_and_ticket_writes(self):
        for tid in (
            "tickets_approve",
            "broker_submit",
            "broker_mock_submit",
            "broker_mock_simulate_fill",
            "shell_exec",
            "alerts_add",
            "tickets_historical_prepare",
        ):
            res = self.client.post(
                "/api/agent/tools/invoke",
                json={"tool_id": tid, "params": {"confirm": True}},
            )
            self.assertEqual(res.status_code, 403, f"{tid}: {res.text}")
            self.assertEqual(res.json()["detail"]["error"]["code"], "agent_tool_denied")

    def test_04_stock_analysis_tsla_fixture_exact(self):
        res = self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "stock_analysis",
                "params": {
                    "symbol": "TSLA",
                    "offline": str(ENTRY),
                    "now": "2026-10-19 10:15",
                    "verify_tsla_fixture": True,
                    "include_chart": False,
                },
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        out = res.json()["result"]
        self.assertEqual(out["status"], "CONDITIONS_MET")
        calc = out["calculated_values"]
        self.assertEqual(calc["entry"], 364.18)
        self.assertEqual(calc["stop"], 358.32)
        self.assertEqual(calc["target"], 370.04)
        self.assertEqual(calc["shares"], 8)
        self.assertEqual(calc["planned_risk_usd"], 46.88)
        self.assertEqual(calc["fingerprint"], EXPECT_FP)
        for row in out["fixture_verification"]:
            self.assertTrue(row["ok"], row)
        # provenance
        for ev in out["evidence"]:
            self.assertTrue(ev["evidence_id"].startswith("ev_"))
            self.assertEqual(ev.get("symbol") or "TSLA", "TSLA")
            self.assertIn(ev["actual_data_mode"], ("offline_fixture", "derived_from_entry_or_inline", None) )
            # captured_at is request time; data_as_of should stay classroom clock when set
            if ev["tool_registry_id"] == "entry_check":
                self.assertEqual(ev["data_as_of"], "2026-10-19 10:15")
                self.assertEqual(ev["freshness_class"], "historical_fixture")

    def test_05_waiting_entry_no_invented_plan(self):
        res = self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "stock_analysis",
                "params": {
                    "symbol": "TSLA",
                    "offline": str(ENTRY),
                    "now": "2026-10-19 10:12",
                    "include_chart": False,
                },
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        out = res.json()["result"]
        self.assertEqual(out["status"], "CONDITIONS_NOT_MET")
        self.assertEqual(out["entry_status"], "waiting")
        self.assertNotIn("plan", out)

    def test_06_symbol_contamination_plan_get(self):
        # Write a TSLA analysis first
        self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "stock_analysis",
                "params": {
                    "symbol": "TSLA",
                    "offline": str(ENTRY),
                    "now": "2026-10-19 10:15",
                    "include_chart": False,
                },
            },
        )
        bad = self.client.post(
            "/api/agent/tools/invoke",
            json={"tool_id": "plan_get", "params": {"symbol": "AAPL"}},
        )
        # get_plan raises ToolAPIError 409 — adapter returns ok=False envelope
        self.assertEqual(bad.status_code, 200, bad.text)
        self.assertFalse(bad.json()["ok"])
        self.assertEqual(bad.json()["error_code"], "symbol_mismatch")

    def test_07_sequential_symbols_no_bleed(self):
        # First TSLA
        a = self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "stock_analysis",
                "params": {
                    "symbol": "TSLA",
                    "offline": str(ENTRY),
                    "now": "2026-10-19 10:15",
                    "include_chart": False,
                },
            },
        )
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json()["result"]["symbol"], "TSLA")
        # Second call without offline for NVDA cannot invent fixture defaults
        b = self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "stock_analysis",
                "params": {"symbol": "NVDA", "data_mode": "offline_fixture"},
            },
        )
        self.assertEqual(b.status_code, 400)
        self.assertEqual(b.json()["detail"]["error"]["code"], "cannot_verify")

    def test_08_market_scan_offline(self):
        res = self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "market_scan",
                "params": {
                    "mode": "daily",
                    "offline": str(DAILY),
                    "now": "2026-10-19 09:00",
                    "min_price": 0,
                    "min_volume": 0,
                    "timeout_sec": 90,
                },
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        out = res.json()["result"]
        self.assertIn(out["status"], ("CONDITIONS_MET", "CONDITIONS_NOT_MET"))
        self.assertIsInstance(out["hits"], list)
        self.assertTrue(out["evidence"])

    def test_09_diagnostics_and_account_explain(self):
        d = self.client.post(
            "/api/agent/playbooks/run",
            json={"playbook": "diagnostics", "params": {}},
        )
        self.assertEqual(d.status_code, 200, d.text)
        self.assertEqual(d.json()["result"]["status"], "CONDITIONS_MET")

        a = self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "account_ticket_explain",
                "params": {"historical_simulation": True},
            },
        )
        self.assertEqual(a.status_code, 200, a.text)
        self.assertTrue(a.json()["result"]["historical_simulation"])

    def test_10_stale_watchlist_labeled(self):
        # Empty watchlist missing -> tool error/ok false
        missing = self.client.post(
            "/api/agent/tools/invoke",
            json={"tool_id": "watchlist_get", "params": {}},
        )
        self.assertEqual(missing.status_code, 200)
        self.assertFalse(missing.json()["ok"])

        # After scan, freshness_class is stale_artifact (saved file)
        self.client.post(
            "/api/agent/playbooks/run",
            json={
                "playbook": "market_scan",
                "params": {
                    "mode": "daily",
                    "offline": str(DAILY),
                    "now": "2026-10-19 09:00",
                    "min_price": 0,
                    "min_volume": 0,
                },
            },
        )
        wl = self.client.post(
            "/api/agent/tools/invoke",
            json={"tool_id": "watchlist_get", "params": {}},
        )
        self.assertTrue(wl.json()["ok"])
        self.assertEqual(wl.json()["evidence"]["freshness_class"], "stale_artifact")

    def test_11_unsupported_playbook(self):
        res = self.client.post(
            "/api/agent/playbooks/run",
            json={"playbook": "buy_now_magic", "params": {}},
        )
        self.assertEqual(res.status_code, 404)


if __name__ == "__main__":
    unittest.main()
