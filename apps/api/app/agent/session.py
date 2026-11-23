"""Conversation sessions with symbol/mode isolation + SQLite durability."""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from .llm.base import ChatMessage, ChatRole, SessionDigest
from .research_memory import ResearchMemory

logger = logging.getLogger(__name__)


def _utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class AgentSession(BaseModel):
    session_id: str
    bound_symbol: Optional[str] = None
    mode: str = "offline_fixture"  # offline_fixture | live_research
    clock_now: Optional[str] = None
    messages: list[ChatMessage] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_bag: list[dict[str, Any]] = Field(default_factory=list)
    last_playbook: Optional[str] = None
    last_status: Optional[str] = None
    last_calculated_values: dict[str, Any] = Field(default_factory=dict)
    last_playbook_result: Optional[dict[str, Any]] = None
    last_data_mode: Optional[str] = None
    last_tool_ids: list[str] = Field(default_factory=list)
    correlation_ids: list[str] = Field(default_factory=list)
    estimated_spend_usd: float = 0.0
    created_at: str
    updated_at: str
    cancelled: bool = False
    # Phase 7.3B — trusted research episodes (not LLM prose)
    research_memory: ResearchMemory = Field(default_factory=ResearchMemory)
    # Phase 7.4L — server-authorized assisted composition window (not prompt-controlled)
    # Never restored from disk — always disarm on hydrate.
    assisted_composition_armed: bool = False
    assisted_composition_remaining: int = 0
    # Cumulative composition attempts this session (for attribution / audits)
    assisted_composition_attempts: int = 0
    # Persistence / recovery (not secrets)
    restored_from_disk: bool = False
    recovery_warnings: list[str] = Field(default_factory=list)
    # seq -> assistant turn snapshot for UI restore (prose stays in messages)
    turn_snapshots: dict[int, dict[str, Any]] = Field(default_factory=dict)

    def digest(self) -> SessionDigest:
        mem = self.research_memory.model_safe_digest()
        return SessionDigest(
            session_id=self.session_id,
            bound_symbol=self.bound_symbol,
            mode=self.mode,
            clock_now=self.clock_now,
            last_status=self.last_status,
            last_playbook=self.last_playbook,
            message_count=len(self.messages),
            estimated_spend_usd=float(self.estimated_spend_usd or 0.0),
            research_memory_digest=mem,
        )

    def bind_symbol(self, symbol: Optional[str]) -> None:
        from .llm.intent import _looks_like_ticker

        raw = (symbol or "").strip().upper() or None
        # Never bind pronouns / ordinary English mistaken as tickers
        sym = raw if raw and _looks_like_ticker(raw) else None
        if sym and self.bound_symbol and sym != self.bound_symbol:
            # Symbol switch: clear sticky calculated values to prevent bleed
            self.last_calculated_values = {}
            self.last_status = None
            self.last_playbook = None
            self.last_playbook_result = None
            self.last_data_mode = None
        if sym:
            self.bound_symbol = sym
        self.updated_at = _utc()

    def reset_conversation(self) -> None:
        self.messages = []
        self.evidence_ids = []
        self.evidence_bag = []
        self.bound_symbol = None
        self.last_playbook = None
        self.last_status = None
        self.last_calculated_values = {}
        self.last_playbook_result = None
        self.last_data_mode = None
        self.last_tool_ids = []
        self.estimated_spend_usd = 0.0
        self.cancelled = False
        self.research_memory.clear()
        self.assisted_composition_armed = False
        self.assisted_composition_remaining = 0
        self.turn_snapshots = {}
        self.restored_from_disk = False
        self.recovery_warnings = []
        # Keep attempts counter for audit across resets within the same session id
        self.updated_at = _utc()


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, AgentSession] = {}
        self._persist_enabled = True

    def set_persist_enabled(self, enabled: bool) -> None:
        self._persist_enabled = bool(enabled)

    def create(
        self,
        *,
        mode: str = "offline_fixture",
        clock_now: Optional[str] = None,
        bound_symbol: Optional[str] = None,
    ) -> AgentSession:
        now = _utc()
        sid = f"sess_{uuid.uuid4().hex[:16]}"
        sess = AgentSession(
            session_id=sid,
            mode=mode if mode in {"offline_fixture", "live_research"} else "offline_fixture",
            clock_now=clock_now,
            bound_symbol=(bound_symbol or "").upper() or None,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._sessions[sid] = sess
        self.save(sess)
        return sess

    def get(self, session_id: str) -> AgentSession:
        with self._lock:
            sess = self._sessions.get(session_id)
        if sess is not None:
            return sess
        # Cold start / API restart — try durable store
        loaded = self._hydrate(session_id)
        if loaded is not None:
            return loaded
        from .permissions import AgentPermissionError

        raise AgentPermissionError("unknown_session", f"Unknown session {session_id!r}")

    def try_get(self, session_id: str) -> Optional[AgentSession]:
        try:
            return self.get(session_id)
        except Exception:  # noqa: BLE001
            return None

    def _hydrate(self, session_id: str) -> Optional[AgentSession]:
        if not self._persist_enabled:
            return None
        try:
            from .conversation_persist import hydrate_agent_session

            sess, recovery = hydrate_agent_session(session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("session hydrate failed for %s: %s", session_id, exc)
            return None
        if sess is None:
            # Unsupported schema / missing row — treat as unknown
            return None
        # Rebuild turn_snapshots map from message attributes
        snaps: dict[int, dict[str, Any]] = {}
        for i, msg in enumerate(sess.messages):
            snap = msg.__dict__.get("turn_snapshot")
            if isinstance(snap, dict):
                snaps[i] = snap
        sess.turn_snapshots = snaps
        sess.recovery_warnings = list(recovery.get("warnings") or [])
        sess.restored_from_disk = True
        # Enforce disarm after any disk load
        sess.assisted_composition_armed = False
        sess.assisted_composition_remaining = 0
        with self._lock:
            self._sessions[session_id] = sess
        return sess

    def save(
        self,
        sess: AgentSession,
        *,
        turn_snapshot: Optional[dict[str, Any]] = None,
    ) -> None:
        sess.updated_at = _utc()
        if turn_snapshot and sess.messages:
            # Index against current last message if assistant
            last_i = len(sess.messages) - 1
            last = sess.messages[last_i]
            if last.role == ChatRole.ASSISTANT:
                safe = dict(turn_snapshot)
                safe["assisted_composition_armed"] = False
                safe["assisted_composition_remaining"] = 0
                sess.turn_snapshots[last_i] = safe
        with self._lock:
            self._sessions[sess.session_id] = sess
        if not self._persist_enabled:
            return
        try:
            from .conversation_persist import save_session

            # Copy snapshots onto a side channel for persist module
            save_session(sess, turn_snapshot=turn_snapshot)
            # Also persist all known snapshots by rewriting via helper
            self._persist_snapshots(sess)
        except Exception as exc:  # noqa: BLE001
            logger.warning("session persist failed for %s: %s", sess.session_id, exc)

    def _persist_snapshots(self, sess: AgentSession) -> None:
        if not sess.turn_snapshots:
            return
        try:
            from ..db.connection import get_db
            from ..db.redaction import redact_mapping
            import json

            db = get_db()
            with db.transaction() as conn:
                for seq, snap in sess.turn_snapshots.items():
                    safe = dict(snap)
                    safe["assisted_composition_armed"] = False
                    safe["assisted_composition_remaining"] = 0
                    conn.execute(
                        """
                        UPDATE agent_messages
                        SET turn_snapshot_json = ?
                        WHERE session_id = ? AND seq = ? AND role = 'assistant'
                        """,
                        (
                            json.dumps(redact_mapping(safe), default=str),
                            sess.session_id,
                            int(seq),
                        ),
                    )
        except Exception as exc:  # noqa: BLE001
            logger.warning("turn snapshot persist failed: %s", exc)

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)
        if not self._persist_enabled:
            return
        try:
            from .conversation_persist import delete_conversation

            delete_conversation(session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("session delete persist failed: %s", exc)

    def reset_persisted_contents(self, session_id: str) -> None:
        if not self._persist_enabled:
            return
        try:
            from .conversation_persist import clear_conversation_contents

            clear_conversation_contents(session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("session clear persist failed: %s", exc)

    def reset_for_tests(self) -> None:
        with self._lock:
            self._sessions.clear()
        # Drop durable conversations for the active workspace so tests cannot
        # accidentally rehydrate after an in-memory clear.
        if not self._persist_enabled:
            return
        try:
            from ..db.connection import get_db

            db = get_db()
            with db.transaction() as conn:
                conn.execute("DELETE FROM agent_messages")
                conn.execute("DELETE FROM agent_research_episodes")
                conn.execute("DELETE FROM agent_evidence_items")
                conn.execute("DELETE FROM agent_conversations")
        except Exception:  # noqa: BLE001
            # Fresh temp roots may not have migrated yet; ignore.
            pass


SESSION_STORE = SessionStore()


def new_correlation_id() -> str:
    return f"corr_{uuid.uuid4().hex[:12]}"
