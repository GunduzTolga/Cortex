import { type ListenerSeen, PART_NEEDS, SETUP_PARTS, type SetupJob, type SetupPart, type SetupPlan, type SetupStatus, partsMissing } from '../../shared/setup';
import { readSettings, updateSettings } from './settings';

/**
 * Everything the person chose, set up one after the other without them (26 December: "yok sesi aç, yok modeli kur, yok
 * Pyn sesi kur": five buttons in three places, each waited for). Asked once - the first-run screen, or "Eksikleri kur"
 * in Settings - and run here, in the main process: the window may be closed. What is left is kept in the settings, so
 * Cortex closed or the computer restarted in the middle goes on at the next start.
 *
 * One that fails does not stop the others, only those that need it, and is not tried again by itself: a download the
 * network refuses would begin again at every start. The window says why, with "Yeniden dene".
 */

/** The installs as electron/ipc.ts runs them for a button, and how setting up is known to have ended well. */
export interface PlanHands {
  /** Resolves once no job is going on: one begun from a button is let finish, not refused by. */
  idle(): Promise<void>;
  status(): Promise<SetupStatus>;
  install(job: SetupJob): Promise<unknown>;
  /** The wake phrase turned on, and the listener heard to be listening for it; false where it did not say so in time. */
  wake(): Promise<boolean>;
  /** The job a plan is on, or null: between two of them the setup is still going on (services/setup.ts, setupBusy). */
  holds(job: SetupJob | null): void;
}

/** A sentence in the window's language, as the rest of the setup says its own. */
const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);
const JOB: Record<SetupPart, SetupJob> = { memory: 'engine', voice: 'voice', naturalVoice: 'naturalVoice', wake: 'voice', meaning: 'meaning' };

/** Whether the listener says, within `ms`, that it hears its microphone for the wake phrase and that its voice is ready. */
export function heardListening(read: () => ListenerSeen, changes: (listener: (seen: ListenerSeen) => void) => () => void, ms: number): Promise<boolean> {
  const hears = ({ word, missing }: ListenerSeen) => !missing && word?.ses === 'hazir' && word.uyandirma === true;
  return new Promise((resolve) => {
    let stop: () => void = () => undefined;
    const end = (heard: boolean) => {
      clearTimeout(timer);
      stop();
      resolve(heard);
    };
    const timer = setTimeout(() => end(false), ms);
    stop = changes((seen) => {
      if (hears(seen)) end(true);
    });
    if (hears(read())) end(true);
  });
}

let plan: SetupPlan | null = null;
let going = false;
let stopping = false;
const listeners = new Set<(plan: SetupPlan) => void>();

export function onPlan(listener: (plan: SetupPlan) => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The plan going on, or the last one of this run; null before any. */
export function planNow(): SetupPlan | null {
  return plan;
}

/** Cortex is quitting once the job going on is done: nothing more is begun, and the rest waits for the next start. */
export function holdPlan(): void {
  stopping = true;
}

/** The parts of a list that are parts, each once, in the order they are set up in. */
export function tidyParts(given: unknown): SetupPart[] {
  return Array.isArray(given) ? SETUP_PARTS.filter((part) => given.includes(part)) : [];
}

function told(next: SetupPlan): void {
  plan = next;
  for (const listener of listeners) listener(next);
}

const keep = (left: SetupPart[]) => updateSettings((settings) => void (settings.setupPlan = left));

/** Begins with what was chosen, and returns at once; false where a plan is going on already, or nothing was chosen. */
export function startPlan(chosen: unknown, hands: PlanHands): boolean {
  const parts = tidyParts(chosen);
  if (going || !parts.length) return false;
  going = true;
  stopping = false;
  keep(parts);
  told({ parts, done: [], failed: [], now: parts[0] });
  void run(parts, readSettings().vault, hands);
  return true;
}

/** At the app's start: what was left when Cortex closed in the middle. */
export function resumePlan(hands: PlanHands): boolean {
  return readSettings().vault ? startPlan(readSettings().setupPlan, hands) : false;
}

async function run(parts: SetupPart[], vault: string | null, hands: PlanHands): Promise<void> {
  const done: SetupPart[] = [];
  const failed: SetupPlan['failed'] = [];
  const left = () => parts.filter((part) => !done.includes(part) && !failed.some((one) => one.part === part));
  try {
    for (const part of parts) {
      // Another vault chosen meanwhile: what was asked for was asked for that one.
      if (stopping || readSettings().vault !== vault) break;
      told({ parts, done: [...done], failed: [...failed], now: part });
      const need = PART_NEEDS[part];
      try {
        if (need && failed.some((one) => one.part === need)) failed.push({ part, error: null });
        else {
          hands.holds(JOB[part]);
          await setUp(part, hands);
          done.push(part);
        }
      } catch (err) {
        failed.push({ part, error: err instanceof Error ? err.message : String(err) });
      }
      // Kept as it goes: closed now, the next start begins with the next one.
      if (readSettings().vault === vault) keep(left());
    }
  } finally {
    if (readSettings().vault !== vault) keep([]);
    going = false;
    hands.holds(null);
    told({ parts, done: [...done], failed: [...failed], now: null });
  }
}

/** One part, unless it is there already: a plan gone on with after a restart, or chosen twice. */
async function setUp(part: SetupPart, hands: PlanHands): Promise<void> {
  await hands.idle();
  const status = await hands.status();
  if (part === 'wake') {
    if (!(await hands.wake())) throw new Error(say('Açıldı, ama dinleyici henüz duyduğunu söylemedi. Ayarlar → Sesle yazma\'ya bak.', 'It is turned on, but the listener has not said it hears yet. See Settings → Voice typing.'));
    return;
  }
  if (!partsMissing(status, true).includes(part)) return;
  if (part === 'memory' && !status.python) await hands.install('python');
  await hands.install(JOB[part]);
}
