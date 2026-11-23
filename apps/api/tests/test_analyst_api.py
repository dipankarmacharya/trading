"""Phase 4.2: analyst API wrap of original trader-analyst/facts.py (offline fixtures)."""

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
OFFLINE = "engine/day-trader-skill/tests/fixtures/trader-analyst"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-analyst-")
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


class AnalystApiTests(unittest.TestCase):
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
        self.main_mod = main_mod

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

    def test_supported_financial_facts_offline_aapl(self):
        res = self.client.post(
            "/api/analyst/research",
            json={
                "symbol": "AAPL",
                "offline": OFFLINE,
                "quarters": 4,
                "no_filings": True,
                "persist": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertIn("analyst", body)
        analyst = body["analyst"]
        self.assertFalse(analyst["empty"])
        self.assertEqual(analyst["company_count"], 1)
        co = analyst["companies"][0]
        self.assertEqual(co["ticker"], "AAPL")
        self.assertEqual(co["entity"], "Apple Inc.")
        self.assertEqual(co["cik"], "0000320193")
        self.assertEqual(len(co["rows"]), 4)
        latest = co["rows"][0]
        self.assertEqual(latest["end"], "2026-06-27")
        self.assertEqual(latest["fiscal"], "Q3 2026")
        self.assertEqual(latest["revenue"], 109417000000)
        self.assertEqual(latest["eps_diluted"], 2.02)
        self.assertEqual(latest["gross_margin"], 50.1)
        self.assertEqual(latest["revenue_yoy"], 16.4)
        self.assertEqual(latest["field_origins"]["revenue"], "reported")
        self.assertEqual(latest["field_origins"]["gross_margin"], "derived")
        self.assertEqual(co["ttm"]["eps_diluted"], 8.71)
        self.assertEqual(co["ttm"]["field_origins"]["revenue"], "derived")
        self.assertIn("field_catalog", analyst)
        self.assertTrue(body.get("fresh"))
        self.assertFalse(body.get("from_cache"))
        snap = self.root / "trader" / "analyst_latest.json"
        self.assertTrue(snap.is_file())

    def test_offline_fixture_parity_with_facts_py(self):
        """Exact parity on dollar/EPS/margins vs invoking facts.py --json."""
        import subprocess
        import sys

        proc = subprocess.run(
            [
                sys.executable,
                str(REPO / "engine/day-trader-skill/trader-analyst/facts.py"),
                "AAPL",
                "--offline",
                str(REPO / "engine/day-trader-skill/tests/fixtures/trader-analyst"),
                "--json",
                "--quarters",
                "4",
                "--no-filings",
            ],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        engine = json.loads(proc.stdout)[0]["result"]

        res = self.client.post(
            "/api/analyst/research",
            json={
                "tickers": ["AAPL"],
                "offline": OFFLINE,
                "quarters": 4,
                "no_filings": True,
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        api_co = res.json()["analyst"]["companies"][0]
        for i, erow in enumerate(engine["rows"]):
            arow = api_co["rows"][i]
            for key in (
                "end",
                "start",
                "fiscal",
                "derived",
                "revenue",
                "gross_profit",
                "operating_income",
                "net_income",
                "eps_diluted",
                "gross_margin",
                "operating_margin",
                "net_margin",
                "revenue_yoy",
                "net_income_yoy",
                "eps_yoy",
            ):
                self.assertEqual(arow.get(key), erow.get(key), f"row{i}.{key}")
        self.assertEqual(api_co["ttm"]["revenue"], engine["ttm"]["revenue"])
        self.assertEqual(api_co["ttm"]["net_income"], engine["ttm"]["net_income"])
        self.assertEqual(api_co["ttm"]["eps_diluted"], engine["ttm"]["eps_diluted"])
        self.assertEqual(api_co["concepts"], engine["concepts"])

    def test_unknown_ticker(self):
        res = self.client.post(
            "/api/analyst/research",
            json={"symbol": "ZZZZ", "offline": OFFLINE, "persist": False},
        )
        self.assertEqual(res.status_code, 400, res.text)
        detail = res.json().get("detail") or {}
        err = detail.get("error") if isinstance(detail, dict) else {}
        self.assertEqual((err or {}).get("code"), "unknown_ticker")
        self.assertIn("CIK", (err or {}).get("message", "") + res.text)

    def test_missing_prerequisite(self):
        res = self.client.post("/api/analyst/research", json={"persist": False})
        self.assertEqual(res.status_code, 422)

    def test_tickers_and_cik_xor(self):
        res = self.client.post(
            "/api/analyst/research",
            json={"symbol": "AAPL", "cik": "320193", "offline": OFFLINE},
        )
        self.assertEqual(res.status_code, 422)

    def test_cik_lookup_offline(self):
        res = self.client.post(
            "/api/analyst/research",
            json={
                "cik": "320193",
                "offline": OFFLINE,
                "quarters": 2,
                "no_filings": True,
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        cos = res.json()["analyst"]["companies"]
        self.assertEqual(len(cos), 1)
        self.assertEqual(cos[0]["cik"], "0000320193")

    def test_quarters_out_of_range(self):
        res = self.client.post(
            "/api/analyst/research",
            json={"symbol": "AAPL", "quarters": 99, "offline": OFFLINE},
        )
        self.assertEqual(res.status_code, 422)

    def test_metrics_write(self):
        res = self.client.post(
            "/api/analyst/research",
            json={
                "tickers": ["AAPL", "KO"],
                "offline": OFFLINE,
                "write_metrics": True,
                "no_filings": True,
                "persist": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        metrics = self.root / "trader" / "metrics.json"
        self.assertTrue(metrics.is_file(), res.json().get("wrote"))
        data = json.loads(metrics.read_text())
        rows = {r["ticker"]: r for r in data["companies"]}
        self.assertEqual(sorted(rows), ["AAPL", "KO"])
        self.assertEqual(rows["AAPL"]["eps_ttm"], 8.71)

    def test_source_attribution_and_units(self):
        res = self.client.post(
            "/api/analyst/research",
            json={
                "symbol": "AAPL",
                "offline": OFFLINE,
                "quarters": 2,
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        co = res.json()["analyst"]["companies"][0]
        self.assertIn("SEC", co["source"])
        latest = co["rows"][0]
        # Raw dollars (not millions) — units preserved from engine
        self.assertGreater(latest["revenue"], 1e9)
        self.assertLess(latest["eps_diluted"], 100)
        self.assertIsNotNone(latest.get("end"))
        self.assertIsNotNone(latest.get("fiscal"))

    def test_ko_data_lag_note(self):
        res = self.client.post(
            "/api/analyst/research",
            json={
                "symbol": "KO",
                "offline": OFFLINE,
                "no_filings": False,
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        co = res.json()["analyst"]["companies"][0]
        self.assertTrue(co.get("note") or any("lag" in u.lower() or "facts" in u.lower()
                                              for u in res.json().get("unconfirmed") or []))

    def test_latest_and_stale_and_cross_symbol(self):
        r1 = self.client.post(
            "/api/analyst/research",
            json={
                "symbol": "AAPL",
                "offline": OFFLINE,
                "quarters": 2,
                "no_filings": True,
                "persist": True,
            },
        )
        self.assertEqual(r1.status_code, 200, r1.text)

        latest = self.client.get("/api/analyst/latest?symbol=AAPL")
        self.assertEqual(latest.status_code, 200, latest.text)
        body = latest.json()
        self.assertTrue(body.get("from_cache"))
        self.assertEqual(body["analyst"]["companies"][0]["ticker"], "AAPL")

        mismatch = self.client.get("/api/analyst/latest?symbol=KO")
        self.assertEqual(mismatch.status_code, 409, mismatch.text)

        snap_path = self.root / "trader" / "analyst_latest.json"
        doc = json.loads(snap_path.read_text())
        doc["retrieved_at"] = "2020-01-01T00:00:00Z"
        doc["analyst"]["retrieved_at"] = "2020-01-01T00:00:00Z"
        snap_path.write_text(json.dumps(doc))
        stale = self.client.get("/api/analyst/latest?symbol=AAPL")
        self.assertEqual(stale.status_code, 200, stale.text)
        self.assertTrue(stale.json().get("stale"))
        self.assertEqual(stale.json().get("status"), "stale_cache")

    def test_get_symbol_convenience(self):
        # Uses live path unless we only hit research; GET /{symbol} has no offline —
        # so exercise via research alias only when SEC unavailable. Use POST instead
        # and ensure route exists for OpenAPI.
        # Read paths from the OpenAPI schema: works across FastAPI versions
        # (newer FastAPI nests included routers, which have no .path).
        routes = set(self.client.get("/openapi.json").json()["paths"])
        self.assertIn("/api/analyst/{symbol}", routes)
        self.assertIn("/api/analyst/research", routes)
        self.assertIn("/api/analyst/latest", routes)

    def test_path_traversal_offline_rejected(self):
        res = self.client.post(
            "/api/analyst/research",
            json={"symbol": "AAPL", "offline": "../../etc/passwd", "persist": False},
        )
        self.assertIn(res.status_code, (400, 422), res.text)

    def test_sec_connectivity_failure_preserves_prior(self):
        # Seed a good snapshot
        ok = self.client.post(
            "/api/analyst/research",
            json={
                "symbol": "AAPL",
                "offline": OFFLINE,
                "quarters": 2,
                "no_filings": True,
                "persist": True,
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        prior = json.loads((self.root / "trader" / "analyst_latest.json").read_text())

        # Live call with placeholder UA (config.example) refuses SEC — must not wipe snapshot
        old_ua = os.environ.pop("SEC_USER_AGENT", None)
        try:
            fail = self.client.post(
                "/api/analyst/research",
                json={"symbol": "AAPL", "persist": True},
            )
        finally:
            if old_ua is not None:
                os.environ["SEC_USER_AGENT"] = old_ua
        self.assertIn(fail.status_code, (400, 422), fail.text)
        after = json.loads((self.root / "trader" / "analyst_latest.json").read_text())
        self.assertEqual(after["run_id"], prior["run_id"])
        self.assertEqual(after["analyst"]["companies"][0]["ticker"], "AAPL")

    def test_blank_margin_not_zero_in_catalog_note(self):
        res = self.client.post(
            "/api/analyst/research",
            json={
                "symbol": "AAPL",
                "offline": OFFLINE,
                "quarters": 1,
                "no_filings": True,
                "persist": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        note = res.json().get("note") or ""
        self.assertIn("Blank margins are not zeros", note)
        catalog = res.json()["analyst"]["field_catalog"]
        self.assertEqual(catalog["gross_margin"]["origin"], "derived")
        self.assertEqual(catalog["revenue"]["origin"], "reported")


@unittest.skipUnless(
    os.environ.get("TRADEROS_LIVE_SEC") == "1",
    "set TRADEROS_LIVE_SEC=1 with a real sec_user_agent to run live SEC retrieval",
)
class AnalystLiveSecTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        # Prefer real UA from repo trader/config if present
        real_cfg = REPO / "trader" / "config.json"
        if real_cfg.is_file():
            shutil.copy2(real_cfg, self.root / "trader" / "config.json")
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

    def test_live_aapl_research(self):
        res = self.client.post(
            "/api/analyst/research",
            json={"symbol": "AAPL", "quarters": 2, "persist": False, "timeout_sec": 90},
        )
        self.assertEqual(res.status_code, 200, res.text)
        co = res.json()["analyst"]["companies"][0]
        self.assertEqual(co["ticker"], "AAPL")
        self.assertTrue(co["rows"])
        print("LIVE_SEC_OK", co["rows"][0].get("fiscal"), co["rows"][0].get("end"))


if __name__ == "__main__":
    unittest.main()
