# ServerMind v2.0

Local-first SSH control plane for AI agents, with an operator console, universal MCP gateway, exclusive server leases, workflows, audit, and an Electron-ready architecture.

- Plan: [PLAN.md](PLAN.md)
- Expansion ideas: [IDEAS.md](IDEAS.md)
- Quick start: [docs/QUICKSTART.md](docs/QUICKSTART.md)
- Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- API reference: [docs/API.md](docs/API.md)
- MCP integration: [docs/MCP_INTEGRATION.md](docs/MCP_INTEGRATION.md)
- Security: [docs/SECURITY.md](docs/SECURITY.md)
- Desktop: [docs/ELECTRON.md](docs/ELECTRON.md)
- Migration from v1.0: [docs/MIGRATION_V1.md](docs/MIGRATION_V1.md)
- Troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)

## What it does

- Store SSH server profiles and connect over PPK, OpenSSH key, or password.
- Publish a server to the agent board. Agents can see it, but only you can expose it.
- Agents claim an exclusive, time-boxed lease. One writer per server, enforced in the database.
- Shared read-only observers, wait queues, reservations, preemption, atomic bundles, quotas, per-class TTLs, heartbeat grace, and dead-agent reclaim.
- Lease-level capabilities, intent annotations, break-glass justification, safe hours, server pools, and utilization/contention analytics.
- Fleet operations: import SSH/Ansible/CSV inventory, approval-gated discovery, groups, bastions, host-key trust, preflight, runbooks, health scores, maintenance, blueprints, topology, inventory, drift, metric alerts, SSH certificates, session recordings, decommissioning, environment guards, and address drift.
- Agents use the same MCP tools over Streamable HTTP or a stdio bridge.
- Role profiles, capability discovery, typed tool contracts, resources, and prompts.
- Dry runs, command risk analysis, approval gates, idempotent retries, and per-key budgets.
- Read-only file inspection, directory sync, allowlisted service control, and lease-scoped tunnels.
- Workspace context for stateless clients and operator-approved peer gateway federation.
- Operate a live terminal, upload files, open tunnels, inspect host statistics, and run visual workflows.
- Workflow automation: parallel DAG branches, loops and pool loops, sub-workflows, retries, timeouts, compensation, checkpoints, replay, approvals, pause/resume/step, typed inputs/outputs, runtime secrets, webhook/cron/file triggers, versions, dry runs, snippets, execution diff, and per-run limits.
- Observability: traces and waterfalls, correlation search, incident timelines, SLO error budgets, anomaly detection, cost attribution, latency histograms, contention dashboards, saved searches, session playback, hash-chained audit with anchors, Prometheus, OTLP, and SIEM export, and capacity forecasting.
- Deployment and release engineering: native zero-downtime pipelines with immutable signed artifacts, target policies, atomic symlink switches, health-gated promotion and automatic rollback, canary and parallel rollouts, approvals, migration planning, release diffs, drift and parity checks, scheduled windows, signed webhooks, and one-click rollback.
- Every action is auditable and streamed to the console in real time.

## Development

```powershell
# Install
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cd frontend
npm install
cd ..

# Terminal 1 — backend
$env:SERVERMIND_HOME="$PWD\.servermind-dev"
.\.venv\Scripts\servermind.exe serve --port 47831

# Terminal 2 — console
cd frontend
npm run dev
```

Start everything with `scripts/dev.ps1` on Windows, or run the two commands above in separate terminals.

Backend: http://127.0.0.1:47831
Frontend dev: http://localhost:47832

For a production-style local run, build the static console and let the backend serve it:

```powershell
cd frontend
npm run build:desktop
cd ..
.\.venv\Scripts\servermind.exe serve --port 47831
```

Then open http://127.0.0.1:47831.

The console discovers the backend token from the local runtime file through a loopback-only bootstrap endpoint. No token needs to be pasted into the browser.
