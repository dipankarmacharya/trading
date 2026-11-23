"""Shared types for Phase 6.1 agent layer."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ResearchStatus(str, Enum):
    """Evidence-grounded statuses only — no BUY_NOW / OPENABLE judgments."""

    CONDITIONS_MET = "CONDITIONS_MET"
    CONDITIONS_NOT_MET = "CONDITIONS_NOT_MET"
    PARTIAL = "PARTIAL"
    CANNOT_VERIFY = "CANNOT_VERIFY"
    RISK_BLOCKED = "RISK_BLOCKED"
    TOOL_ERROR = "TOOL_ERROR"


class FreshnessClass(str, Enum):
    LIVE = "live"
    DELAYED = "delayed"
    HISTORICAL_FIXTURE = "historical_fixture"
    STALE_ARTIFACT = "stale_artifact"
    UNKNOWN = "unknown"


class SourceType(str, Enum):
    FIXTURE = "fixture"
    YAHOO_LIVE = "yahoo_live"
    YAHOO_DELAYED = "yahoo_delayed"
    SEC = "sec"
    NASDAQ_TRADER = "nasdaq_trader"
    WORKSPACE_ARTIFACT = "workspace_artifact"
    MOCK_LEDGER = "mock_ledger"
    APP_DERIVED = "app_derived"
    UNKNOWN = "unknown"


class EvidenceRecord(BaseModel):
    evidence_id: str
    captured_at: str
    tool_registry_id: str
    engine_skill: Optional[str] = None
    engine_script: Optional[str] = None
    engine_sha: Optional[str] = None
    api_route: Optional[str] = None
    symbol: Optional[str] = None
    timeframe: Optional[str] = None
    market_session_date: Optional[str] = None
    source_type: SourceType = SourceType.UNKNOWN
    data_as_of: Optional[str] = None
    requested_data_mode: Optional[str] = None
    actual_data_mode: Optional[str] = None
    freshness_class: FreshnessClass = FreshnessClass.UNKNOWN
    input_parameters: dict[str, Any] = Field(default_factory=dict)
    input_fingerprint: Optional[str] = None
    result: dict[str, Any] = Field(default_factory=dict)
    calculated_values: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    artifact_paths: list[str] = Field(default_factory=list)
    artifact_fingerprint: Optional[str] = None
    result_status: str = "ok"
    http_status: Optional[int] = None
    job_id: Optional[str] = None


class ToolInvokeResult(BaseModel):
    ok: bool
    tool_id: str
    evidence: EvidenceRecord
    data: dict[str, Any] = Field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
