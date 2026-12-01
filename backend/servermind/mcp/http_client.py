"""HTTP client used by the stdio MCP bridge."""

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

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    async def list_servers(self) -> dict[str, Any]:
        return await self._request("GET", "/agent/servers")

    async def request_access(
        self, *, profile_id: str, reason: str, requested_ttl_seconds: int = 900
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/agent/access-requests",
            json={
                "profile_id": profile_id,
                "reason": reason,
                "requested_ttl_seconds": requested_ttl_seconds,
            },
        )

    async def list_access_requests(self) -> dict[str, Any]:
        return await self._request("GET", "/agent/access-requests")

    # ------------------------------------------------------------------
    # Leases
    # ------------------------------------------------------------------
    async def claim_server(self, *, server: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        return await self._request(
            "POST", "/agent/leases", json={"server": server, "ttl_seconds": ttl_seconds}
        )

    async def renew_lease(self, *, lease_id: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        return await self._request(
            "POST", f"/agent/leases/{lease_id}/renew", json={"ttl_seconds": ttl_seconds}
        )

    async def release_lease(self, *, lease_id: str) -> dict[str, Any]:
        return await self._request("DELETE", f"/agent/leases/{lease_id}")

    async def get_lease_status(self, *, lease_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/agent/leases/{lease_id}")

    async def list_my_leases(self) -> dict[str, Any]:
        return await self._request("GET", "/agent/leases")

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    async def execute_command(
        self, *, lease_id: str, command: str, timeout_sec: int | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/agent/leases/{lease_id}/exec",
            json={"command": command, "timeout_sec": timeout_sec},
        )

    async def execute_script(
        self, *, lease_id: str, script: str, timeout_sec: int | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/agent/leases/{lease_id}/script",
            json={"script": script, "timeout_sec": timeout_sec},
        )

    async def upload_file(
        self, *, lease_id: str, local_path: str, remote_path: str
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/agent/leases/{lease_id}/upload",
            json={"local_path": local_path, "remote_path": remote_path},
        )

    async def get_server_stats(self, *, lease_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/agent/leases/{lease_id}/stats")

    async def send_terminal_input(
        self, *, lease_id: str, input: str, timeout_sec: int = 60
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/agent/leases/{lease_id}/terminal",
            json={"input": input, "timeout_sec": timeout_sec},
        )

    async def read_logs(self, *, limit: int = 50) -> dict[str, Any]:
        return await self._request("GET", "/agent/logs", params={"limit": limit})
