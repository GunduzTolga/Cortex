import { create } from 'zustand';
import { messageOf } from '@shared/ipcError';
import type { Hotkey, ListenerSeen, SetupJob, SetupPush, SetupStatus, VoicePatch } from '@shared/setup';
import { translate } from '../i18n';
import { useApp } from './app';
import { useConsent } from './consent';
import { useSaved } from './saved';

/**
 * Cortex's engine and voice typing being set up (shared/setup.ts), held
 * outside the settings window: a 2 GB download goes on with the window
 * closed, and its end is said in a toast wherever the person is.
 */

interface SetupState {
  status: SetupStatus | null;
  /** The job going on and the last of what it said; a download's percent replaces the one before it. */
  steps: { job: SetupJob; lines: string[] } | null;
  error: { job: SetupJob; text: string } | null;
  /** How yakala's listener is: its voice helper fetching a model (how far), loading, ready, failed; the wake phrase heard or not; its key; or not running. */
  listener: ListenerSeen;
  /** The listener being started again, or moved to another key: once at a time. */
  listenerBusy: boolean;
  /** The first-run screen opened again from Settings: it begins at its start, not where a first run was left. */
  again: boolean;
  refresh(): Promise<void>;
  run(job: SetupJob): Promise<void>;
  /** Pyn's own voice taken away; voice typing stays. */
  removeNatural(): Promise<void>;
  /** Meaning search taken away: its model, and what it kept of the notes. */
  removeMeaning(): Promise<void>;
  voice(patch: VoicePatch): Promise<void>;
  /** Yakala's listener, found not running, started again (`beyin.py yakala kur`). */
  restartListener(): Promise<void>;
  /** Yakala moved to another key, where another app holds its own. */
  hotkey(spec: Hotkey): Promise<void>;
}

const NO_LISTENER: ListenerSeen = { word: null, missing: false, hotkey: null };

/** A download's progress line, as the engine says it ("%40 (650 / 1624 MB)") or in English ("40% (…)"). */
const percent = (line: string) => /^%?\d+%? \(\d+ \/ \d+ MB\)$/.test(line.trim());
let listening = false;

const DONE = { python: 'setup.python.done', engine: 'setup.engine.done', voice: 'setup.voice.done', naturalVoice: 'setup.natural.done', meaning: 'setup.meaning.done' } as const;

function said(key: (typeof DONE)[SetupJob] | 'setup.failed' | 'setup.voice.doneWarning' | 'setup.voice.listener.restart' | 'setup.voice.listener.failed', values?: Record<string, string>): string {
  return translate(useApp.getState().settings.language ?? 'tr', key, values);
}

export const useSetup = create<SetupState>((set, get) => {
  const listen = () => {
    if (listening) return;
    listening = true;
    window.cortex.on.voiceStatus((voice) => set((state) => (state.status ? { status: { ...state.status, voice } } : {})));
    window.cortex.on.voiceHelper((listener) => set({ listener }));
    window.cortex.on.setup((push: SetupPush) => {
      if ('step' in push) {
        const before = get().steps;
        const lines = before?.job === push.job ? [...before.lines] : [];
        if (lines.length && percent(lines[lines.length - 1]) && percent(push.step)) lines[lines.length - 1] = push.step;
        else lines.push(push.step);
        set({ steps: { job: push.job, lines: lines.slice(-6) } });
        return;
      }
      // A job ended: what is set up now read again, whoever started it. Only the window that started it was told
      // before, by its own call; a window loaded again meanwhile, or one where the job was not started, kept saying
      // it was going on (29 October).
      if (get().steps?.job === push.job) set({ steps: null });
      void get().refresh();
      if (push.ok && push.warning) {
        // Set up, but not as wished (voice typing's listener did not start): said, with what mends it, until closed.
        useApp.getState().toast({
          tone: 'error',
          title: said('setup.voice.doneWarning'),
          detail: push.warning,
          sticky: true,
          action: { label: said('setup.voice.listener.restart'), run: () => void get().restartListener() },
        });
      } else if (push.ok) {
        useApp.getState().toast({ tone: 'success', title: said(DONE[push.job]) });
      } else {
        useApp.getState().toast({ tone: 'error', title: said('setup.failed'), detail: push.error, sticky: true });
      }
    });
  };

  return {
    status: null,
    steps: null,
    error: null,
    listener: NO_LISTENER,
    listenerBusy: false,
    again: false,

    async refresh() {
      listen();
      try {
        const [status, listener] = await Promise.all([window.cortex.setup.status(), window.cortex.setup.helper()]);
        set({ status, listener });
      } catch (err) {
        set({ error: { job: 'engine', text: messageOf(err) } });
      }
    },

    async run(job) {
      // Voice typing uses the microphone: asked before it is set up.
      if (job === 'voice' && !useApp.getState().settings.voiceConsent) {
        if (!(await useConsent.getState().ask('voice'))) return;
        await useApp.getState().setSettings({ voiceConsent: true });
      }
      listen();
      const status = get().status;
      set({ error: null, steps: { job, lines: [] }, status: status && { ...status, job } });
      try {
        const api = window.cortex.setup;
        const after =
          job === 'python' ? await api.installPython() : job === 'engine' ? await api.installEngine() : job === 'naturalVoice' ? await api.installNaturalVoice() : job === 'meaning' ? await api.installMeaning() : await api.installVoice();
        set({ status: after, steps: null });
      } catch (err) {
        set({ error: { job, text: messageOf(err) }, steps: null });
        await get().refresh();
      }
    },

    async removeNatural() {
      if (get().status?.job) return;
      set({ error: null });
      try {
        set({ status: await window.cortex.setup.removeNaturalVoice() });
        useSaved.getState().flash();
      } catch (err) {
        set({ error: { job: 'naturalVoice', text: messageOf(err) } });
        await get().refresh();
      }
    },

    async removeMeaning() {
      if (get().status?.job) return;
      set({ error: null });
      try {
        set({ status: await window.cortex.setup.removeMeaning() });
        useSaved.getState().flash();
      } catch (err) {
        set({ error: { job: 'meaning', text: messageOf(err) } });
        await get().refresh();
      }
    },

    async voice(patch) {
      // Listening all the time: asked before it is turned on (services/microphone.ts keeps it to while Cortex runs).
      if (patch.wake === true && !useApp.getState().settings.wakeConsent) {
        if (!(await useConsent.getState().ask('wake'))) return;
        await useApp.getState().setSettings({ wakeConsent: true });
      }
      try {
        set({ status: await window.cortex.setup.voice(patch), error: null });
        useSaved.getState().flash();
      } catch (err) {
        set({ error: { job: 'voice', text: messageOf(err) } });
      }
    },

    async restartListener() {
      await listenerWork(() => window.cortex.setup.restartListener());
    },

    async hotkey(spec) {
      await listenerWork(() => window.cortex.setup.hotkey(spec));
    },
  };

  /** Work on the listener, one at a time; its failure said in a toast, its end read back (the listener says how it is in a moment). */
  async function listenerWork(work: () => Promise<void>): Promise<void> {
    if (get().listenerBusy) return;
    set({ listenerBusy: true });
    try {
      await work();
      useSaved.getState().flash();
    } catch (err) {
      useApp.getState().toast({ tone: 'error', title: said('setup.voice.listener.failed'), detail: messageOf(err) });
    } finally {
      set({ listenerBusy: false });
      void get().refresh();
    }
  }
});
