"""Runtime configuration and filesystem layout.

All paths are resolved once at process start. Electron passes an explicit data
directory so that development, packaged desktop builds, and tests never share
state accidentally.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_NAME = "ServerMind"
APP_SLUG = "servermind"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 47831
DEFAULT_DEV_ORIGIN = "http://127.0.0.1:47832"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def default_data_dir() -> Path:
    """Return the platform-appropriate user data directory."""
    override = os.environ.get("SERVERMIND_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()

    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg) / APP_SLUG
    return Path.home() / ".local" / "share" / APP_SLUG


@dataclass(slots=True)
class Paths:
    root: Path
    db: Path
    secret_key: Path
    runtime: Path
    audit_log: Path
    known_hosts: Path
    keys: Path
    artifacts: Path
    agent_uploads: Path
    backups: Path
    frontend_dist: Path | None
    logs: Path

    def ensure(self) -> None:
        for directory in (
            self.root,
            self.logs,
            self.keys,
            self.artifacts,
            self.agent_uploads,
            self.backups,
            self.db.parent,
        ):
            directory.mkdir(parents=True, exist_ok=True)


@dataclass(slots=True)
class RuntimeConfig:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    data_dir: Path = field(default_factory=default_data_dir)
    log_level: str = "INFO"
    dev_origin: str = DEFAULT_DEV_ORIGIN
    operator_token: str | None = None
    mcp_enabled: bool = True
    open_browser: bool = False
    static_dir: Path | None = None
    max_output_bytes: int = 4 * 1024 * 1024
    default_command_timeout: int = 300
    lease_default_ttl: int = 900
    lease_min_ttl: int = 60
    lease_max_ttl: int = 86400
    max_concurrent_commands: int = 64
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: str | Path | None = None,
        host: str | None = None,
        port: int | None = None,
    ) -> RuntimeConfig:
        resolved_data = Path(data_dir).expanduser().resolve() if data_dir else default_data_dir()
        static_raw = os.environ.get("SERVERMIND_FRONTEND_DIST", "").strip()
        static_dir = Path(static_raw).expanduser().resolve() if static_raw else None
        return cls(
            host=host or os.environ.get("SERVERMIND_HOST", DEFAULT_HOST),
            port=port or _env_int("SERVERMIND_PORT", DEFAULT_PORT),
            data_dir=resolved_data,
            log_level=os.environ.get("SERVERMIND_LOG_LEVEL", "INFO").upper(),
            dev_origin=os.environ.get("SERVERMIND_DEV_ORIGIN", DEFAULT_DEV_ORIGIN),
            operator_token=os.environ.get("SERVERMIND_OPERATOR_TOKEN") or None,
            mcp_enabled=_env_bool("SERVERMIND_MCP_ENABLED", True),
            open_browser=_env_bool("SERVERMIND_OPEN_BROWSER", False),
            static_dir=static_dir,
            max_output_bytes=_env_int("SERVERMIND_MAX_OUTPUT_BYTES", 4 * 1024 * 1024),
            default_command_timeout=_env_int("SERVERMIND_DEFAULT_COMMAND_TIMEOUT", 300),
            lease_default_ttl=_env_int("SERVERMIND_LEASE_DEFAULT_TTL", 900),
            lease_min_ttl=_env_int("SERVERMIND_LEASE_MIN_TTL", 60),
            lease_max_ttl=_env_int("SERVERMIND_LEASE_MAX_TTL", 86400),
            max_concurrent_commands=_env_int("SERVERMIND_MAX_CONCURRENT_COMMANDS", 64),
        )

    def paths(self) -> Paths:
        root = self.data_dir
        static = self.static_dir
        if static is None:
            repo_root = Path(__file__).resolve().parents[3]
            candidate = repo_root / "frontend" / "out"
            static = candidate if candidate.exists() else None
        return Paths(
            root=root,
            db=root / "servermind.db",
            secret_key=root / "secret.key",
            runtime=root / "runtime.json",
            audit_log=root / "logs" / "audit.log",
            known_hosts=root / "known_hosts",
            keys=root / "keys",
            artifacts=root / "artifacts",
            agent_uploads=root / "agent-uploads",
            backups=root / "backups",
            frontend_dist=static,
            logs=root / "logs",
        )
