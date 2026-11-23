"""Trusted session ResearchMemory (Phase 7.3B).

Stores immutable snapshots of structured tool/playbook results.
Never treats assistant prose as authoritative research evidence.
"""

from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

# Retention bounds (session-scoped; not durable across process restarts)
MAX_EPISODES_PER_SESSION = 5
DEFAULT_EPISODE_TTL_SEC = 30 * 60  # 30 minutes
MAX_EVIDENCE_IDS_PER_EPISODE = 64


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


class DiscourseFocus(BaseModel):
    """Resolved multi-symbol / primary focus for follow-up pronouns."""

    focus_symbols: list[str] = Field(default_factory=list)
    primary_symbol: Optional[str] = None
    last_episode_id: Optional[str] = None
    last_user_intent: Optional[str] = None


class ResearchEpisode(BaseModel):
    """Immutable snapshot of one research playbook result (trusted backend)."""

    episode_id: str
    report_id: Optional[str] = None
    playbook: str
    session_id: str
    captured_at: str
    expires_at: Optional[str] = None
    ttl_sec: int = DEFAULT_EPISODE_TTL_SEC
    data_mode: Optional[str] = None
    clock_now: Optional[str] = None
    # Structured report body (symbols, selection, counts, scan, …)
    report: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    selected_symbols: list[str] = Field(default_factory=list)
    overall_status: Optional[str] = None
    verification_status: Optional[str] = None

    def is_expired(self, *, now: Optional[datetime] = None) -> bool:
        if not self.expires_at:
            return False
        exp = _parse_utc(self.expires_at)
        if exp is None:
            return False
        cur = now or datetime.now(timezone.utc)
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if cur.tzinfo is None:
            cur = cur.replace(tzinfo=timezone.utc)
        return cur >= exp

    def symbol_section(self, symbol: str) -> Optional[dict[str, Any]]:
        sym = (symbol or "").upper()
        for sec in self.report.get("symbols") or []:
            if isinstance(sec, dict) and str(sec.get("symbol") or "").upper() == sym:
                return sec
        return None


class ResearchMemory(BaseModel):
    """Session-owned research episodes + discourse focus."""

    episodes: list[ResearchEpisode] = Field(default_factory=list)
    focus: DiscourseFocus = Field(default_factory=DiscourseFocus)

    def clear(self) -> None:
        self.episodes = []
        self.focus = DiscourseFocus()

    def record_from_playbook(
        self,
        *,
        session_id: str,
        playbook_result: dict[str, Any],
        evidence_ids: Optional[list[str]] = None,
        ttl_sec: int = DEFAULT_EPISODE_TTL_SEC,
    ) -> Optional[ResearchEpisode]:
        """Snapshot a trusted playbook result. Returns None if not research-worthy."""
        if not isinstance(playbook_result, dict):
            return None
        playbook = str(playbook_result.get("playbook") or "")
        if playbook not in {
            "market_research_workflow",
            "stock_analysis",
            "market_scan",
            "composite_news_research",
            "research_summary",
        }:
            return None

        now = datetime.now(timezone.utc)
        expires = now.timestamp() + max(60, int(ttl_sec))
        expires_at = datetime.fromtimestamp(expires, tz=timezone.utc).replace(
            microsecond=0
        ).isoformat().replace("+00:00", "Z")

        selected: list[str] = []
        if playbook == "market_research_workflow":
            for item in (playbook_result.get("selection") or {}).get("selected") or []:
                if isinstance(item, dict) and item.get("symbol"):
                    selected.append(str(item["symbol"]).upper())
            if not selected:
                for sec in playbook_result.get("symbols") or []:
                    if isinstance(sec, dict) and sec.get("symbol"):
                        selected.append(str(sec["symbol"]).upper())
        elif playbook == "stock_analysis":
            sym = str(playbook_result.get("symbol") or "").upper()
            if sym:
                selected = [sym]
        elif playbook == "market_scan":
            for hit in playbook_result.get("hits") or []:
                if isinstance(hit, dict) and hit.get("symbol"):
                    s = str(hit["symbol"]).upper()
                    if s not in selected:
                        selected.append(s)
            selected = selected[:3]
        elif playbook == "composite_news_research":
            for sec in playbook_result.get("symbols") or []:
                if isinstance(sec, dict) and sec.get("symbol"):
                    s = str(sec["symbol"]).upper()
                    if s not in selected:
                        selected.append(s)
            for s in playbook_result.get("selected_symbols") or []:
                su = str(s).upper()
                if su and su not in selected:
                    selected.append(su)
        elif playbook == "research_summary":
            sym = str(playbook_result.get("symbol") or "").upper()
            if sym:
                selected = [sym]

        eids = list(evidence_ids or [])
        for ev in playbook_result.get("evidence") or []:
            if isinstance(ev, dict) and ev.get("evidence_id"):
                eid = str(ev["evidence_id"])
                if eid not in eids:
                    eids.append(eid)
        eids = eids[:MAX_EVIDENCE_IDS_PER_EPISODE]

        # Deep copy so later mutations cannot rewrite history
        report_snap = copy.deepcopy(playbook_result)

        ep = ResearchEpisode(
            episode_id=f"ep_{uuid.uuid4().hex[:12]}",
            report_id=str(playbook_result.get("report_id") or "") or None,
            playbook=playbook,
            session_id=session_id,
            captured_at=_utc(),
            expires_at=expires_at,
            ttl_sec=int(ttl_sec),
            data_mode=playbook_result.get("data_mode"),
            clock_now=playbook_result.get("clock_now"),
            report=report_snap,
            evidence_ids=eids,
            selected_symbols=selected,
            overall_status=str(
                playbook_result.get("overall_status")
                or playbook_result.get("status")
                or ""
            )
            or None,
            verification_status=str(playbook_result.get("verification_status") or "")
            or None,
        )
        self.episodes.append(ep)
        # Bound retention
        if len(self.episodes) > MAX_EPISODES_PER_SESSION:
            self.episodes = self.episodes[-MAX_EPISODES_PER_SESSION:]

        self.focus.last_episode_id = ep.episode_id
        if selected:
            self.focus.focus_symbols = list(selected)
            if playbook in {"stock_analysis", "research_summary"} and len(selected) == 1:
                self.focus.primary_symbol = selected[0]
            else:
                # Multi-symbol: clear sticky primary so "it" must resolve safely
                self.focus.primary_symbol = None
        return ep

    def active_episode(
        self,
        *,
        playbook: Optional[str] = None,
        require_fresh: bool = True,
    ) -> Optional[ResearchEpisode]:
        """Most recent compatible episode (optionally filtered by playbook)."""
        for ep in reversed(self.episodes):
            if require_fresh and ep.is_expired():
                continue
            if playbook and ep.playbook != playbook:
                continue
            return ep
        return None

    def active_workflow_episode(self, *, require_fresh: bool = True) -> Optional[ResearchEpisode]:
        """Most recent multi-symbol research episode (workflow or composite news)."""
        for ep in reversed(self.episodes):
            if require_fresh and ep.is_expired():
                continue
            if ep.playbook in {"market_research_workflow", "composite_news_research"}:
                return ep
        return None

    def candidate_symbols(self) -> list[str]:
        if self.focus.focus_symbols:
            return list(self.focus.focus_symbols)
        ep = self.active_workflow_episode(require_fresh=False)
        if ep:
            return list(ep.selected_symbols)
        ep2 = self.active_episode(require_fresh=False)
        if ep2:
            return list(ep2.selected_symbols)
        return []

    def model_safe_digest(self, *, max_chars: int = 6000) -> dict[str, Any]:
        """Bounded trusted digest for hosted planners (Phase 7.3D).

        Includes structured ResearchReport facts only — no secrets, broker ledgers,
        assistant prose, or unbounded raw market payloads. Numbers appear only when
        already present on verified tool sections.
        """
        ep = self.active_episode(require_fresh=True)
        expired_only = ep is None and bool(self.episodes)
        base: dict[str, Any] = {
            "has_fresh_episode": ep is not None,
            "active_playbook": ep.playbook if ep else None,
            "active_report_id": ep.report_id if ep else None,
            "active_episode_id": ep.episode_id if ep else None,
            "focus_symbols": list(self.focus.focus_symbols),
            "primary_symbol": self.focus.primary_symbol,
            "episode_count": len(self.episodes),
            "expired_only": expired_only,
            "memory_is_not_live": True,
            "note": (
                "ResearchMemory is trusted structured tool evidence for this session only. "
                "It is NOT automatically current-market eligibility."
            ),
        }
        if ep is None:
            return base

        scan = ep.report.get("scan") if isinstance(ep.report.get("scan"), dict) else {}
        selection = (
            ep.report.get("selection") if isinstance(ep.report.get("selection"), dict) else {}
        )
        symbols_out: list[dict[str, Any]] = []
        for sec in ep.report.get("symbols") or []:
            if not isinstance(sec, dict) or not sec.get("symbol"):
                continue
            entry = sec.get("entry") if isinstance(sec.get("entry"), dict) else {}
            risk = sec.get("risk") if isinstance(sec.get("risk"), dict) else {}
            calcs = (
                sec.get("calculated_values")
                if isinstance(sec.get("calculated_values"), dict)
                else {}
            )
            # Only pass through known numeric keys already on the section
            numeric: dict[str, Any] = {}
            for key in (
                "entry_price",
                "stop",
                "stop_loss",
                "target",
                "shares",
                "planned_risk",
                "risk_dollars",
                "fingerprint",
            ):
                if key in calcs and calcs[key] is not None:
                    numeric[key] = calcs[key]
                elif key in entry and entry[key] is not None:
                    numeric[key] = entry[key]
                elif key in sec and sec[key] is not None and key == "fingerprint":
                    numeric[key] = sec[key]
            symbols_out.append(
                {
                    "symbol": str(sec.get("symbol")).upper(),
                    "analysis_status": sec.get("analysis_status")
                    or sec.get("tool_chain_status")
                    or sec.get("status"),
                    "scanner_setup": sec.get("scanner_setup"),
                    "scanner_session_date": sec.get("scanner_session_date"),
                    "analysis_setup": sec.get("analysis_setup"),
                    "analysis_session_date": sec.get("analysis_session_date"),
                    "setup_relationship": sec.get("setup_relationship"),
                    "scanner_thesis_confirmed": bool(sec.get("scanner_thesis_confirmed")),
                    "missing_prerequisites": (sec.get("missing_prerequisites") or [])[:12],
                    "entry_status": entry.get("status"),
                    "risk_status": risk.get("status") or risk.get("result"),
                    "verified_values": numeric,
                }
            )

        base.update(
            {
                "data_mode": ep.data_mode,
                "clock_now": ep.clock_now,
                "overall_status": ep.overall_status,
                "verification_status": ep.verification_status,
                "scanner_as_of": scan.get("data_as_of"),
                "scanner_source": scan.get("source"),
                "scanner_mode": scan.get("mode"),
                "selected_symbols": list(ep.selected_symbols),
                "selection_method": selection.get("method") or selection.get("rationale"),
                "evidence_ids": list(ep.evidence_ids)[:32],
                "symbols": symbols_out[:5],
                "captured_at": ep.captured_at,
                "expires_at": ep.expires_at,
            }
        )
        # Enforce size bound by trimming symbol verified_values then symbols
        raw = json.dumps(base, default=str)
        if len(raw) <= max_chars:
            return base
        for sym in base.get("symbols") or []:
            if isinstance(sym, dict):
                sym["verified_values"] = {}
        raw2 = json.dumps(base, default=str)
        if len(raw2) > max_chars:
            base["symbols"] = (base.get("symbols") or [])[:2]
            base["evidence_ids"] = (base.get("evidence_ids") or [])[:8]
            base["truncated"] = True
        return base
