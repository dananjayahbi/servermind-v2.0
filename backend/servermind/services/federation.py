"""Operator-approved federation to peer ServerMind gateways.

Peers are declared in ``<data_dir>/peers.json`` so credentials never live in
the database or the console. A peer entry can hold an inline key or the name of
an environment variable that holds it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from servermind.core.errors import (
    FederationDisabledError,
    PeerNotFoundError,
    PeerToolNotAllowedError,
    UnavailableError,
)

logger = logging.getLogger(__name__)

DEFAULT_READ_ONLY_TOOLS = {
    "list_servers",
    "list_my_leases",
    "get_lease_status",
    "get_capabilities",
    "get_tool_catalog",
    "list_error_codes",
    "read_logs",
    "get_server_stats",
}


class PeerDirectory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._stamp: float | None = None
        self._peers: dict[str, dict[str, Any]] = {}
        self._enabled = True
        self.reload()

    def _load(self) -> tuple[bool, list[dict[str, Any]]]:
        if not self.path.exists():
            return False, []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Could not parse %s", self.path)
            return False, []
        peers = data.get("peers") if isinstance(data, dict) else None
        enabled = bool(data.get("enabled", True)) if isinstance(data, dict) else True
        return enabled, [peer for peer in (peers or []) if isinstance(peer, dict)]

    def reload(self) -> None:
        try:
            stamp = self.path.stat().st_mtime
        except OSError:
            stamp = None
        with self._lock:
            if stamp == self._stamp and self._peers:
                return
            self._stamp = stamp
            enabled, raw = self._load()
            self._enabled = enabled
            peers: dict[str, dict[str, Any]] = {}
            for item in raw:
                name = str(item.get("name") or "").strip()
                url = str(item.get("url") or "").strip().rstrip("/")
                if not name or not url:
                    continue
                key = str(item.get("api_key") or "").strip()
                env_name = str(item.get("api_key_env") or "").strip()
                if not key and env_name:
                    key = os.environ.get(env_name, "").strip()
                allowed = item.get("allowed_tools")
                peers[name] = {
                    "name": name,
                    "url": url,
                    "api_key": key,
                    "allowed_tools": [str(tool) for tool in (allowed or [])],
                    "allow_mutating": bool(item.get("allow_mutating", False)),
                    "description": item.get("description"),
                }
            self._peers = peers

    @property
    def enabled(self) -> bool:
        self.reload()
        return self._enabled

    def list_public(self) -> list[dict[str, Any]]:
        self.reload()
        if not self._enabled:
            return []
        return [
            {
                "name": peer["name"],
                "url": peer["url"],
                "description": peer.get("description"),
                "allowed_tools": peer["allowed_tools"] or sorted(DEFAULT_READ_ONLY_TOOLS),
                "allow_mutating": peer["allow_mutating"],
                "has_key": bool(peer["api_key"]),
            }
            for peer in sorted(self._peers.values(), key=lambda item: item["name"])
        ]

    def get(self, name: str) -> dict[str, Any]:
        self.reload()
        if not self._enabled:
            raise FederationDisabledError(
                "Federation is disabled",
                details={"remediation": "Enable it in peers.json and restart or touch the file."},
            )
        peer = self._peers.get(name)
        if peer is None:
            raise PeerNotFoundError(
                f"Peer gateway '{name}' is not configured",
                details={"peer": name, "configured": sorted(self._peers)},
            )
        return peer

    def assert_tool(self, peer: dict[str, Any], tool: str, *, mutating: bool) -> None:
        allowed = peer.get("allowed_tools") or sorted(DEFAULT_READ_ONLY_TOOLS)
        if tool not in allowed:
            raise PeerToolNotAllowedError(
                f"Peer '{peer['name']}' does not allow tool '{tool}'",
                details={"peer": peer["name"], "tool": tool, "allowed_tools": allowed},
            )
        if mutating and not peer.get("allow_mutating"):
            raise PeerToolNotAllowedError(
                f"Peer '{peer['name']}' is configured for read-only federation",
                details={"peer": peer["name"], "tool": tool},
            )


def _content_text(result: Any) -> str:
    parts = []
    for item in getattr(result, "content", []) or []:
        text = getattr(item, "text", None)
        if text:
            parts.append(str(text))
    return "\n".join(parts)


async def call_peer_tool(
    peer: dict[str, Any],
    tool: str,
    arguments: dict[str, Any],
    *,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Call a tool on a peer gateway over Streamable HTTP."""
    if not peer.get("api_key"):
        raise FederationDisabledError(
            f"Peer '{peer['name']}' has no API key configured",
            details={"peer": peer["name"]},
        )
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
    except Exception as exc:  # pragma: no cover - dependency is present in production
        raise UnavailableError("The MCP client library is unavailable") from exc

    url = peer["url"].rstrip("/")
    if not url.endswith("/mcp"):
        url = f"{url}/mcp"
    headers = {"Authorization": f"Bearer {peer['api_key']}"}
    try:
        async with streamablehttp_client(url, headers=headers, timeout=timeout) as (
            read,
            write,
            _session,
        ), ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments)
            text = _content_text(result)
    except Exception as exc:
        raise UnavailableError(
            f"Peer gateway '{peer['name']}' could not be reached: {exc}",
            details={"peer": peer["name"], "url": url},
        ) from exc

    if getattr(result, "isError", False):
        raise UnavailableError(
            text or f"Peer tool '{tool}' failed",
            details={"peer": peer["name"], "tool": tool},
        )
    try:
        parsed = json.loads(text) if text else {}
    except ValueError:
        parsed = {"text": text}
    return {"peer": peer["name"], "tool": tool, "result": parsed}
