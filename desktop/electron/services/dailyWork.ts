import fs from 'node:fs';
import path from 'node:path';
import { app } from 'electron';
import { dailyPrefsOf, NO_DAILY, type DailyBrief, type DailyPrefs, type DailySorted, type DailyStatus, type DailyTask } from '../../shared/dailyWork';
import { engineFailureText } from '../../shared/engineError';
import { askOnce, modelFor } from './askOnce';
import { readSettings, updateSettings } from './settings';
import { installedVersion, runPython } from './setup';
import { othersWrite } from './undo';
import { syncVaultNow, vaultFilesChanged } from './vaultSync';

/**
 * Pyn's daily work without a server (shared/dailyWork.ts): what a server's timers did, done by this computer while it
 * is on. Nothing is tied to an hour, so a computer that was off misses nothing: is a card waiting, is last week's note
 * missing. In step with the vault's remote first, so what another computer did is not done again, and after, so the
 * phone has it.
 *
 * The rules, the prompts and every write are the engine's (`beyin.py gunluk`). What goes between is text: a prompt to
 * a model with no tools (services/askOnce.ts), its answer back on the engine's input. A card is a question of its own,
 * so what one page says cannot touch another's.
 */

const EVERY_MS = 30 * 60_000;
const FIRST_MS = 20_000;
const AFTER_CHANGE_MS = 20_000;
const ENGINE_TIMEOUT_MS = 5 * 60_000;
const CARDS = 5;
/** Asked of a model in a day at most: a loop, or an inbox of hundreds, does not eat the person's quota. */
const ASKS_A_DAY = 40;
const WEEK_TRIES = 2;
const KEPT = 30;
const KEPT_MS = 2 * 86_400_000;
/** The notification waits for the morning; a computer on through the night says nothing at midnight. */
const MORNING = 8;
const CHARS = { roomy: 12_000, small: 5_000 };

/** What this machine remembers of the work, beside the settings; the vault holds the work itself. */
interface Kept {
  vault: string | null;
  lastRunAt: number | null;
  sorted: DailySorted[];
  day: string;
  asks: number;
  /** Times last week's note was asked for today. */
  weekTries: number;
  /** The day the notification was last shown. */
  noticeDay: string;
}

const NONE: Kept = { vault: null, lastRunAt: null, sorted: [], day: '', asks: 0, weekTries: 0, noticeDay: '' };

let kept: Kept | null = null;
let brief: DailyBrief | null = null;
let trouble: string | null = null;
let running: Promise<void> | null = null;
let stopping: AbortController | null = null;
let every: ReturnType<typeof setInterval> | null = null;
let soon: ReturnType<typeof setTimeout> | null = null;
let tell: (status: DailyStatus) => void = () => undefined;
let notify: (title: string, body: string) => void = () => undefined;

const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
const file = () => path.join(app.getPath('userData'), 'daily-work.json');

/** Where the window hears every change. */
export function onDailyWork(listener: (status: DailyStatus) => void): void {
  tell = listener;
}
/** Where the morning's notification is shown (electron/main.ts). */
export function onDailyNotice(listener: (title: string, body: string) => void): void {
  notify = listener;
}

/** `YYYY-MM-DD` of a moment, in local time. */
export const dayOf = (when: Date): string => `${when.getFullYear()}-${String(when.getMonth() + 1).padStart(2, '0')}-${String(when.getDate()).padStart(2, '0')}`;

function memory(): Kept {
  if (!kept) {
    try {
      const raw = JSON.parse(fs.readFileSync(file(), 'utf8')) as Partial<Kept> | null;
      kept = {
        vault: typeof raw?.vault === 'string' ? raw.vault : null,
        lastRunAt: typeof raw?.lastRunAt === 'number' ? raw.lastRunAt : null,
        sorted: Array.isArray(raw?.sorted) ? raw.sorted.filter((one) => one && typeof one.at === 'number' && typeof one.title === 'string') : [],
        day: typeof raw?.day === 'string' ? raw.day : '',
        asks: typeof raw?.asks === 'number' ? raw.asks : 0,
        weekTries: typeof raw?.weekTries === 'number' ? raw.weekTries : 0,
        noticeDay: typeof raw?.noticeDay === 'string' ? raw.noticeDay : '',
      };
    } catch {
      kept = { ...NONE };
    }
  }
  const vault = readSettings().vault;
  if (kept.vault !== vault) {
    // Another vault: its cards and its summary are its own. The day's asks are the person's quota, whichever vault.
    kept = { ...NONE, vault, day: kept.day, asks: kept.asks };
    brief = null;
    trouble = null;
  }
  const today = dayOf(new Date());
  if (kept.day !== today) {
    kept.day = today;
    kept.asks = 0;
    kept.weekTries = 0;
  }
  kept.sorted = kept.sorted.filter((one) => one.at > Date.now() - KEPT_MS).slice(0, KEPT);
  return kept;
}

function remember(): void {
  if (!kept) return;
  try {
    const next = `${file()}.new`;
    fs.writeFileSync(next, JSON.stringify(kept, null, 1));
    fs.renameSync(next, file());
  } catch (err) {
    console.error('[daily-work] could not be kept', err);
  }
}

export function dailyStatus(): DailyStatus {
  const { lastRunAt, sorted } = memory();
  // Yesterday's summary is not today's: gone until the engine has read the day anew.
  if (brief && brief.day !== dayOf(new Date())) brief = null;
  return { prefs: prefsNow(), running: running !== null, lastRunAt, trouble, sorted, brief };
}

const count = (value: unknown) => (typeof value === 'number' && value > 0 ? value : 0);
const text = (value: unknown) => (typeof value === 'string' && value ? value : null);

function tasksOf(value: unknown): DailyTask[] {
  return (Array.isArray(value) ? value : []).flatMap((one: Record<string, unknown>) =>
    typeof one?.path === 'string' && typeof one.baslik === 'string' && typeof one.son_tarih === 'string' && typeof one.gun === 'number'
      ? [{ path: one.path, title: one.baslik, due: one.son_tarih, days: one.gun }]
      : [],
  );
}

/** The engine's summary (`gunluk ozet --json`) as the window reads it. */
export function briefOf(raw: Record<string, unknown>): DailyBrief {
  return {
    day: String(raw.tarih ?? ''),
    late: tasksOf(raw.geciken),
    lateCount: count(raw.geciken_sayi),
    today: tasksOf(raw.bugun),
    todayCount: count(raw.bugun_sayi),
    soon: tasksOf(raw.yakin),
    soonCount: count(raw.yakin_sayi),
    waiting: count(raw.bekleyen_kart),
    privateCards: count(raw.ozel_kart),
    byHand: count(raw.elle_kart),
    stuck: count(raw.takilan_kart),
    rules: count(raw.kural_kart),
    weekNote: text(raw.hafta_notu),
  };
}

/** The notification's one line, or null when nothing is due: a day with nothing in it is not announced. */
export function noticeOf(day: DailyBrief, english: boolean): { title: string; body: string } | null {
  if (!day.lateCount && !day.todayCount) return null;
  const parts = english
    ? [day.todayCount ? `${day.todayCount} due today` : '', day.lateCount ? `${day.lateCount} late` : '']
    : [day.todayCount ? `bugün ${day.todayCount} iş` : '', day.lateCount ? `geciken ${day.lateCount} iş` : ''];
  const first = (day.today[0] ?? day.late[0])?.title;
  const said = parts.filter(Boolean).join(', ');
  return { title: english ? 'Good morning' : 'Günaydın', body: `${said.charAt(0).toUpperCase()}${said.slice(1)}${first ? `: ${first}` : ''}` };
}

/** Whether the engine's summary is read: for the morning card's tasks, and for what the inbox leaves aside. */
const looks = (prefs: DailyPrefs) => prefs.brief || prefs.inbox;

/** In the sample vault the day is shown and no model is asked, whatever the person chose for their own. */
function prefsNow(): DailyPrefs {
  const { daily, sampleFrom } = readSettings();
  return sampleFrom ? { ...NO_DAILY, brief: true } : daily;
}

/** What stops a run, said to the person; what is not one of these is a fault of one card, not of the run. */
class Stop extends Error {}

async function run(vault: string, prefs: DailyPrefs, signal: AbortSignal): Promise<void> {
  const engine = (args: string[], input?: string) =>
    runPython([path.join(vault, 'beyin.py'), 'gunluk', ...args, '--json'], { cwd: vault, timeout: ENGINE_TIMEOUT_MS, input });
  const going = () => {
    // Quitting, or another vault opened meanwhile: nothing more is written into this one.
    if (signal.aborted || readSettings().vault !== vault) throw new Stop('');
  };
  const language = readSettings().language === 'en' ? 'en' : 'tr';
  let wrote = false;
  let day: DailyBrief | null = null;
  const readDay = async () => briefOf(await engine(['ozet', ...(prefs.privateCards ? ['--ozel'] : [])]));

  const work = async () => {
    if (!prefs.inbox && !prefs.week) return;
    if (!prefs.tool) throw new Stop(say('Gelen kutusunu ve haftayı okuyacak aracı seç.', 'Pick the tool that reads the inbox and the week.'));
    const tool = prefs.tool;
    await syncVaultNow();
    going();
    const ask = async (one: Record<string, unknown>, tokens: number) => {
      const now = memory();
      if (now.asks >= ASKS_A_DAY) throw new Stop(say(`Bugünlük sınıra gelindi (${ASKS_A_DAY} soru); kalanlar yarın.`, `The day's limit was reached (${ASKS_A_DAY} questions); the rest tomorrow.`));
      now.asks += 1;
      remember();
      const answer = await askOnce({ tool, model: prefs.model, system: String(one.sistem), user: String(one.istem), temperature: 0.2, tokens, signal });
      going();
      return answer;
    };
    let chars: string | null = null;
    /** Asked only where there is something to read: a model server need not be up for an empty inbox. */
    const room = async () => (chars ??= String((await modelFor(tool, prefs.model)).roomy ? CHARS.roomy : CHARS.small));

    if (prefs.inbox) {
      day = await readDay();
      going();
      if (day.waiting) {
        const given = await engine(['sirada', '--limit', String(CARDS), '--dil', language, '--metin', await room(), ...(prefs.privateCards ? ['--ozel'] : [])]);
        wrote = true; // the cards' own state changed, sorted or not
        /** Cards the model failed at: one of them, or the model itself? One other card answered tells. */
        const failed: Array<{ id: string; err: unknown }> = [];
        let answered = false;
        for (const card of (Array.isArray(given.kartlar) ? given.kartlar : []) as Array<Record<string, unknown>>) {
          going();
          let answer: string;
          try {
            answer = await ask(card, 1200);
          } catch (err) {
            if (err instanceof Stop || signal.aborted) throw err;
            failed.push({ id: String(card.id), err });
            // Two in a row and none answered: the server is off, the sign-in is gone. The cards are not to blame.
            if (!answered && failed.length > 1) break;
            continue;
          }
          answered = true;
          othersWrite(); // an answer going on in the chat did not write this one
          const done = await engine(['uygula', String(card.id), '--file', '-'], answer);
          if (done.status !== 'islendi') continue; // counted by the engine, given up after three
          memory().sorted.unshift({ at: Date.now(), title: String(done.baslik ?? ''), summary: String(done.ozet ?? ''), note: text(done.not), task: text(done.gorev), isPrivate: done.ozel === true });
          remember();
          tell(dailyStatus());
        }
        if (failed.length && !answered) throw failed[0].err;
        // The others were answered, these not: counted as no answer, so one page a model chokes on is given up in time.
        for (const { id } of failed) await engine(['uygula', id, '--file', '-'], '');
      }
    }
    if (prefs.week) {
      going();
      const now = memory();
      if (now.weekTries < WEEK_TRIES) {
        const given = await engine(['hafta', '--dil', language, '--metin', String(CHARS.small)]);
        if (given.status === 'tamam') {
          // With more room, more of each record: read again only where the model takes it.
          const full = (await room()) === String(CHARS.roomy) ? await engine(['hafta', '--dil', language, '--metin', await room()]) : given;
          now.weekTries += 1;
          remember();
          const answer = await ask(full, 1800);
          othersWrite();
          const done = await engine(['hafta-yaz', String(full.hafta), '--dil', language, '--file', '-'], answer);
          wrote ||= done.status === 'yazildi';
        }
      }
    }
  };

  let stopped: unknown = null;
  try {
    await work();
  } catch (err) {
    stopped = err;
  }
  // The day's summary is no model's: it comes also when the model could not be asked. Read once where nothing changed since.
  if (looks(prefs) && !signal.aborted && readSettings().vault === vault) {
    try {
      brief = wrote || !day ? await readDay() : day;
      if (prefs.brief) announce(brief);
    } catch (err) {
      stopped ??= err;
    }
  }
  if (wrote) vaultFilesChanged();
  if (stopped) throw stopped;
}

function announce(day: DailyBrief): void {
  const now = memory();
  const word = noticeOf(day, readSettings().language === 'en');
  if (!word || now.noticeDay === now.day || new Date().getHours() < MORNING) return;
  now.noticeDay = now.day;
  remember();
  notify(word.title, word.body);
}

/** One round of everything switched on; asked while one goes on, that one. */
function round(): Promise<void> {
  if (running) return running;
  const { vault } = readSettings();
  const daily = prefsNow();
  if (!vault || !(daily.inbox || daily.week || daily.brief)) return Promise.resolve();
  stopping = new AbortController();
  const { signal } = stopping;
  running = (async () => {
    try {
      if (!fs.existsSync(vault) || !installedVersion(vault)) {
        trouble = say("Önce Cortex'i kasaya kur (Ayarlar → Cortex).", 'Set Cortex up in the vault first (Settings → Cortex).');
        return;
      }
      await run(vault, daily, signal);
      trouble = null;
    } catch (err) {
      const said = String((err as Error)?.message ?? err);
      if (!signal.aborted) trouble = (err instanceof Stop ? said : (engineFailureText(said, readSettings().language === 'en' ? 'en' : 'tr') ?? said)).slice(0, 300) || null;
    } finally {
      // Another vault opened meanwhile was not looked at.
      if (!signal.aborted && readSettings().vault === vault) {
        memory().lastRunAt = Date.now();
        remember();
      }
    }
  })().finally(() => {
    running = null;
    stopping = null;
    tell(dailyStatus());
  });
  tell(dailyStatus());
  return running;
}

function roundIn(ms: number): void {
  if (soon) clearTimeout(soon);
  soon = setTimeout(() => {
    soon = null;
    void round();
  }, ms);
  soon.unref?.();
}

export function setDailyWork(patch: unknown): DailyStatus {
  const given = patch && typeof patch === 'object' ? (patch as Record<string, unknown>) : {};
  const before = readSettings().daily;
  const next = dailyPrefsOf({ ...before, ...given });
  // Another tool answers to other names: its model is its own.
  if (next.tool !== before.tool && !('model' in given)) next.model = null;
  updateSettings((settings) => {
    settings.daily = next;
  });
  // Switched off, or another reader picked, while cards are being read: not one more goes to the one before.
  if ((before.inbox && !next.inbox) || (before.week && !next.week) || (before.privateCards && !next.privateCards) || next.tool !== before.tool || next.model !== before.model) stopping?.abort();
  if (!looks(next)) brief = null;
  trouble = null;
  // The day is read at once, asking nobody; a model is asked by the button or the next round, not by a switch touched.
  if (next.brief && !before.brief && !next.inbox && !next.week) void round();
  return dailyStatus();
}

export async function dailyNow(): Promise<DailyStatus> {
  await round();
  return dailyStatus();
}

/** The app started: gone through a little after, and every half hour from then. */
export function startDailyWork(): void {
  if (!every) every = setInterval(() => void round(), EVERY_MS);
  every.unref?.();
  roundIn(FIRST_MS);
}

/** Something in the vault changed: the summary read again a little after - a task done is not still said to be late. */
let changed: ReturnType<typeof setTimeout> | null = null;
export function dailyFilesChanged(): void {
  if (!looks(prefsNow()) || running) return;
  if (changed) clearTimeout(changed);
  changed = setTimeout(() => {
    changed = null;
    void readAgain();
  }, AFTER_CHANGE_MS);
  changed.unref?.();
}

async function readAgain(): Promise<void> {
  const { vault } = readSettings();
  const daily = prefsNow();
  if (!vault || !looks(daily) || running || !installedVersion(vault)) return;
  try {
    const day = briefOf(await runPython([path.join(vault, 'beyin.py'), 'gunluk', 'ozet', ...(daily.privateCards ? ['--ozel'] : []), '--json'], { cwd: vault, timeout: ENGINE_TIMEOUT_MS }));
    if (readSettings().vault !== vault) return;
    brief = day;
    tell(dailyStatus());
  } catch {
    /* the next round says what is wrong */
  }
}

/** The app is quitting: a model being asked is let go. What was not written is asked again the next time. */
export function stopDailyWork(): void {
  if (every) clearInterval(every);
  if (soon) clearTimeout(soon);
  if (changed) clearTimeout(changed);
  every = soon = changed = null;
  stopping?.abort();
}

/** The tests' own: what this run remembers dropped, as a new start would. */
export function forgetDailyWork(): void {
  kept = null;
  brief = null;
  trouble = null;
}
