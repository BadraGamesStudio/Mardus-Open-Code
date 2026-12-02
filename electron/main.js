'use strict';

const { app, BrowserWindow, ipcMain, dialog, session, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const path = require('path');

const APP_NAME = 'Mardus Code';
const DATA_DIR = path.join(process.env.LOCALAPPDATA || app.getPath('userData'), 'MardusCode');
const INSTANCE_FILE = path.join(DATA_DIR, 'instance.json');

let mainWindow = null;
let backend = null;
let quitting = false;

function log(...args) {
  try {
    if (!app.isPackaged) console.log('[mardus]', ...args);
  } catch (_) { /* ignore */ }
}

function readInstance() {
  try {
    const raw = fs.readFileSync(INSTANCE_FILE, 'utf8');
    const data = JSON.parse(raw);
    if (data && data.port && data.token) return data;
  } catch (_) { /* not ready */ }
  return null;
}

function ping(port, token) {
  return new Promise((resolve) => {
    const req = http.request({
      hostname: '127.0.0.1',
      port,
      path: '/api/ping',
      method: 'GET',
      timeout: 1500,
      headers: { 'X-Mardrus-Token': token }
    }, (res) => {
      let body = '';
      res.on('data', (chunk) => { body += chunk; });
      res.on('end', () => {
        try {
          const data = JSON.parse(body);
          resolve(res.statusCode === 200 && data && data.app === APP_NAME);
        } catch (_) { resolve(false); }
      });
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
    req.end();
  });
}

async function stopStaleBackend() {
  const instance = readInstance();
  if (!instance) return;
  await new Promise((resolve) => {
    const req = http.request({
      hostname: '127.0.0.1',
      port: instance.port,
      path: '/api/quit',
      method: 'POST',
      timeout: 1200,
      headers: {
        'X-Mardrus-Token': instance.token,
        'Content-Type': 'application/json',
        'Content-Length': 2
      }
    }, (res) => { res.resume(); res.on('end', resolve); });
    req.on('error', resolve);
    req.on('timeout', () => { req.destroy(); resolve(); });
    req.write('{}');
    req.end();
  });
  await new Promise((resolve) => setTimeout(resolve, 350));
}

function enginePath() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'app', 'engine', 'MardusCodeEngine.exe');
  }
  return path.join(__dirname, 'engine', 'MardusCodeEngine.exe');
}

function spawnBackend() {
  const engine = enginePath();
  if (fs.existsSync(engine)) {
    log('starting engine', engine);
    return spawn(engine, ['--server-only'], {
      cwd: path.dirname(engine),
      windowsHide: true,
      stdio: 'ignore',
      env: { ...process.env, MARDRUS_ELECTRON: '1' }
    });
  }

  // Development fallback: run the Python source with the current interpreter.
  const script = path.join(__dirname, '..', 'mardus_code_app.py');
  log('starting python backend', script);
  return spawn(process.env.PYTHON || 'python', [script, '--server-only'], {
    cwd: path.dirname(script),
    windowsHide: true,
    stdio: 'ignore',
    env: { ...process.env, MARDRUS_ELECTRON: '1' }
  });
}

async function waitForBackend(proc, timeoutMs = 90000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    if (proc && proc.exitCode !== null) {
      throw new Error('The Mardus Code engine stopped before it was ready.');
    }
    const instance = readInstance();
    if (instance && await ping(instance.port, instance.token)) {
      return instance;
    }
    await new Promise((resolve) => setTimeout(resolve, 180));
  }
  throw new Error('Timed out while starting the Mardus Code engine.');
}

async function startBackend() {
  try { fs.mkdirSync(DATA_DIR, { recursive: true }); } catch (_) { /* ignore */ }
  await stopStaleBackend();
  try { fs.unlinkSync(INSTANCE_FILE); } catch (_) { /* ignore */ }
  backend = spawnBackend();
  backend.on('error', (err) => log('engine error', err && err.message));
  backend.on('exit', (code) => log('engine exited', code));
  return waitForBackend(backend);
}

function createWindow(url) {
  mainWindow = new BrowserWindow({
    width: 1480,
    height: 960,
    minWidth: 430,
    minHeight: 540,
    title: APP_NAME,
    backgroundColor: '#ffffff',
    autoHideMenuBar: true,
    show: false,
    icon: path.join(__dirname, '..', 'app', 'assets', 'favicon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      webviewTag: true,
      spellcheck: true
    }
  });

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    mainWindow.focus();
  });

  mainWindow.webContents.setWindowOpenHandler(({ url: target }) => {
    if (/^https?:\/\//i.test(target)) mainWindow.webContents.send('mardus:open-browser', target);
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, target) => {
    try {
      const current = new URL(mainWindow.webContents.getURL());
      const next = new URL(target);
      if (current.origin === next.origin) return;
    } catch (_) { /* ignore */ }
    if (/^https?:\/\//i.test(target)) {
      event.preventDefault();
      mainWindow.webContents.send('mardus:open-browser', target);
    }
  });

  mainWindow.loadURL(url);
  mainWindow.on('closed', () => { mainWindow = null; });
}

function allowPermissions() {
  try {
    session.defaultSession.setPermissionRequestHandler((_webContents, permission, callback) => {
      const allowed = new Set([
        'media', 'mediaKeySystem', 'notifications', 'clipboard-read',
        'clipboard-sanitized-write', 'fullscreen', 'openExternal'
      ]);
      callback(allowed.has(permission));
    });
    session.defaultSession.setPermissionCheckHandler((_wc, permission) => {
      return ['media', 'notifications', 'clipboard-read', 'clipboard-sanitized-write', 'fullscreen'].includes(permission);
    });
  } catch (err) {
    log('permission handler failed', err && err.message);
  }
}

ipcMain.handle('mardus:minimize', () => { if (mainWindow) mainWindow.minimize(); });
ipcMain.handle('mardus:toggle-maximize', () => {
  if (!mainWindow) return false;
  if (mainWindow.isMaximized()) mainWindow.unmaximize();
  else mainWindow.maximize();
  return mainWindow.isMaximized();
});
ipcMain.handle('mardus:close', () => { if (mainWindow) mainWindow.close(); });
ipcMain.handle('mardus:is-maximized', () => !!(mainWindow && mainWindow.isMaximized()));
ipcMain.handle('mardus:pick-folder', async (_event, initial) => {
  const result = await dialog.showOpenDialog(mainWindow, {
    title: 'Ouvrir un projet',
    defaultPath: initial || app.getPath('documents'),
    properties: ['openDirectory', 'createDirectory']
  });
  if (result.canceled || !result.filePaths.length) return { canceled: true };
  return { canceled: false, path: result.filePaths[0] };
});
ipcMain.handle('mardus:open-external', async (_event, target) => {
  if (!/^https?:\/\//i.test(String(target || ''))) return false;
  await shell.openExternal(target);
  return true;
});

app.setAppUserModelId('com.mardus.code');

app.on('web-contents-created', (_event, contents) => {
  if (contents.getType() !== 'webview') return;
  contents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) {
      contents.loadURL(url).catch(() => {});
    }
    return { action: 'deny' };
  });
});

app.whenReady().then(async () => {
  allowPermissions();
  try {
    const instance = await startBackend();
    createWindow(`http://127.0.0.1:${instance.port}/`);
  } catch (err) {
    dialog.showErrorBox(APP_NAME + ' could not start', String(err && err.message || err));
    app.quit();
  }
});

app.on('window-all-closed', () => {
  quitting = true;
  if (backend) {
    try { backend.kill(); } catch (_) { /* ignore */ }
  }
  app.quit();
});

app.on('before-quit', () => {
  quitting = true;
  if (backend) {
    try { backend.kill(); } catch (_) { /* ignore */ }
    backend = null;
  }
});

process.on('exit', () => {
  if (backend && !quitting) {
    try { backend.kill(); } catch (_) { /* ignore */ }
  }
});
