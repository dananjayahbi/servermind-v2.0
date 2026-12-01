# ServerMind TypeScript SDK

```ts
import { ServerMindClient } from "@servermind/sdk";

const client = new ServerMindClient({ baseUrl: "http://127.0.0.1:47831" });
console.log(await client.health());

const lease = await client.claimLease("web-1", { ttlSeconds: 900 });
try {
  console.log(await client.listLeases({ status: "ACTIVE" }));
} finally {
  await client.releaseLease(lease.id);
}
```

The client discovers the local operator token from `/api/v1/auth/session` when not supplied. Every API error is a `ServerMindError` with `code`, `status`, `details`, `retryable`, and `remediation`. Mutating helpers accept `{ idempotencyKey }` for safe retries.

Build with `npm run build` inside this directory.
