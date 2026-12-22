const { app, BrowserWindow, ipcMain } = require("electron");
const fs = require("fs");
const path = require("path");

function configPath() {
  return path.join(app.getPath("userData"), "config.json");
}

function readUrl() {
  try {
    const data = JSON.parse(fs.readFileSync(configPath(), "utf8"));
    return typeof data.url === "string" ? data.url : "";
  } catch (err) {
    return "";
  }
}

function saveUrl(url) {
  fs.mkdirSync(path.dirname(configPath()), { recursive: true });
  fs.writeFileSync(configPath(), JSON.stringify({ url }, null, 2));
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 980,
    minHeight: 700,
    backgroundColor: "#05070d",
    title: "SONFACK SFK",
    icon: path.join(__dirname, "build", "icon.png"),
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  const url = readUrl();
  if (url) win.loadURL(url);
  else win.loadFile(path.join(__dirname, "setup.html"));
  return win;
}

app.whenReady().then(() => {
  ipcMain.handle("save-url", (_event, url) => {
    const clean = String(url || "").trim().replace(/\/$/, "");
    if (!/^https?:\/\//i.test(clean)) {
      throw new Error("L'adresse doit commencer par https://");
    }
    saveUrl(clean);
    return clean;
  });
  createWindow();
});

app.on("window-all-closed", () => app.quit());
