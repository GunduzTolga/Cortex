import fs from 'node:fs';
import path from 'node:path';
import { app } from 'electron';
import type { ThemeChoice } from '../../shared/api';
import type { CliId } from '../../shared/chat';
import { type DailyPrefs, dailyPrefsOf, NO_DAILY } from '../../shared/dailyWork';
import { HERMES_PROFILE, hermesAddress } from '../../shared/hermes';
import type { AppLanguage } from '../../shared/language';
import { SETUP_PARTS, type SetupPart } from '../../shared/setup';
import { renameRetrying } from './fileWrite';

/**
 * The app's own settings file: which vault is open, which language the
 * window speaks, and how the notes tree shows the vault. In the app's data folder (`%APPDATA%\Cortex` on Windows),
 * never in the vault: the vault stays the person's Markdown and nothing else.
 *
 * Krewgent kept the same two facts in its state file (`cortexVault`, the
 * language in its settings); this is that file cut down to what this app
 * has, with its rules kept, each of which cost Krewgent a library:
 *
 * - Only a missing file is a first run. One the disk would not hand over -
 *   busy, locked, its permissions taken away - is not damaged, and nothing is
 *   written over it in this run (`keepOff`).
 * - One that was read and would not parse is copied beside itself
 *   (`.corrupt-<time>`) before an empty one is saved, so the way back is kept.
 * - Every write goes through a temporary renamed into place, so a crash
 *   mid-write leaves the old file whole.
 *
 * The vault's path is written only by the main process, when the person has
 * chosen a folder through the system's dialog (`setVault`); the window can
 * patch the rest and nothing else (electron/ipc.ts).
 */

export interface Settings {
  /** Light, dark, or as the system is (shared/api.ts); the system's by default. Applied through nativeTheme (services/theme.ts). */
  theme: ThemeChoice;
  /** The vault by its real path, or null before one is chosen. */
  vault: string | null;
  /** Null until somebody picks; read through `appLanguage` (shared/language.ts). */
  language: AppLanguage | null;
  /** The notes tree lists every kind of file; off by default (shared/api.ts). */
  allFiles: boolean;
  /** Names are shown with the emoji they start with; off by default. */
  nameIcons: boolean;
  /** How Pyn and the office address the person ("Tolga", "Tolga Bey"); null until they say. */
  userName: string | null;
  /** The first-run screen has been gone through; until then it is what the app opens on. */
  onboarded: boolean;
  /** The window closed, Cortex stays in the notification area, and starts there with Windows; on by default. */
  background: boolean;
  /** The person let voice typing use the microphone, asked before it is set up (src/ui/MicConsent.tsx). */
  voiceConsent: boolean;
  /** The person let the microphone listen all the time for the wake phrase, while Cortex runs (services/microphone.ts). */
  wakeConsent: boolean;
  /** What the person chose to have set up and is not yet (services/setupPlan.ts): gone on with at the next start. */
  setupPlan: SetupPart[];
  /** A Hermes Agent's API server on another machine (`https://host:8642`), for the chat; null until given. Its key is in keys.ts. */
  hermesUrl: string | null;
  /** The Hermes profile served under `/p/<profile>/` on that address; null for the server's own. */
  hermesProfile: string | null;
  /** While the sample vault is open (services/sampleVault.ts), the person's own, to go back to; else null. */
  sampleFrom: string | null;
  /** The vault kept in step with its git remote (services/vaultSync.ts, Settings › Eşitleme); off by default. */
  vaultSync: boolean;
  /** Pyn's daily work without a server (services/dailyWork.ts, Settings › Günlük işler); all of it off by default. */
  daily: DailyPrefs;
  /**
   * The AI tools offered in the chat: those the person signed in to, installed or gave a key to from Cortex
   * (chooseChatTool). Null: every one installed, as before the list was kept (an install from before it, or a first run
   * through which none was set up).
   */
  chatTools: CliId[] | null;
  /**
   * The person signed in to Claude Code from here with their account: its chats go by that sign-in, and not by an
   * ANTHROPIC_API_KEY left in the computer's environment, which Claude Code would use before it (clis.ts,
   * claudeAccountEnv). A key given to Cortex ends it.
   */
  claudeAccount: boolean;
  /**
   * A newer Cortex is asked for and downloaded unasked (services/updater.ts, Settings › Hakkında); on by default. Off,
   * nothing is asked of GitHub at all: the person fetches a new installer themselves.
   */
  autoUpdate: boolean;
  /**
   * Cortex Browser's link (services/browserLink.ts). Null: never touched - nothing listens, and Cortex started for
   * the browser (`--tarayici`) opens it and keeps it `on`. `on`: open, by that or by the person in the settings.
   * `off`: closed by the person in the settings, and only they open it again: the browser cannot.
   */
  browserLink: 'on' | 'off' | null;
  /**
   * The SHA-256 of the token given to Cortex Browser when the person let it connect, in hex; null while no leave is
   * given. Never the token itself: that one the browser keeps.
   */
  browserLinkToken: string | null;
}

/** The tools the person chooses among; a model server, Hermes and the tests' stand-ins are offered as before. */
export const CHAT_TOOLS: readonly CliId[] = ['claude', 'codex', 'opencode', 'gemini', 'qwen'];

/** The longest name kept: a way of addressing somebody, not a paragraph. */
export const NAME_LIMIT = 40;

/** A name as it is kept: its spaces tidied, cut to the limit; nothing for an empty one. */
export function tidyName(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const name = value.replace(/\s+/g, ' ').trim().slice(0, NAME_LIMIT).trim();
  return name || null;
}

const EMPTY: Settings = { theme: 'system', vault: null, language: null, allFiles: false, nameIcons: false, userName: null, onboarded: false, background: true, voiceConsent: false, wakeConsent: false, setupPlan: [], hermesUrl: null, hermesProfile: null, vaultSync: false, daily: NO_DAILY, sampleFrom: null, chatTools: null, claudeAccount: false, autoUpdate: true, browserLink: null, browserLinkToken: null };

let cache: Settings | null = null;
let keepOff = false;
let unreadable: 'copied' | 'left' | null = null;
/** The folder the settings could not be written into, while the last write failed; null once one went through. */
let unsaved: string | null = null;
let unsavedHeard: (folder: string) => void = () => undefined;

export function settingsPath(): string {
  return path.join(app.getPath('userData'), 'settings.json');
}

function hydrate(raw: Record<string, unknown>): Settings {
  return {
    theme: raw.theme === 'light' || raw.theme === 'dark' ? raw.theme : 'system',
    vault: typeof raw.vault === 'string' && raw.vault ? raw.vault : null,
    language: raw.language === 'en' || raw.language === 'tr' ? raw.language : null,
    allFiles: raw.allFiles === true,
    nameIcons: raw.nameIcons === true,
    userName: tidyName(raw.userName),
    onboarded: raw.onboarded === true,
    background: raw.background !== false,
    voiceConsent: raw.voiceConsent === true,
    wakeConsent: raw.wakeConsent === true,
    setupPlan: Array.isArray(raw.setupPlan) ? SETUP_PARTS.filter((part) => (raw.setupPlan as unknown[]).includes(part)) : [],
    hermesUrl: typeof raw.hermesUrl === 'string' ? hermesAddress(raw.hermesUrl) : null,
    hermesProfile: typeof raw.hermesProfile === 'string' && HERMES_PROFILE.test(raw.hermesProfile) ? raw.hermesProfile : null,
    vaultSync: raw.vaultSync === true,
    daily: dailyPrefsOf(raw.daily),
    sampleFrom: typeof raw.sampleFrom === 'string' && raw.sampleFrom ? raw.sampleFrom : null,
    chatTools: Array.isArray(raw.chatTools) ? [...new Set(raw.chatTools as unknown[])].filter((id): id is CliId => CHAT_TOOLS.includes(id as CliId)) : null,
    claudeAccount: raw.claudeAccount === true,
    autoUpdate: raw.autoUpdate !== false,
    // `true` and `false`, as written before there were three states: a link opened, and the `false` every install
    // began with - a default, not a choice anybody made (the link had not been released), so read as never touched.
    browserLink: raw.browserLink === 'on' || raw.browserLink === true ? 'on' : raw.browserLink === 'off' ? 'off' : null,
    browserLinkToken: typeof raw.browserLinkToken === 'string' && /^[0-9a-f]{64}$/.test(raw.browserLinkToken) ? raw.browserLinkToken : null,
  };
}

export function readSettings(): Settings {
  if (cache) return cache;
  let text: string | null = null;
  try {
    text = fs.readFileSync(settingsPath(), 'utf8');
    // A BOM in front (Notepad's "UTF-8 with BOM", PowerShell 5.1's Set-Content) is not JSON: read as damaged, the
    // settings were set aside and the app started as on a first run (29 October).
    const raw: unknown = JSON.parse(text.replace(/^\uFEFF/, ''));
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('the settings file holds no object');
    cache = hydrate(raw as Record<string, unknown>);
  } catch (err) {
    if ((err as NodeJS.ErrnoException | null)?.code === 'ENOENT') {
      cache = { ...EMPTY };
      return cache;
    }
    console.error('[settings] the settings file could not be read', err);
    if (text === null) {
      keepOff = true;
      unreadable = 'left';
    } else {
      try {
        fs.copyFileSync(settingsPath(), `${settingsPath()}.corrupt-${new Date().toISOString().replace(/[:.]/g, '-')}`);
        unreadable = 'copied';
      } catch {
        keepOff = true;
        unreadable = 'left';
      }
    }
    cache = { ...EMPTY };
  }
  return cache;
}

/** Whether this start began empty because the file would not be read: a copy kept beside it, or the file left as it was. */
export function settingsUnreadable(): 'copied' | 'left' | null {
  readSettings();
  return unreadable;
}

/**
 * The folder a change could not be written into, where the last write failed: the change holds while the app runs and
 * is gone at the next start. 10 November: a failed write was only logged, so `onboarded` was never kept and the first
 * run came back at every start without a word. Null where the last write went through.
 */
export function settingsUnsaved(): string | null {
  return unsaved;
}

/** Where a write that failed is heard, each time one that had been going through stops doing so (electron/ipc.ts says it). */
export function onSettingsUnsaved(listener: (folder: string) => void): void {
  unsavedHeard = listener;
}

/** Change the settings and write them at once: two small facts, written rarely, need no debounce. */
export function updateSettings(change: (settings: Settings) => void): Settings {
  const settings = readSettings();
  change(settings);
  if (keepOff) return settings;
  const file = settingsPath();
  const temp = `${file}.tmp`;
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(temp, JSON.stringify(settings, null, 2), 'utf8');
    renameRetrying(temp, file);
    unsaved = null;
  } catch (err) {
    console.error('[settings] the settings could not be saved', err);
    const first = unsaved === null;
    unsaved = path.dirname(file);
    if (first) unsavedHeard(unsaved);
  }
  return settings;
}

/** For the tests: forget what was read, so the next read is from disk. */
export function forgetSettings(): void {
  cache = null;
  keepOff = false;
  unreadable = null;
  unsaved = null;
}

/**
 * A tool the person signed in to, installed or gave a key to from Cortex: one they use, offered in the chat. 1 November:
 * on a first run only OpenCode was signed in to, and the chat offered Claude Code too, signed in on that computer
 * long before ("girişte sadece opencode ile açtım… chat ekranında claude code falan da açık"). So on a first run the
 * list begins with the first tool set up there, and only what is set up from Cortex joins it; after a first run
 * through which nothing was set up, or for an install from before the list, every installed tool stays offered.
 */
export function chooseChatTool(id: CliId): void {
  if (!CHAT_TOOLS.includes(id)) return;
  const now = readSettings();
  if (now.chatTools ? now.chatTools.includes(id) : now.onboarded) return;
  updateSettings((settings) => {
    settings.chatTools = [...(settings.chatTools ?? []), id];
  });
}

/**
 * A tool added to the chat, or taken from it, from the AI tools window (1 November: Codex, signed in only in a
 * terminal, said "Giriş kayıtlı" there and was missing from the chat). A list not begun yet - every installed tool
 * offered - is begun with the installed ones, so that only the one taken away goes.
 */
export function setChatTool(id: CliId, offered: boolean, installed: readonly CliId[]): void {
  if (!CHAT_TOOLS.includes(id)) return;
  updateSettings((settings) => {
    const now = settings.chatTools ?? CHAT_TOOLS.filter((one) => installed.includes(one));
    settings.chatTools = offered ? (now.includes(id) ? now : [...now, id]) : now.filter((one) => one !== id);
  });
}
