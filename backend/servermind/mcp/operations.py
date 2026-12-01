"""Agent-facing operations shared by the REST API, MCP, and stdio bridge."""

from __future__ import annotations

import asyncio
import json
import re
import socket
import time
from collections.abc import Awaitable, Callable
from pathlib import Path, PurePosixPath
from typing import Any

from servermind.core.errors import (
    ApprovalRequiredError,
    DeploymentAgentNotAllowedError,
    ForbiddenError,
    RemotePathNotAllowedError,
    ValidationError,
)
from servermind.db.models import Agent
from servermind.mcp.catalog import (
    TOOL_SPECS,
    public_error_catalogue,
    public_tool_catalog,
)
from servermind.mcp.policy import AgentPolicy, PolicyDecision
from servermind.mcp.responses import (
    apply_output_budget,
    attach,
    base_meta,
    paginate,
    truncate_text,
)
from servermind.mcp.risk import analyze_command
from servermind.services.access import AccessRequestService
from servermind.services.approvals import ApprovalService
from servermind.services.audit import AuditService
from servermind.services.commands import CommandService
from servermind.services.context import ContextService
from servermind.services.federation import PeerDirectory, call_peer_tool
from servermind.services.idempotency import IdempotencyService
from servermind.services.leases import LeaseService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.services.tunnels import TunnelService
from servermind.services.uploads import UploadService
from servermind.ssh.runtime import SSHRuntime

ProgressCallback = Callable[[float, float | None, str | None], Awaitable[None]]

BATCH_ALLOWED = {
    "execute_command",
    "execute_script",
    "get_server_stats",
    "send_terminal_input",
    "file_list",
    "file_stat",
    "file_read",
    "file_search",
    "upload_file",
    "service_action",
}

SERVICE_ACTIONS_READ = {"status", "is-active", "show"}
SERVICE_ACTIONS_WRITE = {"start", "stop", "restart", "reload", "enable", "disable"}


class AgentOperations:
    def __init__(
        self,
        *,
        agent: Agent,
        published: PublishedService,
        leases: LeaseService,
        commands: CommandService,
        access: AccessRequestService,
        uploads: UploadService,
        runtime: SSHRuntime,
        audit: AuditService,
        settings: SettingsService,
        approvals: ApprovalService,
        idempotency: IdempotencyService,
        context: ContextService,
        tunnels: TunnelService,
        federation: PeerDirectory,
        fleet: Any | None = None,
        workflows: Any | None = None,
        observability: Any | None = None,
        deployments: Any | None = None,
        ai: Any | None = None,
    ) -> None:
        self.agent = agent
        self.published = published
        self.leases = leases
        self.commands = commands
        self.access = access
        self.uploads = uploads
        self.runtime = runtime
        self.audit = audit
        self.settings = settings
        self.approvals = approvals
        self.idempotency = idempotency
        self.context = context
        self.tunnels = tunnels
        self.federation = federation
        self.fleet = fleet
        self.workflows = workflows
        self.observability = observability
        self.deployments = deployments
        self.ai = ai
        self.policy = AgentPolicy(agent, settings)

    # ------------------------------------------------------------------
    # Guards and response helpers
    # ------------------------------------------------------------------
    def _scope(self, scope: str) -> None:
        self.policy.assert_scope(scope)

    def _tool(self, name: str) -> None:
        self.policy.assert_tool(name)

    def _finish(
        self,
        tool: str,
        data: Any,
        *,
        pagination: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        meta = base_meta(tool, agent=self.agent)
        if pagination is not None:
            meta["pagination"] = pagination
        payload = attach(data, meta, extra=extra)
        return apply_output_budget(payload, self.policy.max_output_bytes)

    def _lease(
        self, lease_id: str, *, extend: bool = True, capability: str | None = None
    ) -> dict[str, Any]:
        return self.leases.require(
            self.agent, lease_id, extend=extend, capability=capability
        )

    def _schedule(self, lease: dict[str, Any]) -> dict[str, Any]:
        return self.leases.assert_schedule(lease)

    def _write_gate(
        self,
        lease: dict[str, Any],
        tool: str,
        *,
        approval_id: str | None = None,
        expected: dict[str, Any] | None = None,
    ) -> None:
        if self.fleet is None:
            return
        self.fleet.assert_published_writable(
            lease["published_server_id"], break_glass=bool(lease.get("is_break_glass"))
        )
        guard = self.fleet.environment_guard_for_published(
            lease["published_server_id"], tool
        )
        if guard.get("require_approval") and not self.policy.can_auto_approve:
            if approval_id:
                self.approvals.consume(
                    self.agent, approval_id, action=tool, expected=expected or {}
                )
            else:
                raise ApprovalRequiredError(
                    f"{guard['environment']} changes require operator approval",
                    details={
                        "tool": tool,
                        "environment": guard["environment"],
                        "remediation": (
                            "Call request_approval for this action, then retry with the approved "
                            "approval_id."
                        ),
                    },
                )

    @staticmethod
    def _safe_remote(path: str) -> str:
        if not path or not str(path).strip():
            raise ValidationError("A remote path is required")
        parts = PurePosixPath(str(path).replace("\\", "/")).parts
        if ".." in parts:
            raise RemotePathNotAllowedError(
                "Remote paths may not contain '..'",
                details={"path": path},
            )
        return str(path)

    def _connection(self, lease: dict[str, Any]):
        return self.runtime.require(lease["connection_id"])

    async def _idempotent(
        self,
        tool: str,
        key: str | None,
        payload: dict[str, Any],
        action: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        cached = await asyncio.to_thread(
            self.idempotency.begin,
            agent_id=self.agent.id,
            tool=tool,
            key=key,
            payload=payload,
        )
        if cached is not None:
            return cached
        result = await action()
        if key:
            await asyncio.to_thread(
                self.idempotency.finish,
                agent_id=self.agent.id,
                tool=tool,
                key=key,
                payload=payload,
                response=result,
                ttl_seconds=int(self.settings.get("mcp_idempotency_ttl_sec", 86400)),
            )
        return result

    async def _emit(
        self, progress: ProgressCallback | None, value: float, total: float | None, message: str
    ) -> None:
        if progress is None:
            return
        try:
            await progress(value, total, message)
        except Exception:
            pass

    async def _with_heartbeat(
        self,
        func: Callable[[], Any],
        *,
        progress: ProgressCallback | None,
        label: str,
    ) -> Any:
        if progress is None:
            return await asyncio.to_thread(func)
        started = time.monotonic()
        task = asyncio.create_task(asyncio.to_thread(func))
        try:
            while True:
                done, _ = await asyncio.wait({task}, timeout=2.0)
                if task in done:
                    break
                elapsed = time.monotonic() - started
                await self._emit(progress, round(elapsed, 1), None, f"{label} running")
            result = task.result()
            await self._emit(progress, 1, 1, f"{label} complete")
            return result
        except Exception:
            task.cancel()
            raise

    def _require_approval(
        self,
        tool: str,
        decision: PolicyDecision,
        approval_id: str | None,
        *,
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if not decision.requires_approval or self.policy.can_auto_approve:
            return None
        if not approval_id:
            risk = decision.risk
            raise ApprovalRequiredError(
                "This action requires operator approval",
                details={
                    "tool": tool,
                    "risk_level": risk.level if risk else "medium",
                    "risk_score": risk.score if risk else 0,
                    "reasons": decision.reasons,
                    "remediation": (
                        "Call request_approval with this action, then retry with the approved "
                        "approval_id, or ask the operator to enable automatic approval."
                    ),
                },
            )
        return self.approvals.consume(
            self.agent, approval_id, action=tool, expected=expected
        )

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    async def list_servers(
        self, *, page: int | None = None, page_size: int | None = None
    ) -> dict[str, Any]:
        self._tool("list_servers")
        self._scope("servers:read")
        published = await asyncio.to_thread(self.published.list)
        snapshots = await asyncio.to_thread(self.leases.scheduling_snapshot, self.agent.id)
        pools = await asyncio.to_thread(self.leases.list_pools)
        servers = []
        for server in published:
            active = server.get("active_lease")
            shared = server.get("shared_leases") or []
            my_shared = next(
                (item for item in shared if item.get("agent_id") == self.agent.id), None
            )
            mine = bool(active and active.get("agent_id") == self.agent.id) or bool(
                my_shared
            )
            scheduling = snapshots.get(server["id"], {})
            servers.append(
                {
                    "server_ref": server["alias"],
                    "published_server_id": server["id"],
                    "display_name": server["alias"],
                    "profile_name": server["profile"]["display_name"],
                    "hostname": server["profile"]["hostname"],
                    "username": server["profile"]["username"],
                    "server_class": server["profile"].get("server_class"),
                    "tags": server["profile"].get("tags") or [],
                    "status": server["status"],
                    "available": server["status"] == "AVAILABLE",
                    "leased": server["status"] == "LEASED",
                    "leased_by_me": mine,
                    "my_lease_id": (
                        active["id"]
                        if active and active.get("agent_id") == self.agent.id
                        else my_shared["id"] if my_shared else None
                    ),
                    "lease_mode": (
                        active.get("mode")
                        if active and active.get("agent_id") == self.agent.id
                        else "SHARED_READ" if my_shared else None
                    ),
                    "lease_expires_at": (
                        active["expires_at"]
                        if active and active.get("agent_id") == self.agent.id
                        else my_shared["expires_at"] if my_shared else None
                    ),
                    "queue_length": scheduling.get("queue_length", server.get("queue_length", 0)),
                    "my_queue_position": scheduling.get("my_position"),
                    "estimated_wait_sec": scheduling.get("my_estimated_wait_sec")
                    or scheduling.get("estimated_wait_sec"),
                    "shared_reader_count": scheduling.get("shared_reader_count", 0),
                    "next_reservation": scheduling.get("next_reservation"),
                    "last_error": server.get("last_error"),
                }
            )
        published_profile_ids = {server["profile_id"] for server in published}
        profiles = await asyncio.to_thread(self.published.profiles.list)
        unexposed = [
            {
                "profile_id": profile["id"],
                "display_name": profile["display_name"],
                "hostname": profile["hostname"],
                "username": profile["username"],
                "server_class": profile.get("server_class"),
                "status": "NOT_PUBLISHED",
                "request_access": True,
            }
            for profile in profiles
            if profile["id"] not in published_profile_ids
        ]
        window, paging = paginate(servers, page=page, page_size=page_size)
        return self._finish(
            "list_servers",
            {
                "published_servers": window,
                "unpublished_profiles": unexposed,
                "pools": pools,
                "hint": (
                    "Claim an available server with claim_server, join_lease_queue when busy, "
                    "or request access for an unpublished profile."
                ),
            },
            pagination=paging,
        )

    async def request_access(
        self,
        *,
        profile_id: str,
        reason: str,
        requested_ttl_seconds: int = 900,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("request_server_access")
        self._scope("access:request")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.access.request,
                self.agent,
                profile_id=profile_id,
                reason=reason,
                requested_ttl=requested_ttl_seconds,
            )
            return self._finish(
                "request_server_access",
                {
                    **data,
                    "message": "The operator must approve this request. Poll list_access_requests.",
                },
            )

        return await self._idempotent(
            "request_server_access",
            idempotency_key,
            {
                "profile_id": profile_id,
                "reason": reason,
                "requested_ttl_seconds": requested_ttl_seconds,
            },
            action,
        )

    async def list_access_requests(self) -> dict[str, Any]:
        self._tool("list_access_requests")
        self._scope("access:request")
        rows = await asyncio.to_thread(self.access.list, agent_id=self.agent.id)
        return self._finish("list_access_requests", {"requests": rows})

    # ------------------------------------------------------------------
    # Leases
    # ------------------------------------------------------------------
    async def claim_server(
        self,
        *,
        server: str,
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        priority: int | None = None,
        preemptible: bool = True,
        intent: dict[str, Any] | None = None,
        break_glass: bool = False,
        justification: str | None = None,
        wait: bool = False,
        wait_seconds: int | None = None,
        preempt: bool = True,
        affinity_tags: list[str] | None = None,
        anti_affinity_tags: list[str] | None = None,
        pool: str | None = None,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("claim_server")
        if mode.upper() == "SHARED_READ":
            self.policy.assert_scope_any("leases:observe", "leases:claim")
        else:
            self._scope("leases:claim")
        if break_glass:
            self._scope("leases:break_glass")
            if self.settings.get("lease_break_glass_requires_approval", False):
                if not approval_id:
                    raise ApprovalRequiredError(
                        "Break-glass leases require operator approval on this gateway",
                        details={
                            "remediation": (
                                "Call request_approval with action lease.break_glass, "
                                "then retry claim_server with approval_id."
                            )
                        },
                    )
                await asyncio.to_thread(
                    self.approvals.consume,
                    self.agent,
                    approval_id,
                    action="lease.break_glass",
                    expected={"server": server},
                )

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.claim,
                self.agent,
                server=server,
                ttl_seconds=ttl_seconds,
                mode=mode,
                capabilities=capabilities,
                priority=priority,
                preemptible=preemptible,
                intent=intent,
                break_glass=break_glass,
                justification=justification,
                wait=wait,
                wait_seconds=wait_seconds,
                preempt=preempt,
                affinity_tags=affinity_tags,
                anti_affinity_tags=anti_affinity_tags,
                pool=pool,
            )
            message = (
                "Queued. Poll list_my_leases; when a lease appears you have been granted. "
                "Use list_lease_queue to see your position."
                if data.get("queued")
                else "Lease active. Use the returned lease_id for commands, files, and stats."
            )
            return self._finish("claim_server", {**data, "message": message})

        return await self._idempotent(
            "claim_server",
            idempotency_key,
            {
                "server": server,
                "ttl_seconds": ttl_seconds,
                "mode": mode,
                "capabilities": capabilities,
                "priority": priority,
                "preemptible": preemptible,
                "intent": intent,
                "break_glass": break_glass,
                "wait": wait,
                "pool": pool,
            },
            action,
        )

    async def heartbeat_lease(
        self, *, lease_id: str, ttl_seconds: int | None = None
    ) -> dict[str, Any]:
        self._tool("heartbeat_lease")
        self.policy.assert_scope_any("leases:claim", "leases:observe")
        data = await asyncio.to_thread(
            self.leases.heartbeat, self.agent, lease_id, ttl_seconds
        )
        return self._finish("heartbeat_lease", data)

    async def renew_lease(
        self,
        *,
        lease_id: str,
        ttl_seconds: int | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("renew_lease")
        self._scope("leases:claim")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(self.leases.renew, self.agent, lease_id, ttl_seconds)
            return self._finish("renew_lease", data)

        return await self._idempotent(
            "renew_lease",
            idempotency_key,
            {"lease_id": lease_id, "ttl_seconds": ttl_seconds},
            action,
        )

    async def release_lease(
        self, *, lease_id: str, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        self._tool("release_lease")
        self.policy.assert_scope_any("leases:release", "leases:claim", "leases:observe")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(self.leases.release, self.agent, lease_id)
            return self._finish("release_lease", data, extra={"tunnels_closed": True})

        return await self._idempotent(
            "release_lease", idempotency_key, {"lease_id": lease_id}, action
        )

    async def get_lease_status(self, *, lease_id: str) -> dict[str, Any]:
        self._tool("get_lease_status")
        self.policy.assert_scope_any("leases:claim", "leases:observe")
        data = await asyncio.to_thread(self.leases.require, self.agent, lease_id, extend=False)
        return self._finish("get_lease_status", data)

    async def list_my_leases(
        self, *, page: int | None = None, page_size: int | None = None
    ) -> dict[str, Any]:
        self._tool("list_my_leases")
        self.policy.assert_scope_any("leases:claim", "leases:observe")
        rows = await asyncio.to_thread(self.leases.list, agent_id=self.agent.id)
        window, paging = paginate(rows, page=page, page_size=page_size)
        return self._finish("list_my_leases", {"leases": window}, pagination=paging)

    async def join_lease_queue(
        self,
        *,
        server: str,
        priority: int | None = None,
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        intent: dict[str, Any] | None = None,
        preemptible: bool = True,
        break_glass: bool = False,
        justification: str | None = None,
        wait_seconds: int | None = None,
        pool: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("join_lease_queue")
        self._scope("leases:queue")
        if mode.upper() == "SHARED_READ":
            self.policy.assert_scope_any("leases:observe", "leases:claim")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.join_queue,
                self.agent,
                server=server,
                priority=priority,
                ttl_seconds=ttl_seconds,
                mode=mode,
                capabilities=capabilities,
                intent=intent,
                preemptible=preemptible,
                break_glass=break_glass,
                justification=justification,
                wait_seconds=wait_seconds,
                pool=pool,
            )
            return self._finish(
                "join_lease_queue",
                {
                    **data,
                    "message": "Waiting in the fair-share queue. Poll list_lease_queue.",
                },
            )

        return await self._idempotent(
            "join_lease_queue",
            idempotency_key,
            {"server": server, "priority": priority, "mode": mode, "pool": pool},
            action,
        )

    async def list_lease_queue(
        self, *, page: int | None = None, page_size: int | None = None
    ) -> dict[str, Any]:
        self._tool("list_lease_queue")
        self._scope("leases:queue")
        rows = await asyncio.to_thread(self.leases.list_queue, agent_id=self.agent.id)
        window, paging = paginate(rows, page=page, page_size=page_size)
        return self._finish("list_lease_queue", {"entries": window}, pagination=paging)

    async def cancel_queue_entry(
        self, *, queue_id: str, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        self._tool("cancel_queue_entry")
        self._scope("leases:queue")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.cancel_queue_entry, self.agent, queue_id
            )
            return self._finish("cancel_queue_entry", data)

        return await self._idempotent(
            "cancel_queue_entry", idempotency_key, {"queue_id": queue_id}, action
        )

    async def claim_lease_bundle(
        self,
        *,
        servers: list[str],
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        priority: int | None = None,
        intent: dict[str, Any] | None = None,
        label: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("claim_lease_bundle")
        self._scope("leases:claim")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.claim_bundle,
                self.agent,
                servers=servers,
                ttl_seconds=ttl_seconds,
                mode=mode,
                capabilities=capabilities,
                priority=priority,
                intent=intent,
                label=label,
            )
            return self._finish(
                "claim_lease_bundle",
                {**data, "message": "The whole bundle is active."},
            )

        return await self._idempotent(
            "claim_lease_bundle",
            idempotency_key,
            {"servers": servers, "ttl_seconds": ttl_seconds, "mode": mode},
            action,
        )

    async def release_lease_bundle(
        self, *, bundle_id: str, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        self._tool("release_lease_bundle")
        self._scope("leases:release")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.release_bundle, self.agent, bundle_id
            )
            return self._finish("release_lease_bundle", data)

        return await self._idempotent(
            "release_lease_bundle", idempotency_key, {"bundle_id": bundle_id}, action
        )

    async def reserve_server(
        self,
        *,
        server: str,
        starts_at: str,
        ends_at: str,
        priority: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        intent: dict[str, Any] | None = None,
        justification: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("reserve_server")
        self._scope("leases:reserve")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.reserve,
                self.agent,
                server=server,
                starts_at=starts_at,
                ends_at=ends_at,
                priority=priority,
                mode=mode,
                capabilities=capabilities,
                intent=intent,
                justification=justification,
            )
            return self._finish("reserve_server", data)

        return await self._idempotent(
            "reserve_server",
            idempotency_key,
            {"server": server, "starts_at": starts_at, "ends_at": ends_at},
            action,
        )

    async def list_reservations(self) -> dict[str, Any]:
        self._tool("list_reservations")
        self._scope("leases:reserve")
        rows = await asyncio.to_thread(self.leases.list_reservations, agent_id=self.agent.id)
        return self._finish("list_reservations", {"reservations": rows})

    async def cancel_reservation(
        self, *, reservation_id: str, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        self._tool("cancel_reservation")
        self._scope("leases:reserve")

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.leases.cancel_reservation, self.agent, reservation_id
            )
            return self._finish("cancel_reservation", data)

        return await self._idempotent(
            "cancel_reservation",
            idempotency_key,
            {"reservation_id": reservation_id},
            action,
        )

    async def request_lease_handoff(
        self,
        *,
        lease_id: str,
        to_agent: str,
        reason: str,
    ) -> dict[str, Any]:
        self._tool("request_lease_handoff")
        self._scope("leases:handoff")
        lease = await asyncio.to_thread(self._lease, lease_id, extend=False)
        if not reason.strip():
            raise ValidationError("A handoff reason is required")
        approval = await asyncio.to_thread(
            self.approvals.request,
            self.agent,
            action="lease.handoff",
            summary=(
                f"Hand off '{lease.get('server_alias')}' to '{to_agent}': {reason.strip()[:200]}"
            ),
            payload={
                "lease_id": lease_id,
                "to_agent": to_agent,
                "reason": reason.strip()[:2000],
            },
            risk_level="medium",
            risk_score=40,
            ttl_seconds=int(self.settings.get("approval_ttl_sec", 900)),
        )
        return self._finish(
            "request_lease_handoff",
            {
                "approval_id": approval["id"],
                "status": approval["status"],
                "message": "Ask the operator to approve, then call complete_lease_handoff.",
            },
        )

    async def complete_lease_handoff(
        self, *, approval_id: str, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        self._tool("complete_lease_handoff")
        self._scope("leases:handoff")

        async def action() -> dict[str, Any]:
            approval = await asyncio.to_thread(
                self.approvals.consume,
                self.agent,
                approval_id,
                action="lease.handoff",
            )
            payload = approval.get("payload") or {}
            data = await asyncio.to_thread(
                self.leases.transfer,
                payload["lease_id"],
                to_agent=payload["to_agent"],
                actor_name=f"agent:{self.agent.name}",
                reason="handoff",
                note=payload.get("reason"),
            )
            return self._finish(
                "complete_lease_handoff",
                {**data, "approval_id": approval_id},
            )

        return await self._idempotent(
            "complete_lease_handoff", idempotency_key, {"approval_id": approval_id}, action
        )

    async def get_lease_analytics(self, *, days: int | None = None) -> dict[str, Any]:
        self._tool("get_lease_analytics")
        self._scope("leases:analytics")
        data = await asyncio.to_thread(self.leases.analytics, days=days)
        return self._finish("get_lease_analytics", data)

    async def list_server_pools(self) -> dict[str, Any]:
        self._tool("list_server_pools")
        self._scope("servers:read")
        pools = await asyncio.to_thread(self.leases.list_pools)
        return self._finish("list_server_pools", {"pools": pools})

    async def get_fleet_health(self, *, environment: str | None = None) -> dict[str, Any]:
        self._tool("get_fleet_health")
        self._scope("servers:read")
        if self.fleet is None:
            return self._finish("get_fleet_health", {"servers": [], "counts": {}})
        data = await asyncio.to_thread(self.fleet.fleet_health, environment=environment)
        return self._finish("get_fleet_health", data)

    async def list_server_groups(self) -> dict[str, Any]:
        self._tool("list_server_groups")
        self._scope("servers:read")
        if self.fleet is None:
            return self._finish("list_server_groups", {"groups": []})
        data = await asyncio.to_thread(self.fleet.list_groups)
        return self._finish("list_server_groups", {"groups": data})

    async def get_server_runbooks(self, *, server: str) -> dict[str, Any]:
        self._tool("get_server_runbooks")
        self._scope("servers:read")
        if self.fleet is None:
            raise ValidationError("Fleet management is not available")
        published = await asyncio.to_thread(self.published.get, server)
        runbooks = await asyncio.to_thread(self.fleet.list_runbooks, published["profile_id"])
        return self._finish(
            "get_server_runbooks",
            {"server": published["alias"], "runbooks": runbooks},
        )

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    async def execute_command(
        self,
        *,
        lease_id: str,
        command: str,
        timeout_sec: int | None = None,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        return await self._execute(
            "execute_command",
            lease_id=lease_id,
            text=command,
            timeout_sec=timeout_sec,
            script=False,
            dry_run=dry_run,
            approval_id=approval_id,
            idempotency_key=idempotency_key,
            progress=progress,
        )

    async def execute_script(
        self,
        *,
        lease_id: str,
        script: str,
        timeout_sec: int | None = None,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        return await self._execute(
            "execute_script",
            lease_id=lease_id,
            text=script,
            timeout_sec=timeout_sec,
            script=True,
            dry_run=dry_run,
            approval_id=approval_id,
            idempotency_key=idempotency_key,
            progress=progress,
        )

    async def _execute(
        self,
        tool: str,
        *,
        lease_id: str,
        text: str,
        timeout_sec: int | None,
        script: bool,
        dry_run: bool,
        approval_id: str | None,
        idempotency_key: str | None,
        progress: ProgressCallback | None,
    ) -> dict[str, Any]:
        self._tool(tool)
        self._scope("commands:execute")
        if not text or not text.strip():
            raise ValidationError("command is required")
        decision = self.policy.check_arguments(tool, {"command": text, "script": text})
        lease = self._lease(lease_id, extend=not dry_run, capability="commands")
        if dry_run:
            risk = decision.risk
            return self._finish(
                tool,
                {
                    "dry_run": True,
                    "would_execute": True,
                    "lease_id": lease_id,
                    "server_alias": lease["server_alias"],
                    "mode": "SCRIPT" if script else "EXEC",
                    "command": text,
                    "risk": risk.to_dict() if risk else None,
                    "requires_approval": bool(
                        decision.requires_approval and not self.policy.can_auto_approve
                    ),
                    "timeout_sec": timeout_sec,
                },
            )
        if decision.risk is None or not decision.risk.read_only:
            self._schedule(lease)
        environment_guard: dict[str, Any] = {}
        if self.fleet is not None:
            self.fleet.assert_published_writable(
                lease["published_server_id"], break_glass=bool(lease.get("is_break_glass"))
            )
            environment_guard = self.fleet.environment_guard_for_published(
                lease["published_server_id"], tool
            )
        expected = {"script": text} if script else {"command": text}
        risk_requires = bool(decision.requires_approval and not self.policy.can_auto_approve)
        self._require_approval(tool, decision, approval_id, expected=expected)
        if (
            environment_guard.get("require_approval")
            and not risk_requires
            and not self.policy.can_auto_approve
        ):
            if not approval_id:
                raise ApprovalRequiredError(
                    f"{environment_guard['environment']} changes require operator approval",
                    details={
                        "tool": tool,
                        "environment": environment_guard["environment"],
                        "remediation": (
                            "Call request_approval for this action, then retry with the approved "
                            "approval_id."
                        ),
                    },
                )
            self.approvals.consume(
                self.agent, approval_id, action=tool, expected=expected
            )
        command_payload = {
            "lease_id": lease_id,
            "text": text,
            "timeout_sec": timeout_sec,
            "script": script,
        }

        async def action() -> dict[str, Any]:
            result = await self._with_heartbeat(
                lambda: self.commands.execute_agent(
                    agent=self.agent,
                    lease_id=lease_id,
                    command=text,
                    timeout_sec=timeout_sec,
                    script=script,
                ),
                progress=progress,
                label="script" if script else "command",
            )
            data = dict(result)
            stdout, stdout_meta = truncate_text(
                str(data.get("stdout") or ""), max(1024, self.policy.max_output_bytes // 2)
            )
            stderr, stderr_meta = truncate_text(
                str(data.get("stderr") or ""), max(1024, self.policy.max_output_bytes // 4)
            )
            data["stdout"] = stdout
            data["stderr"] = stderr
            data["truncated"] = bool(data.get("truncated")) or stdout_meta["truncated"] or stderr_meta["truncated"]
            if decision.risk is not None:
                data["risk"] = decision.risk.to_dict()
            payload = self._finish(tool, data)
            previous = (payload.get("_meta") or {}).get("truncation") or {}
            payload["_meta"]["truncation"] = {
                "truncated": stdout_meta["truncated"] or stderr_meta["truncated"],
                "stdout": stdout_meta,
                "stderr": stderr_meta,
                **({"budget": previous} if previous.get("truncated") else {}),
            }
            return payload

        return await self._idempotent(tool, idempotency_key, command_payload, action)

    async def explain_command(
        self, *, command: str, approval_threshold: int | None = None
    ) -> dict[str, Any]:
        self._tool("explain_command")
        self._scope("commands:execute")
        risk = analyze_command(
            command,
            approval_threshold=approval_threshold
            if approval_threshold is not None
            else self.policy.approval_threshold,
        )
        return self._finish(
            "explain_command",
            {
                **risk.to_dict(),
                "auto_approve": self.policy.can_auto_approve,
                "approval_mode": self.policy.approval_mode,
            },
        )

    async def batch_execute(
        self,
        *,
        lease_id: str,
        steps: list[dict[str, Any]],
        stop_on_error: bool = True,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        self._tool("batch_execute")
        self._scope("commands:execute")
        if not isinstance(steps, list) or not steps:
            raise ValidationError("steps must be a non-empty list")
        if len(steps) > 25:
            raise ValidationError("A batch may contain at most 25 steps")
        invalid = [
            str(step.get("tool"))
            for step in steps
            if not isinstance(step, dict) or step.get("tool") not in BATCH_ALLOWED
        ]
        if invalid:
            raise ValidationError(
                f"Unsupported batch tools: {', '.join(invalid)}",
                details={"allowed": sorted(BATCH_ALLOWED)},
            )
        decisions: list[PolicyDecision] = []
        for step in steps:
            tool = str(step["tool"])
            if tool in {"execute_command", "execute_script"}:
                text = str(step.get("command") or step.get("script") or "")
                decisions.append(
                    self.policy.check_arguments(
                        tool, {"command": text, "script": text, "steps": steps}
                    )
                )
            elif tool in {
                "upload_file",
                "service_action",
                "start_tunnel",
                "file_list",
                "file_stat",
                "file_read",
                "file_search",
            }:
                decisions.append(self.policy.check_arguments(tool, step))
            else:
                decisions.append(PolicyDecision())
        needs_approval = any(
            decision.requires_approval and not self.policy.can_auto_approve
            for decision in decisions
        )
        lease = self._lease(lease_id, extend=not dry_run)
        capabilities = {
            "execute_command": "commands",
            "execute_script": "commands",
            "send_terminal_input": "terminal",
            "file_list": "files",
            "file_stat": "files",
            "file_read": "files",
            "file_search": "files",
            "upload_file": "files",
            "service_action": "deploy",
            "start_tunnel": "deploy",
            "get_server_stats": "observe",
        }
        for step in steps:
            capability = capabilities.get(str(step["tool"]))
            if capability:
                self.leases.assert_capability(lease, capability)
        if any(
            step["tool"] in {"upload_file", "start_tunnel"}
            or (
                step["tool"] == "service_action"
                and str(step.get("action") or "status")
                not in {"status", "is-active", "show"}
            )
            or (
                step["tool"] in {"execute_command", "execute_script"}
                and decisions[index].risk is not None
                and not decisions[index].risk.read_only
            )
            for index, step in enumerate(steps)
        ):
            self._schedule(lease)
        if dry_run:
            return self._finish(
                "batch_execute",
                {
                    "dry_run": True,
                    "lease_id": lease_id,
                    "server_alias": lease["server_alias"],
                    "requires_approval": needs_approval,
                    "steps": [
                        {
                            "index": index,
                            "tool": step["tool"],
                            "risk": decisions[index].risk.to_dict()
                            if decisions[index].risk
                            else None,
                            "arguments": {
                                key: value
                                for key, value in step.items()
                                if key not in {"tool", "idempotency_key", "approval_id"}
                            },
                        }
                        for index, step in enumerate(steps)
                    ],
                },
            )
        if needs_approval:
            if not approval_id:
                raise ApprovalRequiredError(
                    "This batch contains actions that require operator approval",
                    details={
                        "remediation": "Call request_approval, then retry the batch with approval_id.",
                        "steps": [
                            index
                            for index, decision in enumerate(decisions)
                            if decision.requires_approval
                        ],
                    },
                )
            self.approvals.consume(self.agent, approval_id, action="batch_execute")

        async def action() -> dict[str, Any]:
            results: list[dict[str, Any]] = []
            stopped_at: int | None = None
            for index, step in enumerate(steps):
                tool = str(step["tool"])
                try:
                    result = await self._batch_step(tool, step, lease)
                    results.append(
                        {"index": index, "tool": tool, "status": "ok", "result": result}
                    )
                except Exception as exc:
                    results.append(
                        {
                            "index": index,
                            "tool": tool,
                            "status": "error",
                            "error": getattr(exc, "code", "ERROR"),
                            "message": str(exc),
                        }
                    )
                    if stop_on_error:
                        stopped_at = index
                        break
                await self._emit(
                    progress,
                    index + 1,
                    len(steps),
                    f"batch step {index + 1}/{len(steps)} ({tool})",
                )
            return self._finish(
                "batch_execute",
                {
                    "lease_id": lease_id,
                    "server_alias": lease["server_alias"],
                    "steps": results,
                    "stopped_at": stopped_at,
                },
            )

        return await self._idempotent(
            "batch_execute",
            idempotency_key,
            {
                "lease_id": lease_id,
                "steps": steps,
                "stop_on_error": stop_on_error,
            },
            action,
        )

    async def _batch_step(
        self, tool: str, step: dict[str, Any], lease: dict[str, Any]
    ) -> dict[str, Any]:
        lease_id = lease["id"]
        if tool in {"execute_command", "execute_script"}:
            text = str(step.get("command") or step.get("script") or "")
            result = await asyncio.to_thread(
                self.commands.execute_agent,
                agent=self.agent,
                lease_id=lease_id,
                command=text,
                timeout_sec=step.get("timeout_sec"),
                script=tool == "execute_script",
            )
            return {
                "status": result.get("status"),
                "exit_code": result.get("exit_code"),
                "stdout": str(result.get("stdout") or "")[:20_000],
                "stderr": str(result.get("stderr") or "")[:10_000],
            }
        if tool == "get_server_stats":
            return await asyncio.to_thread(
                self.commands.stats_for_agent, agent=self.agent, lease_id=lease_id
            )
        if tool == "send_terminal_input":
            connection = self._connection(lease)
            output, status = await asyncio.to_thread(
                connection.terminal_send,
                str(step.get("input") or ""),
                int(step.get("timeout_sec") or 60),
            )
            return {"status": status, "output": output[:20_000]}
        if tool == "file_list":
            connection = self._connection(lease)
            return await asyncio.to_thread(
                connection.sftp_list,
                self._safe_remote(str(step.get("path") or ".")),
                limit=int(step.get("limit") or 200),
            )
        if tool == "file_stat":
            connection = self._connection(lease)
            return await asyncio.to_thread(
                connection.sftp_stat, self._safe_remote(str(step.get("path") or "."))
            )
        if tool == "file_read":
            connection = self._connection(lease)
            limit = int(
                step.get("max_bytes")
                or self.settings.get("file_read_max_bytes", 262144)
            )
            limit = max(
                1, min(limit, int(self.settings.get("file_read_max_bytes", 262144)))
            )
            return await asyncio.to_thread(
                connection.sftp_read,
                self._safe_remote(str(step.get("path") or "")),
                max_bytes=limit,
            )
        if tool == "file_search":
            connection = self._connection(lease)
            return await asyncio.to_thread(
                connection.sftp_search,
                self._safe_remote(str(step.get("root") or ".")),
                pattern=str(step.get("pattern") or "*"),
                content_pattern=step.get("content_pattern"),
                max_results=int(step.get("max_results") or 100),
            )
        if tool == "upload_file":
            return await asyncio.to_thread(
                self.uploads.upload_agent,
                agent=self.agent,
                lease_id=lease_id,
                local_path=str(step.get("local_path") or ""),
                remote_path=str(step.get("remote_path") or ""),
            )
        if tool == "service_action":
            return await self._service_action(
                lease=lease,
                unit=str(step.get("unit") or ""),
                action=str(step.get("action") or "status"),
                dry_run=False,
                timeout_sec=step.get("timeout_sec"),
            )
        raise ValidationError(f"Unsupported batch tool: {tool}")

    # ------------------------------------------------------------------
    # Files
    # ------------------------------------------------------------------
    async def file_list(
        self, *, lease_id: str, path: str = ".", limit: int = 200
    ) -> dict[str, Any]:
        self._tool("file_list")
        self._scope("files:read")
        self.policy.check_arguments("file_list", {"path": path})
        path = self._safe_remote(path)
        lease = self._lease(lease_id, extend=False, capability="files")
        connection = self._connection(lease)
        data = await asyncio.to_thread(connection.sftp_list, path, limit=limit)
        return self._finish("file_list", data, pagination={
            "total": data.get("total", data.get("count", 0)),
            "page": 1,
            "page_size": limit,
            "has_more": data.get("total", 0) > data.get("count", 0),
            "next_page": 2 if data.get("total", 0) > data.get("count", 0) else None,
            "next_cursor": None,
        })

    async def file_stat(self, *, lease_id: str, path: str) -> dict[str, Any]:
        self._tool("file_stat")
        self._scope("files:read")
        self.policy.check_arguments("file_stat", {"path": path})
        path = self._safe_remote(path)
        lease = self._lease(lease_id, extend=False, capability="files")
        connection = self._connection(lease)
        data = await asyncio.to_thread(connection.sftp_stat, path)
        return self._finish("file_stat", data)

    async def file_read(
        self, *, lease_id: str, path: str, max_bytes: int | None = None
    ) -> dict[str, Any]:
        self._tool("file_read")
        self._scope("files:read")
        self.policy.check_arguments("file_read", {"path": path})
        path = self._safe_remote(path)
        limit = int(max_bytes or self.settings.get("file_read_max_bytes", 262144))
        limit = max(1, min(limit, int(self.settings.get("file_read_max_bytes", 262144))))
        lease = self._lease(lease_id, extend=False, capability="files")
        connection = self._connection(lease)
        data = await asyncio.to_thread(connection.sftp_read, path, max_bytes=limit)
        payload = self._finish("file_read", data)
        previous = (payload.get("_meta") or {}).get("truncation") or {}
        payload["_meta"]["truncation"] = {
            "truncated": bool(data.get("truncated")) or bool(previous.get("truncated")),
            "original_bytes": data.get("size", 0),
            "returned_bytes": data.get("bytes_read", 0),
            "limit_bytes": limit,
            **({"budget": previous} if previous.get("truncated") else {}),
        }
        return payload

    async def file_search(
        self,
        *,
        lease_id: str,
        root: str = ".",
        pattern: str = "*",
        content_pattern: str | None = None,
        max_results: int = 100,
        max_depth: int = 8,
    ) -> dict[str, Any]:
        self._tool("file_search")
        self._scope("files:read")
        self.policy.check_arguments("file_search", {"root": root})
        root = self._safe_remote(root)
        lease = self._lease(lease_id, extend=False, capability="files")
        connection = self._connection(lease)
        data = await asyncio.to_thread(
            connection.sftp_search,
            root,
            pattern=pattern,
            content_pattern=content_pattern,
            max_results=max_results,
            max_depth=max_depth,
        )
        return self._finish("file_search", data)

    async def upload_file(
        self,
        *,
        lease_id: str,
        local_path: str,
        remote_path: str,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        self._tool("upload_file")
        self._scope("files:upload")
        self.policy.check_arguments(
            "upload_file", {"local_path": local_path, "remote_path": remote_path}
        )
        remote_path = self._safe_remote(remote_path)
        path = Path(local_path).expanduser().resolve()
        if not path.exists() or not path.is_file():
            raise ValidationError(f"Local file not found: {path}")
        if not self.settings.is_upload_path_allowed(path):
            raise ForbiddenError(
                "This local path is outside the allowed upload roots",
                details={"local_path": str(path)},
            )
        lease = self._lease(lease_id, extend=not dry_run, capability="files")
        if dry_run:
            return self._finish(
                "upload_file",
                {
                    "dry_run": True,
                    "lease_id": lease_id,
                    "server_alias": lease["server_alias"],
                    "local_path": str(path),
                    "remote_path": remote_path,
                    "size_bytes": path.stat().st_size,
                    "would_upload": True,
                },
            )
        self._schedule(lease)
        self._write_gate(
            lease,
            "upload_file",
            approval_id=approval_id,
            expected={"local_path": str(path), "remote_path": remote_path},
        )

        loop = asyncio.get_running_loop()

        def callback(sent: int, total: int) -> None:
            if progress is not None:
                asyncio.run_coroutine_threadsafe(
                    self._emit(progress, sent, total, f"uploading {path.name}"), loop
                )

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.uploads.upload_agent,
                agent=self.agent,
                lease_id=lease_id,
                local_path=str(path),
                remote_path=remote_path,
                progress_callback=callback,
            )
            return self._finish(
                "upload_file",
                {**data, "lease_id": lease_id, "server_alias": lease["server_alias"]},
            )

        return await self._idempotent(
            "upload_file",
            idempotency_key,
            {
                "lease_id": lease_id,
                "local_path": str(path),
                "remote_path": remote_path,
            },
            action,
        )

    async def sync_directory(
        self,
        *,
        lease_id: str,
        local_path: str,
        remote_path: str,
        excludes: list[str] | None = None,
        checksum: bool = False,
        delete_extra: bool = False,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
        progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        self._tool("sync_directory")
        self._scope("files:upload")
        self.policy.check_arguments(
            "sync_directory", {"local_path": local_path, "remote_dir": remote_path}
        )
        remote_path = self._safe_remote(remote_path)
        root = Path(local_path).expanduser().resolve()
        if not root.is_dir():
            raise ValidationError(f"Local directory not found: {root}")
        if not self.settings.is_upload_path_allowed(root):
            raise ForbiddenError(
                "This local path is outside the allowed upload roots",
                details={"local_path": str(root)},
            )
        lease = self._lease(lease_id, extend=not dry_run, capability="files")
        if not dry_run:
            self._schedule(lease)
        if delete_extra and not dry_run and not self.policy.can_auto_approve:
            if not approval_id:
                raise ApprovalRequiredError(
                    "Deleting remote files requires operator approval",
                    details={
                        "tool": "sync_directory",
                        "remediation": (
                            "Call request_approval for sync_directory, then retry with approval_id."
                        ),
                    },
                )
            self.approvals.consume(
                self.agent,
                approval_id,
                action="sync_directory",
                expected={"remote_path": remote_path},
            )
        connection = self._connection(lease)
        loop = asyncio.get_running_loop()

        def callback(index: int, total: int, relative: str) -> None:
            if progress is not None:
                asyncio.run_coroutine_threadsafe(
                    self._emit(progress, index, total, f"syncing {relative}"), loop
                )

        async def action() -> dict[str, Any]:
            data = await asyncio.to_thread(
                connection.sync_directory,
                str(root),
                remote_path,
                excludes=excludes,
                use_checksum=checksum,
                delete_extra=delete_extra,
                dry_run=dry_run,
                progress_callback=callback,
            )
            return self._finish(
                "sync_directory",
                {
                    **data,
                    "lease_id": lease_id,
                    "server_alias": lease["server_alias"],
                    "requires_approval": bool(
                        delete_extra and not self.policy.can_auto_approve
                    ),
                },
            )

        return await self._idempotent(
            "sync_directory",
            idempotency_key,
            {
                "lease_id": lease_id,
                "local_path": str(root),
                "remote_path": remote_path,
                "excludes": excludes,
                "checksum": checksum,
                "delete_extra": delete_extra,
                "dry_run": dry_run,
            },
            action,
        )

    # ------------------------------------------------------------------
    # Tunnels
    # ------------------------------------------------------------------
    def _find_free_port(self, preferred: int | None = None) -> int:
        candidates = [preferred] if preferred else []
        candidates.extend(range(47860, 48100))
        for port in candidates:
            if not port:
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind(("127.0.0.1", int(port)))
                    return int(port)
                except OSError:
                    continue
        raise ValidationError("No free local port is available for the tunnel")

    async def start_tunnel(
        self,
        *,
        lease_id: str,
        remote_host: str = "localhost",
        remote_port: int = 80,
        local_port: int | None = None,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("start_tunnel")
        self._scope("tunnels:manage")
        self.policy.check_arguments("start_tunnel", {"remote_port": remote_port})
        lease = self._lease(lease_id, extend=not dry_run, capability="deploy")
        if not dry_run:
            self._schedule(lease)
            self._write_gate(
                lease,
                "start_tunnel",
                approval_id=approval_id,
                expected={"remote_port": remote_port},
            )
        active = await asyncio.to_thread(self.tunnels.active_count, agent_id=self.agent.id)
        limit = int(self.settings.get("agent_max_tunnels_per_agent", 4))
        if active >= limit:
            raise ValidationError(
                f"Tunnel limit reached ({limit})",
                details={"active": active, "limit": limit},
            )
        if dry_run:
            chosen = self._find_free_port(local_port)
            return self._finish(
                "start_tunnel",
                {
                    "dry_run": True,
                    "lease_id": lease_id,
                    "local_port": chosen,
                    "remote_host": remote_host,
                    "remote_port": remote_port,
                    "url": f"http://127.0.0.1:{chosen}/",
                    "auto_stop_on_release": True,
                },
            )

        async def action() -> dict[str, Any]:
            chosen = self._find_free_port(local_port)
            data = await asyncio.to_thread(
                self.tunnels.start,
                connection_id=lease["connection_id"],
                local_port=chosen,
                remote_host=remote_host,
                remote_port=remote_port,
                owner_type="AGENT",
                agent_id=self.agent.id,
                lease_id=lease_id,
                auto_stop=True,
                actor_name=self.agent.name,
            )
            return self._finish("start_tunnel", data)

        return await self._idempotent(
            "start_tunnel",
            idempotency_key,
            {
                "lease_id": lease_id,
                "remote_host": remote_host,
                "remote_port": remote_port,
                "local_port": local_port,
            },
            action,
        )

    async def list_tunnels(self) -> dict[str, Any]:
        self._tool("list_tunnels")
        self._scope("tunnels:manage")
        rows = await asyncio.to_thread(self.tunnels.list, agent_id=self.agent.id)
        return self._finish("list_tunnels", {"tunnels": rows})

    async def stop_tunnel(self, *, tunnel_id: str) -> dict[str, Any]:
        self._tool("stop_tunnel")
        self._scope("tunnels:manage")
        row = await asyncio.to_thread(self.tunnels.get, tunnel_id)
        if row.get("agent_id") != self.agent.id:
            raise ForbiddenError(
                "This tunnel belongs to a different owner",
                details={"tunnel_id": tunnel_id},
            )
        data = await asyncio.to_thread(self.tunnels.stop, tunnel_id)
        return self._finish("stop_tunnel", data)

    # ------------------------------------------------------------------
    # Services
    # ------------------------------------------------------------------
    async def service_action(
        self,
        *,
        lease_id: str,
        unit: str,
        action: str,
        dry_run: bool = False,
        timeout_sec: int | None = None,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("service_action")
        action = (action or "").strip().lower()
        if action not in SERVICE_ACTIONS_READ | SERVICE_ACTIONS_WRITE:
            raise ValidationError(
                f"Unsupported service action: {action}",
                details={"allowed": sorted(SERVICE_ACTIONS_READ | SERVICE_ACTIONS_WRITE)},
            )
        if action in SERVICE_ACTIONS_READ:
            self._scope("services:read")
        else:
            self._scope("services:manage")
        if not re.match(r"^[A-Za-z0-9@_.:-]+$", unit or ""):
            raise ValidationError("unit contains unsupported characters")
        self.policy.check_arguments("service_action", {"unit": unit, "action": action})
        lease = self._lease(
            lease_id,
            extend=not dry_run,
            capability="observe" if action in SERVICE_ACTIONS_READ else "deploy",
        )
        if action not in SERVICE_ACTIONS_READ and not dry_run:
            self._schedule(lease)
            self._write_gate(
                lease,
                "service_action",
                approval_id=approval_id,
                expected={"unit": unit, "action": action},
            )

        async def action_fn() -> dict[str, Any]:
            data = await self._service_action(
                lease=lease, unit=unit, action=action, dry_run=dry_run, timeout_sec=timeout_sec
            )
            return self._finish(
                "service_action",
                {**data, "lease_id": lease_id, "server_alias": lease["server_alias"]},
            )

        return await self._idempotent(
            "service_action",
            idempotency_key,
            {
                "lease_id": lease_id,
                "unit": unit,
                "action": action,
                "dry_run": dry_run,
            },
            action_fn,
        )

    async def _service_action(
        self,
        *,
        lease: dict[str, Any],
        unit: str,
        action: str,
        dry_run: bool,
        timeout_sec: int | None,
    ) -> dict[str, Any]:
        read_only = action in SERVICE_ACTIONS_READ
        use_sudo = bool(self.settings.get("service_use_sudo", True)) and not read_only
        if action == "status":
            command = f"systemctl status --no-pager {unit}"
        elif action == "show":
            command = f"systemctl show --no-pager {unit}"
        else:
            command = f"systemctl {action} {unit}"
        if use_sudo:
            command = f"sudo -n {command}"
        plan = {
            "unit": unit,
            "action": action,
            "allowed": True,
            "read_only": read_only,
            "command": command,
            "dry_run": dry_run,
        }
        if dry_run:
            return {**plan, "result": None}
        result = await asyncio.to_thread(
            self.commands.execute_agent,
            agent=self.agent,
            lease_id=lease["id"],
            command=command,
            timeout_sec=timeout_sec or 60,
            script=False,
        )
        return {
            **plan,
            "result": result,
        }

    # ------------------------------------------------------------------
    # Stats, terminal, logs
    # ------------------------------------------------------------------
    async def get_server_stats(self, *, lease_id: str) -> dict[str, Any]:
        self._tool("get_server_stats")
        self._scope("stats:read")
        self._lease(lease_id, extend=False, capability="observe")
        data = await asyncio.to_thread(
            self.commands.stats_for_agent, agent=self.agent, lease_id=lease_id
        )
        return self._finish("get_server_stats", data)

    async def send_terminal_input(
        self,
        *,
        lease_id: str,
        input: str,
        timeout_sec: int = 60,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("send_terminal_input")
        self._scope("terminal:input")
        lease = self._lease(lease_id, capability="terminal")
        self._schedule(lease)
        self._write_gate(
            lease,
            "send_terminal_input",
            approval_id=approval_id,
            expected={"input": input},
        )

        async def action() -> dict[str, Any]:
            connection = self._connection(lease)
            output, status = await asyncio.to_thread(
                connection.terminal_send, input, timeout_sec
            )
            return self._finish(
                "send_terminal_input",
                {
                    "lease_id": lease_id,
                    "status": status,
                    "output": output,
                    "lease_expires_at": lease["expires_at"],
                },
            )

        return await self._idempotent(
            "send_terminal_input",
            idempotency_key,
            {"lease_id": lease_id, "input": input, "timeout_sec": timeout_sec},
            action,
        )

    async def read_logs(
        self,
        *,
        limit: int = 50,
        page: int | None = None,
        page_size: int | None = None,
    ) -> dict[str, Any]:
        self._tool("read_logs")
        self._scope("logs:read")
        size = int(page_size or limit or 50)
        current = int(page or 1)
        offset = (current - 1) * size
        data = await asyncio.to_thread(
            self.audit.query,
            limit=max(1, min(size, 500)),
            offset=max(0, offset),
            agent_id=self.agent.id,
        )
        total = int(data.get("total", 0))
        has_more = offset + len(data.get("items", [])) < total
        paging = {
            "total": total,
            "page": current,
            "page_size": size,
            "has_more": has_more,
            "next_page": current + 1 if has_more else None,
            "next_cursor": str(current + 1) if has_more else None,
        }
        return self._finish("read_logs", data, pagination=paging)

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------
    async def request_approval(
        self,
        *,
        action: str,
        summary: str,
        details: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        elicited_approval: bool | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("request_approval")
        self._scope("approvals:request")
        risk = None
        command_text = ""
        if action in {"execute_command", "execute_script"}:
            command_text = str((details or {}).get("command") or (details or {}).get("script") or "")
            if command_text:
                risk = analyze_command(
                    command_text, approval_threshold=self.policy.approval_threshold
                )

        async def fn() -> dict[str, Any]:
            data = await asyncio.to_thread(
                self.approvals.request,
                self.agent,
                action=action,
                summary=summary,
                payload={**(details or {}), "risk": risk.to_dict() if risk else None},
                risk_level=risk.level if risk else "medium",
                risk_score=risk.score if risk else 0,
                ttl_seconds=int(
                    ttl_seconds or self.settings.get("approval_ttl_sec", 900)
                ),
                auto_approve=self.policy.can_auto_approve,
                elicited=elicited_approval,
            )
            return self._finish(
                "request_approval",
                {
                    **data,
                    "approved": data["status"] in {"AUTO_APPROVED", "APPROVED"},
                    "auto_approved": data["status"] == "AUTO_APPROVED",
                    "message": (
                        "Approved by the MCP client."
                        if data["status"] == "APPROVED"
                        else "Auto-approved by policy."
                        if data["status"] == "AUTO_APPROVED"
                        else "Rejected by the MCP client."
                        if data["status"] == "REJECTED"
                        else "Waiting for operator review."
                    ),
                },
            )

        return await self._idempotent(
            "request_approval",
            idempotency_key,
            {
                "action": action,
                "summary": summary,
                "details": details or {},
                "ttl_seconds": ttl_seconds,
            },
            fn,
        )

    async def check_approval(self, *, approval_id: str) -> dict[str, Any]:
        self._tool("check_approval")
        self._scope("approvals:request")
        data = await asyncio.to_thread(self.approvals.get, approval_id, agent=self.agent)
        return self._finish("check_approval", data)

    # ------------------------------------------------------------------
    # Context
    # ------------------------------------------------------------------
    async def get_workspace_context(self) -> dict[str, Any]:
        self._tool("get_workspace_context")
        data = await asyncio.to_thread(self.context.get, self.agent)
        return self._finish("get_workspace_context", {"context": data})

    async def set_workspace_context(
        self,
        *,
        label: str | None = None,
        task: str | None = None,
        notes: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._tool("set_workspace_context")
        self._scope("context:write")
        data = await asyncio.to_thread(
            self.context.set,
            self.agent,
            label=label,
            task=task,
            notes=notes,
            meta=meta,
        )
        return self._finish("set_workspace_context", {"context": data})

    async def clear_workspace_context(self) -> dict[str, Any]:
        self._tool("clear_workspace_context")
        self._scope("context:write")
        cleared = await asyncio.to_thread(self.context.clear, self.agent)
        return self._finish("clear_workspace_context", {"cleared": cleared})

    # ------------------------------------------------------------------
    # Identity, diagnostics, catalog
    # ------------------------------------------------------------------
    async def get_capabilities(self) -> dict[str, Any]:
        self._tool("get_capabilities")
        manifest = self.policy.manifest()
        context = await asyncio.to_thread(self.context.get, self.agent)
        manifest["context"] = context
        manifest["instructions"] = manifest.get("instructions") or self._fallback_instructions()
        manifest["fallback"] = not bool(self.agent.instructions)
        return self._finish("get_capabilities", manifest)

    async def check_access(self, *, tool: str) -> dict[str, Any]:
        """Authorize one tool without running it; used by locally executed tools."""
        self._tool(tool)
        spec = TOOL_SPECS.get(tool)
        return self._finish(
            "check_access",
            {
                "allowed": True,
                "tool": tool,
                "mutating": bool(spec.mutating) if spec else False,
                "supports_dry_run": bool(spec.supports_dry_run) if spec else False,
            },
        )

    def _fallback_instructions(self) -> str:
        modes = (
            "Risky actions execute without operator review."
            if self.policy.can_auto_approve
            else "Risky actions require operator approval before execution."
        )
        return (
            f"Profile: {self.policy.profile.label}. {self.policy.profile.description} "
            f"{self.policy.profile.guidance} {modes} "
            "Call get_tool_catalog for the full contract and list_error_codes for recovery hints."
        )

    async def get_agent_diagnostics(self) -> dict[str, Any]:
        self._tool("get_agent_diagnostics")
        self._scope("diagnostics:read")
        leases = await asyncio.to_thread(self.leases.list, agent_id=self.agent.id)
        active = [lease for lease in leases if lease.get("status") == "ACTIVE"]
        tunnels = await asyncio.to_thread(self.tunnels.list, agent_id=self.agent.id)
        approvals = await asyncio.to_thread(self.approvals.list, agent_id=self.agent.id, limit=50)
        pending = [item for item in approvals if item.get("status") == "PENDING"]
        context = await asyncio.to_thread(self.context.get, self.agent)
        peers = self.federation.list_public()
        checks = [
            {
                "name": "agent_key",
                "status": "ok" if self.agent.status == "ACTIVE" else "error",
                "detail": self.agent.status,
            },
            {
                "name": "profile",
                "status": "ok",
                "detail": self.policy.profile.name,
            },
            {
                "name": "tools",
                "status": "ok" if self.policy.allowed_tools() else "warning",
                "detail": f"{len(self.policy.allowed_tools())} tools available",
            },
            {
                "name": "active_leases",
                "status": "ok",
                "detail": f"{len(active)} active",
            },
            {
                "name": "tunnels",
                "status": "ok",
                "detail": f"{len([t for t in tunnels if t.get('status') == 'ACTIVE'])} active",
            },
            {
                "name": "approvals",
                "status": "warning" if pending else "ok",
                "detail": f"{len(pending)} pending",
            },
            {
                "name": "workspace_context",
                "status": "ok" if context else "warning",
                "detail": (context or {}).get("label") or "not set",
            },
            {
                "name": "federation",
                "status": "ok",
                "detail": f"{len(peers)} peer gateway(s)",
            },
        ]
        return self._finish(
            "get_agent_diagnostics",
            {
                "agent": {
                    "id": self.agent.id,
                    "name": self.agent.name,
                    "profile": self.policy.profile.name,
                    "approval_mode": self.policy.approval_mode,
                    "status": self.agent.status,
                },
                "checks": checks,
                "summary": {
                    "checks": len(checks),
                    "errors": sum(1 for check in checks if check["status"] == "error"),
                    "warnings": sum(1 for check in checks if check["status"] == "warning"),
                    "active_leases": len(active),
                    "pending_approvals": len(pending),
                    "allowed_tools": len(self.policy.allowed_tools()),
                    "limits": self.policy.manifest(include_tools=False)["limits"],
                },
            },
        )

    async def get_tool_catalog(self) -> dict[str, Any]:
        self._tool("get_tool_catalog")
        return self._finish("get_tool_catalog", public_tool_catalog())

    async def get_server_memory(
        self, *, published_server_id: str, namespace: str = "default"
    ) -> dict[str, Any]:
        self._tool("get_server_memory")
        self._scope("context:write")
        if self.ai is None:
            raise ValidationError("Agent memory is not available")
        result = await asyncio.to_thread(
            self.ai.get_memory,
            published_server_id=published_server_id,
            agent_id=self.agent.id,
            namespace=namespace,
        )
        return self._finish("get_server_memory", result)

    async def set_server_memory(
        self,
        *,
        published_server_id: str,
        key: str,
        value: dict[str, Any],
        namespace: str = "default",
    ) -> dict[str, Any]:
        self._tool("set_server_memory")
        self._scope("context:write")
        if self.ai is None:
            raise ValidationError("Agent memory is not available")
        result = await asyncio.to_thread(
            self.ai.set_memory,
            published_server_id=published_server_id,
            key=key,
            value=value,
            agent_id=self.agent.id,
            namespace=namespace,
            updated_by=self.agent.name,
        )
        return self._finish("set_server_memory", result)

    async def chat_ops(self, *, message: str, execute: bool = False) -> dict[str, Any]:
        self._tool("chat_ops")
        self._scope("context:write")
        if self.ai is None:
            raise ValidationError("Chat-ops is not available")
        if not self.settings.get("ai_chat_ops_enabled", True):
            raise ValidationError("Chat-ops is disabled")
        plan = await asyncio.to_thread(self.ai.chat_ops_plan, message)
        results: list[dict[str, Any]] = []
        if execute:
            allowed = {
                "list_servers": self.list_servers,
                "claim_server": self.claim_server,
                "execute_command": self.execute_command,
                "release_lease": self.release_lease,
            }
            for step in plan["steps"]:
                tool = step.get("tool")
                args = step.get("args") or {}
                if tool not in allowed:
                    results.append({"tool": tool, "status": "blocked", "reason": "not allowed"})
                    continue
                if "{{lease_id}}" in json.dumps(args):
                    results.append({"tool": tool, "status": "blocked", "reason": "lease_id is required"})
                    continue
                try:
                    self._tool(tool)
                    result = await allowed[tool](**args)
                    results.append({"tool": tool, "status": "ok", "result": result})
                except Exception as exc:
                    results.append({"tool": tool, "status": "failed", "reason": str(exc)})
            plan["execute"] = True
            plan["results"] = results
            if self.ai is not None:
                await asyncio.to_thread(
                    self.ai.record_decision,
                    "chat_ops_execute",
                    input={"message": message},
                    output={"results": results},
                    policy={"plan_first": False},
                    status="EXECUTED",
                    actor_type="AGENT",
                    actor_name=self.agent.name,
                )
        return self._finish("chat_ops", plan)

    async def call_custom_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Invoke a plugin-registered MCP tool under normal policy checks."""
        from servermind.mcp.custom import ToolCallContext, get_custom_tool

        spec = get_custom_tool(name)
        if spec is None:
            raise ValidationError(f"Unknown custom tool: {name}")
        self._tool(name)
        context = ToolCallContext(
            agent=self.agent,
            operations=self,
            settings=self.settings,
            audit=self.audit,
        )
        result = spec.handler(context, arguments or {})
        if hasattr(result, "__await__"):
            result = await result  # type: ignore[misc]
        return self._finish(name, {"tool": name, "result": result})

    async def list_error_codes(self) -> dict[str, Any]:
        self._tool("list_error_codes")
        return self._finish("list_error_codes", public_error_catalogue())

    # ------------------------------------------------------------------
    # Federation
    # ------------------------------------------------------------------
    async def list_workflows(self) -> dict[str, Any]:
        self._tool("list_workflows")
        self._scope("workflows:run")
        if self.workflows is None:
            return self._finish("list_workflows", {"workflows": []})
        data = await asyncio.to_thread(self.workflows.list)
        published = [item for item in data if item.get("published")]
        return self._finish("list_workflows", {"workflows": published})

    async def run_workflow(
        self,
        *,
        workflow_id: str,
        lease_id: str,
        variables: dict[str, Any] | None = None,
        dry_run: bool = True,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("run_workflow")
        self._scope("workflows:run")
        if self.workflows is None:
            raise ValidationError("Workflow automation is not available")
        lease = self.leases.require(self.agent, lease_id, extend=not dry_run)
        published = await asyncio.to_thread(self.published.get, lease["published_server_id"])
        if self.fleet is not None:
            self.fleet.assert_published_writable(published["id"], break_glass=False)

        async def action() -> dict[str, Any]:
            execution = await self.workflows.run(
                workflow_id=workflow_id,
                target_connection_id=None,
                target_published_server_id=published["id"],
                variables=variables or {},
                triggered_by=f"agent:{self.agent.name}",
                dry_run=dry_run,
                trigger="mcp",
            )
            return self._finish(
                "run_workflow",
                {
                    "id": execution["id"],
                    "status": execution["status"],
                    "dry_run": dry_run,
                    "outputs": execution.get("outputs") or {},
                },
            )

        return await self._idempotent(
            "run_workflow",
            idempotency_key,
            {
                "workflow_id": workflow_id,
                "lease_id": lease_id,
                "variables": variables or {},
                "dry_run": dry_run,
            },
            action,
        )

    async def list_traces(
        self,
        *,
        limit: int = 20,
        component: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        self._tool("list_traces")
        self._scope("observability:read")
        if self.observability is None:
            return self._finish("list_traces", {"traces": []})
        traces = await asyncio.to_thread(
            self.observability.list_traces,
            limit=max(1, min(limit, 100)),
            component=component,
            status=status,
        )
        return self._finish("list_traces", {"traces": traces})

    async def get_trace(self, *, trace_id: str) -> dict[str, Any]:
        self._tool("get_trace")
        self._scope("observability:read")
        if self.observability is None:
            raise ValidationError("Tracing is not available")
        trace = await asyncio.to_thread(self.observability.get_trace, trace_id)
        if not trace.get("found"):
            raise ValidationError("Trace not found", details={"trace_id": trace_id})
        return self._finish("get_trace", trace)

    async def search_correlation(self, *, correlation_id: str) -> dict[str, Any]:
        self._tool("search_correlation")
        self._scope("observability:read")
        if self.observability is None:
            raise ValidationError("Correlation search is not available")
        data = await asyncio.to_thread(self.observability.correlation, correlation_id)
        return self._finish("search_correlation", data)

    async def tail_server_logs(
        self,
        *,
        lease_id: str,
        source: str = "journal",
        lines: int = 200,
        unit: str | None = None,
        path: str | None = None,
        container: str | None = None,
        grep: str | None = None,
    ) -> dict[str, Any]:
        self._tool("tail_server_logs")
        self._scope("logs:read")
        if self.observability is None:
            raise ValidationError("Log tail is not available")
        lease = self.leases.require(self.agent, lease_id, capability="observe")
        command = self.observability._tail_command(
            source=source,
            lines=max(1, min(int(lines or 200), 2000)),
            unit=unit,
            path=path,
            container=container,
            grep=grep,
        )
        result = await asyncio.to_thread(
            self.commands.execute_agent,
            agent=self.agent,
            lease_id=lease_id,
            command=command,
            timeout_sec=30,
        )
        output_lines = str(result.get("stdout") or "").splitlines()
        return self._finish(
            "tail_server_logs",
            {
                "published_server_id": lease["published_server_id"],
                "alias": lease.get("server_alias"),
                "source": source,
                "command": command,
                "count": len(output_lines),
                "lines": output_lines,
                "stderr": str(result.get("stderr") or "")[:4000],
                "status": result.get("status"),
                "exit_code": result.get("exit_code"),
                "truncated": bool(result.get("truncated")),
            },
        )

    # ------------------------------------------------------------------
    # Deployments (DEP-01..DEP-24)
    # ------------------------------------------------------------------
    def _deploy_target(self, target_ref: str) -> dict[str, Any]:
        if self.deployments is None:
            raise ValidationError("Deployment tools are not available")
        target = self.deployments.get_target(target_ref)
        if target.get("archived"):
            raise DeploymentAgentNotAllowedError("The deployment target is archived")
        if not target.get("allow_agent_deploy"):
            raise DeploymentAgentNotAllowedError(
                "The operator has not enabled agent deployment for this target",
                details={"target_id": target["id"]},
            )
        grants = target.get("agent_grants") or []
        if grants and self.agent.id not in grants:
            raise DeploymentAgentNotAllowedError(
                "This agent is not granted deployment access to the target",
                details={"target_id": target["id"]},
            )
        return target

    def _deploy_lease(self, target: dict[str, Any]) -> dict[str, Any] | None:
        if self.agent.id in (target.get("agent_grants") or []):
            return None
        published_id = target.get("published_server_id")
        if not published_id:
            return None
        for lease in self.leases.list(status="ACTIVE", agent_id=self.agent.id):
            if (
                lease.get("published_server_id") == published_id
                and "deploy" in (lease.get("capabilities") or [])
            ):
                return lease
        raise DeploymentAgentNotAllowedError(
            "Deploying requires an active lease with the deploy capability on this target",
            details={"published_server_id": published_id},
        )

    async def list_deploy_targets(self) -> dict[str, Any]:
        self._tool("list_deploy_targets")
        self._scope("deploy:read")
        if self.deployments is None:
            raise ValidationError("Deployment tools are not available")
        targets = []
        for target in self.deployments.list_targets():
            grants = target.get("agent_grants") or []
            if target.get("allow_agent_deploy") and (not grants or self.agent.id in grants):
                targets.append(
                    {
                        "id": target["id"],
                        "name": target["name"],
                        "app_name": target["app_name"],
                        "environment": target["environment"],
                        "stack": target["stack"],
                        "strategy": target["strategy"],
                        "channel": target["default_channel"],
                        "current_release_id": target.get("current_release_id"),
                        "previous_release_id": target.get("previous_release_id"),
                        "health_url": target.get("health_url"),
                        "frozen": target.get("frozen"),
                        "requires_approval": target.get("requires_approval"),
                        "allow_agent_deploy": True,
                    }
                )
        return self._finish("list_deploy_targets", {"targets": targets})

    async def preview_deployment(
        self,
        *,
        target: str,
        release_id: str,
        channel: str | None = None,
    ) -> dict[str, Any]:
        self._tool("preview_deployment")
        self._scope("deploy:read")
        target_data = self._deploy_target(target)
        preview = await asyncio.to_thread(
            self.deployments.preview_deployment,
            target_id=target_data["id"],
            release_id=release_id,
            channel=channel,
        )
        return self._finish("preview_deployment", preview)

    async def start_deployment(
        self,
        *,
        target: str,
        release_id: str,
        channel: str | None = None,
        dry_run: bool = False,
        approval_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("start_deployment")
        self._scope("deploy:execute")
        target_data = self._deploy_target(target)
        self._deploy_lease(target_data)

        async def action() -> dict[str, Any]:
            run = await asyncio.to_thread(
                self.deployments.start_deployment,
                target_id=target_data["id"],
                release_id=release_id,
                channel=channel,
                trigger="mcp",
                actor_type="AGENT",
                actor_name=self.agent.name,
                agent_id=self.agent.id,
                approval_id=approval_id,
                dry_run=dry_run,
            )
            return self._finish(
                "start_deployment",
                {
                    "run": run,
                    "correlation_id": run.get("correlation_id"),
                    "status": run.get("status"),
                    "phase": run.get("phase"),
                },
            )

        return await self._idempotent(
            "start_deployment",
            idempotency_key,
            {
                "target": target_data["id"],
                "release_id": release_id,
                "channel": channel,
                "dry_run": dry_run,
            },
            action,
        )

    async def get_deployment(self, *, run_id: str) -> dict[str, Any]:
        self._tool("get_deployment")
        self._scope("deploy:read")
        run = await asyncio.to_thread(self.deployments.get_run, run_id)
        target = run.get("target") or {}
        grants = target.get("agent_grants") or []
        if target.get("allow_agent_deploy") is not True or (
            grants and self.agent.id not in grants
        ):
            raise DeploymentAgentNotAllowedError(
                "This agent is not granted access to that deployment target"
            )
        return self._finish(
            "get_deployment",
            {
                "run": run,
                "steps": run.get("steps", []),
                "health": run.get("health") or {},
                "error": run.get("error"),
            },
        )

    async def list_releases(
        self,
        *,
        target: str,
        limit: int = 25,
    ) -> dict[str, Any]:
        self._tool("list_releases")
        self._scope("deploy:read")
        target_data = self._deploy_target(target)
        releases = await asyncio.to_thread(
            self.deployments.list_releases,
            target_id=target_data["id"],
            limit=max(1, min(100, limit)),
        )
        return self._finish("list_releases", {"releases": releases})

    async def rollback_deployment(
        self,
        *,
        target: str,
        release_id: str | None = None,
        channel: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("rollback_deployment")
        self._scope("deploy:execute")
        target_data = self._deploy_target(target)
        self._deploy_lease(target_data)

        async def action() -> dict[str, Any]:
            run = await asyncio.to_thread(
                self.deployments.rollback,
                target_data["id"],
                release_id=release_id,
                channel=channel,
                actor=self.agent.name,
                force=False,
            )
            return self._finish(
                "rollback_deployment",
                {"run": run, "status": run.get("status"), "release_id": run.get("release_id")},
            )

        return await self._idempotent(
            "rollback_deployment",
            idempotency_key,
            {"target": target_data["id"], "release_id": release_id, "channel": channel},
            action,
        )

    async def list_gateways(self) -> dict[str, Any]:
        self._tool("list_gateways")
        self._scope("federation:call")
        peers = self.federation.list_public()
        return self._finish(
            "list_gateways",
            {
                "gateways": [
                    {
                        "name": "local",
                        "url": "local",
                        "description": "This ServerMind instance",
                        "allowed_tools": ["*"],
                        "allow_mutating": True,
                        "has_key": True,
                    },
                    *peers,
                ]
            },
        )

    async def call_peer_tool(
        self,
        *,
        peer: str,
        tool: str,
        arguments: dict[str, Any] | None = None,
        dry_run: bool = False,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self._tool("call_peer_tool")
        self._scope("federation:call")
        spec = TOOL_SPECS.get(tool)
        if spec is None:
            raise ValidationError(f"Unknown peer tool: {tool}")
        peer_data = await asyncio.to_thread(self.federation.get, peer)
        mutating = bool(spec.mutating)
        if mutating:
            self._scope("federation:mutate")
        self.federation.assert_tool(peer_data, tool, mutating=mutating)
        if dry_run:
            return self._finish(
                "call_peer_tool",
                {
                    "dry_run": True,
                    "peer": peer,
                    "tool": tool,
                    "mutating": mutating,
                    "allowed": True,
                    "arguments": arguments or {},
                },
            )

        async def action() -> dict[str, Any]:
            data = await call_peer_tool(peer_data, tool, arguments or {})
            return self._finish("call_peer_tool", data)

        return await self._idempotent(
            "call_peer_tool",
            idempotency_key,
            {"peer": peer, "tool": tool, "arguments": arguments or {}},
            action,
        )
