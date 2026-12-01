"""HTTP client used by the stdio MCP bridge.

Every call is forwarded to the backend's generic agent operation endpoint so the
stdio bridge and the Streamable HTTP transport share exactly the same policy,
approval, idempotency, and response shaping.
"""

from __future__ import annotations

from typing import Any

import httpx

from servermind.core.errors import AppError, UnauthorizedError, UnavailableError


class RemoteToolError(AppError):
    code = "REMOTE_TOOL_ERROR"


class HttpAgentOperations:
    def __init__(self, base_url: str, api_key: str, *, timeout: float = 3600.0) -> None:
        self._base = base_url.rstrip("/") + "/api/v1"
        self._client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(timeout, connect=15.0),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        url = f"{self._base}/{path.lstrip('/')}"
        try:
            response = await self._client.request(method, url, **kwargs)
        except httpx.ConnectError as exc:
            raise UnavailableError(
                f"Cannot reach the ServerMind backend at {self._base}: {exc}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise UnavailableError("The ServerMind backend timed out") from exc
        if response.status_code == 401:
            raise UnauthorizedError("Agent key was rejected by the ServerMind backend")
        if response.status_code >= 400:
            try:
                payload = response.json()
            except Exception:
                payload = {"detail": response.text}
            error = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(error, dict):
                raise RemoteToolError(
                    error.get("message") or "Remote operation failed",
                    code=error.get("code") or "REMOTE_TOOL_ERROR",
                    status_code=response.status_code,
                    details=error.get("details") or {},
                )
            raise RemoteToolError(
                str(payload.get("detail") if isinstance(payload, dict) else payload),
                status_code=response.status_code,
            )
        if response.status_code == 204 or not response.content:
            return {}
        return response.json()

    async def _call(self, method: str, **kwargs: Any) -> dict[str, Any]:
        # Callables such as progress bridges cannot cross the HTTP boundary.
        kwargs.pop("progress", None)
        return await self._request(
            "POST", "/agent/ops", json={"method": method, "args": kwargs}
        )

    # Discovery ---------------------------------------------------------
    async def get_capabilities(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_capabilities", **kwargs)

    async def check_access(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("check_access", **kwargs)

    async def get_tool_catalog(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_tool_catalog", **kwargs)

    async def list_error_codes(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_error_codes", **kwargs)

    async def get_agent_diagnostics(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_agent_diagnostics", **kwargs)

    async def list_servers(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_servers", **kwargs)

    async def request_access(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("request_access", **kwargs)

    async def list_access_requests(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_access_requests", **kwargs)

    # Leases ------------------------------------------------------------
    async def claim_server(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("claim_server", **kwargs)

    async def renew_lease(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("renew_lease", **kwargs)

    async def release_lease(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("release_lease", **kwargs)

    async def get_lease_status(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_lease_status", **kwargs)

    async def list_my_leases(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_my_leases", **kwargs)

    async def heartbeat_lease(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("heartbeat_lease", **kwargs)

    async def join_lease_queue(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("join_lease_queue", **kwargs)

    async def list_lease_queue(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_lease_queue", **kwargs)

    async def cancel_queue_entry(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("cancel_queue_entry", **kwargs)

    async def claim_lease_bundle(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("claim_lease_bundle", **kwargs)

    async def release_lease_bundle(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("release_lease_bundle", **kwargs)

    async def reserve_server(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("reserve_server", **kwargs)

    async def list_reservations(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_reservations", **kwargs)

    async def cancel_reservation(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("cancel_reservation", **kwargs)

    async def request_lease_handoff(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("request_lease_handoff", **kwargs)

    async def complete_lease_handoff(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("complete_lease_handoff", **kwargs)

    async def get_lease_analytics(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_lease_analytics", **kwargs)

    async def list_server_pools(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_server_pools", **kwargs)

    async def get_fleet_health(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_fleet_health", **kwargs)

    async def list_server_groups(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_server_groups", **kwargs)

    async def get_server_runbooks(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_server_runbooks", **kwargs)

    async def list_workflows(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_workflows", **kwargs)

    async def run_workflow(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("run_workflow", **kwargs)

    # Deployments -------------------------------------------------------
    async def list_deploy_targets(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_deploy_targets", **kwargs)

    async def preview_deployment(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("preview_deployment", **kwargs)

    async def start_deployment(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("start_deployment", **kwargs)

    async def get_deployment(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_deployment", **kwargs)

    async def list_releases(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_releases", **kwargs)

    async def rollback_deployment(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("rollback_deployment", **kwargs)

    # Commands ----------------------------------------------------------
    async def execute_command(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("execute_command", **kwargs)

    async def execute_script(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("execute_script", **kwargs)

    async def explain_command(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("explain_command", **kwargs)

    async def batch_execute(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("batch_execute", **kwargs)

    # Files -------------------------------------------------------------
    async def file_list(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("file_list", **kwargs)

    async def file_stat(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("file_stat", **kwargs)

    async def file_read(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("file_read", **kwargs)

    async def file_search(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("file_search", **kwargs)

    async def upload_file(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("upload_file", **kwargs)

    async def sync_directory(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("sync_directory", **kwargs)

    # Tunnels -----------------------------------------------------------
    async def start_tunnel(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("start_tunnel", **kwargs)

    async def list_tunnels(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_tunnels", **kwargs)

    async def stop_tunnel(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("stop_tunnel", **kwargs)

    # Services ----------------------------------------------------------
    async def service_action(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("service_action", **kwargs)

    # Terminal, stats, logs ---------------------------------------------
    async def send_terminal_input(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("send_terminal_input", **kwargs)

    async def get_server_stats(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_server_stats", **kwargs)

    async def read_logs(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("read_logs", **kwargs)

    # Approvals ---------------------------------------------------------
    async def request_approval(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("request_approval", **kwargs)

    async def check_approval(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("check_approval", **kwargs)

    # Context -----------------------------------------------------------
    async def set_workspace_context(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("set_workspace_context", **kwargs)

    async def get_workspace_context(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("get_workspace_context", **kwargs)

    async def clear_workspace_context(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("clear_workspace_context", **kwargs)

    # Federation --------------------------------------------------------
    async def list_gateways(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("list_gateways", **kwargs)

    async def call_peer_tool(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("call_peer_tool", **kwargs)
