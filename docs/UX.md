# Operator experience

The console is a light-theme desktop surface built for daily use. It is client-rendered, static-exported, and served by FastAPI.

## Command center

`/command` starts from intent: claim a server, run automation, ship a release, or connect an agent. Widgets are configurable from the top-right menu and saved per browser:

- key signals
- activity heatmap
- active leases
- release timeline
- fleet topology preview
- recent automation

The first run also shows a four-step onboarding wizard (profile, publish, agent key, MCP client). It can be skipped.

## Work surfaces

- **Tiled terminal** (`/terminal/tiles`): 1- or 2-column PTY tiles, connection per pane, named layouts in local storage.
- **Files** (`/files`): master-detail remote browser, text editor, unified diff before save, audited writes.
- **Runbooks** (`/runbooks`): typed `{{placeholder}}` inputs, connected-session execution, output panel.
- **Compare** (`/compare`): side-by-side servers or releases with changed-field highlighting.
- **Saved views** (`/views`): server-side saved searches; pin, run, and inspect results.

## Navigation and search

- `⌘/Ctrl + K` or `/` opens the command palette.
- The palette searches actions plus published servers, releases, and workflow runs.
- `?` opens the shortcut sheet.
- `g` then a letter jumps: `d` overview, `c` command center, `s` servers, `l` leases, `w` workflows, `p` deployments, `o` observability, `x` data, `i` integrations, `t` terminal.
- A skip-to-content link is the first focusable element.

## Preferences

Topbar preferences are local per browser:

- density: comfortable or compact
- motion: full or reduced (system `prefers-reduced-motion` is also honored)
- palette: warm, cool, or sage, all light
- language: English, Spanish, or Arabic with RTL

## PWA and offline

`public/manifest.webmanifest` installs the console as a standalone app. `public/sw.js` caches the shell and falls back to `public/offline.html` when the backend is unreachable. API and MCP requests are never cached.

## Help and notifications

- The topbar help button opens a contextual drawer for the current screen, with a direct link to the full learning path.
- `/help` is the operator handbook: a one-directional path of thirty-one page-linked lessons, a page-by-page guide, and tickable playbooks. Progress is stored per browser and is never sent to the backend.
- The notification center counts unread access requests, supports acknowledgement, and links to sessions and the command palette.
- Empty states explain the next action instead of leaving a blank panel.

## Accessibility

See [ACCESSIBILITY.md](ACCESSIBILITY.md). The short version: skip link, focus-visible ring, labelled icon buttons, Radix focus management, reduced motion, compact density, RTL, and text-plus-color status.
