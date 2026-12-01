"""Local port forwarding over an SSH connection."""

from __future__ import annotations

import logging
import select
import socketserver
import threading
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from servermind.core.errors import (
    ConflictError,
    NotFoundError,
    ServerUnavailableError,
    ValidationError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import TunnelRecord
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.ssh.runtime import SSHRuntime

logger = logging.getLogger(__name__)


class _TunnelHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        transport = self.server.ssh_transport  # type: ignore[attr-defined]
        remote_host = self.server.remote_host  # type: ignore[attr-defined]
        remote_port = self.server.remote_port  # type: ignore[attr-defined]
        try:
            channel = transport.open_channel(
                "direct-tcpip",
                (remote_host, remote_port),
                self.request.getpeername(),
            )
        except Exception as exc:
            logger.error("Tunnel open_channel failed: %s", exc)
            return
        if channel is None:
            return
        try:
            while True:
                readable, _, _ = select.select([self.request, channel], [], [], 1.0)
                if self.request in readable:
                    data = self.request.recv(8192)
                    if not data:
                        break
                    channel.sendall(data)
                if channel in readable:
                    data = channel.recv(8192)
                    if not data:
                        break
                    self.request.sendall(data)
        except Exception:
            pass
        finally:
            try:
                channel.close()
            except Exception:
                pass
            try:
                self.request.close()
            except Exception:
                pass


class _ForwardServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, ssh_transport, remote_host, remote_port, connection_id=""):
        self.ssh_transport = ssh_transport
        self.remote_host = remote_host
        self.remote_port = remote_port
        self.connection_id = connection_id
        super().__init__(address, handler)


class TunnelService:
    def __init__(
        self,
        *,
        runtime: SSHRuntime,
        broker: EventBroker,
        audit: AuditService,
    ) -> None:
        self.runtime = runtime
        self.broker = broker
        self.audit = audit
        self._servers: dict[str, _ForwardServer] = {}
        self._lock = threading.RLock()

    def _public(self, row: TunnelRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "connection_id": row.connection_id,
            "local_port": row.local_port,
            "remote_host": row.remote_host,
            "remote_port": row.remote_port,
            "status": row.status,
            "url": f"http://127.0.0.1:{row.local_port}/",
            "created_at": row.created_at.isoformat(),
            "stopped_at": row.stopped_at.isoformat() if row.stopped_at else None,
        }

    def list(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(TunnelRecord).order_by(TunnelRecord.created_at.desc()).limit(100).all()
            return [self._public(row) for row in rows]

    def start(
        self,
        *,
        connection_id: str,
        local_port: int,
        remote_host: str = "localhost",
        remote_port: int = 80,
    ) -> dict[str, Any]:
        if not 1 <= int(local_port) <= 65535:
            raise ValidationError("local_port must be between 1 and 65535")
        if not 1 <= int(remote_port) <= 65535:
            raise ValidationError("remote_port must be between 1 and 65535")
        connection = self.runtime.require(connection_id)
        if connection.state != "CONNECTED" or connection.client is None:
            raise ServerUnavailableError("SSH connection is not active")
        transport = connection.client.get_transport()
        if transport is None or not transport.is_active():
            raise ServerUnavailableError("SSH transport is not active")

        with self._lock:
            for server in self._servers.values():
                if server.server_address[1] == int(local_port):
                    raise ConflictError(f"Local port {local_port} is already used by a tunnel")
            try:
                server = _ForwardServer(
                    ("127.0.0.1", int(local_port)),
                    _TunnelHandler,
                    transport,
                    remote_host,
                    int(remote_port),
                    connection_id=connection_id,
                )
            except OSError as exc:
                raise ConflictError(f"Could not bind 127.0.0.1:{local_port}: {exc}") from exc
            tunnel_id = str(uuid4())
            thread = threading.Thread(
                target=server.serve_forever, daemon=True, name=f"sm-tunnel-{local_port}"
            )
            thread.start()
            self._servers[tunnel_id] = server

        with session_scope() as db:
            row = TunnelRecord(
                id=tunnel_id,
                connection_id=connection_id,
                local_port=int(local_port),
                remote_host=remote_host,
                remote_port=int(remote_port),
                status="ACTIVE",
            )
            db.add(row)
            db.flush()
            data = self._public(row)
        self.audit.emit(
            category="CONNECTION",
            level="INFO",
            action="tunnel.started",
            message=f"Tunnel 127.0.0.1:{local_port} -> {remote_host}:{remote_port}",
            actor_type="OPERATOR",
            actor_name="operator",
            connection_id=connection_id,
            payload={"tunnel_id": tunnel_id},
        )
        self.broker.publish(EVENT["CONNECTION"], {"action": "tunnel.started", "tunnel": data})
        return data

    def stop(self, tunnel_id: str) -> dict[str, Any]:
        with self._lock:
            server = self._servers.pop(tunnel_id, None)
            if server is not None:
                try:
                    server.shutdown()
                    server.server_close()
                except Exception:
                    pass
        with session_scope() as db:
            row = db.get(TunnelRecord, tunnel_id)
            if row is None:
                raise NotFoundError("Tunnel not found", details={"tunnel_id": tunnel_id})
            row.status = "STOPPED"
            row.stopped_at = datetime.now(UTC)
            data = self._public(row)
        self.audit.emit(
            category="CONNECTION",
            level="INFO",
            action="tunnel.stopped",
            message=f"Tunnel on port {data['local_port']} stopped",
            actor_type="OPERATOR",
            actor_name="operator",
            connection_id=data["connection_id"],
            payload={"tunnel_id": tunnel_id},
        )
        return data

    def stop_for_connection(self, connection_id: str) -> None:
        with self._lock:
            to_stop = [
                tunnel_id
                for tunnel_id, server in self._servers.items()
                if getattr(server, "connection_id", None) == connection_id
            ]
        for tunnel_id in to_stop:
            try:
                self.stop(tunnel_id)
            except Exception:
                pass

    def shutdown(self) -> None:
        with self._lock:
            ids = list(self._servers)
        for tunnel_id in ids:
            try:
                self.stop(tunnel_id)
            except Exception:
                pass
