const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("servermindDesktop", {
  getInfo: () => ipcRenderer.invoke("servermind:info"),
  getSettings: () => ipcRenderer.invoke("servermind:settings", {}),
  updateSettings: (patch) => ipcRenderer.invoke("servermind:settings", patch),
  diagnostics: () => ipcRenderer.invoke("servermind:diagnostics"),
  openWindow: (route) => ipcRenderer.invoke("servermind:new-window", route),
  notify: (payload) => ipcRenderer.invoke("servermind:notify", payload),
  checkForUpdates: () => ipcRenderer.invoke("servermind:check-updates"),
  installUpdate: () => ipcRenderer.invoke("servermind:install-update"),
  toggleCrashReports: (enabled) => ipcRenderer.invoke("servermind:toggle-crash-reports", enabled),
  onBackendStopped: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on("backend-stopped", listener);
    return () => ipcRenderer.removeListener("backend-stopped", listener);
  },
  onStatus: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on("desktop-status", listener);
    return () => ipcRenderer.removeListener("desktop-status", listener);
  },
  onUpdateAvailable: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on("update-available", listener);
    return () => ipcRenderer.removeListener("update-available", listener);
  },
  onUpdateReady: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on("update-ready", listener);
    return () => ipcRenderer.removeListener("update-ready", listener);
  },
  platform: process.platform,
  versions: {
    electron: process.versions.electron,
    chrome: process.versions.chrome,
    node: process.versions.node,
  },
});
