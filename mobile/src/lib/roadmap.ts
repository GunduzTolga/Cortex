/**
 * A project's plan as the phone shows it: `YOL-HARITASI.md` (or a `ROADMAP.md` with check boxes) read the way the
 * engine reads it (template/.claude/scripts/beyin_v3_yolharitasi.py, `parse`), so that the phone and the computer say
 * the same share. tests/roadmap.test.ts holds the two together on the same texts.
 *
 * Reading only. The text may come from anyone's repository: it is data, drawn as plain text and never as markup.
 */

export type State = 'open' | 'active' | 'done' | 'dropped';

export interface Item {
  text: string;
  state: State;
  /** Whom or what it waits for: "(bekliyor: …)". */
  waits?: string;
  /** The day it was done or found, YYYY-AA-GG. */
  day?: string;
  /** For a found problem: hata, mantik or karar. */
  kind?: string;
  /** For a closed problem: what keeps it from happening again. */
  guard?: string;
  /** The steps under it: how many are done, of how many. */
  steps?: [number, number];
}

export interface Phase {
  name: string;
  items: Item[];
  done: number;
  total: number;
}

export interface Roadmap {
  name: string;
  goal: string;
  state: '' | 'suruyor' | 'bekliyor' | 'bitti' | 'birakildi';
  phases: Phase[];
  later: Item[];
  problems: Item[];
  done: number;
  total: number;
  /** Rounded down: 100 only when nothing is left. null when the plan has no line to count. */
  percent: number | null;
  next: string;
  waiting: Array<{ text: string; on: string }>;
  /** Where the project stands, in the file's own words. */
  now: string;
  /** The last releases, the newest first, as the file tells them. */
  releases: Array<{ text: string; day?: string }>;
}

export const NAMES = ['yol-haritasi.md', 'roadmap.md'];
export const SIZE_MOST = 512_000;
/** A line longer than this is no work somebody wrote; reading it whole could hold the phone for seconds. */
const LINE_MOST = 4000;

const LATER = new Set(['sonra', 'daha sonra', 'ileride', 'fikirler', 'gelecek', 'later', 'backlog', 'ideas', 'future', 'someday', 'icebox']);
const PROBLEMS = new Set(['bulunan sorunlar', 'bilinen sorunlar', 'sorunlar', 'hatalar', 'found problems', 'known issues', 'known problems', 'problems', 'issues', 'bugs']);
const WONT = new Set(['yapmayacaklarimiz', 'yapilmayacaklar', 'yapmayacagiz', 'kapsam disi', "won't do", 'wont do', 'out of scope', 'non-goals', 'non goals', 'not doing']);
/** Told, not counted: where the project stands and what was given out. Their check boxes, if any, count as before. */
const TOLD = new Map<string, 'now' | 'releases'>([
  ['su an', 'now'], ['guncel durum', 'now'], ['su anki durum', 'now'], ['current state', 'now'], ['where it stands', 'now'],
  ['surumler', 'releases'], ['surum gecmisi', 'releases'], ['releases', 'releases'], ['release history', 'releases'], ['versions', 'releases'],
]);
const NOW_MOST = 700;
const RELEASE_MOST = 300;
const RELEASES_MOST = 5;
const KINDS: Record<string, string> = { hata: 'hata', bug: 'hata', error: 'hata', mantik: 'mantik', mantiksizlik: 'mantik', logic: 'mantik', karar: 'karar', decision: 'karar' };
const STATES: Record<string, Roadmap['state']> = {
  suruyor: 'suruyor', 'devam ediyor': 'suruyor', aktif: 'suruyor', active: 'suruyor', 'in progress': 'suruyor',
  bekliyor: 'bekliyor', beklemede: 'bekliyor', waiting: 'bekliyor', 'on hold': 'bekliyor', paused: 'bekliyor',
  bitti: 'bitti', tamamlandi: 'bitti', done: 'bitti', finished: 'bitti',
  birakildi: 'birakildi', iptal: 'birakildi', dropped: 'birakildi', abandoned: 'birakildi',
};
const MARKS: Record<string, State> = { x: 'done', X: 'done', '-': 'dropped', '/': 'active', '~': 'active' };

const ITEM = /^([ \t]*)(?:[-*+]|\d{1,3}[.)])[ \t]+\[([^\]\n])\][ \t]+(\S.*)$/u;
const BULLET = /^[ \t]*[-*+][ \t]+(?:\[[^\]\n]\][ \t]+)?(\S.*)$/;
const RULED = /^[ \t]*([-*_])[ \t]*(?:\1[ \t]*){2,}$/;
const RELEASE_DAY = /\s*\((20\d\d-\d\d-\d\d)\)/;
const HEADING = /^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$/;
const FENCE = /^\s*(`{3,}|~{3,})(.*)$/;
const FIELD = /^\s*(?:[-*+]\s+)?\**(hedef|durum|goal|status)\**\s*:\**\s*(\S.*)$/i;
const DAY = /\b(20\d\d-\d\d-\d\d)\b/;
const WAITING = /\(\s*(?:bekliyor|bekleniyor|waiting(?:\s+for)?)\s*:\s*([^()\n]{1,200})\)/i;
const GUARD = /(?:→|->|·|;|,|\.)?\s*\**(?:önlem|onlem|guard|prevention)\**\s*:\s*(\S.*)$/i;
const ASIDE = /\(([^()\n]{1,80})\)/g;

/** Turkish and accented letters as plain small ones: headings and words are matched however they were typed. */
const fold = (text: string) =>
  text.replace(/ı/g, 'i').replace(/İ/g, 'i').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().split(/\s+/).filter(Boolean).join(' ');

const nameOf = (title: string) => fold(title).replace(/^[^\p{L}\p{N}_]*(?:\d+[.)]?\s*)?|[^\p{L}\p{N}_']+$/gu, '');

/** Counted in whole letters, as the engine counts. */
/** Cut between two words: half a key would pass the filter for secrets that the whole one meets. */
const clip = (text: string, most: number) => {
  const letters = [...text];
  if (letters.length <= most) return text;
  const cut = letters.slice(0, most - 1).join('');
  const at = letters[most - 1] === ' ' ? -1 : cut.lastIndexOf(' ');
  return (at < 0 ? cut : cut.slice(0, at)).trimEnd() + '…';
};

function sectionOf(title: string): 'phase' | 'later' | 'problem' | 'wont' {
  const name = nameOf(title);
  if (LATER.has(name)) return 'later';
  if (PROBLEMS.has(name)) return 'problem';
  return WONT.has(name) ? 'wont' : 'phase';
}

/** The lines a reader of the rendered page sees: no frontmatter, code block or comment. */
function visibleLines(text: string): string[] {
  const lines = text.replace(/\r\n?/g, '\n').split('\n');
  let start = 0;
  if (lines[0]?.trim() === '---') {
    const end = lines.findIndex((line, at) => at > 0 && line.trim() === '---');
    if (end > 0) start = end + 1;
  }
  const seen: string[] = [];
  let fence = '';
  let comment = false;
  for (let line of lines.slice(start)) {
    if (fence) {
      const closing = line.trim();
      if (closing.length >= fence.length && [...closing].every((one) => one === fence[0])) fence = '';
      continue;
    }
    let kept = '';
    while (line) {
      if (comment) {
        const end = line.indexOf('-->');
        if (end < 0) break;
        line = line.slice(end + 3);
        comment = false;
      }
      const begin = line.indexOf('<!--');
      if (begin < 0) {
        kept += line;
        break;
      }
      kept += line.slice(0, begin);
      line = line.slice(begin + 4);
      comment = true;
    }
    const opened = FENCE.exec(kept);
    if (opened && !(opened[1][0] === '`' && opened[2].includes('`'))) {
      fence = opened[1];
      continue;
    }
    seen.push(kept.slice(0, LINE_MOST));
  }
  return seen;
}

const words = (text: string) => text.split(/\s+/).filter(Boolean).join(' ');

/** A line without the marks that only dress it. */
const plain = (text: string) =>
  words(
    text
      .replace(/\[([^\]]+)\]\([^)\s]*\)/g, '$1')
      .replace(/\[\[(?:[^\]|]*\|)?([^\]]+)\]\]/g, '$1')
      .replace(/\*\*|__|~~|`/g, ''),
  );

function readItem(mark: string, raw: string, problem: boolean): Item {
  const whole = plain(raw);
  let text = whole;
  const item: Item = { text: whole, state: MARKS[mark] ?? 'open' };
  if (problem) {
    const guard = GUARD.exec(text);
    if (guard) {
      item.guard = guard[1].trim();
      text = text.slice(0, guard.index).replace(/[ .;,·→]+$/, '');
    }
  }
  const waits = WAITING.exec(text);
  if (waits) {
    item.waits = waits[1].trim();
    text = text.slice(0, waits.index) + text.slice(waits.index + waits[0].length);
  }
  for (const aside of text.matchAll(ASIDE)) {
    const kind = problem ? aside[1].split(/[,·|/]/).map((part) => KINDS[fold(part)]).find(Boolean) : undefined;
    const day = DAY.exec(aside[1]);
    // Only what is a mark of ours is taken out of the sentence: a date alone, or a problem's kind.
    if (kind || (day && aside[1].trim() === day[1])) {
      if (kind) item.kind = kind;
      if (day) item.day = day[1];
      text = text.replace(aside[0], () => ' ');
      break;
    }
  }
  item.text = words(text).replace(/[ ·,;→]+$/, '').trim() || whole;
  return item;
}

/** The plan in the file's text. What is not a plan has no phase and no share. */
export function parseRoadmap(text: string): Roadmap {
  const plan: Roadmap = { name: '', goal: '', state: '', phases: [], later: [], problems: [], done: 0, total: 0, percent: null, next: '', waiting: [], now: '', releases: [] };
  let about: 'now' | 'releases' | undefined;
  let inside = false;
  const now: string[] = [];
  const release = (text: string) => {
    if (plan.releases.length >= RELEASES_MOST) return;
    const day = RELEASE_DAY.exec(text);
    const said = day ? words(text.slice(0, day.index) + text.slice(day.index + day[0].length)) : text;
    if (said) plan.releases.push({ text: clip(said, RELEASE_MOST), ...(day ? { day: day[1] } : {}) });
  };
  let phase: Phase | null = null;
  let kind: ReturnType<typeof sectionOf> = 'phase';
  let last: { indent: number; item: Item } | null = null;
  for (const line of visibleLines(text.replace(/^\uFEFF+/, ''))) {
    const heading = HEADING.exec(line);
    if (heading) {
      const title = plain(heading[2]);
      last = null;
      if (heading[1].length === 1 && !plan.name && !plan.phases.length) {
        plan.name = title.replace(/^(?:yol haritası|yol haritasi|roadmap)\s*[:\-–—]\s*/i, '') || title;
        continue;
      }
      if (heading[1].length <= 2) {
        kind = sectionOf(title);
        about = TOLD.get(nameOf(title));
        inside = false;
        phase = kind === 'phase' ? { name: title, items: [], done: 0, total: 0 } : null;
        if (phase) plan.phases.push(phase);
      } else if (about === 'releases') {
        // "### 1.4" with what changed in lines under it is the release; "### Phone" only groups the lines under it.
        inside = /[0-9]/.test(title);
        if (inside) release(title);
      }
      continue; // a deeper heading only orders the lines of the part it is in
    }
    const bullet = about ? BULLET.exec(line) : null;
    if (about === 'releases' && bullet && !inside && !/^\s/.test(line)) release(plain(bullet[1]));
    else if (about === 'now' && line.trim() && !RULED.test(line)) now.push(plain(bullet ? bullet[1] : line));
    const found = ITEM.exec(line);
    if (!found) {
      const field = !plan.phases.length && kind === 'phase' ? FIELD.exec(line) : null;
      if (field) {
        const value = plain(field[2]);
        if (['hedef', 'goal'].includes(fold(field[1]))) plan.goal ||= value;
        else plan.state ||= STATES[fold(value).replace(/\.+$/, '')] ?? '';
      }
      if (line.trim() && !/^\s/.test(line)) last = null;
      continue;
    }
    const indent = [...found[1]].reduce((at, one) => (one === '\t' ? at + 4 - (at % 4) : at + 1), 0);
    const item = readItem(found[2], found[3], kind === 'problem');
    if (last && indent > last.indent) {
      // A step of the line above it: shown with it, never counted beside it.
      const steps = (last.item.steps ??= [0, 0]);
      if (item.state !== 'dropped') {
        if (item.state === 'done') steps[0] += 1;
        steps[1] += 1;
      }
      continue;
    }
    last = { indent, item };
    if (kind === 'later') plan.later.push(item);
    else if (kind === 'problem') plan.problems.push(item);
    else if (kind === 'phase') {
      if (!phase) plan.phases.push((phase = { name: '', items: [], done: 0, total: 0 }));
      phase.items.push(item);
    }
  }
  plan.now = clip(now.join(' '), NOW_MOST);
  plan.phases = plan.phases.filter((one) => one.items.length);
  const counted: Item[] = [];
  for (const one of plan.phases) {
    const lines = one.items.filter((item) => item.state !== 'dropped');
    one.done = lines.filter((item) => item.state === 'done').length;
    one.total = lines.length;
    counted.push(...lines);
  }
  plan.done = counted.filter((item) => item.state === 'done').length;
  plan.total = counted.length;
  plan.percent = plan.total ? Math.floor((plan.done * 100) / plan.total) : null;
  const left = counted.filter((item) => item.state !== 'done');
  const free = left.filter((item) => !item.waits);
  plan.next = (free.find((item) => item.state === 'active') ?? free[0])?.text ?? '';
  plan.waiting = left.filter((item) => item.waits).map((item) => ({ text: item.text, on: item.waits ?? '' }));
  return plan;
}
