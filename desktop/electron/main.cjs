const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  shell,
  Menu,
  Tray,
  nativeImage,
  Notification,
  crashReporter,
} = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const https = require("node:https");
const net = require("node:net");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const {
  normalizeRemoteUrl,
  parseDeepLink,
  portableDataDir,
  restartDelay,
  shouldStageUpdate,
} = require("./features.cjs");

let autoUpdater = null;
try {
  ({ autoUpdater } = require("electron-updater"));
} catch {
  autoUpdater = null;
}

app.setName("ServerMind");
app.setAppUserModelId("com.servermind.desktop");

const DEV_URL = process.env.SERVERMIND_DEV_URL || "http://localhost:47832";
const BACKEND_START_PORT = Number(process.env.SERVERMIND_DESKTOP_PORT || 47841);
const IS_PORTABLE =
  process.argv.includes("--portable") || process.env.SERVERMIND_PORTABLE === "1";

let backendProcess = null;
let mainWindow = null;
let windows = new Set();
let tray = null;
let backendUrl = null;
let shuttingDown = false;
let statusTimer = null;
let statusState = { healthy: false, leases: 0, pending: 0 };
let backendPort = null;
let restartAttempts = 0;
let restartTimer = null;

function logPath() {
  const dir = path.join(app.getPath("userData"), "logs");
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, "desktop.log");
}

function log(line) {
  try {
    fs.appendFileSync(logPath(), `[${new Date().toISOString()}] ${line}\n`, "utf8");
  } catch {
    // logging is best-effort
  }
}

function settingsPath() {
  return path.join(app.getPath("userData"), "desktop-settings.json");
}

function loadSettings() {
  try {
    return {
      backendMode: "local",
      remoteUrl: "",
      launchAtLogin: false,
      notifications: true,
      crashReports: false,
      updateFeed: "",
      updateChannel: "stable",
      stagedRollout: 100,
      closeToTray: true,
      ...JSON.parse(fs.readFileSync(settingsPath(), "utf8")),
    };
  } catch {
    return {
      backendMode: "local",
      remoteUrl: "",
      launchAtLogin: false,
      notifications: true,
      crashReports: false,
      updateFeed: "",
      updateChannel: "stable",
      stagedRollout: 100,
      closeToTray: true,
    };
  }
}

function saveSettings(patch) {
  const next = { ...loadSettings(), ...patch };
  fs.mkdirSync(path.dirname(settingsPath()), { recursive: true });
  fs.writeFileSync(settingsPath(), JSON.stringify(next, null, 2), "utf8");
  return next;
}

function portableEnabled() {
  if (IS_PORTABLE) return true;
  try {
    return fs.existsSync(path.join(path.dirname(app.getPath("exe")), "portable"));
  } catch {
    return false;
  }
}

function resolvedDataDir() {
  const portable = portableDataDir(app.getPath("exe"), portableEnabled());
  if (portable) {
    fs.mkdirSync(portable, { recursive: true });
    return portable;
  }
  const directory = path.join(app.getPath("userData"), "data");
  fs.mkdirSync(directory, { recursive: true });
  return directory;
}

function findFreePort(start) {
  return new Promise((resolve, reject) => {
    const tryPort = (port, attempts) => {
      if (attempts > 40) {
        reject(new Error("No free port found for the ServerMind backend"));
        return;
      }
      const server = net.createServer();
      server.once("error", () => {
        server.close(() => tryPort(port + 1, attempts + 1));
      });
      server.once("listening", () => {
        server.close(() => resolve(port));
      });
      server.listen(port, "127.0.0.1");
    };
    tryPort(start, 0);
  });
}

function requestHealth(url) {
  return new Promise((resolve) => {
    const client = url.startsWith("https://") ? https : http;
    const request = client.get(`${url}/api/v1/health`, { timeout: 1500 }, (response) => {
      response.resume();
      resolve(response.statusCode === 200);
    });
    request.on("timeout", () => {
      request.destroy();
      resolve(false);
    });
    request.on("error", () => resolve(false));
  });
}

function requestJson(url, headers = {}) {
  return new Promise((resolve) => {
    const client = url.startsWith("https://") ? https : http;
    const request = client.get(url, { timeout: 2500, headers }, (response) => {
      let body = "";
      response.on("data", (chunk) => {
        body += chunk;
      });
      response.on("end", () => {
        try {
          resolve({ status: response.statusCode, data: JSON.parse(body) });
        } catch {
          resolve({ status: response.statusCode, data: null });
        }
      });
    });
    request.on("timeout", () => {
      request.destroy();
      resolve({ status: 0, data: null });
    });
    request.on("error", () => resolve({ status: 0, data: null }));
  });
}

async function pollStatus() {
  if (!backendUrl) return;
  const health = await requestJson(`${backendUrl}/api/v1/health`);
  let leases = 0;
  let pending = 0;
  if (health.status === 200) {
    const session = await requestJson(`${backendUrl}/api/v1/auth/session`);
    const token = session.data && session.data.token;
    if (token) {
      const active = await requestJson(`${backendUrl}/api/v1/leases?status=ACTIVE`, {
        Authorization: `Bearer ${token}`,
      });
      leases = Array.isArray(active.data) ? active.data.length : 0;
      const access = await requestJson(`${backendUrl}/api/v1/access-requests?status=PENDING`, {
        Authorization: `Bearer ${token}`,
      });
      pending = Array.isArray(access.data) ? access.data.length : 0;
    }
  }
  statusState = { healthy: health.status === 200, leases, pending };
  updateTray();
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("desktop-status", statusState);
  }
}

function showNativeNotification(title, body, route = "/dashboard") {
  if (!loadSettings().notifications || !Notification.isSupported()) return;
  const notification = new Notification({ title, body, silent: false });
  notification.on("click", () => {
    if (backendUrl && mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.show();
      mainWindow.focus();
      mainWindow.loadURL(`${backendUrl}${route}`);
    }
  });
  notification.show();
}

function updateTray() {
  if (!tray) return;
  const label = statusState.healthy
    ? `ServerMind · ${statusState.leases} active · ${statusState.pending} pending`
    : "ServerMind · backend offline";
  tray.setToolTip(label);
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: statusState.healthy ? "Backend online" : "Backend offline", enabled: false },
      { label: `${statusState.leases} active lease(s)`, enabled: false },
      { label: `${statusState.pending} pending access request(s)`, enabled: false },
      { type: "separator" },
      { label: "Open command center", click: () => showWindow("/command") },
      { label: "Open leases", click: () => showWindow("/leases") },
      { label: "Open deployments", click: () => showWindow("/deployments") },
      { label: "Restart backend", click: () => restartBackend() },
      { type: "separator" },
      { label: loadSettings().notifications ? "Pause notifications" : "Resume notifications", click: () => saveSettings({ notifications: !loadSettings().notifications }) },
      { label: "Launch at login", type: "checkbox", checked: loadSettings().launchAtLogin, click: (item) => setLaunchAtLogin(item.checked) },
      { type: "separator" },
      { label: "Quit ServerMind", click: () => app.quit() },
    ]),
  );
}

function createTray() {
  try {
    const candidates = [
      path.join(process.resourcesPath, "icon.png"),
      path.join(__dirname, "..", "build", "icon.png"),
    ];
    const iconPath = candidates.find((item) => fs.existsSync(item)) || candidates[1];
    const image = nativeImage.createFromPath(iconPath);
    tray = new Tray(image);
    tray.on("click", () => showWindow("/command"));
    updateTray();
  } catch (error) {
    log(`tray unavailable: ${error}`);
  }
}

function showWindow(route = "/command") {
  if (!backendUrl) return;
  if (!mainWindow || mainWindow.isDestroyed()) {
    createWindow(`${backendUrl}${route}`);
    return;
  }
  mainWindow.show();
  mainWindow.focus();
  mainWindow.loadURL(`${backendUrl}${route}`);
}

function setLaunchAtLogin(value) {
  saveSettings({ launchAtLogin: Boolean(value) });
  try {
    app.setLoginItemSettings({ openAtLogin: Boolean(value), openAsHidden: true });
  } catch (error) {
    log(`login item update failed: ${error}`);
  }
}

async function waitForBackend(url, timeoutMs = 45000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await requestHealth(url)) return true;
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
  return false;
}

function backendBinary() {
  const name = process.platform === "win32" ? "servermind-backend.exe" : "servermind-backend";
  return path.join(process.resourcesPath, "backend", name);
}

function startBackend(port) {
  const dataDir = resolvedDataDir();
  const consoleDir = path.join(process.resourcesPath, "console");
  backendPort = port;

  const binary = backendBinary();
  if (!fs.existsSync(binary)) {
    throw new Error(`Backend sidecar is missing: ${binary}\nBuild it with scripts/package-backend.ps1.`);
  }

  const child = spawn(
    binary,
    ["serve", "--port", String(port), "--data-dir", dataDir],
    {
      cwd: path.dirname(binary),
      windowsHide: true,
      env: {
        ...process.env,
        SERVERMIND_HOME: dataDir,
        SERVERMIND_PORT: String(port),
        SERVERMIND_FRONTEND_DIST: consoleDir,
        SERVERMIND_DEV_ORIGIN: `http://127.0.0.1:${port}`,
        PYTHONUNBUFFERED: "1",
        PYTHONUTF8: "1",
      },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  backendProcess = child;

  child.stdout.on("data", (data) => log(`[backend] ${data.toString().trim()}`));
  child.stderr.on("data", (data) => log(`[backend:err] ${data.toString().trim()}`));
  child.on("exit", (code, signal) => {
    log(`backend exited code=${code} signal=${signal}`);
    backendProcess = null;
    if (shuttingDown) return;
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("backend-stopped", { code, signal });
    }
    if (restartTimer) {
      log("backend restart already scheduled");
      return;
    }
    scheduleBackendRestart(code, signal);
  });
  return child;
}

function scheduleBackendRestart(code, signal) {
  if (shuttingDown) return;
  const delay = restartDelay(restartAttempts);
  if (delay === null) {
    log("backend restart budget exhausted");
    showNativeNotification(
      "ServerMind backend stopped",
      "Automatic restart failed. Open the tray menu to restart it manually.",
      "/reliability",
    );
    if (mainWindow && !mainWindow.isDestroyed()) {
      dialog
        .showMessageBox(mainWindow, {
          type: "error",
          title: "ServerMind backend stopped",
          message: "The local ServerMind backend could not be restarted.",
          detail:
            "Use Restart backend in the tray menu, or quit and reopen the app. Desktop logs are in the app data folder.",
          buttons: ["Restart now", "Quit"],
          defaultId: 0,
        })
        .then(({ response }) => {
          if (response === 0) restartBackend();
          else app.quit();
        });
    }
    return;
  }
  restartAttempts += 1;
  log(
    `scheduling backend restart attempt ${restartAttempts} in ${delay}ms (code=${code} signal=${signal})`,
  );
  if (restartTimer) clearTimeout(restartTimer);
  restartTimer = setTimeout(async () => {
    restartTimer = null;
    if (shuttingDown) return;
    try {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send("backend-restarting", { attempt: restartAttempts });
      }
      startBackend(backendPort || BACKEND_START_PORT);
      const healthy = await waitForBackend(backendUrl, 30000);
      if (healthy) {
        log("backend restarted successfully");
        restartAttempts = 0;
        showNativeNotification(
          "ServerMind backend restarted",
          "The local backend is healthy again.",
          "/reliability",
        );
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send("backend-restarted", { attempt: restartAttempts });
        }
        return;
      }
      scheduleBackendRestart("health-timeout", null);
    } catch (error) {
      log(`backend restart failed: ${error}`);
      scheduleBackendRestart("spawn-failed", null);
    }
  }, delay);
  if (restartTimer.unref) restartTimer.unref();
}

function restartBackend() {
  if (shuttingDown) return;
  restartAttempts = 0;
  if (restartTimer) {
    clearTimeout(restartTimer);
    restartTimer = null;
  }
  const child = backendProcess;
  backendProcess = null;
  if (child && !child.killed) {
    try {
      if (process.platform === "win32") {
        spawn("taskkill", ["/pid", String(child.pid), "/t", "/f"], { windowsHide: true });
      } else {
        child.kill("SIGKILL");
      }
    } catch (error) {
      log(`failed to kill backend for restart: ${error}`);
    }
  }
  scheduleBackendRestart("manual", null);
}

function stopBackend() {
  const child = backendProcess;
  backendProcess = null;
  if (!child || child.killed) return;
  shuttingDown = true;
  try {
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(child.pid), "/t", "/f"], { windowsHide: true });
    } else {
      child.kill("SIGTERM");
      setTimeout(() => {
        try {
          child.kill("SIGKILL");
        } catch {
          // already gone
        }
      }, 3000).unref();
    }
  } catch (error) {
    log(`failed to stop backend: ${error}`);
  }
}

function createWindow(url) {
  const window = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 720,
    backgroundColor: "#F7F6F2",
    show: false,
    title: "ServerMind",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  Menu.setApplicationMenu(null);
  window.setMenuBarVisibility(false);

  window.once("ready-to-show", () => window.show());
  window.on("close", (event) => {
    if (!shuttingDown && loadSettings().closeToTray) {
      event.preventDefault();
      window.hide();
    }
  });
  window.webContents.setWindowOpenHandler(({ url: target }) => {
    if (target.startsWith("http://") || target.startsWith("https://")) {
      shell.openExternal(target);
    }
    return { action: "deny" };
  });
  window.webContents.on("will-navigate", (event, target) => {
    if (backendUrl && target.startsWith(backendUrl)) return;
    if (target.startsWith(DEV_URL) || target.startsWith("file://")) return;
    event.preventDefault();
    if (target.startsWith("http://") || target.startsWith("https://")) {
      shell.openExternal(target);
    }
  });

  window.loadURL(url);
  windows.add(window);
  if (!mainWindow || mainWindow.isDestroyed()) mainWindow = window;
  window.webContents.on("did-finish-load", () => {
    window.webContents.send("desktop-status", statusState);
  });
  window.on("closed", () => {
    windows.delete(window);
    if (mainWindow === window) mainWindow = windows.values().next().value || null;
  });
}

function loadOffline() {
  const offline = path.join(process.resourcesPath, "console", "offline.html");
  if (fs.existsSync(offline)) {
    createWindow(pathToFileURL(offline).toString());
    return true;
  }
  createWindow(`${DEV_URL}/offline.html`);
  return false;
}

function openDeepLink(rawUrl) {
  const route = parseDeepLink(rawUrl);
  if (backendUrl) {
    showWindow(route);
  }
}

function setupAutoUpdater() {
  if (!autoUpdater || !app.isPackaged) return;
  const settings = loadSettings();
  if (!settings.updateFeed) {
    log("auto-update disabled: no updateFeed configured");
    return;
  }
  autoUpdater.autoDownload = false;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.allowPrerelease = settings.updateChannel !== "stable";
  autoUpdater.setFeedURL({ provider: "generic", url: settings.updateFeed });
  autoUpdater.on("update-available", (info) => {
    const allowed = shouldStageUpdate(
      app.getVersion(),
      info.version,
      settings.stagedRollout,
      app.getPath("userData"),
    );
    log(`update available ${info.version} staged=${allowed} rollout=${settings.stagedRollout}%`);
    if (!allowed) return;
    showNativeNotification(
      "ServerMind update available",
      `Version ${info.version} is ready to download.`,
      "/settings",
    );
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("update-available", { version: info.version });
    }
    autoUpdater.downloadUpdate().catch((error) => log(`update download failed: ${error}`));
  });
  autoUpdater.on("update-downloaded", (info) => {
    showNativeNotification(
      "ServerMind update ready",
      `Version ${info.version} will install when you quit.`,
      "/settings",
    );
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("update-ready", { version: info.version });
    }
  });
  autoUpdater.on("error", (error) => log(`auto-update error: ${error}`));
  autoUpdater.checkForUpdates().catch((error) => log(`update check failed: ${error}`));
}

function setupCrashReporter() {
  if (!loadSettings().crashReports) return;
  try {
    crashReporter.start({
      productName: "ServerMind",
      companyName: "ServerMind",
      submitURL: "",
      uploadToServer: false,
      compress: true,
      ignoreSystemCrashHandler: false,
    });
    log(`crash reporter started at ${app.getPath("crashDumps")}`);
  } catch (error) {
    log(`crash reporter failed: ${error}`);
  }
}

function diagnostics() {
  const settings = loadSettings();
  return {
    version: app.getVersion(),
    electron: process.versions.electron,
    chrome: process.versions.chrome,
    node: process.versions.node,
    platform: process.platform,
    arch: process.arch,
    portable: portableEnabled(),
    dataDir: resolvedDataDir(),
    logs: logPath(),
    crashDumps: app.getPath("crashDumps"),
    backendUrl,
    backendMode: settings.backendMode,
    settings: {
      launchAtLogin: settings.launchAtLogin,
      notifications: settings.notifications,
      crashReports: settings.crashReports,
      updateChannel: settings.updateChannel,
      stagedRollout: settings.stagedRollout,
    },
    lastCrash: crashReporter.getLastCrashReport(),
    status: statusState,
  };
}

function setupProtocol() {
  try {
    app.setAsDefaultProtocolClient("servermind");
  } catch (error) {
    log(`protocol registration failed: ${error}`);
  }
  app.on("open-url", (event, url) => {
    event.preventDefault();
    openDeepLink(url);
  });
}

ipcMain.handle("servermind:info", () => ({
  backendUrl,
  version: app.getVersion(),
  platform: process.platform,
  dataDir: resolvedDataDir(),
  portable: portableEnabled(),
  settings: loadSettings(),
  status: statusState,
}));

ipcMain.handle("servermind:settings", (_event, patch) => {
  const next = saveSettings(patch || {});
  if ("launchAtLogin" in (patch || {})) setLaunchAtLogin(next.launchAtLogin);
  return next;
});

ipcMain.handle("servermind:diagnostics", () => diagnostics());

ipcMain.handle("servermind:new-window", (_event, route) => {
  if (!backendUrl) return false;
  createWindow(`${backendUrl}${route || "/command"}`);
  return true;
});

ipcMain.handle("servermind:notify", (_event, payload) => {
  showNativeNotification(
    String(payload?.title || "ServerMind"),
    String(payload?.body || ""),
    String(payload?.route || "/dashboard"),
  );
  return true;
});

ipcMain.handle("servermind:check-updates", async () => {
  if (!autoUpdater || !app.isPackaged) return { available: false, reason: "updates unavailable" };
  try {
    const result = await autoUpdater.checkForUpdates();
    return { available: Boolean(result?.updateInfo), version: result?.updateInfo?.version };
  } catch (error) {
    return { available: false, error: String(error) };
  }
});

ipcMain.handle("servermind:install-update", () => {
  if (autoUpdater) autoUpdater.quitAndInstall(false, true);
});

ipcMain.handle("servermind:toggle-crash-reports", (_event, enabled) => {
  const next = saveSettings({ crashReports: Boolean(enabled) });
  if (next.crashReports) setupCrashReporter();
  return next;
});

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", (_event, argv) => {
    const deepLink = (argv || []).find((item) => String(item).startsWith("servermind://"));
    if (deepLink) {
      openDeepLink(deepLink);
      return;
    }
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    setupProtocol();
    setupCrashReporter();
    const settings = loadSettings();
    try {
      app.setLoginItemSettings({
        openAtLogin: Boolean(settings.launchAtLogin),
        openAsHidden: true,
      });
    } catch (error) {
      log(`login item setup failed: ${error}`);
    }

    try {
      if (!app.isPackaged && !process.env.SERVERMIND_DESKTOP_BACKEND) {
        backendUrl = DEV_URL;
        createWindow(`${DEV_URL}/dashboard`);
        createTray();
        return;
      }
      if (settings.backendMode === "remote") {
        const remote = normalizeRemoteUrl(settings.remoteUrl);
        if (!remote) throw new Error("Remote backend mode is enabled but no valid URL is configured.");
        backendUrl = remote;
        log(`using remote backend ${backendUrl}`);
      } else {
        const port = await findFreePort(BACKEND_START_PORT);
        backendUrl = `http://127.0.0.1:${port}`;
        log(`starting backend on ${backendUrl}`);
        startBackend(port);
      }
      const healthy = await waitForBackend(backendUrl);
      if (!healthy) {
        throw new Error(
          `The backend did not become healthy at ${backendUrl}.\nSee ${logPath()} for details.`,
        );
      }
      const startRoute = (process.argv || [])
        .find((item) => String(item).startsWith("servermind://"));
      createWindow(`${backendUrl}${startRoute ? parseDeepLink(startRoute) : "/command"}`);
      createTray();
      pollStatus();
      statusTimer = setInterval(pollStatus, 30000);
      setupAutoUpdater();
    } catch (error) {
      log(`startup failed: ${error.stack || error}`);
      const result = await dialog.showMessageBox({
        type: "error",
        title: "ServerMind backend unavailable",
        message: "The ServerMind backend is not reachable.",
        detail: `${String(error.message || error)}\n\nYou can open the offline read-only shell or quit.`,
        buttons: ["Open offline shell", "Quit"],
        defaultId: 0,
      });
      if (result.response === 0) {
        loadOffline();
        createTray();
      } else {
        app.quit();
      }
    }
  });

  app.on("before-quit", () => {
    shuttingDown = true;
    if (statusTimer) clearInterval(statusTimer);
    if (tray) {
      tray.destroy();
      tray = null;
    }
    stopBackend();
  });
  app.on("window-all-closed", () => {
    stopBackend();
    if (process.platform !== "darwin") app.quit();
  });
  app.on("activate", () => {
    if (!mainWindow && backendUrl) createWindow(`${backendUrl}/command`);
  });
}
