# Ecosystem and adoption

ServerMind is useful only if an operator can find something that already works and evaluate it
without risk. This page covers the ecosystem features and where each one lives.

## Template gallery (ECO-01)

`GET /api/v1/ecosystem/templates` returns one catalog across four kinds:

| Kind | Source | Installable |
|---|---|---|
| `workflow` | Built-in workflow templates | Yes, creates a workflow |
| `deploy` | Deployment stack presets (Next.js, Node, Python, static, custom) | No; open Deployments |
| `runbook` | Curated triage, restart, and certificate runbooks | Yes, needs `profile_id` |
| `example` | Reference apps in `examples/` | No; copy the scenario |

Install a workflow from the gallery:

```http
POST /api/v1/ecosystem/templates/workflow:zero-downtime-deploy/install
{"name": "Release storefront"}
```

Install a runbook onto a server:

```http
POST /api/v1/ecosystem/templates/runbook:disk-pressure/install
{"profile_id": "<server profile id>"}
```

Installs go through the normal workflow and fleet services, so validation, audit, and lease rules
apply exactly as if you had created the object by hand.

## Guided v1.0 import (ECO-02)

The importer accepts a ServerMind v1.0 `config.json` (`schema_version`, `app_settings`,
`server_profiles`).

1. `POST /api/v1/ecosystem/import/v1/preview` validates the file and returns per-profile status,
   warnings (duplicate address, missing key file, inferred auth method), and an error list. Secrets
   are never echoed: the preview reports `has_password` and `has_sudo_password` only.
2. `POST /api/v1/ecosystem/import/v1` creates the importable profiles. Body:
   `{"config": <v1 config>, "publish": false}`. Publishing is opt-in and still requires the normal
   publish path.
3. Invalid entries are skipped with a reason; nothing is partially imported silently.

Limits: `ecosystem_import_max_profiles` (default 500). Passwords are encrypted with the local key
ring at rest.

## Demo mode (ECO-03)

`POST /api/v1/ecosystem/demo/start` starts one to five **loopback-only** mock SSH hosts, creates
profiles tagged `demo`, and publishes them so the dashboard, leases, terminal, files, and workflows
have something real to talk to. `POST /api/v1/ecosystem/demo/stop` removes the profiles and stops
the listeners. The state is also recorded in `<data_dir>/demo.json` so a restart cleans up hosts left
behind by a previous process.

Demo hosts bind `127.0.0.1`, accept the `demo`/`demo` credential, and implement exec plus SFTP
locally. They never reach the network. `ecosystem_demo_enabled` can disable the feature entirely.

## Searchable documentation (ECO-04)

The backend indexes Markdown from the first available root:

1. `ecosystem_docs_dir` setting
2. `SERVERMIND_DOCS_DIR`
3. the repository `docs/` folder
4. `docs/` next to the packaged executable
5. `docs/` in the working directory
6. `<data_dir>/docs`

Endpoints: `GET /api/v1/ecosystem/docs` (index), `GET /api/v1/ecosystem/docs/{slug}` (page),
`GET /api/v1/ecosystem/docs/search?q=lease` (ranked snippets). The console adds a Docs workspace with
search and a small Markdown renderer. Packaged builds ship `docs/` as an extra resource.

## Walkthroughs (ECO-05)

`GET /api/v1/ecosystem/walkthroughs` returns storyboarded tours (first lease, first workflow, first
deployment, agent onboarding) with steps, routes, and durations. If an operator drops
`<id>.mp4` or `.webm` into `docs/walkthroughs/`, the walkthrough reports `video_url` and the API
streams it from `GET /api/v1/ecosystem/walkthroughs/{id}/video`. Without a video file the tour stays
usable as an in-console guide.

## Community registry (ECO-06)

The registry merges bundled entries with `<data_dir>/registry.json`.

- `GET /api/v1/ecosystem/registry` lists entries.
- `POST /api/v1/ecosystem/registry` registers a template or plugin.
  - Template entries must include a workflow template object and can be installed directly.
  - Plugin entries require `source_url` and a 64-character `sha256`; installation verifies the
    checksum before writing `<data_dir>/plugins/<name>.py`.
- `POST /api/v1/ecosystem/registry/{id}/install` installs it.
- `DELETE /api/v1/ecosystem/registry/{id}` removes a local entry.

Plugin installation is **off by default** (`ecosystem_plugin_install_enabled`). Plugins are code:
enable it only for entries you have reviewed, and remember that the loader imports
`<data_dir>/plugins/*.py` on start and on reload.

## Example repository and showcase (ECO-07, ECO-09)

`examples/reference-app/` models a realistic web + worker + database stack: v1 inventory with a
deliberately invalid entry, deployment targets for the Next.js and custom presets, a release workflow
draft, runbooks, and a post-release smoke script. [SHOWCASE.md](SHOWCASE.md) walks through the
scenario end to end. These are reference scenarios, not customer claims.

## Benchmarks (ECO-08)

`benchmarks/run_benchmarks.py` drives a separate backend process over HTTP and records health, agent
lease reads, heartbeat writes, and SSH command latency. Results live in `benchmarks/results/` and are
served at `GET /api/v1/ecosystem/benchmarks`. See [BENCHMARKS.md](BENCHMARKS.md) for methodology and
the reference run, including its caveats.

## Operator certification (ECO-10)

`GET /api/v1/ecosystem/certification` returns four sections (security, reliability, data, operations)
with concrete checklist items. The console keeps progress in the browser so an operator can work
through it on a workstation without writing to the backend. See [CERTIFICATION.md](CERTIFICATION.md)
for the printed checklist and evidence expectations.
