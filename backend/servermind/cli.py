"""ServerMind command line interface."""

from __future__ import annotations

import json
import os
import platform
import socket
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from servermind import __version__
from servermind.core.config import RuntimeConfig, default_data_dir
from servermind.core.security import SecretBox
from servermind.db.session import init_database
from servermind.mcp.clients import KEY_PLACEHOLDER, build_client_snippets
from servermind.services.agents import AgentService

app = typer.Typer(
    name="servermind",
    help="ServerMind v2.0 — local SSH control plane and MCP gateway",
    no_args_is_help=True,
)
console = Console()


def _port_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) != 0


def _bootstrap_services(data_dir: Path):
    config = RuntimeConfig.from_env(data_dir=data_dir)
    paths = config.paths()
    paths.ensure()
    init_database(paths, seed=True)
    box = SecretBox(paths.secret_key)
    return config, paths, box


@app.command()
def version() -> None:
    """Print the version."""
    console.print(f"ServerMind {__version__}")


@app.command()
def serve(
    host: str = typer.Option(None, help="Bind host (loopback only)"),
    port: int = typer.Option(None, help="Bind port"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    open_browser: bool = typer.Option(False, "--open", help="Open the console in a browser"),
    log_level: str = typer.Option(None, help="DEBUG, INFO, WARNING, ERROR"),
) -> None:
    """Run the backend and operator console."""
    import uvicorn

    config = RuntimeConfig.from_env(data_dir=data_dir, host=host, port=port)
    if log_level:
        config.log_level = log_level.upper()
    if not _port_available(config.host, config.port):
        console.print(
            f"[red]Port {config.port} is already in use on {config.host}.[/red]\n"
            "Stop the other process or pass --port with a free port."
        )
        raise typer.Exit(2)
    config.paths().ensure()

    from servermind.main import create_app

    console.print(f"[bold]ServerMind {__version__}[/bold]")
    console.print(f"  Console: http://{config.host}:{config.port}")
    console.print(f"  MCP:     http://{config.host}:{config.port}/mcp")
    console.print(f"  Data:    {config.data_dir}")

    if open_browser:

        def _open() -> None:
            time.sleep(1.2)
            webbrowser.open(f"http://{config.host}:{config.port}")

        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(
        create_app(config),
        host=config.host,
        port=config.port,
        log_level=config.log_level.lower(),
        access_log=False,
    )


@app.command()
def mcp(
    url: str = typer.Option("", help="Backend URL"),
    api_key: str = typer.Option("", help="Agent API key"),
    home: Path = typer.Option(None, help="ServerMind data directory"),
) -> None:
    """Run the stdio MCP bridge (for clients that cannot use HTTP)."""
    from servermind.mcp.stdio import main as stdio_main

    args: list[str] = []
    if url:
        args += ["--url", url]
    if api_key:
        args += ["--api-key", api_key]
    if home:
        args += ["--home", str(home)]
    stdio_main(args)


agent_app = typer.Typer(help="Manage agent keys")
app.add_typer(agent_app, name="agent")


@agent_app.command("create")
def agent_create(
    name: str = typer.Argument(..., help="Human-readable agent name"),
    description: str = typer.Option(None, help="Optional description"),
    expires_in_days: int = typer.Option(None, help="Optional key expiry"),
    data_dir: Path = typer.Option(None, help="Data directory"),
) -> None:
    """Create an agent key. The key is printed once."""
    _config, _paths, _box = _bootstrap_services(data_dir or default_data_dir())
    service = AgentService()
    data = service.create(name=name, description=description, expires_in_days=expires_in_days)
    console.print(
        "[bold green]Agent created.[/bold green] Store this key now; it cannot be shown again."
    )
    console.print(f"  Name: {data['name']}")
    console.print(f"  Key:  {data['api_key']}")


@agent_app.command("list")
def agent_list(data_dir: Path = typer.Option(None, help="Data directory")) -> None:
    """List agents and key prefixes."""
    _bootstrap_services(data_dir or default_data_dir())
    rows = AgentService().list()
    table = Table(title="Agents")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Prefix")
    table.add_column("Last seen")
    table.add_column("Active lease")
    for row in rows:
        table.add_row(
            row["name"],
            row["status"],
            row["key_prefix"],
            row.get("last_seen_at") or "-",
            (row.get("active_lease") or {}).get("id", "-"),
        )
    console.print(table)


@agent_app.command("revoke")
def agent_revoke(
    agent_id: str = typer.Argument(..., help="Agent id"),
    data_dir: Path = typer.Option(None, help="Data directory"),
) -> None:
    """Revoke an agent key and its active leases."""
    _bootstrap_services(data_dir or default_data_dir())
    result = AgentService().revoke(agent_id)
    console.print(f"[yellow]Agent revoked.[/yellow] Leases revoked: {result['revoked_leases']}")


@app.command()
def install(
    client: str = typer.Option(
        "generic",
        "--client",
        "-c",
        help="opencode, claude-code, claude-desktop, cursor, vscode, generic-http, generic-stdio",
    ),
    api_key: str = typer.Option(KEY_PLACEHOLDER, "--api-key", help="Agent API key"),
    url: str = typer.Option("", "--url", help="MCP URL (default derived from runtime)"),
    write: bool = typer.Option(False, "--write", help="Write the config file for known clients"),
    path: Path = typer.Option(None, "--path", help="Override the config file path"),
) -> None:
    """Print or write MCP client configuration."""
    from servermind.core.config import RuntimeConfig

    config = RuntimeConfig.from_env()
    mcp_url = url or f"http://{config.host}:{config.port}/mcp"
    snippets = {item["id"]: item for item in build_client_snippets(mcp_url, api_key)}

    key = "generic-http"
    aliases = {
        "generic": "generic-http",
        "claude": "claude-code",
        "copilot": "vscode",
        "vscode-copilot": "vscode",
        "desktop": "claude-desktop",
    }
    key = aliases.get(client, client)
    if key not in snippets:
        console.print(f"[red]Unknown client '{client}'.[/red] Choose from: {', '.join(snippets)}")
        raise typer.Exit(2)
    item = snippets[key]
    console.print(f"[bold]{item['name']}[/bold] ({item['transport']})")
    console.print(item["description"])
    if item.get("command"):
        console.print("\n[bold]Command[/bold]")
        console.print(item["command"])
    console.print("\n[bold]Configuration[/bold]")
    console.print_json(item["snippet"])

    if not write or not item.get("file"):
        return
    if path:
        target = path
    elif key == "claude-desktop":
        appdata = os.environ.get("APPDATA")
        target = (
            Path(appdata) / "Claude" / "claude_desktop_config.json"
            if appdata
            else Path.home() / ".config" / "Claude" / "claude_desktop_config.json"
        )
    else:
        target = Path.cwd() / item["file"]
    _write_client_config(key, target, item)
    console.print(f"\n[green]Wrote {target}[/green]")


def _write_client_config(client_id: str, target: Path, item: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if target.exists():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            backup = target.with_suffix(target.suffix + ".bak")
            target.replace(backup)
            existing = {}
    payload = json.loads(item["snippet"])
    if client_id == "opencode":
        existing.setdefault("$schema", "https://opencode.ai/config.json")
        existing.setdefault("mcp", {})["servermind"] = payload["mcp"]["servermind"]
    elif client_id == "cursor":
        existing.setdefault("mcpServers", {})["servermind"] = payload["mcpServers"]["servermind"]
    elif client_id == "vscode":
        existing.setdefault("servers", {})["servermind"] = payload["servers"]["servermind"]
    elif client_id == "claude-desktop":
        existing.setdefault("mcpServers", {})["servermind"] = payload["mcpServers"]["servermind"]
    else:
        existing = payload
    target.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")


@app.command()
def doctor(data_dir: Path = typer.Option(None, help="Data directory")) -> None:
    """Check the local installation."""
    config = RuntimeConfig.from_env(data_dir=data_dir)
    paths = config.paths()
    paths.ensure()
    table = Table(title="ServerMind doctor")
    table.add_column("Check")
    table.add_column("Result")
    table.add_row("Python", platform.python_version())
    table.add_row("Platform", platform.platform())
    table.add_row("Data directory", str(paths.root))
    table.add_row("Data writable", str(os.access(paths.root, os.W_OK)))
    table.add_row("Database", str(paths.db.exists()))
    table.add_row("runtime.json", str(paths.runtime.exists()))
    table.add_row(
        "Frontend build", str(paths.frontend_dist.exists()) if paths.frontend_dist else "not found"
    )
    table.add_row(
        "Port",
        f"{config.host}:{config.port} ({'free' if _port_available(config.host, config.port) else 'in use'})",
    )
    try:
        import mcp  # noqa: F401
        import paramiko  # noqa: F401
        import sqlalchemy  # noqa: F401

        table.add_row("Dependencies", "ok")
    except Exception as exc:
        table.add_row("Dependencies", f"missing: {exc}")
    console.print(table)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
