import assert from 'node:assert/strict';
import { test } from 'node:test';
import { frontText, isPrivate, isUntrusted, parseNote, titleOf } from '../src/lib/frontmatter';

const front = (text: string) => parseNote(`---\n${text}\n---\nbody`).front;

test('reads JSON values, quoted text, inline and dashed lists', () => {
  const parsed = parseNote('---\ntur: "yakala"\nbaslik: "Ali\'nin \\"notu\\""\ntags: [a, "b"]\nliste:\n  - x\n  - y\nsayi: 3\n---\n\n# Başlık\nmetin');
  assert.deepEqual(parsed.front, [
    ['tur', 'yakala'],
    ['baslik', 'Ali\'nin "notu"'],
    ['tags', ['a', 'b']],
    ['liste', ['x', 'y']],
    ['sayi', 3],
  ]);
  assert.equal(parsed.body, '# Başlık\nmetin');
  assert.equal(frontText(parsed.front, 'TUR'), 'yakala');
});

test('a note without frontmatter, or with an unclosed one, is all body', () => {
  assert.deepEqual(parseNote('merhaba').front, []);
  assert.deepEqual(parseNote('---\nvisibility: private\nno end').front, []);
});

test('private by visibility, in any case, and by an unknown visibility (fail closed)', () => {
  assert.equal(isPrivate(front('visibility: private')), true);
  assert.equal(isPrivate(front('Visibility: "PRIVATE"')), true);
  assert.equal(isPrivate(front('visibility: secret')), true);
  assert.equal(isPrivate(front('visibility: internal')), false);
  assert.equal(isPrivate(front('visibility: public')), false);
  assert.equal(isPrivate(front('title: x')), false);
});

test('private by a private/gizli flag unless it is an explicit no', () => {
  assert.equal(isPrivate(front('gizli: evet')), true);
  assert.equal(isPrivate(front('GİZLİ: true')), true);
  assert.equal(isPrivate(front('private: yes')), true);
  assert.equal(isPrivate(front('gizli: hayır')), false);
  assert.equal(isPrivate(front('private: false')), false);
  assert.equal(isPrivate(front('private: 0')), false);
});

test('the same answers as the engine (beyin_v3 effective_visibility) where the two had differed', () => {
  assert.equal(isPrivate(front('gizli: yanlış')), false, 'an explicit no in Turkish, ı and ş as written');
  assert.equal(isPrivate(front('GİZLİ: YANLIŞ')), false);
  assert.equal(isPrivate(front('private: []')), true, 'a value that is not a plain no keeps it private');
  assert.equal(isPrivate(front('visibility: [private]')), true, 'a visibility that is not text');
  assert.equal(isPrivate(front('visibility: 5')), true);
  assert.equal(isPrivate(front('visibility:')), true, 'an empty visibility');
  assert.equal(isPrivate(front('visibility: internal\nVisibility: public')), true, 'two spellings that disagree');
  assert.equal(isPrivate(front('visibility: internal\nVISIBILITY: Internal')), false, 'two that agree');
  assert.equal(isPrivate(front('tags: ["##gizli"]')), true, 'every # before a tag');
  assert.equal(isPrivate(front('tags: [3, proje]')), false, 'a tag that is not text is no tag');
});

test('private in the Turkish words too, as the engine reads them (beyin_v3 PRIVACY_ALIAS_KEYS, PRIVACY_TURKISH_VISIBILITY)', () => {
  for (const line of ['özel: true', 'ÖZEL: evet', 'ozel: 1', 'özel: çok gizli', 'tags: [özel]', 'tags: "#özel"', 'tag: Özel/aile', 'tags:\n  - ozel',
    'görünürlük: gizli', 'GÖRÜNÜRLÜK: Özel', 'gorunurluk: private', 'visibility: gizli', 'visibility: özel', 'visibility: internal\ngörünürlük: gizli',
    // A bare # begins a comment in YAML; the person who wrote it meant the tag, and the engine keeps such a note out.
    'tags: #özel', 'tags: [iş, #gizli]', 'tags:\n  - #özel/aile']) {
    assert.equal(isPrivate(front(line)), true, line);
  }
  for (const line of ['özel: hayır', 'özel: false', 'özel:', 'özel gün: 2027-05-01', 'tags: [özellik, özel-gün]', 'görünürlük: herkes', 'görünürlük: internal', 'title: Özel teklif']) {
    assert.equal(isPrivate(front(line)), false, line);
  }
  assert.equal(isPrivate(parseNote('---\n{"özel": true}\n---\nmetin').front), true);
});

test('a decomposed (macOS) spelling is the same word', () => {
  assert.equal(isPrivate(front('özel: true'.normalize('NFD'))), true);
  assert.equal(isPrivate(front('görünürlük: gizli'.normalize('NFD'))), true);
});

test('a note saved with a BOM (Notepad, PowerShell 5.1) keeps its frontmatter, so a private one stays private', () => {
  const parsed = parseNote('\uFEFF---\ngizli: evet\ntitle: Banka\n---\nmetin');
  assert.equal(isPrivate(parsed.front), true);
  assert.equal(frontText(parsed.front, 'title'), 'Banka');
});

test('the spellings the engine reads since 1.0.84 hide the note on the phone too', () => {
  // The engine's own list (tests/v3_privacy_spellings_test.py): a note it hides must not be on the phone.
  for (const line of ['etiketler: [özel]', 'Etiketler: [iş, Gizli]', 'etiket: gizli', 'etiketler:\n  - özel/aile', 'etiketler: #iş #özel',
    "tags: 'private', 'finans'", 'tags: "finans", "gizli"', 'tags: "iş #gizli"', 'tags:\n#iş #özel', 'tags:\n  #iş #özel', 'tags:\n#iş\n#özel',
    'tags:\n  - iş\n#özel', 'tags:\n\n  #gizli', 'title: Zirkon\netiketler:\n#özel\nproje: x',
    'meta: {"visibility": "private"}', 'meta: {"a": {"visibility": "gizli"}}', 'meta:\n  visibility: private', 'meta: [{"visibility": "private"}]']) {
    assert.equal(isPrivate(front(line)), true, line);
  }
  for (const line of ['etiketler: [iş, özellik]', 'tags:\n# özel olanlar aşağıda\n  - iş', 'tags:\n#iş #ev', 'etiketler:', "tags: 'iş', 'ev'",
    'repo: {"name": "x", "private": true}', 'repo: {"name": "x", "visibility": "public"}', 'repo:\n  visibility: public',
    'visibility: internal\nrepo: {"visibility": "private"}', 'repo:\n  visibility: private\nvisibility: public']) {
    assert.equal(isPrivate(front(line)), false, line);
  }
  assert.equal(isPrivate(parseNote('---\n{"meta": {"visibility": "private"}}\n---\nmetin').front), true);
  assert.equal(isPrivate(parseNote('---\n{"etiketler": ["özel"]}\n---\nmetin').front), true);
  // What follows the tags is still read: a comment among them ends nothing.
  assert.deepEqual(parseNote('---\ntags:\n#iş #ev\ntitle: Pano\n---\nx').front, [['tags', ''], ['title', 'Pano']]);
});

test('private by a private/gizli tag', () => {
  assert.equal(isPrivate(front('tags: [proje, gizli]')), true);
  assert.equal(isPrivate(front('tags:\n  - "#private"')), true);
  assert.equal(isPrivate(front('tags: [private/finans]')), true);
  assert.equal(isPrivate(front('tag: Gizli/aile')), true);
  assert.equal(isPrivate(front('tags: [privacy, gizlilik]')), false);
});

test('outside content: the inbox, an untrusted mark, a trust marker', () => {
  assert.equal(isUntrusted('📥 000-Inbox/Yakala/a.md', []), true);
  assert.equal(isUntrusted('notes/a.md', front('untrusted: true')), true);
  assert.equal(isUntrusted('notes/a.md', front('kaynak_guveni: guvenilmeyen')), true);
  assert.equal(isUntrusted('notes/a.md', front('trusted: false')), true);
  assert.equal(isUntrusted('notes/a.md', front('title: x')), false);
});

test('title: frontmatter, then the first heading, then the file name', () => {
  assert.equal(titleOf('a/b.md', parseNote('---\nbaslik: "Kart"\n---\n# Başka')), 'Kart');
  assert.equal(titleOf('a/b.md', parseNote('giriş\n# Başlık\n')), 'Başlık');
  assert.equal(titleOf('a/Toplantı.md', parseNote('metin')), 'Toplantı');
});

test('a header written as JSON, as the engine writes its tasks: read like any other', () => {
  const parsed = parseNote('---\n{\n  "title": "Budama, \\"liste\\" {1}",\n  "status": "done",\n  "revision": 5,\n  "tags": ["a", "b"],\n  "sources": [{"path": "x.md"}],\n  "due": null\n}\n---\n\nMetin');
  assert.equal(titleOf('tasks/x.md', parsed), 'Budama, "liste" {1}');
  assert.equal(frontText(parsed.front, 'status'), 'done');
  assert.deepEqual(parsed.front.map(([key]) => key), ['title', 'status', 'revision', 'tags', 'sources', 'due']);
  assert.deepEqual(parsed.front[3][1], ['a', 'b']);
  assert.deepEqual(parsed.front[4][1], ['{"path":"x.md"}']);
  assert.equal(parsed.body, 'Metin');
  assert.deepEqual(parseNote('---\n{}\n---\nmetin').front, []);
});

test('a private note written as JSON is private: its visibility, a flag, a tag, two that disagree, one unreadable', () => {
  const hidden = (json: string) => isPrivate(parseNote(`---\n${json}\n---\nmetin`).front);
  assert.equal(hidden('{"visibility": "private"}'), true);
  assert.equal(hidden('{"gizli": true}'), true);
  assert.equal(hidden('{"tags": ["ev", "gizli/finans"]}'), true);
  assert.equal(hidden('{"visibility": "private", "title": "x", "visibility": "internal"}'), true);
  assert.equal(hidden('{"visibility": "internal", '), true, 'not JSON: who may see it is not known');
  assert.equal(hidden('{"visibility": {"a": 1}}'), true);
  assert.equal(hidden('{"visibility": "internal", "note": "visibility: private"}'), false);
  assert.equal(hidden('{"visibility": "internal", "sources": [{"visibility": "private"}]}'), false, 'another note’s, not its own');
  assert.equal(hidden('{"sources": [{"visibility": "private"}]}'), true, 'it says none of its own: whose it is is not known');
});

test('outside content written as JSON is marked', () => {
  assert.equal(isUntrusted('notes/x.md', parseNote('---\n{"untrusted": true}\n---\nmetin').front), true);
});
