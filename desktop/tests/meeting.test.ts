import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { app } from 'electron';
import * as meeting from '../electron/services/meeting';
import { readSettings, updateSettings } from '../electron/services/settings';
import { clockOf, meetingPrefsOf, type MeetingSide, type MeetingStatus } from '../shared/meeting';
import { writerOf } from '../src/meeting/meetingStore';

/**
 * A meeting written down (electron/services/meeting.ts), from its first sound to the note in the vault. The voice
 * helper is a stand-in (tests/fixtures/fake-meeting-helper.mjs), the sound the test's own and LM Studio a server that
 * answers as it does; the note is made and written by the engine itself (template/.claude/scripts/beyin_v3_toplanti.py).
 */

const HELPER = path.resolve('tests/fixtures/fake-meeting-helper.mjs');
const SCRIPTS = path.resolve('..', 'template', '.claude', 'scripts');
const ENGINE = `import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, ${JSON.stringify(SCRIPTS)})
import beyin_v3_toplanti
here = Path(__file__).resolve().parent
assert sys.argv[1] == 'toplanti'
sys.exit(beyin_v3_toplanti.main(sys.argv[2:], vault=here, state=here.parent / 'durum'))
`;
const ANSWER = JSON.stringify({
  baslik: 'Şube açılışı',
  ozet: 'Açılış tarihi konuşuldu.',
  kararlar: [{ metin: 'Açılış 5 Ocak’ta.', satir: [1] }],
  isler: [{ kim: 'Deniz', is: 'Belediyeyi ara', son_tarih: null, satir: [2] }, { kim: 'Karşı taraf', is: 'Tabelayı sipariş et', satir: [1] }],
  acik: [],
});

let seen: MeetingStatus[] = [];
let holds: boolean[] = [];
/** The recording window, played by the test. */
const sound = {
  from: null as { microphone: string | null; system: boolean } | null,
  give: (_side: MeetingSide, _samples: Float32Array): void => undefined,
  fail: (_side: MeetingSide, _why: string): void => undefined,
  asked: [] as MeetingSide[],
  start(from: { microphone: string | null; system: boolean }, give: typeof sound.give, fail: typeof sound.fail) {
    Object.assign(sound, { from, give, fail });
  },
  again: (side: MeetingSide) => void sound.asked.push(side),
  stop() {
    sound.from = null;
  },
};

function begin(env: Record<string, string> = {}, prefs: object = { tool: 'lmstudio' }, name = 'Açılış'): { vault: string; log: () => Array<Record<string, unknown>> } {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'toplanti-')));
  const vault = path.join(root, 'kasa');
  fs.mkdirSync(vault);
  fs.writeFileSync(path.join(vault, 'beyin.py'), ENGINE);
  fs.writeFileSync(path.join(vault, '.beyin-version'), '1.0.74\n');
  meeting.forgetMeeting();
  fs.rmSync(path.join(app.getPath('userData'), 'toplanti'), { recursive: true, force: true });
  updateSettings((settings) => Object.assign(settings, { vault, language: 'tr', userName: 'Deniz' }));
  seen = [];
  holds = [];
  meeting.onMeeting((status) => seen.push(status), () => undefined, (on) => holds.push(on));
  const file = path.join(root, 'yardimci.jsonl');
  meeting.startMeeting(name, prefs, () => ({ command: process.execPath, args: [HELPER], cwd: root, env: { ...process.env, FAKE_MEETING_LOG: file, ...env } }), sound);
  return { vault, log: () => (fs.existsSync(file) ? fs.readFileSync(file, 'utf8').trim().split('\n').map((line) => JSON.parse(line)) : []) };
}

async function until(what: string, holds_: () => boolean): Promise<void> {
  for (let n = 0; n < 1500; n += 1) {
    if (holds_()) return;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  assert.fail(`waited for: ${what}; now ${JSON.stringify(meeting.meetingStatus())}`);
}
const phase = (one: MeetingStatus['phase']) => until(one, () => meeting.meetingStatus().phase === one);
const piece = (level = 0.1) => new Float32Array(480).fill(level);
const kept = () => (fs.existsSync(path.join(app.getPath('userData'), 'toplanti')) ? fs.readdirSync(path.join(app.getPath('userData'), 'toplanti')) : []);

/** LM Studio with one model loaded, answering `answers` in turn, the last of them from then on; its questions. */
async function withModel(answers: string[], work: (questions: string[]) => Promise<void>): Promise<void> {
  const questions: string[] = [];
  const server = http.createServer((request, response) => {
    let body = '';
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      response.writeHead(200, { 'content-type': 'application/json' });
      if (request.url === '/api/v0/models') return response.end(JSON.stringify({ data: [{ id: 'qwen3-8b', type: 'llm', state: 'loaded', loaded_context_length: 32768 }] }));
      questions.push((JSON.parse(body) as { messages: Array<{ content: string }> }).messages[1].content);
      return response.end(JSON.stringify({ choices: [{ message: { content: answers[Math.min(questions.length, answers.length) - 1] } }] }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.CORTEX_TEST_LMSTUDIO = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  try {
    await work(questions);
  } finally {
    delete process.env.CORTEX_TEST_LMSTUDIO;
    server.closeAllConnections();
    server.close();
  }
}

test('both sides are heard, the note is shown first, and only what was ticked becomes a task', async () => {
  await withModel([ANSWER], async (questions) => {
    const { vault, log } = begin();
    await phase('recording');
    assert.deepEqual(sound.from, { microphone: 'Kulaklık', system: true }, 'from the microphone the voice setting names, and the computer');
    sound.give('other', piece());
    await until('a line of theirs', () => meeting.meetingStatus().lines === 1);
    sound.give('me', piece());
    await until('a line of the person', () => meeting.meetingStatus().lines === 2);
    assert.deepEqual(meeting.meetingStatus().last, { side: 'me', text: 'Ben yarın ararım.' });
    assert.ok(log().some((one) => one.kim === 'karsi' && one.ses === 480 && typeof one.an === 'number'));

    meeting.jotMeeting('- belediye?\n- tabela kimde');
    meeting.pauseMeeting();
    assert.equal(sound.from, null, 'paused, nothing is heard');
    const at = meeting.meetingStatus().seconds;
    await new Promise((resolve) => setTimeout(resolve, 60));
    assert.equal(meeting.meetingStatus().seconds, at, 'and its clock stands');
    meeting.resumeMeeting();
    assert.ok(sound.from);
    meeting.finishMeeting();
    assert.equal(meeting.inMeeting(), true, 'what waits is still being written');
    await phase('review');
    assert.deepEqual(holds, [true, false, true, false], 'the wake listener rests while it is recorded');
    assert.ok(log().some((one) => one.komut === 'dur') && log().some((one) => one.komut === 'bitir'));

    const { draft } = meeting.meetingStatus();
    assert.equal(questions.length, 1);
    assert.match(questions[0], /Deniz: Ben yarın ararım\./);
    assert.match(questions[0], /KİŞİNİN NOTLARI [0-9a-f]+\n- belediye\?\n- tabela kimde\n/, 'and what the person wrote themselves');
    assert.deepEqual(draft?.decisions.map((one) => one.text), ['Açılış 5 Ocak’ta.']);
    assert.deepEqual(draft?.tasks.map((one) => [one.who, one.text]), [['Deniz', 'Belediyeyi ara'], ['Karşı taraf', 'Tabelayı sipariş et']]);
    assert.ok(!fs.existsSync(path.join(vault, 'notes')), 'nothing is in the vault until the person says so');

    const saved = await meeting.saveMeeting({ name: 'Açılış', tasks: [0], transcript: true, isPrivate: false });
    assert.equal(saved.tasks, 1);
    const note = fs.readFileSync(path.join(vault, saved.path), 'utf8');
    assert.match(note, /- \*\*Karşı taraf:\*\* Tabelayı sipariş et/);
    assert.match(note, /## Notlarım\n\n- belediye\?\n- tabela kimde\n/);
    assert.deepEqual(fs.readdirSync(path.join(vault, 'tasks')), ['belediyeyi-ara.md']);
    assert.equal(fs.readdirSync(path.join(vault, 'notes', 'toplantilar')).length, 2, 'the note and its transcript');
    assert.deepEqual([meeting.meetingStatus().phase, kept()], ['off', []], 'nothing of it is left in the app');
  });
});

test('a helper that stops by itself is started again, and the meeting goes on', async () => {
  const { vault, log } = begin({ FAKE_MEETING_FAIL: 'once' }, { tool: null });
  await phase('recording');
  sound.give('me', piece());
  await until('started again', () => log().filter((one) => one.basladi).length === 2);
  assert.equal(meeting.meetingStatus().phase, 'recording');
  await until('heard again', () => {
    sound.give('me', piece());
    return meeting.meetingStatus().lines === 1;
  });
  meeting.finishMeeting();
  await phase('review');
  assert.equal(meeting.meetingStatus().draft, null, 'no model was asked for');
  const saved = await meeting.saveMeeting({ name: '', tasks: [], transcript: true, isPrivate: true });
  const words = fs.readFileSync(path.join(vault, saved.path), 'utf8');
  assert.match(words, /Ben yarın ararım/);
  assert.match(words, /yazıya dökülemedi/, 'the moment it was gone is in the transcript');
  assert.match(words, /"visibility": "private"/);
});

test('a source that stops is said and asked for again; it is no end of the meeting', async (t) => {
  begin();
  await phase('recording');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  sound.asked.length = 0;
  sound.fail('other', 'bilgisayarın sesi kesildi');
  assert.match(meeting.meetingStatus().silent.other ?? '', /yeniden deneniyor/);
  t.mock.timers.tick(5_000);
  t.mock.timers.reset();
  assert.deepEqual(sound.asked, ['other']);
  sound.give('other', piece());
  assert.deepEqual(meeting.meetingStatus().silent, {}, 'back, it is not said any more');
  meeting.discardMeeting();
  assert.deepEqual([meeting.meetingStatus().phase, kept()], ['off', []]);
});

test('a model that cannot be asked loses nothing: the words are there, and it is asked again', async () => {
  process.env.CORTEX_TEST_LMSTUDIO = 'http://127.0.0.1:9';
  begin();
  await phase('recording');
  sound.give('other', piece());
  await until('a line', () => meeting.meetingStatus().lines === 1);
  meeting.finishMeeting();
  await phase('review');
  assert.ok(meeting.meetingStatus().trouble);
  assert.equal(meeting.meetingStatus().lines, 1);
  await withModel(['anlamadım', ANSWER.replaceAll('[2]', '[1]')], async (questions) => {
    meeting.noteMeeting('lmstudio', null);
    await until('the note', () => meeting.meetingStatus().phase === 'review' && meeting.meetingStatus().draft !== null);
    assert.equal(questions.length, 2, 'an answer that is no note is asked for once more');
    assert.equal(meeting.meetingStatus().trouble, null);
  });
  meeting.discardMeeting();
});

test('closed in the middle, what was written is offered at the next start, in the vault it was in', async () => {
  begin({}, { tool: null });
  await phase('recording');
  sound.give('other', piece());
  await until('a line', () => meeting.meetingStatus().lines === 1);
  meeting.jotMeeting('ilk');
  meeting.jotMeeting('son hâli');
  meeting.forgetMeeting(); // as a start after closing
  const [left] = meeting.meetingStatus().unfinished;
  assert.deepEqual([left.name, left.lines], ['Açılış', 1]);
  const { vault } = readSettings();
  updateSettings((settings) => Object.assign(settings, { vault: os.tmpdir() }));
  assert.deepEqual(meeting.meetingStatus().unfinished, [], 'another vault is not told of it');
  updateSettings((settings) => Object.assign(settings, { vault }));
  meeting.takeUpMeeting(left.id, null, null);
  await phase('review');
  assert.deepEqual([meeting.meetingStatus().lines, meeting.meetingStatus().notes], [1, 'son hâli']);
  meeting.discardMeeting();
  assert.deepEqual(kept(), []);
  assert.throws(() => meeting.takeUpMeeting('../../settings', null, null), /artık yok/);
});

test('one that cannot begin says why and leaves nothing behind', async () => {
  begin({ FAKE_MEETING_FAIL: 'model' });
  await until('why', () => meeting.meetingStatus().trouble !== null);
  assert.deepEqual([meeting.meetingStatus().phase, meeting.meetingStatus().trouble, kept()], ['off', 'Ekran kartının belleği yetmedi.', []]);
  begin({ FAKE_MEETING_FAIL: 'old' });
  await until('why', () => meeting.meetingStatus().trouble !== null);
  assert.match(meeting.meetingStatus().trouble ?? '', /güncelle/);
  meeting.discardMeeting();
  assert.equal(meeting.meetingStatus().trouble, null);
  assert.throws(() => meeting.startMeeting('', {}, () => null, sound), /Sesle yazma/);
  assert.equal(meeting.meetingStatus().phase, 'off');
});

test('nobody spoke: said, with nothing to save', async () => {
  begin();
  await phase('recording');
  meeting.finishMeeting();
  await phase('review');
  assert.deepEqual([meeting.meetingStatus().lines, meeting.meetingStatus().draft], [0, null]);
  assert.match(meeting.meetingStatus().trouble ?? '', /konuşma duyulmadı/);
  meeting.discardMeeting();
});

test('the choices are read as what they can be, and who writes is the one that is ready', () => {
  assert.deepEqual(meetingPrefsOf({ system: 'x', transcript: false, tool: 'rm', model: 3 }), { system: true, transcript: false, tool: null, model: null });
  assert.equal(writerOf(meetingPrefsOf({}), false, ['codex']), 'codex', 'the one there is writes, whichever it is');
  assert.equal(writerOf(meetingPrefsOf({ tool: 'opencode' }), false, ['ollama', 'claude', 'opencode']), 'opencode', 'of several, the one picked last');
  assert.equal(writerOf(meetingPrefsOf({ tool: 'opencode' }), false, ['ollama', 'claude']), 'ollama', 'gone since, one on this computer before the others');
  assert.equal(writerOf(meetingPrefsOf({ tool: 'claude' }), true, ['claude']), null, 'the words alone, where the person wants that');
  assert.equal(writerOf(meetingPrefsOf({}), false, []), null);
  assert.deepEqual([clockOf(7), clockOf(247.9), clockOf(3729)], ['0:07', '4:07', '1:02:09']);
});
