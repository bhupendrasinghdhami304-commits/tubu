const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tubu", {
  notify: (payload) => ipcRenderer.send("tubu:notify", payload || {}),
  showMain: () => ipcRenderer.send("tubu:show-main"),
  pauseNotifications: () => ipcRenderer.send("tubu:pause-notifications"),
  quit: () => ipcRenderer.send("tubu:quit"),
  getVersion: () => ipcRenderer.invoke("tubu:get-version"),
  onNotifyText: (cb) => ipcRenderer.on("notify:text", (_e, text) => cb(text)),
  onNotifyDing: (cb) => ipcRenderer.on("notify:ding", () => cb()),
  platform: process.platform,
});
