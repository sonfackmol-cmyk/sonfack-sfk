const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("sfk", {
  saveUrl: (url) => ipcRenderer.invoke("save-url", url),
});
