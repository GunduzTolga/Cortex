import { type ChildProcess, spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { app, powerSaveBlocker } from 'electron';
import { engineFailureText } from '../../shared/engineError';
import { type MeetingDraft, type MeetingItem, type MeetingPrefs, type MeetingSide, type MeetingStatus, type MeetingTask, type MeetingTool, isOutTool, meetingPrefsOf } from '../../shared/meeting';
import { askOnce, modelFor, modelsOf } from './askOnce';
import { RATE } from './micCapture';
import { readSettings } from './settings';
import { runPython } from './setup';
import { othersWrite } from './undo';
import { vaultFilesChanged } from './vaultSync';
import { type CallLaunch, pcm16 } from './voiceCall';

/**
 * A meeting written down (shared/meeting.ts says what it is). One at a time, held here and not by the window: it goes
 * on with the window closed to the notification area.
 *
 * The sound goes from the hidden recording window (micWindow.ts, `meetingSound`) to the engine's voice helper
 * (`beyin.py ses toplanti`, its `meet`) as it comes, each piece with when in the meeting it was heard. Each line that
 * comes back is added to a file in the app's own folder at once, so a computer that goes off in the middle loses
 * seconds, not the meeting; the file goes when the note is saved or thrown away. The sound itself is in no file.
 *
 * What the note says is the engine's work (`beyin.py toplanti`): this side only carries its prompts to the model
 * (askOnce.ts: no tool in its hands) and the answers back.
 */

export interface MeetingSound {
  start(from: { microphone: string | null; system: boolean }, sound: (side: MeetingSide, samples: Float32Array) => void, trouble: (side: MeetingSide, why: string) => void): void;
  /** A source that stopped, asked for once more. */
  again(side: MeetingSide): void;
  stop(): void;
}

/** Said to the person as it is. */
export class MeetingRefusal extends Error {}

const SIDE = { me: 'ben', other: 'karsi' } as const;
const ENGINE_TIMEOUT_MS = 120_000;
const CHARS = { roomy: 12_000, small: 5_000 };
/** The helper started again after it stopped by itself, at most so many times in a meeting. */
const RESTARTS = 3;
const AGAIN_MS = 5_000;
const LEVEL_EVERY_MS = 120;
/** No sound at all from what the computer plays for this long: the meeting's app may play through another device. */
const QUIET_MS = 45_000;
const END_WAIT_MS = 3_000;
const NOTES_MOST = 8_000;
/** Claude's for a note, where the person names none: its quickest one is for smaller things (askOnce.ts). */
const CLAUDE_MODEL = 'sonnet';

interface Line {
  kim: 'ben' | 'karsi';
  bas: number;
  son: number;
  metin: string;
}
type Gap = Omit<Line, 'metin'>;

interface Meeting {
  id: string;
  vault: string;
  name: string;
  /** Local time, `YYYY-MM-DDTHH:MM:SS`. */
  startedAt: string;
  lines: Line[];
  gaps: Gap[];
  /** The person's own words, as last written. */
  notes: string;
}

const none = (): MeetingStatus => ({
  phase: 'off', name: '', seconds: 0, countingFrom: null, system: false, loading: null, behind: 0, lines: 0, notes: '', last: null, part: null, draft: null, silent: {}, trouble: null, unfinished: [],
});

let now: MeetingStatus = none();
let meeting: Meeting | null = null;
let helper: Helper | null = null;
let source: MeetingSound | null = null;
let launching: (() => CallLaunch | null) | null = null;
let prefs: MeetingPrefs = meetingPrefsOf(null);
let microphone: string | null = null;
let restarts = 0;
/** The answer the note was checked from, in the engine's own words: what `yaz` is given back. */
let checked: Record<string, unknown> | null = null;
/** The lines without what the microphone heard from the speakers, as the engine gave them back. */
let cleaned: Line[] | null = null;
let asking: AbortController | null = null;
let awake: number | null = null;
let tell: (status: MeetingStatus) => void = () => undefined;
let tellLevel: (levels: Record<MeetingSide, number>) => void = () => undefined;
let holding: (on: boolean) => void = () => undefined;
let notify: (title: string, body: string) => void = () => undefined;
const retries: Partial<Record<MeetingSide, ReturnType<typeof setTimeout>>> = {};
/** Where each side's sound is in the meeting: counted in samples from where it began, so late pieces are not late words. */
const heardTo: Partial<Record<MeetingSide, number>> = {};
let peaks: Record<MeetingSide, number> = { me: 0, other: 0 };
let levelAt = 0;
let otherHeardAt = 0;
let otherEver = false;

const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
const language = () => (readSettings().language === 'en' ? 'en' : 'tr');
const folder = () => path.join(app.getPath('userData'), 'toplanti');
const fileOf = (id: string) => path.join(folder(), `${id}.jsonl`);

export function onMeeting(status: typeof tell, level: typeof tellLevel, hold: typeof holding): void {
  tell = status;
  tellLevel = level;
  holding = hold;
}

/** Where the note's being ready is told when the window is not in front (electron/main.ts). */
export function onMeetingNotice(listener: typeof notify): void {
  notify = listener;
}

export function meetingStatus(): MeetingStatus {
  return { ...now, unfinished: now.phase === 'off' ? unfinished() : [] };
}

/** Whether a meeting is being heard, or what was heard is still being written: closing Cortex now would lose some of it. */
export const inMeeting = (): boolean => ['starting', 'recording', 'paused', 'finishing'].includes(now.phase);

function change(patch: Partial<MeetingStatus>): void {
  now = { ...now, ...patch };
  tell(meetingStatus());
}

const localTime = (when: Date) => {
  const two = (value: number) => String(value).padStart(2, '0');
  return `${when.getFullYear()}-${two(when.getMonth() + 1)}-${two(when.getDate())}T${two(when.getHours())}:${two(when.getMinutes())}:${two(when.getSeconds())}`;
};

// ------------------------------------------------------------------ kept until the person decides

function keep(row: Record<string, unknown>): void {
  if (!meeting) return;
  try {
    fs.appendFileSync(fileOf(meeting.id), `${JSON.stringify(row)}\n`, { mode: 0o600 });
  } catch (err) {
    console.error('[meeting] a line could not be kept', err);
  }
}

function readKept(id: string): Meeting | null {
  if (!/^[0-9a-f]{12}$/.test(id)) return null;
  let rows: Array<Record<string, unknown>>;
  try {
    rows = fs.readFileSync(fileOf(id), 'utf8').split('\n').flatMap((line) => {
      try {
        return line ? [JSON.parse(line) as Record<string, unknown>] : [];
      } catch {
        return []; // cut off as the computer went
      }
    });
  } catch {
    return null;
  }
  const head = rows[0]?.toplanti as Partial<Meeting> | undefined;
  if (typeof head?.vault !== 'string' || typeof head.startedAt !== 'string') return null;
  return {
    id,
    vault: head.vault,
    name: typeof head.name === 'string' ? head.name : '',
    startedAt: head.startedAt,
    lines: rows.flatMap((row) => (row.satir ? [row.satir as Line] : [])),
    gaps: rows.flatMap((row) => (row.atlanan ? [row.atlanan as Gap] : [])),
    notes: rows.reduce((last, row) => (typeof row.notlar === 'string' ? row.notlar : last), ''),
  };
}

/** Those of this vault, newest first; one in which nothing was said is no meeting, and its file goes. */
function unfinished(): MeetingStatus['unfinished'] {
  let names: string[];
  try {
    names = fs.readdirSync(folder());
  } catch {
    return [];
  }
  const found: MeetingStatus['unfinished'] = [];
  for (const name of names) {
    const one = name.endsWith('.jsonl') ? readKept(name.slice(0, -6)) : null;
    if (!one) continue;
    if (!one.lines.length && !one.notes) forget(one.id);
    else if (one.vault === readSettings().vault) found.push({ id: one.id, name: one.name, startedAt: one.startedAt, lines: one.lines.length });
  }
  return found.sort((a, b) => b.startedAt.localeCompare(a.startedAt));
}

function forget(id: string): void {
  fs.rmSync(fileOf(id), { force: true });
}

// ------------------------------------------------------------------ the helper

/** The engine's voice helper in its meeting mode; what it says goes to `heard`, its end to `ended` (null: it was over). */
class Helper {
  private readonly child: ChildProcess;
  private out = '';
  private err = '';
  private gone = false;

  constructor(launch: CallLaunch, heard: (said: Record<string, unknown>) => void, ended: (why: string | null) => void) {
    const child = spawn(launch.command, launch.args, { cwd: launch.cwd, env: launch.env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    this.child = child;
    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (data: string) => {
      this.out += data;
      const lines = this.out.split('\n');
      this.out = lines.pop() ?? '';
      for (const line of lines) {
        if (this.gone || !line.trim().startsWith('{')) continue;
        let said: unknown;
        try {
          said = JSON.parse(line);
        } catch {
          continue;
        }
        heard(said as Record<string, unknown>);
      }
    });
    child.stderr.on('data', (data: string) => (this.err = (this.err + data).slice(-4000)));
    child.stdin.on('error', () => undefined); // gone mid-write: its end says so
    const over = (why: string | null) => {
      if (this.gone) return;
      this.gone = true;
      ended(why);
    };
    child.on('error', (err) => over(err.message));
    // `close`, not `exit`: the last lines it wrote are read by then.
    child.on('close', (code) => over(code === 0 ? null : (this.err.trim().split(/\r?\n/).pop() ?? '').slice(0, 300) || say('Ses yardımcısı kapandı.', 'The voice helper stopped.')));
  }

  tooOld(): boolean {
    return /invalid choice: '?toplanti/.test(this.err);
  }

  write(value: Record<string, unknown>): void {
    const input = this.child.stdin;
    if (!this.gone && input && !input.destroyed && !input.writableEnded) input.write(`${JSON.stringify(value)}\n`);
  }

  /** Given up, with what waits in it; nothing more is heard from it. */
  drop(): void {
    this.write({ komut: 'kapat' });
    this.gone = true;
    this.child.stdin?.end();
    const timer = setTimeout(() => {
      if (this.child.exitCode === null && this.child.signalCode === null) this.child.kill();
    }, END_WAIT_MS);
    timer.unref?.();
  }
}

const num = (value: unknown): number => (typeof value === 'number' && Number.isFinite(value) ? value : 0);

function startHelper(): void {
  const launch = launching?.();
  if (!launch) throw new MeetingRefusal(say('Toplantıyı yazıya dökmek için önce Sesle yazma kurulmalı (Ayarlar → Cortex).', 'Voice typing has to be set up before a meeting can be written down (Settings → Cortex).'));
  const mine: Helper = new Helper(launch, (said) => helper === mine && heard(said), (why) => helper === mine && helperEnded(why));
  helper = mine;
}

function heard(said: Record<string, unknown>): void {
  if (!meeting) return;
  switch (said.olay) {
    case 'yukleniyor':
      microphone = typeof said.mikrofon === 'string' && said.mikrofon ? said.mikrofon : null;
      if (now.phase === 'starting') record();
      return;
    case 'indiriliyor':
      return change({ loading: { mb: num(said.mb), total: num(said.toplam) } });
    case 'hazir':
      return change({ loading: null });
    case 'geride':
      return change({ behind: num(said.sn) });
    case 'metin': {
      if (typeof said.metin !== 'string' || (said.kim !== 'ben' && said.kim !== 'karsi')) return;
      const line: Line = { kim: said.kim, bas: num(said.bas), son: num(said.son), metin: said.metin };
      meeting.lines.push(line);
      keep({ satir: line });
      return change({ lines: meeting.lines.length, last: { side: line.kim === 'ben' ? 'me' : 'other', text: line.metin } });
    }
    case 'atlandi':
      if (said.kim === 'ben' || said.kim === 'karsi') gap({ kim: said.kim, bas: num(said.bas), son: num(said.son) });
      return;
    case 'dolu':
      change({ trouble: say('Yazıya dökme bir saatten fazla geride kaldı; kayıt durduruldu. Buraya kadarı yazılıyor.', 'Writing fell more than an hour behind, and the recording was stopped. What was heard is being written.') });
      finishMeeting();
      return;
    case 'hata':
      // Its model would not load: starting it again would not either.
      helper?.drop();
      helper = null;
      return stopped(typeof said.mesaj === 'string' ? said.mesaj : say('Ses modeli açılamadı.', 'The voice model did not load.'));
    default:
  }
}

function gap(one: Gap): void {
  meeting?.gaps.push(one);
  keep({ atlanan: one });
}

/** The helper is gone: the meeting was over and all is written, or it stopped by itself, and another takes its place. */
function helperEnded(why: string | null): void {
  const old = helper;
  helper = null;
  if (now.phase === 'finishing' && why === null) {
    void makeNote();
    return;
  }
  if (inMeeting() && now.phase !== 'finishing' && restarts < RESTARTS && !old?.tooOld()) {
    restarts += 1;
    console.warn(`[meeting] the voice helper stopped (${why ?? 'no reason'}); started again`);
    const at = seconds();
    gap({ kim: now.system ? 'karsi' : 'ben', bas: at, son: at });
    try {
      startHelper();
      return;
    } catch {
      /* said below */
    }
  }
  stopped(
    old?.tooOld()
      ? say('Kasadaki motor toplantı notundan önceki bir sürüm: Ayarlar → Cortex’ten güncelle.', 'The vault’s engine is from before meeting notes: update it in Settings → Cortex.')
      : (now.trouble ?? why ?? say('Ses yardımcısı kapandı.', 'The voice helper stopped.')),
  );
}

/** It cannot go on: what was written until now is made into a note; with nothing written, there is only why. */
function stopped(trouble: string): void {
  letGo();
  if (meeting?.lines.length || meeting?.notes) {
    void makeNote(trouble);
    return;
  }
  if (meeting) forget(meeting.id);
  meeting = null;
  now = none();
  change({ trouble });
}

// ------------------------------------------------------------------ recording

const seconds = () => now.seconds + (now.countingFrom ? (Date.now() - now.countingFrom) / 1000 : 0);

function record(): void {
  delete heardTo.me;
  delete heardTo.other;
  otherHeardAt = Date.now();
  change({ phase: 'recording', countingFrom: Date.now(), silent: {} });
  holding(true);
  // The computer does not sleep in the middle of it; its screen may.
  awake ??= powerSaveBlocker.start('prevent-app-suspension');
  source?.start({ microphone, system: now.system }, sound, quiet);
}

function sound(side: MeetingSide, samples: Float32Array): void {
  if (now.phase !== 'recording') return;
  const length = samples.length / RATE;
  const clock = seconds() - length;
  // Where this side's sound got to; behind the clock by a second, it stopped for a while (another headset) and goes on from here.
  let at = heardTo[side] ?? Math.max(0, clock);
  if (clock - at > 1) at = clock;
  heardTo[side] = at + length;
  helper?.write({ ses: pcm16(samples).toString('base64'), kim: SIDE[side], an: Math.round(at * 1000) / 1000 });
  let peak = 0;
  for (const one of samples) peak = Math.max(peak, Math.abs(one));
  peaks[side] = Math.max(peaks[side], peak);
  if (side === 'other' && peak > 0.0005) otherEver = true;
  if (now.silent[side] && (side === 'me' || peak > 0.0005)) {
    const silent = { ...now.silent };
    delete silent[side];
    change({ silent });
  }
  if (Date.now() - levelAt < LEVEL_EVERY_MS) return;
  levelAt = Date.now();
  tellLevel({ me: Math.min(1, peaks.me), other: Math.min(1, peaks.other) });
  peaks = { me: 0, other: 0 };
  if (now.system && !now.silent.other && !otherEver && Date.now() - otherHeardAt > QUIET_MS) {
    change({ silent: { ...now.silent, other: say('Bilgisayardan hiç ses gelmiyor. Toplantı uygulamasının hoparlörü, Windows’un varsayılan çıkışıyla aynı olmalı.', 'No sound comes from the computer. The meeting app’s speaker has to be the one Windows uses by default.') } });
  }
}

/** A source stopped: said, and asked for again until it is back. */
function quiet(side: MeetingSide, why: string): void {
  if (now.phase !== 'recording') return;
  console.warn(`[meeting] no sound from ${side}: ${why}`);
  change({
    silent: {
      ...now.silent,
      [side]: side === 'me' ? say('Mikrofondan ses alınamıyor; yeniden deneniyor.', 'The microphone gives no sound; trying again.') : say('Bilgisayarın sesi alınamıyor; yeniden deneniyor.', 'The computer’s sound cannot be heard; trying again.'),
    },
  });
  clearTimeout(retries[side]);
  retries[side] = setTimeout(() => now.phase === 'recording' && source?.again(side), AGAIN_MS);
  retries[side]?.unref?.();
}

/** The microphone and the computer's sound let go. */
function letGo(): void {
  source?.stop();
  for (const side of ['me', 'other'] as const) clearTimeout(retries[side]);
  if (awake !== null) powerSaveBlocker.stop(awake);
  awake = null;
  now = { ...now, seconds: seconds(), countingFrom: null, silent: {} };
  holding(false);
}

export function startMeeting(name: unknown, choice: unknown, launch: () => CallLaunch | null, from: MeetingSound): void {
  if (now.phase !== 'off') throw new MeetingRefusal(say('Bir toplantı zaten açık.', 'A meeting is going on already.'));
  const vault = readSettings().vault;
  if (!vault) throw new MeetingRefusal(say('Önce bir kasa seç.', 'Choose a vault first.'));
  prefs = meetingPrefsOf(choice);
  launching = launch;
  source = from;
  restarts = 0;
  otherEver = false;
  startHelper();
  meeting = { id: randomBytes(6).toString('hex'), vault, name: typeof name === 'string' ? name.trim().slice(0, 120) : '', startedAt: localTime(new Date()), lines: [], gaps: [], notes: '' };
  fs.mkdirSync(folder(), { recursive: true, mode: 0o700 });
  keep({ toplanti: { vault, name: meeting.name, startedAt: meeting.startedAt } });
  now = none();
  change({ phase: 'starting', name: meeting.name, system: prefs.system, loading: { mb: 0, total: 0 } });
}

/** The person's own notes, kept as they are written: a computer that goes off loses none of them. */
export function jotMeeting(notes: unknown): void {
  if (!meeting || typeof notes !== 'string' || notes === meeting.notes) return;
  meeting.notes = notes.slice(0, NOTES_MOST);
  keep({ notlar: meeting.notes });
  change({ notes: meeting.notes });
}

export async function meetingModels(tool: unknown): Promise<{ models: string[]; loaded: string[] }> {
  const { tool: one } = meetingPrefsOf({ tool });
  if (!one) return { models: [], loaded: [] };
  const { models, loaded } = await modelsOf(one);
  return { models, loaded };
}

export function pauseMeeting(): void {
  if (now.phase !== 'recording') return;
  letGo();
  helper?.write({ komut: 'dur' });
  change({ phase: 'paused' });
}

export function resumeMeeting(): void {
  if (now.phase === 'paused') record();
}

export function finishMeeting(): void {
  if (!['starting', 'recording', 'paused'].includes(now.phase)) return;
  letGo();
  helper?.write({ komut: 'bitir' });
  change({ phase: 'finishing' });
}

/** Cortex is closing: the helper goes; the lines written so far stay for the next start. */
export function leaveMeeting(): void {
  asking?.abort();
  if (now.phase === 'off') return;
  letGo();
  helper?.drop();
  helper = null;
}

// ------------------------------------------------------------------ the note

const items = (value: unknown, field: string): Array<Record<string, unknown> & MeetingItem> =>
  (Array.isArray(value) ? value : []).flatMap((one: Record<string, unknown>) => (typeof one?.[field] === 'string' ? [{ ...one, text: one[field] as string, at: typeof one.an === 'string' ? one.an : '' }] : []));

function draftOf(raw: Record<string, unknown>): MeetingDraft {
  const plain = (one: MeetingItem): MeetingItem => ({ text: one.text, at: one.at });
  return {
    title: typeof raw.baslik === 'string' ? raw.baslik : '',
    summary: typeof raw.ozet === 'string' ? raw.ozet : '',
    decisions: items(raw.kararlar, 'metin').map(plain),
    tasks: items(raw.isler, 'is').map((one): MeetingTask => ({ ...plain(one), who: typeof one.kim === 'string' ? one.kim : null, due: typeof one.son_tarih === 'string' ? one.son_tarih : null })),
    open: items(raw.acik, 'metin').map(plain),
  };
}

function engine(vault: string, args: string[], input: Record<string, unknown>): Promise<Record<string, unknown>> {
  return runPython([path.join(vault, 'beyin.py'), 'toplanti', ...args, '--dil', language(), '--file', '-', '--json'], { cwd: vault, timeout: ENGINE_TIMEOUT_MS, input: JSON.stringify(input) });
}

const given = (one: Meeting) => ({ ad: one.name, basladi: one.startedAt, kisi: readSettings().userName, satirlar: one.lines, atlanan: one.gaps, notlar: one.notes, sn: Math.round(now.seconds) });

/** The words made into a note by the chosen model; without one, or where it fails, the words alone are there to keep. */
async function makeNote(before: string | null = null): Promise<void> {
  const mine = meeting;
  if (!mine) return;
  asking?.abort();
  const stop = new AbortController();
  asking = stop;
  const going = () => {
    if (stop.signal.aborted || meeting !== mine) throw new Error('aborted');
  };
  checked = null;
  cleaned = null;
  change({ phase: 'noting', draft: null, part: null, behind: 0, loading: null, trouble: before });
  try {
    const { tool } = prefs;
    const model = prefs.model ?? (tool === 'claude' ? CLAUDE_MODEL : null);
    // Only a model server on this computer may have been loaded with little room.
    const roomy = !tool || isOutTool(tool) || (await modelFor(tool, model).catch(() => ({ roomy: false }))).roomy;
    going();
    const made = await engine(mine.vault, ['hazirla', '--metin', String(roomy ? CHARS.roomy : CHARS.small)], { toplanti: given(mine) });
    going();
    if (made.status !== 'tamam') {
      change({ phase: 'review', lines: 0, trouble: before ?? say('Hiç konuşma duyulmadı.', 'Nobody was heard speaking.') });
      return;
    }
    // The lines as the engine keeps them, the speakers' words out of the person's side: what the model's numbers count.
    const lines = made.satirlar as Line[];
    cleaned = lines;
    const toplanti = { ...given(mine), satirlar: lines };
    change({ lines: lines.length });
    if (!tool) return change({ phase: 'review' });
    const ask = async (one: Record<string, unknown>) => {
      const answer = await askOnce({ tool, model, system: String(one.sistem), user: String(one.istem), temperature: 0.2, tokens: 2500, signal: stop.signal });
      going();
      return answer;
    };
    const parts = made.parcalar as Array<Record<string, unknown>>;
    let last = parts[0];
    if (parts.length > 1) {
      const answers: string[] = [];
      for (const one of parts) {
        change({ part: { done: answers.length, of: parts.length } });
        answers.push(await ask(one));
      }
      change({ part: { done: parts.length, of: parts.length } });
      last = await engine(mine.vault, ['birlestir'], { toplanti, cevaplar: answers });
      going();
      if (last.status !== 'tamam') throw new Error(say('Model okunabilir bir not yazmadı.', 'The model wrote no note that could be read.'));
    }
    for (let turn = 0; ; turn += 1) {
      const answer = await engine(mine.vault, ['denetle'], { toplanti, cevap: await ask(last) });
      going();
      if (answer.status === 'tamam') {
        checked = answer.taslak as Record<string, unknown>;
        const draft = draftOf(checked);
        const lost = Array.isArray(last.kayip) && last.kayip.length ? say(`Toplantının ${last.kayip.length} bölümü okunamadı; o bölümler notta eksik.`, `${last.kayip.length} parts of the meeting could not be read and are missing from the note.`) : null;
        change({ phase: 'review', draft, name: mine.name || draft.title, part: null, trouble: before ?? lost });
        notify(say('Toplantı notu hazır', 'The meeting’s note is ready'), say(`${now.name}: bak, kaydet.`, `${now.name}: look at it and save it.`));
        return;
      }
      if (turn) throw new Error(say('Model okunabilir bir not yazmadı.', 'The model wrote no note that could be read.'));
    }
  } catch (err) {
    if (stop.signal.aborted || meeting !== mine) return;
    const said = String((err as Error)?.message ?? err);
    change({ phase: 'review', part: null, trouble: (engineFailureText(said, language()) ?? said).slice(0, 300) });
  } finally {
    if (asking === stop) asking = null;
  }
}

export function noteMeeting(tool: unknown, model: unknown): void {
  if (now.phase !== 'review' || !meeting) return;
  prefs = { ...prefs, ...pickOf(tool, model) };
  void makeNote();
}

const pickOf = (tool: unknown, model: unknown): { tool: MeetingTool | null; model: string | null } => {
  const picked = meetingPrefsOf({ tool, model });
  return { tool: picked.tool, model: picked.model };
};

export async function saveMeeting(choice: unknown): Promise<{ path: string; tasks: number }> {
  const mine = meeting;
  if (now.phase !== 'review' || !mine) throw new MeetingRefusal(say('Kaydedilecek bir toplantı yok.', 'There is no meeting to save.'));
  const asked = choice && typeof choice === 'object' ? (choice as Record<string, unknown>) : {};
  const picked = Array.isArray(asked.tasks) ? asked.tasks : [];
  const transcript = asked.transcript !== false || !checked;
  const name = typeof asked.name === 'string' ? asked.name.trim().slice(0, 120) : mine.name;
  const taslak = checked ? { ...checked, isler: (Array.isArray(checked.isler) ? checked.isler : []).map((one: object, number) => ({ ...one, sec: picked.includes(number) })) } : null;
  othersWrite(); // an answer going on in the chat did not write this
  const done = await engine(mine.vault, ['yaz'], { toplanti: { ...given(mine), ad: name, satirlar: cleaned ?? mine.lines }, taslak, dokum: transcript, ozel: asked.isPrivate === true });
  const file = done.not ?? done.dokum;
  if (done.status !== 'yazildi' || typeof file !== 'string') throw new Error(say('Toplantı kasaya yazılamadı.', 'The meeting could not be written into the vault.'));
  over(mine);
  vaultFilesChanged();
  return { path: file, tasks: Array.isArray(done.gorevler) ? done.gorevler.length : 0 };
}

function over(mine: Meeting): void {
  forget(mine.id);
  if (meeting !== mine) return;
  meeting = null;
  checked = null;
  now = none();
  change({});
}

export function discardMeeting(): void {
  const mine = meeting;
  if (!mine) {
    now = none();
    return change({});
  }
  asking?.abort();
  if (inMeeting()) letGo();
  helper?.drop();
  helper = null;
  over(mine);
}

export function takeUpMeeting(id: unknown, tool: unknown, model: unknown): void {
  if (now.phase !== 'off') return;
  const kept = readKept(String(id));
  if (!kept || kept.vault !== readSettings().vault) throw new MeetingRefusal(say('Bu toplantı artık yok.', 'That meeting is gone.'));
  meeting = kept;
  prefs = { ...prefs, ...pickOf(tool, model) };
  now = { ...none(), name: kept.name, notes: kept.notes, lines: kept.lines.length, seconds: Math.max(0, ...kept.lines.map((one) => one.son)) };
  void makeNote();
}

export function dropMeeting(id: unknown): void {
  if (/^[0-9a-f]{12}$/.test(String(id)) && meeting?.id !== id) forget(String(id));
  change({});
}

/** For the tests: as at a start. */
export function forgetMeeting(): void {
  leaveMeeting();
  meeting = null;
  checked = null;
  now = none();
}
