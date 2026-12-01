"""Local mock SSH/SFTP fleet for development and tests (DEV-09)."""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
from pathlib import Path
from typing import Any

import paramiko

logger = logging.getLogger(__name__)


class _Server(paramiko.ServerInterface):
    def __init__(self, owner: MockSSHServer) -> None:
        self.owner = owner
        self.command: str | None = None
        self.event = threading.Event()
        self.subsystem = False

    def check_auth_password(self, username: str, password: str) -> int:
        if username == self.owner.username and password == self.owner.password:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_auth_publickey(self, username: str, key: paramiko.PKey) -> int:
        if username == self.owner.username:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def get_allowed_auths(self, username: str) -> str:
        return "password,publickey"

    def check_channel_request(self, kind: str, chanid: int) -> int:
        if kind == "session":
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel: paramiko.Channel, command: bytes) -> bool:
        self.command = command.decode("utf-8", errors="replace")
        self.event.set()
        return True

    def check_channel_subsystem_request(self, channel: paramiko.Channel, name: str) -> bool:
        if name == "sftp":
            transport = channel.get_transport()
            if transport is not None:
                transport.set_subsystem_handler("sftp", paramiko.SFTPServer, _SFTP)
                self.subsystem = True
                return super().check_channel_subsystem_request(channel, name)
        return super().check_channel_subsystem_request(channel, name)


class _SFTP(paramiko.SFTPServerInterface):
    def __init__(self, server: paramiko.ServerInterface, *args: Any, **kwargs: Any) -> None:
        super().__init__(server, *args, **kwargs)
        self.root = server.owner.root.resolve()

    def _path(self, path: str) -> Path:
        candidate = (self.root / path.lstrip("/")).resolve()
        candidate.relative_to(self.root)
        return candidate

    def canonicalize(self, path: str) -> str:
        try:
            return "/" + str(self._path(path).relative_to(self.root)).replace("\\", "/")
        except (ValueError, OSError):
            return "/"

    def list_folder(self, path: str):
        target = self._path(path)
        if not target.is_dir():
            return paramiko.SFTP_NO_SUCH_FILE
        entries = []
        for item in sorted(target.iterdir()):
            attr = paramiko.SFTPAttributes.from_stat(item.stat())
            attr.filename = item.name
            entries.append(attr)
        return entries

    def stat(self, path: str):
        target = self._path(path)
        if not target.exists():
            return paramiko.SFTP_NO_SUCH_FILE
        attr = paramiko.SFTPAttributes.from_stat(target.stat())
        attr.filename = target.name
        return attr

    def lstat(self, path: str):
        return self.stat(path)

    def open(self, path: str, flags: int, attr: paramiko.SFTPAttributes):
        target = self._path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND):
            mode = "ab" if flags & os.O_APPEND else "wb"
            handle = paramiko.SFTPHandle(flags)
            handle.writefile = target.open(mode)
            return handle
        if not target.exists():
            return paramiko.SFTP_NO_SUCH_FILE
        handle = paramiko.SFTPHandle(flags)
        handle.readfile = target.open("rb")
        return handle

    def remove(self, path: str) -> int:
        try:
            self._path(path).unlink()
            return paramiko.SFTP_OK
        except OSError:
            return paramiko.SFTP_NO_SUCH_FILE

    def mkdir(self, path: str, attr: paramiko.SFTPAttributes) -> int:
        try:
            self._path(path).mkdir(parents=True, exist_ok=True)
            return paramiko.SFTP_OK
        except OSError:
            return paramiko.SFTP_FAILURE


class MockSSHServer:
    """A tiny Paramiko-backed SSH host with exec and SFTP support."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        username: str = "sandbox",
        password: str = "sandbox",
        root: Path | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.root = Path(root or Path.cwd() / ".servermind-sandbox").resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._host_key = paramiko.RSAKey.generate(2048)
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._clients: list[paramiko.Transport] = []
        self._lock = threading.Lock()

    @property
    def host_key(self) -> paramiko.PKey:
        return self._host_key

    def start(self) -> dict[str, Any]:
        if self._socket is not None:
            return self.info()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(20)
        self._socket = sock
        self.port = sock.getsockname()[1]
        self._thread = threading.Thread(target=self._accept_loop, name="sm-mock-ssh", daemon=True)
        self._thread.start()
        return self.info()

    def info(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "password": self.password,
            "root": str(self.root),
            "host_key": self._host_key.get_base64()[:40],
            "running": self._socket is not None,
        }

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for transport in clients:
            try:
                transport.close()
            except Exception:
                pass
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
        self._socket = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def __enter__(self) -> MockSSHServer:
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.stop()

    def _accept_loop(self) -> None:
        while not self._stop.is_set() and self._socket is not None:
            try:
                client, _address = self._socket.accept()
            except OSError:
                break
            thread = threading.Thread(
                target=self._handle_client, args=(client,), name="sm-mock-ssh-client", daemon=True
            )
            thread.start()

    def _handle_client(self, client: socket.socket) -> None:
        transport = paramiko.Transport(client)
        transport.add_server_key(self._host_key)
        server = _Server(self)
        try:
            transport.start_server(server=server)
        except Exception:
            try:
                transport.close()
            except Exception:
                pass
            return
        with self._lock:
            self._clients.append(transport)
        while transport.is_active():
            channel = transport.accept(1)
            if channel is None:
                time.sleep(0.05)
                continue
            if server.subsystem:
                # The SFTP subsystem owns this channel; keep it open.
                server.subsystem = False
                server.event.clear()
                continue
            if not server.event.wait(timeout=10):
                try:
                    channel.send("sandbox: no command\n")
                    channel.send_exit_status(1)
                except Exception:
                    pass
                finally:
                    channel.close()
                continue
            command = server.command or ""
            output, code = self._execute(command)
            try:
                channel.send(output)
                channel.send_exit_status(code)
            except Exception:
                pass
            finally:
                channel.close()
            server.event.clear()
            server.command = None
        try:
            transport.close()
        except Exception:
            pass

    def _execute(self, command: str) -> tuple[str, int]:
        text = command.strip()
        if not text:
            return "", 0
        if text.startswith("echo "):
            return text[5:].strip("'\"") + "\n", 0
        if text in {"whoami", "id -un"}:
            return self.username + "\n", 0
        if text.startswith("uname"):
            return "Linux sandbox 6.8.0-servermind x86_64 GNU/Linux\n", 0
        if text == "uptime":
            return " 12:00:00 up 1 day,  1 user,  load average: 0.10, 0.20, 0.30\n", 0
        if text == "pwd":
            return "/home/sandbox\n", 0
        if text.startswith("exit"):
            parts = text.split()
            return "", int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        if text == "ls" or text.startswith("ls "):
            target = self.root
            argument = text[2:].strip()
            if argument:
                target = (self.root / argument.lstrip("/")).resolve()
                try:
                    target.relative_to(self.root)
                except ValueError:
                    return "sandbox: permission denied\n", 1
            if not target.exists():
                return f"ls: {argument}: No such file or directory\n", 2
            return "\n".join(sorted(item.name for item in target.iterdir())) + "\n", 0
        if text.startswith("cat "):
            filename = text[4:].strip()
            target = (self.root / filename.lstrip("/")).resolve()
            try:
                target.relative_to(self.root)
                return target.read_text(encoding="utf-8", errors="replace"), 0
            except (ValueError, OSError):
                return f"cat: {filename}: No such file or directory\n", 1
        if text in {"true"}:
            return "", 0
        if text in {"false"}:
            return "", 1
        return f"sandbox: command not found: {text}\n", 127


def start_sandbox(**kwargs: Any) -> MockSSHServer:
    server = MockSSHServer(**kwargs)
    server.start()
    return server


def seed_fleet(
    client: Any,
    *,
    host: str,
    port: int,
    username: str = "sandbox",
    password: str = "sandbox",
    alias: str = "sandbox-1",
) -> dict[str, Any]:
    """Create a profile and published server through the operator API."""
    profile = client.create_profile(
        {
            "display_name": alias,
            "hostname": host,
            "port": port,
            "username": username,
            "auth_method": "password",
            "password": password,
            "environment": "lab",
            "server_class": "sandbox",
        }
    )
    published = client.publish_server({"profile_id": profile["id"], "alias": alias})
    return {"profile": profile, "published": published}
