const { app, BrowserWindow, Tray, Menu, ipcMain, nativeImage, screen, shell } = require("electron");
const path = require("path");
const http = require("http");
const fs = require("fs");
const { spawn } = require("child_process");

const BACKEND_URL = "http://127.0.0.1:8787";
const APP_DIR = __dirname;
const HIDDEN = process.argv.includes("--hidden");
const SHOT_ARG = process.argv.find((a) => a.startsWith("--screenshot="));
const SCREENSHOT = SHOT_ARG ? SHOT_ARG.split("=")[1] : null;

let mainWindow = null;
let tray = null;
let popupWindow = null;
let popupTimer = null;
let pendingNotifyText = "";
let isQuitting = false;
let backendProc = null;

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
  app.on("second-instance", () => showMain());
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

function checkHealth(timeout = 1500) {
  return new Promise((resolve) => {
    const req = http.get(BACKEND_URL + "/api/health", { timeout }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}

async function ensureBackend() {
  if (await checkHealth()) return true;
  const py = path.join(process.env.LOCALAPPDATA || "", "Programs", "Python", "Python311", "pythonw.exe");
  const script = path.join(APP_DIR, "backend", "server.py");
  if (fs.existsSync(py) && fs.existsSync(script)) {
    try {
      backendProc = spawn(py, [script], { cwd: APP_DIR, windowsHide: true, stdio: "ignore" });
      backendProc.on("error", () => {});
    } catch (e) { /* ignore */ }
  }
  for (let i = 0; i < 70; i++) {
    if (await checkHealth(800)) return true;
    await sleep(300);
  }
  return false;
}

function showMain() {
  if (!mainWindow || mainWindow.isDestroyed()) createMainWindow();
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 470,
    height: 830,
    minWidth: 380,
    minHeight: 560,
    title: "TuBu",
    backgroundColor: "#1b0f21",
    autoHideMenuBar: true,
    show: !HIDDEN,
    icon: path.join(APP_DIR, "assets", "icon.png"),
    webPreferences: {
      preload: path.join(APP_DIR, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  });
  mainWindow.loadURL(BACKEND_URL + "/");
  mainWindow.on("close", (e) => {
    if (!isQuitting) { e.preventDefault(); mainWindow.hide(); }
  });
  mainWindow.on("closed", () => { mainWindow = null; });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  if (SCREENSHOT) {
    mainWindow.webContents.once("did-finish-load", async () => {
      await sleep(Number(process.env.TUBU_SHOT_DELAY || 2500));
      try {
        const img = await mainWindow.webContents.capturePage();
        fs.writeFileSync(SCREENSHOT, img.toPNG());
        console.log("SCREENSHOT_SAVED " + SCREENSHOT);
      } catch (e) { console.log("screenshot failed", e); }
      isQuitting = true;
      app.quit();
    });
  }
}

function closePopup() {
  clearTimeout(popupTimer);
  popupTimer = null;
  if (popupWindow && !popupWindow.isDestroyed()) {
    try { popupWindow.close(); } catch (e) {}
  }
  popupWindow = null;
}

function showNotification(text) {
  text = String(text || "").trim();
  if (!text) return;
  const isNew = !popupWindow || popupWindow.isDestroyed();
  pendingNotifyText = text;
  if (isNew) {
    const { workArea } = screen.getPrimaryDisplay();
    const W = 360, H = 122;
    popupWindow = new BrowserWindow({
      width: W, height: H,
      x: workArea.x + workArea.width - W - 14,
      y: workArea.y + workArea.height - H - 14,
      frame: false, transparent: true, resizable: false, movable: false,
      minimizable: false, maximizable: false, skipTaskbar: true,
      alwaysOnTop: true, focusable: false, show: false, hasShadow: false,
      webPreferences: {
        preload: path.join(APP_DIR, "preload.js"),
        contextIsolation: true, nodeIntegration: false, backgroundThrottling: false,
      },
    });
    popupWindow.setAlwaysOnTop(true, "screen-saver");
    popupWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
    popupWindow.loadURL(BACKEND_URL + "/notify.html?n=" + Date.now());
    popupWindow.webContents.once("did-finish-load", () => {
      if (popupWindow && !popupWindow.isDestroyed()) {
        popupWindow.webContents.send("notify:text", pendingNotifyText);
        popupWindow.showInactive();
      }
    });
    popupWindow.on("closed", () => { popupWindow = null; });
  } else {
    popupWindow.webContents.send("notify:text", text);
    popupWindow.webContents.send("notify:ding");
    popupWindow.showInactive();
  }
  clearTimeout(popupTimer);
  popupTimer = setTimeout(closePopup, 6200); // disappears after ~6 seconds
}

function quitApp() {
  isQuitting = true;
  closePopup();
  app.quit();
}

function createTray() {
  try {
    const iconPath = path.join(APP_DIR, "assets", "icon.png");
    let img = nativeImage.createFromPath(iconPath);
    if (img.isEmpty()) img = nativeImage.createEmpty();
    tray = new Tray(img.resize({ width: 16, height: 16 }));
    tray.setToolTip("TuBu");
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: "Open TuBu", click: () => showMain() },
      { label: "New chat", click: async () => { try { await fetch(BACKEND_URL + "/api/new_chat", { method: "POST" }); } catch (e) {} showMain(); } },
      { type: "separator" },
      { label: "Quit TuBu", click: () => quitApp() },
    ]));
    tray.on("click", () => showMain());
    tray.on("double-click", () => showMain());
  } catch (e) { /* tray optional */ }
}

ipcMain.on("tubu:notify", (_e, payload) => { showNotification(payload && payload.text); });
ipcMain.on("tubu:show-main", () => { closePopup(); showMain(); });
ipcMain.on("tubu:pause-notifications", () => { closePopup(); });
ipcMain.on("tubu:quit", () => quitApp());
ipcMain.handle("tubu:get-version", () => app.getVersion());

app.whenReady().then(async () => {
  await ensureBackend();
  createMainWindow();
  createTray();
  if (process.env.TUBU_TEST_NOTIFY) {
    setTimeout(() => showNotification(process.env.TUBU_TEST_NOTIFY), 1800);
    if (process.env.TUBU_TEST_NOTIFY_SHOT) {
      setTimeout(async () => {
        try {
          if (popupWindow && !popupWindow.isDestroyed()) {
            const img = await popupWindow.webContents.capturePage();
            fs.writeFileSync(process.env.TUBU_TEST_NOTIFY_SHOT, img.toPNG());
            console.log("POPUP_SHOT_SAVED");
          }
        } catch (e) { console.log("popup shot failed", e); }
        isQuitting = true;
        app.quit();
      }, 4200);
    }
  }
});

app.on("window-all-closed", () => { /* stay alive in tray */ });
app.on("before-quit", () => { isQuitting = true; });
