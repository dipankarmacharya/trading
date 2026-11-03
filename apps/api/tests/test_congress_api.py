"""Phase 4.4: congress API wrap of original trader-pelosi/ptr.py (offline fixtures)."""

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
OFFLINE_ZIP = "engine/day-trader-skill/tests/fixtures/trader-pelosi/2026FD.zip"
PTR_TEXT = "engine/day-trader-skill/tests/fixtures/trader-pelosi/ptr-20035143.txt"
PTR_ABS = REPO / "engine/day-trader-skill/tests/fixtures/trader-pelosi/ptr-20035143.txt"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-congress-")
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


class CongressApiTests(unittest.TestCase):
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

    def test_index_offline_pelosi(self):
        res = self.client.post(
            "/api/congress/research",
            json={
                "member": "pelosi",
                "year": 2026,
                "offline": OFFLINE_ZIP,
                "persist": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        filings = body["congress"]["filings"]
        self.assertEqual(len(filings), 4)
        ids = [f["doc_id"] for f in filings]
        self.assertEqual(ids, ["20035553", "20035143", "20034836", "20033725"])
        self.assertEqual(filings[0]["chamber"], "House")
        self.assertTrue(filings[1]["url"].startswith("https://disclosures-clerk.house.gov/"))
        self.assertTrue((self.root / "trader" / "congress_latest.json").is_file())

        # Match original ptr.py index --json on same fixture
        from app.tool_runner import ToolRunner

        raw = ToolRunner(self.root).run(
            "pelosi",
            ["index", "--json", "--member", "pelosi", "--year", "2026", "--offline", OFFLINE_ZIP],
            timeout_sec=60,
            acquire_lock=False,
            parse_json=True,
        )
        self.assertEqual(raw.exit_code, 0)
        self.assertIsInstance(raw.parsed_json, list)
        self.assertEqual([r["doc_id"] for r in raw.parsed_json], ids)

    def test_index_symbol_filter_hides_filings(self):
        res = self.client.post(
            "/api/congress/research",
            json={
                "member": "pelosi",
                "year": 2026,
                "offline": OFFLINE_ZIP,
                "symbol": "BE",
                "persist": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["status"], "empty")
        self.assertEqual(body["congress"]["filing_count"], 0)
        self.assertEqual(len(body["congress"]["filings_all"]), 4)
        self.assertTrue(
            any("no tickers" in u.lower() for u in body.get("unconfirmed") or [])
        )

    def test_parse_fixture_amounts_and_dates(self):
        res = self.client.post(
            "/api/congress/parse",
            json={"text_file": PTR_TEXT, "persist": True},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        rows = body["congress"]["rows"]
        self.assertEqual(len(rows), 7)
        calls = [r for r in rows if r.get("ticker") == "BE" and r.get("asset_type") == "OP"]
        self.assertEqual(len(calls), 2)
        big = calls[0]
        self.assertEqual(big["amount"], "$1,000,001 - $5,000,000")
        self.assertEqual(big["amount_low"], 1000001)
        self.assertEqual(big["amount_high"], 5000000)
        self.assertEqual(big["date"], "2026-07-24")
        self.assertEqual(big["filed"], "2026-08-21")
        self.assertEqual(big["days_to_disclose"], 28)
        llc = rows[-1]
        self.assertIsNone(llc.get("ticker"))
        self.assertFalse(llc.get("ticker_verified"))

        # Symbol filter isolation
        be = self.client.post(
            "/api/congress/parse",
            json={"text_file": PTR_TEXT, "symbol": "BE", "persist": False},
        )
        self.assertEqual(be.status_code, 200)
        be_rows = be.json()["congress"]["rows"]
        self.assertTrue(all(r.get("ticker") == "BE" for r in be_rows))
        self.assertGreaterEqual(len(be_rows), 3)

        ko = self.client.post(
            "/api/congress/parse",
            json={"text_file": PTR_TEXT, "symbol": "KO", "persist": False},
        )
        self.assertEqual(ko.status_code, 200)
        self.assertEqual(ko.json()["status"], "empty")
        self.assertEqual(ko.json()["congress"]["row_count"], 0)

    def test_parse_matches_original_ptr(self):
        from app.tool_runner import ToolRunner

        raw = ToolRunner(self.root).run(
            "pelosi",
            ["parse", PTR_TEXT, "--json"],
            timeout_sec=60,
            acquire_lock=False,
            parse_json=True,
        )
        api = self.client.post(
            "/api/congress/parse",
            json={"text_file": PTR_TEXT, "persist": False},
        )
        self.assertEqual(api.status_code, 200)
        eng = raw.parsed_json
        shaped = api.json()["congress"]["reports"][0]
        self.assertEqual(shaped["doc_id"], eng["doc_id"])
        self.assertEqual(len(shaped["rows"]), len(eng["rows"]))
        for a, b in zip(shaped["rows"], eng["rows"]):
            self.assertEqual(a["amount"], b["amount"])
            self.assertEqual(a["date"], b["date"])
            self.assertEqual(a.get("ticker"), (b.get("ticker") or None) and str(b["ticker"]).upper() if b.get("ticker") else None)

    def test_new_offline_dry_run(self):
        res = self.client.post(
            "/api/congress/new",
            json={
                "member": "pelosi",
                "year": 2026,
                "offline": OFFLINE_ZIP,
                "today": "2026-10-13",
                "dry_run": True,
                "persist": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body.get("has_new") or body["status"] == "ok")
        self.assertGreaterEqual(body["congress"]["filing_count"], 1)
        self.assertFalse((self.root / "trader" / "state" / "pelosi.json").is_file())

    def test_new_writes_state_then_empty(self):
        first = self.client.post(
            "/api/congress/new",
            json={
                "member": "pelosi",
                "year": 2026,
                "offline": OFFLINE_ZIP,
                "today": "2026-10-13",
                "persist": True,
            },
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertTrue(first.json().get("has_new"))
        self.assertTrue((self.root / "trader" / "state" / "pelosi.json").is_file())
        second = self.client.post(
            "/api/congress/new",
            json={
                "member": "pelosi",
                "year": 2026,
                "offline": OFFLINE_ZIP,
                "today": "2026-10-13",
                "persist": True,
            },
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["status"], "empty")
        self.assertFalse(second.json().get("has_new"))

    def test_invalid_doc_id_and_path_traversal(self):
        bad = self.client.post("/api/congress/fetch", json={"doc_id": "../etc/passwd"})
        self.assertEqual(bad.status_code, 422)

        trav = self.client.post(
            "/api/congress/parse",
            json={"text_file": "../../../etc/passwd"},
        )
        self.assertIn(trav.status_code, (400, 422))

        outside = self.client.post(
            "/api/congress/parse",
            json={"text_file": "/etc/hosts"},
        )
        self.assertIn(outside.status_code, (400, 422))

    def test_import_text_then_parse(self):
        text = PTR_ABS.read_text(encoding="utf-8")
        imp = self.client.post(
            "/api/congress/import-text",
            json={"text": text, "doc_id": "20035143"},
        )
        self.assertEqual(imp.status_code, 200, imp.text)
        path = imp.json()["path"]
        self.assertTrue(path.startswith("trader/state/ptr-text/"))
        parsed = self.client.post(
            "/api/congress/parse",
            json={"text_file": path, "persist": True},
        )
        self.assertEqual(parsed.status_code, 200, parsed.text)
        self.assertEqual(parsed.json()["congress"]["row_count"], 7)

    def test_malformed_and_empty_text(self):
        empty = self.client.post("/api/congress/import-text", json={"text": "   "})
        self.assertEqual(empty.status_code, 400)

        rel = "trader/state/ptr-text/malformed.txt"
        (self.root / "trader" / "state" / "ptr-text").mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text("not a ptr at all\n", encoding="utf-8")
        bad = self.client.post("/api/congress/parse", json={"text_file": rel, "persist": False})
        # Engine may return empty rows or refuse — either is honest, not fabricated
        self.assertIn(bad.status_code, (200, 422))
        if bad.status_code == 200:
            self.assertTrue(
                bad.json()["congress"]["empty"] or bad.json()["congress"]["row_count"] == 0
            )

    def test_latest_history_and_cross_symbol(self):
        self.client.post(
            "/api/congress/parse",
            json={"text_file": PTR_TEXT, "symbol": "BE", "persist": True},
        )
        latest = self.client.get("/api/congress/latest?symbol=BE")
        self.assertEqual(latest.status_code, 200)
        self.assertGreater(latest.json()["congress"]["row_count"], 0)
        self.assertTrue(all(r["ticker"] == "BE" for r in latest.json()["congress"]["rows"]))

        other = self.client.get("/api/congress/latest?symbol=KO")
        # Filter may yield empty or mismatch depending on snapshot filter_symbol
        self.assertIn(other.status_code, (200, 409))
        if other.status_code == 200:
            self.assertEqual(other.json()["congress"]["row_count"], 0)

        hist = self.client.get("/api/congress/history")
        self.assertEqual(hist.status_code, 200)
        self.assertGreaterEqual(len(hist.json()["history"]["runs"]), 1)

    def test_missing_latest(self):
        res = self.client.get("/api/congress/latest")
        self.assertEqual(res.status_code, 404)

    def test_invalid_member_and_year(self):
        bad = self.client.post(
            "/api/congress/research",
            json={"member": "pelosi; rm -rf /", "offline": OFFLINE_ZIP},
        )
        self.assertEqual(bad.status_code, 400)

        year = self.client.post(
            "/api/congress/research",
            json={"year": 1999, "offline": OFFLINE_ZIP},
        )
        self.assertEqual(year.status_code, 422)

    def test_source_url_sanitized(self):
        from app.congress_api import sanitize_source_url

        self.assertIsNone(sanitize_source_url("javascript:alert(1)"))
        self.assertIsNone(sanitize_source_url("file:///etc/passwd"))
        self.assertTrue(
            sanitize_source_url(
                "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20035143.pdf"
            )
        )


if __name__ == "__main__":
    unittest.main()
