const { app, BrowserWindow, dialog, ipcMain, shell, Menu } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

app.setName("ServerMind");
app.setAppUserModelId("com.servermind.desktop");

const DEV_URL = process.env.SERVERMIND_DEV_URL || "http://localhost:47832";
const BACKEND_START_PORT = Number(process.env.SERVERMIND_DESKTOP_PORT || 47841);

let backendProcess = null;
let mainWindow = null;
let backendUrl = null;
let shuttingDown = false;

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
    const request = http.get(`${url}/api/v1/health`, { timeout: 1500 }, (response) => {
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
  const dataDir = path.join(app.getPath("userData"), "data");
  const consoleDir = path.join(process.resourcesPath, "console");
  fs.mkdirSync(dataDir, { recursive: true });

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
    if (!shuttingDown && mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("backend-stopped", { code, signal });
      dialog
        .showMessageBox(mainWindow, {
          type: "error",
          title: "ServerMind backend stopped",
          message: "The local ServerMind backend is no longer running.",
          detail: "You can retry, or quit and restart the app. Desktop logs are in the app data folder.",
          buttons: ["Retry", "Quit"],
          defaultId: 0,
        })
        .then(({ response }) => {
          if (response === 0) app.relaunch();
          app.quit();
        });
    }
  });
  return child;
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
  window.webContents.setWindowOpenHandler(({ url: target }) => {
    if (target.startsWith("http://") || target.startsWith("https://")) {
      shell.openExternal(target);
    }
    return { action: "deny" };
  });
  window.webContents.on("will-navigate", (event, target) => {
    if (backendUrl && target.startsWith(backendUrl)) return;
    if (target.startsWith(DEV_URL)) return;
    event.preventDefault();
    if (target.startsWith("http://") || target.startsWith("https://")) {
      shell.openExternal(target);
    }
  });

  window.loadURL(url);
  mainWindow = window;
  window.on("closed", () => {
    mainWindow = null;
  });
}

ipcMain.handle("servermind:info", () => ({
  backendUrl,
  version: app.getVersion(),
  platform: process.platform,
  dataDir: path.join(app.getPath("userData"), "data"),
}));

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    try {
      if (!app.isPackaged && !process.env.SERVERMIND_DESKTOP_BACKEND) {
        backendUrl = DEV_URL;
        createWindow(`${DEV_URL}/dashboard`);
        return;
      }
      const port = await findFreePort(BACKEND_START_PORT);
      backendUrl = `http://127.0.0.1:${port}`;
      log(`starting backend on ${backendUrl}`);
      startBackend(port);
      const healthy = await waitForBackend(backendUrl);
      if (!healthy) {
        throw new Error(
          `The backend did not become healthy at ${backendUrl}.\nSee ${logPath()} for details.`,
        );
      }
      createWindow(`${backendUrl}/dashboard`);
    } catch (error) {
      log(`startup failed: ${error.stack || error}`);
      dialog.showErrorBox("ServerMind could not start", String(error.message || error));
      app.quit();
    }
  });

  app.on("before-quit", stopBackend);
  app.on("window-all-closed", () => {
    stopBackend();
    if (process.platform !== "darwin") app.quit();
  });
  app.on("activate", () => {
    if (!mainWindow && backendUrl) createWindow(`${backendUrl}/dashboard`);
  });
}
