"""In-process pub/sub event broker.

Background SSH threads publish into an asyncio queue on the server loop. Each
WebSocket subscriber gets its own bounded queue so one slow browser cannot
delay every other consumer.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Event:
    type: str
    payload: dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "payload": self.payload, "timestamp": self.timestamp}


class EventBroker:
    def __init__(self, queue_size: int = 500) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue[Event]] = set()
        self._lock = threading.Lock()
        self._queue_size = queue_size

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=self._queue_size)
        with self._lock:
            self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        with self._lock:
            self._subscribers.discard(queue)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        """Thread-safe publish."""
        event = Event(event_type, payload)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if threading.current_thread() is threading.main_thread():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                self._deliver(event)
                return

        try:
            loop.call_soon_threadsafe(self._deliver, event)
        except RuntimeError:
            logger.debug("Event loop closed; dropping %s", event_type)

    def _deliver(self, event: Event) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for queue in subscribers:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass


EVENT = {
    "LOG": "log.entry",
    "CONNECTION": "connection.state",
    "PUBLISHED": "published.changed",
    "LEASE": "lease.changed",
    "ACCESS": "access.changed",
    "COMMAND": "command.changed",
    "WORKFLOW": "workflow.changed",
    "UPLOAD": "upload.progress",
    "CONFIG": "config.changed",
    "AGENT": "agent.changed",
    "APPROVAL": "approval.changed",
    "CONTEXT": "context.changed",
    "FEDERATION": "federation.changed",
    "QUEUE": "lease.queue",
    "RESERVATION": "lease.reservation",
    "POOL": "server.pool",
    "BUNDLE": "lease.bundle",
    "DEPLOYMENT": "deployment.changed",
}
