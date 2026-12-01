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
from servermind.plugins import PluginRegistry
from servermind.services.access import AccessRequestService
from servermind.services.agents import AgentService
from servermind.services.ai import AIService
from servermind.services.analytics import AnalyticsService
from servermind.services.approvals import ApprovalService
from servermind.services.audit import AuditService, set_audit_service
from servermind.services.collaboration import CollaborationService
from servermind.services.commands import CommandService
from servermind.services.connections import ConnectionService
from servermind.services.context import ContextService
from servermind.services.data import DataService
from servermind.services.deployment import DeploymentService
from servermind.services.ecosystem import EcosystemService
from servermind.services.federation import PeerDirectory
from servermind.services.fleet import FleetService
from servermind.services.github_app import GitHubAppService
from servermind.services.idempotency import IdempotencyService
from servermind.services.integrations import IntegrationService
from servermind.services.leases import LeaseService
from servermind.services.observability import ObservabilityService
from servermind.services.profiles import ProfileService
from servermind.services.published import PublishedService
from servermind.services.reliability import ReliabilityService
from servermind.services.scale import ScaleService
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
        self._health_cache: dict[str, Any] | None = None
        self._health_checked_at = 0.0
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
        self.fleet = FleetService(
            profiles=self.profiles,
            published=self.published,
            runtime=self.runtime,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
            data_root=self.paths.root,
            known_hosts_path=self.paths.known_hosts,
            leases=self.leases,
        )
        self.published.fleet = self.fleet
        self.commands = CommandService(
            runtime=self.runtime,
            leases=self.leases,
            published=self.published,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
            fleet=self.fleet,
        )
        self.fleet.commands = self.commands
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
        self.data = DataService(
            paths=self.paths,
            settings=self.settings,
            box=self.box,
            audit=self.audit,
            broker=self.broker,
            analytics=self.analytics,
        )
        self.data.attach_analytics(self.analytics)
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
            artifacts_dir=self.paths.artifacts / "workflows",
        )
        self.workflows = WorkflowService(
            runtime=self.runtime,
            engine=self.workflow_engine,
            published=self.published,
            uploads=self.uploads,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
            box=self.box,
        )
        self.workflow_engine.pool_resolver = self._workflow_pool_members
        self.github = GitHubAppService(
            settings=self.settings,
            workflows=self.workflows,
            events=self.data.events,
            audit=self.audit,
            broker=self.broker,
        )
        self.integrations = IntegrationService(
            settings=self.settings,
            workflows=self.workflows,
            profiles=self.profiles,
            published=self.published,
            audit=self.audit,
            broker=self.broker,
        )
        self.workflows.external_secret_resolver = self.integrations.resolve_secret
        self.observability = ObservabilityService(
            settings=self.settings,
            broker=self.broker,
            audit=self.audit,
            commands=self.commands,
            published=self.published,
            fleet=self.fleet,
            secret_resolver=self.workflows.resolve_secret,
        )
        self.fleet.alert_dispatcher = self.observability.dispatch_alert
        self.deployments = DeploymentService(
            profiles=self.profiles,
            published=self.published,
            runtime=self.runtime,
            uploads=self.uploads,
            broker=self.broker,
            audit=self.audit,
            settings=self.settings,
            data_root=self.paths.root,
            box=self.box,
            observability=self.observability,
        )
        self.workflow_engine.deployments = self.deployments
        self.ai = AIService(
            settings=self.settings,
            audit=self.audit,
            fleet=self.fleet,
            deployments=self.deployments,
            workflows=self.workflows,
            published=self.published,
            broker=self.broker,
        )
        self.collaboration = CollaborationService(
            audit=self.audit, broker=self.broker, ai=self.ai
        )
        self.scale = ScaleService(
            paths=self.paths,
            settings=self.settings,
            audit=self.audit,
            broker=self.broker,
            workflows=self.workflows,
            deployments=self.deployments,
            backups=self.data.backups,
            runtime=self.runtime,
            leases=self.leases,
        )
        self.scale.budget = self.budget
        self.reliability = ReliabilityService(
            paths=self.paths,
            settings=self.settings,
            audit=self.audit,
            broker=self.broker,
            backups=self.data.backups,
            workflows=self.workflows,
            observability=self.observability,
            scale=self.scale,
            runtime=self.runtime,
        )
        self.commands.reliability = self.reliability
        self.plugins = PluginRegistry(self)
        self.plugins.load()
        self.ecosystem = EcosystemService(
            paths=self.paths,
            settings=self.settings,
            audit=self.audit,
            broker=self.broker,
            profiles=self.profiles,
            published=self.published,
            workflows=self.workflows,
            fleet=self.fleet,
            deployments=self.deployments,
            plugins=self.plugins,
        )
        self.mcp, self.mcp_app = create_mcp(self)
        self._sweep_task: asyncio.Task | None = None
        self._usage_task: asyncio.Task | None = None
        self._housekeeping_task: asyncio.Task | None = None
        self._fleet_task: asyncio.Task | None = None
        self._workflow_task: asyncio.Task | None = None
        self._observability_task: asyncio.Task | None = None
        self._deployment_task: asyncio.Task | None = None
        self._data_task: asyncio.Task | None = None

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

    def _workflow_pool_members(self, name: str) -> list[dict[str, Any]]:
        """Resolve a server pool to per-target loop items for workflows."""
        for pool in self.leases.list_pools():
            if name not in {pool.get("id"), pool.get("name")}:
                continue
            members: list[dict[str, Any]] = []
            for member in pool.get("members", []):
                published_id = member.get("published_server_id")
                if not published_id:
                    continue
                try:
                    server = self.published.get(published_id)
                except Exception:
                    continue
                if server.get("status") not in {"AVAILABLE", "LEASED"}:
                    continue
                members.append(
                    {
                        "published_server_id": published_id,
                        "alias": member.get("alias") or server.get("alias"),
                        "hostname": (server.get("profile") or {}).get("hostname"),
                        "connection_id": server.get("connection_id"),
                    }
                )
            return members
        return []

    def concurrency_limit(self, agent: Agent) -> int:        return max(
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
            fleet=self.fleet,
            workflows=self.workflows,
            observability=self.observability,
            deployments=self.deployments,
            ai=self.ai,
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
        self.observability.start()
        self.scale.start()
        self._write_runtime()
        await asyncio.to_thread(self.published.reconcile_startup)
        await asyncio.to_thread(self.leases.reconcile_startup)
        await asyncio.to_thread(self.tunnels.reconcile_startup)
        await asyncio.to_thread(self.workflows.reconcile_startup)
        await asyncio.to_thread(self.reliability.startup_reconcile)
        await asyncio.to_thread(self.ecosystem.startup_cleanup)
        self.reliability.start()
        await asyncio.to_thread(self.fleet.ensure_defaults)
        await asyncio.to_thread(self.workflows.ensure_defaults)
        await asyncio.to_thread(self.observability.ensure_defaults)
        await asyncio.to_thread(self.deployments.ensure_defaults)
        await asyncio.to_thread(self.data.ensure_defaults)
        self._sweep_task = asyncio.create_task(self._lease_sweeper(), name="sm-lease-sweeper")
        self._housekeeping_task = asyncio.create_task(self._housekeeping(), name="sm-housekeeping")
        self._fleet_task = asyncio.create_task(self._fleet_sweeper(), name="sm-fleet-sweeper")
        self._workflow_task = asyncio.create_task(self._workflow_sweeper(), name="sm-workflow-sweeper")
        self._observability_task = asyncio.create_task(
            self._observability_sweeper(), name="sm-observability-sweeper"
        )
        self._deployment_task = asyncio.create_task(
            self._deployment_sweeper(), name="sm-deployment-sweeper"
        )
        self._data_task = asyncio.create_task(
            self._data_sweeper(), name="sm-data-sweeper"
        )
        self._usage_task = asyncio.create_task(
            self._usage_sweeper(), name="sm-usage-sweeper"
        )
        self.audit.emit(
            category="SYSTEM",
            level="INFO",
            action="app.ready",
            message=f"ServerMind {__version__} listening on {self.config.host}:{self.config.port}",
            actor_type="SYSTEM",
            payload={"data_dir": str(self.paths.root), "mcp": self.config.mcp_enabled},
        )

    async def stop(self) -> None:
        tasks = (
            self._sweep_task,
            self._housekeeping_task,
            self._fleet_task,
            self._workflow_task,
            self._observability_task,
            self._deployment_task,
            self._data_task,
            self._usage_task,
        )
        for task in tasks:
            if task:
                task.cancel()
        for task in tasks:
            if task:
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        await self.workflow_engine.shutdown()
        self.reliability.stop()
        try:
            self.agents.flush_usage()
        except Exception:
            pass
        self.scale.stop()
        self.tunnels.shutdown()
        self.observability.stop()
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

    async def _fleet_sweeper(self) -> None:
        """Sample metrics and detect address drift on operator intervals."""
        last_metrics = 0.0
        last_addresses = 0.0
        while True:
            try:
                now = time.time()
                metrics_interval = int(self.settings.get("fleet_metrics_interval_sec", 300))
                address_interval = int(self.settings.get("fleet_address_check_interval_sec", 3600))
                if self.settings.get("fleet_metrics_enabled", True) and now - last_metrics >= metrics_interval:
                    last_metrics = now
                    summary = await asyncio.to_thread(self.fleet.snapshot_metrics)
                    if summary.get("alerts"):
                        logger.info("Fleet metric alerts fired: %s", summary)
                if address_interval and now - last_addresses >= address_interval:
                    last_addresses = now
                    summary = await asyncio.to_thread(self.fleet.check_all_addresses)
                    if summary.get("changed"):
                        logger.info("Fleet address drift detected: %s", summary)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Fleet sweeper failed")
            await asyncio.sleep(30)

    async def _workflow_sweeper(self) -> None:
        while True:
            try:
                summary = await self.workflows.sweep_triggers()
                if summary.get("fired"):
                    logger.info("Workflow triggers fired: %s", summary)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Workflow trigger sweeper failed")
            await asyncio.sleep(30)

    async def _observability_sweeper(self) -> None:
        """Flush spans and verify the audit chain on a slow cadence."""
        last_check = 0.0
        while True:
            try:
                await asyncio.to_thread(self.observability.flush_spans)
                now = time.monotonic()
                if now - last_check >= 300:
                    last_check = now
                    integrity = await asyncio.to_thread(self.observability.audit_integrity)
                    if not integrity.get("valid"):
                        logger.error(
                            "Audit chain verification failed: %s", integrity.get("broken")
                        )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Observability sweeper failed")
            await asyncio.sleep(60)

    async def _deployment_sweeper(self) -> None:
        """Expire stale deploy locks and fire due deployment calendars."""
        while True:
            try:
                summary = await asyncio.to_thread(self.deployments.sweep)
                if any(summary.values()):
                    logger.info("Deployment sweep: %s", summary)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Deployment sweeper failed")
            await asyncio.sleep(30)

    async def _data_sweeper(self) -> None:
        """Deliver outbox events and run due backups, WAL, and retention."""
        while True:
            await asyncio.sleep(60)
            try:
                summary = await asyncio.to_thread(self.data.sweep)
                if any(summary.values()):
                    logger.info("Data sweep: %s", summary)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Data sweeper failed")

    async def _usage_sweeper(self) -> None:
        while True:
            await asyncio.sleep(5)
            try:
                await asyncio.to_thread(self.agents.flush_usage)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.debug("Agent usage flush failed", exc_info=True)

    async def _housekeeping(self) -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                log_days = int(self.settings.get("log_retention_days", 30))
                workflow_days = int(self.settings.get("workflow_retention_days", 30))
                metrics_days = int(self.settings.get("metrics_retention_days", 7))
                artifact_days = int(self.settings.get("artifact_retention_days", 30))
                await asyncio.to_thread(self.audit.purge_older_than, log_days)
                await asyncio.to_thread(self.observability.prune)
                await asyncio.to_thread(_purge_workflow_executions, workflow_days)
                await asyncio.to_thread(_purge_metrics, metrics_days)
                await asyncio.to_thread(_purge_artifacts, self.paths.artifacts, artifact_days)
                await asyncio.to_thread(self.idempotency.purge_expired)
                await asyncio.to_thread(self.approvals.sweep_expired)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Housekeeping failed")

    def health(self, *, deep: bool = False) -> dict[str, Any]:
        now = time.time()
        cached = self._health_cache
        if (
            not deep
            and cached is not None
            and now - self._health_checked_at < 1.0
        ):
            payload = dict(cached)
            payload["uptime_sec"] = round(now - self.started_at, 2)
            return payload
        try:
            with session_scope() as db:
                db.execute(__import__("sqlalchemy").text("SELECT 1"))
            database_ok = True
        except Exception:
            database_ok = False
        payload = {
            "status": "ok" if database_ok else "degraded",
            "version": __version__,
            "uptime_sec": round(now - self.started_at, 2),
            "database": database_ok,
            "connections": self.runtime.count_by_state(),
            "events_subscribers": self.broker.subscriber_count(),
            "data_dir": str(self.paths.root),
            "mcp_enabled": self.config.mcp_enabled,
        }
        self._health_cache = payload
        self._health_checked_at = now
        return payload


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
