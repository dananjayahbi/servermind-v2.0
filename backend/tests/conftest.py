from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from servermind.core.config import RuntimeConfig
from servermind.core.events import EventBroker
from servermind.core.security import SecretBox
from servermind.db.session import init_database
from servermind.services.access import AccessRequestService
from servermind.services.agents import AgentService
from servermind.services.approvals import ApprovalService
from servermind.services.audit import AuditService
from servermind.services.commands import CommandService
from servermind.services.context import ContextService
from servermind.services.federation import PeerDirectory
from servermind.services.fleet import FleetService
from servermind.services.idempotency import IdempotencyService
from servermind.services.leases import LeaseService
from servermind.services.observability import ObservabilityService
from servermind.services.profiles import ProfileService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.services.tunnels import TunnelService
from servermind.services.uploads import UploadService
from servermind.services.workflows import WorkflowService
from servermind.ssh.types import CommandResult, UploadResult
from servermind.workflows.engine import WorkflowEngine


class FakeConnection:
    state = "CONNECTED"

    def __init__(self, connection_id: str) -> None:
        self.id = connection_id
        self.error = None
        self.connected_at = None
        self.commands_executed = 0

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "state": self.state}

    def execute(self, request) -> CommandResult:
        self.commands_executed += 1
        text = request.command_text
        if "exit 7" in text:
            return CommandResult(
                command_id=request.command_id,
                status="COMPLETED",
                exit_code=7,
                stdout="",
                stderr="failed",
                duration_ms=3,
            )
        return CommandResult(
            command_id=request.command_id,
            status="COMPLETED",
            exit_code=0,
            stdout=f"echo:{text}",
            duration_ms=2,
        )

    def execute_script(self, request) -> CommandResult:
        self.commands_executed += 1
        return CommandResult(
            command_id=request.command_id,
            status="COMPLETED",
            exit_code=0,
            stdout=f"script:{request.command_text}",
            duration_ms=4,
        )

    def terminal_send(self, text: str, timeout_sec: int = 60) -> tuple[str, str]:
        return f"terminal:{text}", "COMPLETED"

    def upload(self, local_path, remote_path, *, progress_callback=None) -> UploadResult:
        if progress_callback:
            progress_callback(10, 10)
        return UploadResult(
            success=True,
            local_path=str(local_path),
            remote_path=remote_path,
            bytes_transferred=10,
            elapsed_seconds=0.1,
            throughput_kbps=100.0,
        )


class FakeRuntime:
    def __init__(self) -> None:
        self.connections: dict[str, FakeConnection] = {}
        self.known_hosts_path = Path("./known_hosts")

    def get(self, connection_id: str):
        return self.connections.get(connection_id)

    def require(self, connection_id: str):
        connection = self.connections.get(connection_id)
        if connection is None:
            raise RuntimeError("Connection not found")
        return connection

    def create(self, profile, *, kind="operator", connection_id=None, auto_start=True):
        connection = FakeConnection(connection_id or "generated")
        self.connections[connection.id] = connection
        return connection

    def disconnect(self, connection_id: str, remove: bool = True) -> None:
        self.connections.pop(connection_id, None)

    def add_state_listener(self, listener) -> None:
        return None


@pytest.fixture()
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "servermind"
    root.mkdir()
    monkeypatch.setenv("SERVERMIND_HOME", str(root))
    monkeypatch.setenv("SERVERMIND_LEASE_DEFAULT_TTL", "900")
    return root


@pytest.fixture()
def config(data_dir: Path) -> RuntimeConfig:
    config = RuntimeConfig.from_env(data_dir=data_dir)
    config.paths().ensure()
    init_database(config.paths(), seed=True)
    return config


@pytest.fixture()
def services(config: RuntimeConfig):
    paths = config.paths()
    init_database(paths, seed=True)
    broker = EventBroker()
    box = SecretBox(paths.secret_key)
    audit = AuditService(broker=broker, log_path=paths.audit_log, persist=True)
    settings = SettingsService(broker=broker, audit=audit, data_root=paths.root)
    profiles = ProfileService(box, paths.keys)
    runtime = FakeRuntime()
    published = PublishedService(
        profiles=profiles,
        runtime=runtime,
        broker=broker,
        audit=audit,
        settings=settings,
    )
    leases = LeaseService(
        published=published,
        runtime=runtime,
        broker=broker,
        audit=audit,
        settings=settings,
    )
    access = AccessRequestService(published=published, broker=broker, audit=audit)
    agents = AgentService()
    fleet = FleetService(
        profiles=profiles,
        published=published,
        runtime=runtime,
        broker=broker,
        audit=audit,
        settings=settings,
        data_root=paths.root,
        known_hosts_path=paths.known_hosts,
        leases=leases,
    )
    commands = CommandService(
        runtime=runtime,
        leases=leases,
        published=published,
        broker=broker,
        audit=audit,
        settings=settings,
        fleet=fleet,
    )
    fleet.commands = commands
    published.fleet = fleet
    uploads = UploadService(
        artifacts_dir=paths.artifacts,
        data_dir=paths.root,
        runtime=runtime,
        leases=leases,
        broker=broker,
        audit=audit,
        settings=settings,
    )
    tunnels = TunnelService(runtime=runtime, broker=broker, audit=audit)
    leases.tunnels = tunnels
    workflow_engine = WorkflowEngine(
        runtime=runtime,
        uploads=uploads,
        published=published,
        broker=broker,
        audit=audit,
        settings=settings,
        artifacts_dir=paths.artifacts / "workflows",
    )
    workflows = WorkflowService(
        runtime=runtime,
        engine=workflow_engine,
        published=published,
        uploads=uploads,
        broker=broker,
        audit=audit,
        settings=settings,
        box=box,
    )
    approvals = ApprovalService(broker=broker, audit=audit)
    idempotency = IdempotencyService()
    context = ContextService(broker=broker)
    federation = PeerDirectory(paths.root / "peers.json")
    observability = ObservabilityService(
        settings=settings,
        broker=broker,
        audit=audit,
        commands=commands,
        published=published,
        fleet=fleet,
        secret_resolver=workflows.resolve_secret,
    )
    fleet.alert_dispatcher = observability.dispatch_alert
    yield {
        "paths": paths,
        "audit": audit,
        "settings": settings,
        "profiles": profiles,
        "runtime": runtime,
        "published": published,
        "leases": leases,
        "access": access,
        "agents": agents,
        "fleet": fleet,
        "commands": commands,
        "workflow_engine": workflow_engine,
        "workflows": workflows,
        "uploads": uploads,
        "tunnels": tunnels,
        "approvals": approvals,
        "idempotency": idempotency,
        "context": context,
        "federation": federation,
        "observability": observability,
    }
