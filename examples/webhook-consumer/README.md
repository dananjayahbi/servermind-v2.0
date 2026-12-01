# Webhook consumer

```bash
export SERVERMIND_WEBHOOK_SECRET=...
python examples/webhook-consumer/server.py
```

Create an outbox subscription pointing at `http://127.0.0.1:8099/events`. The
consumer verifies `X-ServerMind-Signature` over
`X-ServerMind-Timestamp + "." + raw body`, then acknowledges with `202`.
Deliveries are at least once, so deduplicate by `event.id`.
