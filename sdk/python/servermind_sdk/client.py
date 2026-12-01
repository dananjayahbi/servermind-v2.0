"""Official Python client for the ServerMind operator and agent APIs."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Iterator
from typing import Any

import httpx

from .errors import ServerMindError, TransportError, error_from_response

DEFAULT_URL = "http://127.0.0.1:47831"


class ServerMindClient:
    """Synchronous client with typed errors, retries, and idempotency keys."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        *,
        timeout: float = 30.0,
        retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("SERVERMIND_URL") or DEFAULT_URL).rstrip("/")
        self.token = token or os.environ.get("SERVERMIND_OPERATOR_TOKEN") or None
        self.retries = max(0, retries)
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> ServerMindClient:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------
    def session(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/auth/session", authenticated=False)

    def _ensure_token(self) -> str:
        if not self.token:
            session = self.session()
            self.token = str(session.get("token") or "")
        if not self.token:
            raise ServerMindError("Could not obtain an operator token")
        return self.token

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        idempotency_key: str | None = None,
        authenticated: bool = True,
    ) -> Any:
        headers: dict[str, str] = {"Accept": "application/json"}
        if authenticated:
            headers["Authorization"] = f"Bearer {self._ensure_token()}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self._client.request(
                    method, path, params=params, json=json, headers=headers
                )
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt >= self.retries:
                    raise TransportError(str(exc), retryable=True) from exc
                time.sleep(min(4.0, 0.5 * (2**attempt)))
                continue
            if response.status_code in {429, 500, 502, 503, 504} and attempt < self.retries:
                time.sleep(min(4.0, 0.5 * (2**attempt)))
                continue
            if response.status_code == 204:
                return None
            try:
                payload = response.json()
            except ValueError:
                payload = {"error": {"code": f"HTTP_{response.status_code}", "message": response.text}}
            if response.status_code >= 400:
                raise error_from_response(response.status_code, payload)
            return payload
        raise TransportError(str(last_error or "request failed"), retryable=True)

    def _get(self, path: str, **params: Any) -> Any:
        return self._request("GET", path, params={k: v for k, v in params.items() if v is not None})

    def _post(self, path: str, body: Any = None, *, idempotency_key: str | None = None) -> Any:
        return self._request("POST", path, json=body, idempotency_key=idempotency_key)

    # ------------------------------------------------------------------
    # Identity, health, analytics
    # ------------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/health", authenticated=False)

    def analytics(self) -> dict[str, Any]:
        return self._get("/api/v1/analytics/summary")

    def settings(self) -> dict[str, Any]:
        return self._get("/api/v1/settings")

    def update_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", "/api/v1/settings", json=values)

    # ------------------------------------------------------------------
    # Profiles and published servers
    # ------------------------------------------------------------------
    def list_profiles(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/profiles")

    def create_profile(self, payload: dict[str, Any], *, idempotency_key: str | None = None) -> dict[str, Any]:
        return self._post("/api/v1/profiles", payload, idempotency_key=idempotency_key)

    def list_published(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/servers/published")

    def publish_server(self, payload: dict[str, Any], *, idempotency_key: str | None = None) -> dict[str, Any]:
        return self._post("/api/v1/servers/published", payload, idempotency_key=idempotency_key)

    # ------------------------------------------------------------------
    # Agents
    # ------------------------------------------------------------------
    def list_agents(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/agents")

    def create_agent(self, payload: dict[str, Any], *, idempotency_key: str | None = None) -> dict[str, Any]:
        return self._post("/api/v1/agents", payload, idempotency_key=idempotency_key)

    def revoke_agent(self, agent_id: str) -> dict[str, Any]:
        return self._post(f"/api/v1/agents/{agent_id}/revoke")

    # ------------------------------------------------------------------
    # Leases
    # ------------------------------------------------------------------
    def list_leases(self, *, status: str | None = None) -> list[dict[str, Any]]:
        return self._get("/api/v1/leases", status=status)

    def claim_lease(
        self,
        server: str,
        *,
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return self._post(
            "/api/v1/leases/claim",
            {
                "server": server,
                "ttl_seconds": ttl_seconds,
                "mode": mode,
                "capabilities": capabilities,
            },
            idempotency_key=idempotency_key,
        )

    def release_lease(self, lease_id: str) -> dict[str, Any]:
        return self._post(f"/api/v1/leases/{lease_id}/release")

    def renew_lease(self, lease_id: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        return self._post(f"/api/v1/leases/{lease_id}/renew", {"ttl_seconds": ttl_seconds})

    def lease_queue(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/leases/queue")

    # ------------------------------------------------------------------
    # Workflows, deployments, observability
    # ------------------------------------------------------------------
    def list_workflows(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/workflows")

    def run_workflow(
        self,
        workflow_id: str,
        *,
        inputs: dict[str, Any] | None = None,
        target: str | None = None,
        dry_run: bool = False,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return self._post(
            f"/api/v1/workflows/{workflow_id}/run",
            {"inputs": inputs or {}, "target": target, "dry_run": dry_run},
            idempotency_key=idempotency_key,
        )

    def list_executions(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        return self._get("/api/v1/workflows/executions", workflow_id=workflow_id)

    def deployment_overview(self) -> dict[str, Any]:
        return self._get("/api/v1/deployments/overview")

    def list_deploy_targets(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/deployments/targets")

    def list_releases(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/deployments/releases")

    def start_deployment(self, payload: dict[str, Any], *, idempotency_key: str | None = None) -> dict[str, Any]:
        return self._post("/api/v1/deployments/run", payload, idempotency_key=idempotency_key)

    def rollback_deployment(self, target_id: str, release_id: str) -> dict[str, Any]:
        return self._post(
            f"/api/v1/deployments/targets/{target_id}/rollback", {"release_id": release_id}
        )

    def traces(self, *, correlation_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return self._get(
            "/api/v1/observability/traces", correlation_id=correlation_id, limit=limit
        )

    # ------------------------------------------------------------------
    # Data platform
    # ------------------------------------------------------------------
    def data_overview(self) -> dict[str, Any]:
        return self._get("/api/v1/data/overview")

    def list_backups(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/data/backups")

    def create_backup(self, *, note: str | None = None) -> dict[str, Any]:
        return self._post("/api/v1/data/backups", {"kind": "sdk", "note": note})

    def list_events(self, *, status: str | None = None) -> list[dict[str, Any]]:
        return self._get("/api/v1/data/events", status=status)

    def list_workspaces(self) -> list[dict[str, Any]]:
        return self._get("/api/v1/data/workspaces")

    def replica_status(self) -> dict[str, Any]:
        return self._get("/api/v1/data/replica")

    # ------------------------------------------------------------------
    # AI-native assistance
    # ------------------------------------------------------------------
    def ai_overview(self) -> dict[str, Any]:
        return self._get("/api/v1/ai/overview")

    def ai_explain(self, command: str) -> dict[str, Any]:
        return self._post("/api/v1/ai/explain", {"command": command})

    def ai_draft_workflow(self, prompt: str, *, save: bool = False) -> dict[str, Any]:
        return self._post("/api/v1/ai/workflows/draft", {"prompt": prompt, "save": save})

    def ai_triage(self, *, hours: int = 24) -> dict[str, Any]:
        return self._get("/api/v1/ai/triage", hours=hours)

    def ai_anomalies(self, *, hours: int = 24) -> dict[str, Any]:
        return self._get("/api/v1/ai/anomalies", hours=hours)

    def ai_search(self, query: str, *, limit: int = 20) -> dict[str, Any]:
        return self._get("/api/v1/ai/search", q=query, limit=limit)

    def ai_deploy_risk(self, release_id: str, target_id: str) -> dict[str, Any]:
        return self._get("/api/v1/ai/deploy-risk", release_id=release_id, target_id=target_id)

    def ai_decisions(self, *, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return self._get("/api/v1/ai/decisions", kind=kind, limit=limit)

    # ------------------------------------------------------------------
    # Pagination helpers
    # ------------------------------------------------------------------
    def iter_pages(
        self, path: str, *, page_size: int = 100, limit: int | None = None, **params: Any
    ) -> Iterator[list[dict[str, Any]]]:
        offset = 0
        fetched = 0
        while True:
            size = page_size if limit is None else min(page_size, max(1, limit - fetched))
            page_params = {**params, "limit": size, "offset": offset}
            page = self._get(path, **page_params)
            if isinstance(page, dict):
                page = page.get("items") or page.get("data") or []
            if not page:
                return
            yield page
            fetched += len(page)
            offset += len(page)
            if len(page) < size or (limit is not None and fetched >= limit):
                return


class AgentClient:
    """Agent-key client for the mirrored `/api/v1/agent/ops` contract."""

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        *,
        timeout: float = 60.0,
        retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("SERVERMIND_URL") or DEFAULT_URL).rstrip("/")
        self.api_key = api_key
        self.retries = max(0, retries)
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> AgentClient:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def call(self, method: str, args: dict[str, Any] | None = None) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self._client.post(
                    "/api/v1/agent/ops", json={"method": method, "args": args or {}}
                )
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt >= self.retries:
                    raise TransportError(str(exc), retryable=True) from exc
                time.sleep(min(4.0, 0.5 * (2**attempt)))
                continue
            if response.status_code in {429, 500, 502, 503, 504} and attempt < self.retries:
                time.sleep(min(4.0, 0.5 * (2**attempt)))
                continue
            try:
                payload = response.json()
            except ValueError:
                payload = {"error": {"code": f"HTTP_{response.status_code}", "message": response.text}}
            if response.status_code >= 400:
                raise error_from_response(response.status_code, payload)
            return payload
        raise TransportError(str(last_error or "request failed"), retryable=True)

    def capabilities(self) -> dict[str, Any]:
        return self.call("get_capabilities")

    def list_servers(self) -> list[dict[str, Any]]:
        return self.call("list_servers").get("servers", [])

    def claim_server(self, server: str, *, ttl_seconds: int = 900) -> dict[str, Any]:
        return self.call("claim_server", {"server": server, "ttl_seconds": ttl_seconds})

    def release_lease(self, lease_id: str) -> dict[str, Any]:
        return self.call("release_lease", {"lease_id": lease_id})

    def execute_command(
        self,
        lease_id: str,
        command: str,
        *,
        dry_run: bool = False,
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        return self.call(
            "execute_command",
            {
                "lease_id": lease_id,
                "command": command,
                "dry_run": dry_run,
                "timeout_sec": timeout_sec,
            },
        )


class AsyncServerMindClient:
    """Async facade over the same contract, using a worker thread."""

    def __init__(self, base_url: str | None = None, token: str | None = None, **kwargs: Any) -> None:
        self._sync = ServerMindClient(base_url, token, **kwargs)

    async def close(self) -> None:
        await asyncio.to_thread(self._sync.close)

    async def __aenter__(self) -> AsyncServerMindClient:
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.close()

    async def _call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(getattr(self._sync, name), *args, **kwargs)

    async def health(self) -> dict[str, Any]:
        return await self._call("health")

    async def analytics(self) -> dict[str, Any]:
        return await self._call("analytics")

    async def list_profiles(self) -> list[dict[str, Any]]:
        return await self._call("list_profiles")

    async def list_published(self) -> list[dict[str, Any]]:
        return await self._call("list_published")

    async def list_agents(self) -> list[dict[str, Any]]:
        return await self._call("list_agents")

    async def list_leases(self, **kwargs: Any) -> list[dict[str, Any]]:
        return await self._call("list_leases", **kwargs)

    async def claim_lease(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return await self._call("claim_lease", *args, **kwargs)

    async def release_lease(self, lease_id: str) -> dict[str, Any]:
        return await self._call("release_lease", lease_id)

    async def list_workflows(self) -> list[dict[str, Any]]:
        return await self._call("list_workflows")

    async def run_workflow(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return await self._call("run_workflow", *args, **kwargs)

    async def deployment_overview(self) -> dict[str, Any]:
        return await self._call("deployment_overview")

    async def data_overview(self) -> dict[str, Any]:
        return await self._call("data_overview")

    async def ai_overview(self) -> dict[str, Any]:
        return await self._call("ai_overview")

    async def ai_triage(self, **kwargs: Any) -> dict[str, Any]:
        return await self._call("ai_triage", **kwargs)

    async def ai_draft_workflow(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return await self._call("ai_draft_workflow", *args, **kwargs)
