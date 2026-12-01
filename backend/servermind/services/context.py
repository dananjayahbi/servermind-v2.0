"""Server-side workspace context for stateless MCP clients."""

from __future__ import annotations

from typing import Any

from servermind.core.events import EVENT, EventBroker
from servermind.db.models import Agent, AgentContext
from servermind.db.session import session_scope


def _iso(value) -> str | None:
    return value.isoformat() if value else None


class ContextService:
    def __init__(self, *, broker: EventBroker) -> None:
        self.broker = broker

    def _public(self, row: AgentContext) -> dict[str, Any]:
        return {
            "agent_id": row.agent_id,
            "label": row.label,
            "task": row.task,
            "notes": row.notes,
            "meta": row.meta or {},
            "updated_at": _iso(row.updated_at),
        }

    def get(self, agent: Agent) -> dict[str, Any] | None:
        with session_scope() as db:
            row = db.get(AgentContext, agent.id)
            return self._public(row) if row else None

    def set(
        self,
        agent: Agent,
        *,
        label: str | None = None,
        task: str | None = None,
        notes: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(AgentContext, agent.id)
            if row is None:
                row = AgentContext(agent_id=agent.id)
                db.add(row)
            if label is not None:
                row.label = label[:160] if label else None
            if task is not None:
                row.task = task[:20000] if task else None
            if notes is not None:
                row.notes = notes[:20000] if notes else None
            if meta is not None:
                row.meta = meta
            db.flush()
            data = self._public(row)
        self.broker.publish(EVENT["CONTEXT"], {"action": "updated", "agent_id": agent.id})
        return data

    def clear(self, agent: Agent) -> bool:
        with session_scope() as db:
            row = db.get(AgentContext, agent.id)
            if row is None:
                return False
            db.delete(row)
        self.broker.publish(EVENT["CONTEXT"], {"action": "cleared", "agent_id": agent.id})
        return True
