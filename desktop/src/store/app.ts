import { create } from 'zustand';
import type { BootstrapPayload, VaultStatus, WindowSettings } from '@shared/api';
import { messageOf } from '@shared/ipcError';
import { turkishOf } from '@shared/refusalsTr';
import { leaveOpenNotes } from '../notes/openNotes';
import { useSaved } from './saved';

/**
 * What the window holds around the notes screen: whether it has heard from
 * the main process, the language, the vault by name, and the toasts.
 * Krewgent's library store cut to this app (its projects, profiles and
 * services are not here); the toasts are its, as the notes screen calls them.
 */

export interface Toast {
  id: string;
  tone: 'info' | 'success' | 'error';
  title: string;
  detail?: string;
  /** Stays until the person closes it: for what must not be missed while they look elsewhere. */
  sticky?: boolean;
  /** One thing to do about it, there and then: "Undo" after a delete. Pressed, the toast goes. */
  action?: { label: string; run: () => void };
}

/** The settings' parts, by the name each has down the side of their window. */
export type SettingsPart = 'general' | 'ai' | 'cortex' | 'daily' | 'voice' | 'server' | 'telegram' | 'browser' | 'office' | 'about';

interface AppState {
  ready: boolean;
  bootError: string | null;
  settings: WindowSettings;
  vault: VaultStatus;
  /** Counts the vaults chosen while the window is open: what was read of the one before is read again. */
  vaultSeq: number;
  settingsUnreadable: BootstrapPayload['settingsUnreadable'];
  version: string;
  toasts: Toast[];
  boot(): Promise<void>;
  setLanguage(language: WindowSettings['language']): Promise<void>;
  /** A setting changed and kept by the main process; what it keeps comes back. */
  setSettings(patch: Partial<WindowSettings>): Promise<void>;
  /** The settings window, open or not. */
  settingsOpen: boolean;
  /** The part of them in front (src/ui/SettingsDialog.tsx): the last one looked at, or the one a link asked for. */
  settingsPart: SettingsPart;
  openSettings(open: boolean, part?: SettingsPart): void;
  /** The system's dialog; the vault chosen, or the reason it could not be, said in a toast. */
  chooseVault(failed: string): Promise<void>;
  /** `Cortex` made in Documents and taken as the vault (the first run's default); false where it could not be. */
  createDefaultVault(failed: string): Promise<boolean>;
  /** The sample vault opened, to show Cortex with, or the person's own again. */
  sampleVault(open: boolean, failed: string): Promise<void>;
  refreshVault(): Promise<void>;
  /** Returns the toast's id, for one that goes when what it says is over (dismissToast). */
  toast(toast: Omit<Toast, 'id'>): string;
  dismissToast(id: string): void;
}

let toastSeq = 0;

/** A sentence the main process said (English), in the window's language: Turkish unless English is chosen. */
export function refusal(message: string): string {
  return useApp.getState().settings.language === 'en' ? message : turkishOf(message);
}

export const useApp = create<AppState>((set, get) => ({
  ready: false,
  bootError: null,
  settings: { theme: 'system', language: null, allFiles: false, nameIcons: false, userName: null, onboarded: false, background: true, voiceConsent: false, wakeConsent: false, autoUpdate: true },
  vault: { vault: null, missing: false },
  vaultSeq: 0,
  settingsUnreadable: null,
  version: '',
  toasts: [],

  async boot() {
    try {
      const payload = await window.cortex.bootstrap();
      set({ ready: true, bootError: null, settings: payload.settings, vault: payload.vault, settingsUnreadable: payload.settingsUnreadable, version: payload.version });
    } catch (err) {
      set({ bootError: messageOf(err) });
    }
  },

  async setLanguage(language) {
    await get().setSettings({ language });
  },

  async setSettings(patch) {
    try {
      set({ settings: await window.cortex.settings.set(patch) });
      useSaved.getState().flash();
    } catch (err) {
      get().toast({ tone: 'error', title: 'Cortex', detail: messageOf(err) });
    }
  },

  settingsOpen: false,
  settingsPart: 'general',
  openSettings(open, part) {
    set({ settingsOpen: open, ...(part ? { settingsPart: part } : {}) });
  },

  async chooseVault(failed) {
    /*
      The note open on screen is saved first, in the vault it was read from:
      once another is chosen, a note's path is read in that one, and a save
      still to come would go there (src/notes/openNotes.ts).
    */
    await leaveOpenNotes();
    try {
      const status = await window.cortex.vault.choose();
      if (status) set((state) => ({ vault: status, vaultSeq: state.vaultSeq + 1 }));
    } catch (err) {
      get().toast({ tone: 'error', title: failed, detail: messageOf(err) });
    }
  },

  async sampleVault(open, failed) {
    await leaveOpenNotes();
    try {
      const status = open ? await window.cortex.vault.openSample() : await window.cortex.vault.leaveSample();
      set((state) => ({ vault: status, vaultSeq: state.vaultSeq + 1 }));
    } catch (err) {
      get().toast({ tone: 'error', title: failed, detail: refusal(messageOf(err)) });
    }
  },

  async createDefaultVault(failed) {
    await leaveOpenNotes();
    try {
      const status = await window.cortex.vault.createDefault();
      set((state) => ({ vault: status, vaultSeq: state.vaultSeq + 1 }));
      return true;
    } catch (err) {
      get().toast({ tone: 'error', title: failed, detail: messageOf(err) });
      return false;
    }
  },

  async refreshVault() {
    try {
      set({ vault: await window.cortex.vault.status() });
    } catch {
      /* the last one read stands */
    }
  },

  toast(toast) {
    toastSeq += 1;
    const id = `toast-${toastSeq}`;
    // The detail is often a sentence the main process threw, in English: in a Turkish window it is said in Turkish under its Turkish title.
    const detail = toast.detail && get().settings.language !== 'en' ? turkishOf(toast.detail) : toast.detail;
    set((state) => ({ toasts: [...state.toasts, { ...toast, detail, id }] }));
    if (!toast.sticky) setTimeout(() => get().dismissToast(id), toast.tone === 'error' ? 9000 : 4500);
    return id;
  },

  dismissToast(id) {
    set((state) => ({ toasts: state.toasts.filter((one) => one.id !== id) }));
  },
}));
