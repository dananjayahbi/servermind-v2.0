"""WebSocket event and terminal endpoints."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from servermind.app_state import AppState
from servermind.core.security import origin_is_allowed

logger = logging.getLogger(__name__)

ws_router = APIRouter(tags=["websocket"])


def _validate(state: AppState, token: str | None) -> bool:
    return bool(token and hmac.compare_digest(token, state.operator_token))


@ws_router.websocket("/ws/events")
async def event_stream(websocket: WebSocket) -> None:
    state: AppState = websocket.app.state.servermind
    origin = websocket.headers.get("origin")
    if not origin_is_allowed(origin, extra={state.config.dev_origin}):
        await websocket.close(code=4003)
        return
    token = websocket.query_params.get("token")
    if not _validate(state, token):
        await websocket.close(code=4001)
        return
    await websocket.accept()
    queue = state.broker.subscribe()
    try:
        await websocket.send_json(
            {
                "type": "system.hello",
                "payload": {
                    "version": __import__("servermind").__version__,
                    "connections": state.runtime.count_by_state(),
                },
                "timestamp": __import__("datetime")
                .datetime.now(__import__("datetime").timezone.utc)
                .isoformat(),
            }
        )
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=20)
                await websocket.send_text(json.dumps(event.to_dict(), default=str))
            except TimeoutError:
                await websocket.send_json({"type": "ping", "payload": {}})
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("Event WebSocket ended: %s", exc)
    finally:
        state.broker.unsubscribe(queue)


@ws_router.websocket("/ws/terminal/{connection_id}")
async def terminal_stream(websocket: WebSocket, connection_id: str) -> None:
    state: AppState = websocket.app.state.servermind
    origin = websocket.headers.get("origin")
    if not origin_is_allowed(origin, extra={state.config.dev_origin}):
        await websocket.close(code=4003)
        return
    token = websocket.query_params.get("token")
    if not _validate(state, token):
        await websocket.close(code=4001)
        return
    await websocket.accept()

    connection = state.runtime.get(connection_id)
    if connection is None:
        await websocket.send_text("\r\nNo such connection.\r\n")
        await websocket.close()
        return
    if connection.state != "CONNECTED":
        await websocket.send_text(f"\r\nConnection is not ready (state: {connection.state}).\r\n")
        await websocket.close()
        return
    try:
        shell = connection.get_shell("web")
    except Exception as exc:
        await websocket.send_text(f"\r\nCould not open shell: {exc}\r\n")
        await websocket.close()
        return

    loop = asyncio.get_running_loop()
    output: asyncio.Queue[bytes] = asyncio.Queue(maxsize=2000)

    def on_chunk(chunk: str) -> None:
        data = chunk.encode("utf-8", errors="replace")
        try:
            loop.call_soon_threadsafe(output.put_nowait, data)
        except Exception:
            pass

    shell.add_output_callback(on_chunk)

    async def shell_to_ws() -> None:
        while True:
            data = await output.get()
            await websocket.send_bytes(data)

    async def ws_to_shell() -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            data: bytes | None = None
            if message.get("bytes"):
                data = message["bytes"]
            elif message.get("text"):
                text = message["text"]
                if text.startswith("{"):
                    try:
                        control = json.loads(text)
                        if control.get("type") == "resize":
                            shell.resize(int(control.get("cols", 80)), int(control.get("rows", 24)))
                    except Exception:
                        pass
                    continue
                data = text.encode("utf-8")
            if data:
                data = data.replace(b"\x00", b"")
                if data:
                    shell.send_input(data)

    send_task = asyncio.create_task(shell_to_ws())
    recv_task = asyncio.create_task(ws_to_shell())
    try:
        await asyncio.wait([send_task, recv_task], return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        for task in (send_task, recv_task):
            task.cancel()
        shell.remove_output_callback(on_chunk)
