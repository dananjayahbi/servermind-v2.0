# ServerMind VS Code extension

Shows active leases and the latest workflow executions in the Explorer, with a
status-bar count and quick links to the console and MCP endpoint.

```bash
cd integrations/vscode-servermind
npm install
npm run compile
code --install-extension .
```

Set `servermind.baseUrl` when the backend is not on the default port. Leave
`servermind.token` blank to discover the local operator token from
`/api/v1/auth/session`, or set `SERVERMIND_OPERATOR_TOKEN` in the environment.
