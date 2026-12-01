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
  app.asar                 electron code
```

The main process:

1. Acquires a single-instance lock.
2. Finds a free port starting at 47841.
3. Creates `%APPDATA%/ServerMind/data` (via `app.getPath("userData")`).
4. Starts the backend with `serve --port ... --data-dir ...` and points `SERVERMIND_FRONTEND_DIST` at `resources/console`.
5. Polls `/api/v1/health`.
6. Loads `http://127.0.0.1:<port>/dashboard`.
7. Kills the backend tree on quit and reports unexpected backend exits.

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

## Future options

- Signed installers and auto-update.
- OS keychain for the Fernet key instead of a file.
- Tray icon with backend status.
- Deep links for `servermind://` agent setup.
- Multi-window support for terminals.
