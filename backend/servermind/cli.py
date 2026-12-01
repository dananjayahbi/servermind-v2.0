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

import httpx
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
    try:
        with _api_client(data_dir) as client:
            health = client.get("/api/v1/health").raise_for_status().json()
            table.add_row("API health", health.get("status", "unknown"))
            overview = client.get("/api/v1/data/overview").raise_for_status().json()
            schema = overview.get("schema") or {}
            table.add_row(
                "Schema",
                f"v{schema.get('current', 0)} / supported v{schema.get('supported', 0)}",
            )
            plugins = client.get("/api/v1/plugins").raise_for_status().json()
            table.add_row("Plugins", str(len(plugins.get("plugins") or [])))
    except Exception as exc:
        table.add_row("API", f"unreachable ({exc.__class__.__name__})")
    console.print(table)


def _api_base(data_dir: Path | None, url: str = "") -> str:
    if url:
        return url.rstrip("/")
    config = RuntimeConfig.from_env(data_dir=data_dir)
    return f"http://{config.host}:{config.port}"


def _api_client(
    data_dir: Path | None = None,
    url: str = "",
    token: str = "",
) -> httpx.Client:
    base = _api_base(data_dir, url)
    resolved = token or os.environ.get("SERVERMIND_OPERATOR_TOKEN") or ""
    if not resolved:
        config = RuntimeConfig.from_env(data_dir=data_dir)
        runtime = config.paths().runtime
        try:
            resolved = str(json.loads(runtime.read_text(encoding="utf-8")).get("operator_token") or "")
        except (OSError, ValueError):
            resolved = ""
    client = httpx.Client(base_url=base, timeout=45)
    if not resolved:
        try:
            resolved = str(client.get("/api/v1/auth/session").json().get("token") or "")
        except Exception:
            resolved = ""
    if resolved:
        client.headers["Authorization"] = f"Bearer {resolved}"
    return client


def _print_json(value: Any) -> None:
    console.print_json(json.dumps(value, default=str))


profiles_app = typer.Typer(help="Server profiles")
leases_app = typer.Typer(help="Leases and queues")
runs_app = typer.Typer(help="Workflow executions")
deploys_app = typer.Typer(help="Deployment targets and runs")
app.add_typer(profiles_app, name="profiles")
app.add_typer(leases_app, name="leases")
app.add_typer(runs_app, name="runs")
app.add_typer(deploys_app, name="deploys")


@profiles_app.command("list")
def profiles_list(
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """List server profiles."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/profiles").raise_for_status().json()
    table = Table(title="Profiles")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("Host")
    table.add_column("Environment")
    table.add_column("Published")
    for row in rows:
        table.add_row(
            row["id"][:8],
            row["display_name"],
            f"{row['username']}@{row['hostname']}:{row['port']}",
            row.get("environment") or "dev",
            "yes" if row.get("published") else "no",
        )
    console.print(table)


@profiles_app.command("create")
def profiles_create(
    name: str = typer.Option(..., help="Display name"),
    hostname: str = typer.Option(..., help="Hostname or IP"),
    username: str = typer.Option(..., help="SSH username"),
    port: int = typer.Option(22, help="SSH port"),
    auth_method: str = typer.Option("password", help="password, ppk, or agent"),
    password: str = typer.Option("", help="Password (password auth)"),
    ppk_path: str = typer.Option("", help="PPK file path (ppk auth)"),
    environment: str = typer.Option("dev", help="prod, staging, dev, or lab"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Create a server profile."""
    payload = {
        "display_name": name,
        "hostname": hostname,
        "port": port,
        "username": username,
        "auth_method": auth_method,
        "environment": environment,
    }
    if password:
        payload["password"] = password
    if ppk_path:
        payload["ppk_file_path"] = ppk_path
    with _api_client(data_dir, url) as client:
        result = client.post("/api/v1/profiles", json=payload).raise_for_status().json()
    console.print(f"[green]Created profile {result['id']}[/green] {result['display_name']}")


@leases_app.command("list")
def leases_list(
    status: str = typer.Option("", help="ACTIVE, EXPIRED, RELEASED"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """List leases."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/leases", params={"status": status or None}).raise_for_status().json()
    table = Table(title="Leases")
    for column in ("ID", "Agent", "Server", "Mode", "Status", "Expires"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            row["id"][:8],
            (row.get("agent") or {}).get("name", "-"),
            (row.get("published_server") or {}).get("alias", "-"),
            row.get("mode", "EXCLUSIVE"),
            row["status"],
            row.get("expires_at") or "-",
        )
    console.print(table)


@leases_app.command("release")
def leases_release(
    lease_id: str = typer.Argument(..., help="Lease id"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Release a lease."""
    with _api_client(data_dir, url) as client:
        result = client.delete(f"/api/v1/leases/{lease_id}").raise_for_status().json()
    _print_json(result)


@leases_app.command("queue")
def leases_queue(
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Show the waiting queue."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/leases/queue").raise_for_status().json()
    table = Table(title="Lease queue")
    for column in ("ID", "Agent", "Server", "Priority", "Status"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            row["id"][:8],
            (row.get("agent") or {}).get("name", "-"),
            (row.get("published_server") or {}).get("alias", "-"),
            str(row.get("priority", 50)),
            row.get("status", "-"),
        )
    console.print(table)


@leases_app.command("claim")
def leases_claim(
    server: str = typer.Option(..., help="Published server alias"),
    agent_key: str = typer.Option(..., envvar="SERVERMIND_AGENT_KEY", help="Agent API key"),
    ttl: int = typer.Option(900, help="Lease TTL in seconds"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Claim a lease as an agent."""
    base = _api_base(None, url)
    with httpx.Client(base_url=base, timeout=45) as client:
        response = client.post(
            "/api/v1/agent/ops",
            headers={"Authorization": f"Bearer {agent_key}"},
            json={"method": "claim_server", "args": {"server": server, "ttl_seconds": ttl}},
        )
    _print_json(response.raise_for_status().json())


@runs_app.command("list")
def runs_list(
    limit: int = typer.Option(20, help="Rows to show"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """List workflow executions."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/executions", params={"limit": limit}).raise_for_status().json()
    table = Table(title="Workflow runs")
    for column in ("ID", "Workflow", "Status", "Trigger", "Started"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            row["id"][:8],
            row.get("workflow_name") or row.get("workflow_id", "-"),
            row.get("status", "-"),
            row.get("trigger", "-"),
            row.get("started_at") or "-",
        )
    console.print(table)


@runs_app.command("show")
def runs_show(
    execution_id: str = typer.Argument(..., help="Execution id"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Show one execution."""
    with _api_client(data_dir, url) as client:
        result = client.get(f"/api/v1/executions/{execution_id}").raise_for_status().json()
    _print_json(result)


@deploys_app.command("list")
def deploys_list(
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """List deployment targets."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/deployments/targets").raise_for_status().json()
    table = Table(title="Deployment targets")
    for column in ("ID", "Name", "App", "Environment", "Current", "Status"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            row["id"][:8],
            row["name"],
            row.get("app_name", "-"),
            row.get("environment", "-"),
            row.get("current_release_id", "-")[:20],
            row.get("status", "-"),
        )
    console.print(table)


@deploys_app.command("releases")
def deploys_releases(
    limit: int = typer.Option(20, help="Rows to show"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """List releases."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/deployments/releases", params={"limit": limit}).raise_for_status().json()
    table = Table(title="Releases")
    for column in ("Release", "App", "Status", "Commit", "Built"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            str(row.get("release_id", "-"))[:22],
            row.get("app_name", "-"),
            row.get("status", "-"),
            str(row.get("commit_sha") or "-")[:10],
            str(row.get("built_at") or "-"),
        )
    console.print(table)


@deploys_app.command("runs")
def deploys_runs(
    limit: int = typer.Option(20, help="Rows to show"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """List deployment runs."""
    with _api_client(data_dir, url) as client:
        rows = client.get("/api/v1/deployments/runs", params={"limit": limit}).raise_for_status().json()
    for row in rows:
        console.print(
            f"[bold]{row['id'][:8]}[/bold] {row.get('status')} {row.get('release_id')} "
            f"phase={row.get('phase')} target={row.get('target_id')}"
        )


@deploys_app.command("start")
def deploys_start(
    target: str = typer.Option(..., help="Target id or name"),
    release: str = typer.Option(..., help="Release id"),
    canary: bool = typer.Option(False, help="Deploy to the canary target first"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Start a deployment."""
    with _api_client(data_dir, url) as client:
        result = client.post(
            "/api/v1/deployments/runs",
            json={"target_id": target, "release_id": release, "canary": canary},
        ).raise_for_status().json()
    _print_json(result)


@deploys_app.command("rollback")
def deploys_rollback(
    target: str = typer.Option(..., help="Target id or name"),
    release: str = typer.Option(..., help="Release id to restore"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Roll a target back to a retained release."""
    with _api_client(data_dir, url) as client:
        result = client.post(
            f"/api/v1/deployments/targets/{target}/rollback",
            json={"release_id": release},
        ).raise_for_status().json()
    _print_json(result)


@app.command()
def logs(
    limit: int = typer.Option(50, help="Rows to show"),
    category: str = typer.Option("", help="Audit category"),
    level: str = typer.Option("", help="INFO, WARNING, ERROR"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Tail the audit log."""
    with _api_client(data_dir, url) as client:
        result = client.get(
            "/api/v1/logs",
            params={
                "limit": limit,
                "category": category or None,
                "level": level or None,
            },
        ).raise_for_status().json()
    rows = result.get("items") or result.get("entries") or result
    table = Table(title="Audit log")
    for column in ("Time", "Category", "Level", "Action", "Message"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            row.get("timestamp", row.get("ts", "-")),
            row.get("category", "-"),
            row.get("level", "-"),
            row.get("action", "-"),
            (row.get("message") or "")[:100],
        )
    console.print(table)


@app.command()
def completions(
    shell: str = typer.Argument("powershell", help="powershell, bash, or zsh"),
) -> None:
    """Print a shell completion script."""
    commands = "serve headless mcp agent profiles leases runs deploys logs doctor install version completions sandbox"
    if shell.lower() in {"powershell", "pwsh"}:
        console.print(
            f"Register-ArgumentCompleter -Native -CommandName servermind -ScriptBlock {{\n"
            f"  param($wordToComplete, $commandAst, $cursorPosition)\n"
            f"  $commands = '{commands}'.Split(' ')\n"
            f"  $commands | Where-Object {{ $_ -like \"$wordToComplete*\" }} | ForEach-Object {{\n"
            f"    [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)\n"
            f"  }}\n"
            f"}}"
        )
        return
    if shell.lower() == "bash":
        console.print(
            "_servermind_completion() {\n"
            "  local cur=\"${COMP_WORDS[COMP_CWORD]}\"\n"
            f"  COMPREPLY=( $(compgen -W \"{commands}\" -- \"$cur\") )\n"
            "}\n"
            "complete -F _servermind_completion servermind"
        )
        return
    if shell.lower() == "zsh":
        console.print(
            "#compdef servermind\n"
            "_servermind() {\n"
            f"  compadd -- {commands}\n"
            "}\n"
            "compdef _servermind servermind"
        )
        return
    console.print("[red]shell must be powershell, bash, or zsh[/red]")
    raise typer.Exit(2)


@app.command()
def headless(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(47831, help="Bind port"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    allow_remote: bool = typer.Option(False, "--allow-remote", help="Allow a non-loopback bind"),
) -> None:
    """Run the backend without the desktop shell."""
    import uvicorn

    loopback = host in {"127.0.0.1", "localhost", "::1"}
    if not loopback and not allow_remote:
        console.print("[red]Refusing a non-loopback bind without --allow-remote.[/red]")
        console.print("Put TLS and an authenticating reverse proxy in front before exposing it.")
        raise typer.Exit(2)
    config = RuntimeConfig.from_env(data_dir=data_dir, host=host, port=port)
    config.paths().ensure()
    from servermind.main import create_app

    console.print(f"[bold]ServerMind {__version__} headless[/bold]")
    console.print(f"  Console: http://{host}:{port}")
    console.print(f"  MCP:     http://{host}:{port}/mcp")
    console.print(f"  Data:    {config.data_dir}")
    uvicorn.run(create_app(config), host=host, port=port, log_level=config.log_level.lower(), access_log=False)


sandbox_app = typer.Typer(help="Local mock SSH fleet")
app.add_typer(sandbox_app, name="sandbox")


@sandbox_app.command("start")
def sandbox_start(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(2222, help="Bind port (0 picks a free port)"),
    root: Path = typer.Option(None, help="Sandbox filesystem root"),
) -> None:
    """Run a local mock SSH/SFTP server until interrupted."""
    from servermind.sandbox import MockSSHServer

    server = MockSSHServer(host=host, port=port, root=root)
    info = server.start()
    console.print("[bold green]Mock SSH sandbox running[/bold green]")
    console.print(f"  Host:     {info['host']}:{info['port']}")
    console.print(f"  Username: {info['username']}")
    console.print(f"  Password: {info['password']}")
    console.print(f"  Root:     {info['root']}")
    console.print("Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()
        console.print("Sandbox stopped.")


@sandbox_app.command("seed")
def sandbox_seed(
    host: str = typer.Option("127.0.0.1", help="Sandbox host"),
    port: int = typer.Option(2222, help="Sandbox port"),
    alias: str = typer.Option("sandbox-1", help="Published server alias"),
    username: str = typer.Option("sandbox", help="Sandbox username"),
    password: str = typer.Option("sandbox", help="Sandbox password"),
    data_dir: Path = typer.Option(None, help="Data directory"),
    url: str = typer.Option("", help="Backend URL"),
) -> None:
    """Create a profile and published server for a running sandbox."""
    with _api_client(data_dir, url) as client:
        profile = client.post(
            "/api/v1/profiles",
            json={
                "display_name": alias,
                "hostname": host,
                "port": port,
                "username": username,
                "auth_method": "password",
                "password": password,
                "environment": "lab",
                "server_class": "sandbox",
            },
        ).raise_for_status().json()
        published = client.post(
            "/api/v1/servers/published",
            json={"profile_id": profile["id"], "alias": alias},
        ).raise_for_status().json()
    console.print(f"[green]Seeded {alias}[/green] profile={profile['id']} published={published['id']}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
