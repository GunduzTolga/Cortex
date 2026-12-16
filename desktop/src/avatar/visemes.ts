/**
 * The mouth's shapes for a sentence, read from its letters: the karakter's lip-sync (src/avatar/).
 *
 * Turkish is written as it is said, one letter one sound, so a sentence's letters are a fair
 * timeline of the mouth's shapes without a phoneme dictionary or a model: "merhaba" is
 * PP-E-RR-kk-aa-PP-aa. English is read the same way, more roughly (a few letter pairs, "th",
 * "sh", "ch", "oo", "ee", taken together).
 *
 * The shapes are the fifteen Oculus visemes, the set most face rigs and avatar makers name
 * (a model may carry them as `viseme_aa`, ...). A model that carries Apple's ARKit face shapes
 * instead (`jawOpen`, `mouthFunnel`, ...) is moved through ARKIT_OF below. Nothing here draws:
 * the stage (stage.ts) reads `visemesAt` every frame and sets the face.
 */

export const VISEMES = ['sil', 'PP', 'FF', 'TH', 'DD', 'kk', 'CH', 'SS', 'nn', 'RR', 'aa', 'E', 'I', 'O', 'U'] as const;
export type Viseme = (typeof VISEMES)[number];

/** One shape held for a while: from `start` to `end` in milliseconds, made by the letter at `char` of the text. */
export interface Cue {
  viseme: Viseme;
  start: number;
  end: number;
  char: number;
}

export interface Timeline {
  cues: Cue[];
  /** The whole sentence's length in milliseconds. */
  duration: number;
}

export type SpeechLanguage = 'tr' | 'en';

const VOWEL_MS = 115;
const CONSONANT_MS = 65;
const CLOSURE_MS = 80;
const WORD_GAP_MS = 35;
const COMMA_MS = 180;
const STOP_MS = 280;

const TR: Record<string, Viseme> = {
  a: 'aa', â: 'aa', e: 'E', ı: 'I', i: 'I', î: 'I', o: 'O', ö: 'O', u: 'U', û: 'U', ü: 'U',
  b: 'PP', p: 'PP', m: 'PP',
  f: 'FF', v: 'FF',
  d: 'DD', t: 'DD',
  k: 'kk', g: 'kk', q: 'kk', h: 'kk', x: 'kk',
  c: 'CH', ç: 'CH', j: 'CH', ş: 'CH',
  s: 'SS', z: 'SS',
  n: 'nn', l: 'nn',
  r: 'RR',
  y: 'I', w: 'U',
};

const EN: Record<string, Viseme> = {
  a: 'aa', e: 'E', i: 'I', o: 'O', u: 'U', y: 'I',
  b: 'PP', p: 'PP', m: 'PP',
  f: 'FF', v: 'FF',
  d: 'DD', t: 'DD',
  k: 'kk', g: 'kk', q: 'kk', h: 'kk', c: 'kk', x: 'kk',
  j: 'CH',
  s: 'SS', z: 'SS',
  n: 'nn', l: 'nn',
  r: 'RR', w: 'U',
};

/** English letter pairs that are one sound. */
const EN_PAIRS: Record<string, Viseme> = { th: 'TH', sh: 'CH', ch: 'CH', oo: 'U', ee: 'I', ph: 'FF', ng: 'nn', wh: 'U' };

const VOWELS = new Set<Viseme>(['aa', 'E', 'I', 'O', 'U']);
const lengthOf = (viseme: Viseme) => (VOWELS.has(viseme) ? VOWEL_MS : viseme === 'PP' ? CLOSURE_MS : CONSONANT_MS);

/**
 * The mouth's shapes for `text`, one after another. `rate` is the voice's own (1 is normal
 * speed; 2 says it in half the time). A digit is said as two short vowels, since its word is not
 * read here; a mark that ends a sentence is a pause; anything else is skipped.
 */
export function timelineOf(text: string, language: SpeechLanguage = 'tr', rate = 1): Timeline {
  const speed = rate > 0 ? rate : 1;
  const lower = text.toLocaleLowerCase(language === 'tr' ? 'tr-TR' : 'en-US');
  const letters = language === 'tr' ? TR : EN;
  const cues: Cue[] = [];
  let at = 0;
  const push = (viseme: Viseme, length: number, char: number) => {
    const span = length / speed;
    const last = cues.at(-1);
    // The same shape twice in a row ("anne", "ss") is held once, longer.
    if (last && last.viseme === viseme && last.end === at) last.end += span;
    else cues.push({ viseme, start: at, end: at + span, char });
    at += span;
  };
  for (let i = 0; i < lower.length; i += 1) {
    const char = lower[i];
    if (language === 'en') {
      const pair = EN_PAIRS[lower.slice(i, i + 2)];
      if (pair) {
        push(pair, VOWELS.has(pair) ? VOWEL_MS : CONSONANT_MS, i);
        i += 1;
        continue;
      }
    }
    // "ğ" lengthens the vowel before it ("dağ", "öğretmen"): held on, no shape of its own.
    if (char === 'ğ') {
      const last = cues.at(-1);
      if (last && last.end === at && VOWELS.has(last.viseme)) {
        last.end += VOWEL_MS / 2 / speed;
        at = last.end;
      }
      continue;
    }
    const viseme = letters[char];
    if (viseme) {
      push(viseme, lengthOf(viseme), i);
      continue;
    }
    if (/[0-9]/.test(char)) {
      push('E', VOWEL_MS, i);
      push('I', VOWEL_MS, i);
      continue;
    }
    if (/[.!?;:…]/.test(char)) push('sil', STOP_MS, i);
    else if (/[,\-–—(]/.test(char)) push('sil', COMMA_MS, i);
    else if (/\s/.test(char) && cues.length) push('sil', WORD_GAP_MS, i);
  }
  // A pause at the end is not part of the speech.
  while (cues.length && cues.at(-1)!.viseme === 'sil') {
    at = cues.at(-1)!.start;
    cues.pop();
  }
  return { cues, duration: at };
}

/** Where in the timeline the letter at `char` starts: a voice's word boundary moves the mouth there (speech.ts). */
export function timeOfChar(timeline: Timeline, char: number): number {
  let low = 0;
  let high = timeline.cues.length - 1;
  let found = timeline.duration;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (timeline.cues[middle].char >= char) {
      found = timeline.cues[middle].start;
      high = middle - 1;
    } else low = middle + 1;
  }
  return found;
}

/** How far a shape blends into its neighbours, in milliseconds: the mouth moves, it does not jump. */
const BLEND_MS = 45;

/**
 * The shapes the mouth holds at `time`, each 0..1: the cue under it in full, the ones on either
 * side blended in near their edges. Empty before the start and after the end.
 */
export function visemesAt(timeline: Timeline, time: number): Partial<Record<Viseme, number>> {
  const out: Partial<Record<Viseme, number>> = {};
  const { cues } = timeline;
  if (!cues.length || time < -BLEND_MS || time > timeline.duration + BLEND_MS) return out;
  // The first cue that ends after `time - BLEND_MS`.
  let low = 0;
  let high = cues.length - 1;
  let first = cues.length;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (cues[middle].end > time - BLEND_MS) {
      first = middle;
      high = middle - 1;
    } else low = middle + 1;
  }
  for (let i = first; i < cues.length && cues[i].start < time + BLEND_MS; i += 1) {
    const cue = cues[i];
    if (cue.viseme === 'sil') continue;
    const into = Math.min(time - cue.start, cue.end - time);
    const weight = into >= BLEND_MS ? 1 : Math.max(0, (into + BLEND_MS) / (2 * BLEND_MS));
    if (weight > (out[cue.viseme] ?? 0)) out[cue.viseme] = weight;
  }
  return out;
}

/**
 * Each viseme as Apple's ARKit face shapes, for a model that carries those and not the visemes:
 * the names Avaturn, MetaPerson, Character Creator's ARKit export and Face Cap use. Rough by
 * design, a starting point to tune on a real face.
 */
export const ARKIT_OF: Record<Exclude<Viseme, 'sil'>, Record<string, number>> = {
  PP: { mouthPressLeft: 0.5, mouthPressRight: 0.5, mouthRollLower: 0.3, mouthRollUpper: 0.25, mouthClose: 0.1 },
  FF: { mouthRollLower: 0.6, mouthUpperUpLeft: 0.2, mouthUpperUpRight: 0.2, jawOpen: 0.08 },
  TH: { jawOpen: 0.15, tongueOut: 0.4, mouthLowerDownLeft: 0.1, mouthLowerDownRight: 0.1 },
  DD: { jawOpen: 0.2, mouthStretchLeft: 0.15, mouthStretchRight: 0.15 },
  kk: { jawOpen: 0.25, mouthStretchLeft: 0.2, mouthStretchRight: 0.2 },
  CH: { jawOpen: 0.15, mouthFunnel: 0.5, mouthPucker: 0.2 },
  SS: { jawOpen: 0.08, mouthStretchLeft: 0.35, mouthStretchRight: 0.35, mouthSmileLeft: 0.1, mouthSmileRight: 0.1 },
  nn: { jawOpen: 0.15, mouthStretchLeft: 0.1, mouthStretchRight: 0.1 },
  RR: { jawOpen: 0.2, mouthFunnel: 0.3, mouthPucker: 0.1 },
  aa: { jawOpen: 0.55, mouthLowerDownLeft: 0.25, mouthLowerDownRight: 0.25 },
  E: { jawOpen: 0.35, mouthStretchLeft: 0.35, mouthStretchRight: 0.35, mouthSmileLeft: 0.15, mouthSmileRight: 0.15 },
  I: { jawOpen: 0.2, mouthStretchLeft: 0.45, mouthStretchRight: 0.45, mouthSmileLeft: 0.25, mouthSmileRight: 0.25 },
  O: { jawOpen: 0.4, mouthFunnel: 0.6, mouthPucker: 0.2 },
  U: { jawOpen: 0.2, mouthPucker: 0.75, mouthFunnel: 0.35 },
};

/** The visemes at a moment as ARKit shapes: each shape the strongest any viseme asks of it. */
export function arkitOf(visemes: Partial<Record<Viseme, number>>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [viseme, weight] of Object.entries(visemes) as Array<[Viseme, number]>) {
    if (viseme === 'sil' || !weight) continue;
    for (const [shape, amount] of Object.entries(ARKIT_OF[viseme])) out[shape] = Math.max(out[shape] ?? 0, amount * weight);
  }
  return out;
}

/**
 * An answer as words to say: no code, no Markdown marks, links as their words, and no longer
 * than `limit` characters (cut at a sentence's end where one is near, "…" otherwise).
 */
export function speakableText(markdown: string, limit = 1200): string {
  const plain = markdown
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/!?\[\[([^\]|#]+)(?:[#|]([^\]]*))?\]\]/g, (_, target: string, label?: string) => label || target)
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+/g, ' ')
    .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+/gm, '')
    .replace(/^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*$/gm, ' ')
    .replace(/\|/g, ', ')
    .replace(/[*_~=]{1,3}/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (plain.length <= limit) return plain;
  const cut = plain.slice(0, limit);
  const stop = Math.max(cut.lastIndexOf('. '), cut.lastIndexOf('! '), cut.lastIndexOf('? '));
  return stop > limit * 0.6 ? cut.slice(0, stop + 1) : `${cut.trimEnd()}…`;
}

/** The text in pieces a voice says one after another: whole sentences, none much over `size` characters. */
export function piecesOf(text: string, size = 220): string[] {
  const sentences = text.match(/[^.!?…]+[.!?…]*\s*/g) ?? [];
  const pieces: string[] = [];
  let piece = '';
  for (const sentence of sentences) {
    if (piece && piece.length + sentence.length > size) {
      pieces.push(piece.trim());
      piece = '';
    }
    piece += sentence;
  }
  if (piece.trim()) pieces.push(piece.trim());
  return pieces;
}
