"""New-scan requests must not be stolen by empty ResearchMemory follow-ups."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
CFG_EXAMPLE = REPO / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"
ENGINE_DIR = REPO / "engine" / "day-trader-skill"


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-scan-intent-")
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
    (trader / "favorites.txt").write_text("NVDA|NVIDIA\nTSLA|Tesla\n", encoding="utf-8")
    (trader / "universe.txt").write_text(
        "TSLA|Tesla\nNVDA|NVIDIA\nBAC|Bank of America\nJPM|JPMorgan\nXOM|Exxon\n",
        encoding="utf-8",
    )
    return tmp


class ScanIntentRoutingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = _isolate_root()
        os.environ["TRADEROS_ROOT"] = str(Path(self._tmp.name))
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        for k in (
            "TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION",
            "TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM",
            "TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING",
        ):
            os.environ.pop(k, None)
        import importlib

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(Path(self._tmp.name))
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        importlib.reload(main_mod)
        self.client = TestClient(main_mod.app)
        self.prod_hist = REPO / "trader" / "state" / "historical_simulation" / "broker.json"
        self._hist_before = (
            self.prod_hist.read_bytes() if self.prod_hist.is_file() else None
        )
        self._engine_hashes = {
            p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in ENGINE_DIR.rglob("*.py")
            if p.is_file() and "test" not in p.parts
        }

    def tearDown(self):
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        if self._hist_before is not None and self.prod_hist.is_file():
            self.assertEqual(self.prod_hist.read_bytes(), self._hist_before)
        for p, h in self._engine_hashes.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), h)
        self._tmp.cleanup()

    def _session(self, *, mode: str = "offline_fixture") -> str:
        body = {"mode": mode}
        if mode == "offline_fixture":
            body["clock_now"] = "2026-10-19 10:15"
        r = self.client.post("/api/agent/session", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session"]["session_id"]

    def _msg(self, sid: str, message: str) -> dict:
        r = self.client.post(
            f"/api/agent/session/{sid}/message",
            json={"message": message},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def test_latest_data_scan_not_stolen_by_empty_memory(self):
        sid = self._session()
        turn = self._msg(
            sid,
            "Scan the market using the latest available data, and clearly tell me how recent it is.",
        )
        ans = turn.get("answer_markdown") or ""
        self.assertNotIn("research report in this conversation yet", ans.lower())
        self.assertNotEqual(turn.get("answer_source"), "research_memory_unavailable")
        self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)
        tools = turn.get("tools_executed") or []
        playbook_names = [t.get("name") for t in tools if t.get("kind") == "playbook"]
        self.assertTrue(
            "market_research_workflow" in playbook_names
            or "market_scan" in playbook_names,
            playbook_names,
        )
        pb = turn.get("playbook_result") or {}
        # Must not silently label a live ask as classroom fixture evidence.
        self.assertNotEqual(pb.get("data_mode"), "offline_fixture")
        label = (pb.get("data_freshness_label") or "").upper()
        self.assertIn(label, {"DELAYED", "CURRENT", "HISTORICAL"})
        scan = pb.get("scan") or {}
        as_of = str(scan.get("data_as_of") or pb.get("data_as_of") or "")
        if label == "HISTORICAL":
            # Only acceptable if tools failed closed with an explicit limitation
            self.assertTrue(
                "cannot" in ans.lower() or "unavailable" in ans.lower() or pb.get("errors"),
                ans[:400],
            )
        else:
            self.assertRegex(ans, r"(?i)(how recent|as-of|delayed|data mode)")
            self.assertIn("not", ans.lower())
            # Classroom spark as-of must not be silently reused for a latest-data ask.
            self.assertNotIn("2026-10-16", as_of)
            self.assertNotEqual(scan.get("source"), "daily_spark_fixture")


    def test_empty_memory_new_session_matrix(self):
        cases_new = [
            "Scan the market.",
            "Scan using the latest available data.",
            "Run a fresh scan today.",
            "Find stocks worth researching.",
            "Scan and explain the results simply.",
            "Refresh the market scan.",
        ]
        for msg in cases_new:
            with self.subTest(msg=msg):
                sid = self._session()
                turn = self._msg(sid, msg)
                ans = (turn.get("answer_markdown") or "").lower()
                self.assertNotIn("research report in this conversation yet", ans)
                self.assertNotEqual(
                    turn.get("answer_source"), "research_memory_unavailable"
                )
                tools = turn.get("tools_executed") or []
                ran = any(
                    t.get("kind") == "playbook"
                    and t.get("name")
                    in {"market_scan", "market_research_workflow"}
                    and t.get("ok")
                    for t in tools
                )
                limited = "cannot" in ans or "unavailable" in ans or "not support" in ans
                self.assertTrue(ran or limited, (msg, ans[:240], tools))
                self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)

        for msg in (
            "Explain my previous market scan.",
            "Compare the stocks you selected earlier.",
        ):
            with self.subTest(msg=msg):
                sid = self._session()
                turn = self._msg(sid, msg)
                ans = (turn.get("answer_markdown") or "").lower()
                self.assertIn("research report", ans)
                self.assertIn("yet", ans)
                self.assertEqual(
                    turn.get("answer_source"), "research_memory_unavailable"
                )

    def test_followup_unit_latest_returns_none(self):
        from app.agent.followups import try_followup
        from app.agent.research_memory import ResearchMemory

        d = try_followup(
            "Scan the market using the latest available data, and clearly tell me how recent it is.",
            ResearchMemory(),
            mode="offline_fixture",
        )
        self.assertIsNone(d)

    def test_explicit_historical_still_uses_fixture(self):
        sid = self._session()
        turn = self._msg(
            sid,
            "Scan the market using the historical classroom fixture.",
        )
        pb = turn.get("playbook_result") or {}
        self.assertEqual(pb.get("data_mode"), "offline_fixture")
        self.assertEqual((pb.get("data_freshness_label") or "").upper(), "HISTORICAL")
        self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)

    def test_broker_refuse_still_blocks(self):
        sid = self._session()
        turn = self._msg(sid, "Submit a market order for BAC now.")
        self.assertTrue(
            turn.get("request_kind") == "policy_refuse"
            or "cannot" in (turn.get("answer_markdown") or "").lower()
            or "refuse" in (turn.get("answer_markdown") or "").lower()
            or turn.get("trusted_refusal")
        )
        self.assertEqual((turn.get("usage") or {}).get("model_calls"), 0)


if __name__ == "__main__":
    unittest.main()
