# Troubleshooting

## The console says "backend checking" or stays on skeletons

- Confirm `http://127.0.0.1:47831/api/v1/health` returns 200.
- In development, confirm `SERVERMIND_API_URL` in `frontend/next.config.ts` points at the backend port.
- Check the browser console. A stale tab from v1.0 on the same old port can serve cached JavaScript; hard-reload or use the current port.
- Verify the operator token: `GET /api/v1/auth/session` should return JSON, not 401.

## The static console loads but scripts are blocked

Windows can map `.js` to `text/plain`. v2.0 pins JavaScript MIME types before mounting the static console. If you serve `frontend/out` with another web server, configure `.js` as `text/javascript` and `.mjs` as `text/javascript`.

## MCP returns 401

- The key must start with `smk_`.
- The key must be active and unexpired.
- Rotating a key invalidates the old one immediately.
- The `Authorization` header must be `Bearer <key>`.
- For stdio, pass `--api-key` or set `SERVERMIND_API_KEY`.

## `claim_server` returns `SERVER_BUSY`

Another agent holds the exclusive lease. Retry with `claim_server wait=true` to join the queue, inspect `list_servers` for your queue position and estimate, use a shared read-only lease for observation, or ask the operator to publish another slot or create a pool.

## `SERVER_UNAVAILABLE`

The published server is connecting, reconnecting, faulted, or offline. Check **Sessions** and the server's `last_error`. Reconnect or unpublish/republish.

## SSH connection fails

- Test the profile from **Servers → Test connection**.
- Verify host, port, user, key path, and passphrase.
- PPK v3 encrypted keys are not supported; convert to PPK v2 or an unencrypted key.
- Host-key changes are rejected. Inspect the fingerprint in the error and clear the entry from the v2.0 `known_hosts` only after verifying the server.
- Password auth requires the password to be saved in the profile.

## SFTP upload is slow or fails

- Uploads use SFTP pipelining; very large files still depend on link quality.
- Agent uploads are restricted to `agent_upload_roots`. Add the build directory in **Settings**.
- Ensure the remote directory exists and the SSH user can write to it.

## Workflow is stuck

- Open the execution and inspect the last node log.
- Uploads and long commands have their own timeouts.
- Cancel the execution from the run page. A blocking SSH command may still finish remotely.
- A workflow target must be a connected published server or an operator connection.

## Electron app shows a blank screen

- Check `%APPDATA%\ServerMind\logs\desktop.log`.
- Ensure `backend/dist/servermind-backend/servermind-backend.exe` exists.
- Ensure `frontend/out` exists before running electron-builder.
- Verify the sidecar starts manually with the same `--port` and `--data-dir`.

## Port already in use

ServerMind uses 47831/47832 to avoid common ports. If either is occupied, pass a different backend port:

```powershell
servermind serve --port 47851
```

For development, update `SERVERMIND_API_URL` and `frontend/package.json` dev port together.

## Database locked

SQLite uses WAL and a 15-second busy timeout. Prolonged locks usually mean another process is holding a write transaction or the data directory is on a network share. Keep the data directory on a local disk.

## Reset development state

Stop the backend, then remove:

```powershell
Remove-Item .servermind-dev -Recurse -Force
```

This deletes profiles, agents, workflows, logs, and artifacts. Never do this on a data directory you want to keep.

## Fleet operations

- If discovery cannot be created, confirm the CIDR is private and smaller than the configured host limit.
- If a server cannot be claimed, check maintenance mode on the server card and the safe-window and quota settings.
- If a host-key change blocks a connection, open **Fleet ? Trust**, verify the fingerprint, and approve or reject it.
- If a production action returns approval required, call `request_approval` and retry with the approval id, or ask the operator to relax the environment guard.
- If certificate issuance fails, configure `fleet_ssh_ca_key_path` and confirm `ssh-keygen` is on the host PATH.
- If inventory or drift collection fails, confirm the profile can open an operational SSH connection.

## Workflow automation

- If a webhook trigger returns an invalid-token error, copy the trigger secret from **Workflows ? Automation ? Triggers**.
- If a workflow is stuck in **WAITING_APPROVAL**, open **Automation ? Approvals**; a rejected node fails the run.
- If a run is **INTERRUPTED**, use **Resume from checkpoint** on the execution. Checkpoints are written after each node.
- If **Replay** shows mocked nodes, that is expected: replay reuses recorded outputs and does not repeat side effects.
- If a database-query node is rejected, use a read-only `SELECT`, `WITH`, `PRAGMA`, `SHOW`, or `EXPLAIN` statement.
- If email notifications fail, set `workflow_smtp_host` and store the SMTP password as a workflow secret referenced by `workflow_smtp_password_secret`.

## Observability

- If the Observability page is empty, generate activity through the console or an agent; traces and timelines read real commands, leases, and workflows.
- If `/metrics` returns a disabled message, enable **Prometheus endpoint** in Settings.
- If a trace is missing an SSH child span, confirm the command completed after this version started; older commands are not backfilled.
- If the audit chain reports `entry_hash_mismatch`, treat the database as untrusted, export evidence, and restore from a verified backup.
- If alert deliveries fail, open **Observability ? Reliability** and send a test notification; the delivery history shows the exact channel error.
- If the forecast says "not enough samples", lower `forecast_min_points` or wait for more metric snapshots.
- If log tail fails, confirm the published server is connected and the unit, path, or container exists on the target.

## Deployments

- If a build fails, check the stack preset. Next.js and Node presets run a real install/build; point the target at a directory with the expected lockfile or override the build command.
- If packaging reports a possible secret, remove the file from the artifact with an exclude pattern, or adjust the target secret patterns only after review.
- If a deployment is `BLOCKED`, open **Deployments ? Approvals**. A two-person target needs two different operators.
- If a deployment is `DEPLOYMENT_LOCKED`, wait for the active run or ask the operator to break a stale lock from **Schedules & rollout**. Locks expire on their TTL.
- If health fails and the run says `ROLLED_BACK`, the previous release is live again. Inspect the health checks before retrying.
- If the run stops with an unsafe migration, do not force a code rollback. Split the change into an expand release and a later contract release.
- If drift is reported, compare the observed release with the declared current release, then test or redeploy the intended artifact.
- If an agent cannot deploy, confirm the key profile is `deployer`, the target has agent deployment enabled, the grant list includes the agent when set, and the lease has the `deploy` capability.
