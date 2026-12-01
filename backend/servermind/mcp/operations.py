"""Agent-facing operations shared by the REST API, MCP, and stdio bridge."""

from __future__ import annotations

import asyncio
from typing import Any

from servermind.core.errors import ForbiddenError
from servermind.db.models import Agent
from servermind.services.access import AccessRequestService
from servermind.services.audit import AuditService
from servermind.services.commands import CommandService
from servermind.services.leases import LeaseService
from servermind.services.published import PublishedService
from servermind.services.uploads import UploadService
from servermind.ssh.runtime import SSHRuntime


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
    ) -> None:
        self.agent = agent
        self.published = published
        self.leases = leases
        self.commands = commands
        self.access = access
        self.uploads = uploads
        self.runtime = runtime
        self.audit = audit

    def _scope(self, scope: str) -> None:
        allowed = self.agent.scopes or []
        if scope not in allowed:
            raise ForbiddenError(
                f"The agent key does not have the '{scope}' scope",
                details={"scope": scope},
            )

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    async def list_servers(self) -> dict[str, Any]:
        self._scope("servers:read")
        published = await asyncio.to_thread(self.published.list)
        with_agents = []
        for server in published:
            active = server.get("active_lease")
            mine = bool(active and active.get("agent_id") == self.agent.id)
            with_agents.append(
                {
                    "server_ref": server["alias"],
                    "published_server_id": server["id"],
                    "display_name": server["alias"],
                    "profile_name": server["profile"]["display_name"],
                    "hostname": server["profile"]["hostname"],
                    "username": server["profile"]["username"],
                    "status": server["status"],
                    "available": server["status"] == "AVAILABLE",
                    "leased": server["status"] == "LEASED",
                    "leased_by_me": mine,
                    "my_lease_id": active["id"] if mine else None,
                    "lease_expires_at": active["expires_at"] if active else None,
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
                "status": "NOT_PUBLISHED",
                "request_access": True,
            }
            for profile in profiles
            if profile["id"] not in published_profile_ids
        ]
        return {
            "published_servers": with_agents,
            "unpublished_profiles": unexposed,
            "hint": "Claim an available server with claim_server, or request access for an unpublished profile.",
        }

    async def request_access(
        self,
        *,
        profile_id: str,
        reason: str,
        requested_ttl_seconds: int = 900,
    ) -> dict[str, Any]:
        self._scope("access:request")
        data = await asyncio.to_thread(
            self.access.request,
            self.agent,
            profile_id=profile_id,
            reason=reason,
            requested_ttl=requested_ttl_seconds,
        )
        return {
            **data,
            "message": "The operator must approve this request. Poll list_servers or list_access_requests.",
        }

    async def list_access_requests(self) -> dict[str, Any]:
        self._scope("access:request")
        rows = await asyncio.to_thread(self.access.list, agent_id=self.agent.id)
        return {"requests": rows}

    # ------------------------------------------------------------------
    # Leases
    # ------------------------------------------------------------------
    async def claim_server(self, *, server: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        self._scope("leases:claim")
        data = await asyncio.to_thread(
            self.leases.claim, self.agent, server=server, ttl_seconds=ttl_seconds
        )
        return {
            **data,
            "message": "Server claimed. Use the returned lease_id for commands, uploads, and stats.",
        }

    async def renew_lease(self, *, lease_id: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        self._scope("leases:claim")
        return await asyncio.to_thread(self.leases.renew, self.agent, lease_id, ttl_seconds)

    async def release_lease(self, *, lease_id: str) -> dict[str, Any]:
        self._scope("leases:release")
        return await asyncio.to_thread(self.leases.release, self.agent, lease_id)

    async def get_lease_status(self, *, lease_id: str) -> dict[str, Any]:
        self._scope("leases:claim")
        data = await asyncio.to_thread(self.leases.require, self.agent, lease_id, extend=False)
        return data

    async def list_my_leases(self) -> dict[str, Any]:
        self._scope("leases:claim")
        rows = await asyncio.to_thread(self.leases.list, agent_id=self.agent.id)
        return {"leases": rows}

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    async def execute_command(
        self, *, lease_id: str, command: str, timeout_sec: int | None = None
    ) -> dict[str, Any]:
        self._scope("commands:execute")
        return await asyncio.to_thread(
            self.commands.execute_agent,
            agent=self.agent,
            lease_id=lease_id,
            command=command,
            timeout_sec=timeout_sec,
            script=False,
        )

    async def execute_script(
        self, *, lease_id: str, script: str, timeout_sec: int | None = None
    ) -> dict[str, Any]:
        self._scope("commands:execute")
        return await asyncio.to_thread(
            self.commands.execute_agent,
            agent=self.agent,
            lease_id=lease_id,
            command=script,
            timeout_sec=timeout_sec,
            script=True,
        )

    async def upload_file(
        self,
        *,
        lease_id: str,
        local_path: str,
        remote_path: str,
    ) -> dict[str, Any]:
        self._scope("files:upload")
        return await asyncio.to_thread(
            self.uploads.upload_agent,
            agent=self.agent,
            lease_id=lease_id,
            local_path=local_path,
            remote_path=remote_path,
        )

    async def get_server_stats(self, *, lease_id: str) -> dict[str, Any]:
        self._scope("stats:read")
        return await asyncio.to_thread(
            self.commands.stats_for_agent, agent=self.agent, lease_id=lease_id
        )

    async def send_terminal_input(
        self, *, lease_id: str, input: str, timeout_sec: int = 60
    ) -> dict[str, Any]:
        self._scope("terminal:input")
        lease = await asyncio.to_thread(self.leases.require, self.agent, lease_id)
        connection = self.runtime.require(lease["connection_id"])
        output, status = await asyncio.to_thread(connection.terminal_send, input, timeout_sec)
        return {
            "lease_id": lease_id,
            "status": status,
            "output": output,
            "lease_expires_at": lease["expires_at"],
        }

    async def read_logs(self, *, limit: int = 50) -> dict[str, Any]:
        self._scope("logs:read")
        data = await asyncio.to_thread(
            self.audit.query, limit=max(1, min(limit, 500)), agent_id=self.agent.id
        )
        return data
