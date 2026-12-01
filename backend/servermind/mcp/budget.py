"""Per-agent concurrency budgets for MCP tool calls."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from servermind.core.errors import ConcurrencyLimitError


class BudgetManager:
    def __init__(self) -> None:
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._limits: dict[str, int] = {}
        self._active: dict[str, int] = {}

    def _semaphore(self, agent_id: str, limit: int) -> asyncio.Semaphore:
        limit = max(1, int(limit))
        if self._semaphores.get(agent_id) is None or self._limits.get(agent_id) != limit:
            self._semaphores[agent_id] = asyncio.Semaphore(limit)
            self._limits[agent_id] = limit
        return self._semaphores[agent_id]

    @asynccontextmanager
    async def slot(self, agent_id: str, limit: int, *, timeout: float = 30.0) -> AsyncIterator[None]:
        semaphore = self._semaphore(agent_id, limit)
        try:
            await asyncio.wait_for(semaphore.acquire(), timeout=timeout)
        except TimeoutError as exc:
            raise ConcurrencyLimitError(
                "The agent already has the maximum number of concurrent calls in flight",
                details={
                    "limit": max(1, int(limit)),
                    "remediation": "Wait for in-flight calls to finish, or request a higher limit.",
                },
            ) from exc
        self._active[agent_id] = self._active.get(agent_id, 0) + 1
        try:
            yield
        finally:
            self._active[agent_id] = max(0, self._active.get(agent_id, 1) - 1)
            semaphore.release()

    def snapshot(self, agent_id: str) -> dict[str, int]:
        return {
            "active_calls": self._active.get(agent_id, 0),
            "limit": self._limits.get(agent_id, 0),
        }

    def snapshot_all(self) -> dict[str, dict[str, int]]:
        return {
            agent_id: {
                "active_calls": self._active.get(agent_id, 0),
                "limit": self._limits.get(agent_id, 0),
            }
            for agent_id in set(self._active) | set(self._limits)
        }

    def reset(self, agent_id: str) -> None:
        self._semaphores.pop(agent_id, None)
        self._limits.pop(agent_id, None)
        self._active.pop(agent_id, None)
