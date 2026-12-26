import { strict as assert } from 'node:assert';
import test, { type TestContext } from 'node:test';
import type { ChatEvent, ChatOpened, ChatPush } from '../shared/chat';
import type { CallTimes, VoiceCallEvent } from '../shared/voiceCall';

/**
 * A call in which the person speaks over Pyn (src/chat/voiceCallStore.ts), with the main process, the voice helper and
 * the tool stood in for: Pyn is held from their first word; a cough or a nod and it goes on; "dur" and it is quiet;
 * anything else is their next message, the answer stopped for it unless it is in the middle of work. With Windows'
 * voice it goes a turn at a time. Time is the test's; the stores draw on setImmediate, which is not.
 */

const asked: string[] = [];
const timed: CallTimes[] = [];
let startedWith: Array<string | null> = [];
const sent: Array<{ text: string; heard: string | undefined }> = [];
let heardFromHelper: (event: VoiceCallEvent) => void = () => undefined;
let push: (push: ChatPush) => void = () => undefined;
let seq = 0;
let sendHeld: Promise<void> | null = null;

const CHAT = 'c1';
const opened: ChatOpened = { chat: { id: CHAT, title: 'Sesli', cli: 'claude', createdAt: 1, updatedAt: 1 }, events: [], running: false, options: [], seq: 0 };

Object.assign(globalThis, {
  requestAnimationFrame: (draw: () => void) => {
    setImmediate(draw);
    return 1;
  },
  window: {
    addEventListener: () => undefined,
    cortex: {
      on: {
        chat: (handler: typeof push) => {
          push = handler;
          return () => undefined;
        },
        authChanged: () => () => undefined,
        toolsFound: () => () => undefined,
        voiceCall: (handler: typeof heardFromHelper) => {
          heardFromHelper = handler;
          return () => undefined;
        },
      },
      voiceCall: {
        start: async (into: string | null, cli: string | null) => {
          asked.push('start');
          startedWith = [into, cli];
        },
        listen: async (through?: boolean) => void asked.push(through ? 'listen through' : 'listen'),
        hold: async (release?: boolean) => void asked.push(release ? 'let go' : 'hold'),
        end: async () => void asked.push('end'),
        say: async (text: string, number: number) => void asked.push(`say ${number} ${text}`),
        hush: async () => void asked.push('hush'),
        timed: async (times: CallTimes) => void timed.push(times),
      },
      chat: {
        clis: async () => [{ id: 'claude', name: 'Claude', available: true }],
        list: async () => [opened.chat],
        auth: async () => [],
        open: async () => structuredClone(opened),
        sendSpoken: async (_id: string, _cli: string, text: string, heard?: string) => {
          sent.push({ text, heard });
          await sendHeld;
          event({ type: 'user', text, at: 1, spoken: true });
          state(true);
          return { id: CHAT };
        },
        cancel: async () => {
          asked.push('cancel');
          event({ type: 'done', reason: 'cancelled' });
          state(false);
        },
      },
    },
  },
});

const event = (one: ChatEvent) => push({ chatId: CHAT, seq: (seq += 1), event: one });
const state = (running: boolean) => push({ chatId: CHAT, state: { running, options: [] } });

const { useChat } = await import('../src/chat/chatStore');
const { useVoiceCall } = await import('../src/chat/voiceCallStore');

const phase = () => useVoiceCall.getState().phase;
/** The stores' promises and frames run. */
async function settle(): Promise<void> {
  for (let turns = 0; turns < 30; turns += 1) await new Promise((done) => setImmediate(done));
}

/** Two seconds of sound for a sentence, and its end. */
const SOUND = Buffer.alloc(22_050 * 2 * 2, 1).toString('base64');
const voiced = (number: number) => {
  heardFromHelper({ type: 'voice', number, rate: 22_050, samples: SOUND });
  heardFromHelper({ type: 'spoken', number });
};
const speaks = () => heardFromHelper({ type: 'level', level: 0.5, speech: true });
const said = (text: string) => {
  heardFromHelper({ type: 'heard' });
  heardFromHelper({ type: 'said', text, more: false });
};
const given = () => asked.filter((one) => one.startsWith('say ')).map((one) => one.replace(/^say \d+ /, ''));

/** A call listening; `voices`: Pyn's own voice, or none (Windows'). */
async function calling(t: TestContext, voices: Array<'tr' | 'en'> = ['tr']) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1_000 });
  useVoiceCall.getState().end();
  asked.length = sent.length = 0;
  sendHeld = null;
  opened.events = [];
  useChat.setState({ open: {}, active: null, chats: [opened.chat], cli: 'claude' });
  seq = 0;
  await useChat.getState().boot();
  await useChat.getState().select(CHAT);
  await settle();
  await useVoiceCall.getState().start();
  heardFromHelper({ type: 'ready', model: 'small', voices });
  await settle();
  t.after(() => useVoiceCall.getState().end());
  return (ms: number) => t.mock.timers.tick(ms);
}

/** The person asked and Pyn is saying its answer: two sentences given, the first being played; the turn still on, or over. */
async function answering(text: string, over = true): Promise<void> {
  said('Yarın ne var?');
  await settle();
  event({ type: 'text', id: 'a', text });
  if (over) {
    event({ type: 'done', reason: 'end_turn' });
    state(false);
  }
  await settle();
}

test('it hears on while Pyn answers: told once to listen, through the answer', async (t) => {
  const tick = await calling(t);
  assert.equal(phase(), 'listening');
  await answering('Yarın iki toplantın var. İlki dokuzda.');
  assert.deepEqual(given(), ['Yarın iki toplantın var.', 'İlki dokuzda.']);
  voiced(1);
  assert.equal(phase(), 'speaking');
  tick(2_100);
  voiced(2);
  tick(2_100);
  await settle();
  assert.equal(phase(), 'listening');
  assert.deepEqual(asked.filter((one) => !one.startsWith('say')), ['start', 'listen through'], 'never stopped, never begun again');
});

test('a turn’s parts are timed from the pause to the sound, once; one begun over an answer is not a turn from silence', async (t) => {
  const tick = await calling(t);
  assert.deepEqual(startedWith, [CHAT, 'claude'], 'the tool that will answer is named, to be started meanwhile');
  timed.length = 0;
  let clock = 5_000;
  t.mock.method(performance, 'now', () => clock);
  heardFromHelper({ type: 'level', level: 0.1, speech: false, quiet: 0.7 });
  heardFromHelper({ type: 'heard' });
  clock += 400;
  heardFromHelper({ type: 'said', text: 'Yarın ne var?', more: false });
  await settle();
  clock += 1_500;
  event({ type: 'text', id: 'a', text: 'Yarın iki toplantın var. İlki dokuzda.' });
  event({ type: 'done', reason: 'end_turn' });
  state(false);
  await settle();
  clock += 250;
  voiced(1);
  assert.deepEqual(timed, [{ pause: 700, write: 400, answer: 1_500, voice: 250 }]);
  voiced(2);
  assert.equal(timed.length, 1);
  tick(1_000);
  speaks();
  heardFromHelper({ type: 'said', text: 'Peki ya öbür gün?', more: false });
  await settle();
  event({ type: 'text', id: 'b', text: 'Boş.' });
  await settle();
  voiced(3);
  assert.equal(timed.length, 1, 'begun over the answer');
});

test('the person speaks over it: held at once, and what they say is the next message, with what they heard', async (t) => {
  const tick = await calling(t);
  await answering('Yarın iki toplantın var. İlki dokuzda.');
  voiced(1);
  voiced(2);
  tick(1_000);
  speaks();
  assert.equal(useVoiceCall.getState().over, true);
  tick(10_000);
  assert.equal(phase(), 'speaking', 'held: no time passes for what is still to be said');
  said('Öbür gün ne var peki?');
  await settle();
  assert.deepEqual(sent.at(-1), { text: 'Öbür gün ne var peki?', heard: 'Yarın iki toplantın var.' });
  assert.equal(phase(), 'thinking');
  assert.equal(useVoiceCall.getState().over, false);
  assert.ok(asked.includes('hush') && !asked.includes('cancel'), 'the turn was over: only the voice is stopped');
});

test('a cough, a nod, its own words heard back: it goes on from where it was', async (t) => {
  const tick = await calling(t);
  await answering('Yarın iki toplantın var. İlki sabah dokuzda başlıyor.');
  voiced(1);
  voiced(2);
  for (const heard of ['', 'Hı hı.', 'iki toplantın var ilki sabah']) {
    tick(500);
    speaks();
    tick(900);
    said(heard);
    assert.equal(useVoiceCall.getState().over, false, heard);
    assert.equal(phase(), 'speaking', heard);
  }
  assert.equal(sent.length, 1);
  tick(2_400);
  assert.equal(phase(), 'speaking', '1.5 s of its 4 s were said before, the pauses not counted');
  tick(200);
  await settle();
  assert.equal(phase(), 'listening');
});

test('a sound that ends with its own voice was its echo: it goes on at once, not once Whisper wrote nothing', async (t) => {
  const tick = await calling(t);
  await answering('Yarın iki toplantın var. İlki sabah dokuzda başlıyor.');
  voiced(1);
  voiced(2);
  const level = (quiet: number) => heardFromHelper({ type: 'level', level: 0.5, speech: true, quiet });
  const held = () => useVoiceCall.getState().over;
  tick(500);
  level(0);
  assert.equal(held(), true, 'held at the first sound');
  tick(200);
  level(0.1);
  assert.equal(held(), true, 'not yet quiet long enough to say');
  tick(250);
  level(0.35); // last heard 0.1 s after it was held
  assert.equal(held(), false);
  level(0.45);
  assert.equal(held(), false, 'the same sound, still being weighed by the helper, does not hold it again');
  said('');
  assert.equal(phase(), 'speaking');

  // A person's voice goes on past Pyn's: held until what they said is written.
  level(0);
  assert.equal(held(), true);
  tick(1_000);
  level(0.4); // last heard 0.6 s after
  assert.equal(held(), true);
  said('Yok, öbür günü soruyorum.');
  await settle();
  assert.equal(sent.length, 2);

  // A short word may end as soon: Pyn goes on for a moment, and stops when it is written.
  await settle();
  event({ type: 'text', id: 'b', text: 'Öbür gün boş. Akşam koşu var.' });
  await settle();
  voiced(3);
  level(0);
  tick(400);
  level(0.35);
  assert.equal(held(), false);
  said('Dur.');
  await settle();
  assert.equal(phase(), 'listening');
  assert.equal(sent.length, 2);
});

test('"dur" quiets it, nothing sent; the next message tells what was heard', async (t) => {
  await calling(t);
  await answering('Uzun uzun anlatayım. Önce şu.', false);
  voiced(1);
  speaks();
  said('Tamam dur.');
  await settle();
  assert.ok(asked.includes('cancel'), 'an answer still being written is stopped');
  assert.equal(phase(), 'listening');
  assert.equal(sent.length, 1);
  said('Kısaca söyle.');
  await settle();
  assert.equal(sent.at(-1)?.text, 'Kısaca söyle.');
  assert.notEqual(sent.at(-1)?.heard, undefined);
});

test('one who goes on after a short pause: the answer begun is stopped, the rest is sent', async (t) => {
  await calling(t);
  said('Yarın sabah.');
  await settle();
  assert.equal(phase(), 'thinking');
  speaks();
  said('Dokuzdaki toplantıyı ertele.');
  await settle();
  assert.ok(asked.includes('cancel'));
  assert.deepEqual(sent, [
    { text: 'Yarın sabah.', heard: undefined },
    { text: 'Dokuzdaki toplantıyı ertele.', heard: '' },
  ]);
});

test('and so while the first message is still on its way', async (t) => {
  await calling(t);
  let arrive: () => void = () => undefined;
  sendHeld = new Promise((done) => {
    arrive = done;
  });
  said('Yarın sabah.');
  await settle();
  speaks();
  said('Dokuzdaki toplantı.');
  await settle();
  assert.equal(sent.length, 1);
  assert.ok(!asked.includes('cancel'), 'not one to stop yet');
  sendHeld = null;
  arrive();
  await settle();
  assert.ok(asked.includes('cancel'));
  assert.equal(sent.at(-1)?.text, 'Dokuzdaki toplantı.');
});

test('work half done is not cut off: the message waits for it, unless it says stop', async (t) => {
  for (const insisted of [false, true]) {
    await t.test(insisted ? 'dur, …' : 'waits', async (one) => {
      await calling(one);
      await answering('Sepete ekliyorum.', false);
      event({ type: 'tool', id: 't', title: 'Tarayıcı', kind: 'browser' });
      event({ type: 'tool', id: 't', status: 'in_progress' });
      await settle();
      assert.deepEqual(given(), ['Sepete ekliyorum.'], 'said before the step, not after it');
      voiced(1);
      speaks();
      said(insisted ? 'Dur, öbürünü al.' : 'Bir de çay al.');
      await settle();
      if (insisted) {
        assert.ok(asked.includes('cancel'));
        assert.equal(sent.at(-1)?.text, 'Dur, öbürünü al.');
        return;
      }
      assert.ok(!asked.includes('cancel'));
      assert.equal(sent.length, 1);
      assert.match(useVoiceCall.getState().note ?? '', /elimdeki iş bitince/);
      event({ type: 'done', reason: 'end_turn' });
      state(false);
      await settle();
      assert.equal(sent.at(-1)?.text, 'Bir de çay al.');
      assert.equal(useVoiceCall.getState().note, null);
    });
  }
});

test('a card waits on the person’s hand: "evet" said to it answers nothing', async (t) => {
  await calling(t);
  await answering('Ödemeye geçiyorum.', false);
  event({ type: 'permission', id: 'p', title: 'Öde', kind: 'browser', paths: [], options: [] });
  await settle();
  assert.equal(phase(), 'asking');
  speaks();
  said('Evet onayla.');
  await settle();
  assert.equal(phase(), 'asking');
  assert.equal(useVoiceCall.getState().over, false);
  assert.equal(sent.length, 1);
});

test('its voice heard back again and again: the call goes on a turn at a time', async (t) => {
  await calling(t);
  await answering('Yarın iki toplantın var. İlki dokuzda.');
  voiced(1);
  for (let time = 0; time < 2; time += 1) {
    speaks();
    said('yarın iki toplantın var');
  }
  assert.equal(useVoiceCall.getState().through, false);
  assert.equal(asked.at(-1), 'hold');
  assert.equal(phase(), 'speaking', 'and Pyn goes on');
});

test('muted while it speaks: the microphone is let go and Pyn goes on; unmuted, it hears through again', async (t) => {
  await calling(t);
  await answering('Yarın iki toplantın var. İlki dokuzda.');
  voiced(1);
  speaks();
  useVoiceCall.getState().toggleMute();
  assert.equal(asked.at(-1), 'let go');
  assert.equal(useVoiceCall.getState().over, false);
  said('Bunu duyma.');
  await settle();
  assert.equal(sent.length, 1);
  useVoiceCall.getState().toggleMute();
  assert.equal(asked.at(-1), 'listen through');
});

test('Windows’ voice: a turn at a time, nothing heard while it answers', async (t) => {
  await calling(t, []);
  assert.equal(useVoiceCall.getState().through, false);
  said('Yarın ne var?');
  await settle();
  assert.deepEqual(asked, ['start', 'listen', 'hold']);
  speaks();
  said('Bir de şunu.');
  await settle();
  assert.equal(sent.length, 1);
  assert.equal(useVoiceCall.getState().over, false);
});
