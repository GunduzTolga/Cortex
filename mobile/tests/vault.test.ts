import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { TreeEntry } from '../src/lib/github';
import { keptOf, NOTE_LIMIT, plan, reread, wanted } from '../src/lib/vaultPlan';

const entry = (path: string, sha = 's', size = 10): TreeEntry => ({ path, sha, size }) as TreeEntry;

test('only notes, outside tool and hidden folders, under the size limit', () => {
  assert.equal(wanted(entry('a/b.md')), true);
  assert.equal(wanted(entry('a/b.png')), false);
  assert.equal(wanted(entry('.obsidian/x.md')), false);
  assert.equal(wanted(entry('.claude/skills/x.md')), false);
  assert.equal(wanted(entry('a/.yakala-tmp.md')), false);
  assert.equal(wanted(entry('a/b.md', 's', NOTE_LIMIT + 1)), false);
});

test('fetches the new and changed notes, drops the gone ones', () => {
  const kept = {
    'a.md': { sha: '1', private: false, title: 'a', untrusted: false },
    'b.md': { sha: '2', private: true, title: '', untrusted: false },
    'gone.md': { sha: '3', private: false, title: 'g', untrusted: false },
  };
  const result = plan(kept, [entry('a.md', '1'), entry('b.md', '9'), entry('new.md', '4'), entry('pic.png', '5')]);
  assert.deepEqual(
    result.fetch.map((one) => one.path),
    ['b.md', 'new.md'],
  );
  assert.deepEqual(result.drop, ['gone.md']);
  const cut = plan(kept, [entry('a.md', '1'), entry('new.md', '4')], false);
  assert.deepEqual([cut.fetch.map((one) => one.path), cut.drop], [['new.md'], []], 'a list GitHub cut short does not say what is gone');
});

test('notes an earlier version read are read again: a private one goes, a title is found, a missing text is fetched anew', async () => {
  const old = (title: string, hidden = false) => ({ sha: 's', private: hidden, title, untrusted: false });
  const texts: Record<string, string> = {
    'notes/ozel.md': '---\n{"title": "Özel", "visibility": "private"}\n---\nmetin',
    'tasks/is.md': '---\n{"title": "Bir iş", "status": "done"}\n---\nmetin',
  };
  const { notes, hide } = await reread(
    { 'notes/ozel.md': old('ozel'), 'tasks/is.md': old('is'), 'notes/eski.md': old('', true), 'notes/yok.md': old('yok') },
    (path) => Promise.resolve(texts[path]),
  );
  assert.deepEqual(hide, ['notes/ozel.md']);
  assert.deepEqual(notes['notes/ozel.md'], { sha: 's', private: true, title: '', untrusted: false });
  assert.equal(notes['tasks/is.md'].title, 'Bir iş');
  assert.equal(notes['notes/eski.md'].private, true);
  assert.equal('notes/yok.md' in notes, false);
  assert.deepEqual(keptOf('a.md', '1', 'metin'), { sha: '1', private: false, title: 'a', untrusted: false });
});
