'use strict';

const { contextBridge, ipcRenderer } = require('electron');

function markElectronShell() {
  try { if (document.documentElement) document.documentElement.classList.add('electron-shell'); } catch (_) { /* ignore */ }
  try { if (document.body) document.body.classList.add('electron-shell'); } catch (_) { /* ignore */ }
}
markElectronShell();
window.addEventListener('DOMContentLoaded', markElectronShell);
window.addEventListener('load', markElectronShell);

contextBridge.exposeInMainWorld('MARDRUS_ELECTRON', true);
contextBridge.exposeInMainWorld('mardusElectron', {
  minimize: () => ipcRenderer.invoke('mardus:minimize'),
  toggleMaximize: () => ipcRenderer.invoke('mardus:toggle-maximize'),
  close: () => ipcRenderer.invoke('mardus:close'),
  isMaximized: () => ipcRenderer.invoke('mardus:is-maximized'),
  pickFolder: (initial) => ipcRenderer.invoke('mardus:pick-folder', initial),
  openExternal: (url) => ipcRenderer.invoke('mardus:open-external', url),
  onOpenBrowser: (callback) => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, url) => callback(url);
    ipcRenderer.on('mardus:open-browser', handler);
    return () => ipcRenderer.removeListener('mardus:open-browser', handler);
  }
});
