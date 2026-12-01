# TypeScript agent starter

```bash
cd sdk/typescript && npm install && npm run build
export SERVERMIND_AGENT_KEY=smk_...
export SERVERMIND_SERVER=sandbox-1
npx tsx examples/typescript-agent-client/main.ts
```

`@servermind/sdk` defaults to `http://127.0.0.1:47831`; set `SERVERMIND_URL`
for another port.
