"""Shared API error type for tool orchestration layers."""

from __future__ import annotations

from typing import Any, Optional


class ToolAPIError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: Optional[dict] = None,
    ):
        # Lazy import avoids circular import at module load
        from .security import sanitize_error_details, sanitize_message

        super().__init__(message)
        self.code = code
        self.message = sanitize_message(message)
        self.status_code = status_code
        self.details = sanitize_error_details(details or {})

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}
