import { type Task } from './tasks';

/**
 * Reminders for the open tasks with a date: one on the morning of the day it is due (09.00, local time), kept to
 * what the last sync knew. Every sync cancels the ones it set and sets them again; at most 40, the soonest.
 */

const HOUR = 9;
export const LIMIT = 40;
export const FIRST_ID = 7100;

export interface Reminder {
  id: number;
  title: string;
  body: string;
  at: Date;
}

/** The reminders for these tasks from `now` on (pure: tested). */
export function reminders(tasks: Task[], now: Date): Reminder[] {
  const out: Reminder[] = [];
  for (const task of tasks) {
    if (!task.due) continue;
    const [year, month, day] = task.due.slice(0, 10).split('-').map(Number);
    const at = new Date(year, month - 1, day, HOUR, 0, 0);
    if (Number.isNaN(at.getTime()) || at.getTime() <= now.getTime()) continue;
    out.push({ id: 0, title: 'Bugün: ' + task.title, body: task.next ?? task.project ?? 'Cortex görevi', at });
  }
  return out
    .sort((a, b) => a.at.getTime() - b.at.getTime())
    .slice(0, LIMIT)
    .map((one, index) => ({ ...one, id: FIRST_ID + index }));
}
