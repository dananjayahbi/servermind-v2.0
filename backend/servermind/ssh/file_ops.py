"""Read-only SFTP inspection and directory synchronisation helpers."""

from __future__ import annotations

import base64
import fnmatch
import hashlib
import os
import posixpath
import re
import stat as stat_module
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from servermind.core.errors import (
    FileNotFoundRemoteError,
    FileTooLargeError,
    SyncFailedError,
    ValidationError,
)

MAX_SEARCH_BYTES = 256 * 1024
MAX_SYNC_FILES = 5000


def _iso(timestamp: float | int | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(float(timestamp), tz=UTC).isoformat()


def _entry(name: str, path: str, attr: Any) -> dict[str, Any]:
    mode = int(getattr(attr, "st_mode", 0) or 0)
    return {
        "name": name,
        "path": posixpath.join(path.rstrip("/") or "/", name),
        "size": int(getattr(attr, "st_size", 0) or 0),
        "mtime": _iso(getattr(attr, "st_mtime", None)),
        "mode": oct(mode & 0o7777),
        "is_dir": stat_module.S_ISDIR(mode),
        "is_file": stat_module.S_ISREG(mode),
        "is_symlink": stat_module.S_ISLNK(mode),
    }


def list_directory(sftp: Any, path: str, *, limit: int = 200) -> dict[str, Any]:
    target = path or "."
    try:
        entries = [_entry(attr.filename, target, attr) for attr in sftp.listdir_attr(target)]
    except OSError as exc:
        raise FileNotFoundRemoteError(
            f"Remote directory not found: {target}",
            details={"path": target, "error": str(exc)},
        ) from exc
    entries.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))
    total = len(entries)
    return {
        "path": target,
        "entries": entries[: max(1, min(limit, 2000))],
        "count": min(total, max(1, min(limit, 2000))),
        "total": total,
    }


def stat_path(sftp: Any, path: str) -> dict[str, Any]:
    try:
        attr = sftp.lstat(path)
    except OSError as exc:
        raise FileNotFoundRemoteError(
            f"Remote path not found: {path}", details={"path": path, "error": str(exc)}
        ) from exc
    mode = int(getattr(attr, "st_mode", 0) or 0)
    kind = (
        "directory"
        if stat_module.S_ISDIR(mode)
        else "file"
        if stat_module.S_ISREG(mode)
        else "symlink"
        if stat_module.S_ISLNK(mode)
        else "other"
    )
    return {
        "path": path,
        "kind": kind,
        "size": int(getattr(attr, "st_size", 0) or 0),
        "mtime": _iso(getattr(attr, "st_mtime", None)),
        "mode": oct(mode & 0o7777),
        "uid": getattr(attr, "st_uid", None),
        "gid": getattr(attr, "st_gid", None),
    }


def read_file(sftp: Any, path: str, *, max_bytes: int = 262_144) -> dict[str, Any]:
    try:
        attr = sftp.stat(path)
    except OSError as exc:
        raise FileNotFoundRemoteError(
            f"Remote file not found: {path}", details={"path": path, "error": str(exc)}
        ) from exc
    size = int(getattr(attr, "st_size", 0) or 0)
    if size > max_bytes:
        raise FileTooLargeError(
            f"File is {size} bytes, above the {max_bytes} byte read limit",
            details={"path": path, "size": size, "limit": max_bytes},
        )
    try:
        with sftp.open(path, "rb") as handle:
            raw = handle.read(max_bytes + 1)
    except OSError as exc:
        raise FileNotFoundRemoteError(
            f"Could not read remote file: {path}", details={"path": path, "error": str(exc)}
        ) from exc
    binary = b"\x00" in raw[:8192]
    if binary:
        content = base64.b64encode(raw).decode("ascii")
        encoding = "base64"
    else:
        content = raw.decode("utf-8", errors="replace")
        encoding = "utf-8"
    return {
        "path": path,
        "content": content,
        "encoding": encoding,
        "binary": binary,
        "size": size,
        "bytes_read": len(raw),
        "truncated": len(raw) > max_bytes,
    }


def search_files(
    sftp: Any,
    root: str,
    *,
    pattern: str = "*",
    content_pattern: str | None = None,
    max_results: int = 100,
    max_depth: int = 8,
) -> dict[str, Any]:
    root = root or "."
    limit = max(1, min(int(max_results), 500))
    depth_limit = max(1, min(int(max_depth), 16))
    compiled = None
    if content_pattern:
        try:
            compiled = re.compile(content_pattern, re.IGNORECASE)
        except re.error as exc:
            raise ValidationError(f"Invalid content pattern: {exc}") from exc
    matches: list[dict[str, Any]] = []

    def walk(directory: str, depth: int) -> None:
        if depth > depth_limit or len(matches) >= limit:
            return
        try:
            attrs = sftp.listdir_attr(directory)
        except OSError:
            return
        for attr in attrs:
            if len(matches) >= limit:
                return
            entry = _entry(attr.filename, directory, attr)
            if entry["is_symlink"]:
                continue
            if entry["is_dir"]:
                walk(entry["path"], depth + 1)
                continue
            if not fnmatch.fnmatch(entry["name"], pattern):
                continue
            if compiled is not None:
                try:
                    with sftp.open(entry["path"], "rb") as handle:
                        raw = handle.read(MAX_SEARCH_BYTES)
                    text = raw.decode("utf-8", errors="replace")
                    found = compiled.search(text)
                    if not found:
                        continue
                    entry["match"] = found.group(0)[:200]
                except OSError:
                    continue
            matches.append(entry)

    walk(root, 0)
    return {
        "root": root,
        "pattern": pattern,
        "content_pattern": content_pattern,
        "matches": matches,
        "count": len(matches),
        "truncated": len(matches) >= limit,
    }


def _normalise_relative(path: str) -> str:
    pure = PurePosixPath(path.replace("\\", "/"))
    parts = [part for part in pure.parts if part not in {"", "."}]
    if any(part == ".." for part in parts):
        raise ValidationError("Remote paths may not contain '..'")
    return "/".join(parts)


def _excluded(relative: str, excludes: list[str]) -> bool:
    for pattern in excludes:
        pattern = pattern.strip()
        if not pattern:
            continue
        if fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(relative, f"*/{pattern}"):
            return True
        if pattern.endswith("/") and relative.startswith(pattern.rstrip("/") + "/"):
            return True
    return False


def _remote_sha256(sftp: Any, root: str, relative: str) -> str | None:
    path = posixpath.join(root, relative)
    try:
        digest = hashlib.sha256()
        with sftp.open(path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _local_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _ensure_remote_dir(sftp: Any, directory: str) -> None:
    if directory in {"", ".", "/"}:
        return
    parts = [part for part in directory.split("/") if part]
    current = "/" if directory.startswith("/") else ""
    for part in parts:
        current = posixpath.join(current, part) if current else part
        try:
            sftp.stat(current)
        except OSError:
            try:
                sftp.mkdir(current)
            except OSError:
                pass


def plan_sync(
    sftp: Any,
    *,
    local_dir: Path,
    remote_dir: str,
    excludes: list[str],
    use_checksum: bool,
) -> list[dict[str, Any]]:
    if not local_dir.exists() or not local_dir.is_dir():
        raise ValidationError(f"Local directory not found: {local_dir}")
    remote_dir = remote_dir.rstrip("/") or "/"
    planned: list[dict[str, Any]] = []
    files = sorted(path for path in local_dir.rglob("*") if path.is_file())
    if len(files) > MAX_SYNC_FILES:
        raise ValidationError(
            f"Directory has {len(files)} files, above the {MAX_SYNC_FILES} file sync limit"
        )
    for local_file in files:
        relative = local_file.relative_to(local_dir).as_posix()
        if _excluded(relative, excludes):
            continue
        remote_path = posixpath.join(remote_dir, relative)
        try:
            remote_attr = sftp.stat(remote_path)
            remote_size = int(remote_attr.st_size)
        except OSError:
            remote_size = -1
        local_size = local_file.stat().st_size
        action = "upload"
        reason = "missing"
        if remote_size == local_size and remote_size >= 0:
            if use_checksum:
                local_hash = _local_sha256(local_file)
                remote_hash = _remote_sha256(sftp, remote_dir, relative)
                if remote_hash == local_hash:
                    action = "skip"
                    reason = "checksum_match"
                else:
                    reason = "checksum_differs"
            else:
                action = "skip"
                reason = "size_match"
        elif remote_size >= 0:
            reason = "size_differs"
        planned.append(
            {
                "relative": relative,
                "local_path": str(local_file),
                "remote_path": remote_path,
                "size": local_size,
                "action": action,
                "reason": reason,
            }
        )
    return planned


def collect_deletions(
    sftp: Any,
    *,
    local_dir: Path,
    remote_dir: str,
    excludes: list[str],
    max_depth: int = 12,
) -> list[dict[str, Any]]:
    local_relative = {
        local_file.relative_to(local_dir).as_posix()
        for local_file in local_dir.rglob("*")
        if local_file.is_file()
    }
    deletions: list[dict[str, Any]] = []

    def walk(directory: str, prefix: str, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            attrs = sftp.listdir_attr(directory)
        except OSError:
            return
        for attr in attrs:
            relative = f"{prefix}{attr.filename}"
            if _excluded(relative, excludes):
                continue
            mode = int(getattr(attr, "st_mode", 0) or 0)
            if stat_module.S_ISDIR(mode):
                walk(posixpath.join(directory, attr.filename), f"{relative}/", depth + 1)
            elif stat_module.S_ISREG(mode) and relative not in local_relative:
                deletions.append(
                    {
                        "relative": relative,
                        "remote_path": posixpath.join(directory, attr.filename),
                        "size": int(getattr(attr, "st_size", 0) or 0),
                    }
                )

    walk(remote_dir, "", 0)
    return deletions


def execute_sync(
    *,
    connection: Any,
    sftp: Any,
    local_dir: Path,
    remote_dir: str,
    planned: list[dict[str, Any]],
    deletions: list[dict[str, Any]],
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    uploaded: list[dict[str, Any]] = []
    skipped = 0
    deleted: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    to_upload = [item for item in planned if item["action"] == "upload"]
    skipped = len(planned) - len(to_upload)
    total = len(to_upload)
    for index, item in enumerate(to_upload, start=1):
        remote_path = item["remote_path"]
        _ensure_remote_dir(sftp, posixpath.dirname(remote_path))
        try:
            transferred = 0
            with open(item["local_path"], "rb") as local_handle:
                remote_handle = sftp.open(remote_path, "wb")
                remote_handle.set_pipelined(True)
                try:
                    while True:
                        chunk = local_handle.read(256 * 1024)
                        if not chunk:
                            break
                        remote_handle.write(chunk)
                        transferred += len(chunk)
                finally:
                    remote_handle.close()
            uploaded.append(
                {
                    "relative": item["relative"],
                    "remote_path": remote_path,
                    "bytes": transferred,
                }
            )
        except OSError as exc:
            failures.append({"relative": item["relative"], "error": str(exc)})
        if progress_callback:
            progress_callback(index, total, item["relative"])
    for item in deletions:
        try:
            sftp.remove(item["remote_path"])
            deleted.append(item)
        except OSError as exc:
            failures.append({"relative": item["relative"], "error": str(exc)})
    if failures:
        raise SyncFailedError(
            f"Directory sync completed with {len(failures)} failure(s)",
            details={"failures": failures[:50], "uploaded": uploaded, "deleted": deleted},
        )
    return {
        "uploaded": uploaded,
        "skipped": skipped,
        "deleted": deleted,
        "failed": failures,
    }


def local_dir_for(path: str) -> Path:
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_dir():
        raise ValidationError(f"Local directory not found: {resolved}")
    return resolved


def ensure_within_remote_root(path: str, root: str) -> str:
    normalised = _normalise_relative(path)
    if normalised.startswith("../") or normalised == "..":
        raise ValidationError("Remote path escapes the target root")
    return posixpath.join(root.rstrip("/"), normalised) if root else normalised


def default_excludes() -> list[str]:
    return [
        ".git",
        ".git/",
        "node_modules/",
        "__pycache__/",
        ".pytest_cache/",
        ".venv/",
        "*.pyc",
        ".DS_Store",
        "Thumbs.db",
    ]


def is_binary_file(path: Path, probe: int = 8192) -> bool:
    try:
        with open(path, "rb") as handle:
            return b"\x00" in handle.read(probe)
    except OSError:
        return False


def file_size(path: Path) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0
