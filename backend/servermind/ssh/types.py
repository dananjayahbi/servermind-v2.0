"""SSH domain types shared by the runtime and API layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class ConnectionProfile:
    id: str
    display_name: str
    hostname: str
    port: int
    username: str
    auth_method: str = "ppk"
    ppk_file_path: str | None = None
    password: str | None = None
    sudo_password: str | None = None
    passphrase: str | None = None
    keepalive_transport_interval: int = 30
    keepalive_app_interval: int = 60
    connection_timeout: int = 30
    max_reconnect_attempts: int | None = None
    reconnect_base_delay: int = 5
    notes: str | None = None
    certificate_path: str | None = None
    agent_forwarding: str = "disabled"
    environment: str = "dev"
    jump_profiles: list[ConnectionProfile] = field(default_factory=list)

    @property
    def jump_path(self) -> list[str]:
        return [hop.display_name for hop in self.jump_profiles]


@dataclass(slots=True)
class CommandRequest:
    command_text: str
    actor_type: str = "OPERATOR"
    actor_id: str | None = None
    actor_name: str | None = None
    mode: str = "EXEC"
    timeout_sec: int = 300
    command_id: str = field(default_factory=lambda: str(uuid4()))
    submitted_at: str = field(default_factory=utcnow_iso)
    lease_id: str | None = None
    published_server_id: str | None = None


@dataclass(slots=True)
class CommandResult:
    command_id: str
    status: str = "COMPLETED"
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    truncated: bool = False
    duration_ms: int = 0
    completed_at: str = field(default_factory=utcnow_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "status": self.status,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "truncated": self.truncated,
            "duration_ms": self.duration_ms,
            "completed_at": self.completed_at,
        }


@dataclass(slots=True)
class UploadResult:
    success: bool
    local_path: str
    remote_path: str
    bytes_transferred: int = 0
    elapsed_seconds: float = 0.0
    throughput_kbps: float = 0.0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "local_path": self.local_path,
            "remote_path": self.remote_path,
            "bytes_transferred": self.bytes_transferred,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "throughput_kbps": round(self.throughput_kbps, 1),
            "error": self.error,
        }


CONNECTION_STATES = {
    "DISCONNECTED",
    "CONNECTING",
    "CONNECTED",
    "RECONNECTING",
    "FAULT",
}
