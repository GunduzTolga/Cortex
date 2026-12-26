import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cleanQueryUrls, fold, queryWords, search, type Searchable } from '../src/lib/search';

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

test('a pasted link counts only by its meaningful parts (engine _clean_query_urls)', () => {
  const cases: Array<[string, string[]]> = [
    ['https://www.bbc.co.uk/news', ['bbc', 'news']],
    ['foo.com.tr', ['foo']],
    ['http://192.168.1.5:8080/x', []],
    ['http://localhost:3000', ['localhost']],
    ['api.fxtwitter.com', ['api', 'fxtwitter']],
    ['www.example.de', ['example']],
  ];
  for (const [query, expected] of cases) assert.deepEqual(queryWords(query), expected, query);
  assert.equal(cleanQueryUrls('Kombi config.json main.py README.md notes.yaml site.de'), 'Kombi config.json main.py README.md notes.yaml site.de');
  assert.equal(cleanQueryUrls('ali@example.com'), 'ali@example.com');
  assert.equal(cleanQueryUrls('https://user@example.com/path'), 'example /path');
  assert.equal(cleanQueryUrls('(https://example.com)'), '(example )');
  assert.equal(cleanQueryUrls('x, example.com, y'), 'x, example , y');
});

test('a link in the question does not bring every note with a link', () => {
  const linked = [
    note('a.md', 'Commit notları', 'Bilgisayar ve commit kuralları https://example.com/x'),
    note('b.md', 'Fxtwitter', 'Api fxtwitter status paylaşımı'),
  ];
  assert.deepEqual(search(linked, 'https://api.fxtwitter.com/user/status/1').map((hit) => hit.path), ['b.md']);
});

test("an ending after an apostrophe belongs to the name: Mustafa'nın does not find Ayşe'nin (engine _APOSTROPHE_SUFFIX)", () => {
  const people = [
    note('kisiler/Mustafa.md', 'Mustafa', 'Mustafa salı günü gelecek.'),
    note('kisiler/Ayşe.md', 'Ayşe', "Ayşe'nin listesi hazır."),
    note('kitap.md', 'Kitap', "O'Reilly kitabı masada."),
  ];
  for (const query of ["Mustafa'nın", 'Mustafa’nın', "MUSTAFA'NIN"]) assert.deepEqual(search(people, query).map((hit) => hit.path), ['kisiler/Mustafa.md'], query);
  assert.deepEqual(search(people, 'reilly').map((hit) => hit.path), ['kitap.md']);
  assert.deepEqual(queryWords("Kaya'dakiler X'in O'Reilly"), ['kaya', 'reilly']);
});
