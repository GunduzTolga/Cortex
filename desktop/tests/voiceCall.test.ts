import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import type { ChatEvent } from '../shared/chat';
import { turkishOf } from '../shared/refusalsTr';
import { answerSince, callEventOf, heardNote, insists, saidAs, SpokenAnswer, spokenLine, spokenOver, type VoiceCallEvent } from '../shared/voiceCall';
import { type CallMicrophone, pcm16, soundLine, startVoiceCall, stopReason, VoiceCall, VoiceCallRefusal } from '../electron/services/voiceCall';

/**
 * The voice call (shared/voiceCall.ts): the helper's lines read as the call's events, the answer said a sentence at a
 * time with its markdown left to the screen, and the call's own side run against a stand-in helper
 * (tests/fixtures/fake-voice-helper.mjs) with the microphone played by the test.
 */

const HELPER = path.resolve('tests/fixtures/fake-voice-helper.mjs');
const SAID = { onScreen: 'Ayrıntılar ekranda.' };

/** An answer given in small pieces, as a CLI streams it: every sentence said, in order. */
function spoken(text: string, piece = 7): string[] {
  const answer = new SpokenAnswer(SAID);
  const out: string[] = [];
  for (let at = 0; at < text.length; at += piece) out.push(...answer.push(text.slice(at, at + piece)));
  out.push(...answer.end());
  return out;
}

test('the helper’s lines are the call’s events; the rest is passed over', () => {
  assert.deepEqual(callEventOf({ olay: 'yukleniyor' }), { type: 'loading' });
  assert.deepEqual(callEventOf({ olay: 'indiriliyor', mb: 120, toplam: 466 }), { type: 'downloading', mb: 120, total: 466 });
  assert.deepEqual(callEventOf({ olay: 'hazir', aciklama: 'small (işlemci)', mikrofon: 'Kulaklık' }), { type: 'ready', model: 'small (işlemci)', voices: [] });
  assert.deepEqual(callEventOf({ olay: 'hazir', aciklama: 'small', konusur: ['tr', 'de', 'en', 3] }), { type: 'ready', model: 'small', voices: ['tr', 'en'] });
  assert.deepEqual(callEventOf({ olay: 'dinliyor' }), { type: 'listening' });
  assert.deepEqual(callEventOf({ olay: 'seviye', deger: 1.7, konusma: true }), { type: 'level', level: 1, speech: true });
  assert.deepEqual(callEventOf({ olay: 'seviye', deger: 0.2, konusma: true, sustu: 0.4 }), { type: 'level', level: 0.2, speech: true, quiet: 0.4 });
  assert.deepEqual(callEventOf({ olay: 'duydu', tur: 2 }), { type: 'heard' });
  assert.deepEqual(callEventOf({ olay: 'metin', metin: '  Yarın hava nasıl? ', devam: false }), { type: 'said', text: 'Yarın hava nasıl?', more: false });
  assert.deepEqual(callEventOf({ olay: 'metin', metin: 'Birinci kısım', devam: true }), { type: 'said', text: 'Birinci kısım', more: true });
  assert.deepEqual(callEventOf({ olay: 'hata', neden: 'model', mesaj: 'Model açılamadı.' }), { type: 'ended', message: 'Model açılamadı.' });
  assert.deepEqual(callEventOf({ olay: 'ses_parcasi', no: 4, hz: 22050, ses: 'AAEA' }), { type: 'voice', number: 4, rate: 22050, samples: 'AAEA' });
  assert.deepEqual(callEventOf({ olay: 'soylendi', no: 4 }), { type: 'spoken', number: 4 });
  assert.deepEqual(callEventOf({ olay: 'soylenemedi', no: 5, mesaj: 'ses açılamadı' }), { type: 'voiceFailed', number: 5, message: 'ses açılamadı' });
  const broken = [
    { olay: 'ses_parcasi', no: '4', hz: 22050, ses: 'AAEA' },
    { olay: 'ses_parcasi', no: 4, hz: 0, ses: 'AAEA' },
    { olay: 'ses_parcasi', no: 4, hz: 22050 },
    { olay: 'soylendi', no: 1.5 },
    { olay: 'soylenemedi' },
  ];
  for (const other of [null, 'metin', [1], { olay: 'denetci' }, { olay: 'baska' }, ...broken]) assert.equal(callEventOf(other), null);
});

test('names the voice would misread are given to it as they are said, whole words only, in its language', () => {
  assert.equal(saidAs('Pyn’in notu Cortex’te; Claude ve Codex de bakar.', 'tr'), 'Payn’in notu Korteks’te; Klod ve Kodeks de bakar.');
  assert.equal(saidAs('PYN, cortex', 'tr'), 'Payn, Korteks');
  assert.equal(saidAs('Pynar ve Cortexler', 'tr'), 'Pynar ve Cortexler', 'not inside other words');
  assert.equal(saidAs('Pyn reads Cortex.', 'en'), 'Pine reads Cortex.');
});

test('the answer is said a sentence at a time, its markdown gone, as it comes', () => {
  assert.deepEqual(spoken('Tamam, bakıyorum. Yarın İstanbul’da **hava** güneşli; sıcaklık 3.5 derece artacak! Başka bir şey?'), [
    'Tamam, bakıyorum.',
    'Yarın İstanbul’da hava güneşli; sıcaklık 3.5 derece artacak!',
    'Başka bir şey?',
  ]);
  // The first sentence is given as soon as it ends, before the rest of its line is written.
  const answer = new SpokenAnswer(SAID);
  assert.deepEqual(answer.push('Bilet buldum. Fiyatı'), ['Bilet buldum.']);
  assert.deepEqual(answer.push(' 1.250 TL'), []);
  assert.deepEqual(answer.push(' civarında.\n'), ['Fiyatı 1.250 TL civarında.']);
  assert.deepEqual(answer.end(), []);
});

test('headings and items are sentences of their own; code and tables are left to the screen, said once', () => {
  const text = [
    '## Seçenekler',
    '',
    '1. Sabah uçuşu, 08:40',
    '- **Öğlen** uçuşu',
    '',
    '```bash',
    'rm -rf / # okunmaz',
    '```',
    '',
    '| Saat | Fiyat |',
    '| --- | --- |',
    '| 08:40 | 1250 |',
    '',
    'Hangisini istersin? [Ayrıntı](https://example.com/ucus) ve https://example.com/baska burada.',
  ].join('\n');
  assert.deepEqual(spoken(text, 5), ['Seçenekler.', 'Sabah uçuşu, 08:40.', 'Öğlen uçuşu.', 'Ayrıntılar ekranda.', 'Hangisini istersin?', 'Ayrıntı ve burada.']);
});

test('a line is said without its links’ addresses, its pictures, its marks', () => {
  assert.equal(spokenLine('Bak: [[Notlar/Proje Kartal|Kartal]] ve [[Günlük/2026-12-18]] 🙂'), 'Bak: Kartal ve 2026-12-18');
  assert.equal(spokenLine('![grafik](a.png) `npm test` çalıştı, <b>tamam</b> ~~değil~~'), 'npm test çalıştı, tamam değil');
  assert.equal(spokenLine('*önemli* ve _gerçekten_ önemli, ama dosya_adi.txt kalır'), 'önemli ve gerçekten önemli, ama dosya_adi.txt kalır');
});

test('a long sentence with no end is said in pieces; a sentence with no letters is not said', () => {
  const long = `${'kelime '.repeat(60)}son`;
  const said = spoken(long, 50);
  assert.ok(said.length >= 2 && said.every((one) => one.length <= 260), 'pieces of a readable length');
  assert.equal(said.join(' ').replace(/\s+/g, ' '), long);
  assert.deepEqual(spoken('... --- !!!'), []);
});

test('the answer to a spoken message is what came after it: its words, a card waited on, its end', () => {
  const events: ChatEvent[] = [
    { type: 'user', text: 'önceki', at: 1 },
    { type: 'text', id: 'a', text: 'Eski cevap.' },
    { type: 'done', reason: 'end_turn' },
    { type: 'user', text: 'bilet bak', at: 2, spoken: true },
  ];
  assert.deepEqual(answerSince(events, 3), { text: '', ended: false, asking: null, working: false, stepped: false });
  events.push({ type: 'text', id: 'b', text: 'Bakıyorum.' }, { type: 'tool', id: 't', title: 'Tarayıcı: aç' }, { type: 'text', id: 'b', text: ' Sitede.' });
  events.push({ type: 'permission', id: 'p1', title: 'Siparişi tamamla', kind: 'browser', paths: [], options: [] });
  assert.deepEqual(answerSince(events, 3), { text: 'Bakıyorum. Sitede.', ended: false, asking: 'p1', working: false, stepped: true });
  events.push({ type: 'answered', id: 'p1', option: 'allow' }, { type: 'text', id: 'c', text: 'Bitti.' }, { type: 'done', reason: 'end_turn' });
  assert.deepEqual(answerSince(events, 3), { text: 'Bakıyorum. Sitede.\n\nBitti.', ended: true, asking: null, working: false, stepped: false });
});

test('in the middle of a step that does something it is at work; a look at a note is not work, nor are words', () => {
  const step = (kind?: string): ChatEvent => ({ type: 'tool', id: 't', ...(kind ? { kind } : { status: 'completed' as const }) });
  const at = (...events: ChatEvent[]) => answerSince(events, 0);
  assert.equal(at(step('browser')).working, true);
  assert.equal(at(step('browser'), step()).working, true, 'a later word on the step names no kind: the first one holds');
  assert.equal(at(step('read'), step()).working, false);
  assert.equal(at(step('execute'), { type: 'text', id: 'a', text: 'Oldu.' }).working, false);
  assert.equal(at(step('edit'), { type: 'done', reason: 'end_turn' }).working, false);
  assert.equal(at({ type: 'text', id: 'a', text: 'Takvimine bakıyorum.' }, step('read')).stepped, true, 'its words are whole: said before the step');
});

test('what is said over Pyn: a cough, a nod, its echo, an order to stop, or a message', () => {
  const pyn = ['Yarın iki toplantın var.', 'İlki Payn’in dediği gibi sabah dokuzda, Kemal’le.'];
  const over = (heard: string, asked = false) => spokenOver(heard, pyn, asked);
  for (const heard of ['', ' … ', '?']) assert.equal(over(heard), 'nothing', heard);
  for (const heard of ['Hı hı.', 'Evet.', 'Tamam', 'AYNEN!', 'Hmm...', 'Anladım, Pyn.', 'okay']) assert.equal(over(heard), 'nod', heard);
  for (const heard of ['Dur!', 'Pyn, dur.', 'Tamam yeter.', 'Bir dakika.', 'Sus', 'Vazgeç.', 'Payn?', 'Yeter artık.', 'Tamam, bu kadar yeter.', 'Lütfen sus.', 'Stop.', 'That’s enough.']) assert.equal(over(heard), 'stop', heard);
  for (const heard of ['iki toplantın var', 'Sabah dokuzda Kemal’le', 'Yarın iki toplantı var ilki sabah']) assert.equal(over(heard), 'echo', heard);
  for (const heard of ['Öbür gün ne var?', 'Dokuzda.', 'Kemal kim?', 'Tamam, onu ertele.', 'Dur, onu alma.', 'Evet ama yarın olmaz.', 'On tane yeter.', 'Durum nedir?']) assert.equal(over(heard), 'words', heard);
  // Pyn asked: the same short words answer it.
  assert.equal(over('Evet.', true), 'words');
  assert.equal(over('Dur.', true), 'stop');
});

test('what cuts off even a step half done begins with a stop or a no', () => {
  for (const heard of ['Dur, onu alma.', 'Pyn hayır, öbürü.', 'Yanlış kişi!', 'Vazgeçtim, kapat.', 'Wait, not that one.', 'No, the other.']) assert.equal(insists(heard), true, heard);
  for (const heard of ['Bir de çay al.', 'Durumu yaz.', 'Yokuş aşağı', 'Notlara ekle', 'Kesin olsun']) assert.equal(insists(heard), false, heard);
});

test('the tool is told what of its last answer was heard', () => {
  assert.match(heardNote('Yarın iki  toplantın var.'), /what they heard of it ended with "Yarın iki toplantın var\."/);
  assert.match(heardNote(''), /heard none of it/);
  assert.ok(heardNote('a'.repeat(5_000)).length < 500);
});

test('sound goes to the helper as 16-bit samples, one line a piece', () => {
  const samples = new Float32Array([0, 0.5, -1, 2, -2]);
  const pcm = pcm16(samples);
  assert.deepEqual([...new Int16Array(pcm.buffer, pcm.byteOffset, 5)], [0, 16384, -32768, 32767, -32768]);
  const line = soundLine(samples);
  assert.ok(line.endsWith('\n') && !line.slice(0, -1).includes('\n'));
  assert.equal(Buffer.from(JSON.parse(line).ses, 'base64').length, 10);
});

test('why the helper stopped is the end of what it wrote; an engine before the call is told to update', () => {
  assert.equal(stopReason('uyarı\nSesle yazma kurulu değil. Kurmak için: beyin.py ses kur\n\n', false), 'Sesle yazma kurulu değil. Kurmak için: beyin.py ses kur');
  assert.match(stopReason("beyin.py ses: error: argument command: invalid choice: 'sohbet' (choose from 'kur')", false) ?? '', /motor sesli sohbetten önceki/);
  assert.match(stopReason("error: argument command: invalid choice: 'sohbet'", true) ?? '', /update it in Settings/);
  assert.equal(stopReason('', false), null);
});

/** The microphone, played by the test: what the call asked of it, and a way to make it hear. */
function microphone() {
  const asked: string[] = [];
  let hear: ((samples: Float32Array) => void) | null = null;
  let fail: ((why: string) => void) | null = null;
  const mic: CallMicrophone = {
    start(name, sound, trouble, echo) {
      asked.push(`start ${name}${echo ? ' yankısız' : ''}`);
      hear = sound;
      fail = trouble;
    },
    stop() {
      asked.push('stop');
      hear = null;
    },
  };
  return { mic, asked, hear: (samples: Float32Array) => hear?.(samples), fail: (why: string) => fail?.(why) };
}

function helperRun(env: Record<string, string> = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-sesli-'));
  const log = path.join(dir, 'helper.log');
  const events: VoiceCallEvent[] = [];
  const launch = { command: process.execPath, args: [HELPER], cwd: process.cwd(), env: { ...process.env, FAKE_VOICE_LOG: log, ...env } };
  const logged = () => (fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim().split('\n').filter(Boolean) : []);
  // The helper is not started in the folder: Windows keeps a running program's folder, and rmSync throws at once for one
  // in use (EBUSY), its retries being for a folder that is not empty yet.
  return { dir, events, launch, logged, cleanup: () => fs.rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }) };
}

async function until(what: () => boolean, label: string, wait = 5_000): Promise<void> {
  const deadline = Date.now() + wait;
  while (!what()) {
    if (Date.now() > deadline) assert.fail(`waited for ${label}`);
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
}

test('a call: the helper warm, listening from the microphone it names, what was said back, quiet while Pyn answers, ended', async () => {
  const run = helperRun({ FAKE_VOICE_MIC: 'Kulaklık', FAKE_VOICE_SAID: 'Yarın İstanbul’a bilet bak' });
  const { mic, asked, hear } = microphone();
  try {
    const call = new VoiceCall(run.launch, mic, (event) => run.events.push(event));
    call.listen(); // before the helper is ready: nothing
    call.start();
    await until(() => run.events.some((one) => one.type === 'ready'), 'ready');
    assert.deepEqual(run.events.slice(0, 2), [{ type: 'loading' }, { type: 'ready', model: 'small (işlemci)', voices: [] }]);
    assert.deepEqual(asked, [], 'the microphone is not held before listening');
    call.listen();
    assert.deepEqual(asked, ['start Kulaklık'], 'the microphone the voice setting names');
    await until(() => run.events.some((one) => one.type === 'listening'), 'listening');
    hear(new Float32Array(480).fill(0.25));
    await until(() => run.events.some((one) => one.type === 'said'), 'said');
    assert.deepEqual(
      run.events.filter((one) => one.type === 'level' || one.type === 'heard' || one.type === 'said'),
      [{ type: 'level', level: 0.6, speech: true }, { type: 'heard' }, { type: 'said', text: 'Yarın İstanbul’a bilet bak', more: false }],
    );
    // Pyn answers: nothing heard is sent, and the microphone stays held for listening again at once.
    call.hold();
    await until(() => run.logged().includes('dur'), 'dur');
    hear(new Float32Array(480).fill(0.25));
    call.listen();
    await until(() => run.logged().filter((one) => one === 'dinle').length === 2, 'second dinle');
    assert.deepEqual(asked, ['start Kulaklık'], 'held through the answer, not opened again');
    assert.deepEqual(run.logged().filter((one) => one.startsWith('ses')), ['ses 480'], 'nothing was sent while Pyn answered');
    // Muted: the microphone is let go; listening again takes it back.
    call.hold(true);
    assert.deepEqual(asked, ['start Kulaklık', 'stop']);
    call.listen();
    assert.deepEqual(asked, ['start Kulaklık', 'stop', 'start Kulaklık']);
    // Listening through the answers: Pyn's own voice taken out of the sound, and the helper told so.
    call.hold(true);
    call.listen(true);
    await until(() => run.logged().includes('dinle hizli'), 'dinle hizli');
    assert.equal(asked.at(-1), 'start Kulaklık yankısız');
    call.end();
    await until(() => run.logged().includes('bitti'), 'the helper ended');
    assert.deepEqual(asked.at(-1), 'stop', 'the microphone let go');
    assert.deepEqual(run.events.filter((one) => one.type === 'ended'), [{ type: 'ended', message: null }], 'ended once');
    assert.equal(call.running, false);
  } finally {
    run.cleanup();
  }
});

test('Pyn’s own voice: a sentence given to the helper comes back as its sound, numbered; hushed, then told what failed', async () => {
  const run = helperRun({ FAKE_VOICE_SPEAKS: 'tr' });
  const { mic } = microphone();
  try {
    const call = new VoiceCall(run.launch, mic, (event) => run.events.push(event));
    call.say('Önce değil.', 1, 'tr'); // before the helper runs: nothing
    call.start();
    await until(() => run.events.some((one) => one.type === 'ready'), 'ready');
    assert.deepEqual(run.events.find((one) => one.type === 'ready'), { type: 'ready', model: 'small (işlemci)', voices: ['tr'] });
    call.say('Merhaba, seni dinliyorum.', 2, 'tr');
    call.say('a'.repeat(2_100), 3, 'tr');
    call.say('Hello.', 4, 'en');
    call.say('Yarım sayı.', 4.5, 'tr');
    call.hush();
    await until(() => run.logged().includes('sus'), 'sus');
    // Each in its language; one longer than 2000 letters cut there; one with no whole number not sent.
    assert.deepEqual(run.logged().filter((one) => one.startsWith('soyle')), ['soyle 2 tr Merhaba, seni dinliyorum.', `soyle 3 tr ${'a'.repeat(2_000)}`, 'soyle 4 en Hello.']);
    await until(() => run.events.some((one) => one.type === 'voiceFailed'), 'voiceFailed');
    const voiced = run.events.filter((one) => one.type === 'voice' || one.type === 'spoken' || one.type === 'voiceFailed');
    assert.deepEqual(
      voiced.map((one) => (one.type === 'voice' ? `voice ${one.number} ${one.rate} ${Buffer.from(one.samples, 'base64').length}` : `${one.type} ${one.number}`)),
      ['voice 2 44100 8820', 'spoken 2', 'voice 3 44100 8820', 'spoken 3', 'voiceFailed 4'],
    );
    call.end();
    await until(() => run.logged().includes('bitti'), 'the helper ended');
    call.hush(); // after the call: nothing
  } finally {
    run.cleanup();
  }
});

test('a helper that cannot go on ends the call, saying why; an engine from before the call is told to update', async () => {
  for (const [fail, expected] of [
    ['model', 'Ekran kartının belleği yetmedi.'],
    ['old', 'Kasadaki motor sesli sohbetten önceki bir sürüm: Ayarlar → Cortex’ten güncelle.'],
  ] as const) {
    const run = helperRun({ FAKE_VOICE_FAIL: fail });
    const { mic } = microphone();
    try {
      const call = new VoiceCall(run.launch, mic, (event) => run.events.push(event));
      call.start();
      await until(() => run.events.some((one) => one.type === 'ended'), `${fail}: ended`);
      await new Promise((resolve) => setTimeout(resolve, 150));
      assert.deepEqual(run.events.filter((one) => one.type === 'ended'), [{ type: 'ended', message: expected }], fail);
      assert.equal(call.running, false);
    } finally {
      run.cleanup();
    }
  }
});

test('the microphone that cannot record is said; a call with no helper to start is refused in words the window says', async () => {
  const run = helperRun();
  const { mic, fail } = microphone();
  try {
    const call = new VoiceCall(run.launch, mic, (event) => run.events.push(event));
    call.start();
    await until(() => run.events.some((one) => one.type === 'ready'), 'ready');
    call.listen();
    fail('NotAllowedError: Permission denied');
    assert.deepEqual(run.events.at(-1), { type: 'microphone', message: 'NotAllowedError: Permission denied' });
    call.end();
    await until(() => run.logged().includes('bitti'), 'the helper ended');
  } finally {
    run.cleanup();
  }
  assert.throws(
    () => startVoiceCall(null, microphone().mic, () => undefined, () => false),
    (err: Error) => err instanceof VoiceCallRefusal && turkishOf(err.message) === 'Sesli sohbet için önce sesle yazmayı kur (Ayarlar → Sesle yazma).',
  );
});

test('a new call ends the one before; only the one going on is heard', async () => {
  const first = helperRun();
  const second = helperRun();
  const told: VoiceCallEvent[] = [];
  try {
    startVoiceCall(first.launch, microphone().mic, (event) => told.push(event), () => false);
    await until(() => told.some((one) => one.type === 'ready'), 'first ready');
    startVoiceCall(second.launch, microphone().mic, (event) => told.push(event), () => false);
    await until(() => first.logged().includes('bitti'), 'the first helper ended');
    await until(() => told.filter((one) => one.type === 'ready').length === 2, 'second ready');
    assert.equal(told.filter((one) => one.type === 'ended').length, 0, 'the first one’s end is not the second one’s');
  } finally {
    const { endVoiceCall } = await import('../electron/services/voiceCall');
    endVoiceCall();
    await until(() => second.logged().includes('bitti'), 'the second helper ended');
    first.cleanup();
    second.cleanup();
  }
});
