# Collaboration

The Collaboration workspace keeps context attached to evidence instead of chat threads that disappear.

## Comments and handoffs

- Comments attach to `run`, `release`, `incident`, `session`, or `deployment` by id. They can be resolved or deleted.
- Handoff notes target the whole plane or a specific server/run/release/incident; the next operator acknowledges them.
- Presence is a lightweight in-process heartbeat (90-second expiry) shown in the console. It is not a replacement for authentication.

## Scoped share links

Create a link from Collaboration → Share links. Options:
- scope type and id
- TTL (60 seconds to 7 days)
- permissions (default `read`)
- optional max uses

The token is shown once; only its SHA-256 hash and an 8-character prefix are stored. `/share?token=...` renders a read-only summary. Revoke at any time.

## Quorum approvals

Approval requests carry `required_approvals`. With a quorum above one, each distinct operator vote is recorded in `approval_votes`; the request stays `PENDING` until the required number of approvals is reached, then becomes `APPROVED`. A rejection resolves immediately. Duplicate votes by the same operator are idempotent.

## On-call

Schedules have members, rotation hours, timezone, and an escalation array. `current_on_call` computes the active member from the start time and rotation; no external calendar is required.

## Incident channels and teams

- Incident channels link to a run, deployment, or correlation id and can be closed with a note.
- Team workspaces grant members and permissions over a data workspace; they do not create a second database.

## Audit review and postmortems

- An audit review collects entry ids and a reviewer; sign-off is audited.
- Postmortem templates provide section structure. A postmortem can be generated from the AI timeline or written manually, then signed off.

## API and console

All routes are under `/api/v1/collaboration`; the share resolve route is intentionally public-but-token-scoped. The console page is `/collaboration`; the read-only link target is `/share?token=...`.
