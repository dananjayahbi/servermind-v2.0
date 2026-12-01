"""Typed errors for the ServerMind Python SDK."""

from __future__ import annotations

from typing import Any


class ServerMindError(Exception):
    """Base SDK error."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SDK_ERROR",
        status: int | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool = False,
        remediation: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details or {}
        self.retryable = retryable
        self.remediation = remediation


class TransportError(ServerMindError):
    code = "TRANSPORT_ERROR"


class ApiError(ServerMindError):
    code = "API_ERROR"


class AuthenticationError(ApiError):
    code = "UNAUTHORIZED"


class ForbiddenError(ApiError):
    code = "FORBIDDEN"


class NotFoundError(ApiError):
    code = "NOT_FOUND"


class ConflictError(ApiError):
    code = "CONFLICT"


class ValidationError(ApiError):
    code = "VALIDATION_ERROR"


class RateLimitError(ApiError):
    code = "RATE_LIMITED"


_ERRORS: dict[str, type[ApiError]] = {
    "UNAUTHORIZED": AuthenticationError,
    "INVALID_TOKEN": AuthenticationError,
    "AGENT_KEY_INVALID": AuthenticationError,
    "FORBIDDEN": ForbiddenError,
    "TOOL_NOT_ALLOWED": ForbiddenError,
    "NOT_FOUND": NotFoundError,
    "PROFILE_NOT_FOUND": NotFoundError,
    "LEASE_NOT_FOUND": NotFoundError,
    "VALIDATION_ERROR": ValidationError,
    "CONFLICT": ConflictError,
    "SERVER_BUSY": ConflictError,
    "LEASE_QUOTA_EXCEEDED": ConflictError,
    "RATE_LIMITED": RateLimitError,
    "CONCURRENCY_LIMITED": RateLimitError,
}


def error_from_response(status: int, payload: Any) -> ApiError:
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        error = {}
    code = str(error.get("code") or f"HTTP_{status}")
    message = str(error.get("message") or f"HTTP {status}")
    cls = _ERRORS.get(code, ApiError)
    return cls(
        message,
        code=code,
        status=status,
        details=error.get("details") or {},
        retryable=bool(error.get("retryable")),
        remediation=error.get("remediation"),
    )
