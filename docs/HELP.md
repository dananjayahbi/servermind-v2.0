# Help and learning

`/help` is the operator handbook: a one-directional learning path, a page-by-page reference, and step-by-step playbooks. It is built for someone who has never used ServerMind and does not want to read the API first.

## Three ways to use it

| Mode | Use it for | What it contains |
|---|---|---|
| Learning path | Learning the whole system in order | Nine chapters, thirty-one lessons, each with a why, numbered steps, and success checks |
| Page guide | Looking up one screen | Every console page, when to use it, and its first three moves |
| Playbooks | Doing a real job now | Tickable checklists for the first server, MCP connection, lease, workflow, deploy, and recovery |

## The path

1. **Start here** - the mental model and a console tour.
2. **Your first server** - profile, publish, agent key, MCP client, first lease.
3. **Leases and safety** - exclusive vs shared, queues, approvals, break-glass.
4. **Daily operations** - command center, sessions, terminal, files, runbooks, compare.
5. **Workflow automation** - build, run, and debug workflows safely.
6. **Deployments** - targets, health-gated releases, rollback, fleet rollouts.
7. **Observe and collaborate** - traces, audit evidence, intelligence, handoffs.
8. **Protect and recover** - backups, restore drills, reliability, security habits.
9. **Scale, integrate, extend** - runtime scale, integrations, ecosystem, developers.

## How it behaves

- Progress is stored in `localStorage` under `servermind.help.v1`. It is per browser and never sent to the backend.
- Lessons do not lock. The numbered path is a recommendation, not a permission boundary.
- The hero ring and chapter counters animate from zero once the page hydrates.
- Motion follows the console preference (Full or Reduced). System `prefers-reduced-motion` is also honoured.
- **Reset progress** clears completed lessons and playbook steps only. It does not touch servers, agents, leases, or settings.

## Where to go next

- Open `/help` from the sidebar under **System**, or search "Help & learning" in the command palette.
- The `?` button in the topbar opens contextual help for the current screen and links back to the full path.
- Use `/ecosystem` to start a loopback demo fleet if you do not have a lab host.
- Use `/docs` for exact reference detail. Help links deep-link to a doc page with `?slug=NAME`.
