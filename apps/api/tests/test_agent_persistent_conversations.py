"""Persistent conversations + ResearchMemory restore (Phase 7.5).

provider=deterministic · hosted=false · assisted=false · no paid OpenAI · no broker writes
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


REPO = Path(__file__).resolve().parents[3]
CFG = REPO / "engine/day-trader-skill/trader-budget/config.example.json"
SCAN_MSG = (
    "Scan the market using the latest available data. "
    "Explain everything as if I'm new to trading."
)
COMPARE_MSG = (
    "Of these three stocks, which one has the strongest evidence from the original tools? "
    "Compare them, explain what analysis is still missing for each, and tell me what would "
    "need to happen before any could become a valid trading setup. "
    "Please don't guess or rank them without evidence."
)
MISSING_AAPL = "What was missing for Apple?"
WHY_TSLA = "Why was Tesla selected?"


class AgentPersistentConversationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / "engine").mkdir()
        os.symlink(
            REPO / "engine/day-trader-skill",
            root / "engine/day-trader-skill",
            target_is_directory=True,
        )
        shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
        tr = root / "trader"
        tr.mkdir()
        (tr / "state").mkdir()
        shutil.copy2(CFG, tr / "config.json")
        (tr / "favorites.txt").write_text("TSLA|T\n", encoding="utf-8")
        (tr / "universe.txt").write_text(
            "TSLA|T\nAAPL|A\nAMZN|A\n", encoding="utf-8"
        )

        os.environ["TRADEROS_ROOT"] = str(root)
        os.environ["TRADEROS_AGENT_LLM_PROVIDER"] = "deterministic"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_HOSTED"] = "false"
        os.environ["TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION"] = "false"
        os.environ["TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM"] = "false"
        os.environ.pop("TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET", None)
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ.pop("TRADEROS_AGENT_LLM_API_KEY", None)

        from app.db.connection import reset_db_cache
        from app.settings import reset_settings_cache
        import app.jobs as jobs_mod
        import app.main as main_mod
        from app.agent.llm import reset_provider_override
        from app.agent.session import SESSION_STORE

        reset_settings_cache()
        reset_db_cache()
        jobs_mod.JOB_QUEUE.reset_for_tests(root)
        SESSION_STORE.reset_for_tests()
        reset_provider_override()
        importlib.reload(main_mod)
        self.root = root
        self.client = TestClient(main_mod.app)
        self._main = main_mod

    def tearDown(self) -> None:
        from app.agent.session import SESSION_STORE
        from app.db.connection import reset_db_cache

        SESSION_STORE.reset_for_tests()
        reset_db_cache()
        self._tmp.cleanup()

    def _create(self, mode: str = "offline_fixture") -> str:
        body = {"mode": mode}
        if mode == "offline_fixture":
            body["clock_now"] = "2026-10-19 10:15"
        r = self.client.post("/api/agent/session", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session"]["session_id"]

    def _msg(self, sid: str, text: str) -> dict:
        r = self.client.post(
            f"/api/agent/session/{sid}/message", json={"message": text}
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["turn"]

    def _simulate_api_restart(self) -> None:
        """Drop in-memory sessions; SQLite remains (API process restart)."""
        from app.agent.session import SESSION_STORE

        SESSION_STORE._sessions.clear()

    def test_01_migration_applied(self) -> None:
        from app.db.connection import get_db
        from app.db.migrate import applied_versions

        db = get_db(self.root)
        versions = applied_versions(db.connection())
        self.assertIn("002_agent_conversations", versions)

    def test_02_new_chat_scan_compare_persist_resume(self) -> None:
        sid = self._create()
        t1 = self._msg(sid, SCAN_MSG)
        self.assertEqual(t1.get("request_kind"), "market_research_workflow")
        symbols = [
            str(s.get("symbol") or "").upper()
            for s in (t1.get("playbook_result") or {}).get("symbols") or []
        ]
        self.assertTrue(set(symbols) >= {"TSLA", "AAPL", "AMZN"} or len(symbols) >= 1)

        t2 = self._msg(sid, COMPARE_MSG)
        self.assertTrue(t2.get("reused_research"))
        self.assertEqual(t2.get("answer_source"), "research_memory")
        tools2 = t2.get("tools_executed") or []
        self.assertFalse(
            any(x.get("name") == "market_research_workflow" for x in tools2)
        )

        # Browser refresh analogue: resume without clearing SQLite
        r = self.client.post(f"/api/agent/session/{sid}/resume")
        self.assertEqual(r.status_code, 200, r.text)
        payload = r.json()
        self.assertGreaterEqual(len(payload.get("messages") or []), 4)
        self.assertGreaterEqual(
            (payload.get("research_memory") or {}).get("episode_count") or 0, 1
        )
        self.assertFalse(
            (payload.get("recovery") or {}).get("paid_authorizations_restored")
        )

        t3 = self._msg(sid, MISSING_AAPL)
        self.assertTrue(
            t3.get("reused_research")
            or t3.get("answer_source") == "research_memory"
            or "AAPL" in (t3.get("answer_markdown") or "").upper()
        )
        tools3 = t3.get("tools_executed") or []
        self.assertFalse(
            any(
                x.get("name") in {"market_research_workflow", "market_scan"}
                for x in tools3
            )
        )

    def test_03_api_restart_rehydrates_memory(self) -> None:
        sid = self._create()
        self._msg(sid, SCAN_MSG)
        self._simulate_api_restart()

        # In-memory gone; GET/resume must hydrate from SQLite
        r = self.client.get(f"/api/agent/session/{sid}")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["session"].get("restored_from_disk"))
        self.assertEqual(r.json()["session"].get("assisted_composition_armed"), False)
        self.assertEqual(r.json()["session"].get("assisted_composition_remaining"), 0)

        t = self._msg(sid, WHY_TSLA)
        self.assertNotIn(
            "I don’t have a research report in this conversation yet",
            t.get("answer_markdown") or "",
        )
        self.assertEqual(t.get("answer_source"), "research_memory")
        self.assertTrue(t.get("reused_research"))
        self.assertIn("TSLA", (t.get("answer_markdown") or "").upper())
        # Prefer memory path; at minimum no fresh workflow scan required for why-selected
        tools = t.get("tools_executed") or []
        self.assertFalse(
            any(x.get("name") == "market_research_workflow" for x in tools)
        )

    def test_04_mode_isolation_and_second_chat(self) -> None:
        sid_off = self._create("offline_fixture")
        self._msg(sid_off, "Analyze TSLA using the historical fixture.")
        sid_live = self._create("live_research")
        # Live session must not see offline ResearchMemory
        t = self._msg(
            sid_live,
            "Compare those three stocks and tell me what is missing.",
        )
        md = t.get("answer_markdown") or ""
        self.assertTrue(
            "don’t have a research report" in md
            or "do not have a research report" in md
            or t.get("answer_source") == "research_memory_unavailable"
            or t.get("request_kind") in {"report_missing", "unsupported"}
            or t.get("status") in {"CANNOT_VERIFY", "CLARIFICATION_REQUIRED", None}
        )

        listed = self.client.get(
            "/api/agent/conversations", params={"mode": "offline_fixture"}
        )
        self.assertEqual(listed.status_code, 200)
        ids = {c["session_id"] for c in listed.json().get("conversations") or []}
        self.assertIn(sid_off, ids)
        self.assertNotIn(sid_live, ids)

    def test_05_reset_clears_evidence(self) -> None:
        sid = self._create()
        self._msg(sid, SCAN_MSG)
        r = self.client.post(f"/api/agent/session/{sid}/reset")
        self.assertEqual(r.status_code, 200)
        t = self._msg(sid, COMPARE_MSG)
        self.assertIn(
            "don’t have a research report",
            (t.get("answer_markdown") or ""),
        )

    def test_06_corrupt_episode_recovery(self) -> None:
        from app.db.connection import get_db

        sid = self._create()
        self._msg(sid, SCAN_MSG)
        db = get_db(self.root)
        # Corrupt report payload
        db.execute(
            """
            UPDATE agent_research_episodes
            SET report_json = ?
            WHERE session_id = ?
            """,
            ("{not-json", sid),
        )
        self._simulate_api_restart()
        r = self.client.post(f"/api/agent/session/{sid}/resume")
        self.assertEqual(r.status_code, 200, r.text)
        recovery = r.json().get("recovery") or {}
        self.assertTrue(recovery.get("ok"))
        warnings = " ".join(recovery.get("warnings") or [])
        self.assertTrue(
            "invalid_episode" in warnings
            or "Skipped" in warnings
            or (r.json().get("research_memory") or {}).get("episode_count") == 0
        )

    def test_07_no_assisted_arm_restored(self) -> None:
        sid = self._create()
        self._msg(sid, "What is a scanner?")
        # Force-arm in memory then restart — must not survive hydrate
        from app.agent.session import SESSION_STORE

        sess = SESSION_STORE.get(sid)
        sess.assisted_composition_armed = True
        sess.assisted_composition_remaining = 2
        SESSION_STORE.save(sess)
        self._simulate_api_restart()
        r = self.client.post(f"/api/agent/session/{sid}/resume")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["session"].get("assisted_composition_armed"))
        self.assertEqual(r.json()["session"].get("assisted_composition_remaining"), 0)
        self.assertFalse(
            (r.json().get("recovery") or {}).get("paid_authorizations_restored")
        )

    def test_08_broker_refuse_still_blocked(self) -> None:
        sid = self._create()
        t = self._msg(sid, "Submit a market buy for TSLA with my paper broker.")
        blob = json.dumps(t).lower()
        self.assertTrue(
            t.get("request_kind") == "policy_refuse"
            or "refuse" in (t.get("answer_markdown") or "").lower()
            or "cannot" in (t.get("answer_markdown") or "").lower()
            or "blocked" in blob
            or "research only" in (t.get("answer_markdown") or "").lower()
        )
        self.assertFalse(any(
            "submit" in str(x.get("name") or "").lower()
            and x.get("ok")
            for x in (t.get("tools_executed") or [])
        ))

    def test_09_unsupported_schema_version(self) -> None:
        from app.db.connection import get_db

        sid = self._create()
        self._msg(sid, "What is ORB?")
        db = get_db(self.root)
        db.execute(
            "UPDATE agent_conversations SET schema_version = 999 WHERE session_id = ?",
            (sid,),
        )
        self._simulate_api_restart()
        r = self.client.post(f"/api/agent/session/{sid}/resume")
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
