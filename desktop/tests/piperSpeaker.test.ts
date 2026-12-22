import { strict as assert } from 'node:assert';
import test, { type TestContext } from 'node:test';
import type { CallLanguage } from '../shared/voiceCall';
import { type CallVoice, PiperSpeaker, type Player, samplesOf, VOICE_STALL } from '../src/chat/speaker';

/**
 * Pyn's own voice in the window (src/chat/speaker.ts, PiperSpeaker): each sentence sent to the voice helper numbered,
 * its sound played in order as it comes, the call told when Pyn begins and when all is said; what the helper cannot
 * say, or never answers, said by Windows' voice once the sound played is over. Time is the test's (node:test's timers).
 */

/** One second of sound at 22050 Hz, as the helper sends it. */
const SECOND = Buffer.alloc(22_050 * 2, 1).toString('base64');

function rig(t: TestContext) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  const sent: string[] = [];
  const played: string[] = [];
  const told: string[] = [];
  const windows: string[] = [];
  const send = {
    say: (text: string, number: number, language: CallLanguage) => sent.push(`${number} ${language} ${text}`),
    hush: () => sent.push('hush'),
  };
  const player: Player = {
    play: (samples, rate) => {
      played.push(`${samples.length}@${rate}`);
      return samples.length / rate;
    },
    stop: () => played.push('stop'),
    pause: () => played.push('pause'),
    resume: () => undefined,
    close: () => played.push('close'),
  };
  const fallback: CallVoice = {
    audible: true,
    busy: false,
    say: (sentences) => windows.push(...sentences),
    stop: () => windows.push('(stop)'),
  };
  const speaker = new PiperSpeaker('tr', send, player, fallback, { started: () => told.push('started'), idle: () => told.push('idle') });
  const voice = (number: number) => speaker.word({ type: 'voice', number, rate: 22_050, samples: SECOND });
  const spoken = (number: number) => speaker.word({ type: 'spoken', number });
  const tick = (ms: number) => t.mock.timers.tick(ms);
  return { speaker, sent, played, told, windows, voice, spoken, tick };
}

test('the helper’s samples are read as 16-bit little-endian, signed', () => {
  assert.deepEqual([...samplesOf(Buffer.from([0x01, 0x00, 0xff, 0x7f, 0x00, 0x80, 0xff, 0xff]).toString('base64'))], [1, 32767, -32768, -1]);
  assert.equal(samplesOf('').length, 0);
});

test('sentences go to the helper numbered, names as they are said; played in order, begun once, idle when all is heard', async (t) => {
  const { speaker, sent, played, told, voice, spoken, tick } = rig(t);
  speaker.say(['Pyn burada.', '  ', 'Cortex’te iki not var.']);
  await Promise.resolve();
  assert.deepEqual(sent, ['1 tr Payn burada.', '2 tr Korteks’te iki not var.'], 'the empty one not sent');
  assert.equal(speaker.busy, true);
  voice(1);
  voice(1);
  spoken(1);
  voice(2);
  spoken(2);
  assert.deepEqual(played, ['22050@22050', '22050@22050', '22050@22050']);
  assert.deepEqual(told, ['started'], 'begun once');
  // Everything heard, three seconds of it still playing: not idle until it is over.
  tick(2_900);
  assert.equal(speaker.busy, true);
  assert.deepEqual(told, ['started']);
  tick(200);
  assert.equal(speaker.busy, false);
  assert.deepEqual(told, ['started', 'idle']);
  // Words for a number never given, or given before, are not played.
  voice(9);
  assert.equal(played.length, 3);
});

test('stopped: the sound stops, the helper is hushed, what it still sends for those sentences is not played', async (t) => {
  const { speaker, sent, played, told, windows, voice, spoken, tick } = rig(t);
  speaker.say(['Birinci cümle.', 'İkinci cümle.']);
  voice(1);
  speaker.stop();
  assert.deepEqual(told, ['started', 'idle']);
  assert.deepEqual(sent.at(-1), 'hush');
  assert.deepEqual(played, ['22050@22050', 'stop']);
  assert.deepEqual(windows, ['(stop)'], 'Windows’ voice stopped too');
  voice(1);
  voice(2);
  assert.deepEqual(played, ['22050@22050', 'stop'], 'late sound of stopped sentences dropped');
  assert.equal(speaker.busy, false);
  // The next answer is numbered on, and heard.
  speaker.say(['Yeni cevap.']);
  await Promise.resolve();
  assert.equal(sent.at(-1), '3 tr Yeni cevap.');
  voice(3);
  spoken(3);
  assert.equal(played.at(-1), '22050@22050');
  tick(VOICE_STALL * 2);
  assert.deepEqual(windows, ['(stop)'], 'a sentence said whole is not taken for a stalled one');
  assert.deepEqual(told, ['started', 'idle', 'started', 'idle']);
});

test('held while the person speaks: no time passes for it; it goes on from there, and knows what was heard', async (t) => {
  const { speaker, played, told, voice, spoken, tick } = rig(t);
  assert.equal(speaker.spokenOver, true);
  assert.equal(speaker.heard(), '');
  speaker.say(['Bir.', 'İki.', 'Üç.']);
  voice(1);
  spoken(1);
  voice(2);
  spoken(2);
  tick(500);
  assert.equal(speaker.heard(), 'Bir.', 'given to be played, but not begun: not heard');
  speaker.pause();
  speaker.pause();
  tick(5_000);
  voice(3); // comes while it is held: waits behind the rest
  spoken(3);
  assert.equal(speaker.busy, true);
  assert.equal(speaker.heard(), 'Bir.');
  speaker.resume();
  tick(600);
  assert.equal(speaker.heard(), 'İki.');
  tick(1_000);
  assert.equal(speaker.heard(), 'Üç.');
  assert.deepEqual(told, ['started']);
  tick(1_000);
  assert.deepEqual(told, ['started', 'idle'], 'three seconds of sound, the pause not counted');
  assert.equal(played.filter((one) => one === 'pause').length, 1);
});

test('held before it said anything: what comes waits, and stopped it is held no more', async (t) => {
  const { speaker, told, voice, spoken, tick } = rig(t);
  speaker.pause();
  speaker.say(['Bir.']);
  voice(1);
  spoken(1);
  tick(3_000);
  assert.equal(speaker.busy, true);
  assert.equal(speaker.heard(), '', 'none of it was said');
  speaker.stop();
  assert.equal(speaker.busy, false);
  speaker.say(['İki.']);
  voice(2);
  spoken(2);
  tick(1_100);
  assert.deepEqual(told, ['started', 'idle', 'started', 'idle']);
});

test('a sentence the helper cannot say: Windows’ voice says it and the rest, after the sound played; the rest of the call too', async (t) => {
  const { speaker, sent, played, windows, voice, spoken, tick } = rig(t);
  speaker.say(['Bir.', 'İki.', 'Üç.']);
  voice(1);
  spoken(1);
  speaker.word({ type: 'voiceFailed', number: 2, message: 'Piper açılamadı' });
  assert.equal(sent.at(-1), 'hush', 'the helper drops what it still had');
  assert.deepEqual(windows, [], 'not over the sound still playing');
  assert.equal(speaker.busy, true);
  tick(1_000);
  assert.deepEqual(windows, ['İki.', 'Üç.']);
  voice(3);
  assert.deepEqual(played, ['22050@22050'], 'what the helper sends after is not played');
  speaker.say(['Dört.']);
  await Promise.resolve();
  assert.deepEqual(windows, ['İki.', 'Üç.', 'Dört.']);
  assert.equal(sent.filter((one) => one.startsWith('4 ')).length, 0, 'not sent to the helper again');
});

test('a helper that gives nothing for a sentence for a while is taken as one that cannot say it', (t) => {
  const { speaker, windows, voice, tick } = rig(t);
  speaker.say(['Bir.', 'İki.']);
  voice(1);
  tick(VOICE_STALL - 1);
  assert.deepEqual(windows, []);
  tick(1);
  tick(0);
  // Sentence one never ended: it and the one after go to Windows' voice, once its second of sound is over.
  assert.deepEqual(windows, ['Bir.', 'İki.']);
});

test('a sender that fails is a sentence that cannot be said', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 0 });
  const windows: string[] = [];
  const speaker = new PiperSpeaker(
    'en',
    { say: () => Promise.reject(new Error('gone')), hush: () => undefined },
    { play: () => 0, stop: () => undefined, close: () => undefined },
    { audible: true, busy: false, say: (sentences) => windows.push(...sentences), stop: () => undefined },
    { started: () => undefined, idle: () => undefined },
  );
  speaker.say(['Hello from Pyn.']);
  await new Promise<void>((resolve) => queueMicrotask(resolve));
  await Promise.resolve();
  t.mock.timers.tick(0);
  assert.deepEqual(windows, ['Hello from Pyn.'], 'the words as written: Windows’ voice reads them its own way');
});
