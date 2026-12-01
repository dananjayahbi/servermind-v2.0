# Reference application: web + worker + database

A realistic ServerMind scenario you can evaluate without touching a real host. It models a small
commerce stack:

| Role | Hosts | Purpose |
|---|---|---|
| `web` | `web-1`, `web-2` | Next.js frontend behind a systemd unit |
| `worker` | `worker-1` | Background jobs, restartable independently |
| `db` | `db-1` | PostgreSQL, guarded by maintenance windows |

Everything here targets the local sandbox or demo fleet. Replace hostnames only after you have
reviewed the target definition and health checks.

## Contents

- `inventory.example.json` — a ServerMind v1.0 config you can preview in **Ecosystem → Import**.
- `deploy/web.json` — deployment target for the Next.js preset.
- `deploy/worker.json` — deployment target for a custom worker command.
- `workflows/release-web.json` — a release workflow draft you can post to `/api/v1/workflows`.
- `runbooks/` — disk pressure, restart verification, and certificate renewal.
- `scripts/verify.sh` — a smoke check you can run after a release.

## Walkthrough

1. Start the demo fleet: **Ecosystem → Demo → Start** (loopback only).
2. Import `inventory.example.json` without publishing, then publish one profile as `web-1`.
3. Open **Deployments**, create a target from `deploy/web.json`, and point it at `web-1`.
4. Run the release. Watch preflight, build, transfer, switch, and health phases.
5. Open **Workflows**, paste `workflows/release-web.json`, and run it against the same target.
6. Attach `runbooks/disk-pressure.md` to the host and run it after a simulated failure.

## Notes

- `deploy/web.json` uses `servermind-preset: nextjs`. Replace `source_dir` with your own checkout.
- The workflow intentionally stops before `notify` when health fails; the deployment service rolls
  back only when migrations are reversible.
- The inventory deliberately contains one invalid entry so the import preview demonstrates
  validation and warnings.
