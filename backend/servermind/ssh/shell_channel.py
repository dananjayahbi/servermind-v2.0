"""Persistent PTY shell channel with safe output buffering."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

import paramiko

logger = logging.getLogger(__name__)

_SENTINEL = "__SM_DONE_"


class ShellChannel:
    def __init__(self, client: paramiko.SSHClient) -> None:
        self._client = client
        self._channel: paramiko.Channel | None = None
        self._lock = threading.RLock()
        self._send_lock = threading.RLock()
        self._callbacks: list[Callable[[str], None]] = []
        self._cb_lock = threading.Lock()
        self._reader: threading.Thread | None = None
        self._running = False
        self._buffer = ""
        self._buffer_lock = threading.Condition()
        self._max_buffer = 2 * 1024 * 1024

    def add_output_callback(self, callback: Callable[[str], None]) -> None:
        with self._cb_lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def remove_output_callback(self, callback: Callable[[str], None]) -> None:
        with self._cb_lock:
            self._callbacks = [cb for cb in self._callbacks if cb is not callback]

    def open(self, *, suppress_echo: bool = True, term: str = "xterm-256color") -> None:
        with self._lock:
            if self._channel and not self._channel.closed:
                return
            transport = self._client.get_transport()
            if not transport or not transport.is_active():
                raise RuntimeError("SSH transport is not active")
            self._channel = self._client.invoke_shell(term=term, width=220, height=50)
            self._channel.setblocking(False)
            self._running = True
            self._start_reader_locked()
            if suppress_echo:
                time.sleep(0.35)
                self._clear_buffer()
                setup = (
                    b"stty -echo 2>/dev/null; "
                    b"export PS1='' PS2='' PS3='' PS4='' PROMPT_COMMAND='' "
                    b"HISTCONTROL=ignoreboth\n"
                )
                self._channel.sendall(setup)
                time.sleep(0.35)
                self._clear_buffer()
            else:
                time.sleep(0.15)

    def _start_reader_locked(self) -> None:
        if self._reader and self._reader.is_alive():
            return
        self._reader = threading.Thread(
            target=self._reader_loop, name="sm-shell-reader", daemon=True
        )
        self._reader.start()

    def _reader_loop(self) -> None:
        while self._running:
            channel = self._channel
            if channel is None or channel.closed:
                break
            try:
                if not channel.recv_ready():
                    time.sleep(0.015)
                    continue
                data = channel.recv(8192)
                if not data:
                    break
                chunk = data.decode("utf-8", errors="replace")
                with self._buffer_lock:
                    self._buffer += chunk
                    if len(self._buffer) > self._max_buffer:
                        self._buffer = self._buffer[-self._max_buffer :]
                    self._buffer_lock.notify_all()
                with self._cb_lock:
                    callbacks = list(self._callbacks)
                for callback in callbacks:
                    try:
                        callback(chunk)
                    except Exception:
                        logger.exception("Shell callback error")
            except OSError:
                break
            except Exception:
                logger.debug("Shell reader non-fatal exception", exc_info=True)
                time.sleep(0.05)
        self._running = False

    def _clear_buffer(self) -> None:
        with self._buffer_lock:
            self._buffer = ""

    def is_open(self) -> bool:
        return bool(self._channel and not self._channel.closed)

    def send_input(self, data: bytes) -> None:
        with self._lock:
            if not self.is_open():
                raise RuntimeError("Shell channel is not open")
            self._channel.sendall(data)

    def send_line(self, text: str) -> None:
        self.send_input((text.rstrip("\n") + "\n").encode())

    def send_command(self, text: str, *, timeout_sec: int = 60) -> tuple[str, str]:
        """Send a command and return (output, status)."""
        sentinel = f"{_SENTINEL}{int(time.time() * 1000)}__"
        with self._send_lock:
            with self._buffer_lock:
                start = len(self._buffer)
            self.send_line(text)
            self.send_line(f"echo {sentinel}")
            deadline = time.monotonic() + timeout_sec
            status = "TIMED_OUT"
            pos = -1
            while time.monotonic() < deadline:
                with self._buffer_lock:
                    window = self._buffer[start:]
                    found = window.find(sentinel)
                    if found >= 0:
                        pos = start + found
                        status = "COMPLETED"
                        break
                    self._buffer_lock.wait(timeout=0.15)
            with self._buffer_lock:
                output = self._buffer[start:pos] if pos >= 0 else self._buffer[start:]
            output = output.replace(sentinel, "")
            return output.strip(), status

    def resize(self, cols: int, rows: int) -> None:
        with self._lock:
            if not self.is_open():
                return
            try:
                self._channel.resize_pty(width=max(1, cols), height=max(1, rows))
            except Exception:
                pass

    def close(self) -> None:
        self._running = False
        with self._lock:
            if self._channel and not self._channel.closed:
                try:
                    self._channel.close()
                except Exception:
                    pass
                self._channel = None
        if self._reader and self._reader.is_alive():
            self._reader.join(timeout=2)
