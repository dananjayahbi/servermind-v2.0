"""Exec-mode command and script execution over SSH."""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime

import paramiko

from servermind.ssh.types import CommandRequest, CommandResult

logger = logging.getLogger(__name__)

_SUDO_RE = re.compile(r"\bsudo\b")


def _inject_sudo_flags(command: str) -> str:
    return re.sub(r"\bsudo\s+(?!-S\b)", 'sudo -S -p "" ', command)


def _read_limited(stream, max_bytes: int) -> tuple[str, bool]:
    chunks: list[bytes] = []
    total = 0
    truncated = False
    try:
        for chunk in stream:
            encoded = chunk if isinstance(chunk, bytes) else chunk.encode()
            if total + len(encoded) > max_bytes:
                chunks.append(encoded[: max_bytes - total])
                truncated = True
                break
            chunks.append(encoded)
            total += len(encoded)
            if total >= max_bytes:
                truncated = True
                break
    except Exception:
        pass
    return b"".join(chunks).decode("utf-8", errors="replace"), truncated


def run_exec_command(
    client: paramiko.SSHClient,
    request: CommandRequest,
    *,
    max_output_bytes: int = 4 * 1024 * 1024,
    sudo_password: str | None = None,
) -> CommandResult:
    start = time.monotonic()
    try:
        cmd = request.command_text
        use_sudo = bool(sudo_password) and bool(_SUDO_RE.search(cmd))
        if use_sudo:
            cmd = _inject_sudo_flags(cmd)

        stdin, stdout, stderr = client.exec_command(cmd, timeout=request.timeout_sec)
        if use_sudo:
            try:
                stdin.write(sudo_password + "\n")
                stdin.flush()
            except Exception:
                pass
        stdin.close()

        stdout_data, stdout_truncated = _read_limited(stdout, max_output_bytes)
        stderr_data, stderr_truncated = _read_limited(stderr, max_output_bytes)
        exit_code = stdout.channel.recv_exit_status()
        duration_ms = int((time.monotonic() - start) * 1000)
        truncated = stdout_truncated or stderr_truncated
        if stdout_truncated:
            stdout_data += "\n[OUTPUT TRUNCATED]"
        if stderr_truncated:
            stderr_data += "\n[OUTPUT TRUNCATED]"
        return CommandResult(
            command_id=request.command_id,
            status="COMPLETED",
            exit_code=exit_code,
            stdout=stdout_data,
            stderr=stderr_data,
            truncated=truncated,
            duration_ms=duration_ms,
            completed_at=datetime.now(UTC).isoformat(),
        )
    except TimeoutError:
        return CommandResult(
            command_id=request.command_id,
            status="TIMED_OUT",
            stderr=f"Command timed out after {request.timeout_sec}s",
            duration_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as exc:
        logger.error("Command %s failed: %s", request.command_id, exc)
        return CommandResult(
            command_id=request.command_id,
            status="ERROR",
            stderr=str(exc),
            duration_ms=int((time.monotonic() - start) * 1000),
        )


def run_exec_script(
    client: paramiko.SSHClient,
    request: CommandRequest,
    *,
    max_output_bytes: int = 4 * 1024 * 1024,
    sudo_password: str | None = None,
) -> CommandResult:
    start = time.monotonic()
    try:
        script = request.command_text
        if sudo_password and _SUDO_RE.search(script):
            script = re.sub(r"\bsudo\s+(?!-S\b)", 'sudo -S -p "" ', script)
            safe_pw = sudo_password.replace("'", "'\\''")
            script = f"echo '{safe_pw}' | sudo -S -p '' true 2>/dev/null\n" + script

        stdin, stdout, stderr = client.exec_command("bash -s", timeout=request.timeout_sec)
        stdin.write(script.encode("utf-8"))
        stdin.channel.shutdown_write()
        stdin.close()

        stdout_data, stdout_truncated = _read_limited(stdout, max_output_bytes)
        stderr_data, stderr_truncated = _read_limited(stderr, max_output_bytes)
        exit_code = stdout.channel.recv_exit_status()
        duration_ms = int((time.monotonic() - start) * 1000)
        truncated = stdout_truncated or stderr_truncated
        if stdout_truncated:
            stdout_data += "\n[OUTPUT TRUNCATED]"
        if stderr_truncated:
            stderr_data += "\n[OUTPUT TRUNCATED]"
        return CommandResult(
            command_id=request.command_id,
            status="COMPLETED",
            exit_code=exit_code,
            stdout=stdout_data,
            stderr=stderr_data,
            truncated=truncated,
            duration_ms=duration_ms,
            completed_at=datetime.now(UTC).isoformat(),
        )
    except TimeoutError:
        return CommandResult(
            command_id=request.command_id,
            status="TIMED_OUT",
            stderr=f"Script timed out after {request.timeout_sec}s",
            duration_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as exc:
        logger.error("Script %s failed: %s", request.command_id, exc)
        return CommandResult(
            command_id=request.command_id,
            status="ERROR",
            stderr=str(exc),
            duration_ms=int((time.monotonic() - start) * 1000),
        )
