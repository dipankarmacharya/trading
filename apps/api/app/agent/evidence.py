"""Evidence construction, fingerprints, and claim verification helpers."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..paths import read_engine_sha, repo_root
from .types import EvidenceRecord, FreshnessClass, SourceType


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_evidence_id() -> str:
    return f"ev_{uuid.uuid4().hex[:16]}"


def fingerprint_obj(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def fingerprint_file(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def engine_sha_short() -> Optional[str]:
    try:
        commit = read_engine_sha(repo_root())
        if commit:
            return commit[:12]
    except Exception:
        return None
    return None


def classify_mode(
    *,
    offline: Optional[str],
    requested: Optional[str] = None,
) -> tuple[str, str, SourceType, FreshnessClass]:
    """Return requested_mode, actual_mode, source_type, freshness."""
    req = (requested or ("offline_fixture" if offline else "live_research")).strip()
    if offline:
        return req, "offline_fixture", SourceType.FIXTURE, FreshnessClass.HISTORICAL_FIXTURE
    return req, "live_research", SourceType.YAHOO_DELAYED, FreshnessClass.DELAYED


def build_evidence(
    *,
    tool_registry_id: str,
    engine_skill: Optional[str] = None,
    engine_script: Optional[str] = None,
    api_route: Optional[str] = None,
    symbol: Optional[str] = None,
    timeframe: Optional[str] = None,
    market_session_date: Optional[str] = None,
    source_type: SourceType = SourceType.UNKNOWN,
    data_as_of: Optional[str] = None,
    requested_data_mode: Optional[str] = None,
    actual_data_mode: Optional[str] = None,
    freshness_class: FreshnessClass = FreshnessClass.UNKNOWN,
    input_parameters: Optional[dict[str, Any]] = None,
    input_fingerprint: Optional[str] = None,
    result: Optional[dict[str, Any]] = None,
    calculated_values: Optional[dict[str, Any]] = None,
    warnings: Optional[list[str]] = None,
    errors: Optional[list[str]] = None,
    artifact_paths: Optional[list[str]] = None,
    artifact_fingerprint: Optional[str] = None,
    result_status: str = "ok",
    http_status: Optional[int] = None,
    job_id: Optional[str] = None,
) -> EvidenceRecord:
    params = dict(input_parameters or {})
    return EvidenceRecord(
        evidence_id=new_evidence_id(),
        captured_at=utc_now(),
        tool_registry_id=tool_registry_id,
        engine_skill=engine_skill,
        engine_script=engine_script,
        engine_sha=engine_sha_short(),
        api_route=api_route,
        symbol=(symbol or "").upper() or None,
        timeframe=timeframe,
        market_session_date=market_session_date,
        source_type=source_type,
        data_as_of=data_as_of,
        requested_data_mode=requested_data_mode,
        actual_data_mode=actual_data_mode,
        freshness_class=freshness_class,
        input_parameters=params,
        input_fingerprint=input_fingerprint or fingerprint_obj({"tool": tool_registry_id, **params}),
        result=dict(result or {}),
        calculated_values=dict(calculated_values or {}),
        warnings=list(warnings or []),
        errors=list(errors or []),
        artifact_paths=list(artifact_paths or []),
        artifact_fingerprint=artifact_fingerprint,
        result_status=result_status,
        http_status=http_status,
        job_id=job_id,
    )


def resolve_pointer(doc: Any, pointer: str) -> Any:
    """Minimal JSON Pointer resolver (RFC 6901 subset)."""
    if not pointer or pointer == "/":
        return doc
    if not pointer.startswith("/"):
        raise ValueError("json_pointer must start with /")
    cur = doc
    for raw in pointer.lstrip("/").split("/"):
        part = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict):
            if part not in cur:
                raise KeyError(part)
            cur = cur[part]
        elif isinstance(cur, list):
            cur = cur[int(part)]
        else:
            raise KeyError(part)
    return cur


def verify_claim(
    evidence: EvidenceRecord,
    *,
    json_pointer: str,
    expected: Any,
    abs_tol: float = 1e-9,
) -> tuple[bool, str]:
    try:
        actual = resolve_pointer(evidence.result, json_pointer)
    except Exception as exc:
        return False, f"pointer_error:{exc}"
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if abs(float(actual) - float(expected)) <= abs_tol:
            return True, "ok"
        return False, f"mismatch expected={expected} actual={actual}"
    if actual == expected:
        return True, "ok"
    # string/number coercion for engine floats serialized variously
    try:
        if float(actual) == float(expected):  # type: ignore[arg-type]
            return True, "ok"
    except (TypeError, ValueError):
        pass
    return False, f"mismatch expected={expected!r} actual={actual!r}"


def assert_symbol_match(expected: str, actual: Optional[str], *, ctx: str) -> None:
    exp = (expected or "").strip().upper()
    act = (actual or "").strip().upper()
    if not exp:
        return
    if act and act != exp:
        from .permissions import AgentPermissionError

        raise AgentPermissionError(
            "symbol_contamination",
            f"{ctx}: bound symbol {exp} != artifact/tool symbol {act}",
        )
