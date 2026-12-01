const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("servermindDesktop", {
  getInfo: () => ipcRenderer.invoke("servermind:info"),
  onBackendStopped: (callback) => {
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on("backend-stopped", listener);
    return () => ipcRenderer.removeListener("backend-stopped", listener);
  },
  platform: process.platform,
  versions: {
    electron: process.versions.electron,
    chrome: process.versions.chrome,
    node: process.versions.node,
  },
});
