# Security

ServerMind is designed for a single operator on a single machine. It protects the operator and agents from each other on that machine; it is not a public internet service.

## Threat model

In scope:

- Other local users
- Malicious websites attempting loopback requests or CSRF
- One agent trying to use another agent's server
- An agent trying to expose a server on its own
- Credential leakage through APIs, logs, or events
- Accidental SSH host-key changes
- Untrusted local paths used for uploads

Out of scope by default:

- Remote network attackers
- Multi-tenant cloud isolation
- Compromised OS accounts
- Malicious SSH servers beyond standard host-key verification

## Controls

### Network

- Binds `127.0.0.1` only.
- Validates the `Host` header and rejects non-loopback hosts.
- Validates `Origin` on state-changing requests and WebSockets.
- CORS is restricted to loopback origins and `app://servermind`.
- The MCP endpoint and agent API require a bearer key on every request.

### Operator authentication

- A random operator token is generated per backend process.
- It is written to `runtime.json` with owner-only permissions.
- The console bootstraps the token through a loopback-only, origin-checked endpoint.
- The token is held in memory/sessionStorage, not a long-lived cookie.

### Agent authentication

- Agent keys are `smk_` prefixed random values.
- Only a SHA-256 hash and a 14-character display prefix are stored.
- Keys are shown once at creation or rotation.
- Revocation is immediate and also revokes the agent's active leases.
- Optional expiry.
- Per-key rate limiting (default 600 requests/minute).
- Per-key concurrency and output-byte budgets.
- Role profiles bundle scopes; custom keys use an explicit scope set.
- Tool allowlists can further narrow what a key may call.
- Scopes are stored and enforced by tool availability.

### Authorization

- Only the operator can publish a server.
- Agents can request access, but approval is manual.
- Every command, upload, stats call, and terminal input requires a valid active lease.
- Lease ownership is checked against the authenticated agent id.
- Lease expiry is enforced on every operation and by a five-second sweeper.
- The database enforces one active exclusive lease per published server with a partial unique index; shared read-only observers can coexist with the writer.
- Command and path argument policies are enforced before every mutating operation.
- Lease capabilities narrow a lease to commands, files, deploy, terminal, and observation; every tool checks the capability it needs.
- Safe hours and blackout windows block exclusive claims and mutating actions unless a justified break-glass lease is used.
- Break-glass leases require at least 20 characters of justification, are capped by `lease_break_glass_max_ttl_sec`, and are audited.
- Quotas apply per agent, role, and team; zero or blank means unlimited.
- A dead agent's leases are reclaimed after `lease_dead_agent_sec`, and preempted leases leave a checkpoint plus a resume queue entry.
- Queue entries, reservations, and pools are operator-visible and audited.
- Risky commands require an operator approval unless the key is explicitly allowed to auto-approve.
- Approvals are single-use, expire, and are bound to the exact command or arguments.
- Agent-scoped tunnels are bound to a lease and closed when it ends.
- Service control is denied unless the unit matches the operator's allowlist.
- Mutating tools accept idempotency keys so retries cannot repeat an action.

### Secrets at rest

- SSH passwords, sudo passwords, and key passphrases are encrypted with Fernet.
- The Fernet key is stored in `secret.key` with owner-only permissions.
- The API never returns secret values; it returns presence flags.
- PPK/OpenSSH keys remain in the operator-controlled key directory or an external path.
- Key material is held in memory only for the connection lifetime.

### Secrets in logs

- Audit payloads are recursively redacted for passwords, passphrases, tokens, key hashes, private-key blocks, and `smk_` keys.
- Command previews are redacted and length-limited.
- The runtime token is never logged.

### Uploads

- Artifact uploads are streamed to the data directory with a 2 GiB cap.
- Agent local-path uploads are restricted to configured roots (home and temp by default) plus the ServerMind data directory.
- Path traversal is prevented with basename sanitization and resolved-path checks.
- Remote paths are validated for non-empty values.

### SSH

- Private known-hosts store.
- Trust on first use; changed host keys are rejected.
- Authentication supports PPK v2 (encrypted/unencrypted), PPK v3 unencrypted, OpenSSH/PEM keys, and passwords.
- Host keys are SHA-256 fingerprinted in errors.
- No agent or telemetry connections are made.

## Operational recommendations

- Run under a dedicated non-admin OS account if possible.
- Keep `SERVERMIND_HOME` on an encrypted disk.
- Use a distinct agent key per client; never share keys.
- Rotate keys when a laptop or client is retired.
- Review the **Access** queue before publishing.
- Use the **Leases** page to revoke suspicious claims.
- Keep SSH users least-privileged on remote hosts.
- Do not expose port 47831 through a router, tunnel, or reverse proxy without adding TLS and an authentication layer. That configuration is unsupported by default.

## Incident response

1. Revoke the agent key in **Agents**.
2. Revoke active leases in **Leases**.
3. Unpublish the affected server.
4. Rotate the agent key and, if needed, the SSH credentials on the target.
5. Review **Audit log** filtered by agent id, lease id, or connection id.
6. Export the audit log for retention.
7. Restart the backend to rotate the operator token.

## Reporting

This is a personal local tool. If it is adapted for a team, add an authentication layer, TLS, per-user accounts, and a security review before exposing it beyond loopback.

## Fleet trust controls

- Imports are previews; nothing is created until the operator commits.
- Discovery jobs are created as `PENDING_APPROVAL`, are private-range-only by default, and never auto-trust findings.
- Host-key changes stop the connection and open a trust review; approving re-pins on the next connection.
- Environment guards require approval for production mutations by default and are enforced in the agent operations layer.
- Session recordings capture command text, exit status, and jump paths; they can be disabled in Settings.
- Decommissioning archives profile, runbook, inventory, desired-state, and topology data before revoking access.

## Workflow trust controls
- Approval nodes pause the execution and require an explicit operator decision.
- Workflow secrets are encrypted at rest and resolved only at runtime; they are never included in the graph or returned by the API.
- HTTP auth profiles are referenced by name and their secret values are never returned.
- Dry runs mark side-effecting nodes as mocked and perform no command, upload, HTTP, database, notification, or sub-workflow execution.
- Replays reuse recorded node outputs and do not repeat side effects.
- Webhook triggers are bound to a generated secret token.

## Observability trust controls

- The Prometheus endpoint is loopback-only and enabled by default; it can be disabled in Settings.
- Trace attributes are redacted by the audit redactor before persistence; command text is never copied into span attributes.
- The audit hash chain is SHA-256 with a sequence and previous-hash link. Anchors record the current head so later deletion or edits are detectable.
- Alert delivery errors are recorded as failed deliveries instead of being swallowed.
- Log tail is operator-only and constrained to journald units, file paths, or container names; agents need a lease with the `observe` capability.
- SIEM export includes the audit sequence and entry hash, so downstream systems can verify the same chain.
- Observability retention is bounded by `observability_trace_retention_days` and the hourly housekeeping sweep.

## Deployment trust controls

- A release artifact contains code and static assets only. `.env`, credentials, and tenant data remain under `shared/` and are linked into the staged release.
- Artifact packaging excludes configured patterns and scans text files for private keys, cloud keys, agent keys, and common secret assignments; a match blocks the release.
- Release ids are generated by ServerMind, target paths are validated as absolute POSIX paths without `..`, and shell arguments are quoted. Agents never supply a remote path or release id directly.
- The artifact checksum is verified after transfer and the manifest is read back before the switch. The registry stores an HMAC signature over the checksum and can re-verify it later.
- One active deployment lock exists per target. Locks expire, are released on every exit path, and can be broken only by the operator with an audit entry.
- A target can require one approval or a two-person rule. The same operator cannot approve twice, and approvals expire.
- Agent deployment is off by default. It requires the `deploy:execute` scope, an enabled target, an optional agent grant list, and a deploy-capable lease when the target is published.
- Agents cannot create, publish, archive, freeze, pin, prune, break a lock, or force a rollback past an unsafe migration.
- Health failure rolls back automatically only when the migration plan is reversible. An irreversible migration stops before the switch and requires an operator decision.
- Deployment webhooks are verified with an HMAC over the raw request body before any run is created.
- Every phase and decision writes an audit event with the deployment correlation id.

