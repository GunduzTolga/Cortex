import { randomUUID } from 'node:crypto';
import { type BrowserWindow, session, shell, WebContentsView } from 'electron';
import type { LinkPage } from '../../shared/browserLink';
import { EMPTY_PANEL, isWebAddress, oneLine, PANEL_PARTITION, panelAddress, panelUserAgent, type PanelBounds, type PanelPage, type PanelState } from '../../shared/browserPanel';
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
 * - no permission is given (camera, microphone, location, notifications, the clipboard API) and nothing is downloaded:
 *   a download is refused and offered to the system's browser.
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
  own.on('will-download', (event, item) => {
    event.preventDefault();
    const url = item.getURL();
    tell({ download: isWebAddress(url) ? url : null });
  });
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
      },
    });
  } finally {
    making = false;
  }
  const contents = made.webContents;
  if (contents.session !== own) throw new Error('The browser page was not made in its own session.');
  made.setBackgroundColor('#ffffff');
  made.setVisible(false);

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
    tell({ ...EMPTY_PANEL });
  });
}

function contentsOf(): Electron.WebContents {
  if (!view || view.webContents.isDestroyed()) throw new Error('The browser is not open.');
  return view.webContents;
}

/** The panel made if it is not there; `address`, when given, opened in it. Nothing is loaded otherwise: the window shows its own start. */
export function openPanel(address?: unknown): PanelState {
  if (!host || host.isDestroyed()) throw new Error('The browser is not open.');
  if (!view) {
    view = makeView();
    host.contentView.addChildView(view);
    tell({ ...EMPTY_PANEL, made: true });
  }
  if (address !== undefined && address !== null && address !== '') return goPanel(address);
  return state;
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

/** A download the panel refused, in the system's browser, where it can be saved. */
export function panelDownloadOutside(): void {
  if (state.download && isWebAddress(state.download)) void shell.openExternal(state.download);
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
  tell({ ...EMPTY_PANEL, made: view !== null });
}
