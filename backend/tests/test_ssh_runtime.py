from __future__ import annotations

import os
import queue
import socket
import threading
import time
from pathlib import Path

import paramiko

from servermind.ssh.runtime import SSHRuntime
from servermind.ssh.types import CommandRequest, ConnectionProfile


class _SFTPHandle(paramiko.SFTPHandle):
    def stat(self):
        try:
            return paramiko.SFTPAttributes.from_stat(os.fstat(self.readfile.fileno()))
        except OSError:
            return paramiko.SFTPServer.convert_errno(2)


class _SFTPServer(paramiko.SFTPServerInterface):
    ROOT = "."

    def _path(self, path: str) -> Path:
        relative = path.lstrip("/").replace("\\", "/")
        target = (Path(self.ROOT) / relative).resolve()
        root = Path(self.ROOT).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise OSError("outside sftp root") from None
        return target

    def canonicalize(self, path: str) -> str:
        return "/" + path.lstrip("/")

    def list_folder(self, path: str):
        target = self._path(path)
        result = []
        for child in target.iterdir():
            result.append(paramiko.SFTPAttributes.from_stat(child.stat(), child.name))
        return result

    def stat(self, path: str):
        try:
            return paramiko.SFTPAttributes.from_stat(self._path(path).stat())
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def lstat(self, path: str):
        return self.stat(path)

    def open(self, path: str, flags: int, attr):
        target = self._path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = ("r+b" if target.exists() else "w+b") if flags & (os.O_WRONLY | os.O_RDWR) else "rb"
        handle = _SFTPHandle(flags)
        handle.filename = str(target)
        # Paramiko owns this handle for the lifetime of the SFTP request.
        handle.readfile = open(target, mode)  # noqa: SIM115
        handle.writefile = handle.readfile
        return handle

    def remove(self, path: str):
        try:
            self._path(path).unlink()
            return paramiko.SFTP_OK
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def rename(self, oldpath: str, newpath: str):
        try:
            self._path(oldpath).rename(self._path(newpath))
            return paramiko.SFTP_OK
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def mkdir(self, path: str, attr):
        try:
            self._path(path).mkdir()
            return paramiko.SFTP_OK
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def rmdir(self, path: str):
        try:
            self._path(path).rmdir()
            return paramiko.SFTP_OK
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def chattr(self, path: str, attr):
        return paramiko.SFTP_OK


class _Server(paramiko.ServerInterface):
    def __init__(self) -> None:
        self.requests: queue.Queue = queue.Queue()

    def check_auth_password(self, username: str, password: str) -> int:
        if username == "tester" and password == "test-password":
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def get_allowed_auths(self, username: str) -> str:
        return "password"

    def check_channel_request(self, kind: str, chanid: int) -> int:
        if kind == "session":
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel, command) -> bool:
        self.requests.put((channel, "exec", bytes(command)))
        return True

    def check_channel_shell_request(self, channel) -> bool:
        self.requests.put((channel, "shell", b""))
        return True

    def check_channel_pty_request(
        self, channel, term, width, height, pixelwidth, pixelheight, modes
    ) -> bool:
        return True


class LoopbackSSHServer:
    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.port = 0
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._host_key = paramiko.RSAKey.generate(2048)

    def start(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(5)
        sock.settimeout(0.5)
        self._socket = sock
        self.port = sock.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, name="fake-sshd", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self.stop_event.is_set():
            try:
                client, _ = self._socket.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            transport = paramiko.Transport(client)
            transport.add_server_key(self._host_key)
            transport.set_subsystem_handler("sftp", paramiko.SFTPServer, _SFTPServer)
            server = _Server()
            try:
                transport.start_server(server=server)
            except Exception:
                transport.close()
                continue
            threading.Thread(
                target=self._channels,
                args=(transport, server),
                name="fake-sshd-channels",
                daemon=True,
            ).start()

    def _channels(self, transport: paramiko.Transport, server: _Server) -> None:
        channels: list[paramiko.Channel] = []
        while not self.stop_event.is_set() and transport.is_active():
            try:
                channel = transport.accept(0.2)
            except Exception:
                break
            if channel is not None:
                channels.append(channel)
            while True:
                try:
                    queued_channel, kind, payload = server.requests.get_nowait()
                except queue.Empty:
                    break
                if kind == "exec":
                    threading.Thread(
                        target=self._exec,
                        args=(queued_channel, payload),
                        daemon=True,
                    ).start()
                else:
                    threading.Thread(
                        target=self._shell, args=(queued_channel,), daemon=True
                    ).start()
        for channel in channels:
            try:
                channel.close()
            except Exception:
                pass
        transport.close()

    def _exec(self, channel: paramiko.Channel, command: bytes) -> None:
        text = command.decode("utf-8", errors="replace").strip()
        code = 0
        if text == "true":
            output = ""
        elif text.startswith("echo "):
            output = text[5:] + "\n"
        elif "exit 7" in text:
            output = "failed\n"
            code = 7
        elif text.startswith("bash -s"):
            channel.settimeout(5)
            script = b""
            while True:
                try:
                    chunk = channel.recv(4096)
                except TimeoutError:
                    break
                if not chunk:
                    break
                script += chunk
            lines = []
            for line in script.decode("utf-8", errors="replace").splitlines():
                if line.startswith("echo "):
                    lines.append(line[5:])
            output = "\n".join(lines) + ("\n" if lines else "")
        else:
            output = f"ran:{text}\n"
        try:
            if output:
                channel.sendall(output.encode())
            channel.send_exit_status(code)
        except Exception:
            pass
        try:
            channel.close()
        except Exception:
            pass

    def _shell(self, channel: paramiko.Channel) -> None:
        channel.sendall(b"fake shell ready\r\n$ ")
        while not self.stop_event.is_set():
            try:
                data = channel.recv(4096)
            except Exception:
                break
            if not data:
                break
            for line in data.decode("utf-8", errors="replace").splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("stty") or stripped.startswith("export "):
                    continue
                if stripped.startswith("echo __SM_DONE"):
                    token = stripped[5:].strip()
                    channel.sendall((token + "\r\n").encode())
                elif stripped.startswith("echo "):
                    channel.sendall((stripped[5:] + "\r\n").encode())
                elif stripped == "true":
                    continue
                else:
                    channel.sendall((f"ran:{stripped}\r\n").encode())
                channel.sendall(b"$ ")
        try:
            channel.close()
        except Exception:
            pass

    def stop(self) -> None:
        self.stop_event.set()
        try:
            if self._socket:
                self._socket.close()
        except Exception:
            pass
        if self._thread:
            self._thread.join(timeout=2)


def test_real_paramiko_connection_exec_script_shell_and_keepalive(tmp_path: Path):
    server = LoopbackSSHServer()
    server.sftp_root = tmp_path / "sftp"
    server.sftp_root.mkdir()
    _SFTPServer.ROOT = str(server.sftp_root)
    server.start()
    runtime = SSHRuntime(known_hosts_path=tmp_path / "known_hosts")
    profile = ConnectionProfile(
        id="fake",
        display_name="Fake server",
        hostname="127.0.0.1",
        port=server.port,
        username="tester",
        auth_method="password",
        password="test-password",
        sudo_password=None,
        keepalive_transport_interval=10,
        keepalive_app_interval=1,
        connection_timeout=10,
        reconnect_base_delay=1,
    )
    connection = runtime.create(profile, kind="operator", auto_start=True)
    try:
        deadline = time.monotonic() + 10
        while connection.state != "CONNECTED" and time.monotonic() < deadline:
            time.sleep(0.05)
        assert connection.state == "CONNECTED", connection.error

        result = connection.execute(CommandRequest(command_text="echo hello", timeout_sec=10))
        assert result.status == "COMPLETED"
        assert result.exit_code == 0
        assert "hello" in result.stdout

        failed = connection.execute(CommandRequest(command_text="exit 7", timeout_sec=10))
        assert failed.exit_code == 7

        script = connection.execute_script(
            CommandRequest(command_text="echo one\necho two", timeout_sec=10)
        )
        assert script.status == "COMPLETED"
        assert "one" in script.stdout and "two" in script.stdout

        output, status = connection.terminal_send("echo shell", timeout_sec=5)
        assert status == "COMPLETED"
        assert "shell" in output

        local_file = tmp_path / "upload.txt"
        local_file.write_text("servermind-sftp-ok", encoding="utf-8")
        uploaded = connection.upload(str(local_file), "/uploaded.txt")
        assert uploaded.success, uploaded.error
        assert uploaded.bytes_transferred == len("servermind-sftp-ok")
        assert (server.sftp_root / "uploaded.txt").read_text(
            encoding="utf-8"
        ) == "servermind-sftp-ok"

        time.sleep(2.2)
        assert connection.last_keepalive_at is not None
    finally:
        runtime.shutdown()
        server.stop()
