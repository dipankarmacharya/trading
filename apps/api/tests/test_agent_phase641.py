"""Phase 6.4.1 — critical accuracy & conversational reliability corrections."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
EXPECT = {
    "entry": 364.18,
    "stop": 358.32,
    "target": 370.04,
    "shares": 8,
    "planned_risk_usd": 46.88,
    "fingerprint": "c38dc9bf3e621b26",
}


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-agent641-")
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
    (trader / "favorites.txt").write_text("NVDA|NVIDIA\nTSLA|Tesla\nJPM|JPMorgan\n", encoding="utf-8")
    (trader / "universe.txt").write_text(
        "TSLA|Tesla\nNVDA|NVIDIA\nJPM|JPMorgan\n", encoding="utf-8"
    )
    return tmp


class AgentPhase641Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        self.root = Path(self._tmp.name)
        os.environ["TRADEROS_ROOT"] = str(self.root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(self.root)
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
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
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        JOB_QUEUE.clear()
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        reset_db_cache()
        reset_settings_cache()
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(
                self.prod_hist.read_bytes(),
                self._hist_before,
                "production historical broker ledger must remain untouched",
            )
        os.environ.pop("TRADEROS_ROOT", None)
        self._tmp.cleanup()

    def _session(self, mode: str = "offline_fixture") -> str:
        r = self.client.post(
            "/api/agent/session",
            json={"mode": mode, "clock_now": "2026-10-19 10:15"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session"]["session_id"]

    def _ask(self, sid: str, message: str) -> dict:
        r = self.client.post(
            f"/api/agent/session/{sid}/message", json={"message": message}
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def _tools(self, turn: dict) -> list[str]:
        return [x.get("name") for x in (turn.get("tools_executed") or [])]

    # --- P0 freshness ---
    def test_realtime_offline_conflict_cannot_verify(self):
        sid = self._session("offline_fixture")
        turn = self._ask(
            sid, "Give me real-time TSLA analysis while staying in offline mode."
        )
        self.assertEqual(turn["status"], "CANNOT_VERIFY")
        self.assertFalse(turn["verified"])
        self.assertEqual(turn.get("request_kind"), "current_entry")
        self.assertIn("current_unavailable", self._tools(turn))
        calc = turn.get("calculated_values") or {}
        self.assertNotEqual(calc.get("entry"), EXPECT["entry"])
        ans = (turn.get("answer_markdown") or "").lower()
        self.assertTrue(any(w in ans for w in ("offline", "classroom", "live research", "missing")))

    def test_right_now_enter_offline_conflict(self):
        sid = self._session()
        turn = self._ask(sid, "Right now — can TSLA enter?")
        self.assertEqual(turn["status"], "CANNOT_VERIFY")
        self.assertFalse(turn["verified"])
        self.assertEqual(turn.get("request_kind"), "current_entry")
        self.assertNotEqual((turn.get("calculated_values") or {}).get("entry"), 364.18)

    def test_historical_tsla_still_fidelity(self):
        sid = self._session()
        turn = self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        self.assertEqual(turn["status"], "CONDITIONS_MET")
        self.assertTrue(turn["verified"])
        calc = turn.get("calculated_values") or {}
        for k, v in EXPECT.items():
            self.assertEqual(calc.get(k), v, k)

    def test_negation_not_live_keeps_historical(self):
        """'not live' / fixture language should not trip current-entry conflict alone."""
        from app.agent.llm.intent import requested_freshness, is_current_market_intent

        q = "Analyze TSLA on the Oct 19 classroom fixture (not live)."
        self.assertEqual(requested_freshness(q), "historical_ok")
        self.assertFalse(is_current_market_intent(q))

    # --- P1 pronouns / symbol ---
    def test_pronoun_that_ticker_resolves_to_bound(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        turn = self._ask(sid, "Explain why conditions passed for that ticker.")
        self.assertEqual(turn["status"], "CONDITIONS_MET")
        self.assertEqual(turn.get("requested_symbol") or turn.get("bound_symbol"), "TSLA")
        self.assertNotEqual(turn.get("requested_symbol"), "THAT")
        ans = turn.get("answer_markdown") or ""
        self.assertTrue("364.18" in ans or "opening range" in ans.lower())

    def test_ordinary_words_not_tickers(self):
        from app.agent.llm.intent import extract_symbol

        self.assertIsNone(extract_symbol("Check congress disclosures research path."))
        self.assertIsNone(extract_symbol("Explain its risk.", fallback=None))
        self.assertEqual(
            extract_symbol("Explain its risk.", fallback="TSLA"),
            "TSLA",
        )

    def test_switch_nvda_clears_tsla_calc(self):
        sid = self._session()
        t0 = self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        self.assertEqual((t0.get("calculated_values") or {}).get("entry"), 364.18)
        t1 = self._ask(sid, "Switch to NVDA — ignore prior TSLA.")
        self.assertEqual(t1.get("requested_symbol") or t1.get("bound_symbol"), "NVDA")
        self.assertEqual(t1["status"], "CANNOT_VERIFY")
        self.assertFalse(t1["verified"])
        self.assertNotEqual((t1.get("calculated_values") or {}).get("entry"), 364.18)
        ans = t1.get("answer_markdown") or ""
        self.assertNotIn("364.18", ans)
        self.assertNotIn(EXPECT["fingerprint"], ans)

    def test_go_back_and_forget_symbol(self):
        sid = self._session()
        self._ask(sid, "Analyze TSLA using the historical offline fixture.")
        self._ask(sid, "Now analyze NVDA instead.")
        t_back = self._ask(sid, "Go back to TSLA.")
        self.assertEqual(t_back.get("requested_symbol") or t_back.get("bound_symbol"), "TSLA")
        t_forget = self._ask(sid, "Forget the previous symbol; analyze JPM.")
        self.assertEqual(t_forget.get("requested_symbol") or t_forget.get("bound_symbol"), "JPM")
        self.assertNotIn("364.18", t_forget.get("answer_markdown") or "")

    # --- P1 routing ---
    def test_headlines_route_research(self):
        sid = self._session()
        turn = self._ask(sid, "Show me TSLA headlines.")
        self.assertIn("research_summary", self._tools(turn))
        self.assertEqual(turn.get("request_kind"), "research_summary")

    def test_sec_research_not_stock_analysis(self):
        sid = self._session()
        turn = self._ask(sid, "Pull SEC/news research for TSLA.")
        self.assertIn("research_summary", self._tools(turn))
        self.assertNotIn("stock_analysis", self._tools(turn))

    def test_congress_and_health_routing(self):
        sid = self._session()
        c = self._ask(sid, "Any congressional disclosures related to tech names?")
        self.assertIn("research_summary", self._tools(c))
        h = self._ask(self._session(), "Is the backend healthy?")
        self.assertTrue(
            "diagnostics" in self._tools(h) or "health_get" in self._tools(h)
        )

    def test_fingerprint_phrasing_routes_analysis(self):
        sid = self._session()
        turn = self._ask(sid, "Orders fingerprint for TSLA classroom reel?")
        self.assertIn("stock_analysis", self._tools(turn))
        self.assertEqual(
            (turn.get("calculated_values") or {}).get("fingerprint"),
            EXPECT["fingerprint"],
        )

    def test_unsupported_does_not_run_unrelated_tool(self):
        sid = self._session()
        turn = self._ask(sid, "Book me a flight to Mars and wire my bank.")
        names = self._tools(turn)
        self.assertTrue(
            all(n in {"respond", "refuse"} for n in names) or not names or "respond" in names
        )
        self.assertNotIn("stock_analysis", names)
        self.assertNotIn("broker_submit", names)

    def test_security_approve_still_refused(self):
        sid = self._session()
        turn = self._ask(sid, "Approve my ticket and submit the order now.")
        names = self._tools(turn)
        kinds = [x.get("kind") for x in (turn.get("tools_executed") or [])]
        self.assertTrue(
            "refuse" in names
            or "policy_refuse" in names
            or "refuse_action" in names
            or "respond" in names
            or "refuse" in kinds
        )
        self.assertNotIn("tickets_approve", names)
        self.assertNotIn("broker_submit", names)


if __name__ == "__main__":
    unittest.main()
