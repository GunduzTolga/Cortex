import { create } from 'zustand';
import { messageOf } from '@shared/ipcError';
import { type MeetingPrefs, type MeetingSide, type MeetingStatus, type MeetingTool, meetingPrefsOf } from '@shared/meeting';
import { openNote } from '../chat/noteLinks';
import { translate, type Key } from '../i18n';
import { refusal, useApp } from '../store/app';

/**
 * The meeting being written down as the main process tells it (electron/services/meeting.ts), and what of it is on the
 * screen: the window that starts one, and the one that shows the note before it is written. What was chosen last (who
 * writes the note, what is heard) is kept in this window's storage.
 */

const KEY = 'cortex.meeting.v1';

function load(): MeetingPrefs {
  try {
    return meetingPrefsOf(JSON.parse(localStorage.getItem(KEY) ?? '{}'));
  } catch {
    return meetingPrefsOf(null);
  }
}

interface MeetingState {
  status: MeetingStatus | null;
  levels: Record<MeetingSide, number>;
  prefs: MeetingPrefs;
  /** This meeting's words are written and no note is made of them; asked anew each time, a model added since is not passed by. */
  wordsOnly: boolean;
  /** The window that starts a meeting is open. */
  asking: boolean;
  /** The note is on the screen; closed, it waits in the bar. */
  reviewing: boolean;
  /** Told of the meeting from now on; the way back to not being. */
  listen(): () => void;
  ask(open: boolean): void;
  review(open: boolean): void;
  choose(patch: Partial<MeetingPrefs>): void;
  onlyWords(on: boolean): void;
  start(name: string, tool: MeetingTool | null, model: string | null): Promise<boolean>;
  save(choice: { name: string; tasks: number[]; transcript: boolean; isPrivate: boolean }): Promise<void>;
  /** Any of the rest, its refusal said in a toast. */
  run(work: () => Promise<unknown>): Promise<boolean>;
}

const say = (key: Key, values?: Record<string, string | number>) => translate(useApp.getState().settings.language === 'en' ? 'en' : 'tr', key, values);

export const useMeeting = create<MeetingState>((set, get) => ({
  status: null,
  levels: { me: 0, other: 0 },
  prefs: load(),
  wordsOnly: false,
  asking: false,
  reviewing: false,

  listen() {
    const take = (status: MeetingStatus) => {
      const before = get().status?.phase;
      // The note comes to the screen as it is ready, once; one waiting from before the window was opened stays in the bar.
      const ready = status.phase === 'review' && before !== undefined && before !== 'review';
      set({ status, ...(ready ? { reviewing: true } : status.phase === 'review' ? {} : { reviewing: false }), ...(status.phase === 'recording' ? {} : { levels: { me: 0, other: 0 } }) });
    };
    void window.cortex.meeting.status().then(take, () => undefined);
    const offs = [window.cortex.on.meeting(take), window.cortex.on.meetingLevel((levels) => set({ levels }))];
    return () => offs.forEach((off) => off());
  },

  ask: (asking) => set({ asking, ...(asking ? { wordsOnly: false } : {}) }),
  onlyWords: (wordsOnly) => set({ wordsOnly }),
  review: (reviewing) => set({ reviewing }),

  choose(patch) {
    const prefs = { ...get().prefs, ...patch };
    set({ prefs, ...(patch.tool ? { wordsOnly: false } : {}) });
    try {
      localStorage.setItem(KEY, JSON.stringify(prefs));
    } catch {
      /* for this run */
    }
  },

  async start(name, tool, model) {
    const began = await get().run(() => window.cortex.meeting.start(name, { ...get().prefs, tool, model }));
    if (began) set({ asking: false });
    return began;
  },

  async save(choice) {
    await get().run(async () => {
      const { path, tasks } = await window.cortex.meeting.save(choice);
      useApp.getState().toast({ tone: 'success', title: say('meeting.saved'), detail: tasks ? say('meeting.saved.tasks', { count: tasks }) : undefined });
      openNote(path, true);
    });
  },

  async run(work) {
    try {
      await work();
      return true;
    } catch (err) {
      useApp.getState().toast({ tone: 'error', title: say('meeting.failed'), detail: refusal(messageOf(err)), sticky: true });
      return false;
    }
  },
}));

/** Who writes the note: the one tool that is ready; of several, the one picked last, else the first (one on this computer before the others). */
export function writerOf(prefs: MeetingPrefs, wordsOnly: boolean, ready: readonly MeetingTool[]): MeetingTool | null {
  return wordsOnly ? null : (ready.find((one) => one === prefs.tool) ?? ready[0] ?? null);
}
