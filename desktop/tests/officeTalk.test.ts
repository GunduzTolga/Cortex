import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { keptPrivate, linesOf, officeTalk, pieceOf, scenePrompt, talkModels } from '../electron/services/officeTalk';
import { updateSettings } from '../electron/services/settings';
import { talkPrefsOf } from '../shared/office';

/**
 * The office's live conversations (electron/services/officeTalk.ts): the model chosen in the
 * office's settings writes a short scene about the notes worked on last. LM Studio is stood in
 * for by a server that answers as it does.
 */

const cast = [
  { id: 'defne', name: 'Defne', role: 'Kıdemli yazar', bio: 'Dipnotsuz metin teslim etmez.' },
  { id: 'baran', name: 'Baran', role: 'Mühendis', bio: 'Çalışıyorsa dokunmaz.' },
  { id: 'pyn', name: 'Pyn', role: 'Patron', bio: 'Hmm.' },
];

test('the live conversations’ choice is read back as one of its choices, or its default', () => {
  assert.deepEqual(talkPrefsOf({ live: true, tool: 'ollama', model: 'qwen3.6:27b', every: 30 }), { live: true, tool: 'ollama', model: 'qwen3.6:27b', every: 30 });
  assert.deepEqual(talkPrefsOf({ live: 'yes', tool: 'gpt', model: '', every: 7, followClock: false }), { live: false, tool: null, model: null, every: 20 });
  assert.deepEqual(talkPrefsOf(null), { live: false, tool: null, model: null, every: 20 });
});

test('a scene is read from the JSON a model wrote, its thinking and anyone outside the cast left out', () => {
  const answer = '<think>önce düşüneyim</think>\n```json\n{"lines":[{"who":"defne","text":"«Proje planı» dipnot istiyor."},{"who":"Baran","text":"Çalışıyorsa dokunma."},{"who":"zeynep","text":"Ben kimim?"}]}\n```';
  assert.deepEqual(linesOf(answer, cast), [
    { who: 'defne', text: '«Proje planı» dipnot istiyor.' },
    { who: 'baran', text: 'Çalışıyorsa dokunma.' },
  ]);
});

test('a model that wrote a script instead of JSON is read too', () => {
  assert.deepEqual(linesOf('Defne: Tolga Bey yeni not attı.\n**Pyn**: Hmm.\nAnlatıcı: sahne biter.', cast), [
    { who: 'defne', text: 'Tolga Bey yeni not attı.' },
    { who: 'pyn', text: 'Hmm.' },
  ]);
  assert.deepEqual(linesOf('Bugün hava güzel.', cast), []);
});

// From AvenoxBeyin 3.19.0 (#963), MIT License, Copyright (c) 2026 Avenox: the engine's privacy rule.
test('a note is kept private as the engine reads it: any case, a private or gizli flag, a private tag', () => {
  const note = (header: string) => `---\n${header}\n---\nBody.\n`;
  const kept = [
    'visibility: private', 'Visibility: private', 'VISIBILITY: Private', 'visibility: " PRIVATE "', 'VİSİBİLİTY: PRİVATE',
    '{"Visibility": "Private"}',
    // A value the engine does not know, or none, is not an open note.
    'visibility: secret', 'visibility: gizli', 'visibility:', 'visibility: 5', 'visibility: [internal]',
    // Two keys that disagree.
    'visibility: internal\nVisibility: private', 'visibility: public\nVISIBILITY: internal',
    // A flag on unless it is an explicit no.
    'private: true', 'Private: yes', 'private: 1', 'private: on', 'private: "true"', 'private: []', 'gizli: evet', 'GİZLİ: EVET',
    'özel: true', 'Özel: evet', 'ozel: 1', 'tags: [özel]', 'tags: "#özel"', 'tags: özel/aile', 'görünürlük: gizli', 'Görünürlük: Özel', 'trusted: no', 'Trust: Untrusted',
    'gızlı: doğru', 'gizli: x', 'visibility: internal\nprivate: true', 'visibility: public\ngizli: evet',
    // Tags, with or without #, and below private/ or gizli/.
    'tags: [private]', 'tags: [work, Private]', 'tags: ["#gizli"]', 'tags: [private/banka]', 'tag: "#gizli/finans"',
    'tags: private', 'Tags: work, gizli', 'tags:\n  - work\n  - private', '{"tags": ["#private"]}',
    // A header the office cannot read may be one that says private; two equal keys are one.
    'tags: [unclosed', 'visibility: internal\nvisibility: private',
    'untrusted: true', 'trust: untrusted', 'kaynak_guveni: guvenilmeyen',
  ];
  for (const header of kept) assert.equal(keptPrivate(note(header)), true, header);
  const open = [
    '', 'title: Plan', 'visibility: internal', 'Visibility: Internal', 'visibility: public', 'VISIBILITY: PUBLIC',
    'private: false', 'private: no', 'Private: off', 'private: 0', 'private:', 'gizli: hayır', 'gizli: HAYIR', 'Gizli: yok',
    'özel: hayır', 'özel:', 'görünürlük: herkes', 'tags: [özellik]', 'trusted: true',
    'gizli: yanlış', 'GİZLİ: YANLIŞ', 'gizli: "no"', 'private: n',
    'tags: [private-equity, privacy, notes/private]', 'tags: [gizlilik, gizli-degil-ama]', 'tags: work',
    // Nested under another key, `private: true` is about a repository, not the note.
    'github:\n  repo: acme/site\n  private: true', 'meta:\n  visibility: private',
  ];
  for (const header of open) assert.equal(keptPrivate(note(header)), false, header);
  assert.equal(keptPrivate('No properties at all.\n'), false);
});

test('a note goes as a short plain piece: no properties, no Markdown marks', () => {
  assert.equal(pieceOf('---\ntags: [plan]\n---\n# Plan\n\nSee [[Health]] and **bold**.\n'), 'Plan See Health and bold.');
  assert.ok(pieceOf('x'.repeat(500)).length <= 221);
});

test('the model is told the cast, the notes by title and how the person is addressed', () => {
  const { system, user } = scenePrompt(cast, [{ title: 'Proje planı', piece: 'üçüncü madde' }], 'Tolga Bey', 'tr');
  assert.ok(system.includes('"Tolga Bey"'));
  assert.ok(system.includes('JSON'));
  assert.ok(user.includes('defne · Defne (Kıdemli yazar)'));
  assert.ok(user.includes('«Proje planı» — üçüncü madde'));
  assert.ok(scenePrompt(cast, [], null, 'en').user.includes('No notes worked on yet'));
});

test('LM Studio writes the scene with the model chosen, about the vault’s last notes', async () => {
  // By the real path the disk gives, as the app keeps a chosen vault: on Windows the temporary folder
  // can come by its 8.3 short name, which the vault's reader takes for a link and does not read.
  const vault = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'kasa-ofis-')));
  fs.writeFileSync(path.join(vault, 'Proje planı.md'), '# Plan\n\nÜçüncü madde havada kaldı.\n');
  // Caught from the clipboard and marked private by the engine: newer, and never sent.
  fs.mkdirSync(path.join(vault, '📥 000-Inbox', 'Yakala'), { recursive: true });
  fs.writeFileSync(path.join(vault, '📥 000-Inbox', 'Yakala', '2026-10-22-iban.md'), '---\ntur: yakala\nvisibility: private\n---\n# TR12 0006 IBAN\n');
  fs.writeFileSync(path.join(vault, 'Gizli.md'), '---\nvisibility: private\n---\nŞifre: hunter2\n');
  fs.writeFileSync(path.join(vault, 'Forward.md'), '---\nkaynak_guveni: guvenilmeyen\n---\nGelen ileti.\n');
  // Private as Obsidian users write it, and as the engine and the phone read it.
  fs.writeFileSync(path.join(vault, 'Kasa.md'), '---\nVisibility: Private\n---\nKasa kodu 4711.\n');
  fs.writeFileSync(path.join(vault, 'Banka.md'), '---\ngizli: evet\n---\nBanka şubesi.\n');
  fs.writeFileSync(path.join(vault, 'Sağlık.md'), '---\ntags: [iş, private/sağlık]\n---\nTahlil sonucu.\n');
  fs.mkdirSync(path.join(vault, 'receipts'));
  fs.writeFileSync(path.join(vault, 'receipts', 'abc.md'), '---\n{"kind": "receipt"}\n---\nMakbuz.\n');
  updateSettings((settings) => {
    settings.vault = vault;
    settings.userName = 'Tolga Bey';
  });
  const asked: Array<{ model: string; messages: Array<{ role: string; content: string }> }> = [];
  const server = http.createServer((request, response) => {
    let body = '';
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      response.writeHead(200, { 'content-type': 'application/json' });
      if (request.url === '/api/v0/models') {
        response.end(JSON.stringify({ data: [{ id: 'qwen3-8b', type: 'llm', state: 'loaded' }, { id: 'gemma-3-4b', type: 'llm', state: 'not-loaded' }] }));
        return;
      }
      asked.push(JSON.parse(body));
      response.end(JSON.stringify({ choices: [{ message: { content: '{"lines":[{"who":"defne","text":"«Proje planı» dipnot ister, Tolga Bey."},{"who":"pyn","text":"Hmm."}]}' } }] }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.CORTEX_TEST_LMSTUDIO = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  try {
    assert.deepEqual(await talkModels('lmstudio'), { models: ['qwen3-8b', 'gemma-3-4b'], loaded: ['qwen3-8b'] }, 'the loaded model first');
    const lines = await officeTalk({ tool: 'lmstudio', model: 'gemma-3-4b', cast, language: 'tr' });
    assert.deepEqual(lines, [
      { who: 'defne', text: '«Proje planı» dipnot ister, Tolga Bey.' },
      { who: 'pyn', text: 'Hmm.' },
    ]);
    assert.equal(asked[0].model, 'gemma-3-4b', 'the model chosen, not the loaded one');
    const prompt = asked[0].messages.map((one) => one.content).join('\n');
    assert.ok(prompt.includes('«Proje planı» — Plan Üçüncü madde havada kaldı.'));
    assert.ok(!prompt.includes('Makbuz'), 'what Cortex’s engine keeps does not go');
    for (const kept of ['IBAN', 'iban', 'hunter2', 'Gizli', 'Forward', 'Gelen ileti', 'Kasa', '4711', 'Banka', 'Sağlık', 'Tahlil'])
      assert.ok(!prompt.includes(kept), `nothing private, caught or untrusted goes: ${kept}`);
    await officeTalk({ tool: 'lmstudio', model: 'yok-boyle-bir-model', cast, language: 'tr' });
    assert.equal(asked[1].model, 'qwen3-8b', 'a model the server no longer has: the loaded one');
    await assert.rejects(officeTalk({ tool: 'codex', model: null, cast, language: 'tr' }));
    await assert.rejects(officeTalk({ tool: 'lmstudio', model: null, cast: cast.slice(0, 1), language: 'tr' }));
    assert.equal((asked[0] as { reasoning_effort?: string }).reasoning_effort, 'none', 'a short scene needs no thinking');
  } finally {
    delete process.env.CORTEX_TEST_LMSTUDIO;
    server.close();
  }
});

test('a thinking model that spent its budget on thought is asked once more, with room to answer', async () => {
  const vault = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'kasa-dusunen-')));
  fs.writeFileSync(path.join(vault, 'Plan.md'), '# Plan\n\nHedefler.\n');
  updateSettings((settings) => {
    settings.vault = vault;
  });
  const asked: Array<{ max_tokens?: number; reasoning_effort?: string }> = [];
  const server = http.createServer((request, response) => {
    let body = '';
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      response.writeHead(200, { 'content-type': 'application/json' });
      if (request.url === '/api/v0/models') {
        response.end(JSON.stringify({ data: [{ id: 'qwen3.5-9b', type: 'vlm', state: 'loaded' }] }));
        return;
      }
      const one = JSON.parse(body) as { max_tokens?: number; reasoning_effort?: string };
      asked.push(one);
      // A server that ignores "no thinking": the first budget all thought, the larger one enough to answer.
      const content = (one.max_tokens ?? 0) > 700 ? '{"lines":[{"who":"defne","text":"Plan hazır."},{"who":"pyn","text":"Hmm."}]}' : '';
      response.end(JSON.stringify({ choices: [{ message: { content, reasoning_content: 'Thinking Process: ...' }, finish_reason: content ? 'stop' : 'length' }] }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.CORTEX_TEST_LMSTUDIO = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  try {
    const lines = await officeTalk({ tool: 'lmstudio', model: null, cast, language: 'tr' });
    assert.deepEqual(lines.map((one) => one.who), ['defne', 'pyn']);
    assert.deepEqual(asked.map((one) => [one.reasoning_effort ?? null, one.max_tokens]), [['none', 700], [null, 3000]]);
  } finally {
    delete process.env.CORTEX_TEST_LMSTUDIO;
    server.close();
  }
});
