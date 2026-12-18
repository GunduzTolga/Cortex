import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { app, type BrowserWindow, session, shell, WebContentsView } from 'electron';
import { runnableFile, safeFileName } from '../../shared/browserAgent';
import type { LinkPage } from '../../shared/browserLink';
import { EMPTY_PANEL, isWebAddress, oneLine, PANEL_PARTITION, panelAddress, panelUserAgent, type PanelAgent, type PanelBounds, type PanelDownload, type PanelPage, type PanelState } from '../../shared/browserPanel';
import { PAGE_TEXT_MAX } from './browserPage';

/**
 * The browser beside Pyn's chat: a page drawn inside Cortex's window, as Antigravity and Claude's desktop app draw
 * theirs, so the person can show Pyn what is on it. Design: docs/superpowers/specs/2026-12-18-tarayici-kullanimi-design.md.
 *
 * It is a `WebContentsView` laid over the window's page where the window keeps a place for it (src/chat/BrowserPane.tsx
 * says where, `placePanel`). Its pages are anybody's, so it stands apart from everything else Cortex has:
 *
 * - its own session (`persist:pyn-tarayici`): the window's session still cancels every request (main.ts, holdSession),
 *   and the panel's cookies and sign-ins are not the window's nor any browser's;
 * - sandboxed, isolated, with no preload: a page cannot reach `window.cortex` or Node;
 * - web addresses only: a page, a link or a redirect to `file:`, `javascript:`, `chrome:` is not followed; a link
 *   that asks for a new window opens here;
 * - no permission is given (camera, microphone, location, notifications, the clipboard API);
 * - a download is saved in the person's Downloads/Pyn folder and never opened; a program or a script (.exe, .ps1 …)
 *   is not saved at all, and offered to the system's browser instead.
 *
 * Its text reaches a chat only when the person adds the page (`takePage`): read here, in a JavaScript world of its own,
 * where the page's scripts cannot change what is read, and held here; the window sees its title and address only.
 * It then goes to the tool as Cortex Browser's pages do (services/browserPage.ts): in a block that says it is not to
 * be followed, and the chat asks before each step from then on.
 */

let view: WebContentsView | null = null;
let host: BrowserWindow | null = null;
let state: PanelState = { ...EMPTY_PANEL };
let configured: Electron.Session | null = null;
/** Set while the panel's page is being made: main.ts's rules for the app's own pages are not laid on it. */
let making = false;
const listeners = new Set<(state: PanelState) => void>();

/** Pages taken and not yet sent, by id: the newest few. */
const held = new Map<string, LinkPage>();
const HELD_MAX = 4;
const TITLE_MAX = 300;

/** Read in a world of its own: the page's scripts share its DOM and not its globals, so they cannot change this. */
const READ_PAGE = `(() => { const body = document.body; return body ? String(body.innerText || '') : ''; })()`;
/** The isolated world the page is read in: any number but the page's own (0) and Electron's (999 is the preload's). */
const READING_WORLD = 1001;

export function onPanelState(listener: (state: PanelState) => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function panelState(): PanelState {
  return state;
}

function tell(patch: Partial<PanelState>): void {
  state = { ...state, ...patch };
  for (const listener of [...listeners]) listener(state);
}

/** Whether these are the panel's pages, which the app's own rules (main.ts, holdContents) leave to this file. */
export function isPanelContents(contents: Electron.WebContents): boolean {
  return making || (configured !== null && contents.session === configured);
}

/** The panel's session, held to its rules the first time it is asked for. */
function panelSession(): Electron.Session {
  const own = session.fromPartition(PANEL_PARTITION);
  if (configured === own) return own;
  own.setPermissionRequestHandler((_contents, _permission, answer) => answer(false));
  own.setPermissionCheckHandler(() => false);
  own.setDevicePermissionHandler(() => false);
  // Chromium's spelling dictionaries would be fetched from Google's servers: pointed nowhere, as the window's are (main.ts).
  own.setSpellCheckerDictionaryDownloadURL('http://127.0.0.1:9/');
  own.setUserAgent(panelUserAgent(own.getUserAgent()));
  own.on('will-download', (event, item) => saveDownload(event, item));
  configured = own;
  return own;
}

function historyOf(contents: Electron.WebContents): { canGoBack: boolean; canGoForward: boolean } {
  return { canGoBack: contents.navigationHistory.canGoBack(), canGoForward: contents.navigationHistory.canGoForward() };
}

/** What the page says of itself now: its address and title as the browser has them, never as the page reports them. */
function readState(contents: Electron.WebContents): Partial<PanelState> {
  const url = contents.getURL();
  return { url: url === 'about:blank' ? '' : url, title: oneLine(contents.getTitle(), TITLE_MAX), loading: contents.isLoading(), ...historyOf(contents) };
}

function makeView(): WebContentsView {
  const own = panelSession();
  making = true;
  let made: WebContentsView;
  try {
    made = new WebContentsView({
      webPreferences: {
        partition: PANEL_PARTITION,
        sandbox: true,
        contextIsolation: true,
        nodeIntegration: false,
        nodeIntegrationInWorker: false,
        nodeIntegrationInSubFrames: false,
        webviewTag: false,
        webSecurity: true,
        allowRunningInsecureContent: false,
        navigateOnDragDrop: false,
        safeDialogs: true,
        // Pyn may work in it while it is hidden (the chat not in front): its pages are not slowed then.
        backgroundThrottling: false,
      },
    });
  } finally {
    making = false;
  }
  const contents = made.webContents;
  if (contents.session !== own) throw new Error('The browser page was not made in its own session.');
  made.setBackgroundColor('#ffffff');
  made.setVisible(false);
  // A size before the window first places it: a page laid out in nothing has nothing at any point to click.
  made.setBounds({ x: 0, y: 0, width: 1280, height: 860 });

  // A link that asks for a new window opens here; anything that is not a web address is not opened at all.
  contents.setWindowOpenHandler(({ url }) => {
    if (isWebAddress(url)) void contents.loadURL(url).catch(() => undefined);
    return { action: 'deny' };
  });
  const webOnly = (event: Electron.Event, url: string) => {
    if (!isWebAddress(url)) event.preventDefault();
  };
  contents.on('will-navigate', webOnly);
  contents.on('will-redirect', webOnly);
  contents.on('will-attach-webview', (event) => event.preventDefault());

  const refresh = () => tell(readState(contents));
  contents.on('did-start-loading', () => tell({ loading: true }));
  contents.on('did-stop-loading', refresh);
  contents.on('did-navigate', () => tell({ ...readState(contents), failed: null, download: null }));
  contents.on('did-navigate-in-page', refresh);
  contents.on('page-title-updated', refresh);
  contents.on('did-fail-load', (_event, code, description, url, mainFrame) => {
    // -3 is a load given up for another (a click before the page finished): nothing went wrong.
    if (!mainFrame || code === -3) return;
    tell({ ...readState(contents), failed: { url: oneLine(url, 2000), description: oneLine(description, 200) } });
  });
  contents.on('render-process-gone', (_event, details) => {
    if (details.reason === 'clean-exit') return;
    tell({ loading: false, failed: { url: state.url, description: details.reason } });
  });
  return made;
}

/** The window the panel is drawn in: called as each window is made (main.ts). A panel made for an earlier window moves to this one. */
export function panelHost(win: BrowserWindow): void {
  host = win;
  if (view) win.contentView.addChildView(view);
  win.on('closed', () => {
    if (host !== win) return;
    host = null;
    if (view && !view.webContents.isDestroyed()) view.webContents.close();
    view = null;
    held.clear();
    tell({ ...EMPTY_PANEL, agent: state.agent });
  });
}

function contentsOf(): Electron.WebContents {
  if (!view || view.webContents.isDestroyed()) throw new Error('The browser is not open.');
  return view.webContents;
}

/**
 * Whether the browser is beside the chat: opened, and not closed since. A dialog hiding the page a moment does not
 * close it. A model of the person's own computer is given Pyn's browser tools only then (services/localChat.ts): their
 * words take room it has little of.
 */
let beside = false;

export function browserBeside(): boolean {
  return beside && view !== null;
}

/** The pane closed by the person: the page hidden, kept for when it is opened again. */
export function closePanel(): void {
  beside = false;
  placePanel(null);
}

/** The panel made if it is not there; `address`, when given, opened in it. Nothing is loaded otherwise: the window shows its own start. */
export function openPanel(address?: unknown): PanelState {
  if (!host || host.isDestroyed()) throw new Error('The browser is not open.');
  beside = true;
  if (!view) {
    view = makeView();
    host.contentView.addChildView(view);
    tell({ ...EMPTY_PANEL, made: true, agent: state.agent });
  }
  if (address !== undefined && address !== null && address !== '') return goPanel(address);
  return state;
}

/** Where the panel's downloads and Pyn's files go: the person's Downloads, in a folder of Pyn's. */
export function downloadsFolder(): string {
  return path.join(app.getPath('downloads'), 'Pyn');
}

/** A path in the folder no file has yet: "rapor.pdf", then "rapor (2).pdf". */
export function freePath(folder: string, name: string): string {
  fs.mkdirSync(folder, { recursive: true });
  const dot = name.lastIndexOf('.');
  const [stem, ext] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ''];
  for (let n = 1; n < 1000; n += 1) {
    const candidate = path.join(folder, n === 1 ? name : `${stem} (${n})${ext}`);
    if (!fs.existsSync(candidate)) return candidate;
  }
  return path.join(folder, `${stem} ${randomUUID().slice(0, 8)}${ext}`);
}

/** Downloads Pyn asked for, by address: the name it gave, and who waits for the end. */
const asked = new Map<string, { name: string | null; done: (result: DownloadEnd) => void }>();
export interface DownloadEnd {
  state: PanelDownload['state'];
  name: string;
  path: string;
}
/** A download's end as its listeners are told: `asked` when Pyn asked for it (downloadInPanel) and is told by its answer. */
export type DownloadEnded = DownloadEnd & { url: string; asked: boolean };
const ended = new Set<(end: DownloadEnded) => void>();

/** Told of every download that ends, whoever started it (Pyn says the ones a click started). */
export function onDownloadEnd(listener: (end: DownloadEnded) => void): () => void {
  ended.add(listener);
  return () => ended.delete(listener);
}

function endDownload(url: string, end: DownloadEnd): void {
  tell({ download: { name: end.name, state: end.state, url } });
  const waiting = asked.get(url);
  asked.delete(url);
  waiting?.done(end);
  for (const listener of [...ended]) listener({ ...end, url, asked: Boolean(waiting) });
}

function saveDownload(event: Electron.Event, item: Electron.DownloadItem): void {
  // Known by the address it was asked for: the first of its redirects.
  const chain = typeof item.getURLChain === 'function' ? item.getURLChain() : [];
  const url = chain.find((one) => asked.has(one)) ?? chain[0] ?? item.getURL();
  const wanted = asked.get(url)?.name ?? null;
  const name = safeFileName(wanted || item.getFilename() || 'dosya');
  if (runnableFile(name) || runnableFile(item.getFilename())) {
    event.preventDefault();
    endDownload(url, { state: 'refused', name, path: '' });
    return;
  }
  const target = freePath(downloadsFolder(), name);
  item.setSavePath(target);
  tell({ download: { name: path.basename(target), state: 'saving', url } });
  item.once('done', (_done, result) => {
    if (result === 'completed') lastSaved = target;
    endDownload(url, { state: result === 'completed' ? 'saved' : 'failed', name: path.basename(target), path: result === 'completed' ? target : '' });
  });
}

/** A file downloaded with the panel's sign-ins, as a click on its link would; its end said when it comes. */
export function downloadInPanel(url: string, name: string | null): Promise<DownloadEnd> {
  const contents = contentsOf();
  if (!isWebAddress(url)) throw new Error('That is not a web address.');
  return new Promise<DownloadEnd>((done) => {
    asked.get(url)?.done({ state: 'failed', name: '', path: '' });
    asked.set(url, { name, done });
    contents.downloadURL(url);
  });
}

/** The last file saved in Downloads/Pyn, by a download or by Pyn (services/browserAgent.ts): the one the folder is shown at. */
let lastSaved: string | null = null;
export function savedFile(file: string): void {
  lastSaved = file;
  // A table, a report or the page as a PDF that Pyn saved: the pane says so, with its folder a click away.
  tell({ download: { name: path.basename(file), state: 'saved', url: '' } });
}

/** The folder of downloads, shown in the system's file manager at the last file saved: shown, never opened by its program. */
export function showDownloads(): void {
  const folder = downloadsFolder();
  fs.mkdirSync(folder, { recursive: true });
  shell.showItemInFolder(lastSaved && path.dirname(lastSaved) === folder && fs.existsSync(lastSaved) ? lastSaved : folder);
}

/** The panel's page, for Pyn (services/browserAgent.ts); null while there is none. */
export function panelContents(): Electron.WebContents | null {
  return view && !view.webContents.isDestroyed() ? view.webContents : null;
}

/** What the pane says of Pyn driving (services/browserAgent.ts). */
export function tellAgent(patch: Partial<PanelAgent>): void {
  tell({ agent: { ...state.agent, ...patch } });
}

/** Where the page is drawn, in the window's CSS pixels; null, or anything that is not a rectangle, hides it. */
export function placePanel(bounds: unknown): void {
  if (!view || !host || host.isDestroyed()) return;
  const box = bounds as Partial<PanelBounds> | null;
  const numbers = box && [box.x, box.y, box.width, box.height].every((one) => typeof one === 'number' && Number.isFinite(one) && one >= 0);
  if (!box || !numbers || !box.width || !box.height || !state.url) {
    view.setVisible(false);
    return;
  }
  // The window's page may be zoomed: its CSS pixels are then not the window's.
  const zoom = host.webContents.getZoomFactor() || 1;
  const [x, y, width, height] = [box.x, box.y, box.width, box.height].map((one) => Math.round((one as number) * zoom));
  view.setBounds({ x, y, width, height });
  view.setVisible(true);
}

/** An address or words typed in the address bar (shared/browserPanel.ts, panelAddress). */
export function goPanel(input: unknown): PanelState {
  const contents = contentsOf();
  const address = typeof input === 'string' ? panelAddress(input) : null;
  if (!address) throw new Error('That is not a web address.');
  tell({ url: address, loading: true, failed: null, download: null });
  // Not waited on: the answer is the page's state from here on, told as it loads.
  void contents.loadURL(address).catch(() => undefined);
  return state;
}

export function panelBack(): void {
  const contents = contentsOf();
  if (contents.navigationHistory.canGoBack()) contents.navigationHistory.goBack();
}

export function panelForward(): void {
  const contents = contentsOf();
  if (contents.navigationHistory.canGoForward()) contents.navigationHistory.goForward();
}

export function panelReload(): void {
  const contents = contentsOf();
  if (state.url) contents.reload();
}

export function panelStop(): void {
  contentsOf().stop();
}

/** The page open now, in the system's browser. */
export function panelOutside(): void {
  const url = view && !view.webContents.isDestroyed() ? view.webContents.getURL() : '';
  if (isWebAddress(url)) void shell.openExternal(url);
}

/** A download the panel refused (a program or a script), in the system's browser, where the person decides. */
export function panelDownloadOutside(): void {
  if (state.download?.state === 'refused' && isWebAddress(state.download.url)) void shell.openExternal(state.download.url);
  tell({ download: null });
}

/** The page's text, read for the next message; held here, and its name handed to the window for the chip. */
export async function takePanelPage(): Promise<PanelPage> {
  const contents = contentsOf();
  const url = contents.getURL();
  if (!isWebAddress(url)) throw new Error('No page is open in the browser.');
  let text: unknown;
  try {
    const read: unknown = await contents.executeJavaScriptInIsolatedWorld(READING_WORLD, [{ code: READ_PAGE }]);
    // One script's result, given as it is or as the only one of a list, as Electron's versions have differed.
    text = Array.isArray(read) ? read[read.length - 1] : read;
  } catch {
    throw new Error('The page could not be read.');
  }
  if (typeof text !== 'string') throw new Error('The page could not be read.');
  const whole = text.replace(/\r\n?/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
  const chars = [...whole];
  const truncated = chars.length > PAGE_TEXT_MAX;
  const page: LinkPage = { title: oneLine(contents.getTitle(), TITLE_MAX) || url, url, text: truncated ? chars.slice(0, PAGE_TEXT_MAX).join('') : whole, truncated };
  const id = randomUUID();
  held.set(id, page);
  // The oldest let go: a page added and never sent is not kept for the app's life.
  while (held.size > HELD_MAX) held.delete(held.keys().next().value as string);
  return { id, title: page.title, url: page.url, chars: Math.min(chars.length, PAGE_TEXT_MAX), truncated };
}

/** A page taken for a message (electron/ipc.ts, `chat:send`), let go there once the message is sent (`dropPanelPage`). */
export function heldPanelPage(id: unknown): LinkPage {
  const page = typeof id === 'string' ? held.get(id) : undefined;
  if (!page) throw new Error('That page was not kept; add it again.');
  return page;
}

export function dropPanelPage(id: unknown): void {
  if (typeof id === 'string') held.delete(id);
}

/** Every cookie, sign-in, stored page and cached file of the panel deleted; the page open is left for a blank one. */
export async function forgetPanel(): Promise<void> {
  const own = panelSession();
  held.clear();
  // The page left first, so nothing of it writes again once its storage is cleared; the history cleared after the
  // blank page is in, or the page left would still be a step back.
  if (view && !view.webContents.isDestroyed()) {
    view.setVisible(false);
    await view.webContents.loadURL('about:blank').catch(() => undefined);
    view.webContents.navigationHistory.clear();
  }
  await own.clearStorageData();
  await own.clearCache();
  await own.clearAuthCache();
  tell({ ...EMPTY_PANEL, made: view !== null, agent: state.agent });
}
