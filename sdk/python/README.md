# ServerMind Python SDK

```python
from servermind_sdk import ServerMindClient

with ServerMindClient("http://127.0.0.1:47831") as client:
    print(client.health()["status"])
    for server in client.list_published():
        print(server["alias"], server["status"])

    lease = client.claim_lease("web-1", ttl_seconds=900)
    try:
        print(client.list_leases(status="ACTIVE"))
    finally:
        client.release_lease(lease["id"])
```

The client discovers the local operator token from `/api/v1/auth/session` when one is not supplied. Set `SERVERMIND_OPERATOR_TOKEN` to use an explicit token and `SERVERMIND_URL` to change the endpoint.

Every API error becomes a typed exception in `servermind_sdk.errors`. Mutating helpers accept `idempotency_key=` so a dropped connection can be retried safely. `AsyncServerMindClient` exposes the same core methods.
