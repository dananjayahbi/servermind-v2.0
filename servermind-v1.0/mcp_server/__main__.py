"""
MCP backend entry point.

Startup sequence:
1. Load configuration
2. Start audit logger
3. Determine IPC port — reuse existing bridge if one is already running,
   otherwise find a free port and start a new bridge.
4. Start IPC bridge (FastAPI) in a background thread  [skipped if reusing]
5. Start command queue consumer
6. Start MCP protocol listener (stdio or SSE)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import socket
import sys
import threading
import time

logger = logging.getLogger(__name__)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="servermind-mcp",
        description="ServerMind MCP - SSH infrastructure control for AI agents",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse"],
        default="stdio",
        help="MCP transport mode (default: stdio)",
    )
    parser.add_argument(
        "--sse-port",
        type=int,
        default=17433,
        help="Port for SSE transport (default: 17433)",
    )
    return parser.parse_args()


def _is_port_in_use(host: str, port: int) -> bool:
    """Return True if something is already listening on host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def _find_free_port(host: str, preferred: int) -> int:
    """Return *preferred* if it's free, otherwise find any free port."""
    if not _is_port_in_use(host, preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _check_ipc_health(host: str, port: int) -> bool:
    """Return True if the IPC bridge health endpoint responds with 200."""
    import urllib.request
    import urllib.error
    try:
        url = f"http://{host}:{port}/api/v1/health"
        with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310
            return resp.status == 200
    except Exception:
        return False


def _owns_ipc_bridge(host: str, port: int, token: str, timeout: float = 2.0) -> bool:
    """Return True only if *token* is accepted by the bridge on host:port.

    Health alone is not proof of ownership: another process may be listening on
    the same port after a startup race. Only the process that generated *token*
    can authenticate with it, so a 200 here means this process owns the bridge.
    """
    import urllib.error
    import urllib.request

    # Guard against an unrelated service squatting on the port.
    if not _check_ipc_health(host, port):
        return False

    req = urllib.request.Request(
        f"http://{host}:{port}/api/v1/profiles",
        headers={"X-IPC-Token": token},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except urllib.error.HTTPError as exc:
        # 401 means another process owns the bridge. Any other HTTP error still
        # means *our* token was accepted, so the bridge is ours.
        return exc.code != 401
    except Exception:
        return False


def _wait_for_own_bridge(host: str, port: int, token: str, timeout: float = 5.0) -> bool:
    """Wait until the bridge this process just started accepts our token."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _owns_ipc_bridge(host, port, token):
            return True
        time.sleep(0.1)
    return False


def _adopt_existing_bridge(host: str, preferred_port: int, timeout: float = 10.0):
    """Poll runtime.json for a bridge that actually answers with its published token."""
    from ipc.auth import read_runtime_state

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = read_runtime_state()
        if state:
            port = state.get("ipc_port", preferred_port)
            token = state.get("ipc_token", "")
            if token and _owns_ipc_bridge(host, port, token):
                return token, port
        time.sleep(0.1)
    return None


def _start_ipc_bridge(port: int, token: str) -> None:
    """Start the IPC bridge in a background thread."""
    from ipc.bridge import start_bridge

    def run():
        try:
            start_bridge(port=port, token=token)
        except Exception as exc:
            logger.critical("IPC bridge crashed: %s", exc)

    thread = threading.Thread(target=run, name="ipc-bridge", daemon=True)
    thread.start()


def main() -> None:
    args = _parse_args()

    # 1. Load configuration
    from config.engine import get_engine
    engine = get_engine()
    engine.load()
    settings = engine.get_app_settings()

    # 2. Start audit logger
    import audit.logger as audit_log
    from shared.constants import EventCategory
    audit_log.start(
        buffer_size=settings.get("log_buffer_size", 5000),
        max_file_size_mb=settings.get("log_max_file_size_mb", 10),
        backup_count=settings.get("log_backup_count", 5),
    )
    audit_log.info(EventCategory.SYSTEM, "MCP backend starting up")

    # 3. Determine IPC port / token — share an existing bridge if one is healthy
    from ipc.auth import (
        generate_token, write_runtime_state, set_current_token, read_runtime_state,
    )
    from shared.constants import IPC_BIND_HOST

    ipc_port = settings.get("ipc_port", 17432)
    existing = read_runtime_state()
    existing_port = existing.get("ipc_port", ipc_port) if existing else ipc_port
    existing_token = existing.get("ipc_token", "") if existing else ""

    if (
        existing
        and existing_token
        and _is_port_in_use(IPC_BIND_HOST, existing_port)
        and _owns_ipc_bridge(IPC_BIND_HOST, existing_port, existing_token)
    ):
        # Another instance owns a healthy IPC bridge. Reuse it — do NOT
        # overwrite runtime.json and do NOT start a second bridge.
        token = existing_token
        ipc_port = existing_port
        set_current_token(token)
        logger.info(
            "IPC bridge already running on port %d — reusing existing instance",
            ipc_port,
        )
    else:
        # Either no bridge is running or it is unresponsive.
        # Find a free port (falls back to a random port if preferred is taken).
        ipc_port = _find_free_port(IPC_BIND_HOST, ipc_port)
        token = generate_token()
        set_current_token(token)

        # 4. Start IPC bridge in background thread
        _start_ipc_bridge(port=ipc_port, token=token)

        # Publish runtime state only after proving this process owns the bridge.
        # Concurrent starts (e.g. several stdio instances launched by one MCP
        # client) race for the port; the loser must adopt the winner's token
        # instead of clobbering runtime.json with a token nobody accepts.
        if _wait_for_own_bridge(IPC_BIND_HOST, ipc_port, token):
            write_runtime_state(token=token, port=ipc_port)
            logger.info("IPC bridge started; runtime state written (port=%d)", ipc_port)
        else:
            adopted = _adopt_existing_bridge(IPC_BIND_HOST, ipc_port)
            if adopted is None:
                logger.warning(
                    "IPC bridge on port %d did not become reachable; "
                    "the web UI may report ECONNREFUSED until a bridge starts",
                    ipc_port,
                )
            else:
                token, ipc_port = adopted
                set_current_token(token)
                logger.info(
                    "Adopted IPC bridge owned by another instance (port=%d)", ipc_port
                )

    # 5. Start command queue consumer
    from pipeline.queue_manager import get_queue_manager
    queue_manager = get_queue_manager()
    queue_manager.start()

    # 6. Wire audit log -> IPC event bus
    from ipc.event_bus import publish_sync
    from shared.constants import WSEventType

    def _on_log_entry(entry) -> None:
        publish_sync(WSEventType.LOG_ENTRY, entry.to_dict())

    audit_log.add_emit_callback(_on_log_entry)

    # 7. Wire session state changes -> IPC event bus + JSON cache
    from ssh.session_manager import add_state_change_callback, get_manager as get_ssh_manager
    from ipc.cache_writer import refresh_profiles_cache, refresh_session_cache, refresh_settings_cache

    # Write initial cache on startup
    refresh_profiles_cache()
    refresh_settings_cache()

    def _on_state_change(state_model) -> None:
        publish_sync(WSEventType.SESSION_STATE_CHANGED, state_model.to_dict())
        refresh_session_cache(state_model.to_dict())

    add_state_change_callback(_on_state_change)

    # 8. Wire terminal output chunks -> IPC event bus
    def _on_terminal_chunk(session_uuid: str, command_id: str, chunk: str, stream: str) -> None:
        publish_sync(WSEventType.TERMINAL_OUTPUT_CHUNK, {
            "session_uuid": session_uuid,
            "command_id": command_id,
            "chunk": chunk,
            "stream": stream,
        })

    get_ssh_manager().set_terminal_output_callback(_on_terminal_chunk)

    # 9. Wire command results -> IPC event bus
    def _on_command_result(result) -> None:
        publish_sync(WSEventType.COMMAND_COMPLETED, result.to_dict())
        # Also echo the command I/O to the web terminal so users can watch
        # what the AI agent is executing in real-time.
        chunk = ""
        if result.stdout:
            chunk += result.stdout
        if result.stderr:
            chunk += result.stderr
        if chunk:
            publish_sync(WSEventType.TERMINAL_OUTPUT_CHUNK, {
                "session_uuid": "",
                "command_id": result.command_id,
                "chunk": chunk,
                "stream": "exec",
            })

    queue_manager.set_result_callback(_on_command_result)

    audit_log.info(EventCategory.SYSTEM, "MCP backend started successfully")

    # 10. Start MCP protocol listener
    from mcp_server.server import create_server
    mcp_server = create_server()

    if args.transport == "stdio":
        from mcp_server.transport.stdio_transport import run_stdio
        asyncio.run(run_stdio(mcp_server))
    else:
        from mcp_server.transport.sse_transport import run_sse
        asyncio.run(run_sse(mcp_server, host="127.0.0.1", port=args.sse_port))

    # Shutdown
    queue_manager.stop()
    audit_log.info(EventCategory.SYSTEM, "MCP backend shutting down")
    audit_log.stop()


if __name__ == "__main__":
    main()
