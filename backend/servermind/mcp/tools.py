"""Shared MCP tool catalogue and registration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field

from servermind.mcp.http_client import HttpAgentOperations
from servermind.mcp.operations import AgentOperations

OpsFactory = Callable[[Context], Awaitable[AgentOperations | HttpAgentOperations]]

DESCRIPTION = """
ServerMind is a local SSH control plane. The human operator publishes servers and
you claim one with an exclusive, time-boxed lease. You cannot publish servers
yourself; use request_server_access to ask the operator.

Workflow:
1. Call list_servers to see published servers and unpublished profiles.
2. If a server is available, call claim_server with its server_ref.
3. Use the returned lease_id for execute_command, execute_script, upload_file,
   get_server_stats, and send_terminal_input.
4. Renew or release the lease explicitly when done. Leases also renew on use and
   expire automatically.

A lease is exclusive. If a server is leased by another agent, claim_server returns
SERVER_BUSY. Never assume access to a server you have not claimed.
""".strip()


def register_tools(mcp: FastMCP, get_ops: OpsFactory) -> None:
    @mcp.tool()
    async def list_servers(ctx: Context) -> dict[str, Any]:
        """List published servers and unpublished profiles.

        Published servers show availability and whether you already hold the lease.
        Unpublished profiles can be requested with request_server_access.
        """
        ops = await get_ops(ctx)
        return await ops.list_servers()

    @mcp.tool()
    async def request_server_access(
        profile_id: Annotated[
            str, Field(description="Profile id from list_servers.unpublished_profiles")
        ],
        reason: Annotated[
            str, Field(description="Why you need this server; shown to the operator")
        ],
        requested_ttl_seconds: Annotated[
            int, Field(description="Desired lease duration in seconds", ge=60, le=86400)
        ] = 900,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Ask the human operator to publish a server profile for agent access.

        This never exposes the server immediately. The request appears in the
        operator console for approval.
        """
        ops = await get_ops(ctx)
        return await ops.request_access(
            profile_id=profile_id,
            reason=reason,
            requested_ttl_seconds=requested_ttl_seconds,
        )

    @mcp.tool()
    async def list_access_requests(ctx: Context) -> dict[str, Any]:
        """List your own access requests and their approval status."""
        ops = await get_ops(ctx)
        return await ops.list_access_requests()

    @mcp.tool()
    async def claim_server(
        server: Annotated[
            str, Field(description="Published server_ref (alias) or published server id")
        ],
        ttl_seconds: Annotated[
            int | None, Field(description="Lease duration in seconds; server default when omitted")
        ] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Acquire an exclusive lease on an available published server.

        Fails with SERVER_BUSY when another agent holds the lease. If you already
        hold it, the existing lease is renewed.
        """
        ops = await get_ops(ctx)
        return await ops.claim_server(server=server, ttl_seconds=ttl_seconds)

    @mcp.tool()
    async def renew_lease(
        lease_id: Annotated[str, Field(description="Lease id returned by claim_server")],
        ttl_seconds: Annotated[int | None, Field(description="New TTL in seconds")] = None,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Extend a lease you own."""
        ops = await get_ops(ctx)
        return await ops.renew_lease(lease_id=lease_id, ttl_seconds=ttl_seconds)

    @mcp.tool()
    async def release_lease(
        lease_id: Annotated[str, Field(description="Lease id to release")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Release a lease early so another agent can use the server."""
        ops = await get_ops(ctx)
        return await ops.release_lease(lease_id=lease_id)

    @mcp.tool()
    async def get_lease_status(
        lease_id: Annotated[str, Field(description="Lease id to inspect")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Return lease state, expiry, server alias, and connection health."""
        ops = await get_ops(ctx)
        return await ops.get_lease_status(lease_id=lease_id)

    @mcp.tool()
    async def list_my_leases(ctx: Context) -> dict[str, Any]:
        """List all leases owned by your agent key."""
        ops = await get_ops(ctx)
        return await ops.list_my_leases()

    @mcp.tool()
    async def execute_command(
        lease_id: Annotated[str, Field(description="Active lease id")],
        command: Annotated[
            str, Field(description="Shell command; pipes and redirects are supported")
        ],
        timeout_sec: Annotated[
            int, Field(description="Command timeout in seconds", ge=1, le=3600)
        ] = 300,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Run one command on the leased server and return stdout, stderr, and exit code.

        Each call runs in a fresh shell. Use execute_script for multi-line scripts.
        Successful use renews the lease's expiry.
        """
        ops = await get_ops(ctx)
        return await ops.execute_command(
            lease_id=lease_id, command=command, timeout_sec=timeout_sec
        )

    @mcp.tool()
    async def execute_script(
        lease_id: Annotated[str, Field(description="Active lease id")],
        script: Annotated[str, Field(description="Multi-line bash script executed in one shell")],
        timeout_sec: Annotated[
            int, Field(description="Script timeout in seconds", ge=1, le=86400)
        ] = 600,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Run a multi-line bash script on the leased server in a single SSH call."""
        ops = await get_ops(ctx)
        return await ops.execute_script(lease_id=lease_id, script=script, timeout_sec=timeout_sec)

    @mcp.tool()
    async def upload_file(
        lease_id: Annotated[str, Field(description="Active lease id")],
        local_path: Annotated[str, Field(description="Absolute path on the ServerMind host")],
        remote_path: Annotated[str, Field(description="Destination path on the remote server")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Upload a local file to the leased server over SFTP.

        local_path must exist on the machine running ServerMind and inside an
        allowed upload root configured by the operator.
        """
        ops = await get_ops(ctx)
        return await ops.upload_file(
            lease_id=lease_id, local_path=local_path, remote_path=remote_path
        )

    @mcp.tool()
    async def get_server_stats(
        lease_id: Annotated[str, Field(description="Active lease id")],
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read CPU, memory, disk, load, uptime, process, and network statistics."""
        ops = await get_ops(ctx)
        return await ops.get_server_stats(lease_id=lease_id)

    @mcp.tool()
    async def send_terminal_input(
        lease_id: Annotated[str, Field(description="Active lease id")],
        input: Annotated[str, Field(description="Line to send to the persistent shell")],
        timeout_sec: Annotated[
            int, Field(description="Seconds to wait for output", ge=1, le=600)
        ] = 60,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Send a line to the leased server's persistent shell and capture output.

        Use this when shell state (current directory, exported variables) matters
        across calls. The shell is private to the lease.
        """
        ops = await get_ops(ctx)
        return await ops.send_terminal_input(
            lease_id=lease_id, input=input, timeout_sec=timeout_sec
        )

    @mcp.tool()
    async def read_logs(
        limit: Annotated[int, Field(description="Maximum entries", ge=1, le=500)] = 50,
        *,
        ctx: Context,
    ) -> dict[str, Any]:
        """Read recent audit events associated with your agent key."""
        ops = await get_ops(ctx)
        return await ops.read_logs(limit=limit)


def build_http_mcp(app_state: Any) -> FastMCP:
    """Build the Streamable HTTP MCP server mounted by FastAPI."""
    mcp = FastMCP(
        name="servermind",
        instructions=DESCRIPTION,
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

    register_tools(mcp, get_ops)
    return mcp


def build_stdio_mcp(ops: HttpAgentOperations) -> FastMCP:
    mcp = FastMCP(
        name="servermind",
        instructions=DESCRIPTION,
    )

    async def get_ops(_ctx: Context) -> HttpAgentOperations:
        return ops

    register_tools(mcp, get_ops)
    return mcp
