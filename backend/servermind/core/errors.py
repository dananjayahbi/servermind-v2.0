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
        entry: dict[str, Any] = {}
        try:
            from servermind.mcp.catalog import ERROR_CATALOGUE

            entry = ERROR_CATALOGUE.get(self.code, {})
        except Exception:
            entry = {}
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "retryable": entry.get("retryable", False),
                "category": entry.get("category", "server"),
                "remediation": entry.get("remediation")
                or "Inspect the message and adjust the request.",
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


class LeaseCapabilityError(ForbiddenError):
    code = "LEASE_CAPABILITY_DENIED"


class LeaseQuotaError(ConflictError):
    code = "LEASE_QUOTA_EXCEEDED"


class LeaseBlackoutError(ForbiddenError):
    code = "LEASE_OUTSIDE_SAFE_WINDOW"


class LeaseReservationError(ConflictError):
    code = "LEASE_RESERVATION_CONFLICT"


class LeaseBundleError(ConflictError):
    code = "LEASE_BUNDLE_FAILED"


class QueueEntryNotFoundError(NotFoundError):
    code = "QUEUE_ENTRY_NOT_FOUND"


class ServerPoolNotFoundError(NotFoundError):
    code = "SERVER_POOL_NOT_FOUND"


class ServerPoolEmptyError(ConflictError):
    code = "SERVER_POOL_EMPTY"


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


class ToolNotAllowedError(ForbiddenError):
    code = "TOOL_NOT_ALLOWED"


class ArgumentPolicyError(ForbiddenError):
    code = "ARGUMENT_POLICY_DENIED"


class ConcurrencyLimitError(RateLimitError):
    code = "CONCURRENCY_LIMITED"


class OutputBudgetError(AppError):
    code = "OUTPUT_BUDGET_EXCEEDED"
    status_code = 413


class ApprovalRequiredError(AppError):
    code = "APPROVAL_REQUIRED"
    status_code = 428


class ApprovalNotFoundError(NotFoundError):
    code = "APPROVAL_NOT_FOUND"


class ApprovalExpiredError(ConflictError):
    code = "APPROVAL_EXPIRED"


class ApprovalRejectedError(ForbiddenError):
    code = "APPROVAL_REJECTED"


class ApprovalUsedError(ConflictError):
    code = "APPROVAL_ALREADY_USED"


class IdempotencyKeyReusedError(ConflictError):
    code = "IDEMPOTENCY_KEY_REUSED"


class ServiceNotAllowedError(ForbiddenError):
    code = "SERVICE_NOT_ALLOWED"


class FederationDisabledError(ForbiddenError):
    code = "FEDERATION_DISABLED"


class PeerNotFoundError(NotFoundError):
    code = "PEER_NOT_FOUND"


class PeerToolNotAllowedError(ForbiddenError):
    code = "PEER_TOOL_NOT_ALLOWED"


class FileNotFoundRemoteError(NotFoundError):
    code = "FILE_NOT_FOUND"


class FileTooLargeError(AppError):
    code = "FILE_TOO_LARGE"
    status_code = 413


class RemotePathNotAllowedError(ForbiddenError):
    code = "PATH_NOT_ALLOWED"


class SyncFailedError(AppError):
    code = "SYNC_FAILED"


class TunnelFailedError(AppError):
    code = "TUNNEL_FAILED"
    status_code = 502


# ---------------------------------------------------------------------------
# Fleet management
# ---------------------------------------------------------------------------


class ServerMaintenanceError(ConflictError):
    code = "SERVER_IN_MAINTENANCE"


class EnvironmentGuardError(ForbiddenError):
    code = "ENVIRONMENT_GUARD_BLOCKED"


class HostKeyApprovalRequiredError(ForbiddenError):
    code = "HOST_KEY_APPROVAL_REQUIRED"


class DiscoveryApprovalRequiredError(ForbiddenError):
    code = "DISCOVERY_APPROVAL_REQUIRED"


class ImportParseError(ValidationError):
    code = "IMPORT_PARSE_FAILED"


class BlueprintError(ConflictError):
    code = "BLUEPRINT_FAILED"


class CertificateError(ConflictError):
    code = "CERTIFICATE_FAILED"


class DecommissionError(ConflictError):
    code = "DECOMMISSION_FAILED"


class CredentialExpiredError(ForbiddenError):
    code = "CREDENTIAL_EXPIRED"


class FleetConflictError(ConflictError):
    code = "FLEET_CONFLICT"


# ---------------------------------------------------------------------------
# Deployment and release engineering
# ---------------------------------------------------------------------------


class DeploymentError(AppError):
    code = "DEPLOYMENT_FAILED"


class DeploymentDisabledError(ForbiddenError):
    code = "DEPLOYMENT_DISABLED"


class DeploymentTargetNotFoundError(NotFoundError):
    code = "DEPLOYMENT_TARGET_NOT_FOUND"


class DeploymentTargetConflictError(ConflictError):
    code = "DEPLOYMENT_TARGET_CONFLICT"


class ReleaseNotFoundError(NotFoundError):
    code = "RELEASE_NOT_FOUND"


class ReleaseImmutableError(ConflictError):
    code = "RELEASE_IMMUTABLE"


class ReleaseIntegrityError(ConflictError):
    code = "RELEASE_INTEGRITY_FAILED"


class DeploymentLockedError(ConflictError):
    code = "DEPLOYMENT_LOCKED"


class DeploymentFrozenError(ForbiddenError):
    code = "DEPLOYMENT_FROZEN"


class DeploymentPinnedError(ConflictError):
    code = "DEPLOYMENT_PINNED"


class DeploymentApprovalRequiredError(AppError):
    code = "DEPLOYMENT_APPROVAL_REQUIRED"
    status_code = 428


class DeploymentApprovalNotFoundError(NotFoundError):
    code = "DEPLOYMENT_APPROVAL_NOT_FOUND"


class DeploymentApprovalRejectedError(ForbiddenError):
    code = "DEPLOYMENT_APPROVAL_REJECTED"


class DeploymentUnsafeMigrationError(ConflictError):
    code = "DEPLOYMENT_UNSAFE_MIGRATION"


class DeploymentHealthError(AppError):
    code = "DEPLOYMENT_HEALTH_FAILED"
    status_code = 502


class DeploymentCancelledError(ConflictError):
    code = "DEPLOYMENT_CANCELLED"


class DeploymentNotCancellableError(ConflictError):
    code = "DEPLOYMENT_NOT_CANCELLABLE"


class DeploymentDriftError(ConflictError):
    code = "DEPLOYMENT_DRIFT_DETECTED"


class DeploymentParityError(ConflictError):
    code = "DEPLOYMENT_PARITY_FAILED"


class DeploymentWebhookError(ForbiddenError):
    code = "DEPLOYMENT_WEBHOOK_REJECTED"


class DeploymentAgentNotAllowedError(ForbiddenError):
    code = "DEPLOYMENT_AGENT_NOT_ALLOWED"


# ---------------------------------------------------------------------------
# Data and persistence (DAT-01..DAT-12)
# ---------------------------------------------------------------------------


class SchemaTooNewError(ConflictError):
    code = "SCHEMA_TOO_NEW"

    def __init__(self, current: int, supported: int) -> None:
        super().__init__(
            f"The database schema version {current} is newer than this app supports ({supported}). "
            "Upgrade ServerMind before opening this workspace.",
            details={"current": current, "supported": supported},
        )


class DataError(AppError):
    code = "DATA_ERROR"


class BackupError(AppError):
    code = "BACKUP_FAILED"


class BackupNotFoundError(NotFoundError):
    code = "BACKUP_NOT_FOUND"


class RestoreError(ConflictError):
    code = "RESTORE_FAILED"


class WorkspaceNotFoundError(NotFoundError):
    code = "WORKSPACE_NOT_FOUND"


class WorkspaceConflictError(ConflictError):
    code = "WORKSPACE_CONFLICT"


class WorkspaceActiveError(ConflictError):
    code = "WORKSPACE_ACTIVE"


class TransferError(AppError):
    code = "TRANSFER_FAILED"


class RetentionError(AppError):
    code = "RETENTION_FAILED"


class ArchiveError(AppError):
    code = "ARCHIVE_FAILED"


class KeyRotationError(AppError):
    code = "KEY_ROTATION_FAILED"


class OutboxError(AppError):
    code = "OUTBOX_FAILED"


class ReplicaError(AppError):
    code = "REPLICA_ERROR"
