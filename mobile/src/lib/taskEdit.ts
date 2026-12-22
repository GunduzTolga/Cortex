import { type Front, foldToken, parseNote } from './frontmatter';

/**
 * A task changed on the phone: finished, dropped or put off, with no computer and no server in between. Only the
 * header's own lines change (the status, the date, the revision the engine counts, the day it was updated); the text
 * below stays byte for byte. A header this cannot write back exactly is refused, never guessed at.
 */

export interface TaskChange {
  /** `done`, `cancelled`, or the status a taken-back change returns to. */
  status?: string;
  /** `YYYY-MM-DD`; null takes the date away. */
  due?: string | null;
}

export type TaskEdit =
  | { text: string; /** What gives the task its state back. */ before: TaskChange }
  | { refused: 'unreadable' | 'strict' };

const HEADER = /^(\uFEFF?---[ \t]*\r?\n)([\s\S]*?)(\r?\n---[ \t]*(?:\r?\n|$))/;
const STATUS = ['status', 'durum'];
const DUE = ['due_at', 'due', 'son_tarih'];

/** The key a property is already written under; the first name when it is not there. */
function keyIn(front: Front, names: string[]): string {
  for (const name of names) {
    const found = front.find(([key, value]) => foldToken(key) === name && value !== null && value !== '');
    if (found) return found[0];
  }
  return front.find(([key]) => names.includes(foldToken(key)))?.[0] ?? names[0];
}

export function editTask(text: string, change: TaskChange, today: string): TaskEdit {
  const parts = HEADER.exec(text);
  if (!parts && /^\uFEFF?---/.test(text)) return { refused: 'unreadable' };
  const [head, open, header, close] = parts ?? ['', '---\n', '', '\n---\n\n'];
  const { front } = parseNote(text);
  if (new Set(front.map(([key]) => foldToken(key))).size !== front.length) return { refused: 'unreadable' };
  const valueOf = (key: string) => front.find(([name]) => name === key)?.[1];
  // The engine closes a strict task only with its evidence, which the phone does not have.
  if (change.status === 'done' && foldToken(valueOf(keyIn(front, ['completion_contract']))) === 'strict') return { refused: 'strict' };

  const next: Array<[string, string | number | null]> = [];
  const before: TaskChange = {};
  if (change.status !== undefined) {
    const key = keyIn(front, STATUS);
    const was = valueOf(key);
    before.status = typeof was === 'string' && was ? was : 'open';
    next.push([key, change.status]);
  }
  if (change.due !== undefined) {
    const key = keyIn(front, DUE);
    const was = valueOf(key);
    before.due = typeof was === 'string' && was ? was : null;
    next.push([key, change.due]);
  }
  const revision = valueOf('revision');
  if (typeof revision === 'number' && Number.isInteger(revision)) next.push(['revision', revision + 1]);
  if (valueOf('updated_at') !== undefined) next.push(['updated_at', today]);

  const eol = open.endsWith('\r\n') ? '\r\n' : '\n';
  let written: string;
  if (header.trim().startsWith('{')) {
    let whole: Record<string, unknown>;
    try {
      whole = JSON.parse(header) as Record<string, unknown>;
    } catch {
      return { refused: 'unreadable' };
    }
    for (const [key, value] of next) {
      if (value === null) delete whole[key];
      else whole[key] = value;
    }
    // As the engine writes it (json.dumps, indent=2).
    written = JSON.stringify(whole, null, 2).split('\n').join(eol);
  } else {
    const lines = header ? header.split(/\r?\n/) : [];
    for (const [key, value] of next) {
      const at = lines.findIndex((line) => /^[^\s:#]/.test(line) && line.slice(0, line.indexOf(':')).trim() === key);
      if (value === null) {
        if (at >= 0) lines.splice(at, 1);
      } else if (at >= 0) lines[at] = `${key}: ${value}`;
      else lines.push(`${key}: ${value}`);
    }
    written = lines.join(eol);
  }
  return { text: open + written + close + text.slice(head.length), before };
}
