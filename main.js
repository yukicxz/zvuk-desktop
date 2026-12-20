const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, dialog, nativeImage, shell, session } = require("electron");
const path = require("path");
const { spawn } = require("child_process");
const http = require("http");
const fs = require("fs");

let RPC = null;
try {
  RPC = require("discord-rpc");
} catch (e) {
  console.warn("discord-rpc not loaded:", e.message);
}

const BACKEND_PORT = 47821;

// Keep Chromium lean on RAM & low-CPU when minimized to tray
app.commandLine.appendSwitch("js-flags", "--max-old-space-size=256");
app.commandLine.appendSwitch("enable-gpu-rasterization");

let mainWindow = null;
let tray = null;
let backendProc = null;
let isQuitting = false;

let rpcClient = null;
let rpcReady = false;
let rpcEnabled = true;
let rpcClientId = "";
let rpcStatus = { connected: false, message: "Не настроен Discord Application ID" };
let rpcTimer = null;
let minimizeToTray = true;
let lastPresenceState = null;

function getDataDir() {
  if (app.isPackaged) {
    return path.join(app.getPath("userData"), "data");
  }
  return path.join(__dirname, "data");
}

function loadConfigFile() {
  try {
    const p = path.join(getDataDir(), "config.json");
    if (fs.existsSync(p)) {
      return JSON.parse(fs.readFileSync(p, "utf-8"));
    }
  } catch (e) {}
  return {};
}

const pkgJson = (() => {
  try { return JSON.parse(fs.readFileSync(path.join(__dirname, "package.json"), "utf-8")); } catch (e) { return { version: "1.0.0" }; }
})();

function startBackend() {
  const dataDir = getDataDir();
  try { fs.mkdirSync(dataDir, { recursive: true }); } catch (e) {}
  const baseEnv = {
    ...process.env,
    ZVUK_BACKEND_PORT: String(BACKEND_PORT),
    ZVUK_DATA_DIR: dataDir,
    ZVUK_APP_ROOT: __dirname,
    ZVUK_APP_VERSION: pkgJson.version || "1.0.0",
    PYTHONIOENCODING: "utf-8",
  };

  // In packaged .exe build, run bundled standalone zvuk-backend.exe (no Python needed!)
  if (app.isPackaged) {
    const exeName = process.platform === "win32" ? "zvuk-backend.exe" : "zvuk-backend";
    const bundled = path.join(process.resourcesPath, "backend", exeName);
    if (fs.existsSync(bundled)) {
      backendProc = spawn(bundled, [], {
        cwd: path.dirname(bundled),
        env: baseEnv,
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
      backendProc.stdout.on("data", (d) => process.stdout.write(d.toString()));
      backendProc.stderr.on("data", (d) => process.stderr.write(d.toString()));
      return;
    }
  }

  const scriptPath = path.join(__dirname, "backend", "server.py");
  const candidates = process.env.ZVUK_PYTHON
    ? [process.env.ZVUK_PYTHON]
    : process.platform === "win32"
      ? ["pythonw", "python", "py"]
      : ["python3", "python"];

  let idx = 0;
  function trySpawn() {
    const cmd = candidates[idx++];
    if (!cmd) return;
    const args = cmd === "py" ? ["-3", scriptPath] : [scriptPath];
    backendProc = spawn(cmd, args, {
      cwd: __dirname,
      env: baseEnv,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    backendProc.on("error", () => trySpawn());
    backendProc.stdout.on("data", (d) => process.stdout.write(d.toString()));
    backendProc.stderr.on("data", (d) => process.stderr.write(d.toString()));
  }
  trySpawn();
}

function waitForBackend(timeoutMs = 15000) {
  const start = Date.now();
  return new Promise((resolve) => {
    const check = () => {
      const req = http.get(`http://127.0.0.1:${BACKEND_PORT}/api/health`, (res) => {
        res.resume();
        resolve(true);
      });
      req.on("error", () => {
        if (Date.now() - start > timeoutMs) resolve(false);
        else setTimeout(check, 100);
      });
      req.setTimeout(1000, () => req.destroy());
    };
    check();
  });
}

function getAppIcon() {
  const iconPath = path.join(__dirname, "assets", "icon.png");
  if (fs.existsSync(iconPath)) return nativeImage.createFromPath(iconPath);
  return nativeImage.createEmpty();
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 960,
    minHeight: 620,
    frame: false,
    backgroundColor: "#0b0b0f",
    title: "Звук",
    icon: getAppIcon(),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: true,
    },
  });

  mainWindow.loadFile(path.join(__dirname, "renderer", "index.html"));

  mainWindow.once("ready-to-show", () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });

  mainWindow.on("close", (e) => {
    if (!isQuitting && minimizeToTray) {
      e.preventDefault();
      mainWindow.hide();
      // Immediately unload local LLM from RAM when minimized to tray (0 MB LLM RAM / 0% CPU in background!)
      fetch(`http://127.0.0.1:${BACKEND_PORT}/api/ai/unload`, { method: "POST" }).catch(() => {});
    }
  });
}

function createTray() {
  const icon = getAppIcon().resize({ width: 24, height: 24 });
  tray = new Tray(icon);
  tray.setToolTip("Звук Desktop");

  const contextMenu = Menu.buildFromTemplate([
    {
      label: "Открыть Звук",
      click: () => {
        if (mainWindow) {
          mainWindow.show();
          mainWindow.focus();
        }
      },
    },
    { type: "separator" },
    { label: "Играть / Пауза", click: () => mainWindow && mainWindow.webContents.send("media-action", "play-pause") },
    { label: "Следующий трек", click: () => mainWindow && mainWindow.webContents.send("media-action", "next") },
    { label: "Предыдущий трек", click: () => mainWindow && mainWindow.webContents.send("media-action", "prev") },
    { type: "separator" },
    {
      label: "Выход",
      click: () => {
        isQuitting = true;
        app.quit();
      },
    },
  ]);

  tray.setContextMenu(contextMenu);
  tray.on("click", () => {
    if (!mainWindow) return;
    if (mainWindow.isVisible()) mainWindow.focus();
    else {
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

function registerMediaShortcuts() {
  const bindings = {
    MediaPlayPause: "play-pause",
    MediaNextTrack: "next",
    MediaPreviousTrack: "prev",
    MediaStop: "pause",
  };
  for (const [key, action] of Object.entries(bindings)) {
    try {
      globalShortcut.register(key, () => {
        if (mainWindow) mainWindow.webContents.send("media-action", action);
      });
    } catch (e) {}
  }
}

function setRpcStatus(connected, message) {
  rpcStatus = { connected, message };
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("discord-status", rpcStatus);
  }
}

function destroyDiscordRPC() {
  if (rpcTimer) {
    clearInterval(rpcTimer);
    rpcTimer = null;
  }
  if (rpcClient) {
    try { rpcClient.destroy(); } catch (e) {}
    rpcClient = null;
  }
  rpcReady = false;
}

function initDiscordRPC() {
  destroyDiscordRPC();
  if (!RPC || !rpcEnabled) {
    setRpcStatus(false, "Выключено в настройках");
    return;
  }
  const cid = (rpcClientId || "").trim();
  if (!cid || !/^\d{15,22}$/.test(cid)) {
    setRpcStatus(false, "Укажи Discord Application ID в Настройках (создаётся за 10 сек)");
    return;
  }

  const tryConnect = () => {
    if (!rpcEnabled || rpcReady) return;
    try {
      rpcClient = new RPC.Client({ transport: "ipc" });
      rpcClient.on("ready", () => {
        rpcReady = true;
        const uname = rpcClient.user ? rpcClient.user.username : "Discord";
        setRpcStatus(true, `Подключено (${uname})`);
        if (lastPresenceState) updateDiscordPresence(lastPresenceState);
      });
      rpcClient.on("disconnected", () => {
        rpcReady = false;
        setRpcStatus(false, "Отключено от Discord");
      });
      rpcClient.login({ clientId: cid }).catch((err) => {
        rpcReady = false;
        const msg = err && err.message ? err.message : "Discord не запущен или неверный ID";
        setRpcStatus(false, `Ошибка: ${msg}`);
      });
    } catch (e) {
      rpcReady = false;
      setRpcStatus(false, `Ошибка: ${e.message}`);
    }
  };

  tryConnect();
  rpcTimer = setInterval(tryConnect, 25000);
}

let lastRpcSentAt = 0;
let lastRpcTrackKey = "";
let rpcDeferredTimer = null;

function sendDiscordActivityNow(state) {
  if (!rpcEnabled || !rpcReady || !rpcClient) return;
  try {
    if (!state || !state.title) {
      lastRpcTrackKey = "";
      rpcClient.clearActivity().catch(() => {});
      return;
    }
    const lyric = state.playing && state.lyricLine ? String(state.lyricLine).trim() : "";
    const titleStr = String(state.title);
    const artistsStr = String(state.artists || "Звук");
    const albumStr = String(state.album || "Звук Desktop");
    // status_display_type: 2 -> shows `details` (track name) in bold when hovering profile in a channel instead of generic "Звук"
    const activity = {
      type: 2,
      status_display_type: 2,
      details: (lyric ? `${titleStr} — ${artistsStr}` : titleStr).slice(0, 128),
      state: (lyric ? `♪ ${lyric}` : artistsStr).slice(0, 128),
      assets: {
        large_image: state.cover || undefined,
        large_text: (lyric && albumStr !== "Звук Desktop" ? `${albumStr} · Звук` : albumStr).slice(0, 128),
      },
      instance: false,
    };
    if (state.playing && state.duration > 0) {
      const nowMs = Date.now();
      const startMs = nowMs - Math.floor((state.currentTime || 0) * 1000);
      activity.timestamps = {
        start: Math.floor(startMs / 1000),
        end: Math.floor((startMs + state.duration * 1000) / 1000),
      };
    }
    lastRpcSentAt = Date.now();
    lastRpcTrackKey = `${titleStr}|${artistsStr}|${state.playing ? 1 : 0}`;
    rpcClient.request("SET_ACTIVITY", { pid: process.pid, activity }).catch(() => {});
  } catch (e) {}
}

function updateDiscordPresence(state) {
  lastPresenceState = state;
  if (tray) {
    if (state && state.title) {
      tray.setToolTip(`${state.playing ? "▶" : "⏸"} ${state.artists} — ${state.title}`);
    } else {
      tray.setToolTip("Звук Desktop");
    }
  }
  if (!rpcEnabled || !rpcReady || !rpcClient) return;
  if (rpcDeferredTimer) {
    clearTimeout(rpcDeferredTimer);
    rpcDeferredTimer = null;
  }
  const trackKey = state && state.title ? `${state.title}|${state.artists || ""}|${state.playing ? 1 : 0}` : "";
  const isLyricOnlyUpdate = trackKey && trackKey === lastRpcTrackKey && !!state.lyricOnly;
  const elapsed = Date.now() - lastRpcSentAt;
  // Throttle pure lyric-line updates to every 3.5s so Discord never rate-limits SET_ACTIVITY
  if (isLyricOnlyUpdate && elapsed < 3500) {
    rpcDeferredTimer = setTimeout(() => {
      rpcDeferredTimer = null;
      if (lastPresenceState) sendDiscordActivityNow(lastPresenceState);
    }, 3500 - elapsed);
    return;
  }
  sendDiscordActivityNow(state);
}

ipcMain.on("window-control", (_e, action) => {
  if (!mainWindow) return;
  if (action === "minimize") mainWindow.minimize();
  else if (action === "maximize") {
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
  } else if (action === "close") {
    if (minimizeToTray) mainWindow.hide();
    else {
      isQuitting = true;
      app.quit();
    }
  }
});

ipcMain.on("update-presence", (_e, state) => updateDiscordPresence(state));

ipcMain.on("update-app-settings", (_e, settings) => {
  if (typeof settings.minimizeToTray === "boolean") minimizeToTray = settings.minimizeToTray;
  let needRpcReconnect = false;
  if (typeof settings.discordRpc === "boolean" && settings.discordRpc !== rpcEnabled) {
    rpcEnabled = settings.discordRpc;
    needRpcReconnect = true;
  }
  if (typeof settings.discordClientId === "string" && settings.discordClientId.trim() !== rpcClientId) {
    rpcClientId = settings.discordClientId.trim();
    needRpcReconnect = true;
  }
  if (needRpcReconnect) {
    initDiscordRPC();
  }
});

ipcMain.handle("get-discord-status", () => rpcStatus);
ipcMain.handle("get-app-version", () => pkgJson.version || "1.0.0");
ipcMain.handle("open-external", (_e, url) => shell.openExternal(url));
ipcMain.handle("open-path", (_e, filePath) => shell.openPath(filePath));
ipcMain.handle("run-installer", (_e, filePath) => {
  try {
    const child = spawn(filePath, [], { detached: true, stdio: "ignore" });
    child.unref();
    isQuitting = true;
    if (backendProc) { try { backendProc.kill(); } catch (e) {} }
    setTimeout(() => app.exit(0), 400);
    return true;
  } catch (e) {
    shell.openPath(filePath);
    return false;
  }
});
ipcMain.handle("relaunch-app", () => {
  isQuitting = true;
  if (backendProc) {
    try { backendProc.kill(); } catch (e) {}
  }
  app.relaunch();
  app.exit(0);
});
ipcMain.handle("pick-cover-image", async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: "Выбери обложку для плейлиста",
    properties: ["openFile"],
    filters: [{ name: "Изображения", extensions: ["png", "jpg", "jpeg", "webp", "gif"] }],
  });
  if (res.canceled || !res.filePaths || !res.filePaths.length) return null;
  return res.filePaths[0];
});
ipcMain.handle("clear-auth-session", async () => {
  try {
    const authSes = session.fromPartition("persist:zvuk-auth");
    await authSes.clearStorageData();
  } catch (e) {}
  return { ok: true };
});
ipcMain.handle("login-with-zvuk", async () => {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (res) => {
      if (settled) return;
      settled = true;
      if (pollTimer) clearInterval(pollTimer);
      try { if (authWin && !authWin.isDestroyed()) authWin.close(); } catch (e) {}
      resolve(res);
    };
    const authWin = new BrowserWindow({
      width: 540,
      height: 740,
      parent: mainWindow || undefined,
      modal: false,
      title: "Вход в Звук (Сбер ID)",
      backgroundColor: "#0e0d0c",
      autoHideMenuBar: true,
      webPreferences: {
        partition: "persist:zvuk-auth",
        contextIsolation: true,
        nodeIntegration: false,
      },
    });
    authWin.on("closed", () => finish({ ok: false, canceled: true }));

    const checkProfile = async () => {
      if (settled || !authWin || authWin.isDestroyed()) return;
      try {
        const curUrl = authWin.webContents.getURL() || "";
        if (!curUrl.includes("zvuk.com")) return;
        const data = await authWin.webContents.executeJavaScript(
          `fetch("https://zvuk.com/api/tiny/profile", { credentials: "include" }).then(r => r.json()).catch(() => null)`,
          true
        );
        const r = data && data.result;
        if (r && r.token && (r.is_registered === true || r.name || r.email || r.phone)) {
          finish({ ok: true, token: String(r.token).trim(), name: r.name || "" });
        }
      } catch (e) {}
    };

    const pollTimer = setInterval(checkProfile, 1400);
    authWin.webContents.on("did-finish-load", checkProfile);
    authWin.loadURL("https://zvuk.com/login");
  });
});

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (!mainWindow.isVisible()) mainWindow.show();
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    // Fix YouTube Embed Error 153 / 152-4 on Electron file:// origin:
    // YouTube requires a valid non-YouTube HTTP Referer on /embed/* requests (not empty, not file://, and not youtube.com itself).
    try {
      session.defaultSession.webRequest.onBeforeSendHeaders(
        { urls: ["https://*.youtube.com/embed/*", "https://*.youtube-nocookie.com/embed/*"] },
        (details, callback) => {
          const hdrs = { ...details.requestHeaders };
          const ref = hdrs.Referer || hdrs.referer || "";
          if (!ref || ref.startsWith("file:") || ref.includes("youtube.com") || ref.includes("youtube-nocookie.com")) {
            delete hdrs.referer;
            hdrs.Referer = "https://zvuk-desktop.app/";
          }
          callback({ requestHeaders: hdrs });
        }
      );
    } catch (e) {}

    const cfg = loadConfigFile();
    if (typeof cfg.minimizeToTray === "boolean") minimizeToTray = cfg.minimizeToTray;
    if (typeof cfg.discordRpc === "boolean") rpcEnabled = cfg.discordRpc;
    if (typeof cfg.discordClientId === "string") rpcClientId = cfg.discordClientId.trim();

    startBackend();
    await waitForBackend(12000);
    createWindow();
    createTray();
    registerMediaShortcuts();
    initDiscordRPC();
  });

  app.on("will-quit", () => {
    globalShortcut.unregisterAll();
    destroyDiscordRPC();
    if (backendProc) {
      try { backendProc.kill(); } catch (e) {}
    }
  });
}
