"""Reconnection policy with exponential backoff and jitter."""

from __future__ import annotations

import logging
import random
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)


class ReconnectPolicy:
    def __init__(
        self,
        connection_id: str,
        reconnect_fn: Callable[[], bool],
        *,
        base_delay_sec: int = 5,
        max_interval_sec: int = 120,
        max_attempts: int | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_success: Callable[[], None] | None = None,
        on_fault: Callable[[], None] | None = None,
    ) -> None:
        self._connection_id = connection_id
        self._reconnect_fn = reconnect_fn
        self._base_delay = base_delay_sec
        self._max_interval = max_interval_sec
        self._max_attempts = max_attempts
        self._on_attempt = on_attempt
        self._on_success = on_success
        self._on_fault = on_fault
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name=f"sm-reconnect-{self._connection_id[:8]}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=8)

    def _run(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            attempt += 1
            if self._max_attempts is not None and attempt > self._max_attempts:
                if self._on_fault:
                    self._on_fault()
                return
            if self._on_attempt:
                self._on_attempt(attempt)
            try:
                if self._reconnect_fn():
                    if self._on_success:
                        self._on_success()
                    return
            except Exception as exc:
                logger.warning("Reconnect attempt %d failed: %s", attempt, exc)
            delay = min(self._base_delay * (2 ** (attempt - 1)), self._max_interval)
            jitter = random.uniform(0, delay * 0.25)
            if self._stop.wait(delay + jitter):
                return
