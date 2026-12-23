import { TALK_TOOL_NAME, TALK_TOOLS, type TalkTool } from './office';

/**
 * A meeting written down and made into a note (electron/services/meeting.ts). Two sounds are heard apart: the person's
 * microphone, and what the computer plays, which is everybody else. The vault engine's own Whisper writes both on this
 * computer (`beyin.py ses toplanti`); the sound is never kept in a file. Over, the words go to the model the person
 * chose, asked with no tools, and what comes back is shown first: nothing is written into the vault, and nothing
 * becomes a task, until the person says so.
 */

export type MeetingSide = 'me' | 'other';

/** The tools beyond the office's that can be asked once with nothing in their hands (electron/services/askOut.ts). */
export type OutTool = 'codex' | 'opencode' | 'gemini' | 'qwen';
export type MeetingTool = TalkTool | OutTool;
export const OUT_TOOLS: readonly OutTool[] = ['codex', 'opencode', 'gemini', 'qwen'];
/** Whether a tool is asked by askOut.ts, not one of the office's. */
export const isOutTool = (tool: MeetingTool): tool is OutTool => (OUT_TOOLS as readonly string[]).includes(tool);
export const MEETING_TOOLS: readonly MeetingTool[] = [...TALK_TOOLS, ...OUT_TOOLS];
export const MEETING_TOOL_NAME: Record<MeetingTool, string> = { ...TALK_TOOL_NAME, codex: 'Codex', opencode: 'OpenCode', gemini: 'Gemini', qwen: 'Qwen' };
/** Whom the words of a meeting go to, by who writes its note; none for a model on this computer. */
export const MEETING_GOES_TO: Partial<Record<MeetingTool, string>> = { claude: 'Anthropic', codex: 'OpenAI', opencode: 'OpenCode', gemini: 'Google', qwen: 'Qwen' };

/** Who makes the note, and what is heard; chosen as a meeting starts and kept for the next. */
export interface MeetingPrefs {
  /** What the computer plays too, not the microphone alone (a meeting around one table). */
  system: boolean;
  /** The words themselves kept beside the note. */
  transcript: boolean;
  /** The model that writes the note; null, only the words are kept. */
  tool: MeetingTool | null;
  model: string | null;
}

export const MEETING_PREFS: MeetingPrefs = { system: true, transcript: true, tool: null, model: null };

/** Kept or asked-for choices read as what they can be. */
export function meetingPrefsOf(raw: unknown): MeetingPrefs {
  const given = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {};
  return {
    system: given.system !== false,
    transcript: given.transcript !== false,
    tool: MEETING_TOOLS.includes(given.tool as MeetingTool) ? (given.tool as MeetingTool) : null,
    model: typeof given.model === 'string' && given.model && given.model.length <= 200 ? given.model : null,
  };
}

export interface MeetingItem {
  text: string;
  /** When in the meeting it was said ("12:40"). */
  at: string;
}

export interface MeetingTask extends MeetingItem {
  who: string | null;
  /** `YYYY-MM-DD`, where a day was said. */
  due: string | null;
}

export interface MeetingDraft {
  title: string;
  summary: string;
  decisions: MeetingItem[];
  tasks: MeetingTask[];
  open: MeetingItem[];
}

/**
 * - off: none;
 * - starting: the helper starts, nothing is heard yet;
 * - recording, paused;
 * - finishing: over, what waits is being written;
 * - noting: the model makes the note;
 * - review: what would be written, for the person to look at.
 */
export type MeetingPhase = 'off' | 'starting' | 'recording' | 'paused' | 'finishing' | 'noting' | 'review';

export interface MeetingStatus {
  phase: MeetingPhase;
  name: string;
  /** Seconds recorded before `countingFrom` (ms since 1970); null while it does not record. */
  seconds: number;
  countingFrom: number | null;
  system: boolean;
  /** Whisper is not ready yet: what is said waits for it. `mb` of `total` while its model is fetched. */
  loading: { mb: number; total: number } | null;
  /** Seconds of speech waiting to be written. */
  behind: number;
  /** Lines written so far, and the last of them. */
  lines: number;
  /** What the person wrote themselves while it went on: what the note is built around. */
  notes: string;
  last: { side: MeetingSide; text: string } | null;
  /** The parts of a long meeting the model has read, of how many. */
  part: { done: number; of: number } | null;
  draft: MeetingDraft | null;
  /** Sources that give no sound now, by why. */
  silent: Partial<Record<MeetingSide, string>>;
  trouble: string | null;
  /** Meetings Cortex closed in the middle of: their words are kept on this computer until the person decides. */
  unfinished: Array<{ id: string; name: string; startedAt: string; lines: number }>;
}

export interface MeetingApi {
  status(): Promise<MeetingStatus>;
  /** Begins at once; refused where voice typing is not set up, or while a voice call goes on. */
  start(name: string, prefs: MeetingPrefs): Promise<void>;
  /** The models an added tool offers, its usual one first. */
  models(tool: MeetingTool): Promise<{ models: string[]; loaded: string[] }>;
  /** The person's own notes, as they write them. */
  jot(notes: string): Promise<void>;
  pause(): Promise<void>;
  resume(): Promise<void>;
  /** Over: what waits is written, then the note is made. */
  finish(): Promise<void>;
  /** The note made again, by this model (null, none: only the words). */
  note(tool: MeetingTool | null, model: string | null): Promise<void>;
  /** Written into the vault: the note, its words where `transcript`, the tasks of these numbers. The note's path. */
  save(choice: { name: string; tasks: number[]; transcript: boolean; isPrivate: boolean }): Promise<{ path: string; tasks: number }>;
  /** Everything of it thrown away; nothing was written into the vault. */
  discard(): Promise<void>;
  /** One Cortex closed in the middle of: its note made, or it thrown away. */
  takeUp(id: string, tool: MeetingTool | null, model: string | null): Promise<void>;
  drop(id: string): Promise<void>;
}

/** Seconds as a clock says them: 4:07, 1:02:09. */
export function clockOf(seconds: number): string {
  const all = Math.max(0, Math.floor(seconds));
  const two = (value: number) => String(value).padStart(2, '0');
  return all >= 3600 ? `${Math.floor(all / 3600)}:${two(Math.floor(all / 60) % 60)}:${two(all % 60)}` : `${Math.floor(all / 60)}:${two(all % 60)}`;
}
