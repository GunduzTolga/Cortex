import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

/**
 * The electron module, as much of it as the code under test calls, so the
 * main process's services run under node:test (Krewgent's
 * tests/electron-stub.mjs, cut to this app).
 *
 * One data folder per test file: `node --test` runs each file in its own
 * process, several at once, and two writing one settings file would be
 * testing each other. Named after the running bundle, and emptied as the file
 * loads, so a run starts from nothing and the set of folders stays bounded.
 */
const noop = () => undefined;
const bundle = (process.argv[1] || '').split(/[\\/]/).pop().replace(/\.mjs$/, '');
const userData = path.join(os.tmpdir(), 'cortex-desktop-test', bundle || 'shared');
if (bundle) fs.rmSync(userData, { recursive: true, force: true });

export const app = {
  // Documents beside the data folder, not in it: the default vault is made there and the data folder is refused as one.
  getPath: (name) => (name === 'documents' ? path.join(userData + '-belgeler') : name === 'downloads' ? path.join(userData + '-indirilenler') : userData),
  getVersion: () => '0.0.0-test',
  // Where the app's own files are: an empty folder here, so nothing beside it is taken for the app's.
  getAppPath: () => path.join(userData, 'app'),
  on: noop,
  whenReady: async () => undefined,
  requestSingleInstanceLock: () => true,
  quit: noop,
  isPackaged: false,
  loginItems: [],
  // Whether Windows has the start-up entry (its Run value), as the last write left it; a test may set it.
  loginEntry: false,
  setLoginItemSettings(settings) {
    this.loginItems.push(settings);
    this.loginEntry = settings.openAtLogin;
  },
  getLoginItemSettings() {
    return { openAtLogin: this.loginEntry };
  },
  // Whether a program is registered for a link's scheme; a test sets it.
  protocolApps: {},
  getApplicationNameForProtocol(url) {
    return this.protocolApps[url] ?? '';
  },
};

/** The handlers registered by electron/ipc.ts, by channel, for a test to call as the window would. */
export const handlers = new Map();
export const ipcMain = {
  handle: (channel, listener) => void handlers.set(channel, listener),
};

/** What the system's folder dialog answers next; a test sets it. */
export const dialogAnswer = { value: { canceled: true, filePaths: [] } };
export const dialog = { showOpenDialog: async () => dialogAnswer.value };

/** What the bin and the outside openings did, for a test to read; the real ones touch the desktop. */
export const shellCalls = [];
export const shell = {
  openExternal: async (url) => void shellCalls.push(['openExternal', url]),
  openPath: async (file) => (shellCalls.push(['openPath', file]), ''),
  showItemInFolder: (file) => void shellCalls.push(['showItemInFolder', file]),
  trashItem: async (file) => {
    shellCalls.push(['trashItem', file]);
    fs.rmSync(file, { recursive: true, force: true });
  },
};

/** The system's encrypted store, as safeStorage is: reversible, and never the text it was given. */
export const safeStorage = {
  isEncryptionAvailable: () => true,
  encryptString: (text) => Buffer.from(`sealed:${Buffer.from(text, 'utf8').toString('hex')}`, 'utf8'),
  decryptString: (sealed) => Buffer.from(sealed.toString('utf8').slice('sealed:'.length), 'hex').toString('utf8'),
};

export const sent = [];
export class BrowserWindow {
  static getAllWindows() {
    return [{ isDestroyed: () => false, webContents: { send: (channel, payload) => void sent.push([channel, payload]) } }];
  }
}
export const Menu = { setApplicationMenu: noop, buildFromTemplate: () => ({}) };
export const nativeImage = { createEmpty: () => ({ addRepresentation: noop }) };
export class Tray {
  on() {}
  setImage() {}
  setToolTip() {}
  popUpContextMenu() {}
  displayBalloon() {}
}
/** Sessions by partition, as Electron keeps one per name; each records what was set on it. */
const partitions = new Map();
function fakeSession(name) {
  const listeners = new Map();
  return {
    partition: name,
    permissionRequest: null,
    permissionCheck: null,
    devicePermission: null,
    dictionaryUrl: null,
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) cortex-desktop/0.0.0-test Chrome/140.0.0.0 Electron/43.0.0 Safari/537.36',
    cleared: [],
    setPermissionRequestHandler(handler) { this.permissionRequest = handler; },
    setPermissionCheckHandler(handler) { this.permissionCheck = handler; },
    setDevicePermissionHandler(handler) { this.devicePermission = handler; },
    setSpellCheckerDictionaryDownloadURL(url) { this.dictionaryUrl = url; },
    getUserAgent() { return this.userAgent; },
    setUserAgent(agent) { this.userAgent = agent; },
    on(event, listener) { listeners.set(event, [...(listeners.get(event) ?? []), listener]); },
    emit(event, ...args) { for (const listener of listeners.get(event) ?? []) listener(...args); },
    async clearStorageData() { this.cleared.push('storage'); },
    async clearCache() { this.cleared.push('cache'); },
    async clearAuthCache() { this.cleared.push('auth'); },
    /** The main process's own requests (electron/services/netFetch.ts), kept for a test to read: [url, init, the session]. */
    fetch(url, init) {
      netCalls.push([url, init, name]);
      return globalThis.fetch(url, init);
    },
  };
}
export const session = {
  fromPartition(name) {
    if (!partitions.has(name)) partitions.set(name, fakeSession(name));
    return partitions.get(name);
  },
};

/** What the panel's pages hold, by address, for a test to set: `{ title, text }`, or `{ fail: true }` to have reading throw. */
export const panelPages = new Map();
/**
 * A download as the session hands it to `will-download`: its address (and redirects), the name the server gave, where
 * it was told to be saved, and `finish(result)` for a test to end it as Chromium would ('completed', 'interrupted').
 */
export function fakeDownload(url, filename, chain = [url]) {
  const done = [];
  return {
    savePath: null,
    getURL: () => chain[chain.length - 1],
    getURLChain: () => chain,
    getFilename: () => filename,
    setSavePath(file) { this.savePath = file; },
    once(event, listener) { if (event === 'done') done.push(listener); },
    finish(result) {
      if (result === 'completed' && this.savePath) fs.writeFileSync(this.savePath, 'indirildi');
      for (const listener of done.splice(0)) listener({}, result);
    },
  };
}
/** Downloads the panel asked for (`webContents.downloadURL`), newest last. */
export const panelDownloads = [];
/** The browser views made, newest last. */
export const madeViews = [];
/** A page in a view of its own (electron/services/browserPanel.ts): loads at once from `panelPages`, and records what was done. */
export class WebContentsView {
  constructor({ webPreferences = {} } = {}) {
    const listeners = new Map();
    const history = [];
    let at = -1;
    const view = this;
    this.webPreferences = webPreferences;
    this.bounds = null;
    this.visible = true;
    this.background = null;
    this.webContents = {
      session: session.fromPartition(webPreferences.partition ?? ''),
      openHandler: null,
      destroyed: false,
      reloads: 0,
      on(event, listener) { listeners.set(event, [...(listeners.get(event) ?? []), listener]); },
      emit(event, ...args) {
        const fired = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
        for (const listener of listeners.get(event) ?? []) listener(fired, ...args);
        return fired;
      },
      setWindowOpenHandler(handler) { this.openHandler = handler; },
      getURL() { return at >= 0 ? history[at] : ''; },
      getTitle() { return panelPages.get(this.getURL())?.title ?? this.getURL(); },
      isLoading: () => false,
      async loadURL(url) {
        history.splice(at + 1);
        history.push(url);
        at = history.length - 1;
        this.emit('did-start-loading');
        this.emit('did-navigate', url);
        this.emit('did-stop-loading');
      },
      navigationHistory: {
        canGoBack: () => at > 0,
        canGoForward: () => at < history.length - 1,
        goBack() { at -= 1; view.webContents.emit('did-navigate', history[at]); },
        goForward() { at += 1; view.webContents.emit('did-navigate', history[at]); },
        clear() { history.splice(0, history.length - 1); at = history.length - 1; },
      },
      reload() { this.reloads += 1; },
      stop() {},
      close() { this.destroyed = true; },
      isDestroyed() { return this.destroyed; },
      downloadURL(url) {
        const item = fakeDownload(url, decodeURIComponent(new URL(url).pathname.split('/').pop() || 'dosya'));
        panelDownloads.push(item);
        this.session.emit('will-download', { preventDefault() { item.prevented = true; } }, item);
      },
      async executeJavaScriptInIsolatedWorld(world, scripts) {
        this.lastRead = { world, scripts };
        const page = panelPages.get(this.getURL());
        if (!page || page.fail) throw new Error('script failed');
        // Pyn's script (electron/services/pageScript.ts) is one function called with its operation: a page with an
        // `agent` answers the operation as the script would on it.
        const code = scripts[0]?.code ?? '';
        const at = code.lastIndexOf('\n})(');
        if (page.agent && at >= 0) return page.agent(JSON.parse(code.slice(at + 4, -1)), world);
        return page.text;
      },
      getZoomFactor: () => 1,
      /** The input given through the DevTools protocol (services/browserAgent.ts), in order. */
      inputs: [],
      debugger: {
        attached: false,
        isAttached() { return this.attached; },
        attach() { this.attached = true; },
        async sendCommand(method, params) { view.webContents.inputs.push([method, params]); return {}; },
      },
    };
    madeViews.push(this);
  }
  setBounds(bounds) { this.bounds = bounds; }
  setVisible(visible) { this.visible = visible; }
  setBackgroundColor(colour) { this.background = colour; }
}
/** Chromium's fetch, as Node's here: the tests' fake servers are on this machine. */
export const netCalls = [];
/** In the real app it goes through the window's session, which cancels it (electron/main.ts, holdSession). */
export const net = { fetch: async () => Promise.reject(new Error('net::ERR_BLOCKED_BY_CLIENT')) };
export const contextBridge = { exposeInMainWorld: noop };
export const powerSaveBlocker = { start: () => 1, stop: noop };
export const ipcRenderer = { invoke: async () => undefined, on: noop, removeListener: noop };
// One 1920x1080 screen, its taskbar at the foot.
export const nativeTheme = { themeSource: 'system' };
export const screen = { getAllDisplays: () => [{ workArea: { x: 0, y: 0, width: 1920, height: 1040 } }] };
export default { app, ipcMain, dialog, shell, safeStorage, BrowserWindow, Menu, nativeImage, Tray, session, net, contextBridge, ipcRenderer, powerSaveBlocker, screen, nativeTheme, WebContentsView };
