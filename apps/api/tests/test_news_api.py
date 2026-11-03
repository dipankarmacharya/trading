"""Phase 4.1: news API wrap of original trader-news/news.py (offline fixtures)."""

from __future__ import annotations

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


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-news-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(
        REPO / "engine" / "day-trader-skill",
        root / "engine" / "day-trader-skill",
        target_is_directory=True,
    )
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    # Symlink already covers fixtures via engine tree
    trader = root / "trader"
    trader.mkdir()
    (trader / "state").mkdir()
    shutil.copy2(CFG_EXAMPLE, trader / "config.json")
    return tmp


def _offline_rel() -> str:
    return "engine/day-trader-skill/tests/fixtures/trader-news"


class NewsApiTests(unittest.TestCase):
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

    def test_valid_news_results_offline_tsla(self):
        res = self.client.post(
            "/api/news/check",
            json={
                "tickers": ["TSLA"],
                "offline": _offline_rel(),
                "now": "2026-10-19T14:15:00+00:00",
                "hours": 12,
                "all": False,
                "show_all": True,
                "dry_run": True,
                "persist": True,
                "no_sec": False,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertIn("news", body)
        news = body["news"]
        self.assertGreater(news["item_count"], 0)
        self.assertFalse(news["empty"])
        self.assertEqual(news["retrieved_at"], body["as_of"])
        self.assertIsNotNone(news.get("checked_at"))
        # Publication times separate from retrieval
        for it in news["items"]:
            self.assertIn(it.get("ticker"), (None, "TSLA") or True)
            self.assertTrue(
                it.get("ticker") == "TSLA"
                or "TSLA" in (it.get("touches") or [])
            )
            if it.get("link"):
                self.assertTrue(it["link"].startswith("http"))
            self.assertIn("published_at", it)
            self.assertIn("tags", it)
            self.assertIsInstance(it["tags"], list)
        self.assertTrue(body.get("fresh"))
        self.assertFalse(body.get("from_cache"))
        # Snapshot written
        snap = self.root / "trader" / "news_latest.json"
        self.assertTrue(snap.is_file())

    def test_research_alias(self):
        res = self.client.post(
            "/api/news/research",
            json={
                "tickers": ["TSLA"],
                "offline": _offline_rel(),
                "now": "2026-10-19T14:15:00+00:00",
                "hours": 12,
                "show_all": True,
                "dry_run": True,
                "persist": False,
                "no_sec": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertIn("news", res.json())

    def test_empty_news_results(self):
        # Far-future now with short window → no fixtures in range → empty
        res = self.client.post(
            "/api/news/check",
            json={
                "tickers": ["TSLA"],
                "offline": _offline_rel(),
                "now": "2099-01-01T12:00:00+00:00",
                "hours": 1,
                "show_all": True,
                "dry_run": True,
                "persist": True,
                "no_sec": True,
                "no_moves": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["news"]["empty"])
        self.assertEqual(body["news"]["item_count"], 0)
        self.assertFalse(body["has_new"])
        self.assertEqual(body["status"], "empty")
        self.assertTrue(
            any("empty research" in u.lower() for u in body.get("unconfirmed") or [])
        )

    def test_no_tickers_is_client_error(self):
        res = self.client.post(
            "/api/news/check",
            json={"dry_run": True, "persist": False, "no_sec": True, "no_moves": True},
        )
        self.assertEqual(res.status_code, 400, res.text)
        detail = res.json()["detail"]
        self.assertEqual(detail["error"]["code"], "no_tickers")

    def test_retrieval_failure_no_json(self):
        from app import news_api

        class FakeResult:
            timed_out = False
            exit_code = 1
            parse_error = "no JSON object"
            parsed_json = None
            stderr = "boom"
            duration_ms = 1
            started_at = "t0"
            finished_at = "t1"
            argv = ["--json"]
            unconfirmed = []
            run_id = "x"
            input_fingerprint = "y"
            persisted = False

        class FakeRunner:
            def __init__(self, root):
                pass

            def run(self, *a, **k):
                return FakeResult()

        with mock.patch.object(news_api, "ToolRunner", FakeRunner):
            res = self.client.post(
                "/api/news/check",
                json={"tickers": ["TSLA"], "dry_run": True, "persist": False},
            )
        self.assertEqual(res.status_code, 422, res.text)
        self.assertEqual(res.json()["detail"]["error"]["code"], "retrieval_failed")

    def test_missing_timestamps_tolerated(self):
        from app.news_api import _shape_news_payload

        shaped = _shape_news_payload(
            {
                "checked": None,
                "moves": [],
                "items": [
                    {
                        "id": "rss:1",
                        "source": "Yahoo Finance",
                        "kind": "headline",
                        "ticker": "TSLA",
                        "title": "Untitled stamp",
                        "summary": "",
                        "link": "https://finance.yahoo.com/news/x",
                        "time": None,
                        "touches": ["TSLA"],
                        "tags": ["earnings"],
                        "new": True,
                    }
                ],
                "notes": [],
            },
            requested_tickers=["TSLA"],
            retrieved_at="2026-10-19T14:15:00Z",
        )
        self.assertIsNone(shaped["items"][0]["published_at"])
        self.assertEqual(shaped["retrieved_at"], "2026-10-19T14:15:00Z")

    def test_malformed_source_urls_stripped(self):
        from app.news_api import sanitize_source_url, _shape_news_payload

        self.assertIsNone(sanitize_source_url("javascript:alert(1)"))
        self.assertIsNone(sanitize_source_url("data:text/html,hi"))
        self.assertIsNone(sanitize_source_url("/relative/path"))
        self.assertIsNone(sanitize_source_url("not a url"))
        self.assertEqual(
            sanitize_source_url("https://finance.yahoo.com/news/x"),
            "https://finance.yahoo.com/news/x",
        )

        shaped = _shape_news_payload(
            {
                "checked": "2026-10-19T10:00:00+00:00",
                "moves": [],
                "items": [
                    {
                        "id": "rss:bad",
                        "source": "Yahoo Finance",
                        "kind": "headline",
                        "ticker": "AAPL",
                        "title": "Bad link",
                        "link": "javascript:void(0)",
                        "time": "2026-10-19T09:00:00+00:00",
                        "touches": ["AAPL"],
                        "tags": [],
                        "new": True,
                    }
                ],
                "notes": [],
            },
            requested_tickers=["AAPL"],
            retrieved_at="2026-10-19T14:15:00Z",
        )
        self.assertIsNone(shaped["items"][0]["link"])
        self.assertTrue(shaped["items"][0]["link_invalid"])

    def test_symbol_mismatch_on_latest(self):
        # Seed a TSLA snapshot
        first = self.client.post(
            "/api/news/check",
            json={
                "tickers": ["TSLA"],
                "offline": _offline_rel(),
                "now": "2026-10-19T14:15:00+00:00",
                "hours": 12,
                "show_all": True,
                "dry_run": True,
                "persist": True,
                "no_sec": True,
            },
        )
        self.assertEqual(first.status_code, 200, first.text)
        bad = self.client.get("/api/news/latest?symbol=NVDA")
        self.assertEqual(bad.status_code, 409, bad.text)
        self.assertEqual(bad.json()["detail"]["error"]["code"], "symbol_mismatch")

    def test_latest_after_check_and_stale_flag(self):
        run = self.client.post(
            "/api/news/check",
            json={
                "tickers": ["TSLA"],
                "offline": _offline_rel(),
                "now": "2026-10-19T14:15:00+00:00",
                "hours": 12,
                "show_all": True,
                "dry_run": True,
                "persist": True,
            },
        )
        self.assertEqual(run.status_code, 200, run.text)
        latest = self.client.get("/api/news/latest?symbol=TSLA")
        self.assertEqual(latest.status_code, 200, latest.text)
        body = latest.json()
        self.assertTrue(body["from_cache"])
        self.assertTrue(body.get("fresh"))
        self.assertFalse(body.get("stale"))
        # Force stale by rewriting retrieved_at
        path = self.root / "trader" / "news_latest.json"
        doc = json.loads(path.read_text())
        doc["retrieved_at"] = "2020-01-01T00:00:00Z"
        path.write_text(json.dumps(doc))
        stale = self.client.get("/api/news/latest?symbol=TSLA")
        self.assertEqual(stale.status_code, 200)
        self.assertTrue(stale.json()["stale"])
        self.assertFalse(stale.json()["fresh"])
        self.assertEqual(stale.json()["status"], "stale_cache")

    def test_workspace_file_handling_dry_run_skips_engine_state(self):
        state = self.root / "trader" / "state" / "news.json"
        if state.exists():
            state.unlink()
        res = self.client.post(
            "/api/news/check",
            json={
                "tickers": ["TSLA"],
                "offline": _offline_rel(),
                "now": "2026-10-19T14:15:00+00:00",
                "hours": 12,
                "show_all": True,
                "dry_run": True,
                "persist": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertFalse(state.exists())
        self.assertTrue((self.root / "trader" / "news_latest.json").is_file())

    def test_invalid_symbol_rejected(self):
        res = self.client.post("/api/news/check", json={"tickers": ["../ETC"]})
        self.assertEqual(res.status_code, 422)


class NewsSanitizeUnitTests(unittest.TestCase):
    def test_sanitize_source_url_edge(self):
        from app.news_api import sanitize_source_url

        self.assertIsNone(sanitize_source_url(None))
        self.assertIsNone(sanitize_source_url(""))
        self.assertIsNone(sanitize_source_url("ftp://example.com/x"))


class NewsAttributionTests(unittest.TestCase):
    """Phase 4.1.1 — feed ticker ≠ verified subject for Yahoo RSS."""

    def test_yahoo_headline_is_feed_only(self):
        from app.news_api import attribution_for_item, _shape_news_payload

        attr = attribution_for_item(
            {
                "ticker": "TSLA",
                "kind": "headline",
                "source": "Yahoo Finance",
                "title": "ELEKTROS (OTC:ELEK) Advances Review of U.S. Lithium Opportunity",
            }
        )
        self.assertFalse(attr["subject_verified"])
        self.assertEqual(attr["feed_ticker"], "TSLA")
        self.assertEqual(attr["display_label"], "Returned by TSLA feed")
        self.assertIsNone(attr["subject_company"])  # never inferred from title

        shaped = _shape_news_payload(
            {
                "checked": "2026-11-03T12:00:00+00:00",
                "moves": [],
                "items": [
                    {
                        "id": "rss:elek",
                        "source": "Yahoo Finance",
                        "kind": "headline",
                        "ticker": "TSLA",
                        "title": "ELEKTROS (OTC:ELEK) Advances Review",
                        "link": "https://finance.yahoo.com/news/elektros-example",
                        "time": "2026-11-02T12:00:00+00:00",
                        "touches": ["TSLA"],
                        "tags": [],
                        "new": True,
                    },
                    {
                        "id": "rss:rivn",
                        "source": "Yahoo Finance",
                        "kind": "headline",
                        "ticker": "TSLA",
                        "title": "Rivian Soars 15% in a Week on R2 Beat",
                        "link": "https://finance.yahoo.com/news/rivian-example",
                        "time": "2026-11-02T11:00:00+00:00",
                        "touches": ["TSLA"],
                        "tags": ["analyst"],
                        "new": True,
                    },
                ],
                "notes": [],
            },
            requested_tickers=["TSLA"],
            retrieved_at="2026-11-03T12:00:00Z",
        )
        self.assertEqual(shaped["item_count"], 2)  # nothing silently dropped
        for it in shaped["items"]:
            self.assertEqual(it["ticker"], "TSLA")  # engine field preserved
            self.assertEqual(it["feed_ticker"], "TSLA")
            self.assertFalse(it["attribution"]["subject_verified"])
            self.assertIn("Returned by TSLA feed", it["attribution"]["display_label"])
        self.assertEqual(shaped["attribution_summary"]["feed_only_unverified"], 2)
        self.assertEqual(shaped["attribution_summary"]["verified_company_feed"], 0)

    def test_sec_filing_is_verified_company_feed(self):
        from app.news_api import attribution_for_item

        attr = attribution_for_item(
            {
                "ticker": "AAPL",
                "kind": "filing",
                "source": "SEC EDGAR",
                "form": "8-K",
            }
        )
        self.assertTrue(attr["subject_verified"])
        self.assertEqual(attr["subject_basis"], "sec_edgar_company_atom")
        self.assertEqual(attr["display_label"], "SEC filing feed for AAPL")

    def test_engine_tags_preserved_not_sentiment(self):
        from app.news_api import _shape_news_payload

        shaped = _shape_news_payload(
            {
                "checked": "2026-11-03T12:00:00+00:00",
                "moves": [],
                "items": [
                    {
                        "id": "rss:1",
                        "source": "Yahoo Finance",
                        "kind": "headline",
                        "ticker": "TSLA",
                        "title": "Some deal story",
                        "link": "https://finance.yahoo.com/news/x",
                        "time": None,
                        "touches": ["TSLA"],
                        "tags": ["analyst", "deal"],
                        "new": True,
                    }
                ],
                "notes": ["SEC filings skipped: set sec_user_agent"],
            },
            requested_tickers=["TSLA"],
            retrieved_at="2026-11-03T12:00:00Z",
        )
        self.assertEqual(shaped["items"][0]["tags"], ["analyst", "deal"])
        self.assertIn("SEC filings skipped", shaped["notes"][0])


if __name__ == "__main__":
    unittest.main()
