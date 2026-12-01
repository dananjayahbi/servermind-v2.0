"""Keep-alive engine for a live SSH session."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

import paramiko

logger = logging.getLogger(__name__)


class KeepAliveEngine:
    def __init__(
        self,
        connection_id: str,
        client: paramiko.SSHClient,
        *,
        transport_interval_sec: int = 30,
        app_interval_sec: int = 60,
        on_heartbeat: Callable[[str], None] | None = None,
        on_error: Callable[[str, Exception], None] | None = None,
    ) -> None:
        self._connection_id = connection_id
        self._client = client
        self._transport_interval = transport_interval_sec
        self._app_interval = app_interval_sec
        self._on_heartbeat = on_heartbeat
        self._on_error = on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        transport = self._client.get_transport()
        if transport:
            transport.set_keepalive(self._transport_interval)
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name=f"sm-keepalive-{self._connection_id[:8]}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    def _run(self) -> None:
        last_app_ping = time.monotonic()
        while not self._stop.wait(timeout=1.0):
            if time.monotonic() - last_app_ping < self._app_interval:
                continue
            try:
                transport = self._client.get_transport()
                if not transport or not transport.is_active():
                    raise ConnectionError("SSH transport is inactive")
                _stdin, stdout, _stderr = self._client.exec_command("true", timeout=10)
                stdout.channel.recv_exit_status()
                last_app_ping = time.monotonic()
                if self._on_heartbeat:
                    self._on_heartbeat(datetime.now(UTC).isoformat())
            except Exception as exc:
                logger.warning("Keep-alive failed for %s: %s", self._connection_id, exc)
                if self._on_error:
                    self._on_error(self._connection_id, exc)
                return
