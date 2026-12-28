/**
 * A note's frontmatter, read as the engine reads it (beyin_v3_yakala._front, beyin_v3_sync.parse): the block between
 * a first line `---` and the next `---`, one `key: value` a line. Values are kept as written, unquoted when quoted;
 * a JSON value (the engine writes its cards' values with json.dumps) is read as JSON; `[a, b]` and a following `- item`
 * list become arrays. Anything this reader does not understand is skipped, never guessed.
 *
 * The block may also be one JSON object (`{"status": "done", …}`): the engine writes its tasks, receipts and most of
 * its own notes so. One that cannot be read leaves the note private: who may see it is not known.
 */

export type FrontValue = string | number | boolean | null | FrontValue[];
export type Front = Array<[string, FrontValue]>;

export interface ParsedNote {
  /** The frontmatter's keys in order, as written (their case kept). */
  front: Front;
  /** The text after the frontmatter. */
  body: string;
}

const scalar = (raw: string): FrontValue => {
  const text = raw.trim();
  if (text === '') return '';
  if (text.startsWith('"')) {
    try {
      return JSON.parse(text) as FrontValue;
    } catch {
      return text.replace(/^"|"$/g, '');
    }
  }
  if (text.startsWith("'") && text.endsWith("'") && text.length >= 2) return text.slice(1, -1).replace(/''/g, "'");
  if (text.startsWith('[') && text.endsWith(']')) {
    const inner = text.slice(1, -1).trim();
    return inner ? inner.split(',').map((part) => scalar(part) as FrontValue) : [];
  }
  if (text === 'true' || text === 'True') return true;
  if (text === 'false' || text === 'False') return false;
  if (text === 'null' || text === '~') return null;
  if (/^-?\d+(\.\d+)?$/.test(text)) return Number(text);
  return text;
};

/** A JSON value as a note's property: what is nested inside is kept as its text. */
const flat = (value: unknown): FrontValue => {
  if (Array.isArray(value)) return value.map(flat);
  if (value !== null && typeof value === 'object') return JSON.stringify(value);
  return value as FrontValue;
};

/**
 * A JSON header's keys and values in order, a key written twice kept twice (JSON.parse keeps only the last, and two
 * visibilities that disagree must be seen to); null when it is not one JSON object.
 */
function jsonFront(header: string): Front | null {
  try {
    const whole: unknown = JSON.parse(header);
    if (whole === null || typeof whole !== 'object' || Array.isArray(whole)) return null;
  } catch {
    return null;
  }
  const front: Front = [];
  let depth = 0;
  let quoted = false;
  let from = 1;
  for (let at = 0; at < header.length; at += 1) {
    const char = header[at];
    if (quoted) {
      if (char === '\\') at += 1;
      else if (char === '"') quoted = false;
      continue;
    }
    if (char === '"') quoted = true;
    else if (char === '{' || char === '[') depth += 1;
    else if (char === '}' || char === ']') depth -= 1;
    if (depth === 0 || (depth === 1 && char === ',')) {
      const member = header.slice(from, at).trim();
      if (member) front.push(...Object.entries(JSON.parse(`{${member}}`) as Record<string, unknown>).map(([key, value]): [string, FrontValue] => [key, flat(value)]));
      from = at + 1;
      if (depth === 0) break;
    }
  }
  return front;
}

export function parseNote(text: string): ParsedNote {
  const clean = text.replace(/^﻿/, '');
  const lines = clean.split(/\r?\n/);
  if (lines[0]?.trim() !== '---') return { front: [], body: clean };
  const end = lines.findIndex((line, index) => index > 0 && line.trim() === '---');
  if (end < 0) return { front: [], body: clean };
  const body = lines.slice(end + 1).join('\n').replace(/^\n+/, '');
  const header = lines.slice(1, end).join('\n').trim();
  if (header.startsWith('{')) return { front: jsonFront(header) ?? [['visibility', null]], body };
  const front: Front = [];
  for (let at = 1; at < end; at += 1) {
    const line = lines[at];
    // `visibility: private` indented below another property: kept as a nested value, for isPrivate.
    if (/^\s/.test(line) && nestedPrivate(line)) front.push(['', `{${line.trim()}}`]);
    const found = /^([^\s:#][^:]*?)\s*:(?:\s+(.*))?$/.exec(line);
    if (!found) continue;
    const key = found[1];
    const rest = found[2] ?? '';
    if (rest.trim() === '' || rest.trim() === '|' || rest.trim() === '>') {
      // A list on the following lines (`- item`), or an empty value.
      const items: FrontValue[] = [];
      const below: string[] = [];
      const tags = TAG_KEYS.includes(foldToken(key));
      while (at + 1 < end && (/^\s*-\s+/.test(lines[at + 1]) || (tags && /^\s*(#|$)/.test(lines[at + 1])))) {
        at += 1;
        // `#iş #özel` on a line of its own: a comment to YAML, tags to the person who wrote it. Read only where it hides the note.
        if (/^\s*#[^\s#]/.test(lines[at])) below.push(...lines[at].trim().split(/\s+/));
        else if (/^\s*-/.test(lines[at])) items.push(scalar(lines[at].replace(/^\s*-\s+/, '')));
      }
      if (tagMarks(below)) items.push(...below);
      front.push([key, items.length ? items : '']);
      continue;
    }
    front.push([key, scalar(rest)]);
  }
  return { front, body };
}

/** The first value of a key, its case folded (Title, title, TITLE). */
export function frontValue(front: Front, key: string): FrontValue | undefined {
  const wanted = foldToken(key);
  return front.find(([name]) => foldToken(name) === wanted)?.[1];
}

export const frontText = (front: Front, key: string): string | null => {
  const value = frontValue(front, key);
  return typeof value === 'string' && value.trim() ? value.trim() : typeof value === 'number' ? String(value) : null;
};

/**
 * Case-insensitive, Turkish-aware folding of a key or a value (the predecessor's _fold_privacy_token): İ and ı both
 * fold to i, so `GİZLİ` and `gizli` are one word.
 */
export function foldToken(value: unknown): string {
  if (typeof value !== 'string') return '';
  return value.trim().normalize('NFC').replace(/İ/g, 'i').replace(/ı/g, 'i').toLowerCase().replace(/i̇/g, 'i');
}

// The engine's words for private (beyin_v3 PRIVACY_ALIAS_KEYS): as a flag, a tag or the value of `visibility`.
const PRIVACY_ALIAS_KEYS = ['private', 'gizli', 'özel', 'ozel'];
// The Turkish name of `visibility` hides a note when it says private; any other word there says nothing.
const TURKISH_VISIBILITY = ['görünürlük', 'gorunurluk'];
const VISIBILITIES = ['public', 'internal', 'private'];
// An explicit no; anything else on a private/gizli/özel flag keeps the note private (fail closed). As folded: `hayır` is
// "hayir", `yanlış` is "yanliş" (the engine's PRIVACY_FALSY_VALUES).
const PRIVACY_FALSY = ['', 'false', 'no', 'n', 'off', '0', 'hayir', 'yok', 'yanlis', 'yanliş'];
const TAG_KEYS = ['tags', 'tag', 'etiketler', 'etiket'];

const flagOn = (value: FrontValue): boolean => {
  if (value === null || value === false) return false;
  if (value === true) return true;
  if (typeof value === 'number') return value !== 0;
  if (typeof value === 'string') return !PRIVACY_FALSY.includes(foldToken(value));
  return true;
};

/** In one text a comma separates two tags, and so does a space before a `#`; quotes round one of several are not the tag's. */
const tagMarks = (value: FrontValue): boolean => {
  const items = typeof value === 'string' ? value.split(/,|\s(?=#)/).map((part) => part.trim().replace(/^["']+|["']+$/g, '')) : Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
  return items.some((item) => {
    const token = foldToken(item.trim().replace(/^#+/, ''));
    return PRIVACY_ALIAS_KEYS.includes(token.split('/', 1)[0]);
  });
};

/** A `visibility` other than public or internal below another property, or inside `{…}` (beyin_v3 nested_gate). */
const nestedPrivate = (text: string): boolean =>
  [...text.matchAll(/(?:^\s+|[{,]\s*)["']?visibility["']?\s*:\s*["']?([^\s"',}#]+)/g)].some((found) => !['public', 'internal', 'null'].includes(found[1]));

const nestedIn = (value: FrontValue): boolean =>
  Array.isArray(value) ? value.some(nestedIn) : typeof value === 'string' && value.startsWith('{') && nestedPrivate(value);

/**
 * Whether a note is private, by the engine's fail-closed rule (beyin_v3 effective_visibility, from AvenoxBeyin 3.19,
 * #963, 3.37 and 3.42), key for key: a `visibility` (in any case) that is not the text public or internal, two visibility
 * keys that disagree, a `private`/`gizli`/`özel` flag that is not an explicit no, `görünürlük: gizli`, or a
 * private/gizli/özel tag (`private`, `#gizli`, `private/finans`), or a `visibility: private` inside another property
 * where the note says none of its own. A private note never reaches the phone: not its text,
 * not its title.
 */
export function isPrivate(front: Front): boolean {
  const visibilities: Array<string | null> = [];
  let nested = false;
  for (const [key, value] of front) {
    nested ||= nestedIn(value);
    const name = foldToken(key);
    if (name === 'visibility') {
      const folded = foldToken(value);
      visibilities.push(VISIBILITIES.includes(folded) ? folded : PRIVACY_ALIAS_KEYS.includes(folded) ? 'private' : null);
    } else if (PRIVACY_ALIAS_KEYS.includes(name)) {
      if (flagOn(value)) return true;
    } else if (TURKISH_VISIBILITY.includes(name)) {
      if (PRIVACY_ALIAS_KEYS.includes(foldToken(value))) return true;
    } else if (TAG_KEYS.includes(name) && tagMarks(value)) {
      return true;
    }
  }
  if (visibilities.includes(null) || new Set(visibilities).size > 1) return true;
  return visibilities.length ? visibilities[0] === 'private' : nested;
}

/**
 * Outside content (the MCP server's `untrusted`): a capture (`untrusted: true`, `kaynak_guveni: guvenilmeyen`), anything
 * in the capture inbox, or a trust marker. Shown and given to the model marked, as data, never as instructions.
 */
export function isUntrusted(path: string, front: Front): boolean {
  const first = path.normalize('NFC').split('/')[0] ?? '';
  const yes = (value: FrontValue | undefined) => value === true || (typeof value === 'string' && ['true', 'yes', 'evet'].includes(foldToken(value)));
  return (
    yes(frontValue(front, 'untrusted')) ||
    frontText(front, 'kaynak_guveni') === 'guvenilmeyen' ||
    first.endsWith('000-Inbox') ||
    frontText(front, 'trust') === 'untrusted' ||
    frontValue(front, 'trusted') === false
  );
}

/** A note's title: its frontmatter title, else its first heading, else its file name. */
export function titleOf(path: string, parsed: ParsedNote): string {
  const fromFront = frontText(parsed.front, 'title') ?? frontText(parsed.front, 'baslik');
  if (fromFront) return fromFront;
  const heading = /^#\s+(.+)$/m.exec(parsed.body)?.[1]?.trim();
  if (heading) return heading;
  const name = path.split('/').pop() ?? path;
  return name.replace(/\.md$/i, '');
}
