"""Unified SSH connection runtime.

Every live SSH connection — operator-published, workflow, or terminal — is an
independent object with its own state machine, keep-alive engine, reconnect
policy, execution lock, and optional PTY shells.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import paramiko

from servermind.core.errors import ServerUnavailableError
from servermind.ssh import file_ops
from servermind.ssh.connection import establish_connection
from servermind.ssh.exec_channel import run_exec_command, run_exec_script
from servermind.ssh.keepalive import KeepAliveEngine
from servermind.ssh.reconnect import ReconnectPolicy
from servermind.ssh.sftp_transfer import resolve_remote_home, sftp_put_pipelined
from servermind.ssh.shell_channel import ShellChannel
from servermind.ssh.types import (
    CommandRequest,
    CommandResult,
    ConnectionProfile,
    UploadResult,
)

logger = logging.getLogger(__name__)


def _iso() -> str:
    return datetime.now(UTC).isoformat()


class SSHConnection:
    def __init__(
        self,
        *,
        runtime: SSHRuntime,
        profile: ConnectionProfile,
        kind: str,
        connection_id: str | None = None,
        max_output_bytes: int = 4 * 1024 * 1024,
    ) -> None:
        self.id = connection_id or str(uuid4())
        self.runtime = runtime
        self.profile = profile
        self.kind = kind
        self.max_output_bytes = max_output_bytes
        self.state = "DISCONNECTED"
        self.client: paramiko.SSHClient | None = None
        self.error: str | None = None
        self.error_details: dict[str, Any] | None = None
        self.connected_at: str | None = None
        self.last_keepalive_at: str | None = None
        self.last_command_at: str | None = None
        self.commands_executed = 0
        self.reconnect_attempts = 0
        self.created_at = _iso()
        self._exec_lock = threading.RLock()
        self._shell_lock = threading.RLock()
        self._state_lock = threading.RLock()
        self._keepalive: KeepAliveEngine | None = None
        self._reconnect: ReconnectPolicy | None = None
        self._intentional_close = False
        self._shells: dict[str, ShellChannel] = {}
        self._connect_thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    def _set_state(self, state: str, *, error: str | None = None) -> None:
        with self._state_lock:
            self.state = state
            if error is not None:
                self.error = error
            if state == "CONNECTED":
                self.connected_at = _iso()
                self.error = None
                self.error_details = None
                self.reconnect_attempts = 0
        self.runtime._notify_state(self)

    def start(self) -> None:
        if self._connect_thread and self._connect_thread.is_alive():
            return
        self._intentional_close = False
        self._set_state("CONNECTING")
        self._connect_thread = threading.Thread(
            target=self._connect_initial,
            name=f"sm-connect-{self.id[:8]}",
            daemon=True,
        )
        self._connect_thread.start()

    def _connect_initial(self) -> None:
        try:
            client = establish_connection(self.profile, self.runtime.known_hosts_path)
        except Exception as exc:
            logger.error("Connection %s failed: %s", self.id, exc)
            self.error_details = getattr(exc, "details", None) if isinstance(getattr(exc, "details", None), dict) else None
            self._set_state("FAULT", error=str(exc))
            return
        with self._exec_lock:
            self.client = client
        self._start_keepalive(client)
        self._set_state("CONNECTED")
        logger.info("Connection %s ready (%s)", self.id, self.profile.hostname)

    # ------------------------------------------------------------------
    # Keep-alive and reconnect
    # ------------------------------------------------------------------
    def _start_keepalive(self, client: paramiko.SSHClient) -> None:
        self._stop_keepalive()
        engine = KeepAliveEngine(
            self.id,
            client,
            transport_interval_sec=self.profile.keepalive_transport_interval,
            app_interval_sec=self.profile.keepalive_app_interval,
            on_heartbeat=self._on_heartbeat,
            on_error=self._on_keepalive_error,
        )
        engine.start()
        self._keepalive = engine

    def _stop_keepalive(self) -> None:
        engine = self._keepalive
        self._keepalive = None
        if engine:
            engine.stop()

    def _on_heartbeat(self, timestamp: str) -> None:
        self.last_keepalive_at = timestamp
        self.runtime._notify_state(self)

    def _on_keepalive_error(self, _connection_id: str, exc: Exception) -> None:
        if self._intentional_close or self.state in {"DISCONNECTED", "RECONNECTING", "FAULT"}:
            return
        logger.warning("Connection %s dropped: %s", self.id, exc)
        self._begin_reconnect()

    def _begin_reconnect(self) -> None:
        self._stop_keepalive()
        self._close_shells()
        self._set_state("RECONNECTING", error="Connection lost; reconnecting")
        policy = ReconnectPolicy(
            self.id,
            self._reconnect_once,
            base_delay_sec=self.profile.reconnect_base_delay,
            max_attempts=self.profile.max_reconnect_attempts,
            on_attempt=self._on_reconnect_attempt,
            on_success=self._on_reconnect_success,
            on_fault=self._on_reconnect_fault,
        )
        self._reconnect = policy
        policy.start()

    def _reconnect_once(self) -> bool:
        if self._intentional_close:
            return False
        try:
            client = establish_connection(self.profile, self.runtime.known_hosts_path)
        except Exception as exc:
            logger.warning("Connection %s reconnect failed: %s", self.id, exc)
            self.error = str(exc)
            return False
        with self._exec_lock:
            old_client = self.client
            self.client = client
            if old_client:
                try:
                    old_client.close()
                except Exception:
                    pass
        self._start_keepalive(client)
        self._set_state("CONNECTED")
        return True

    def _on_reconnect_attempt(self, attempt: int) -> None:
        self.reconnect_attempts = attempt
        self.runtime._notify_state(self)

    def _on_reconnect_success(self) -> None:
        self.reconnect_attempts = 0
        self._reconnect = None
        logger.info("Connection %s reconnected", self.id)

    def _on_reconnect_fault(self) -> None:
        self._reconnect = None
        self._set_state("FAULT", error="Maximum reconnect attempts exhausted")

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------
    def _require_connected(self) -> paramiko.SSHClient:
        client = self.client
        transport = client.get_transport() if client else None
        if client is None or transport is None or not transport.is_active():
            raise ServerUnavailableError(
                f"Connection is not available (state: {self.state})",
                details={"connection_id": self.id, "state": self.state, "error": self.error},
            )
        return client

    def execute(self, request: CommandRequest) -> CommandResult:
        client = self._require_connected()
        with self._exec_lock:
            result = run_exec_command(
                client,
                request,
                max_output_bytes=self.max_output_bytes,
                sudo_password=self.profile.sudo_password,
            )
            self._record_command()
            return result

    def execute_script(self, request: CommandRequest) -> CommandResult:
        client = self._require_connected()
        with self._exec_lock:
            result = run_exec_script(
                client,
                request,
                max_output_bytes=self.max_output_bytes,
                sudo_password=self.profile.sudo_password,
            )
            self._record_command()
            return result

    def _record_command(self) -> None:
        self.commands_executed += 1
        self.last_command_at = _iso()

    def upload(
        self,
        local_path: str,
        remote_path: str,
        *,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> UploadResult:
        client = self._require_connected()
        start = time.monotonic()
        try:
            with self._exec_lock:
                sftp = client.open_sftp()
                try:
                    resolved = resolve_remote_home(sftp, remote_path)
                    transferred = sftp_put_pipelined(
                        sftp,
                        local_path,
                        resolved,
                        progress_callback=progress_callback,
                    )
                finally:
                    sftp.close()
            elapsed = time.monotonic() - start
            return UploadResult(
                success=True,
                local_path=local_path,
                remote_path=resolved,
                bytes_transferred=transferred,
                elapsed_seconds=elapsed,
                throughput_kbps=transferred / 1024 / elapsed if elapsed > 0 else 0,
            )
        except Exception as exc:
            return UploadResult(
                success=False,
                local_path=local_path,
                remote_path=remote_path,
                elapsed_seconds=time.monotonic() - start,
                error=str(exc),
            )

    # ------------------------------------------------------------------
    # SFTP inspection and sync
    # ------------------------------------------------------------------
    def sftp_list(self, path: str, *, limit: int = 200) -> dict[str, Any]:
        client = self._require_connected()
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, path or ".")
                return file_ops.list_directory(sftp, resolved, limit=limit)
            finally:
                sftp.close()

    def sftp_stat(self, path: str) -> dict[str, Any]:
        client = self._require_connected()
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, path)
                return file_ops.stat_path(sftp, resolved)
            finally:
                sftp.close()

    def sftp_read(self, path: str, *, max_bytes: int = 262_144) -> dict[str, Any]:
        client = self._require_connected()
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, path)
                return file_ops.read_file(sftp, resolved, max_bytes=max_bytes)
            finally:
                sftp.close()

    def sftp_write(self, path: str, content: str, *, max_bytes: int = 1_000_000) -> dict[str, Any]:
        payload = content.encode("utf-8")
        if len(payload) > max_bytes:
            raise ValueError(f"Content exceeds {max_bytes} bytes")
        client = self._require_connected()
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, path)
                with sftp.open(resolved, "w") as handle:
                    handle.write(content)
                return {"path": resolved, "bytes": len(payload)}
            finally:
                sftp.close()

    def sftp_download(self, remote_path: str, local_path: str) -> int:
        client = self._require_connected()
        target = Path(local_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, remote_path)
                sftp.get(resolved, str(target))
                return target.stat().st_size
            finally:
                sftp.close()

    def sftp_search(
        self,
        root: str,
        *,
        pattern: str = "*",
        content_pattern: str | None = None,
        max_results: int = 100,
        max_depth: int = 8,
    ) -> dict[str, Any]:
        client = self._require_connected()
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, root or ".")
                return file_ops.search_files(
                    sftp,
                    resolved,
                    pattern=pattern,
                    content_pattern=content_pattern,
                    max_results=max_results,
                    max_depth=max_depth,
                )
            finally:
                sftp.close()

    def sync_directory(
        self,
        local_dir: str,
        remote_dir: str,
        *,
        excludes: list[str] | None = None,
        use_checksum: bool = False,
        delete_extra: bool = False,
        dry_run: bool = False,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, Any]:
        client = self._require_connected()
        root = file_ops.local_dir_for(local_dir)
        patterns = excludes if excludes is not None else file_ops.default_excludes()
        with self._exec_lock:
            sftp = client.open_sftp()
            try:
                resolved = resolve_remote_home(sftp, remote_dir)
                if not dry_run:
                    file_ops._ensure_remote_dir(sftp, resolved)
                planned = file_ops.plan_sync(
                    sftp,
                    local_dir=root,
                    remote_dir=resolved,
                    excludes=patterns,
                    use_checksum=use_checksum,
                )
                deletions = (
                    file_ops.collect_deletions(
                        sftp,
                        local_dir=root,
                        remote_dir=resolved,
                        excludes=patterns,
                    )
                    if delete_extra
                    else []
                )
                if dry_run:
                    return {
                        "local_path": str(root),
                        "remote_path": resolved,
                        "planned": planned,
                        "deletions": deletions,
                        "upload_count": sum(1 for item in planned if item["action"] == "upload"),
                        "skip_count": sum(1 for item in planned if item["action"] == "skip"),
                        "delete_count": len(deletions),
                        "dry_run": True,
                    }
                result = file_ops.execute_sync(
                    connection=self,
                    sftp=sftp,
                    local_dir=root,
                    remote_dir=resolved,
                    planned=planned,
                    deletions=deletions,
                    progress_callback=progress_callback,
                )
                return {
                    "local_path": str(root),
                    "remote_path": resolved,
                    "planned": planned,
                    "dry_run": False,
                    **result,
                }
            finally:
                sftp.close()

    # ------------------------------------------------------------------
    # Shell
    # ------------------------------------------------------------------
    def get_shell(self, kind: str = "web") -> ShellChannel:
        client = self._require_connected()
        with self._shell_lock:
            existing = self._shells.get(kind)
            if existing and existing.is_open():
                return existing
            shell = ShellChannel(client)
            shell.open(suppress_echo=(kind == "agent"), term="xterm-256color")
            self._shells[kind] = shell
            return shell

    def terminal_send(self, text: str, timeout_sec: int = 60) -> tuple[str, str]:
        shell = self.get_shell("agent")
        return shell.send_command(text, timeout_sec=timeout_sec)

    def _close_shells(self) -> None:
        with self._shell_lock:
            shells = list(self._shells.values())
            self._shells.clear()
        for shell in shells:
            try:
                shell.close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Teardown
    # ------------------------------------------------------------------
    def disconnect(self) -> None:
        self._intentional_close = True
        policy = self._reconnect
        self._reconnect = None
        if policy:
            policy.stop()
        self._stop_keepalive()
        self._close_shells()
        with self._exec_lock:
            client = self.client
            self.client = None
            if client:
                try:
                    client.close()
                except Exception:
                    pass
        self._set_state("DISCONNECTED")

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "profile_id": self.profile.id,
            "display_name": self.profile.display_name,
            "hostname": self.profile.hostname,
            "port": self.profile.port,
            "username": self.profile.username,
            "kind": self.kind,
            "state": self.state,
            "connected_at": self.connected_at,
            "last_keepalive_at": self.last_keepalive_at,
            "last_command_at": self.last_command_at,
            "commands_executed": self.commands_executed,
            "reconnect_attempts": self.reconnect_attempts,
            "error": self.error,
            "created_at": self.created_at,
        }


class SSHRuntime:
    def __init__(self, *, known_hosts_path: Path, max_output_bytes: int = 4 * 1024 * 1024) -> None:
        self.known_hosts_path = known_hosts_path
        self.max_output_bytes = max_output_bytes
        self._connections: dict[str, SSHConnection] = {}
        self._lock = threading.RLock()
        self._listeners: list[Callable[[SSHConnection], None]] = []
        self._listener_lock = threading.Lock()

    def add_state_listener(self, listener: Callable[[SSHConnection], None]) -> None:
        with self._listener_lock:
            self._listeners.append(listener)

    def _notify_state(self, connection: SSHConnection) -> None:
        with self._listener_lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(connection)
            except Exception:
                logger.exception("SSH state listener failed")

    def create(
        self,
        profile: ConnectionProfile,
        *,
        kind: str = "operator",
        connection_id: str | None = None,
        auto_start: bool = True,
    ) -> SSHConnection:
        connection = SSHConnection(
            runtime=self,
            profile=profile,
            kind=kind,
            connection_id=connection_id,
            max_output_bytes=self.max_output_bytes,
        )
        with self._lock:
            self._connections[connection.id] = connection
        self._notify_state(connection)
        if auto_start:
            connection.start()
        return connection

    def get(self, connection_id: str) -> SSHConnection | None:
        with self._lock:
            return self._connections.get(connection_id)

    def require(self, connection_id: str) -> SSHConnection:
        connection = self.get(connection_id)
        if connection is None:
            raise ServerUnavailableError(
                "Connection not found", details={"connection_id": connection_id}
            )
        return connection

    def list(self) -> list[SSHConnection]:
        with self._lock:
            return list(self._connections.values())

    def list_public(self) -> list[dict[str, Any]]:
        return [connection.public() for connection in self.list()]

    def disconnect(self, connection_id: str, *, remove: bool = True) -> None:
        connection = self.get(connection_id)
        if connection is None:
            return
        connection.disconnect()
        if remove:
            with self._lock:
                self._connections.pop(connection_id, None)

    def shutdown(self) -> None:
        with self._lock:
            connections = list(self._connections.values())
            self._connections.clear()
        for connection in connections:
            try:
                connection.disconnect()
            except Exception:
                logger.exception("Error closing connection %s", connection.id)

    def count_by_state(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for connection in self.list():
            counts[connection.state] = counts.get(connection.state, 0) + 1
        return counts
