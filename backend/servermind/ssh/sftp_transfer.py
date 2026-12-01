"""Optimised SFTP transfer helpers."""

from __future__ import annotations

import os
from collections.abc import Callable

import paramiko

_CHUNK_SIZE = 256 * 1024


def sftp_put_pipelined(
    sftp: paramiko.SFTPClient,
    local_path: str,
    remote_path: str,
    chunk_size: int = _CHUNK_SIZE,
    progress_callback: Callable[[int, int], None] | None = None,
) -> int:
    """Upload a file with SFTP write pipelining."""
    file_size = os.path.getsize(local_path)
    with open(local_path, "rb") as local_fh:
        remote_fh = sftp.open(remote_path, "wb")
        remote_fh.set_pipelined(True)
        try:
            sent = 0
            while True:
                chunk = local_fh.read(chunk_size)
                if not chunk:
                    break
                remote_fh.write(chunk)
                sent += len(chunk)
                if progress_callback:
                    progress_callback(sent, file_size)
        finally:
            remote_fh.close()
    return file_size


def sftp_download(
    sftp: paramiko.SFTPClient,
    remote_path: str,
    local_path: str,
    chunk_size: int = _CHUNK_SIZE,
    progress_callback: Callable[[int, int], None] | None = None,
) -> int:
    total = sftp.stat(remote_path).st_size
    sent = 0
    with sftp.open(remote_path, "rb") as remote_fh, open(local_path, "wb") as local_fh:
        while True:
            chunk = remote_fh.read(chunk_size)
            if not chunk:
                break
            local_fh.write(chunk)
            sent += len(chunk)
            if progress_callback:
                progress_callback(sent, total)
    return sent


def resolve_remote_home(sftp: paramiko.SFTPClient, remote_path: str) -> str:
    """Expand ~, ~/path, and $HOME because SFTP has no shell expansion."""
    if "$HOME" in remote_path or remote_path.startswith("~"):
        home = sftp.normalize(".")
        resolved = remote_path.replace("$HOME", home)
        if resolved.startswith("~/"):
            return home + "/" + resolved[2:]
        if resolved == "~":
            return home
        return resolved
    return remote_path
