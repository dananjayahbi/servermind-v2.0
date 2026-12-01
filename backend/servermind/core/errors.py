"""Stable application error taxonomy.

Every API error returns a machine-readable code, a human message, and optional
details. The UI and MCP layer both rely on these codes.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for expected application errors."""

    code = "INTERNAL_ERROR"
    status_code = 500

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.__class__.__doc__ or self.code
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


class ValidationError(AppError):
    code = "VALIDATION_ERROR"
    status_code = 422


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status_code = 404


class ConflictError(AppError):
    code = "CONFLICT"
    status_code = 409


class UnauthorizedError(AppError):
    code = "UNAUTHORIZED"
    status_code = 401


class ForbiddenError(AppError):
    code = "FORBIDDEN"
    status_code = 403


class RateLimitError(AppError):
    code = "RATE_LIMITED"
    status_code = 429


class UnavailableError(AppError):
    code = "UNAVAILABLE"
    status_code = 503


class ProfileNotFoundError(NotFoundError):
    code = "PROFILE_NOT_FOUND"

    def __init__(self, profile_id: str) -> None:
        super().__init__(
            f"Server profile not found: {profile_id}", details={"profile_id": profile_id}
        )


class ProfileInUseError(ConflictError):
    code = "PROFILE_IN_USE"

    def __init__(self, profile_id: str) -> None:
        super().__init__(
            "The profile is used by a published server. Unpublish it first.",
            details={"profile_id": profile_id},
        )


class PublishedServerNotFoundError(NotFoundError):
    code = "PUBLISHED_SERVER_NOT_FOUND"


class ServerUnavailableError(ConflictError):
    code = "SERVER_UNAVAILABLE"


class ServerBusyError(ConflictError):
    code = "SERVER_BUSY"


class LeaseNotFoundError(NotFoundError):
    code = "LEASE_NOT_FOUND"


class LeaseExpiredError(ForbiddenError):
    code = "LEASE_EXPIRED"


class LeaseNotOwnedError(ForbiddenError):
    code = "LEASE_NOT_OWNED"


class LeaseRequiredError(UnauthorizedError):
    code = "LEASE_REQUIRED"


class AgentKeyInvalidError(UnauthorizedError):
    code = "AGENT_KEY_INVALID"


class AgentRevokedError(ForbiddenError):
    code = "AGENT_REVOKED"


class SSHError(AppError):
    code = "SSH_ERROR"
    status_code = 502


class PPKLoadError(SSHError):
    code = "PPK_LOAD_ERROR"


class AuthenticationError(SSHError):
    code = "SSH_AUTH_FAILED"


class HostKeyMismatchError(SSHError):
    code = "HOST_KEY_MISMATCH"


class ConnectionFailureError(SSHError):
    code = "SSH_CONNECTION_FAILED"


class CommandTimeoutError(AppError):
    code = "COMMAND_TIMEOUT"
    status_code = 504


class CommandFailedError(AppError):
    code = "COMMAND_FAILED"


class UploadError(AppError):
    code = "UPLOAD_FAILED"


class WorkflowError(AppError):
    code = "WORKFLOW_ERROR"


class MCPError(AppError):
    code = "MCP_ERROR"
