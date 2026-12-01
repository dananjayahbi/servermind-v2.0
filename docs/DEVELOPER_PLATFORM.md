# Developer platform

## SDKs

- Python: `sdk/python` (`servermind-sdk`), sync `ServerMindClient`, `AsyncServerMindClient`, and `AgentClient`.
- TypeScript: `sdk/typescript` (`@servermind/sdk`), `ServerMindClient` and `AgentClient`.

Both clients:
- discover the local operator token from `/api/v1/auth/session` when not configured;
- map the stable error envelope to typed errors;
- retry transient/5xx/429 responses with bounded backoff;
- accept idempotency keys on mutating helpers.

## CLI

```text
servermind doctor
servermind profiles list
servermind leases list --status ACTIVE
servermind leases queue
servermind runs list
servermind deploys list
servermind deploys start --target <id> --release <id>
servermind logs --limit 50 --category DEPLOYMENT
servermind completions powershell|bash|zsh
```

`doctor` checks Python/platform, data directory, writability, database, runtime file, frontend build, port state, dependencies, API health, schema compatibility, and plugin count.

## Plugins

A plugin module exposes `PLUGIN`, `plugin`, or `create_plugin()`. It may subclass `ServerMindPlugin` and implement `on_load(context)`.

```python
from servermind.plugins import ServerMindPlugin

class MyPlugin(ServerMindPlugin):
    name = "my-plugin"
    version = "1.0.0"

    def on_load(self, context):
        context.register_workflow_node("my_step", handler, label="My step")
        context.register_mcp_tool(
            "my_tool",
            tool_handler,
            summary="Do a scoped thing",
            scopes=["diagnostics:read"],
        )
```

Register modules in Settings → Developer platform, or set `plugin_modules` through the settings API. Entry-point discovery is opt-in via `plugin_allow_entry_points` and the `servermind.plugins` group. Reload from the Developers page; the MCP server tool surface is rebuilt at the next process start.

Custom workflow node handlers receive `WorkflowNodeContext`:
- `variables`, `completed`, `logs`, `dry_run`, `execution_id`, `connection_id`;
- `interpolate(value)` for `{{variable}}` and `{{secret.NAME}}`;
- `last_output()` and `last_exit_code()`.

Custom MCP tools run through the same `AgentPolicy` checks as built-ins, including profile scopes, tool allowlists, and argument policy. They may use only existing scopes.

## Webhooks

Create an outbox subscription at `/api/v1/data/subscriptions`. Each request includes:
- `X-ServerMind-Event`
- `X-ServerMind-Delivery`
- `X-ServerMind-Timestamp`
- `X-ServerMind-Signature: sha256=HMAC(secret, timestamp + "." + raw_body)`

Deliveries are at least once. Attempts are recorded at `/api/v1/data/deliveries`; failed events retry with exponential backoff and move to `DEAD` after `outbox_max_attempts`. Replay from the Data or Developers workspace.

## GitHub App

1. Store the webhook secret and App private key as workflow secrets (API lists names only).
2. Set `github_enabled`, `github_app_id`, `github_webhook_secret_secret`, `github_private_key_secret`, and `github_workflow_map`.
3. Point the GitHub App webhook at `/api/v1/integrations/github/webhook`.

Map keys can be `owner/repo`, `owner/repo#branch`, or `owner/repo:event` (`push`, `pull_request`, `release`). A string value is a workflow id; an object may also set `published_server_id`, `connection_id`, and `dry_run`.

## Sandbox

```bash
servermind sandbox start --port 2222
servermind sandbox seed --port 2222 --alias sandbox-1
```

The mock host is loopback-only, uses a generated host key, and supports a small exec interpreter plus SFTP. Use it for SDK, workflow, and deployment development without touching a real server.

## OpenAPI and contracts

```bash
python scripts/export_openapi.py
python scripts/generate_sdk.py
```

`backend/tests/test_contracts.py` validates the published paths, SDK generated maps, fixtures, error envelope, version headers, and typed SDK errors. `backend/tests/fixtures/` contains the published request/response fixtures.
