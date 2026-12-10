import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { TreeEntry } from '../src/lib/github';
import { NOTE_LIMIT, plan, wanted } from '../src/lib/vaultPlan';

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
});
