# Architecture

## Overview

ServerMind v2.0 is a local control plane composed of:

1. **FastAPI backend** — the only stateful service. It owns SQLite, the SSH runtime, leases, audit, workflows, WebSockets, and the MCP endpoint.
2. **Next.js console** — a client-rendered operator UI. It has no database access and no business logic.
3. **MCP transports** — Streamable HTTP at `/mcp` and a stdio bridge that forwards to the same HTTP API.
4. **Electron shell** — a future desktop wrapper that launches a frozen backend sidecar and loads the exported console.

```
Agents (many)
   │  Streamable HTTP or stdio bridge
   ▼
MCP gateway ── per-request agent key ──┐
                                       ▼
                              FastAPI backend
                       ┌──────────────┼──────────────┐
                       ▼              ▼              ▼
                  SSH runtime     Lease engine    Workflow engine
                       │              │              │
                       └──────────────┼──────────────┘
                                      ▼
                              SQLite (WAL)
                                      │
                                      ▼
                              Operator console
```

## Backend modules

| Path | Responsibility |
|---|---|
| `servermind/main.py` | App factory, middleware, static hosting, lifespan |
| `servermind/app_state.py` | Composition root and startup reconciliation |
| `servermind/core/` | Config, security, events, error taxonomy |
| `servermind/db/` | SQLAlchemy models, engine, migrations, seed |
| `servermind/ssh/` | Connection runtime, PPK, exec, shell, SFTP, keep-alive, reconnect |
| `servermind/services/` | Profiles, agents, published servers, leases, access, commands, uploads, tunnels, settings, workflows, analytics, audit |
| `servermind/mcp/` | Tool catalogue, direct operations, HTTP client, stdio bridge |
| `servermind/workflows/` | Template seed data and async execution engine |
| `servermind/api/` | REST routers, auth dependencies, WebSockets |

## Core concepts

### Profile

Saved SSH target and policy. Credentials are encrypted at rest with a local Fernet key. The API never returns passwords or passphrases; it returns `has_password`, `has_sudo_password`, and `has_passphrase`.

### Published server

A live SSH connection the operator has deliberately exposed to agents. A profile can be published multiple times under different aliases to create isolated slots. Agents can see published servers but cannot create them.

### Lease

An exclusive, time-boxed claim by one agent on one published server. The database enforces at most one `ACTIVE` lease per published server with a partial unique index. Every authorized agent action slides the expiry forward. Expired leases are swept every five seconds and checked on every operation.

### Connection runtime

Every live SSH session is an `SSHConnection` with its own:

- state machine (`CONNECTING`, `CONNECTED`, `RECONNECTING`, `FAULT`, `DISCONNECTED`)
- keep-alive engine (transport + application heartbeat)
- reconnect policy with exponential backoff and jitter
- execution lock, so unrelated servers never block each other
- optional web PTY and agent PTY shells

### Workflows

Workflows are stored as JSON graphs and executed by the backend. The runner performs a topological sort, interpolates `{{variables}}`, executes each node, persists node logs, streams progress events, and supports cancellation. Node types: trigger, command, script, write file, upload artifact, local path upload, local build, variable, condition, validation, delay, note.

## Event model

A single WebSocket at `/ws/events` streams:

- `log.entry`
- `connection.state`
- `published.changed`
- `lease.changed`
- `access.changed`
- `agent.changed`
- `command.changed`
- `workflow.changed`
- `config.changed`
- `upload.progress`

The console subscribes with the operator token and invalidates targeted TanStack Query caches. Polling remains as a fallback for connection lists and health.

## Security boundaries

- Loopback bind and host validation
- Origin checks on state-changing requests and WebSockets
- Operator token for the console
- Hashed agent keys for MCP and agent API
- Lease ownership checks on every agent operation
- Encrypted credential storage
- Private known-hosts store
- Audit redaction
- Per-agent rate limiting

See [SECURITY.md](SECURITY.md).

## Persistence and migrations

SQLite runs in WAL mode with a 15-second busy timeout and foreign keys enabled. The schema is versioned with `PRAGMA user_version`; the database is backed up before an upgrade. Tables include profiles, agents, published servers, leases, access requests, audit events, command records, workflows, executions, artifacts, settings, metrics, and tunnels.

## Why no Prisma

Prisma deploys a generated client plus a platform-specific query engine. Under Electron/ASAR that combination regularly fails to package, requires asar unpacking, and adds a second schema/migration system. ServerMind keeps all persistence in Python, so the desktop build contains no Node native modules and no Prisma engine. The console is static files served by the backend.

## Desktop topology

```
Electron main
  ├─ finds a free high port
  ├─ spawns servermind-backend.exe
  │    ├─ data in app.getPath("userData")/data
  │    └─ serves console from resources/console
  └─ BrowserWindow → http://127.0.0.1:<port>/dashboard
```

See [ELECTRON.md](ELECTRON.md).
