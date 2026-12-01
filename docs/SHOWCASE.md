# Showcase: reference scenarios

These are reference deployments built from the local sandbox. They show what the pieces look like
together; they are not customer case studies and do not describe a real production fleet.

## Scenario 1: storefront release

**Shape:** two web nodes behind a service, one worker, one database. Source in
`examples/reference-app`.

1. **Import** `inventory.example.json` and confirm the preview flags the intentionally broken entry
   while the four real hosts are ready.
2. **Publish** `web-1` and `web-2` from the operator console. The MCP board shows the leases and the
   connection state.
3. **Create targets** from `deploy/web.json` (Next.js preset) and `deploy/worker.json` (custom).
4. **Run a release.** The typed pipeline executes preflight, quality gate, local build, package,
   transfer, verify, stage, dependencies, migrations, atomic switch, graceful reload, health, smoke,
   and promote. A health failure after the switch rolls back only when migrations are reversible.
5. **Inspect** the release registry: immutable, hash-addressed releases with `current` and
   `previous` pointers.
6. **Verify** with `scripts/verify.sh`, which checks the unit and the health endpoint.

## Scenario 2: agent-driven incident triage

1. An agent requests access to `web-1` and receives an exclusive, time-boxed lease with `commands`
   and `files` capabilities.
2. The agent runs an inspection workflow (a gallery template) that collects `df`, `uptime`, and
   service state.
3. The workflow writes an artifact; the agent reads it back and reports.
4. A risky remediation command is risk-scored and requires an approval bound to the agent and the
   exact command. The approval is single-use and expires.
5. The lease is released; audit shows the full chain, and the reliability board shows a healthy
   plane with no open circuit breakers.

## Scenario 3: recovery drill

1. The operator starts a restore drill; the backup is verified and restored to a staging copy.
2. Integrity passes; the staging copy is removed.
3. A chaos scenario injects an orphaned background job; reconciliation returns it to the queue.
4. The status board records the sequence in its bounded history.

## What this demonstrates

- Operators publish servers; agents only request access.
- Leases are exclusive by default, time-boxed, and enforced on every operation.
- Deployment keeps the build local and ships an immutable artifact.
- Reliability features are exercised without touching a real host.
- Everything above runs against loopback mock hosts started from **Ecosystem → Demo**.
