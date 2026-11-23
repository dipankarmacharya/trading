"""SQLite persistence for agent conversations + trusted ResearchMemory.

Local single-user access model — session_id is continuity, not authentication.
Never persist API keys, arm secrets, or paid-call authorization state.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from ..db.connection import Database, get_db
from ..db.redaction import redact_mapping, redact_text
from .llm.base import ChatMessage, ChatRole
from .research_memory import (
    DEFAULT_EPISODE_TTL_SEC,
    DiscourseFocus,
    ResearchEpisode,
    ResearchMemory,
)

logger = logging.getLogger(__name__)

# Schema version for conversation + episode payloads
CONVERSATION_SCHEMA_VERSION = 1
EPISODE_SCHEMA_VERSION = 1
SUPPORTED_CONVERSATION_SCHEMA = {1}
SUPPORTED_EPISODE_SCHEMA = {1}

MAX_MESSAGES_PER_SESSION = 200
MAX_EPISODES_PER_SESSION = 5
MAX_EVIDENCE_ITEMS = 128
MAX_LISTED_CONVERSATIONS = 50
# Durable retention for restored research (follow-ups). Not "live" eligibility.
PERSIST_RETENTION_SEC = 7 * 24 * 60 * 60
MAX_TITLE_LEN = 80


def _utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_utc(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        raw = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _dumps(obj: Any) -> Optional[str]:
    if obj is None:
        return None
    return json.dumps(redact_mapping(obj) if isinstance(obj, dict) else obj, default=str)


def _loads(text: Optional[str]) -> Any:
    if text is None or text == "":
        return None
    try:
        return json.loads(text)
    except (TypeError, ValueError, json.JSONDecodeError):
        raise


def _title_from_messages(messages: list[ChatMessage], symbols: list[str]) -> str:
    for m in messages:
        if m.role == ChatRole.USER and (m.content or "").strip():
            t = (m.content or "").strip().replace("\n", " ")
            return t[:MAX_TITLE_LEN] + ("…" if len(t) > MAX_TITLE_LEN else "")
    if symbols:
        return f"Research · {', '.join(symbols[:3])}"
    return "Research chat"


def persistence_available() -> bool:
    try:
        get_db()
        return True
    except Exception:  # noqa: BLE001
        return False


def list_conversations(
    *,
    mode: Optional[str] = None,
    limit: int = MAX_LISTED_CONVERSATIONS,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    database = db or get_db()
    lim = max(1, min(int(limit), MAX_LISTED_CONVERSATIONS))
    if mode:
        cur = database.execute(
            """
            SELECT session_id, mode, title, bound_symbol, created_at, updated_at,
                   last_status, last_playbook, last_data_mode, schema_version
            FROM agent_conversations
            WHERE archived = 0 AND mode = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (mode, lim),
        )
    else:
        cur = database.execute(
            """
            SELECT session_id, mode, title, bound_symbol, created_at, updated_at,
                   last_status, last_playbook, last_data_mode, schema_version
            FROM agent_conversations
            WHERE archived = 0
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (lim,),
        )
    out: list[dict[str, Any]] = []
    for row in cur.fetchall():
        out.append(
            {
                "session_id": row["session_id"],
                "mode": row["mode"],
                "title": row["title"] or "Research chat",
                "bound_symbol": row["bound_symbol"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "last_status": row["last_status"],
                "last_playbook": row["last_playbook"],
                "last_data_mode": row["last_data_mode"],
                "schema_version": int(row["schema_version"] or 0),
            }
        )
    return out


def delete_conversation(session_id: str, *, db: Optional[Database] = None) -> None:
    database = db or get_db()
    with database.transaction() as conn:
        conn.execute("DELETE FROM agent_messages WHERE session_id = ?", (session_id,))
        conn.execute(
            "DELETE FROM agent_research_episodes WHERE session_id = ?", (session_id,)
        )
        conn.execute(
            "DELETE FROM agent_evidence_items WHERE session_id = ?", (session_id,)
        )
        conn.execute(
            "DELETE FROM agent_conversations WHERE session_id = ?", (session_id,)
        )


def clear_conversation_contents(session_id: str, *, db: Optional[Database] = None) -> None:
    """Reset chat contents but keep the conversation row (same session id)."""
    database = db or get_db()
    now = _utc()
    with database.transaction() as conn:
        conn.execute("DELETE FROM agent_messages WHERE session_id = ?", (session_id,))
        conn.execute(
            "DELETE FROM agent_research_episodes WHERE session_id = ?", (session_id,)
        )
        conn.execute(
            "DELETE FROM agent_evidence_items WHERE session_id = ?", (session_id,)
        )
        conn.execute(
            """
            UPDATE agent_conversations SET
              bound_symbol = NULL,
              title = ?,
              last_status = NULL,
              last_playbook = NULL,
              last_data_mode = NULL,
              last_tool_ids_json = NULL,
              last_calculated_values_json = NULL,
              last_playbook_result_json = NULL,
              research_focus_json = NULL,
              evidence_ids_json = NULL,
              recovery_warnings_json = NULL,
              updated_at = ?
            WHERE session_id = ?
            """,
            ("Research chat", now, session_id),
        )


def save_session(
    sess: Any,
    *,
    turn_snapshot: Optional[dict[str, Any]] = None,
    db: Optional[Database] = None,
) -> None:
    """Persist session metadata, messages, evidence, and ResearchMemory episodes.

    Does NOT persist assisted_composition_armed / remaining / arm secrets.
    """
    database = db or get_db()
    symbols = list(sess.research_memory.candidate_symbols() or [])
    title = _title_from_messages(list(sess.messages or []), symbols)
    focus = sess.research_memory.focus.model_dump()
    warnings = list(getattr(sess, "recovery_warnings", None) or [])

    messages = list(sess.messages or [])
    if len(messages) > MAX_MESSAGES_PER_SESSION:
        messages = messages[-MAX_MESSAGES_PER_SESSION:]

    episodes = list(sess.research_memory.episodes or [])
    if len(episodes) > MAX_EPISODES_PER_SESSION:
        episodes = episodes[-MAX_EPISODES_PER_SESSION:]

    evidence_bag = list(sess.evidence_bag or [])[-MAX_EVIDENCE_ITEMS:]

    with database.transaction() as conn:
        conn.execute(
            """
            INSERT INTO agent_conversations (
              session_id, schema_version, mode, clock_now, bound_symbol, title,
              created_at, updated_at, last_status, last_playbook, last_data_mode,
              last_tool_ids_json, last_calculated_values_json, last_playbook_result_json,
              research_focus_json, evidence_ids_json, recovery_warnings_json, archived
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ON CONFLICT(session_id) DO UPDATE SET
              schema_version=excluded.schema_version,
              mode=excluded.mode,
              clock_now=excluded.clock_now,
              bound_symbol=excluded.bound_symbol,
              title=excluded.title,
              updated_at=excluded.updated_at,
              last_status=excluded.last_status,
              last_playbook=excluded.last_playbook,
              last_data_mode=excluded.last_data_mode,
              last_tool_ids_json=excluded.last_tool_ids_json,
              last_calculated_values_json=excluded.last_calculated_values_json,
              last_playbook_result_json=excluded.last_playbook_result_json,
              research_focus_json=excluded.research_focus_json,
              evidence_ids_json=excluded.evidence_ids_json,
              recovery_warnings_json=excluded.recovery_warnings_json,
              archived=0
            """,
            (
                sess.session_id,
                CONVERSATION_SCHEMA_VERSION,
                sess.mode,
                sess.clock_now,
                sess.bound_symbol,
                title,
                sess.created_at,
                sess.updated_at or _utc(),
                sess.last_status,
                sess.last_playbook,
                sess.last_data_mode,
                _dumps(list(sess.last_tool_ids or [])),
                _dumps(dict(sess.last_calculated_values or {})),
                _dumps(sess.last_playbook_result),
                _dumps(focus),
                _dumps(list(sess.evidence_ids or [])),
                _dumps(warnings),
            ),
        )

        snaps: dict[int, dict[str, Any]] = {}
        raw_snaps = getattr(sess, "turn_snapshots", None) or {}
        if isinstance(raw_snaps, dict):
            for k, v in raw_snaps.items():
                try:
                    snaps[int(k)] = v
                except (TypeError, ValueError):
                    continue
        if turn_snapshot and messages:
            last_i = len(messages) - 1
            last_role = messages[last_i].role
            if last_role == ChatRole.ASSISTANT or str(last_role) == ChatRole.ASSISTANT.value:
                snaps[last_i] = dict(turn_snapshot)

        conn.execute("DELETE FROM agent_messages WHERE session_id = ?", (sess.session_id,))
        for seq, msg in enumerate(messages):
            role = msg.role.value if isinstance(msg.role, ChatRole) else str(msg.role)
            content = redact_text(msg.content or "") or ""
            turn_json = None
            if role == ChatRole.ASSISTANT.value and seq in snaps and isinstance(snaps[seq], dict):
                safe = dict(snaps[seq])
                safe["assisted_composition_armed"] = False
                safe["assisted_composition_remaining"] = 0
                turn_json = _dumps(safe)

            conn.execute(
                """
                INSERT INTO agent_messages (
                  session_id, seq, role, content, content_kind, turn_snapshot_json, created_at
                ) VALUES (?, ?, ?, ?, 'prose', ?, ?)
                """,
                (
                    sess.session_id,
                    seq,
                    role,
                    content,
                    turn_json,
                    sess.updated_at or _utc(),
                ),
            )

        conn.execute(
            "DELETE FROM agent_research_episodes WHERE session_id = ?",
            (sess.session_id,),
        )
        for ep in episodes:
            conn.execute(
                """
                INSERT INTO agent_research_episodes (
                  episode_id, session_id, schema_version, playbook, report_id,
                  captured_at, expires_at, ttl_sec, data_mode, clock_now,
                  selected_symbols_json, overall_status, verification_status,
                  evidence_ids_json, report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ep.episode_id,
                    sess.session_id,
                    EPISODE_SCHEMA_VERSION,
                    ep.playbook,
                    ep.report_id,
                    ep.captured_at,
                    ep.expires_at,
                    int(ep.ttl_sec or DEFAULT_EPISODE_TTL_SEC),
                    ep.data_mode,
                    ep.clock_now,
                    _dumps(list(ep.selected_symbols or [])),
                    ep.overall_status,
                    ep.verification_status,
                    _dumps(list(ep.evidence_ids or [])),
                    _dumps(dict(ep.report or {})),
                ),
            )

        conn.execute(
            "DELETE FROM agent_evidence_items WHERE session_id = ?",
            (sess.session_id,),
        )
        for item in evidence_bag:
            if not isinstance(item, dict):
                continue
            eid = str(item.get("evidence_id") or "")
            if not eid:
                continue
            conn.execute(
                """
                INSERT INTO agent_evidence_items (session_id, evidence_id, evidence_json)
                VALUES (?, ?, ?)
                """,
                (sess.session_id, eid, _dumps(item)),
            )


def attach_turn_snapshots_to_messages(
    messages: list[ChatMessage],
    snapshots_by_seq: dict[int, dict[str, Any]],
) -> None:
    for seq, snap in snapshots_by_seq.items():
        if 0 <= seq < len(messages):
            object.__setattr__  # placate linters; ChatMessage is pydantic
            try:
                messages[seq].__dict__["turn_snapshot"] = snap
            except Exception:  # noqa: BLE001
                pass


def load_session_row(
    session_id: str, *, db: Optional[Database] = None
) -> Optional[dict[str, Any]]:
    database = db or get_db()
    cur = database.execute(
        "SELECT * FROM agent_conversations WHERE session_id = ? AND archived = 0",
        (session_id,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def hydrate_agent_session(session_id: str, *, db: Optional[Database] = None) -> tuple[Optional[Any], dict[str, Any]]:
    """Load AgentSession from SQLite. Returns (session_or_None, recovery_meta)."""
    from .session import AgentSession  # local import avoids cycle

    database = db or get_db()
    recovery: dict[str, Any] = {
        "ok": False,
        "restored": False,
        "warnings": [],
        "episodes_loaded": 0,
        "episodes_skipped": 0,
        "message_count": 0,
        "schema_version": None,
        "not_current": True,
        "paid_authorizations_restored": False,
    }
    row = load_session_row(session_id, db=database)
    if row is None:
        recovery["warnings"].append("conversation_not_found")
        return None, recovery

    schema_v = int(row["schema_version"] or 0)
    recovery["schema_version"] = schema_v
    if schema_v not in SUPPORTED_CONVERSATION_SCHEMA:
        recovery["warnings"].append(f"unsupported_conversation_schema:{schema_v}")
        return None, recovery

    msg_rows = database.execute(
        """
        SELECT seq, role, content, content_kind, turn_snapshot_json, created_at
        FROM agent_messages WHERE session_id = ? ORDER BY seq ASC
        """,
        (session_id,),
    ).fetchall()

    messages: list[ChatMessage] = []
    turn_snaps: dict[int, dict[str, Any]] = {}
    for m in msg_rows[-MAX_MESSAGES_PER_SESSION:]:
        role_raw = str(m["role"] or "user")
        try:
            role = ChatRole(role_raw)
        except ValueError:
            recovery["warnings"].append(f"skipped_message_role:{role_raw}")
            continue
        content = m["content"] or ""
        messages.append(ChatMessage(role=role, content=content))
        try:
            snap = _loads(m["turn_snapshot_json"])
        except (TypeError, ValueError, json.JSONDecodeError):
            recovery["warnings"].append(f"invalid_turn_snapshot_seq:{m['seq']}")
            snap = None
        if isinstance(snap, dict):
            # Never restore paid arm state from snapshots
            snap.pop("assisted_composition_armed", None)
            snap["assisted_composition_armed"] = False
            snap["assisted_composition_remaining"] = 0
            turn_snaps[len(messages) - 1] = snap

    recovery["message_count"] = len(messages)

    ep_rows = database.execute(
        """
        SELECT * FROM agent_research_episodes
        WHERE session_id = ?
        ORDER BY captured_at ASC
        """,
        (session_id,),
    ).fetchall()

    memory = ResearchMemory()
    now = datetime.now(timezone.utc)
    for ep_row in ep_rows:
        ep_schema = int(ep_row["schema_version"] or 0)
        if ep_schema not in SUPPORTED_EPISODE_SCHEMA:
            recovery["episodes_skipped"] += 1
            recovery["warnings"].append(
                f"unsupported_episode_schema:{ep_row['episode_id']}:{ep_schema}"
            )
            continue
        try:
            report = _loads(ep_row["report_json"])
        except (TypeError, ValueError, json.JSONDecodeError):
            recovery["episodes_skipped"] += 1
            recovery["warnings"].append(f"invalid_episode_report:{ep_row['episode_id']}")
            continue
        if not isinstance(report, dict):
            recovery["episodes_skipped"] += 1
            recovery["warnings"].append(f"invalid_episode_report:{ep_row['episode_id']}")
            continue

        captured = _parse_utc(ep_row["captured_at"])
        if captured is None:
            recovery["episodes_skipped"] += 1
            recovery["warnings"].append(f"invalid_episode_timestamp:{ep_row['episode_id']}")
            continue
        if captured.tzinfo is None:
            captured = captured.replace(tzinfo=timezone.utc)
        age_sec = (now - captured).total_seconds()
        if age_sec > PERSIST_RETENTION_SEC:
            recovery["episodes_skipped"] += 1
            recovery["warnings"].append(f"episode_past_retention:{ep_row['episode_id']}")
            continue

        # Revive session TTL for follow-ups; evidence remains non-current by provenance.
        fresh_expires = datetime.fromtimestamp(
            now.timestamp() + DEFAULT_EPISODE_TTL_SEC, tz=timezone.utc
        ).replace(microsecond=0).isoformat().replace("+00:00", "Z")

        try:
            ep = ResearchEpisode(
                episode_id=str(ep_row["episode_id"]),
                report_id=ep_row["report_id"],
                playbook=str(ep_row["playbook"]),
                session_id=session_id,
                captured_at=str(ep_row["captured_at"]),
                expires_at=fresh_expires,
                ttl_sec=int(ep_row["ttl_sec"] or DEFAULT_EPISODE_TTL_SEC),
                data_mode=ep_row["data_mode"],
                clock_now=ep_row["clock_now"],
                report=report,
                evidence_ids=list(_loads(ep_row["evidence_ids_json"]) or []),
                selected_symbols=list(_loads(ep_row["selected_symbols_json"]) or []),
                overall_status=ep_row["overall_status"],
                verification_status=ep_row["verification_status"],
            )
        except Exception as exc:  # noqa: BLE001
            recovery["episodes_skipped"] += 1
            recovery["warnings"].append(
                f"episode_hydrate_failed:{ep_row['episode_id']}:{type(exc).__name__}"
            )
            continue
        memory.episodes.append(ep)
        recovery["episodes_loaded"] += 1

    if len(memory.episodes) > MAX_EPISODES_PER_SESSION:
        memory.episodes = memory.episodes[-MAX_EPISODES_PER_SESSION:]

    focus_raw = _loads(row["research_focus_json"]) or {}
    if isinstance(focus_raw, dict):
        try:
            memory.focus = DiscourseFocus(**focus_raw)
        except Exception:  # noqa: BLE001
            recovery["warnings"].append("focus_hydrate_failed")
    if memory.episodes:
        last = memory.episodes[-1]
        memory.focus.last_episode_id = last.episode_id
        if not memory.focus.focus_symbols and last.selected_symbols:
            memory.focus.focus_symbols = list(last.selected_symbols)

    evidence_rows = database.execute(
        "SELECT evidence_id, evidence_json FROM agent_evidence_items WHERE session_id = ?",
        (session_id,),
    ).fetchall()
    evidence_bag: list[dict[str, Any]] = []
    for er in evidence_rows[-MAX_EVIDENCE_ITEMS:]:
        item = _loads(er["evidence_json"])
        if isinstance(item, dict):
            evidence_bag.append(item)

    recovery_warnings = list(_loads(row["recovery_warnings_json"]) or [])
    if recovery["episodes_loaded"]:
        recovery_warnings.append(
            "Restored research evidence is historical/delayed provenance from the "
            "original capture — not automatically current-market eligibility."
        )
        recovery["restored"] = True
    if recovery["episodes_skipped"]:
        recovery_warnings.append(
            f"Skipped {recovery['episodes_skipped']} incompatible or expired "
            "research snapshot(s) during restore."
        )

    sess = AgentSession(
        session_id=session_id,
        bound_symbol=row["bound_symbol"],
        mode=str(row["mode"] or "offline_fixture"),
        clock_now=row["clock_now"],
        messages=messages,
        evidence_ids=list(_loads(row["evidence_ids_json"]) or []),
        evidence_bag=evidence_bag,
        last_playbook=row["last_playbook"],
        last_status=row["last_status"],
        last_calculated_values=dict(_loads(row["last_calculated_values_json"]) or {}),
        last_playbook_result=_loads(row["last_playbook_result_json"]),
        last_data_mode=row["last_data_mode"],
        last_tool_ids=list(_loads(row["last_tool_ids_json"]) or []),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        research_memory=memory,
        # Hard rule: never restore paid authorizations
        assisted_composition_armed=False,
        assisted_composition_remaining=0,
        assisted_composition_attempts=0,
        estimated_spend_usd=0.0,
        recovery_warnings=recovery_warnings,
        restored_from_disk=bool(recovery["restored"] or messages),
    )
    # Stash turn snapshots on messages + session map for history API / re-save
    sess.turn_snapshots = {}
    for seq, snap in turn_snaps.items():
        if 0 <= seq < len(sess.messages):
            sess.messages[seq].__dict__["turn_snapshot"] = snap
            sess.turn_snapshots[seq] = snap

    recovery["ok"] = True
    recovery["warnings"] = list(dict.fromkeys(recovery_warnings + recovery["warnings"]))
    return sess, recovery


def conversation_history_payload(
    sess: Any, recovery: Optional[dict[str, Any]] = None
) -> dict[str, Any]:
    messages_out: list[dict[str, Any]] = []
    for i, m in enumerate(sess.messages or []):
        role = m.role.value if isinstance(m.role, ChatRole) else str(m.role)
        entry: dict[str, Any] = {
            "seq": i,
            "role": role,
            "content": m.content,
            "content_kind": "prose",
        }
        snap = m.__dict__.get("turn_snapshot")
        if isinstance(snap, dict) and role == ChatRole.ASSISTANT.value:
            # Strip any residual arm fields
            safe = dict(snap)
            safe["assisted_composition_armed"] = False
            safe["assisted_composition_remaining"] = 0
            entry["turn"] = safe
        messages_out.append(entry)

    ep = sess.research_memory.active_workflow_episode(require_fresh=False)
    return {
        "session": {
            "session_id": sess.session_id,
            "mode": sess.mode,
            "clock_now": sess.clock_now,
            "bound_symbol": sess.bound_symbol,
            "created_at": sess.created_at,
            "updated_at": sess.updated_at,
            "message_count": len(sess.messages or []),
            "last_status": sess.last_status,
            "last_playbook": sess.last_playbook,
            "last_data_mode": sess.last_data_mode,
            "restored_from_disk": bool(getattr(sess, "restored_from_disk", False)),
            "assisted_composition_armed": False,
            "assisted_composition_remaining": 0,
        },
        "messages": messages_out,
        "research_memory": {
            "episode_count": len(sess.research_memory.episodes),
            "selected_symbols": list(sess.research_memory.candidate_symbols()),
            "focus": sess.research_memory.focus.model_dump(),
            "active_report_id": ep.report_id if ep else None,
            "active_episode_id": ep.episode_id if ep else None,
            "data_mode": ep.data_mode if ep else None,
            "captured_at": ep.captured_at if ep else None,
            "not_current": True,
        },
        "recovery": recovery
        or {
            "ok": True,
            "restored": bool(getattr(sess, "restored_from_disk", False)),
            "warnings": list(getattr(sess, "recovery_warnings", None) or []),
            "not_current": True,
            "paid_authorizations_restored": False,
        },
    }
