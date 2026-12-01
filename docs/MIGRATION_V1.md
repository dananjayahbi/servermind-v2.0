# Migrating from v1.0

v1.0 remains in `servermind-v1.0/` as a reference until v2.0 is accepted.

## What changed

| Area | v1.0 | v2.0 |
|---|---|---|
| Persistence | JSON config + Prisma cache | SQLite (SQLAlchemy) owned by Python |
| UI | Next.js API routes + Prisma | Static Next.js console + FastAPI API |
| Agent model | No agent identity | Named agent keys, hashed at rest |
| Exposure | Agent could call `server_expose` | Operator publishes; agents request access |
| Sessions | Global active session + workflow pool | Unified per-connection runtime |
| Isolation | None | Exclusive time-boxed leases |
| MCP | stdio or SSE, single-session assumptions | Streamable HTTP + stdio bridge, stateless, multi-agent |
| Workflows | Next.js background route | Backend async engine with persisted logs |
| Ports | 17432 / 17435 | 47831 / 47832 |
| Desktop | Not ready | Electron sidecar architecture, no Prisma |

## Data migration

Profiles are not imported automatically. Re-create them in **Servers** or use the API. The v1.0 `config.json` is not modified.

Reasons for manual migration:

- v1.0 stored some secrets in plaintext; v2.0 encrypts them.
- v1.0 allowed PPK/password combinations that v2.0 validates more strictly.
- Host keys should be re-trusted intentionally in the v2.0 store.

If you need to import, read `config.json` from `%APPDATA%\servermind-mcp\config.json` and POST each profile to `/api/v1/profiles`, including the key path or password. Do not copy the v1.0 SQLite/Prisma cache.

## MCP configuration

Replace the old command-only entry with the v2.0 HTTP endpoint or the new stdio bridge. See [MCP_INTEGRATION.md](MCP_INTEGRATION.md).

## Removing v1.0

Once profiles, workflows, and agents are recreated and tested:

1. Stop the v1.0 MCP backend and dashboard.
2. Back up `%APPDATA%\servermind-mcp\`.
3. Delete `servermind-v1.0/`.
4. Keep the v2.0 data directory separate.

## Behavioral differences to expect

- Agents can no longer expose servers.
- Commands require a lease id.
- The first command on a newly claimed server may wait for the SSH connection.
- Published servers reconnect on backend restart; leases expire.
- The UI is light theme only.
- Ports changed; update firewall rules, scripts, and MCP client configs.
