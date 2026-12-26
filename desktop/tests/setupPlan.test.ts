import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import test from 'node:test';
import { type ListenerSeen, PART_MB, type SetupJob, type SetupPart, type SetupPlan, type SetupStatus, partsMissing, WAKE_DEFAULT, wakePhraseLabel, withPart } from '../shared/setup';
import { readSettings, updateSettings } from '../electron/services/settings';
import { heardListening, holdPlan, onPlan, type PlanHands, planNow, resumePlan, startPlan, tidyParts } from '../electron/services/setupPlan';

/**
 * Everything chosen set up in a row (electron/services/setupPlan.ts): in order, each once; what fails takes with it
 * only what needs it; closed in the middle, the rest goes on at the next start.
 */

const VOICE = { installed: false, on: true, wake: false, auto: true, engine: null, model: null, commands: null, wakePhrase: 'hey-pyn', natural: { installed: false, languages: [], downloadMb: 415, name: '', source: '', license: '', licenseUrl: '' } };
const status = (over: Record<string, unknown> = {}): SetupStatus =>
  ({ python: true, pythonWanting: null, pythonBundled: '3.13.1', vault: true, engine: { installed: null, bundled: '1.0.80' }, voice: null, voiceSupported: true, meaning: null, job: null, ...over }) as unknown as SetupStatus;
const INSTALLED = { engine: { installed: '1.0.80', bundled: '1.0.80' }, voice: VOICE, meaning: { installed: false, downloadMb: 250, passages: 0, waiting: 0 } };

test('what is missing: all of it at first; off Windows no voice; nothing an engine up to date does not know; nothing without a Python to be had', () => {
  assert.deepEqual(partsMissing(status(), false), ['memory', 'voice', 'naturalVoice', 'wake', 'meaning']);
  assert.deepEqual(partsMissing(status({ python: false }), false), ['memory', 'voice', 'naturalVoice', 'wake', 'meaning'], 'Python comes with the memory');
  assert.deepEqual(partsMissing(status({ python: false, pythonBundled: null }), false), []);
  assert.deepEqual(partsMissing(status({ voiceSupported: false }), false), ['memory', 'meaning']);
  assert.deepEqual(partsMissing(status(INSTALLED), false), ['voice', 'naturalVoice', 'wake', 'meaning']);
  assert.deepEqual(partsMissing(status({ ...INSTALLED, voice: null, meaning: null }), false), []);
  const all = { ...INSTALLED, voice: { ...VOICE, installed: true, wake: true, natural: { ...VOICE.natural, installed: true } }, meaning: { ...INSTALLED.meaning, installed: true } };
  assert.deepEqual(partsMissing(status(all), true), []);
  assert.deepEqual(partsMissing(status(all), false), ['wake'], 'on, but the person has not let it listen');
  assert.deepEqual(partsMissing(status({ vault: false }), false), []);
  assert.deepEqual(partsMissing(null, true), []);
});

test('ticking one brings what it needs, unticking one takes what needs it; what is there already is not asked for', () => {
  const offered: SetupPart[] = ['memory', 'voice', 'naturalVoice', 'wake', 'meaning'];
  assert.deepEqual(withPart(offered, 'voice', false, offered), ['memory', 'meaning']);
  assert.deepEqual(withPart(offered, 'memory', false, offered), []);
  assert.deepEqual(withPart([], 'wake', true, offered), ['memory', 'voice', 'wake']);
  assert.deepEqual(withPart(['naturalVoice', 'meaning'], 'meaning', false, ['naturalVoice', 'meaning']), ['naturalVoice'], 'voice typing is there');
  assert.deepEqual(withPart([], 'naturalVoice', true, ['naturalVoice', 'meaning']), ['naturalVoice']);
});

test('a list from a window or the settings file is only parts, each once, in the order they are set up', () => {
  assert.deepEqual(tidyParts(['wake', 'memory', 'wake', 'rm -rf', 7]), ['memory', 'wake']);
  for (const junk of [null, 'memory', { 0: 'memory' }, 3]) assert.deepEqual(tidyParts(junk), []);
});

test('the sizes said before the engine is there are the engine’s own', () => {
  const engine = (name: string) => fs.readFileSync(`../template/.claude/scripts/${name}`, 'utf8');
  assert.equal(PART_MB.naturalVoice, Number(/^NATURAL_DOWNLOAD_MB = (\d+)/m.exec(engine('beyin_v3_ses.py'))?.[1]));
  assert.equal(WAKE_DEFAULT, /'uyandirma_sozu': '([^']+)'/.exec(engine('beyin_v3_ses.py'))?.[1]);
  assert.match(wakePhraseLabel(null), /Hey Pyn/, 'and the phrase the engine would listen for');
  assert.equal(PART_MB.meaning, Number(/'indirme_mb': (\d+)/.exec(engine('beyin_v3_anlam.py'))?.[1]));
});

/** The installs stood in for: what is there after each, what was asked for in which order. */
function machine(fails: Partial<Record<SetupJob | 'wake', string>> = {}, before: Partial<Record<SetupJob, () => void>> = {}) {
  const asked: string[] = [];
  let now = status({ python: false });
  const held: Array<SetupJob | null> = [];
  const hands: PlanHands = {
    idle: async () => undefined,
    status: async () => now,
    async install(job) {
      asked.push(job);
      before[job]?.();
      if (fails[job]) throw new Error(fails[job]);
      if (job === 'python') now = { ...now, python: true };
      if (job === 'engine') now = status(INSTALLED);
      if (job === 'voice') now = { ...now, voice: { ...now.voice, installed: true } as SetupStatus['voice'] };
      if (job === 'naturalVoice') now = { ...now, voice: { ...now.voice, natural: { ...now.voice?.natural, installed: true } } as SetupStatus['voice'] };
      if (job === 'meaning') now = { ...now, meaning: { ...INSTALLED.meaning, installed: true } };
    },
    async wake() {
      asked.push('wake');
      if (fails.wake === 'late') return false;
      return true;
    },
    holds: (job) => void held.push(job),
  };
  return { asked, hands, held };
}
const ended = () => new Promise<SetupPlan>((done) => {
  const stop = onPlan((plan) => {
    if (plan.now) return;
    stop();
    done(plan);
  });
});
const ALL: SetupPart[] = ['memory', 'voice', 'naturalVoice', 'wake', 'meaning'];
const vault = (name: string | null) => updateSettings((settings) => void Object.assign(settings, { vault: name, setupPlan: [] }));

test('all chosen are set up in a row, Python with the memory; nothing is left to go on with', async () => {
  vault('/kasa');
  const { asked, hands, held } = machine();
  const seen: Array<SetupPart | null> = [];
  const stop = onPlan((plan) => void (seen.at(-1) !== plan.now && seen.push(plan.now)));
  const over = ended();
  assert.equal(startPlan([...ALL].reverse(), hands), true);
  assert.deepEqual(readSettings().setupPlan, ALL, 'kept before anything is begun');
  assert.equal(startPlan(['meaning'], hands), false, 'one at a time');
  const plan = await over;
  stop();
  assert.deepEqual(asked, ['python', 'engine', 'voice', 'naturalVoice', 'wake', 'meaning']);
  assert.deepEqual(plan, { parts: ALL, done: ALL, failed: [], now: null });
  assert.deepEqual(planNow(), plan);
  assert.deepEqual(seen, [...ALL, null]);
  assert.equal(held.at(-1), null, 'the setup is free again');
  assert.deepEqual(readSettings().setupPlan, []);
  assert.equal(startPlan([], hands), false);
  assert.equal(resumePlan(hands), false);
});

test('one that fails says why and stops only what needs it; it is not begun again by itself', async () => {
  vault('/kasa');
  const { asked, hands } = machine({ voice: 'Bağlantı koptu.' });
  let over = ended();
  startPlan(ALL, hands);
  assert.deepEqual((await over).failed, [{ part: 'voice', error: 'Bağlantı koptu.' }, { part: 'naturalVoice', error: null }, { part: 'wake', error: null }]);
  assert.deepEqual(asked, ['python', 'engine', 'voice', 'meaning']);
  assert.deepEqual(readSettings().setupPlan, []);
  // The listener that did not say it hears: set up, and not said to be ready.
  over = ended();
  startPlan(['wake'], machine({ wake: 'late' }).hands);
  const late = await over;
  assert.deepEqual(late.done, []);
  assert.match(late.failed[0].error ?? '', /dinleyici/);
});

test('Cortex quitting in the middle finishes the one going on, and the next start goes on with the rest, not over again', async () => {
  vault('/kasa');
  const first = machine({}, { engine: holdPlan });
  let over = ended();
  startPlan(ALL, first.hands);
  assert.deepEqual((await over).done, ['memory']);
  assert.deepEqual(first.asked, ['python', 'engine']);
  assert.deepEqual(readSettings().setupPlan, ['voice', 'naturalVoice', 'wake', 'meaning']);
  const next = machine();
  await next.hands.install('engine');
  next.asked.length = 0;
  over = ended();
  assert.equal(resumePlan(next.hands), true);
  assert.deepEqual((await over).failed, []);
  assert.deepEqual(next.asked, ['voice', 'naturalVoice', 'wake', 'meaning']);
});

test('what is there already is not set up again; another vault chosen in the middle ends it, and nothing is left for it', async () => {
  vault('/kasa');
  const there = machine();
  await there.hands.install('engine');
  there.asked.length = 0;
  let over = ended();
  startPlan(['memory', 'meaning'], there.hands);
  assert.deepEqual((await over).done, ['memory', 'meaning']);
  assert.deepEqual(there.asked, ['meaning']);

  const moved = machine({}, { engine: () => updateSettings((settings) => void (settings.vault = '/baska')) });
  over = ended();
  startPlan(ALL, moved.hands);
  await over;
  assert.deepEqual(moved.asked, ['python', 'engine']);
  assert.deepEqual(readSettings().setupPlan, []);
  vault(null);
  updateSettings((settings) => void (settings.setupPlan = ['voice']));
  assert.equal(resumePlan(moved.hands), false, 'no vault, nothing to set up in');
});

test('the wake phrase is ready when the listener says it hears, now or in a while; one that never says so is not', async () => {
  const seen = (ses: string, uyandirma: boolean, missing = false) => ({ word: { ses, uyandirma }, missing, hotkey: null }) as unknown as ListenerSeen;
  const changes = new Set<(one: ListenerSeen) => void>();
  const subscribe = (listener: (one: ListenerSeen) => void) => {
    changes.add(listener);
    return () => changes.delete(listener);
  };
  assert.equal(await heardListening(() => seen('hazir', true), subscribe, 1_000), true);
  assert.equal(changes.size, 0);
  const later = heardListening(() => seen('yukleniyor', false), subscribe, 5_000);
  for (const one of [seen('yukleniyor', true), seen('hazir', false), seen('hazir', true, true), seen('hazir', true)]) for (const tell of changes) tell(one);
  assert.equal(await later, true);
  assert.equal(await heardListening(() => seen('hata', false), subscribe, 20), false);
  assert.equal(changes.size, 0);
});
