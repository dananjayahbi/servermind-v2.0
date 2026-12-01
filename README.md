# ServerMind v2.0

Local-first SSH control plane for AI agents, with an operator console, universal MCP gateway, exclusive server leases, workflows, audit, and an Electron-ready architecture.

- Plan: [PLAN.md](PLAN.md)
- Expansion ideas: [IDEAS.md](IDEAS.md)
- Quick start: [docs/QUICKSTART.md](docs/QUICKSTART.md)
- Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- API reference: [docs/API.md](docs/API.md)
- MCP integration: [docs/MCP_INTEGRATION.md](docs/MCP_INTEGRATION.md)
- Developer platform: [docs/DEVELOPER_PLATFORM.md](docs/DEVELOPER_PLATFORM.md)
- Integrations: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md)
- AI assistance: [docs/AI.md](docs/AI.md)
- Collaboration: [docs/COLLABORATION.md](docs/COLLABORATION.md)
- Scale: [docs/SCALE.md](docs/SCALE.md)
- Reliability: [docs/RELIABILITY.md](docs/RELIABILITY.md)
- Ecosystem: [docs/ECOSYSTEM.md](docs/ECOSYSTEM.md)
- Benchmarks: [docs/BENCHMARKS.md](docs/BENCHMARKS.md)
- Showcase: [docs/SHOWCASE.md](docs/SHOWCASE.md)
- Certification: [docs/CERTIFICATION.md](docs/CERTIFICATION.md)
- Operator experience: [docs/UX.md](docs/UX.md)
- Help and learning: [docs/HELP.md](docs/HELP.md)
- Accessibility: [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md)
- API versioning: [docs/API_VERSIONING.md](docs/API_VERSIONING.md)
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
- Data and persistence: optional PostgreSQL, a signed domain-event outbox with retries and dead-letter replay, verified WAL-safe backups and point-in-time recovery, per-table retention with cold archives, migration history with rollback notes, key-ring rotation, isolated workspaces with portable import/export, and an analytics read replica.
- Developer platform: Python and TypeScript SDKs, an expanded CLI with shell completions, OpenAPI-generated endpoint maps, local plugins with custom workflow nodes and scoped MCP tools, signed webhook delivery history, a GitHub App integration, a Pulumi provider, a VS Code extension, a mock SSH/SFTP sandbox, and reference applications.
- Integrations: repo webhooks, chat/email/push/incident notifications, Jira/Linear issues, S3 artifacts, Vault/1Password/Bitwarden secrets, Ansible, Terraform, Grafana, Cloudflare, Kubernetes/Proxmox inventory, and Kafka/NATS event publishing.
- Operator experience: intent-first command center, configurable widgets, activity heatmaps, release timeline, topology preview, tiled terminals, remote file editor with diff, runbook runner, saved views, global search, keyboard-first navigation, PWA offline shell, onboarding, contextual help, notification center, comparison view, density/motion preferences, light palettes, RTL, and accessibility pass.
- Help and learning: a one-directional operator path with 31 page-linked lessons, a page-by-page guide for every console workspace, tickable playbooks for real jobs, progress saved per browser, and docs deep links.
- Desktop distribution: signing hooks, staged auto-updates, tray status and quick actions, native notifications, launch at login, remote backend mode, offline shell, multiple windows, deep links, portable mode, opt-in crash diagnostics, and headless server mode.
- AI-native assistance: local workflow drafts, command explanations, incident triage, anomaly detection, runbook synthesis, policy-bound self-healing, agent memory, semantic search, deploy risk, change impact, release notes, postmortems, chat-ops, evaluations, contract regression, and decision traces. No external model is called.
- Collaboration: comments and handoffs, presence, scoped expiring share links, quorum approvals, on-call rotations, incident channels, team workspace grants, audit review sign-off, and postmortem templates.
- Scale: durable background jobs, worker pool and queue abstraction, admission/backpressure visibility, output spill-to-disk, TTL cache, fair-scheduling reporting, monthly rollups, event-bus counters, stateless gateway metadata, and a concurrency load harness.
- Reliability: supervised backend restart with backoff, boot reconciliation, checkpoint resume, per-host circuit breakers, failure-isolated events, degradations, chaos injection, safe runbooks, scheduled restore drills, synthetic health, dependency checks, and error-budget alerts.
- Ecosystem: template gallery, guided v1.0 import with preview, loopback demo fleet, searchable docs, walkthroughs, a checksum-verified community registry, a realistic reference app, a reproducible benchmark suite, a showcase, and an operator certification checklist.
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
