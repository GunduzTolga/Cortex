import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseNote } from '../src/lib/frontmatter';
import { FIRST_ID, reminders } from '../src/lib/reminders';
import { inTaskFolder, sortTasks, statusOf, type Task, taskOf } from '../src/lib/tasks';

const taskFrom = (path: string, text: string) => {
  const parsed = parseNote(text);
  return taskOf(path, 'T', parsed.front, parsed.body);
};

test('task folders as triage finds them', () => {
  assert.equal(inTaskFolder('tasks/a.md'), true);
  assert.equal(inTaskFolder('✅ 500-Tasks/a.md'), true);
  assert.equal(inTaskFolder('Görevler/a.md'), true);
  assert.equal(inTaskFolder('notes/tasks.md'), false);
  assert.equal(inTaskFolder('a.md'), false);
});

test('status from status/durum, or a status line outside code', () => {
  assert.equal(statusOf(parseNote('---\ndurum: Tamamlandı\n---\n').front, ''), 'tamamlandi');
  assert.equal(statusOf([], 'metin\nstatus: done\n'), 'done');
  assert.equal(statusOf([], '```\nstatus: done\n```\n'), 'open');
});

test('open tasks with their fields; closed ones left out', () => {
  assert.deepEqual(taskFrom('tasks/a.md', '---\nstatus: active\ndue_at: "2026-12-12"\npriority: high\nnext_action: Ara\nproject: Cortex\n---\n'), {
    path: 'tasks/a.md',
    title: 'T',
    status: 'active',
    due: '2026-12-12',
    priority: 'high',
    next: 'Ara',
    project: 'Cortex',
    owner: null,
  });
  assert.equal(taskFrom('tasks/h.md', '---\nsahip: Codex\n---\n')?.owner, 'Codex');
  assert.equal(taskFrom('tasks/b.md', '---\nstatus: done\n---\n'), null);
  assert.equal(taskFrom('tasks/c.md', '---\ndurum: iptal\n---\n'), null);
  assert.equal(taskFrom('notes/d.md', '---\nstatus: open\n---\n'), null);
  assert.equal(taskFrom('tasks/e.md', '---\ndue: yarın\n---\n')?.due, null);
  // A day that does not exist is no date (it showed "Invalid Date" and the reminder rolled to another day).
  assert.equal(taskFrom('tasks/f.md', '---\ndue: 2026-02-31\n---\n')?.due, null);
  assert.equal(taskFrom('tasks/g.md', '---\ndue: 2028-02-29T09:00+0300\n---\n')?.due, '2028-02-29T09:00+0300');
});

const task = (title: string, due: string | null): Task => ({ path: title, title, status: 'open', due, priority: null, next: null, project: null, owner: null });

test('dated first, by date; then the rest by title', () => {
  assert.deepEqual(
    sortTasks([task('c', null), task('b', '2026-12-20'), task('a', null), task('d', '2026-12-11')]).map((one) => one.title),
    ['d', 'b', 'a', 'c'],
  );
});

test('a reminder at 09.00 on the due day, future ones only, soonest first', () => {
  const now = new Date(2026, 11, 10, 12, 0);
  const list = reminders([task('bugün', '2026-12-10'), task('yarın', '2026-12-11'), task('sonra', '2026-12-15T14:00'), task('tarihsiz', null)], now);
  assert.deepEqual(
    list.map((one) => [one.id, one.title, one.at.getHours(), one.at.getDate()]),
    [
      [FIRST_ID, 'Bugün: yarın', 9, 11],
      [FIRST_ID + 1, 'Bugün: sonra', 9, 15],
    ],
  );
});

test('at most 40 reminders', () => {
  const many = Array.from({ length: 50 }, (_, index) => task(String(index), `2027-01-${String((index % 28) + 1).padStart(2, '0')}`));
  assert.equal(reminders(many, new Date(2026, 11, 10)).length, 40);
});

test('a task the engine wrote (its header is JSON): the finished one is not open, the open one keeps its date', () => {
  const read = (json: string) => {
    const parsed = parseNote(`---\n${json}\n---\nmetin`);
    return taskOf('tasks/is.md', 'is', parsed.front, parsed.body);
  };
  assert.equal(read('{"status": "done", "owner": "claude-code"}'), null);
  assert.equal(read('{"status": "cancelled"}'), null);
  const open = read('{"status": "waiting", "due_at": "2026-12-12", "next_action": "Dene"}');
  assert.equal(open?.status, 'waiting');
  assert.equal(open?.due, '2026-12-12');
  assert.equal(open?.next, 'Dene');
});
