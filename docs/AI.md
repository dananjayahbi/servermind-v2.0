# AI-native assistance

ServerMind's AI features are local, deterministic, and evidence-first. They read the operational tables, cite what they used, and never send data to an external model. Every suggestion or action creates an `AIDecision` trace with input, evidence, output, policy, autonomy level, and status.

## Surfaces

| Feature | API | What it does |
|---|---|---|
| Overview | `GET /api/v1/ai/overview` | Autonomy, policies, recent traces |
| Workflow draft | `POST /api/v1/ai/workflows/draft` | Turns a request into a reviewable graph; save is explicit |
| Command explain | `POST /api/v1/ai/explain` | Risk score, factors, side effects, reversibility, safer alternative |
| Triage | `GET /api/v1/ai/triage` | Audit warnings, failed deployments/workflows, metrics, next steps |
| Anomalies | `GET /api/v1/ai/anomalies` | Hourly category z-scores with evidence ids |
| Runbooks | `GET /api/v1/ai/runbooks/suggest` | Repeated successful commands become suggestions |
| Self-heal | `GET /api/v1/ai/self-heal` | Policy matches and proposals |
| Memory | `GET/PUT /api/v1/ai/memory/{published_server_id}` | Per-server scratchpad |
| Search | `GET /api/v1/ai/search?q=` | Token search over audit, workflows, releases |
| Deploy risk | `GET /api/v1/ai/deploy-risk` | Migrations, change size, dependencies, recent failures |
| Change impact | `GET /api/v1/ai/change-impact/{profile_id}` | Topology/bastion blast radius |
| Release notes | `GET /api/v1/ai/release-notes/{release_id}` | Markdown grounded in the release diff |
| Postmortem | `GET /api/v1/ai/postmortem` | Timeline from audit evidence |
| Evals | `GET /api/v1/ai/evals/run` | Deterministic scenario suite |
| Regression | `GET /api/v1/ai/regression` | Tool-catalog hash baseline |
| Decisions | `GET /api/v1/ai/decisions` | Explanation traces |

## Autonomy

- `suggest`: record a proposal only.
- `approve`: proposals await an operator decision.
- `execute`: run only explicitly mapped actions.
- `self_heal`: same as execute, for operator-approved self-heal policies.

Policies live in `ai_self_heal_policies`; each has `when` (pattern/category/min_count), `action`, and `autonomy`. Execution is still limited to mapped workflow actions; service restarts remain proposals unless an operator adds an explicit mapping.

## Agent memory and chat-ops

Agents with `context:write` can use `get_server_memory`, `set_server_memory`, and `chat_ops` over MCP. `chat_ops` is plan-first by default; `execute=true` runs only allowed tools under the agent's profile and tool policy. The lease id must be supplied for command execution.

## MCP examples

```text
chat_ops(message="list servers", execute=false)
chat_ops(message="claim web-1", execute=true)
chat_ops(message="run `uname -a`", execute=false)
get_server_memory(published_server_id="...")
set_server_memory(published_server_id="...", key="runbook", value={"step":"..."})
```

## Guardrails

- No external model or network call.
- Commands are still risk-scored and approval-gated by the MCP policy.
- AI decisions never bypass leases, environment guards, or scopes.
- Evidence items include a route so an operator can inspect the raw record.
- Decision traces are retained with the data retention policy.
