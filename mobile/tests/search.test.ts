import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fold, queryWords, search, type Searchable } from '../src/lib/search';

const note = (path: string, title: string, text: string, untrusted = false): Searchable => ({ path, title, text, untrusted });

const notes = [
  note('proje/Toplantı.md', 'Toplantı', 'Pazartesi toplantısında bütçe konuşuldu.'),
  note('proje/Bütçe.md', 'Bütçe 2027', 'Gelir ve gider planı. Toplantı yok.'),
  note('📥 000-Inbox/Yakala/web.md', 'Web kesiti', 'Şirket bütçesi hakkında bir yazı', true),
  note('kisisel/Kitap.md', 'Okuma listesi', 'Romanlar'),
];

test('folds Turkish letters', () => {
  assert.equal(fold('İSTANBUL Işık Çağrı Şöğüt'), 'istanbul isik cagri sogut');
});

test('drops the common words of a question', () => {
  assert.deepEqual(queryWords('bütçe hakkında ne biliyoruz?'), ['butce']);
  assert.deepEqual(queryWords('ne'), ['ne']);
});

test('finds a word with Turkish suffixes, title weighing more', () => {
  const hits = search(notes, 'bütçeler');
  assert.deepEqual(
    hits.map((hit) => hit.path),
    ['proje/Bütçe.md', 'proje/Toplantı.md', '📥 000-Inbox/Yakala/web.md'],
  );
  assert.equal(hits[2].untrusted, true);
  assert.match(hits[1].snippet, /bütçe/);
});

test('every word found ranks above one word found often', () => {
  const hits = search(notes, 'toplantı bütçe');
  assert.equal(hits[0].path, 'proje/Toplantı.md');
});

test('nothing for an empty query or no match', () => {
  assert.deepEqual(search(notes, '  '), []);
  assert.deepEqual(search(notes, 'uzay'), []);
});

test('snippets read as text: no headings, links or emphasis marks', async () => {
  const { plainText } = await import('../src/lib/search');
  assert.equal(plainText('---\ntitle: x\n---\n# Başlık\n\n**Kalın** [[Not|takma]] [[Düz]] [site](https://a.b) `kod`'), 'Başlık Kalın takma Düz site kod');
});
