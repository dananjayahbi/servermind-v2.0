# ServerMind Pulumi provider

This integration models ServerMind profiles, published servers, and agents as
Pulumi dynamic resources. It is intentionally small: every create call goes
through the official Python SDK, so the same scopes, validation, and audit path
apply.

```bash
pip install pulumi servermind-sdk
pulumi up
```

Resources are created with `create_resource(...)`. Deleting a profile or
published server is intentionally unsupported; remove it in the ServerMind
console so the operator sees the change and dependent leases are handled.

The provider core (`ServerMindProvider`) has no Pulumi dependency and is covered
by contract tests.
