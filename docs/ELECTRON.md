# Electron Desktop

The desktop build wraps the same backend and console. It is intentionally prepared now so the architecture does not need to change later.

## Why this design

Prisma, the previous persistence layer, is a common source of Electron packaging failures: the generated client and native query engine often do not land inside `app.asar`, requiring unpack rules and per-platform binary targets. Native Node modules have the same ABI problems.

ServerMind v2.0 removes Node persistence entirely:

- SQLite is owned by Python through SQLAlchemy.
- The console is a static Next.js export.
- The backend serves the console.
- Electron spawns one frozen Python sidecar.
- No Node native modules, no Prisma engine, no ASAR unpack.

## Build layout

```
desktop/
  electron/main.cjs        sidecar lifecycle + window
  electron/preload.cjs     minimal, sandboxed bridge
  electron-builder.yml     installer + extraResources
frontend/out/              static console
backend/dist/servermind-backend/  frozen Python sidecar
```

At runtime:

```
resources/
  console/                 copied from frontend/out
  backend/servermind-backend.exe
  docs/                    copied from docs/ for the in-console documentation workspace
  app.asar                 electron code
```

The main process:

1. Acquires a single-instance lock.
2. Finds a free port starting at 47841.
3. Creates `%APPDATA%/ServerMind/data` (via `app.getPath("userData")`).
4. Starts the backend with `serve --port ... --data-dir ...` and points `SERVERMIND_FRONTEND_DIST` at `resources/console`.
5. Polls `/api/v1/health`.
6. Loads `http://127.0.0.1:<port>/command`.
7. Kills the backend tree on quit and reports unexpected backend exits; restarts it with backoff if it stops unexpectedly.

## Development

Run the normal dev servers:

```powershell
.\scripts\dev.ps1
```

Then launch Electron in dev mode. It loads `http://localhost:47832` and does not spawn a backend:

```powershell
cd desktop
npm install
npm start
```

To test the packaged sidecar path in development:

```powershell
$env:SERVERMIND_DESKTOP_BACKEND="1"
npm start
```

## Build the installer

```powershell
.\scripts\build-desktop.ps1
```

This will:

1. Run `npm ci` and `npm run build:desktop` in `frontend` (produces `frontend/out`).
2. Install PyInstaller and build `backend/dist/servermind-backend`.
3. Install desktop dependencies.
4. Run electron-builder and write installers to `desktop/release`.

Targets: NSIS on Windows, DMG on macOS, AppImage on Linux. Build each target on its own OS.

## Backend freezing notes

- One-folder mode (`--onedir`) is used instead of one-file for faster startup and fewer antivirus false positives.
- `--collect-all` is used for `mcp`, `paramiko`, `sqlalchemy`, and `uvicorn` because they perform dynamic imports.
- The sidecar is a console executable but Electron starts it with `windowsHide: true`.
- Logs go to `%APPDATA%/ServerMind/logs/desktop.log`.
- Data lives outside the app bundle and survives upgrades.

## Verification checklist

- App starts with no Python installed.
- Health check succeeds before the window loads.
- Console loads from the sidecar origin, not `file://`.
- Profile creation and encryption survive a restart.
- Published servers reconnect after restart.
- Active leases are expired on restart and agents can reclaim.
- MCP endpoint works at `http://127.0.0.1:<port>/mcp`.
- Uninstall keeps user data by default.

## Distribution features

### Code signing

Set the standard electron-builder variables before building:

- Windows: `CSC_LINK` and `CSC_KEY_PASSWORD` (or a certificate in the store); `verifyUpdateCodeSignature` is enabled.
- macOS: `CSC_LINK`, `CSC_KEY_PASSWORD`, `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, and `APPLE_TEAM_ID`; hardened runtime and entitlements are enabled.
- Linux: sign the AppImage/deb with your repository key.

Without a certificate the build still succeeds and prints “no code signing certificate configured”; the installer is unsigned and should not be distributed publicly.

### Auto-updates

`electron-updater` checks a generic feed when `updateFeed` is set in desktop settings. Download is staged: a client only accepts a release when its stable bucket for `clientId:version` is below `stagedRollout` (0–100). Updates download in the background and install on quit; the tray and native notification report availability. The feed must contain signed artifacts and `latest.yml`.

### Backend supervision

If the sidecar exits unexpectedly, the shell restarts it with `2s → 5s → 10s` backoff. After three failed attempts it stops retrying, shows a native notification, and offers **Restart now** or **Quit**. The tray always exposes **Restart backend**, which resets the attempt counter and respawns the sidecar; the window receives `backend-stopped`, `backend-restarting`, and `backend-restarted` events so the console can show a banner.

### Tray, notifications, login

- The tray shows backend health, active leases, and pending access requests, with quick links to command center, leases, deployments, **Restart backend**, notification pause, and login-at-start.
- Native notifications are opt-in (`notifications`), and clicking one focuses the matching route.
- Launch at login uses `app.setLoginItemSettings` and is mirrored in the tray menu.

### Remote backend and offline shell

Desktop settings support `backendMode: "remote"` with `remoteUrl`. The shell then loads the remote console and never starts a sidecar. If the backend is unreachable, the shell offers an offline read-only page; API and MCP requests are not cached.

### Multiple windows and deep links

`servermind://servers/abc`, `servermind://deployments?release=r1`, and similar links open the matching route. The `servermind` protocol is registered; `servermind:new-window` opens a separate window for parallel contexts.

### Portable mode

Place a file named `portable` next to the executable or pass `--portable`. Data then lives in `ServerMind-data` beside the executable instead of `%APPDATA%`.

### Crash and diagnostics

Crash reporting is off by default. Enabling it starts Electron `crashReporter` with local dumps (no upload). The diagnostics bridge returns versions, data directory, log path, crash dump path, backend URL, settings, and last crash; it never returns tokens.

### Headless server mode

The desktop shell is optional. Run the backend directly for a home server:

```bash
servermind serve --host 127.0.0.1 --port 47831
```

Keep it behind a reverse proxy with TLS if it must be reachable off the machine. The loopback bind is the supported default.
