"""In-memory conversation sessions with symbol/mode isolation."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from .llm.base import ChatMessage, ChatRole, SessionDigest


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

    def digest(self) -> SessionDigest:
        return SessionDigest(
            session_id=self.session_id,
            bound_symbol=self.bound_symbol,
            mode=self.mode,
            clock_now=self.clock_now,
            last_status=self.last_status,
            last_playbook=self.last_playbook,
            message_count=len(self.messages),
            estimated_spend_usd=float(self.estimated_spend_usd or 0.0),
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
        self.updated_at = _utc()


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, AgentSession] = {}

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
        return sess

    def get(self, session_id: str) -> AgentSession:
        with self._lock:
            sess = self._sessions.get(session_id)
        if sess is None:
            from .permissions import AgentPermissionError

            raise AgentPermissionError("unknown_session", f"Unknown session {session_id!r}")
        return sess

    def save(self, sess: AgentSession) -> None:
        sess.updated_at = _utc()
        with self._lock:
            self._sessions[sess.session_id] = sess

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def reset_for_tests(self) -> None:
        with self._lock:
            self._sessions.clear()


SESSION_STORE = SessionStore()


def new_correlation_id() -> str:
    return f"corr_{uuid.uuid4().hex[:12]}"
