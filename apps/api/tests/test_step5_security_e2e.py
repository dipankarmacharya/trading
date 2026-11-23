"""Phase 1 Step 5: security boundaries, E2E research flow, live probe, integrity."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "engine" / "day-trader-skill" / "tests" / "fixtures"
ENTRY = FIX / "trader-entry" / "TSLA-2026-10-19-5m.json"
DAILY = FIX / "trader-scanner" / "daily-spark-2026-10-19.json"
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-step5-")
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
    return tmp


def _wait_job(client: TestClient, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200, res.text
        last = res.json()["job"]
        if last["status"] in {"completed", "failed", "cancelled", "interrupted"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish: {last}")


class SecurityBoundaryTests(unittest.TestCase):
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

    def test_health_step5_security_block(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["phase1_step"], 5)
        self.assertTrue(body["ok"])
        sec = body["security"]
        self.assertTrue(sec["paper_only"])
        self.assertFalse(sec["allow_broker_http"])
        self.assertFalse(sec["allow_broker_submit"])
        # Phase 5.2 exposes read/preview broker routes; submit stays off
        self.assertTrue(sec["broker_routes"])
        self.assertFalse(sec["broker_submit_routes"])
        self.assertFalse(sec["public_ready"])
        self.assertEqual(sec["bind_host_default"], "127.0.0.1")
        self.assertIn("http://localhost:3000", sec["cors_origins"])

    def test_invalid_symbol_rejected(self):
        res = self.client.post(
            "/api/entry/check",
            json={"symbol": "BAD!;rm", "offline": str(ENTRY), "now": "2026-10-19 10:15"},
        )
        self.assertEqual(res.status_code, 422)

    def test_path_traversal_rejected(self):
        res = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": "/etc/passwd",
                "now": "2026-10-19 10:15",
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["detail"]["error"]["code"], "path_not_allowed")

        rel = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": "../../../../../../etc/passwd",
                "now": "2026-10-19 10:15",
            },
        )
        self.assertEqual(rel.status_code, 400)

    def test_invalid_stop_rejected(self):
        res = self.client.post(
            "/api/exit/plan",
            json={
                "symbol": "TSLA",
                "entry": 364.18,
                "or_high": 362.18,
                "or_low": 354.47,
                "stop": "magic-fib",
                "target": "1R",
            },
        )
        self.assertEqual(res.status_code, 422)

    def test_risk_out_outside_workspace_rejected(self):
        # Need orders first
        plan = {
            "symbol": "TSLA",
            "side": "buy",
            "setup": "orb",
            "entry": 364.18,
            "stop": 358.32,
            "target": 370.04,
            "risk_per_share": 5.86,
            "or_high": 362.18,
            "or_low": 354.47,
            "flat_by": "15:55",
            "stop_rule": "or_mid",
            "target_r": 1.0,
        }
        (self.root / "trader" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        sized = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "write": True},
        )
        self.assertEqual(sized.status_code, 200, sized.text)
        bad = self.client.post(
            "/api/risk/check",
            json={
                "symbol": "TSLA",
                "now": "2026-10-19 10:15",
                "out": "/tmp/evil-risk.json",
            },
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["detail"]["error"]["code"], "path_not_allowed")

    def test_no_broker_routes(self):
        for path in (
            "/api/broker/approve",
            "/api/broker/flatten",
            "/api/orders/place",
        ):
            res = self.client.post(path, json={})
            self.assertEqual(res.status_code, 404, path)
        # Phase 5.2: submit/cancel exist but are hard-disabled
        self.assertEqual(self.client.post("/api/broker/submit", json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/broker/cancel", json={}).status_code, 403)

    def test_concurrent_lock_does_not_corrupt_workspace(self):
        from app.lock import WorkspaceLock, WorkspaceLockError
        from app.workspace import ensure_workspace

        ensure_workspace(self.root, force_paper=True)
        errors: list[str] = []

        def writer(tag: str) -> None:
            try:
                with WorkspaceLock(self.root).hold(timeout_sec=5):
                    path = self.root / "trader" / "plan.json"
                    path.write_text(json.dumps({"tag": tag}), encoding="utf-8")
                    time.sleep(0.05)
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if data.get("tag") != tag:
                        errors.append(f"corrupt:{tag}:{data}")
            except WorkspaceLockError as exc:
                errors.append(str(exc))

        threads = [threading.Thread(target=writer, args=(f"t{i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        self.assertEqual(errors, [])
        final = json.loads((self.root / "trader" / "plan.json").read_text(encoding="utf-8"))
        self.assertIn(final.get("tag"), {f"t{i}" for i in range(4)})


class EndToEndResearchFlowTests(unittest.TestCase):
    """scanner → entry → exit → budget → risk using real upstream fixtures only."""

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

    def test_full_supported_scanner_to_risk_flow(self):
        # 1) Scanner daily (offline fixture) — may produce hits
        scan_res = self.client.post(
            "/api/scanner/daily",
            json={
                "offline": str(DAILY),
                "now": "2026-10-19 09:00",
                "min_price": 0,
                "min_volume": 0,
                "timeout_sec": 60,
            },
        )
        self.assertEqual(scan_res.status_code, 200, scan_res.text)
        scan_job = _wait_job(self.client, scan_res.json()["job_id"])
        self.assertEqual(scan_job["status"], "completed", scan_job)
        self.assertIn("scan_id", scan_job["result"])
        self.assertFalse(scan_job["result"].get("zero_matches", True))

        wl = self.client.get("/api/watchlist")
        self.assertEqual(wl.status_code, 200)
        self.assertGreater(wl.json()["data_used"]["hit_count"], 0)

        # 2) Entry check on TSLA fixture (engine-supported offline bars)
        waiting = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": "2026-10-19 10:12",
                "write": False,
            },
        )
        self.assertEqual(waiting.status_code, 200)
        self.assertEqual(waiting.json()["entry"]["status"], "waiting")

        triggered = self.client.post(
            "/api/entry/check",
            json={
                "symbol": "TSLA",
                "offline": str(ENTRY),
                "now": "2026-10-19 10:15",
                "write": True,
            },
        )
        self.assertEqual(triggered.status_code, 200, triggered.text)
        entry = triggered.json()["entry"]
        self.assertEqual(entry["status"], "triggered")
        self.assertEqual(entry["symbol"], "TSLA")
        trigger_px = entry["trigger"]["price"]

        # 3) Exit plan — only with levels from entry / documented OR
        or_hi = entry["opening_range"]["high"]
        or_lo = entry["opening_range"]["low"]
        plan_res = self.client.post(
            "/api/exit/plan",
            json={
                "symbol": "TSLA",
                "entry": trigger_px,
                "or_high": or_hi,
                "or_low": or_lo,
                "stop": "or-mid",
                "target": "1R",
                "now": "2026-10-19 10:15",
                "write": True,
            },
        )
        self.assertEqual(plan_res.status_code, 200, plan_res.text)
        plan = plan_res.json()["plan"]
        self.assertEqual(plan["symbol"], "TSLA")
        self.assertEqual(plan["stop"], 358.32)
        self.assertEqual(plan["target"], 370.04)

        # Symbol mismatch guard
        mismatch = self.client.get("/api/plan", params={"symbol": "AAPL"})
        self.assertEqual(mismatch.status_code, 409)

        # 4) Budget
        budget = self.client.post(
            "/api/budget/size",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "write": True},
        )
        self.assertEqual(budget.status_code, 200, budget.text)
        labeled = budget.json()["budget"]["labeled"]
        self.assertEqual(labeled["shares"], 8)

        # 5) Risk
        risk = self.client.post(
            "/api/risk/check",
            json={"symbol": "TSLA", "now": "2026-10-19 10:15", "no_write": True},
        )
        self.assertEqual(risk.status_code, 200, risk.text)
        summary = risk.json()["risk"]["summary"]
        self.assertTrue(summary["all_pass"])
        self.assertEqual(summary["verdicts"][0]["verdict"], "PASS")

        # History recorded
        runs = self.client.get("/api/history/runs", params={"tool": "risk"})
        self.assertGreaterEqual(runs.json()["total"], 1)
        scans = self.client.get("/api/history/scans", params={"mode": "daily"})
        self.assertGreaterEqual(scans.json()["total"], 1)

        # No live trade execution occurred — paper + no broker routes
        self.assertTrue(risk.json()["paper"])
        self.assertFalse((self.root / "trader" / "state" / "broker.json").exists())


class LiveConnectivityProbeTests(unittest.TestCase):
    """Separate from offline fixture tests — records real network result if available."""

    def test_probe_yahoo_spark_or_report_blocked(self):
        url = (
            "https://query1.finance.yahoo.com/v7/finance/spark"
            "?symbols=AAPL&range=1d&interval=5m"
        )
        result = {
            "attempted": True,
            "url": url,
            "reachable": False,
            "http_status": None,
            "error": None,
            "bytes": 0,
            "note": None,
        }
        try:
            socket.setdefaulttimeout(8)
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "TraderOS-Phase1-Probe/0.1"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = resp.read(65536)
                result["reachable"] = True
                result["http_status"] = getattr(resp, "status", None) or resp.getcode()
                result["bytes"] = len(body)
                result["note"] = "live Yahoo spark responded; offline tests remain authoritative for CI"
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            result["error"] = type(exc).__name__ + ": " + str(exc)
            result["note"] = (
                "network blocked or Yahoo unreachable — offline fixture tests are NOT "
                "confirmation of live connectivity"
            )

        out = REPO / "apps" / "api" / "LIVE_CONNECTIVITY.txt"
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        # Always pass as a recording probe — assertion is that we attempted and wrote the report
        self.assertTrue(result["attempted"])
        self.assertTrue(out.is_file())
        # Expose outcome in test output without failing the suite on offline networks
        print("LIVE_CONNECTIVITY", json.dumps(result))


class EngineIntegrityStep5Tests(unittest.TestCase):
    def test_full_engine_tree_matches_pin(self):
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
            h.update(rel.encode())
            h.update(b"\0")
            h.update(str(len(data)).encode())
            h.update(b"\0")
            h.update(hashlib.sha256(data).digest())
            n += 1
        expected = None
        for line in (REPO / "ENGINE_SHA.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("content_tree_sha256="):
                expected = line.split("=", 1)[1].strip()
        self.assertEqual(n, 85)
        self.assertEqual(h.hexdigest(), expected)


if __name__ == "__main__":
    unittest.main()
