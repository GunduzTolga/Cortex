import { GROUPS } from './esanlam';
import { foldToken } from './frontmatter';

/**
 * Search over the notes the phone keeps: words folded the Turkish way (ı/İ/i, ş/s, ç/c, ğ/g, ö/o, ü/u), a query word
 * matching a note word that starts with it, or one that starts with the query word's first five letters (Turkish
 * adds suffixes: "toplantıları" finds "toplantı"). The title weighs more than the text. No private note is ever
 * in what is searched (vault.ts keeps none).
 */

export interface Searchable {
  path: string;
  title: string;
  text: string;
  untrusted: boolean;
}

export interface Hit {
  path: string;
  title: string;
  snippet: string;
  untrusted: boolean;
  score: number;
}

const ASCII: Record<string, string> = { ş: 's', ç: 'c', ğ: 'g', ö: 'o', ü: 'u', â: 'a', î: 'i', û: 'u' };

/** Lower case, Turkish letters to their plain forms, other accents dropped. */
export function fold(text: string): string {
  return foldToken(text)
    .replace(/[şçğöüâîû]/g, (letter) => ASCII[letter] ?? letter)
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '');
}

// Words too common to mean anything in a question (the engine's strict search drops the same kind).
const STOP = new Set(
  'bir bu su ve ile icin gibi da de mi mu ne neler nedir nasil hangi var yok olan olarak daha cok en ama veya ya hem ki ben sen o biz siz onlar benim senin hakkinda ilgili konusunda notlarda notlarimizda biliyoruz the a an of to in on for and or is are what'.split(
    ' ',
  ),
);

// An ending after an apostrophe belongs to the name before it: left in, "nın" of "Mustafa'nın" found every other
// name's ending. After a single letter only a short ending or a locative is one, so O'Reilly keeps its name. The
// engine's _APOSTROPHE_SUFFIX (beyin_v3.py).
const APOSTROPHE_SUFFIX = /(?<=[\p{L}\p{N}])['’](?:(?<=[\p{L}\p{N}]{2}['’])[\p{L}\p{N}]+|[dt][ae][\p{L}\p{N}]*|[\p{L}\p{N}]{1,3}(?![\p{L}\p{N}]))/giu;

export function words(text: string): string[] {
  return fold(text.normalize('NFC').replace(APOSTROPHE_SUFFIX, ''))
    .split(/[^a-z0-9]+/)
    .filter((word) => word.length > 1);
}

// A link pasted into a question: its scheme, `www`, a generic ending (.com, .co.uk), port and a numeric address
// are noise; with them every note holding a link matched, and `com` matched "commit" by prefix. The engine's
// _clean_query_urls (beyin_v3.py), from AvenoxBeyin 3.21.0, MIT License, Copyright (c) 2026 Avenox.
const QUERY_URL =
  /(?<![\p{L}\p{N}_.@/-])(?:(?<scheme>[a-z][a-z0-9+.-]*:\/\/)(?:[^\s/@]+@)?(?<host>[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::\d+)?|(?<bare>(?:[a-z0-9-]+\.)+[a-z]{2,6}))(?![\p{L}\p{N}_-]|\.[a-z0-9])/giu;
const GENERIC_TLDS = new Set(['com', 'net', 'org', 'io', 'dev', 'app', 'ai', 'info', 'xyz']);
const SECOND_LEVELS = new Set(['co', 'com', 'net', 'org', 'gov', 'edu', 'ac']);

/** The query with link hosts cut to their meaningful labels; file names, e-mail addresses and other text unchanged. */
export function cleanQueryUrls(query: string): string {
  return query.replace(QUERY_URL, (...args: unknown[]) => {
    const match = args[0] as string;
    const groups = args[args.length - 1] as { scheme?: string; host?: string; bare?: string };
    const labels = (groups.host ?? groups.bare ?? '').toLowerCase().split('.');
    const last = labels[labels.length - 1];
    const countryEnding = last.length === 2 && labels.length > 1 && SECOND_LEVELS.has(labels[labels.length - 2]);
    if (!groups.scheme && labels[0] !== 'www' && !GENERIC_TLDS.has(last) && !countryEnding) return match;
    if (labels.length === 4 && labels.every((label) => /^\d+$/.test(label))) return ' ';
    if (labels.length > 1) {
      const tld = labels.pop() as string;
      if (tld.length === 2 && SECOND_LEVELS.has(labels[labels.length - 1])) labels.pop();
    }
    return labels.filter((label) => label !== 'www').join(' ') + ' ';
  });
}

export function queryWords(query: string): string[] {
  const all = words(cleanQueryUrls(query));
  const meaningful = all.filter((word) => !STOP.has(word));
  return [...new Set(meaningful.length ? meaningful : all)];
}

const matches = (word: string, wanted: string) =>
  word.startsWith(wanted) || (wanted.length >= 5 && word.startsWith(wanted.slice(0, 5))) || (word.length >= 5 && wanted.startsWith(word));

let table: Map<string, string[]> | null = null;

/** folded word -> the other folded words of its groups (esanlam.ts). */
function synonymTable(): Map<string, string[]> {
  if (table) return table;
  table = new Map();
  for (const line of GROUPS.split('\n')) {
    const group = [...new Set(line.split(/\s+/).map((word) => fold(word)).filter((word) => word.length > 1))];
    for (const word of group) {
      const others = table.get(word) ?? [];
      table.set(word, [...new Set([...others, ...group.filter((other) => other !== word)])]);
    }
  }
  return table;
}

/** A query word's synonyms: the group of the word itself, or of a group word it is an inflected form of ("toplantıları"). */
export function synonyms(wanted: string): string[] {
  const groups = synonymTable();
  const direct = groups.get(wanted);
  if (direct) return direct;
  for (const [word, others] of groups) {
    if (word.length >= 4 && wanted.startsWith(word)) return [...new Set([word, ...others])].filter((one) => one !== wanted);
  }
  return [];
}

// A synonym matches a whole word, or as a prefix when it is long enough not to catch unrelated words ("ev" is not "evet").
const matchesSynonym = (word: string, synonym: string) => word === synonym || (synonym.length >= 4 && matches(word, synonym));

/** A note's text without its frontmatter and its Markdown marks, on one line. */
export function plainText(text: string): string {
  return text
    .replace(/^---[\s\S]*?\n---\n/, '')
    .replace(/^\s{0,3}#{1,6}\s+/gm, '')
    .replace(/!?\[\[([^\]|]+)\|([^\]]+)\]\]/g, '$2')
    .replace(/!?\[\[([^\]]+)\]\]/g, '$1')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/(\*\*|__|`)/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function snippetOf(text: string, wanted: string[]): string {
  const plain = plainText(text);
  const folded = fold(plain);
  let at = -1;
  for (const word of wanted) {
    const found = folded.indexOf(word.slice(0, Math.min(word.length, 5)));
    if (found >= 0 && (at < 0 || found < at)) at = found;
  }
  const start = Math.max(0, at - 60);
  const piece = plain.slice(start, start + 220);
  return (start > 0 ? '…' : '') + piece + (start + 220 < plain.length ? '…' : '');
}

export function search(notes: Iterable<Searchable>, query: string, limit = 20): Hit[] {
  const wanted = queryWords(query);
  if (!wanted.length) return [];
  const hits: Hit[] = [];
  for (const note of notes) {
    const titleWords = words(note.title + ' ' + note.path.split('/').pop());
    const textWords = words(note.text);
    let score = 0;
    let found = 0;
    for (const want of wanted) {
      let inTitle = titleWords.filter((word) => matches(word, want)).length;
      let inText = textWords.filter((word) => matches(word, want)).length;
      let weight = 1;
      if (!inTitle && !inText) {
        // Only when the word itself is absent: its group stands in, as one word and a little lighter.
        const others = synonyms(want);
        inTitle = titleWords.filter((word) => others.some((other) => matchesSynonym(word, other))).length;
        inText = textWords.filter((word) => others.some((other) => matchesSynonym(word, other))).length;
        weight = 0.8;
      }
      if (inTitle || inText) found += weight;
      score += (inTitle * 5 + Math.min(inText, 20)) * weight;
    }
    if (!found) continue;
    // Every word found counts far more than one word found often.
    score += found * found * 10;
    hits.push({ path: note.path, title: note.title, snippet: snippetOf(note.text, wanted), untrusted: note.untrusted, score });
  }
  return hits.sort((a, b) => b.score - a.score || a.title.localeCompare(b.title, 'tr')).slice(0, limit);
}
