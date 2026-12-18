import type { ChatEvent } from './chat';

/**
 * The voice call: the person speaks to Pyn and hears the answer, the chat beside it as it always is. Everything heard
 * stays on this computer. What was said is written by the vault engine's own Whisper, the one voice typing set up
 * (`beyin.py ses sohbet`, the helper's converse: electron/services/voiceCall.ts starts it and gives it the
 * microphone's sound); it becomes a message in the chat in front, sent as a typed one is; the answer is read aloud on
 * this machine only: with Pyn's own voice where it is installed (Piper, `beyin.py ses dogal-ses kur`: the helper writes
 * each sentence's sound and the window plays it, src/chat/speaker.ts), else with the operating system's own voices.
 * The helper keeps listening between sentences and says when someone spoke and paused; while Pyn answers it hears
 * nothing, so it never answers its own voice.
 */

/** The languages the window speaks, and Pyn's voice with it. */
export type CallLanguage = 'tr' | 'en';

export type VoiceCallEvent =
  /** The helper started, its model loading (a processor takes a while). */
  | { type: 'loading' }
  /** The model being fetched, the first time on this machine. */
  | { type: 'downloading'; mb: number; total: number }
  /** Whisper warm: listening can begin. `voices`: the languages Pyn's own voice speaks in (none from a helper before it). */
  | { type: 'ready'; model: string | null; voices: CallLanguage[] }
  | { type: 'listening' }
  /** Ten times a second while listening: how loud, 0 to 1, and whether someone is speaking. */
  | { type: 'level'; level: number; speech: boolean }
  /** Someone spoke and paused: what was said is being written. */
  | { type: 'heard' }
  /** What was said; `more` while one who has not paused is written in pieces. */
  | { type: 'said'; text: string; more: boolean }
  /** The microphone could not record. */
  | { type: 'microphone'; message: string }
  /** A piece of a sentence's sound in Pyn's voice (`say`): 16-bit mono samples at `rate`, in base64. */
  | { type: 'voice'; number: number; rate: number; samples: string }
  /** All of that sentence's sound was given. */
  | { type: 'spoken'; number: number }
  /** That sentence could not be said in Pyn's voice: Windows' says it. */
  | { type: 'voiceFailed'; number: number; message: string }
  /** The call is over: ended from here, or the helper stopped (`message`, why). */
  | { type: 'ended'; message: string | null };

export interface VoiceCallApi {
  /** The helper started and the microphone held for it; refused where there is no voice typing to use. */
  start(): Promise<void>;
  /** Listen from now: what came before is dropped. */
  listen(): Promise<void>;
  /** Stop listening: nothing heard is sent. While Pyn answers the microphone stays held; `release` (muted), it is let go. */
  hold(release?: boolean): Promise<void>;
  end(): Promise<void>;
  /** A sentence of the answer said in Pyn's own voice (`ready`'s `voices`): its sound comes back as `voice` events, numbered. */
  say(text: string, number: number, language: CallLanguage): Promise<void>;
  /** Pyn quiet: what it was given and has not said is dropped. */
  hush(): Promise<void>;
}

const num = (value: unknown, fallback = 0): number => (typeof value === 'number' && Number.isFinite(value) ? value : fallback);

/** One line of the helper (its converse's events) as the call's event; null for what the window has no use for. */
export function callEventOf(said: unknown): VoiceCallEvent | null {
  if (!said || typeof said !== 'object' || Array.isArray(said)) return null;
  const word = said as Record<string, unknown>;
  switch (word.olay) {
    case 'yukleniyor':
      return { type: 'loading' };
    case 'indiriliyor':
      return { type: 'downloading', mb: num(word.mb), total: num(word.toplam) };
    case 'hazir':
      return {
        type: 'ready',
        model: typeof word.aciklama === 'string' ? word.aciklama : null,
        voices: Array.isArray(word.konusur) ? word.konusur.filter((one): one is CallLanguage => one === 'tr' || one === 'en') : [],
      };
    case 'dinliyor':
      return { type: 'listening' };
    case 'seviye':
      return { type: 'level', level: Math.max(0, Math.min(1, num(word.deger))), speech: word.konusma === true };
    case 'duydu':
      return { type: 'heard' };
    case 'metin':
      return { type: 'said', text: typeof word.metin === 'string' ? word.metin.trim() : '', more: word.devam === true };
    case 'ses_parcasi':
      return typeof word.ses === 'string' && Number.isInteger(word.no) && num(word.hz) > 0
        ? { type: 'voice', number: word.no as number, rate: num(word.hz), samples: word.ses }
        : null;
    case 'soylendi':
      return Number.isInteger(word.no) ? { type: 'spoken', number: word.no as number } : null;
    case 'soylenemedi':
      return Number.isInteger(word.no) ? { type: 'voiceFailed', number: word.no as number, message: typeof word.mesaj === 'string' ? word.mesaj : '' } : null;
    case 'hata':
      return { type: 'ended', message: typeof word.mesaj === 'string' && word.mesaj ? word.mesaj : null };
    default:
      return null;
  }
}

/**
 * Names a voice reads by its own language's letters said as they are said: Turkish reads a C as "c" ("Cortex" was
 * "Djortex"), and English reads Pyn as "pin". Whole words only, whatever their case or the suffix after an apostrophe.
 */
const SAID_AS: Record<CallLanguage, Array<[RegExp, string]>> = {
  tr: [
    [/\bPyn\b/giu, 'Payn'],
    [/\bCortex\b/giu, 'Korteks'],
    [/\bClaude\b/giu, 'Klod'],
    [/\bCodex\b/giu, 'Kodeks'],
  ],
  en: [[/\bPyn\b/giu, 'Pine']],
};

/** A sentence as the voice is given it: the names it would misread spelled as they are said. */
export function saidAs(sentence: string, language: CallLanguage): string {
  return SAID_AS[language].reduce((text, [name, said]) => text.replace(name, said), sentence);
}

/** The answer to a spoken message, from the chat's events after it (`from`: the events the chat held before it). */
export interface AnswerSoFar {
  /** The answer's words so far, its messages a paragraph apart. */
  text: string;
  /** The turn is over: it answered, failed, or was stopped. */
  ended: boolean;
  /** A step it asks the person about, unanswered (its card in the chat). */
  asking: string | null;
}

export function answerSince(events: readonly ChatEvent[], from: number): AnswerSoFar {
  let text = '';
  let last: string | null = null;
  let ended = false;
  const asked = new Map<string, true>();
  for (let at = Math.max(0, from); at < events.length; at++) {
    const event = events[at];
    if (event.type === 'text') {
      if (last !== null && event.id !== last) text += '\n\n';
      text += event.text;
      last = event.id;
    } else if (event.type === 'permission') asked.set(event.id, true);
    else if (event.type === 'answered') asked.delete(event.id);
    else if (event.type === 'done' || event.type === 'error') ended = true;
  }
  const asking = [...asked.keys()].pop() ?? null;
  return { text, ended, asking: ended ? null : asking };
}

/** The words a sentence says when what it stood for is on the screen instead: a block of code, a table. */
export interface SpokenWords {
  /** Said once an answer, where code or a table is left out. */
  onScreen: string;
}

const FENCE = /^\s*(```|~~~)/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const ENDS = '.!?…';
/** Sentences longer than this, with no end in sight, are said at a comma or a space: the voice does not wait on them. */
const LONGEST = 260;

/** A piece of an answer as it is said: its markdown gone, links by their words, addresses left to the screen. */
export function spokenLine(line: string): string {
  return (
    line
      // Pictures are seen, not heard.
      .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
      // [[Note|shown]] and [[Note]]: the words shown.
      .replace(/\[\[([^\]|]+)\|([^\]]+)\]\]/g, '$2')
      .replace(/\[\[([^\]]+)\]\]/g, (_all, name: string) => name.split('/').pop() ?? name)
      .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
      .replace(/<https?:\/\/[^>]+>/g, '')
      .replace(/\bhttps?:\/\/\S+/g, '')
      .replace(/<\/?[a-zA-Z][^>]*>/g, '')
      .replace(/`([^`]*)`/g, '$1')
      .replace(/(\*\*|__|~~)/g, '')
      .replace(/(^|[\s(])[*_]([^*_\s][^*_]*?)[*_](?=[\s.,;:!?)]|$)/g, '$1$2')
      .replace(/\p{Extended_Pictographic}\uFE0F?/gu, '')
      .replace(/\s+/g, ' ')
      .trim()
  );
}

/** A line's own markdown before its words: a heading's hashes, a list's mark, a quote's. */
function bodyOf(line: string): { body: string; item: boolean } {
  const heading = /^\s*#{1,6}\s+(.*)$/.exec(line);
  if (heading) return { body: heading[1], item: true };
  const listed = /^\s*(?:[-*+]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?(.*)$/.exec(line);
  if (listed) return { body: listed[1], item: true };
  const quoted = /^\s*>\s?(.*)$/.exec(line);
  if (quoted) return { body: quoted[1], item: false };
  return { body: line, item: false };
}

/** Where the last sentence in `text` ends (after its mark and a closing quote), or -1. */
function lastEnd(text: string): number {
  for (let at = text.length - 2; at >= 0; at--) {
    if (!ENDS.includes(text[at])) continue;
    let after = at + 1;
    while (after < text.length && `"'”’)]`.includes(text[after])) after++;
    if (after < text.length && /\s/.test(text[after])) {
      // "3.5", "v1.2" have no space after; "Dr. Ayşe" is said as two, which a voice says well enough.
      return after;
    }
  }
  return -1;
}

/** `text` in sentences, each ended where its mark is. */
function sentencesOf(text: string): string[] {
  const out: string[] = [];
  let rest = text.trim();
  while (rest) {
    let cut = -1;
    for (let at = 0; at < rest.length - 1; at++) {
      if (!ENDS.includes(rest[at])) continue;
      let after = at + 1;
      while (after < rest.length && ENDS.includes(rest[after])) after++;
      while (after < rest.length && `"'”’)]`.includes(rest[after])) after++;
      if (after < rest.length && /\s/.test(rest[after])) {
        cut = after;
        break;
      }
    }
    if (cut < 0 && rest.length > LONGEST) {
      const comma = rest.lastIndexOf(', ', LONGEST);
      const space = rest.lastIndexOf(' ', LONGEST);
      cut = comma > LONGEST / 2 ? comma + 1 : space > 0 ? space : LONGEST;
    }
    if (cut < 0) {
      out.push(rest);
      break;
    }
    out.push(rest.slice(0, cut).trim());
    rest = rest.slice(cut).trim();
  }
  return out.filter((one) => /[\p{L}\p{N}]/u.test(one));
}

/**
 * An answer said as it comes: the chat's words given as they arrive (`push`), the sentences already whole given back
 * to be said, the rest kept for the next piece; `end` gives what is left. Code and tables are left to the screen,
 * which `words.onScreen` says once.
 */
export class SpokenAnswer {
  private line = '';
  private prose = '';
  private fenced = false;
  private saidScreen = false;
  /** The line being written was said in part already: what is left of it is words, never a heading or an item. */
  private midLine = false;

  constructor(private readonly words: SpokenWords) {}

  push(text: string): string[] {
    const out: string[] = [];
    this.line += text;
    let at: number;
    while ((at = this.line.indexOf('\n')) >= 0) {
      const whole = this.line.slice(0, at);
      this.line = this.line.slice(at + 1);
      this.takeLine(whole, out);
    }
    // The line still being written: its sentences already ended are said now, where it is words (not code, not a table).
    if (!this.fenced && this.line && !FENCE.test(this.line) && !/^\s*\|/.test(this.line)) {
      const { body } = bodyOf(this.line);
      const end = lastEnd(body);
      if (end > 0 && (this.midLine || body === this.line)) {
        this.prose = `${this.prose} ${spokenLine(this.line.slice(0, end))}`;
        this.line = this.line.slice(end);
        this.midLine = true;
        out.push(...this.whole());
      }
    }
    return out;
  }

  end(): string[] {
    const out: string[] = [];
    if (this.line) this.takeLine(this.line, out);
    this.line = '';
    out.push(...sentencesOf(this.prose));
    this.prose = '';
    return out;
  }

  private takeLine(line: string, out: string[]): void {
    const rest = this.midLine;
    this.midLine = false;
    if (rest) {
      this.prose = `${this.prose} ${spokenLine(line)}`;
      out.push(...this.whole());
      return;
    }
    if (FENCE.test(line)) {
      this.fenced = !this.fenced;
      if (this.fenced) this.leftToScreen(out);
      return;
    }
    if (this.fenced) return;
    if (/^\s*\|/.test(line)) {
      this.leftToScreen(out);
      return;
    }
    if (!line.trim() || RULE.test(line)) {
      out.push(...sentencesOf(this.prose));
      this.prose = '';
      return;
    }
    const { body, item } = bodyOf(line);
    const words = spokenLine(body);
    if (item) {
      // A heading or an item is a sentence of its own: the voice pauses after it.
      out.push(...sentencesOf(this.prose));
      this.prose = '';
      if (words) out.push(...sentencesOf(ENDS.includes(words.slice(-1)) ? words : `${words}.`));
      return;
    }
    this.prose = `${this.prose} ${words}`;
    out.push(...this.whole());
  }

  /** The sentences of the words kept that are whole; the unfinished one kept. */
  private whole(): string[] {
    // Words that end on a sentence's mark are whole: nothing that follows belongs to that sentence.
    const trimmed = this.prose.trimEnd();
    const end = /[.!?…]["'”’)\]]*$/.test(trimmed) ? trimmed.length : lastEnd(this.prose);
    if (end < 0) return [];
    const done = this.prose.slice(0, end);
    this.prose = this.prose.slice(end);
    return sentencesOf(done);
  }

  private leftToScreen(out: string[]): void {
    out.push(...sentencesOf(this.prose));
    this.prose = '';
    if (this.saidScreen) return;
    this.saidScreen = true;
    out.push(this.words.onScreen);
  }
}

/** The note the tool is given with a spoken message, after the person's words (the chat keeps only their words). */
export const SPOKEN_NOTE =
  '\n\n(Said aloud in a voice call; your answer is read aloud. Answer briefly and as you would speak, in the language spoken: no tables, code or long lists. Where details are needed, put them in the chat and say they are on the screen. Ask what you need before acting, as in any chat.)';
