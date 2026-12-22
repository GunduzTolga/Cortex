import { type Front, foldToken, frontText, frontValue } from './frontmatter';
import { fold } from './search';

/**
 * The open tasks, found as the engine's triage finds them (beyin_v3_triage): Markdown files under a task folder
 * (`tasks/`, `500-Tasks`, `Görevler`, `✅ 500-Tasks`, or any top folder whose folded name holds "task" or "gorev"),
 * the status read from `status` or `durum` (missing: open), the finished ones left out.
 */

const TERMINAL = new Set(['done', 'cancelled', 'kapandi', 'completed', 'tamamlandi', 'iptal', 'closed']);

export interface Task {
  path: string;
  title: string;
  status: string;
  /** `YYYY-MM-DD` (or a full time) as written, or null. */
  due: string | null;
  priority: string | null;
  next: string | null;
  project: string | null;
  /** Who has it (`owner`/`sahip`), as written. */
  owner: string | null;
}

/**
 * The AI tools a task can be left to, by the names they sign with. A task of theirs moves when they run on a computer;
 * it is not waiting for the person. Any other owner, or none, is the person's: shown too much rather than missed.
 */
const AGENTS = new Set(['pyn', 'hermes', 'claude', 'claude-code', 'codex', 'opencode', 'antigravity', 'gemini', 'gemini-cli', 'cursor', 'kiro', 'copilot', 'nvidia', 'grok', 'qwen']);

export const isMine = (task: Task) => !AGENTS.has(foldToken(task.owner ?? '').replace(/[\s_]+/g, '-'));

/** Whether a vault path is inside a task folder: its top folder's folded name holds "task" or "gorev". */
export function inTaskFolder(path: string): boolean {
  if (!path.includes('/')) return false;
  const top = fold(path.split('/')[0] ?? '');
  return top.includes('task') || top.includes('gorev');
}

/** A note's status as triage reads it: `status`/`durum`, folded; missing is open. */
export function statusOf(front: Front, body: string): string {
  const value = frontText(front, 'status') ?? frontText(front, 'durum');
  let status = value ? foldToken(value).normalize('NFKD').replace(/[̀-ͯ]/g, '') : 'open';
  if (!TERMINAL.has(status)) {
    // A `status: done` line in the text (outside a fenced example) closes it too.
    let fenced = false;
    for (const line of body.split(/\r?\n/)) {
      if (/^\s*(```|~~~)/.test(line)) fenced = !fenced;
      if (fenced) continue;
      const found = /^status:\s*([a-zA-Z_-]+)/i.exec(line.trim());
      if (found && TERMINAL.has(found[1].toLowerCase())) {
        status = found[1].toLowerCase();
        break;
      }
    }
  }
  return status;
}

export const isOpen = (status: string) => !TERMINAL.has(status);

/** Whether a date starts with a day that exists: `2026-02-31` does not (Date rolls it into March). */
export function realDay(value: string): boolean {
  const found = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!found) return false;
  const [year, month, day] = [Number(found[1]), Number(found[2]), Number(found[3])];
  const date = new Date(year, month - 1, day);
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day;
}

export function taskOf(path: string, title: string, front: Front, body: string): Task | null {
  if (!inTaskFolder(path)) return null;
  const status = statusOf(front, body);
  if (!isOpen(status)) return null;
  const due = frontValue(front, 'due_at') ?? frontValue(front, 'due') ?? frontValue(front, 'son_tarih');
  return {
    path,
    title,
    status,
    due: typeof due === 'string' && realDay(due) ? due : null,
    priority: frontText(front, 'priority') ?? frontText(front, 'oncelik'),
    next: frontText(front, 'next_action'),
    project: frontText(front, 'project'),
    owner: frontText(front, 'owner') ?? frontText(front, 'sahip'),
  };
}

/** Overdue first, then by date, then the ones with no date, by title. */
export function sortTasks(tasks: Task[]): Task[] {
  return [...tasks].sort((a, b) => {
    if (a.due && b.due) return a.due.localeCompare(b.due);
    if (a.due) return -1;
    if (b.due) return 1;
    return a.title.localeCompare(b.title, 'tr');
  });
}

/** The day a date falls on, `YYYY-MM-DD`, in local time. */
export const dayOf = (date: Date): string => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;

/** The day `days` after `from`, `YYYY-MM-DD`. */
export const dayAfter = (from: Date, days: number): string => dayOf(new Date(from.getFullYear(), from.getMonth(), from.getDate() + days));
