import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { GROUPS } from '../src/lib/esanlam';
import { search, synonyms, type Searchable } from '../src/lib/search';

const note = (p: string, title: string, text: string): Searchable => ({ path: p, title, text, untrusted: false });

test("the phone's groups are the engine's groups", () => {
  // The tests run from mobile/ (npm test); the engine's list is two folders up from the tests' bundle dir.
  const engine = fs.readFileSync(path.resolve('..', 'template/.claude/scripts/beyin_v3_esanlam.py'), 'utf8');
  const groups = engine.split('GROUPS = """')[1].split('""".strip()')[0].trim();
  assert.equal(GROUPS, groups);
});

test('a question word finds a note that uses another word of its group', () => {
  const notes = [note('is/Teklif.md', 'Asya Yemek teklifi', 'Fiyat 45.000 TL, iki faz.'), note('is/Kira.md', 'Ev', 'Kira ödemesi her ayın beşi.')];
  const hits = search(notes, 'ne kadar para istemiştik').map((hit) => hit.path);
  assert.equal(hits[0], 'is/Teklif.md');
  assert.deepEqual(search(notes, 'uzay').map((hit) => hit.path), []);
});

test('the word itself ranks above its synonym', () => {
  const notes = [note('a.md', 'Maliyet', 'maliyet tablosu'), note('b.md', 'Fiyat', 'fiyat listesi')];
  assert.deepEqual(search(notes, 'fiyat').map((hit) => hit.path), ['b.md', 'a.md']);
  assert.deepEqual(search(notes, 'ücret').map((hit) => hit.path).sort(), ['a.md', 'b.md']);
});

test('an inflected question word finds its group, a short synonym does not catch other words', () => {
  assert.ok(synonyms('toplantilari').includes('meeting'));
  const notes = [note('a.md', 'Evet', 'evet dedim'), note('b.md', 'Konut', 'konut kredisi')];
  assert.deepEqual(search(notes, 'house').map((hit) => hit.path), ['b.md']);
});
