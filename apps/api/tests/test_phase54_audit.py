"""Phase 5.4: security, ledger mapping, isolation, and engine-pin regression.

Never mutates the real repo trader/ workspace historical ledger — uses TRADEROS_ROOT isolate.
"""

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
USER_HIST = REPO / "trader" / "state" / "mock_broker_historical.json"
PROD_PATHS = (
    REPO / "trader" / "orders.json",
    REPO / "trader" / "state" / "risk.json",
    REPO / "trader" / "state" / "broker.json",
    REPO / "trader" / "state" / "mock_broker.json",
    USER_HIST,
)


def _sha(p: Path) -> Optional[str]:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def _tree_sha() -> str:
    root = REPO / "engine" / "day-trader-skill"
    h = hashlib.sha256()
    n = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".git"):
            continue
        # Python bytecode caches appear whenever the engine tests run; not engine content.
        if "__pycache__" in rel.split("/") or rel.endswith(".pyc"):
            continue
        data = p.read_bytes()
        n += 1
        h.update(rel.encode())
        h.update(b"\0")
        h.update(str(len(data)).encode())
        h.update(b"\0")
        h.update(hashlib.sha256(data).digest())
    return f"{n} {h.hexdigest()}"


def _isolate() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-p54-")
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


class Phase54AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod = {str(p): _sha(p) for p in PROD_PATHS}
        for line in (REPO / "ENGINE_SHA.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("content_tree_sha256="):
                cls.expect_tree = line.split("=", 1)[1].strip()
                break
        else:
            raise AssertionError("missing content_tree_sha256")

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
        for p in PROD_PATHS:
            self.assertEqual(_sha(p), self.prod[str(p)], f"production mutated: {p}")

    def test_engine_integrity_pin(self):
        got = _tree_sha()
        self.assertEqual(got, f"85 {self.expect_tree}")

    def test_health_security_defaults(self):
        h = self.client.get("/api/health").json()
        self.assertTrue(h.get("paper") or h.get("security", {}).get("paper_only"))
        # Settings surface
        from app.settings import get_settings

        s = get_settings()
        self.assertEqual(s.host, "127.0.0.1")
        self.assertFalse(s.allow_broker_submit)
        self.assertFalse(s.public_ready)

    def test_generic_broker_writes_forbidden_no_http(self):
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.assertEqual(self.client.post("/api/broker/submit", json={}).status_code, 403)
            self.assertEqual(self.client.post("/api/broker/cancel", json={}).status_code, 403)
            self.client.get("/api/broker/mock/account")
            urlopen.assert_not_called()

    def test_path_traversal_blocked(self):
        bad = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "orders": "/etc/passwd", "now": NOW},
        )
        self.assertIn(bad.status_code, (400, 422, 403), bad.text)

    def test_hist_approval_isolation_and_account_mapping(self):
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
        # Hist yes must not qualify normal mock
        live_prev = self.client.post(
            "/api/broker/mock/preview",
            json={"symbol": "TSLA", "index": 1, "historical_simulation": False},
        )
        self.assertFalse(live_prev.json().get("eligible"))

        prev = self.client.post(
            "/api/broker/mock/preview",
            json={
                "symbol": "TSLA",
                "historical_simulation": True,
                "now": NOW,
                "client_order_id": "p54-1",
            },
        )
        self.assertTrue(prev.json()["eligible"], prev.json())
        token = prev.json()["confirmation_token"]
        sub = self.client.post(
            "/api/broker/mock/submit",
            json={
                "confirmation_token": token,
                "confirm": True,
                "acknowledge_mock_execution": True,
                "historical_simulation": True,
                "client_order_id": "p54-1",
            },
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        cash = float(sub.json()["result"]["account"]["cash"])
        self.assertAlmostEqual(cash, 97086.56, places=2)

        hist_acct = self.client.get("/api/broker/mock/account?historical_simulation=true").json()
        live_acct = self.client.get("/api/broker/mock/account").json()
        factory = self.client.get("/api/broker/account").json()
        self.assertAlmostEqual(float(hist_acct["account"]["cash"]), 97086.56, places=2)
        self.assertEqual(hist_acct["ledger"]["path"], "trader/state/mock_broker_historical.json")
        self.assertAlmostEqual(float(live_acct["account"]["cash"]), 100000.0, places=2)
        self.assertAlmostEqual(float(factory["account"]["cash"]), 100000.0, places=2)

        recon = self.client.get("/api/broker/mock/reconcile?historical_simulation=true").json()
        self.assertTrue(recon["reconcile"]["ok"], recon)
        journal = self.client.get("/api/broker/mock/journal?historical_simulation=true").json()
        self.assertGreaterEqual(journal["count"], 1)

        # Production user hist ledger untouched (asserted in tearDown via PROD_PATHS)

    def test_skills_registered(self):
        from app.paths import TOOL_SCRIPTS

        expected = {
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
        }
        self.assertEqual(set(TOOL_SCRIPTS), expected)
        tools = self.client.get("/api/tools").json()
        self.assertEqual(set(tools["tools"]), expected)

    def test_user_historical_ledger_byte_identical_after_suite_hooks(self):
        """Explicit guard: this test file must not rewrite the user's hist fill."""
        if USER_HIST.is_file():
            doc = json.loads(USER_HIST.read_text(encoding="utf-8"))
            self.assertAlmostEqual(float(doc["cash"]), 97086.56, places=2)
            ids = [o.get("id") for o in doc.get("orders") or [] if isinstance(o, dict)]
            self.assertIn("mock-ord-000001", ids)
            self.assertIn("mock-ord-000002", ids)
            self.assertIn("mock-ord-000003", ids)


if __name__ == "__main__":
    unittest.main()
