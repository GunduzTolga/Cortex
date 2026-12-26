/**
 * "Sesi dene" (Settings › Voice typing): whether the microphone is heard, how surely "Hey Pyn" is recognised, what a
 * sentence is written as; and "Hey Pyn" learnt from the person's own voice. The vault engine's voice helper does it
 * (`beyin.py ses deneme`, its rehearse: electron/services/rehearsal.ts starts it and gives it the microphone's sound).
 * The sound stays in memory on this computer; what is learnt is kept as numbers, not as sound.
 */

/** What is tried: the phrase, a sentence, the phrase said to be learnt, ordinary words read beside it. */
export type Trial = 'phrase' | 'write' | 'teach' | 'talk';
/** What the window asks of the helper: a trial, nothing tried, what was learnt taken back. */
export type RehearsalAsk = Trial | 'rest' | 'forget';

/** The helper's own words for them. */
export const ASKED_AS: Record<RehearsalAsk, string> = { phrase: 'soz', write: 'yaz', teach: 'ogren', talk: 'siradan', rest: 'dur', forget: 'unut' };

export type RehearsalEvent =
  | { type: 'loading' }
  | { type: 'downloading'; mb: number; total: number }
  /** The microphone the app records from, by its name. */
  | { type: 'microphone'; name: string }
  | { type: 'level'; level: number }
  /** The phrase can be tried from now (`phrase`; not where its small models cannot be had); `taught`, when it was learnt. */
  | { type: 'ready'; phrase: boolean; taught: number | null }
  /** The model that writes is there too. */
  | { type: 'writer'; model: string | null }
  | { type: 'doing'; trial: Trial | null }
  /** Something was said while the phrase is tried: how sure it is of "Hey Pyn", and whether the window would open. */
  | { type: 'tried'; sure: number; opens: boolean }
  /** One said to be learnt: how many of how many; `miss`, why this one does not count. */
  | { type: 'lesson'; count: number; of: number; miss: 'long' | 'short' | null }
  | { type: 'talk'; seconds: number; of: number }
  /** Learnt: how many of those said opened the window before and after. Not `kept` where it would not help. */
  | { type: 'learnt'; before: number; after: number; of: number; kept: boolean; taught: number | null }
  | { type: 'forgotten' }
  | { type: 'writing' }
  /** What the sentence was written as; `silent`: nobody spoke. */
  | { type: 'written'; text: string; silent: boolean }
  /** The microphone could not record, or the model that writes did not load: said, and the rest goes on. */
  | { type: 'trouble'; message: string }
  | { type: 'ended'; message: string | null };

export interface RehearsalApi {
  start(): Promise<void>;
  ask(what: RehearsalAsk): Promise<void>;
  end(): Promise<void>;
}

const num = (value: unknown, fallback = 0): number => (typeof value === 'number' && Number.isFinite(value) ? value : fallback);
const share = (value: unknown): number => Math.max(0, Math.min(1, num(value)));
const when = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null);
const text = (value: unknown): string => (typeof value === 'string' ? value.trim() : '');

/** One line of the helper as an event; null for what the window has no use for. */
export function rehearsalEventOf(said: unknown): RehearsalEvent | null {
  if (!said || typeof said !== 'object' || Array.isArray(said)) return null;
  const word = said as Record<string, unknown>;
  switch (word.olay) {
    case 'yukleniyor':
      return { type: 'loading' };
    case 'indiriliyor':
      return { type: 'downloading', mb: num(word.mb), total: num(word.toplam) };
    case 'seviye':
      return { type: 'level', level: share(word.deger) };
    case 'hazir':
      return { type: 'ready', phrase: word.soz === true, taught: when(word.ogretildi) };
    case 'yazar':
      return { type: 'writer', model: text(word.aciklama) || null };
    case 'dinliyor':
      return { type: 'doing', trial: (Object.keys(ASKED_AS) as RehearsalAsk[]).find((one): one is Trial => ASKED_AS[one] === word.ne && one !== 'rest' && one !== 'forget') ?? null };
    case 'soz':
      return { type: 'tried', sure: share(word.puan), opens: word.acar === true };
    case 'ornek':
      return { type: 'lesson', count: num(word.no), of: num(word.gerek), miss: word.neden === 'uzun' ? 'long' : word.neden === 'kisa' ? 'short' : null };
    case 'siradan':
      return { type: 'talk', seconds: num(word.sn), of: num(word.gerek) };
    case 'ogrendi':
      return { type: 'learnt', before: num(word.once), after: num(word.sonra), of: num(word.kac), kept: word.kaydedildi === true, taught: when(word.ogretildi) };
    case 'unutuldu':
      return { type: 'forgotten' };
    case 'yaziliyor':
      return { type: 'writing' };
    case 'metin':
      return { type: 'written', text: text(word.metin), silent: word.neden === 'sessiz' };
    case 'hata':
      return { type: 'trouble', message: text(word.mesaj) };
    default:
      return null;
  }
}

export interface RehearsalState {
  /** The helper runs; `message`, why it stopped by itself. */
  on: boolean;
  message: string | null;
  download: { mb: number; total: number } | null;
  microphone: string;
  level: number;
  /** Whether the phrase can be tried; null until the helper says. */
  phrase: boolean | null;
  taught: number | null;
  writer: boolean;
  trouble: string;
  doing: Trial | null;
  /** The last ones said, the newest first. */
  tries: Array<{ sure: number; opens: boolean }>;
  lesson: { count: number; of: number; miss: 'long' | 'short' | null } | null;
  talk: { seconds: number; of: number } | null;
  learnt: { before: number; after: number; of: number; kept: boolean } | null;
  writing: boolean;
  written: { text: string; silent: boolean } | null;
}

export const RESTING: RehearsalState = {
  on: false,
  message: null,
  download: null,
  microphone: '',
  level: 0,
  phrase: null,
  taught: null,
  writer: false,
  trouble: '',
  doing: null,
  tries: [],
  lesson: null,
  talk: null,
  learnt: null,
  writing: false,
  written: null,
};

/**
 * A microphone's name as a person knows it, from Chromium's label: without the word for the default one before it, the
 * maker's numbers after it, and "Microphone (…)" around it. Empty where the label says no more than "Default".
 */
export function microphoneName(label: string): string {
  const name = label
    .trim()
    .replace(/^(?:default|varsayılan|communications|iletişim)(?:\s+-\s+|$)/iu, '')
    .replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)$/i, '');
  return name.match(/^(?:microphone|mikrofon|mic)\s*\((.+)\)$/iu)?.[1].trim() ?? name;
}

/** How many of the last ones said are kept on the screen. */
export const TRIES_SHOWN = 10;

/** The state after an event. */
export function rehearsed(state: RehearsalState, event: RehearsalEvent): RehearsalState {
  switch (event.type) {
    case 'loading':
      return { ...RESTING, on: true, microphone: state.microphone };
    case 'downloading':
      return { ...state, download: { mb: event.mb, total: event.total } };
    case 'microphone':
      return { ...state, microphone: microphoneName(event.name) };
    case 'level':
      return { ...state, level: event.level };
    case 'ready':
      return { ...state, phrase: event.phrase, taught: event.taught, download: null };
    case 'writer':
      return { ...state, writer: true, download: null };
    case 'doing':
      // Each trial begins afresh; the words read come after the phrase said, and what was said stays beside them.
      if (event.trial === 'phrase') return { ...state, doing: 'phrase', tries: [] };
      if (event.trial === 'write') return { ...state, doing: 'write', written: null };
      if (event.trial === 'teach') return { ...state, doing: 'teach', lesson: null, talk: null, learnt: null };
      return { ...state, doing: event.trial };
    case 'tried':
      return { ...state, tries: [{ sure: event.sure, opens: event.opens }, ...state.tries].slice(0, TRIES_SHOWN) };
    case 'lesson': {
      const lesson = { count: event.count, of: event.of, miss: event.miss };
      return { ...state, lesson, doing: lesson.count >= lesson.of ? null : state.doing };
    }
    case 'talk':
      return { ...state, talk: { seconds: event.seconds, of: event.of } };
    case 'learnt':
      return { ...state, doing: null, taught: event.taught, learnt: { before: event.before, after: event.after, of: event.of, kept: event.kept }, lesson: null, talk: null };
    case 'forgotten':
      return { ...state, taught: null, learnt: null };
    case 'writing':
      return { ...state, doing: null, writing: true };
    case 'written':
      return { ...state, doing: null, writing: false, written: { text: event.text, silent: event.silent } };
    case 'trouble':
      return { ...state, trouble: event.message };
    case 'ended':
      return { ...RESTING, message: event.message };
  }
}
