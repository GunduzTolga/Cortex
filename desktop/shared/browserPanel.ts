/**
 * The browser beside Pyn's chat (electron/services/browserPanel.ts): what the window is told of it and the rules it is
 * held to, kept here with no Electron in them so a test reads them as they are.
 *
 * The panel is a web page of anybody's, drawn by Cortex in a session of its own (`persist:pyn-tarayici`): the window's
 * own session still reaches nothing (electron/main.ts, holdSession), and the page reaches neither the window nor its
 * bridge. Design: docs/superpowers/specs/2026-12-18-tarayici-kullanimi-design.md.
 */

/** The session the panel's pages live in: their cookies and sign-ins, apart from the window's and from any browser's. */
export const PANEL_PARTITION = 'persist:pyn-tarayici';

/** Where a word typed in the address bar that is not an address is looked up. */
export const PANEL_SEARCH = 'https://duckduckgo.com/?q=';

/** The longest address the panel takes from the address bar. */
export const ADDRESS_MAX = 2000;

/** What the window shows of the panel: the page's address and title, and what its buttons can do now. */
export interface PanelState {
  /** Whether the panel has been made (it is made the first time it is opened and kept for the app's life). */
  made: boolean;
  url: string;
  title: string;
  loading: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  /** The last page that would not load, with Chromium's description; null once another loads. */
  failed: { url: string; description: string } | null;
  /** The last download: saved in Downloads/Pyn, or refused (a program, or a script); null once another page loads. */
  download: PanelDownload | null;
  /** Pyn driving the browser (electron/services/browserAgent.ts, shared/browserAgent.ts). */
  agent: PanelAgent;
}

export interface PanelDownload {
  name: string;
  /** `saving` while it comes; `refused` for a program or a script, which is never saved; `failed` when it broke off. */
  state: 'saving' | 'saved' | 'refused' | 'failed';
  url: string;
}

export interface PanelAgent {
  /** Pyn is working in the browser now: the pane says so, with a Stop. */
  driving: boolean;
  /** The person took the browser over (clicked or typed in it): Pyn waits until they say go on. */
  paused: boolean;
  /** What Pyn is doing now, said by the pane in the person's language ("Tıklıyor: Satın al"); null between steps. */
  step: AgentStepShown | null;
  /** The chat it works for. */
  chatId: string | null;
}

/** A step as the pane says it: its kind, and what it is about (an element's words, an address, a file's name). */
export interface AgentStepShown {
  kind: 'open' | 'read' | 'click' | 'type' | 'select' | 'press' | 'scroll' | 'back' | 'wait' | 'look' | 'download' | 'save' | 'ask';
  target: string;
}

export const IDLE_AGENT: PanelAgent = { driving: false, paused: false, step: null, chatId: null };

export const EMPTY_PANEL: PanelState = {
  made: false,
  url: '',
  title: '',
  loading: false,
  canGoBack: false,
  canGoForward: false,
  failed: null,
  download: null,
  agent: IDLE_AGENT,
};

/** Where the page is drawn, in the window's CSS pixels; null hides it (another view in front, a dialog over it). */
export interface PanelBounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** A page taken from the panel to go with the next message: its name, for the chip. Its text stays in the main process. */
export interface PanelPage {
  id: string;
  title: string;
  url: string;
  /** Characters of text taken. */
  chars: number;
  /** The page was longer than a message takes: only its beginning goes. */
  truncated: boolean;
}

export interface BrowserPanelApi {
  /** Make the panel if it is not there, and open `address` in it (the start page when none is given). */
  open(address?: string): Promise<PanelState>;
  /** Where to draw it; null hides it. */
  place(bounds: PanelBounds | null): Promise<void>;
  /** Closed by the person: hidden until opened again. */
  close(): Promise<void>;
  /** An address or words typed in the address bar. Refused when it is not a web address. */
  go(input: string): Promise<PanelState>;
  back(): Promise<void>;
  forward(): Promise<void>;
  reload(): Promise<void>;
  stop(): Promise<void>;
  /** The page open now, in the system's browser. */
  outside(): Promise<void>;
  /** A download the panel refused, in the system's browser. */
  downloadOutside(): Promise<void>;
  /** The folder downloads and Pyn's files are saved in (Downloads/Pyn), shown in the system's file manager. */
  showDownloads(): Promise<void>;
  /** Stop Pyn in the browser: what it does now is not finished, and its chat's answer is stopped. */
  agentStop(): Promise<void>;
  /** The person, having taken the browser over, lets Pyn go on. */
  agentResume(): Promise<void>;
  /** The page's text read for the next message; its name comes back for the chip. */
  takePage(): Promise<PanelPage>;
  /** A page taken and not sent: let go. */
  dropPage(id: string): Promise<void>;
  /** Every cookie, sign-in and cached file of the panel's pages deleted. */
  forget(): Promise<void>;
  state(): Promise<PanelState>;
}

/** Whether a page may be shown in the panel: a web address and nothing else (no `file:`, `javascript:`, `chrome:`, `data:`). */
export function isWebAddress(url: string): boolean {
  try {
    const parsed = new URL(url);
    return (parsed.protocol === 'https:' || parsed.protocol === 'http:') && Boolean(parsed.hostname);
  } catch {
    return false;
  }
}

/** A host typed without a scheme: a name with a dot and a letter-ending top level ("ornek.com"), `localhost`, or an IPv4 address, with an optional port and path. */
const BARE_HOST = /^(?:localhost|(?:\d{1,3}\.){3}\d{1,3}|(?:[\p{L}\p{N}](?:[\p{L}\p{N}-]*[\p{L}\p{N}])?\.)+\p{L}{2,})(?::\d{1,5})?(?:[/?#]\S*)?$/u;

/**
 * What the address bar opens for what was typed: a web address as it is, a host without a scheme over https, and
 * anything else as a search. Null for an address of another scheme (`file:`, `javascript:`…), which the panel does not
 * open, and for nothing typed.
 */
export function panelAddress(input: string): string | null {
  const typed = input.trim().slice(0, ADDRESS_MAX);
  if (!typed) return null;
  if (/^[a-z][a-z0-9+.-]*:/i.test(typed) && !/^(?:localhost|[^\s/:]+\.[^\s/:]+):\d/i.test(typed)) {
    return isWebAddress(typed) ? new URL(typed).toString() : null;
  }
  if (!/\s/.test(typed) && BARE_HOST.test(typed)) {
    const host = typed.split(/[/:?#]/)[0];
    const local = host === 'localhost' || /^(?:\d{1,3}\.){3}\d{1,3}$/.test(host);
    const url = `${local ? 'http' : 'https'}://${typed}`;
    return isWebAddress(url) ? new URL(url).toString() : null;
  }
  return PANEL_SEARCH + encodeURIComponent(typed);
}

/**
 * The browser's name as the panel's pages are told it: Chromium's own, without the words that name this app and
 * Electron. Some sites turn an app's embedded page away by those words alone; what remains is what Chrome of the same
 * version says.
 */
export function panelUserAgent(agent: string): string {
  return agent
    .replace(/\s(?:Electron|cortex-desktop|Cortex)\/\S+/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

/** A word held for display: on one line, and no longer than `max` characters. */
export function oneLine(text: string, max: number): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, max);
}
