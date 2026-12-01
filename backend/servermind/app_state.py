"""Composition root for the ServerMind backend."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from servermind import __version__
from servermind.core.config import RuntimeConfig
from servermind.core.events import EventBroker
from servermind.core.security import SecretBox, generate_operator_token, write_owner_only
from servermind.db.models import Agent
from servermind.db.session import init_database, seed_defaults, session_scope
from servermind.mcp.budget import BudgetManager
from servermind.mcp.http_server import create_mcp
from servermind.mcp.operations import AgentOperations
from servermind.services.access import AccessRequestService
from servermind.services.agents import AgentService
from servermind.services.analytics import AnalyticsService
from servermind.services.approvals import ApprovalService
from servermind.services.audit import AuditService, set_audit_service
from servermind.services.commands import CommandService
from servermind.services.connections import ConnectionService
from servermind.services.context import ContextService
from servermind.services.federation import PeerDirectory
from servermind.services.idempotency import IdempotencyService
from servermind.services.leases import LeaseService
from servermind.services.profiles import ProfileService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService, set_settings_service
from servermind.services.tunnels import TunnelService
from servermind.services.uploads import UploadService
from servermind.services.workflows import WorkflowService
from servermind.ssh.runtime import SSHRuntime
from servermind.workflows.engine import WorkflowEngine

logger = logging.getLogger(__name__)


class AppState:
    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config
        self.paths = config.paths()
        self.paths.ensure()
        self.started_at = time.time()
        self.operator_token = config.operator_token or generate_operator_token()
        self.broker = EventBroker()
        self.box = SecretBox(self.paths.secret_key)
        self.budget = BudgetManager()

        init_database(self.paths, seed=False)

        self.audit = AuditService(
            broker=self.broker,
            log_path=self.paths.audit_log,
            buffer_size=int(os.environ.get("SERVERMIND_AUDIT_BUFFER", "5000")),
        )
        set_audit_service(self.audit)
        self.settings = SettingsService(self.broker, self.audit, data_root=self.paths.root)
        set_settings_service(self.settings)
        seed_defaults()

        self.profiles = ProfileService(self.box, self.paths.keys)
        self.agents = AgentService()
        self.runtime = SSHRuntime(
            known_hosts_path=self.paths.known_hosts,
            max_output_bytes=int(self.settings.get("max_output_bytes", config.max_output_bytes)),
        )
        self.published = PublishedService(
            profiles=self.profiles,
            runtime=self.runtime,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
        )
        self.leases = LeaseService(
            published=self.published,
            runtime=self.runtime,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
        )
        self.access = AccessRequestService(
            published=self.published, broker=self.broker, audit=self.audit
        )
        self.commands = CommandService(
            runtime=self.runtime,
            leases=self.leases,
            published=self.published,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
        )
        self.uploads = UploadService(
            artifacts_dir=self.paths.artifacts,
            data_dir=self.paths.root,
            runtime=self.runtime,
            leases=self.leases,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
        )
        self.tunnels = TunnelService(runtime=self.runtime, broker=self.broker, audit=self.audit)
        self.leases.tunnels = self.tunnels
        self.agents.tunnels = self.tunnels
        self.approvals = ApprovalService(broker=self.broker, audit=self.audit)
        self.idempotency = IdempotencyService()
        self.context = ContextService(broker=self.broker)
        self.federation = PeerDirectory(self.paths.root / "peers.json")
        self.runtime.add_state_listener(self._on_connection_state)
        self.analytics = AnalyticsService()
        self.connections = ConnectionService(
            runtime=self.runtime,
            profiles=self.profiles,
            broker=self.broker,
            audit=self.audit,
            known_hosts_path=self.paths.known_hosts,
        )
        self.workflow_engine = WorkflowEngine(
            runtime=self.runtime,
            uploads=self.uploads,
            published=self.published,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
        )
        self.workflows = WorkflowService(
            runtime=self.runtime,
            engine=self.workflow_engine,
            published=self.published,
            uploads=self.uploads,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
        )
        self.mcp, self.mcp_app = create_mcp(self)
        self._sweep_task: asyncio.Task | None = None
        self._housekeeping_task: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # Factories
    # ------------------------------------------------------------------
    def _on_connection_state(self, connection) -> None:
        if connection.state == "DISCONNECTED":
            try:
                self.tunnels.stop_for_connection(connection.id)
            except Exception:
                logger.debug("Could not stop tunnels for %s", connection.id, exc_info=True)
        self.broker.publish(
            "connection.state",
            {"connection": connection.public(), "state": connection.state},
        )

    def concurrency_limit(self, agent: Agent) -> int:
        return max(
            1,
            int(
                agent.max_concurrent_calls
                or self.settings.get("agent_concurrency_default", 4)
            ),
        )

    def build_agent_operations(self, agent: Agent) -> AgentOperations:
        return AgentOperations(
            agent=agent,
            published=self.published,
            leases=self.leases,
            commands=self.commands,
            access=self.access,
            uploads=self.uploads,
            runtime=self.runtime,
            audit=self.audit,
            settings=self.settings,
            approvals=self.approvals,
            idempotency=self.idempotency,
            context=self.context,
            tunnels=self.tunnels,
            federation=self.federation,
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        try:
            import anyio

            anyio.to_thread.current_default_thread_limiter().total_tokens = 64
        except Exception:
            pass
        self.broker.bind_loop(asyncio.get_running_loop())
        self.audit.start()
        self._write_runtime()
        await asyncio.to_thread(self.published.reconcile_startup)
        await asyncio.to_thread(self.leases.reconcile_startup)
        await asyncio.to_thread(self.tunnels.reconcile_startup)
        self._sweep_task = asyncio.create_task(self._lease_sweeper(), name="sm-lease-sweeper")
        self._housekeeping_task = asyncio.create_task(self._housekeeping(), name="sm-housekeeping")
        self.audit.emit(
            category="SYSTEM",
            level="INFO",
            action="app.ready",
            message=f"ServerMind {__version__} listening on {self.config.host}:{self.config.port}",
            actor_type="SYSTEM",
            payload={"data_dir": str(self.paths.root), "mcp": self.config.mcp_enabled},
        )

    async def stop(self) -> None:
        for task in (self._sweep_task, self._housekeeping_task):
            if task:
                task.cancel()
        for task in (self._sweep_task, self._housekeeping_task):
            if task:
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        await self.workflow_engine.shutdown()
        self.tunnels.shutdown()
        self.runtime.shutdown()
        self.audit.emit(
            category="SYSTEM",
            level="INFO",
            action="app.stopped",
            message="ServerMind stopped",
            actor_type="SYSTEM",
        )
        self.audit.stop()
        try:
            self.paths.runtime.unlink(missing_ok=True)
        except OSError:
            pass

    def _write_runtime(self) -> None:
        payload = {
            "app": "ServerMind",
            "version": __version__,
            "operator_token": self.operator_token,
            "host": self.config.host,
            "port": self.config.port,
            "url": f"http://{self.config.host}:{self.config.port}",
            "mcp_url": f"http://{self.config.host}:{self.config.port}/mcp",
            "pid": os.getpid(),
            "started_at": datetime.now(UTC).isoformat(),
            "data_dir": str(self.paths.root),
        }
        write_owner_only(self.paths.runtime, json.dumps(payload, indent=2))

    async def _lease_sweeper(self) -> None:
        while True:
            try:
                expired = await asyncio.to_thread(self.leases.sweep_expired)
                if expired:
                    logger.info("Expired %d lease(s)", expired)
                summary = await asyncio.to_thread(self.leases.sweep_scheduling)
                if any(summary.values()):
                    logger.info("Lease scheduling sweep: %s", summary)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Lease sweeper failed")
            await asyncio.sleep(5)

    async def _housekeeping(self) -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                log_days = int(self.settings.get("log_retention_days", 30))
                workflow_days = int(self.settings.get("workflow_retention_days", 30))
                metrics_days = int(self.settings.get("metrics_retention_days", 7))
                artifact_days = int(self.settings.get("artifact_retention_days", 30))
                await asyncio.to_thread(self.audit.purge_older_than, log_days)
                await asyncio.to_thread(_purge_workflow_executions, workflow_days)
                await asyncio.to_thread(_purge_metrics, metrics_days)
                await asyncio.to_thread(_purge_artifacts, self.paths.artifacts, artifact_days)
                await asyncio.to_thread(self.idempotency.purge_expired)
                await asyncio.to_thread(self.approvals.sweep_expired)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Housekeeping failed")

    def health(self) -> dict[str, Any]:
        try:
            with session_scope() as db:
                db.execute(__import__("sqlalchemy").text("SELECT 1"))
            database_ok = True
        except Exception:
            database_ok = False
        return {
            "status": "ok" if database_ok else "degraded",
            "version": __version__,
            "uptime_sec": round(time.time() - self.started_at, 2),
            "database": database_ok,
            "connections": self.runtime.count_by_state(),
            "events_subscribers": self.broker.subscriber_count(),
            "data_dir": str(self.paths.root),
            "mcp_enabled": self.config.mcp_enabled,
        }


def _purge_workflow_executions(days: int) -> int:
    from datetime import timedelta

    from servermind.db.models import WorkflowExecution

    cutoff = datetime.now(UTC) - timedelta(days=days)
    with session_scope() as db:
        count = (
            db.query(WorkflowExecution)
            .filter(
                WorkflowExecution.completed_at.isnot(None),
                WorkflowExecution.completed_at < cutoff,
            )
            .delete(synchronize_session=False)
        )
    return int(count)


def _purge_artifacts(artifacts_dir: Path, days: int) -> int:
    from datetime import timedelta

    from servermind.db.models import UploadArtifact

    cutoff = datetime.now(UTC) - timedelta(days=days)
    with session_scope() as db:
        rows = db.query(UploadArtifact).filter(UploadArtifact.created_at < cutoff).all()
        removed = 0
        for row in rows:
            try:
                (artifacts_dir / row.stored_name).unlink(missing_ok=True)
            except OSError:
                pass
            db.delete(row)
            removed += 1
    return removed


def _purge_metrics(days: int) -> int:
    from datetime import timedelta

    from servermind.db.models import ServerMetric

    cutoff = datetime.now(UTC) - timedelta(days=days)
    with session_scope() as db:
        count = db.query(ServerMetric).filter(ServerMetric.ts < cutoff).delete()
    return int(count)
