import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { microphoneName, type RehearsalEvent, rehearsalEventOf, type RehearsalState, RESTING, rehearsed, TRIES_SHOWN } from '../shared/rehearsal';
import { turkishOf } from '../shared/refusalsTr';
import { Rehearsal, startRehearsal } from '../electron/services/rehearsal';
import type { CallMicrophone } from '../electron/services/voiceCall';

/**
 * "Sesi dene" (shared/rehearsal.ts): the helper's lines as events, what the window shows after each, and the app's side
 * run against a stand-in helper (tests/fixtures/fake-rehearsal-helper.mjs) with the microphone played by the test.
 */

const after = (...events: RehearsalEvent[]): RehearsalState => events.reduce(rehearsed, RESTING);
const BEGUN: RehearsalEvent[] = [{ type: 'loading' }, { type: 'ready', phrase: true, taught: null }, { type: 'writer', model: 'small' }];

test('the helper’s lines are events; the rest is passed over', () => {
  assert.deepEqual(rehearsalEventOf({ olay: 'yukleniyor', mikrofon: 'Kulaklık' }), { type: 'loading' });
  assert.deepEqual(rehearsalEventOf({ olay: 'seviye', deger: 1.4 }), { type: 'level', level: 1 });
  assert.deepEqual(rehearsalEventOf({ olay: 'hazir', soz: true, ogretildi: 12.5 }), { type: 'ready', phrase: true, taught: 12.5 });
  assert.deepEqual(rehearsalEventOf({ olay: 'dinliyor', ne: 'siradan' }), { type: 'doing', trial: 'talk' });
  assert.deepEqual(rehearsalEventOf({ olay: 'dinliyor', ne: null }), { type: 'doing', trial: null });
  assert.deepEqual(rehearsalEventOf({ olay: 'dinliyor', ne: 'dur' }), { type: 'doing', trial: null });
  assert.deepEqual(rehearsalEventOf({ olay: 'soz', puan: 0.42, acar: false }), { type: 'tried', sure: 0.42, opens: false });
  assert.deepEqual(rehearsalEventOf({ olay: 'ornek', no: 2, gerek: 6, neden: 'uzun' }), { type: 'lesson', count: 2, of: 6, miss: 'long' });
  assert.deepEqual(rehearsalEventOf({ olay: 'ornek', no: 3, gerek: 6, acar: true }), { type: 'lesson', count: 3, of: 6, miss: null });
  assert.deepEqual(rehearsalEventOf({ olay: 'ogrendi', once: 2, sonra: 6, kac: 6, kaydedildi: true, ogretildi: 9 }), { type: 'learnt', before: 2, after: 6, of: 6, kept: true, taught: 9 });
  assert.deepEqual(rehearsalEventOf({ olay: 'metin', metin: '', neden: 'sessiz' }), { type: 'written', text: '', silent: true });
  assert.deepEqual(rehearsalEventOf({ olay: 'hata', neden: 'model', mesaj: 'Model açılamadı.' }), { type: 'trouble', message: 'Model açılamadı.' });
  for (const other of [null, 'soz', [1], { olay: 'denetci' }]) assert.equal(rehearsalEventOf(other), null);
});

test('the phrase tried: the last ones said, the newest first, afresh each time it is tried', () => {
  const said = Array.from({ length: TRIES_SHOWN + 3 }, (_, at): RehearsalEvent => ({ type: 'tried', sure: at / 100, opens: at % 2 === 0 }));
  const state = after(...BEGUN, { type: 'doing', trial: 'phrase' }, ...said);
  assert.equal(state.tries.length, TRIES_SHOWN);
  assert.deepEqual(state.tries[0], { sure: 0.12, opens: true });
  assert.deepEqual(rehearsed(state, { type: 'doing', trial: null }).tries, state.tries, 'stopped, they stay on the screen');
  assert.deepEqual(rehearsed(state, { type: 'doing', trial: 'phrase' }).tries, []);
});

test('the phrase taught: said enough, the reading waits for the person; learnt, it is said and the settings know', () => {
  const asked = after(...BEGUN, { type: 'doing', trial: 'teach' }, { type: 'lesson', count: 5, of: 6, miss: null });
  assert.equal(asked.doing, 'teach');
  const enough = rehearsed(asked, { type: 'lesson', count: 6, of: 6, miss: null });
  assert.deepEqual([enough.doing, enough.lesson?.count], [null, 6]);
  const reading = [{ type: 'doing', trial: 'talk' }, { type: 'talk', seconds: 4, of: 12 }].reduce((state, event) => rehearsed(state, event as RehearsalEvent), enough);
  assert.deepEqual([reading.doing, reading.talk], ['talk', { seconds: 4, of: 12 }]);
  const learnt = rehearsed(reading, { type: 'learnt', before: 2, after: 6, of: 6, kept: true, taught: 9 });
  assert.deepEqual([learnt.doing, learnt.taught, learnt.learnt, learnt.lesson], [null, 9, { before: 2, after: 6, of: 6, kept: true }, null]);
  assert.deepEqual([rehearsed(learnt, { type: 'forgotten' }).taught, rehearsed(learnt, { type: 'forgotten' }).learnt], [null, null]);
});

test('a microphone is named as a person knows it', () => {
  assert.equal(microphoneName('Varsayılan - Mikrofon (Logitech G435)'), 'Logitech G435');
  assert.equal(microphoneName('Default - Microphone (USB Audio) (046d:0a45)'), 'USB Audio');
  assert.equal(microphoneName('Headset (WH-1000XM4 Hands-Free)'), 'Headset (WH-1000XM4 Hands-Free)');
  assert.equal(microphoneName('Default'), '', 'the window says "Microphone" then');
});

test('the microphone it opened is kept over the start, and an end by itself says why', () => {
  assert.equal(after({ type: 'microphone', name: 'USB' }, { type: 'loading' }).microphone, 'USB');
  assert.deepEqual(after(...BEGUN, { type: 'ended', message: 'bozuldu' }), { ...RESTING, message: 'bozuldu' });
  assert.equal(after(...BEGUN, { type: 'trouble', message: 'mikrofon çıkarıldı' }).on, true, 'the rest goes on');
});

function played() {
  const calls: string[] = [];
  let give: ((samples: Float32Array) => void) | null = null;
  const microphone: CallMicrophone = {
    start(name, sound, _trouble, echo, named) {
      calls.push(`start:${name}:${echo}`);
      give = sound;
      named?.('Kulaklık (USB)');
    },
    stop() {
      calls.push('stop');
    },
  };
  return { calls, microphone, sound: () => give?.(new Float32Array(480).fill(0.1)) };
}

const HELPER = path.resolve('tests/fixtures/fake-rehearsal-helper.mjs');

test('the microphone is held as soon as the helper runs, its sound given, what is asked passed on, and all let go at the end', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-sesi-dene-'));
  const log = path.join(dir, 'log');
  const mic = played();
  const events: RehearsalEvent[] = [];
  let told: () => void = () => undefined;
  const until = async (type: RehearsalEvent['type']) => {
    while (!events.some((one) => one.type === type)) await new Promise<void>((done) => (told = done));
  };
  try {
    // Not started in the folder: Windows keeps a running program's folder, and rmSync does not wait for one in use.
    const one = new Rehearsal({ command: process.execPath, args: [HELPER], cwd: process.cwd(), env: { ...process.env, REHEARSAL_LOG: log } }, mic.microphone, (event) => {
      events.push(event);
      told();
    });
    one.start();
    await until('writer');
    assert.deepEqual(mic.calls, ['start:Kulaklık:false'], 'the microphone the voice setting chose, its sound as it is');
    assert.deepEqual(events.slice(0, 2).map((event) => event.type), ['loading', 'microphone']);
    mic.sound();
    one.ask('phrase');
    await until('tried');
    one.ask('write');
    await until('written');
    assert.deepEqual(events.find((event) => event.type === 'written'), { type: 'written', text: 'Yarın toplantı var.', silent: false });
    one.end();
    assert.deepEqual([mic.calls, one.running, events.at(-1)], [['start:Kulaklık:false', 'stop'], false, { type: 'ended', message: null }]);
    for (let wait = 0; wait < 200 && !fs.readFileSync(log, 'utf8').includes('kapat'); wait++) await new Promise((done) => setTimeout(done, 10));
    assert.deepEqual(fs.readFileSync(log, 'utf8').trim().split('\n'), ['ses 480', 'soz', 'yaz', 'kapat']);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('an engine from before it says to update; without voice typing it is refused in the window’s language', async () => {
  const ended = await new Promise<RehearsalEvent>((done) => {
    new Rehearsal({ command: process.execPath, args: [HELPER], cwd: process.cwd(), env: { ...process.env, REHEARSAL_FAIL: 'old' } }, played().microphone, (event) => {
      if (event.type === 'ended') done(event);
    }).start();
  });
  assert.match(ended.type === 'ended' ? (ended.message ?? '') : '', /önceki bir sürüm: Ayarlar → Cortex/);
  assert.throws(
    () => startRehearsal(null, played().microphone, () => undefined, () => false),
    (err: Error) => /önce sesle yazmayı kur/.test(turkishOf(err.message) ?? ''),
  );
});
