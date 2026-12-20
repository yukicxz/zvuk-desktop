const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("zvukApp", {
  apiBase: "http://127.0.0.1:47821",
  platform: process.platform,
  windowControl: (action) => ipcRenderer.send("window-control", action),
  onMediaAction: (cb) => ipcRenderer.on("media-action", (_e, action) => cb(action)),
  updatePresence: (state) => ipcRenderer.send("update-presence", state),
  updateAppSettings: (settings) => ipcRenderer.send("update-app-settings", settings),
  getDiscordStatus: () => ipcRenderer.invoke("get-discord-status"),
  getAppVersion: () => ipcRenderer.invoke("get-app-version"),
  openExternal: (url) => ipcRenderer.invoke("open-external", url),
  openPath: (filePath) => ipcRenderer.invoke("open-path", filePath),
  runInstaller: (filePath) => ipcRenderer.invoke("run-installer", filePath),
  relaunchApp: () => ipcRenderer.invoke("relaunch-app"),
  onDiscordStatus: (cb) => ipcRenderer.on("discord-status", (_e, status) => cb(status)),
  pickCoverImage: () => ipcRenderer.invoke("pick-cover-image"),
  loginWithZvuk: () => ipcRenderer.invoke("login-with-zvuk"),
  clearAuthSession: () => ipcRenderer.invoke("clear-auth-session"),
});
