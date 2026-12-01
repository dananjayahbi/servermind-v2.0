"""Universal stdio bridge for MCP clients.

The bridge is a thin MCP server that forwards every tool call to the shared
ServerMind backend over HTTP. It is safe to run one process per agent session.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from servermind.core.config import RuntimeConfig
from servermind.mcp.http_client import HttpAgentOperations
from servermind.mcp.tools import build_stdio_mcp


def _read_runtime(config: RuntimeConfig) -> dict:
    path = config.paths().runtime
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="servermind-mcp",
        description="ServerMind stdio MCP bridge. Calls the shared ServerMind backend.",
    )
    parser.add_argument("--url", default=os.environ.get("SERVERMIND_URL", ""))
    parser.add_argument("--api-key", default=os.environ.get("SERVERMIND_API_KEY", ""))
    parser.add_argument("--home", default=os.environ.get("SERVERMIND_HOME", ""))
    parser.add_argument(
        "--print-config",
        action="store_true",
        help="Print the effective backend URL and masked key, then exit",
    )
    return parser.parse_args(argv)


async def _run(url: str, api_key: str) -> None:
    ops = HttpAgentOperations(url, api_key)
    mcp = build_stdio_mcp(ops)
    try:
        await mcp.run_stdio_async()
    finally:
        await ops.close()


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    config = RuntimeConfig.from_env(data_dir=args.home or None)
    runtime = _read_runtime(config)
    url = (args.url or runtime.get("url") or f"http://127.0.0.1:{config.port}").rstrip("/")
    api_key = args.api_key.strip()

    if args.print_config:
        masked = f"{api_key[:10]}…" if api_key else "(missing)"
        print(json.dumps({"url": url, "api_key": masked, "home": str(config.data_dir)}, indent=2))
        return

    if not api_key:
        print(
            "ServerMind error: no agent key supplied.\n"
            "Create one in the ServerMind console (Agents page) and pass it with "
            "--api-key or SERVERMIND_API_KEY.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    try:
        asyncio.run(_run(url, api_key))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"ServerMind stdio bridge failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
