import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseNote } from '../src/lib/frontmatter';
import { editTask, type TaskChange } from '../src/lib/taskEdit';
import { dayAfter, isMine, taskOf } from '../src/lib/tasks';

const TODAY = '2026-12-22';
const ENGINE = '---\n{\n  "id": "is",\n  "title": "Bir iş",\n  "kind": "task",\n  "revision": 5,\n  "status": "waiting",\n  "owner": "tolga",\n  "due_at": "2026-12-12",\n  "updated_at": "2026-11-29"\n}\n---\nMetin: status waiting\n\n---\nson\n';

const edited = (text: string, change: TaskChange) => {
  const made = editTask(text, change, TODAY);
  if ('refused' in made) throw new Error(made.refused);
  return made;
};

test('a task the engine wrote is finished: its status, revision and day; the rest and the text below as they were', () => {
  const { text, before } = edited(ENGINE, { status: 'done' });
  assert.equal(text, ENGINE.replace('"status": "waiting"', '"status": "done"').replace('"revision": 5', '"revision": 6').replace('2026-11-29', TODAY));
  assert.deepEqual(before, { status: 'waiting' });
  const parsed = parseNote(text);
  assert.equal(taskOf('tasks/is.md', 'x', parsed.front, parsed.body), null);
});

test('put off and taken back: the date is as it was, and the revision still goes up', () => {
  const later = edited(ENGINE, { due: '2027-01-05' });
  assert.match(later.text, /"due_at": "2027-01-05"/);
  assert.deepEqual(later.before, { due: '2026-12-12' });
  const back = edited(later.text, later.before);
  assert.equal(back.text, ENGINE.replace('"revision": 5', '"revision": 7').replace('2026-11-29', TODAY));
});

test('a task with no date gets one, and loses it when taken back', () => {
  const bare = '---\n{\n  "status": "active"\n}\n---\nx';
  const later = edited(bare, { due: '2027-01-05' });
  assert.deepEqual(JSON.parse(later.text.split('---')[1]), { status: 'active', due_at: '2027-01-05' });
  assert.deepEqual(later.before, { due: null });
  assert.equal(edited(later.text, later.before).text, bare);
});

test('a task written by hand keeps its own keys, order and line ends', () => {
  const hand = '---\r\nbaslik: Süt al\r\ndurum: bekliyor # not\r\nson_tarih: 2026-12-20\r\netiket:\r\n  - ev\r\n---\r\nmetin\r\n';
  assert.equal(edited(hand, { status: 'done' }).text, hand.replace('durum: bekliyor # not', 'durum: done'));
  assert.equal(edited(hand, { due: '2027-01-01' }).text, hand.replace('2026-12-20', '2027-01-01'));
  assert.equal(edited('---\ntitle: x\n---\nmetin', { status: 'cancelled' }).text, '---\ntitle: x\nstatus: cancelled\n---\nmetin');
  assert.equal(edited('yalnız metin', { status: 'done' }).text, '---\nstatus: done\n---\n\nyalnız metin');
});

test('refused, not guessed: a strict task with no evidence, a header that cannot be read or says a thing twice', () => {
  assert.deepEqual(editTask('---\n{"status": "active", "completion_contract": "strict"}\n---\n', { status: 'done' }, TODAY), { refused: 'strict' });
  assert.ok('text' in editTask('---\n{"status": "active", "completion_contract": "strict"}\n---\n', { due: '2027-01-01' }, TODAY));
  assert.deepEqual(editTask('---\n{"status": \n---\n', { status: 'done' }, TODAY), { refused: 'unreadable' });
  assert.deepEqual(editTask('---\n{"status": "active", "status": "done"}\n---\n', { status: 'done' }, TODAY), { refused: 'unreadable' });
  assert.deepEqual(editTask('---\nstatus: active\n', { status: 'done' }, TODAY), { refused: 'unreadable' });
});

test('whose task it is: an AI tool’s by the name it signs with; anyone else’s, or no one’s, the person’s', () => {
  const owned = (owner: string | null) => isMine({ path: 'p', title: 't', status: 'open', due: null, priority: null, next: null, project: null, owner });
  assert.deepEqual(['tolga', null, 'Ayşe', 'claude-code', 'Claude Code', 'PYN', 'hermes'].map(owned), [true, true, true, false, false, false, false]);
});

test('a day after another, over the end of a month and a year', () => {
  assert.equal(dayAfter(new Date(2026, 11, 31, 23, 50), 1), '2027-01-01');
  assert.equal(dayAfter(new Date(2026, 11, 22), 30), '2027-01-21');
});
