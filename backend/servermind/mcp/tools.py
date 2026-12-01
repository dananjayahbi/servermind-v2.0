"""Shared MCP tool, resource, and prompt catalogue."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import (
    ClientCapabilities,
    ElicitationCapability,
    FormElicitationCapability,
    SamplingCapability,
    SamplingMessage,
    TextContent,
)
from pydantic import BaseModel, Field

from servermind.core.errors import AppError
from servermind.mcp.catalog import public_error_catalogue, public_tool_catalog
from servermind.mcp.http_client import HttpAgentOperations
from servermind.mcp.operations import AgentOperations
from servermind.mcp.responses import attach, base_meta, error_json

OpsFactory = Callable[[Context], Awaitable[AgentOperations | HttpAgentOperations]]

BASE_INSTRUCTIONS = """
ServerMind is a local SSH control plane. The human operator publishes servers and
you claim one with an exclusive, time-boxed lease. You cannot publish servers
yourself; use request_server_access to ask the operator.

How to work:
1. Call get_capabilities to see your profile, scopes, limits, and allowed tools.
   If your client did not receive per-agent instructions, this is the fallback and
   the source of truth.
2. Call list_servers to see published servers and unpublished profiles.
3. Claim an available server with claim_server, then use its lease_id for commands,
   scripts, files, stats, services, and terminal input.
4. Prefer dry_run and explain_command for unfamiliar or destructive operations.
5. If an action returns APPROVAL_REQUIRED, call request_approval and wait. Keys
   configured for automatic approval proceed without review.
6. Release the lease explicitly when done. Leases also renew on use and expire
   automatically, and releasing a lease closes its agent-scoped tunnels.

A lease is exclusive. If a server is leased by another agent, claim_server returns
SERVER_BUSY. Never assume access to a server you have not claimed. Every mutating
tool accepts an idempotency_key; retrying with the same key and arguments returns
the original result instead of repeating the action.
""".strip()

RUNBOOKS: dict[str, str] = {
    "incident-triage": (
        "# Incident triage\n"
        "1. Claim the affected server and record the ticket in set_workspace_context.\n"
        "2. Capture stats, disk, load, recent logs, and failing service status before changing anything.\n"
        "3. Explain the likely recovery command with explain_command and run it with dry_run first.\n"
        "4. Prefer reload over restart, and restart over reboot.\n"
        "5. Record what changed and what you observed in the workspace context."
    ),
    "safe-deploy": (
        "# Safe deployment\n"
        "1. Dry_run the build and upload steps.\n"
        "2. Upload the immutable artifact and verify its checksum.\n"
        "3. Stage into a new release path; never overwrite the live directory.\n"
        "4. Run backward-compatible migrations before switching traffic.\n"
        "5. Flip the current pointer atomically, reload gracefully, and verify the release id in health.\n"
        "6. Keep the previous release for rollback and prune only after a healthy result."
    ),
    "lease-handoff": (
        "# Lease handoff\n"
        "1. Summarise completed work, open questions, and exact next steps in set_workspace_context.\n"
        "2. Stop tunnels you no longer need.\n"
        "3. Release the lease so the next agent can claim it.\n"
        "4. The next agent reads get_workspace_context before acting."
    ),
}


def _text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def _progress(ctx: Context):
    async def report(value: float, total: float | None, message: str | None) -> None:
        try:
            await ctx.report_progress(progress=value, total=total, message=message)
        except Exception:
            # Progress is best-effort; clients may not send a progress token.
            pass

    return report


async def _run(ctx: Context, factory: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    try:
        return await factory()
    except AppError as exc:
        raise ToolError(error_json(exc)) from exc


class ApprovalDecision(BaseModel):
    approve: bool = Field(description="Approve this action and let it proceed")


def _client_supports(ctx: Context, capability: str) -> bool:
    try:
        if capability == "elicitation":
            return ctx.session.check_client_capability(
                ClientCapabilities(
                    elicitation=ElicitationCapability(
                        form=FormElicitationCapability()
                    )
                )
            )
        return ctx.session.check_client_capability(
            ClientCapabilities(sampling=SamplingCapability())
        )
    except Exception:
        return False


async def _is_auto_approved(ops: Any) -> bool:
    policy = getattr(ops, "policy", None)
    if policy is not None:
        return bool(getattr(policy, "can_auto_approve", False))
    try:
        caps = await ops.get_capabilities()
        return bool((caps.get("agent") or {}).get("auto_approve"))
    except Exception:
        return False


def register_tools(mcp: FastMCP, get_ops: OpsFactory) -> None:
    # ------------------------------------------------------------------
    # Identity and discovery
    # ------------------------------------------------------------------
    @mcp.tool()
    async def get_capabilities(ctx: Context) -> dict[str, Any]:
        """Return this key's profile, scopes, tools, limits, policies, and instructions."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.get_capabilities)

    @mcp.tool()
    async def get_tool_catalog(ctx: Context) -> dict[str, Any]:
        """List every tool contract with version, scopes, output schema, and deprecation data."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.get_tool_catalog)

    @mcp.tool()
    async def list_error_codes(ctx: Context) -> dict[str, Any]:
        """Return machine-readable error codes with remediation hints."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_error_codes)

    @mcp.tool()
    async def get_agent_diagnostics(ctx: Context) -> dict[str, Any]:
        """Check key health, budgets, leases, tunnels, approvals, context, and peers."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.get_agent_diagnostics)

    @mcp.tool()
    async def get_server_memory(
        published_server_id: Annotated[str, Field(description="Published server id")],
        namespace: Annotated[str, Field(description="Memory namespace")] = "default",
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read this agent's scratchpad for one published server."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.get_server_memory(
                published_server_id=published_server_id, namespace=namespace
            ),
        )

    @mcp.tool()
    async def set_server_memory(
        published_server_id: Annotated[str, Field(description="Published server id")],
        key: Annotated[str, Field(description="Memory key")],
        value: Annotated[dict[str, Any], Field(description="JSON value")],
        namespace: Annotated[str, Field(description="Memory namespace")] = "default",
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Write a namespaced scratchpad value for one published server."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.set_server_memory(
                published_server_id=published_server_id,
                key=key,
                value=value,
                namespace=namespace,
            ),
        )

    @mcp.tool()
    async def chat_ops(
        message: Annotated[str, Field(description="Short operational request")],
        execute: Annotated[bool, Field(description="Execute the allowed plan")] = False,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Translate a request into allowed tool calls, or execute them under policy."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.chat_ops(message=message, execute=execute))

    @mcp.tool()
    async def list_servers(
        page: Annotated[int | None, Field(description="Page number, starting at 1")] = None,
        page_size: Annotated[int | None, Field(description="Servers per page")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """List published servers and unpublished profiles with paging metadata."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.list_servers(page=page, page_size=page_size))

    @mcp.tool()
    async def request_server_access(
        profile_id: Annotated[
            str, Field(description="Profile id from list_servers.unpublished_profiles")
        ],
        reason: Annotated[str, Field(description="Why you need this server")],
        requested_ttl_seconds: Annotated[
            int, Field(description="Desired lease duration in seconds", ge=60, le=86400)
        ] = 900,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Ask the operator to publish a profile. This never exposes it directly."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.request_access(
                profile_id=profile_id,
                reason=reason,
                requested_ttl_seconds=requested_ttl_seconds,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def list_access_requests(ctx: Context) -> dict[str, Any]:
        """List your own access requests and their status."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_access_requests)

    # ------------------------------------------------------------------
    # Leases
    # ------------------------------------------------------------------
    @mcp.tool()
    async def claim_server(
        server: Annotated[
            str, Field(description="Published server_ref, server id, or pool name")
        ],
        ttl_seconds: Annotated[int | None, Field(description="Lease duration in seconds")] = None,
        mode: Annotated[
            str, Field(description="EXCLUSIVE (writer) or SHARED_READ (observer)")
        ] = "EXCLUSIVE",
        capabilities: Annotated[
            list[str] | None,
            Field(description="commands, files, deploy, terminal, observe"),
        ] = None,
        priority: Annotated[int | None, Field(description="Queue/preemption priority 0-100")] = None,
        preemptible: Annotated[bool, Field(description="Allow a higher priority to preempt")] = True,
        intent: Annotated[
            dict[str, Any] | None,
            Field(description="task, ticket, expected_duration_sec, requester, tags"),
        ] = None,
        break_glass: Annotated[bool, Field(description="Emergency lease with justification")] = False,
        justification: Annotated[
            str | None, Field(description="Required when break_glass is true (20+ chars)")
        ] = None,
        wait: Annotated[bool, Field(description="Join the queue when the server is busy")] = False,
        wait_seconds: Annotated[int | None, Field(description="Maximum queue wait")] = None,
        preempt: Annotated[bool, Field(description="Preempt a lower priority lease")] = True,
        affinity_tags: Annotated[
            list[str] | None, Field(description="Prefer pool members with these tags")
        ] = None,
        anti_affinity_tags: Annotated[
            list[str] | None, Field(description="Avoid pool members with these tags")
        ] = None,
        pool: Annotated[str | None, Field(description="Server pool name or id")] = None,
        approval_id: Annotated[
            str | None, Field(description="Approval id when break-glass approval is required")
        ] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Claim a lease. Busy servers can queue, preempt, or block; shared reads coexist."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.claim_server(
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
                approval_id=approval_id,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def heartbeat_lease(
        lease_id: Annotated[str, Field(description="Lease id returned by claim_server")],
        ttl_seconds: Annotated[int | None, Field(description="New TTL in seconds")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Refresh an owned lease's heartbeat and grace window."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.heartbeat_lease(lease_id=lease_id, ttl_seconds=ttl_seconds),
        )

    @mcp.tool()
    async def renew_lease(
        lease_id: Annotated[str, Field(description="Lease id returned by claim_server")],
        ttl_seconds: Annotated[int | None, Field(description="New TTL in seconds")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Extend a lease you own."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.renew_lease(
                lease_id=lease_id, ttl_seconds=ttl_seconds, idempotency_key=idempotency_key
            ),
        )

    @mcp.tool()
    async def release_lease(
        lease_id: Annotated[str, Field(description="Lease id to release")],
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Release a lease early and close its agent-scoped tunnels."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.release_lease(lease_id=lease_id, idempotency_key=idempotency_key),
        )

    @mcp.tool()
    async def get_lease_status(
        lease_id: Annotated[str, Field(description="Lease id to inspect")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Return lease state, expiry, and connection health."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_lease_status(lease_id=lease_id))

    @mcp.tool()
    async def list_my_leases(
        page: Annotated[int | None, Field(description="Page number")] = None,
        page_size: Annotated[int | None, Field(description="Leases per page")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """List every lease owned by your key, with paging metadata."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.list_my_leases(page=page, page_size=page_size))

    @mcp.tool()
    async def join_lease_queue(
        server: Annotated[
            str, Field(description="Published server_ref, server id, or pool name")
        ],
        priority: Annotated[int | None, Field(description="Priority 0-100")] = None,
        ttl_seconds: Annotated[int | None, Field(description="Desired TTL when granted")] = None,
        mode: Annotated[str, Field(description="EXCLUSIVE or SHARED_READ")] = "EXCLUSIVE",
        capabilities: Annotated[list[str] | None, Field(description="Lease capabilities")] = None,
        intent: Annotated[dict[str, Any] | None, Field(description="Task and ticket intent")] = None,
        preemptible: Annotated[bool, Field(description="Allow later preemption")] = True,
        break_glass: Annotated[bool, Field(description="Request a break-glass grant")] = False,
        justification: Annotated[str | None, Field(description="Break-glass justification")] = None,
        wait_seconds: Annotated[int | None, Field(description="Maximum queue wait")] = None,
        pool: Annotated[str | None, Field(description="Server pool")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Join the FIFO, priority, and fair-share wait queue for a busy target."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.join_lease_queue(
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
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def list_lease_queue(
        page: Annotated[int | None, Field(description="Page number")] = None,
        page_size: Annotated[int | None, Field(description="Entries per page")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """List your queue entries with queue position and estimated wait."""
        ops = await get_ops(ctx)
        return await _run(
            ctx, lambda: ops.list_lease_queue(page=page, page_size=page_size)
        )

    @mcp.tool()
    async def cancel_queue_entry(
        queue_id: Annotated[str, Field(description="Queue entry id")],
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Cancel one of your waiting queue entries."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.cancel_queue_entry(
                queue_id=queue_id, idempotency_key=idempotency_key
            ),
        )

    @mcp.tool()
    async def claim_lease_bundle(
        servers: Annotated[list[str], Field(description="Servers to claim atomically")],
        ttl_seconds: Annotated[int | None, Field(description="Lease duration")] = None,
        mode: Annotated[str, Field(description="EXCLUSIVE or SHARED_READ")] = "EXCLUSIVE",
        capabilities: Annotated[list[str] | None, Field(description="Lease capabilities")] = None,
        priority: Annotated[int | None, Field(description="Priority 0-100")] = None,
        intent: Annotated[dict[str, Any] | None, Field(description="Task and ticket intent")] = None,
        label: Annotated[str | None, Field(description="Bundle label")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Claim a multi-server bundle atomically, or fail without claiming anything."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.claim_lease_bundle(
                servers=servers,
                ttl_seconds=ttl_seconds,
                mode=mode,
                capabilities=capabilities,
                priority=priority,
                intent=intent,
                label=label,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def release_lease_bundle(
        bundle_id: Annotated[str, Field(description="Bundle id")],
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Release every active lease in one of your bundles."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.release_lease_bundle(
                bundle_id=bundle_id, idempotency_key=idempotency_key
            ),
        )

    @mcp.tool()
    async def reserve_server(
        server: Annotated[str, Field(description="Published server_ref or id")],
        starts_at: Annotated[str, Field(description="Window start (ISO-8601)")],
        ends_at: Annotated[str, Field(description="Window end (ISO-8601)")],
        priority: Annotated[int | None, Field(description="Priority 0-100")] = None,
        mode: Annotated[str, Field(description="EXCLUSIVE or SHARED_READ")] = "EXCLUSIVE",
        capabilities: Annotated[list[str] | None, Field(description="Lease capabilities")] = None,
        intent: Annotated[dict[str, Any] | None, Field(description="Task and ticket intent")] = None,
        justification: Annotated[str | None, Field(description="Optional justification")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Reserve a server for a future maintenance window."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.reserve_server(
                server=server,
                starts_at=starts_at,
                ends_at=ends_at,
                priority=priority,
                mode=mode,
                capabilities=capabilities,
                intent=intent,
                justification=justification,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def list_reservations(ctx: Context) -> dict[str, Any]:
        """List your scheduled and active reservations."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_reservations)

    @mcp.tool()
    async def cancel_reservation(
        reservation_id: Annotated[str, Field(description="Reservation id")],
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Cancel one of your reservations."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.cancel_reservation(
                reservation_id=reservation_id, idempotency_key=idempotency_key
            ),
        )

    @mcp.tool()
    async def request_lease_handoff(
        lease_id: Annotated[str, Field(description="Lease to hand off")],
        to_agent: Annotated[str, Field(description="Target agent name or id")],
        reason: Annotated[str, Field(description="Why the handoff is needed")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Ask the operator to transfer your lease to another agent."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.request_lease_handoff(
                lease_id=lease_id, to_agent=to_agent, reason=reason
            ),
        )

    @mcp.tool()
    async def complete_lease_handoff(
        approval_id: Annotated[str, Field(description="Approved handoff approval id")],
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Complete an operator-approved lease handoff."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.complete_lease_handoff(
                approval_id=approval_id, idempotency_key=idempotency_key
            ),
        )

    @mcp.tool()
    async def get_lease_analytics(
        days: Annotated[int | None, Field(description="Lookback window in days")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read lease utilization, wait time, contention, and a weekday heatmap."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_lease_analytics(days=days))

    @mcp.tool()
    async def list_server_pools(ctx: Context) -> dict[str, Any]:
        """List server pools, members, and capacity."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_server_pools)

    @mcp.tool()
    async def get_fleet_health(
        environment: Annotated[str | None, Field(description="Filter by environment")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read health scores, trust badges, and risk factors across the fleet."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_fleet_health(environment=environment))

    @mcp.tool()
    async def list_server_groups(ctx: Context) -> dict[str, Any]:
        """List operator-defined server groups and their members."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_server_groups)

    @mcp.tool()
    async def get_server_runbooks(
        server: Annotated[str, Field(description="Published server id or alias")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read the operational runbooks attached to a server."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_server_runbooks(server=server))

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    @mcp.tool()
    async def execute_command(
        lease_id: Annotated[str, Field(description="Active lease id")],
        command: Annotated[str, Field(description="Shell command to run")],
        timeout_sec: Annotated[int | None, Field(description="Timeout in seconds")] = None,
        dry_run: Annotated[
            bool, Field(description="Return the plan and risk without executing")
        ] = False,
        approval_id: Annotated[
            str | None, Field(description="Approved approval id for a risky command")
        ] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Run one command, with dry-run, risk gating, progress, and idempotent retries."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.execute_command(
                lease_id=lease_id,
                command=command,
                timeout_sec=timeout_sec,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                progress=_progress(ctx),
            ),
        )

    @mcp.tool()
    async def execute_script(
        lease_id: Annotated[str, Field(description="Active lease id")],
        script: Annotated[str, Field(description="Multi-line bash script")],
        timeout_sec: Annotated[int | None, Field(description="Timeout in seconds")] = None,
        dry_run: Annotated[
            bool, Field(description="Return the plan and risk without executing")
        ] = False,
        approval_id: Annotated[
            str | None, Field(description="Approved approval id for a risky script")
        ] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Run a multi-line script in one SSH call, with the same safety controls."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.execute_script(
                lease_id=lease_id,
                script=script,
                timeout_sec=timeout_sec,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                progress=_progress(ctx),
            ),
        )

    @mcp.tool()
    async def explain_command(
        command: Annotated[str, Field(description="Command to analyse")],
        approval_threshold: Annotated[
            int | None, Field(description="Override the risk threshold", ge=0, le=100)
        ] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Explain what a command touches, its risk score, and a safer alternative."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.explain_command(
                command=command, approval_threshold=approval_threshold
            ),
        )

    @mcp.tool()
    async def sample_command_review(
        command: Annotated[str, Field(description="Command to review")],
        question: Annotated[
            str | None, Field(description="Optional specific question for the reviewer")
        ] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Ask the client's model to review a command; fall back to deterministic analysis.

        Sampling runs on the MCP client, so no server-side model is required. Clients
        without sampling support receive the same risk breakdown from explain_command.
        """
        ops = await get_ops(ctx)
        await _run(ctx, lambda: ops.check_access(tool="sample_command_review"))
        prompt = (
            "You are a cautious senior SRE. Review this shell command before it runs on a "
            "production Linux server. Identify destructive effects, privilege escalation, "
            "network exposure, and irreversibility. Suggest a safer alternative if one exists.\n\n"
            f"Command:\n{command}\n\n"
            f"Additional question: {question or 'Is this safe to run?'}"
        )
        try:
            if not _client_supports(ctx, "sampling"):
                raise RuntimeError("Client does not advertise sampling support")
            result = await asyncio.wait_for(
                ctx.session.create_message(
                    messages=[
                        SamplingMessage(
                            role="user",
                            content=TextContent(type="text", text=prompt),
                        )
                    ],
                    max_tokens=500,
                    system_prompt="Be precise, conservative, and concise. Prefer reversible actions.",
                ),
                timeout=8.0,
            )
            content = getattr(result, "content", None)
            text = getattr(content, "text", None) or str(content)
            return attach(
                {"command": command, "source": "sampling", "review": text},
                base_meta("sample_command_review", agent=getattr(ops, "agent", None)),
            )
        except Exception:
            fallback = await _run(ctx, lambda: ops.explain_command(command=command))
            return {
                **fallback,
                "command": command,
                "source": "fallback_explain",
                "review": fallback.get("explanation"),
            }

    @mcp.tool()
    async def batch_execute(
        lease_id: Annotated[str, Field(description="Active lease id")],
        steps: Annotated[
            list[dict[str, Any]],
            Field(description="Ordered steps, each with a tool name and its arguments"),
        ],
        stop_on_error: Annotated[bool, Field(description="Stop at the first failed step")] = True,
        dry_run: Annotated[bool, Field(description="Plan every step without executing")] = False,
        approval_id: Annotated[
            str | None, Field(description="Approval covering the batch")
        ] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Run an ordered batch of allowed steps against one lease."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.batch_execute(
                lease_id=lease_id,
                steps=steps,
                stop_on_error=stop_on_error,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                progress=_progress(ctx),
            ),
        )

    # ------------------------------------------------------------------
    # Files
    # ------------------------------------------------------------------
    @mcp.tool()
    async def file_list(
        lease_id: Annotated[str, Field(description="Active lease id")],
        path: Annotated[str, Field(description="Remote directory")] = ".",
        limit: Annotated[int, Field(description="Maximum entries", ge=1, le=2000)] = 200,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """List a remote directory with type, size, and mtime metadata."""
        ops = await get_ops(ctx)
        return await _run(
            ctx, lambda: ops.file_list(lease_id=lease_id, path=path, limit=limit)
        )

    @mcp.tool()
    async def file_stat(
        lease_id: Annotated[str, Field(description="Active lease id")],
        path: Annotated[str, Field(description="Remote path")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read metadata for one remote path."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.file_stat(lease_id=lease_id, path=path))

    @mcp.tool()
    async def file_read(
        lease_id: Annotated[str, Field(description="Active lease id")],
        path: Annotated[str, Field(description="Remote file path")],
        max_bytes: Annotated[
            int | None, Field(description="Read limit in bytes", ge=1)
        ] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read a remote file with an explicit byte limit and truncation metadata."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.file_read(lease_id=lease_id, path=path, max_bytes=max_bytes),
        )

    @mcp.tool()
    async def file_search(
        lease_id: Annotated[str, Field(description="Active lease id")],
        root: Annotated[str, Field(description="Remote directory to search")] = ".",
        pattern: Annotated[str, Field(description="Filename glob")] = "*",
        content_pattern: Annotated[
            str | None, Field(description="Optional regex to match inside files")
        ] = None,
        max_results: Annotated[int, Field(description="Maximum matches", ge=1, le=500)] = 100,
        max_depth: Annotated[int, Field(description="Maximum recursion depth", ge=1, le=16)] = 8,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Search a remote tree by filename glob and optional content regex."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.file_search(
                lease_id=lease_id,
                root=root,
                pattern=pattern,
                content_pattern=content_pattern,
                max_results=max_results,
                max_depth=max_depth,
            ),
        )

    @mcp.tool()
    async def upload_file(
        lease_id: Annotated[str, Field(description="Active lease id")],
        local_path: Annotated[str, Field(description="Absolute path on the ServerMind host")],
        remote_path: Annotated[str, Field(description="Destination path on the target")],
        dry_run: Annotated[bool, Field(description="Validate without uploading")] = False,
        approval_id: Annotated[str | None, Field(description="Approved approval id")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Upload a local file over SFTP with progress and path policy checks."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.upload_file(
                lease_id=lease_id,
                local_path=local_path,
                remote_path=remote_path,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                progress=_progress(ctx),
            ),
        )

    @mcp.tool()
    async def sync_directory(
        lease_id: Annotated[str, Field(description="Active lease id")],
        local_path: Annotated[str, Field(description="Local directory on the ServerMind host")],
        remote_path: Annotated[str, Field(description="Remote destination directory")],
        excludes: Annotated[
            list[str] | None, Field(description="Glob patterns to skip")
        ] = None,
        checksum: Annotated[
            bool, Field(description="Compare content hashes instead of size only")
        ] = False,
        delete_extra: Annotated[
            bool, Field(description="Delete remote files that are absent locally")
        ] = False,
        dry_run: Annotated[bool, Field(description="Return the plan without changing anything")] = False,
        approval_id: Annotated[
            str | None, Field(description="Approval covering delete_extra")
        ] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Synchronise a local directory to the target with an explicit plan."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.sync_directory(
                lease_id=lease_id,
                local_path=local_path,
                remote_path=remote_path,
                excludes=excludes,
                checksum=checksum,
                delete_extra=delete_extra,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                progress=_progress(ctx),
            ),
        )

    # ------------------------------------------------------------------
    # Tunnels
    # ------------------------------------------------------------------
    @mcp.tool()
    async def start_tunnel(
        lease_id: Annotated[str, Field(description="Active lease id")],
        remote_host: Annotated[str, Field(description="Remote host to reach")] = "localhost",
        remote_port: Annotated[int, Field(description="Remote port", ge=1, le=65535)] = 80,
        local_port: Annotated[
            int | None, Field(description="Preferred local port; auto-selected when omitted")
        ] = None,
        dry_run: Annotated[bool, Field(description="Return the plan without binding")] = False,
        approval_id: Annotated[str | None, Field(description="Approved approval id")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Open a local port forward scoped to your lease; it closes when the lease is released."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.start_tunnel(
                lease_id=lease_id,
                remote_host=remote_host,
                remote_port=remote_port,
                local_port=local_port,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def list_tunnels(ctx: Context) -> dict[str, Any]:
        """List the tunnels owned by your key."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_tunnels)

    @mcp.tool()
    async def stop_tunnel(
        tunnel_id: Annotated[str, Field(description="Tunnel id")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Close one of your tunnels."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.stop_tunnel(tunnel_id=tunnel_id))

    # ------------------------------------------------------------------
    # Services
    # ------------------------------------------------------------------
    @mcp.tool()
    async def service_action(
        lease_id: Annotated[str, Field(description="Active lease id")],
        unit: Annotated[str, Field(description="Allowlisted systemd unit")],
        action: Annotated[
            str,
            Field(
                description=(
                    "status, show, is-active, start, stop, restart, reload, enable, or disable"
                )
            ),
        ] = "status",
        dry_run: Annotated[bool, Field(description="Return the exact command without running")] = False,
        timeout_sec: Annotated[int | None, Field(description="Timeout in seconds")] = None,
        approval_id: Annotated[str | None, Field(description="Approved approval id")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Inspect or control an allowlisted service. Mutations require services:manage."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.service_action(
                lease_id=lease_id,
                unit=unit,
                action=action,
                dry_run=dry_run,
                timeout_sec=timeout_sec,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
            ),
        )

    # ------------------------------------------------------------------
    # Terminal, stats, logs
    # ------------------------------------------------------------------
    @mcp.tool()
    async def send_terminal_input(
        lease_id: Annotated[str, Field(description="Active lease id")],
        input: Annotated[str, Field(description="Line to send to the persistent shell")],
        timeout_sec: Annotated[int, Field(description="Seconds to wait for output", ge=1, le=600)] = 60,
        approval_id: Annotated[str | None, Field(description="Approved approval id")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Send a line to the lease's private persistent shell."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.send_terminal_input(
                lease_id=lease_id,
                input=input,
                timeout_sec=timeout_sec,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def get_server_stats(
        lease_id: Annotated[str, Field(description="Active lease id")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read CPU, memory, disk, load, uptime, process, and network statistics."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_server_stats(lease_id=lease_id))

    @mcp.tool()
    async def read_logs(
        limit: Annotated[int, Field(description="Entries per page", ge=1, le=500)] = 50,
        page: Annotated[int | None, Field(description="Page number")] = None,
        page_size: Annotated[int | None, Field(description="Entries per page")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read your audit events with paging and truncation metadata."""
        ops = await get_ops(ctx)
        return await _run(
            ctx, lambda: ops.read_logs(limit=limit, page=page, page_size=page_size)
        )

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------
    @mcp.tool()
    async def request_approval(
        action: Annotated[str, Field(description="Action name, e.g. execute_command")],
        summary: Annotated[str, Field(description="What you want to do and why")],
        details: Annotated[
            dict[str, Any] | None, Field(description="Command or arguments for the operator")
        ] = None,
        ttl_seconds: Annotated[int | None, Field(description="Approval lifetime")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Request operator approval, or auto-approve when your policy allows it."""
        ops = await get_ops(ctx)
        elicited: bool | None = None
        if not await _is_auto_approved(ops) and _client_supports(ctx, "elicitation"):
            try:
                decision = await asyncio.wait_for(
                    ctx.elicit(
                        message=(
                            f"ServerMind approval requested: {summary}\n"
                            f"Action: {action}\nApprove this action?"
                        ),
                        schema=ApprovalDecision,
                    ),
                    timeout=120.0,
                )
                if decision.action == "accept":
                    elicited = bool(decision.data.approve)
                elif decision.action == "decline":
                    elicited = False
            except Exception:
                # Clients without elicitation support fall back to the operator queue.
                elicited = None
        return await _run(
            ctx,
            lambda: ops.request_approval(
                action=action,
                summary=summary,
                details=details,
                ttl_seconds=ttl_seconds,
                elicited_approval=elicited,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def check_approval(
        approval_id: Annotated[str, Field(description="Approval id")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Check the status of an approval request you created."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.check_approval(approval_id=approval_id))

    # ------------------------------------------------------------------
    # Context
    # ------------------------------------------------------------------
    @mcp.tool()
    async def set_workspace_context(
        label: Annotated[str | None, Field(description="Short workspace label")] = None,
        task: Annotated[str | None, Field(description="Current task")] = None,
        notes: Annotated[str | None, Field(description="Findings and next steps")] = None,
        meta: Annotated[dict[str, Any] | None, Field(description="Structured metadata")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Persist context so stateless calls and the next agent can continue your work."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.set_workspace_context(
                label=label, task=task, notes=notes, meta=meta
            ),
        )

    @mcp.tool()
    async def get_workspace_context(ctx: Context) -> dict[str, Any]:
        """Read your persisted workspace context."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.get_workspace_context)

    @mcp.tool()
    async def clear_workspace_context(ctx: Context) -> dict[str, Any]:
        """Delete your persisted workspace context."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.clear_workspace_context)

    # ------------------------------------------------------------------
    # Observability
    # ------------------------------------------------------------------
    @mcp.tool()
    async def list_traces(
        limit: Annotated[int, Field(description="Maximum traces to return")] = 20,
        component: Annotated[str | None, Field(description="http, mcp, ssh, or workflow")] = None,
        status: Annotated[str | None, Field(description="OK or ERROR")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """List recent traces with duration, status, and correlation id."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.list_traces(limit=limit, component=component, status=status),
        )

    @mcp.tool()
    async def get_trace(
        trace_id: Annotated[str, Field(description="Trace id from list_traces")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Return every span in one trace as an ordered waterfall."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_trace(trace_id=trace_id))

    @mcp.tool()
    async def search_correlation(
        correlation_id: Annotated[str, Field(description="Correlation id to follow")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Follow one correlation id across audit, commands, leases, workflows, and spans."""
        ops = await get_ops(ctx)
        return await _run(
            ctx, lambda: ops.search_correlation(correlation_id=correlation_id)
        )

    @mcp.tool()
    async def tail_server_logs(
        lease_id: Annotated[str, Field(description="Active lease id with observe capability")],
        source: Annotated[str, Field(description="journal, file, or docker")] = "journal",
        lines: Annotated[int, Field(description="Number of lines to read")] = 200,
        unit: Annotated[str | None, Field(description="systemd unit for journal source")] = None,
        path: Annotated[str | None, Field(description="Log file path for file source")] = None,
        container: Annotated[str | None, Field(description="Container name for docker source")] = None,
        grep: Annotated[str | None, Field(description="Case-insensitive filter")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read recent logs on a leased server without leaving the gateway."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.tail_server_logs(
                lease_id=lease_id,
                source=source,
                lines=lines,
                unit=unit,
                path=path,
                container=container,
                grep=grep,
            ),
        )

    # ------------------------------------------------------------------
    # Deployments
    # ------------------------------------------------------------------
    @mcp.tool()
    async def list_deploy_targets(ctx: Context) -> dict[str, Any]:
        """List deployment targets the operator has enabled for agent deployment."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_deploy_targets)

    @mcp.tool()
    async def preview_deployment(
        target: Annotated[str, Field(description="Deployment target id or name")],
        release_id: Annotated[str, Field(description="Release id from list_releases")],
        channel: Annotated[str | None, Field(description="Release channel")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Validate a target and release and return the phases without executing."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.preview_deployment(
                target=target, release_id=release_id, channel=channel
            ),
        )

    @mcp.tool()
    async def start_deployment(
        target: Annotated[str, Field(description="Deployment target id or name")],
        release_id: Annotated[str, Field(description="Release id from list_releases")],
        channel: Annotated[str | None, Field(description="Release channel")] = None,
        dry_run: Annotated[bool, Field(description="Plan without remote changes")] = False,
        approval_id: Annotated[str | None, Field(description="Approved deployment approval id")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Start a deployment; requires a deploy-capable lease and an enabled target."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.start_deployment(
                target=target,
                release_id=release_id,
                channel=channel,
                dry_run=dry_run,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def get_deployment(
        run_id: Annotated[str, Field(description="Deployment run id")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read a deployment run's phase timeline, health results, and failures."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.get_deployment(run_id=run_id))

    @mcp.tool()
    async def list_releases(
        target: Annotated[str, Field(description="Deployment target id or name")],
        limit: Annotated[int, Field(description="Releases to return", ge=1, le=100)] = 25,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """List retained releases for a deployment target."""
        ops = await get_ops(ctx)
        return await _run(ctx, lambda: ops.list_releases(target=target, limit=limit))

    @mcp.tool()
    async def rollback_deployment(
        target: Annotated[str, Field(description="Deployment target id or name")],
        release_id: Annotated[str | None, Field(description="Retained release to restore")] = None,
        channel: Annotated[str | None, Field(description="Release channel")] = None,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Roll back to a retained release after the same lease and grant checks."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.rollback_deployment(
                target=target,
                release_id=release_id,
                channel=channel,
                idempotency_key=idempotency_key,
            ),
        )

    # ------------------------------------------------------------------
    # Federation
    # ------------------------------------------------------------------
    @mcp.tool()
    async def list_workflows(ctx: Context) -> dict[str, Any]:
        """List published automation workflows."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_workflows)

    @mcp.tool()
    async def run_workflow(
        workflow_id: Annotated[str, Field(description="Workflow id from list_workflows")],
        lease_id: Annotated[str, Field(description="Active lease id for the target server")],
        variables: Annotated[dict[str, Any] | None, Field(description="Workflow inputs")] = None,
        dry_run: Annotated[bool, Field(description="Plan without side effects")] = True,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Start a published workflow using an active lease on the target server."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.run_workflow(
                workflow_id=workflow_id,
                lease_id=lease_id,
                variables=variables,
                dry_run=dry_run,
                idempotency_key=idempotency_key,
            ),
        )

    @mcp.tool()
    async def list_gateways(ctx: Context) -> dict[str, Any]:
        """List the local gateway and operator-approved peer gateways."""
        ops = await get_ops(ctx)
        return await _run(ctx, ops.list_gateways)

    @mcp.tool()
    async def call_peer_tool(
        peer: Annotated[str, Field(description="Peer name from list_gateways")],
        tool: Annotated[str, Field(description="Tool name on the peer")],
        arguments: Annotated[dict[str, Any] | None, Field(description="Tool arguments")] = None,
        dry_run: Annotated[bool, Field(description="Check policy without calling the peer")] = False,
        idempotency_key: Annotated[str | None, Field(description="Safe retry key")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Call an allowlisted tool on an approved peer ServerMind gateway."""
        ops = await get_ops(ctx)
        return await _run(
            ctx,
            lambda: ops.call_peer_tool(
                peer=peer,
                tool=tool,
                arguments=arguments,
                dry_run=dry_run,
                idempotency_key=idempotency_key,
            ),
        )


def register_resources(
    mcp: FastMCP, get_resource_ops: Callable[[], Awaitable[Any]]
) -> None:
    @mcp.resource(
        "servermind://capabilities",
        name="Agent capabilities",
        description="The calling agent's profile, scopes, tools, limits, and guidance.",
    )
    async def capabilities_resource() -> str:
        ops = await get_resource_ops()
        try:
            return _text(await ops.get_capabilities())
        except AppError as exc:
            return error_json(exc)

    @mcp.resource(
        "servermind://inventory",
        name="Server inventory",
        description="Published servers, availability, and unpublished profiles.",
    )
    async def inventory_resource() -> str:
        ops = await get_resource_ops()
        try:
            return _text(await ops.list_servers())
        except AppError as exc:
            return error_json(exc)

    @mcp.resource(
        "servermind://leases",
        name="My leases",
        description="Every lease owned by the calling agent.",
    )
    async def leases_resource() -> str:
        ops = await get_resource_ops()
        try:
            return _text(await ops.list_my_leases())
        except AppError as exc:
            return error_json(exc)

    @mcp.resource(
        "servermind://lease-queue",
        name="My lease queue",
        description="The calling agent's waiting entries with position and estimate.",
    )
    async def queue_resource() -> str:
        ops = await get_resource_ops()
        try:
            return _text(await ops.list_lease_queue())
        except AppError as exc:
            return error_json(exc)

    @mcp.resource(
        "servermind://reservations",
        name="My reservations",
        description="Scheduled and active lease reservations for the calling agent.",
    )
    async def reservations_resource() -> str:
        ops = await get_resource_ops()
        try:
            return _text(await ops.list_reservations())
        except AppError as exc:
            return error_json(exc)

    @mcp.resource(
        "servermind://audit/recent",
        name="Recent audit",
        description="The calling agent's recent audit events.",
    )
    async def audit_resource() -> str:
        ops = await get_resource_ops()
        try:
            return _text(await ops.read_logs(limit=50))
        except AppError as exc:
            return error_json(exc)

    @mcp.resource(
        "servermind://errors",
        name="Error catalogue",
        description="Machine-readable error codes with remediation hints.",
    )
    async def errors_resource() -> str:
        return _text(public_error_catalogue())

    @mcp.resource(
        "servermind://tool-catalog",
        name="Tool catalogue",
        description="Every tool contract with versions, scopes, and output schemas.",
    )
    async def catalog_resource() -> str:
        return _text(public_tool_catalog())

    @mcp.resource(
        "servermind://runbooks",
        name="Runbooks",
        description="Built-in guided runbooks for common operations.",
    )
    async def runbooks_resource() -> str:
        return _text(RUNBOOKS)

    @mcp.resource(
        "servermind://release-notes",
        name="Release notes",
        description="Capabilities added in the current ServerMind release.",
    )
    async def release_notes_resource() -> str:
        return _text(
            {
                "version": "2.1.0",
                "highlights": [
                    "Role profiles and capability discovery",
                    "Typed output contracts and tool versioning",
                    "Idempotent mutations and dry runs",
                    "Command risk analysis and approval gates",
                    "Read-only file inspection and directory sync",
                    "Agent-scoped tunnels with automatic teardown",
                    "Allowlisted service control",
                    "Workspace context for stateless clients",
                    "Peer gateway federation",
                ],
            }
        )


def register_prompts(mcp: FastMCP) -> None:
    @mcp.prompt(name="safe_deployment")
    def safe_deployment(target: str = "the leased server") -> str:
        return (
            f"Prepare a safe deployment to {target}. Start with get_capabilities and "
            "set_workspace_context. Use dry_run on every mutating step, upload an immutable "
            "artifact, verify it, stage it into a new release path, and never overwrite the live "
            "directory. Verify health and record the exact commands in your context."
        )

    @mcp.prompt(name="incident_triage")
    def incident_triage(symptom: str = "an unexplained outage") -> str:
        return (
            f"Triage {symptom}. Claim the affected server, capture stats and recent logs, and "
            "explain any recovery command before running it. Prefer the least invasive action. "
            "Write findings and next steps into set_workspace_context."
        )

    @mcp.prompt(name="server_health_check")
    def server_health_check(target: str = "the leased server") -> str:
        return (
            f"Run a structured health check on {target}: disk, memory, load, failed services, "
            "recent errors, and certificate or key expiry where relevant. Report findings with "
            "evidence and do not change anything unless asked."
        )

    @mcp.prompt(name="lease_handoff")
    def lease_handoff(next_agent: str = "the next agent") -> str:
        return (
            f"Prepare a handoff for {next_agent}. Summarise completed work, open questions, "
            "exact next steps, and any tunnels or leases that must be closed. Store it with "
            "set_workspace_context, then release the lease."
        )

    @mcp.prompt(name="file_sync")
    def file_sync(local_path: str, remote_path: str) -> str:
        return (
            f"Synchronise {local_path} to {remote_path}. First call sync_directory with "
            "dry_run=true, review the plan and deletions, then run it with checksum=true. "
            "Never enable delete_extra unless the operator explicitly asked for it."
        )

    @mcp.prompt(name="review_command")
    def review_command(command: str) -> str:
        return (
            f"Review this command before execution: {command}. Call explain_command, identify "
            "destructive or privilege signals, propose a safer alternative if one exists, and "
            "state whether operator approval is required."
        )


def register_custom_mcp_tools(mcp: FastMCP, get_ops: OpsFactory) -> None:
    """Expose plugin-registered tools on the live MCP server (DEV-08)."""
    from servermind.mcp.custom import list_custom_tools

    for spec in list_custom_tools():
        name = spec["name"]
        summary = spec["summary"]

        def make_tool(tool_name: str, tool_summary: str):
            async def custom_tool(
                arguments: Annotated[
                    dict[str, Any] | None, Field(description="Tool arguments")
                ] = None,
                *,
                ctx: Context,
            ) -> dict[str, Any]:
                ops = await get_ops(ctx)
                return await _run(
                    ctx,
                    lambda: ops.call_custom_tool(tool_name, arguments or {}),
                )

            custom_tool.__name__ = tool_name
            custom_tool.__doc__ = tool_summary
            return custom_tool

        mcp.add_tool(make_tool(name, summary), name=name, description=summary)


def build_http_mcp(app_state: Any) -> FastMCP:
    """Build the Streamable HTTP MCP server mounted by FastAPI."""
    mcp = FastMCP(
        name="servermind",
        instructions=BASE_INSTRUCTIONS,
        stateless_http=True,
        json_response=False,
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "127.0.0.1",
                "127.0.0.1:*",
                "localhost",
                "localhost:*",
                "[::1]",
                "[::1]:*",
                "testserver",
                "testserver:*",
            ],
            allowed_origins=[
                "http://127.0.0.1",
                "http://127.0.0.1:*",
                "http://localhost",
                "http://localhost:*",
                "http://[::1]",
                "http://[::1]:*",
                "http://testserver",
                "app://servermind",
            ],
        ),
    )

    async def get_ops(ctx: Context) -> AgentOperations:
        request = ctx.request_context.request
        agent = getattr(request.state, "agent", None) if request is not None else None
        if agent is None:
            from servermind.core.errors import UnauthorizedError

            raise UnauthorizedError("MCP request has no authenticated agent")
        return app_state.build_agent_operations(agent)

    async def get_resource_ops() -> AgentOperations:
        from servermind.core.errors import UnauthorizedError
        from servermind.mcp.request_context import current_agent

        agent = current_agent()
        if agent is None:
            raise UnauthorizedError("MCP resource request has no authenticated agent")
        return app_state.build_agent_operations(agent)

    register_tools(mcp, get_ops)
    register_custom_mcp_tools(mcp, get_ops)
    register_resources(mcp, get_resource_ops)
    register_prompts(mcp)
    return mcp


def build_stdio_mcp(ops: HttpAgentOperations) -> FastMCP:
    mcp = FastMCP(
        name="servermind",
        instructions=BASE_INSTRUCTIONS,
    )

    async def get_ops(_ctx: Context) -> HttpAgentOperations:
        return ops

    async def get_resource_ops() -> HttpAgentOperations:
        return ops

    register_tools(mcp, get_ops)
    register_custom_mcp_tools(mcp, get_ops)
    register_resources(mcp, get_resource_ops)
    register_prompts(mcp)
    return mcp
