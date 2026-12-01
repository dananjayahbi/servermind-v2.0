# Quick Start

ServerMind v2.0 runs entirely on your machine. It has three pieces:

- **Backend** — FastAPI + SSH runtime + MCP gateway on `http://127.0.0.1:47831`
- **Console** — Next.js operator UI on `http://localhost:47832` in development
- **MCP clients** — connect over `http://127.0.0.1:47831/mcp` or the stdio bridge

Production serves the built console from the backend, so the only URL is `http://127.0.0.1:47831`.

## Requirements

- Python 3.11+ (3.12 or 3.13 recommended; 3.14 works with the pinned dependencies)
- Node.js 20.9+ (Node 24 tested)
- SSH access to the servers you want to manage
- No admin rights, no cloud account, no external service

## Install

```powershell
cd E:\My_GitHub_Repos\servermind-v2.0
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

cd frontend
npm install
```

## Run in development

Terminal 1:

```powershell
$env:SERVERMIND_HOME="$PWD\.servermind-dev"
.\.venv\Scripts\servermind.exe serve --port 47831
```

Terminal 2:

```powershell
cd frontend
npm run dev
```

Open `http://localhost:47832`.

Or use the launcher:

```powershell
.\scripts\dev.ps1
```

## First run

1. Open **Servers → New profile**.
2. Enter the host, user, and either upload a PPK / OpenSSH key or store a password.
3. Use **Test connection** to verify it from the backend.
4. Press **Publish to agents**. This creates the live SSH session and makes it visible on the agent board.
5. Open **Agents → New agent**, name the client, and copy the key once.
6. Open **MCP setup** (`/connect` in the console), paste the key into the key field, and copy the configuration for your client.
7. In the agent, call `list_servers`, then `claim_server`, then use the returned `lease_id` for commands.

## Port policy

ServerMind intentionally avoids common ports.

| Service | Port |
|---|---|
| Backend + MCP | 47831 |
| Console dev server | 47832 |
| Electron sidecar default | 47841+ (first free) |

Override the backend with `--port` or `SERVERMIND_PORT`. The console dev proxy follows `SERVERMIND_API_URL` in `frontend/next.config.ts`.

## Data directory

Default:

- Windows: `%APPDATA%\ServerMind`
- macOS: `~/Library/Application Support/ServerMind`
- Linux: `$XDG_DATA_HOME/servermind` or `~/.local/share/servermind`

Override with `SERVERMIND_HOME` or `--data-dir`.

Contents include the SQLite database, encrypted credential key, audit log, known hosts, uploaded artifacts, runtime token, and agent uploads. The encrypted secret key is owner-only.

## Stop and restart

`Ctrl+C` stops the backend. Published servers reconnect automatically on restart if `auto_start` is enabled, but active leases are expired on restart so agents must re-acquire them.
