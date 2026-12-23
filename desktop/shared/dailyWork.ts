import { TALK_TOOLS, type TalkTool } from './office';

/**
 * Pyn's daily work without a server (electron/services/dailyWork.ts, Settings › Günlük işler): the inbox sorted, last
 * week put into one note, a morning summary. The rules are the engine's (`beyin.py gunluk`); the app only asks the
 * model the person chose, which has no tools (services/askOnce.ts), and carries its answer back.
 */

export interface DailyPrefs {
  /** The waiting cards sorted into notes and tasks, as they come. */
  inbox: boolean;
  /** Last week's records put into one note, once a week. */
  week: boolean;
  /** The day's summary on Pyn's first screen, and one notification when something is due. Asks no model. */
  brief: boolean;
  /** The private cards too: the clipboard, mail, files, what was typed on this computer. What comes out stays private. */
  privateCards: boolean;
  /** Who reads: a model server on this machine, or Claude Code; null until chosen. */
  tool: TalkTool | null;
  /** Its model; null for the server's loaded one, Claude Code's quickest. */
  model: string | null;
}

export const NO_DAILY: DailyPrefs = { inbox: false, week: false, brief: false, privateCards: false, tool: null, model: null };

/** Kept or asked-for choices read as what they can be; anything else as off. */
export function dailyPrefsOf(raw: unknown): DailyPrefs {
  const given = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {};
  return {
    inbox: given.inbox === true,
    week: given.week === true,
    brief: given.brief === true,
    privateCards: given.privateCards === true,
    tool: TALK_TOOLS.includes(given.tool as TalkTool) ? (given.tool as TalkTool) : null,
    model: typeof given.model === 'string' && given.model && given.model.length <= 200 ? given.model : null,
  };
}

export interface DailyTask {
  path: string;
  title: string;
  due: string;
  /** Days until it is due; below zero, late. */
  days: number;
}

/** The day as the engine sums it up (`beyin.py gunluk ozet`). */
export interface DailyBrief {
  day: string;
  late: DailyTask[];
  lateCount: number;
  today: DailyTask[];
  todayCount: number;
  soon: DailyTask[];
  soonCount: number;
  /** Cards waiting to be sorted, and those left aside: private, for the person's own eyes, given up on, a rule to approve. */
  waiting: number;
  privateCards: number;
  byHand: number;
  stuck: number;
  rules: number;
  /** Last week's note, in the first days after it. */
  weekNote: string | null;
}

/** A card sorted, and what came of it. */
export interface DailySorted {
  at: number;
  title: string;
  summary: string;
  note: string | null;
  task: string | null;
  isPrivate: boolean;
}

export interface DailyStatus {
  prefs: DailyPrefs;
  running: boolean;
  /** When the work was last gone through, in ms. */
  lastRunAt: number | null;
  /** What stopped the last run, in the window's language; null when nothing did. */
  trouble: string | null;
  /** What was sorted in the last days, the newest first. */
  sorted: DailySorted[];
  /** The day as last read; there also for the inbox alone, for the cards it leaves aside. */
  brief: DailyBrief | null;
}

export interface DailyWorkApi {
  status(): Promise<DailyStatus>;
  set(patch: Partial<DailyPrefs>): Promise<DailyStatus>;
  /** Everything switched on, gone through now; the status after it. */
  now(): Promise<DailyStatus>;
}
