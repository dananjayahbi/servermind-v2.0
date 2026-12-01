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
        self._persister: Any | None = None
        self._filters: dict[asyncio.Queue[Event], set[str] | None] = {}
        self._delivered = 0
        self._dropped = 0
        self._failed = 0

    def set_persister(self, callback: Any | None) -> None:
        """Register the DAT-02 outbox sink (called for every published event)."""
        self._persister = callback

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, topics: set[str] | None = None) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=self._queue_size)
        with self._lock:
            self._subscribers.add(queue)
            self._filters[queue] = set(topics) if topics else None
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        with self._lock:
            self._subscribers.discard(queue)
            self._filters.pop(queue, None)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "subscribers": len(self._subscribers),
                "delivered": self._delivered,
                "dropped": self._dropped,
                "failed": self._failed,
                "queue_size": self._queue_size,
                "filters": [
                    sorted(value) if value else ["*"]
                    for value in self._filters.values()
                ],
            }

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        """Thread-safe publish."""
        event = Event(event_type, payload)
        persister = self._persister
        if persister is not None:
            try:
                persister(event)
            except Exception:
                logger.debug("Outbox persister rejected %s", event_type, exc_info=True)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if threading.current_thread() is threading.main_thread():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                self.publish_local(event_type, payload)
                return

        try:
            loop.call_soon_threadsafe(self._deliver, event)
        except RuntimeError:
            logger.debug("Event loop closed; dropping %s", event_type)

    def publish_local(self, event_type: str, payload: dict[str, Any]) -> bool:
        """Deliver synchronously. A delivery failure is counted, never raised."""
        try:
            self._deliver(Event(event_type, payload))
            return True
        except Exception:
            with self._lock:
                self._failed += 1
            logger.warning("Event delivery failed for %s", event_type, exc_info=True)
            return False

    def _deliver(self, event: Event) -> None:
        with self._lock:
            subscribers = [
                (queue, self._filters.get(queue))
                for queue in self._subscribers
            ]
        for queue, topics in subscribers:
            if topics is not None and event.type not in topics:
                continue
            if queue.full():
                try:
                    queue.get_nowait()
                    self._dropped += 1
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
                self._delivered += 1
            except asyncio.QueueFull:
                self._dropped += 1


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
