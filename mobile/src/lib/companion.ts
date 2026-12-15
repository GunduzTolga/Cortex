import { redact } from './secrets';

/**
 * The opening memory the desktop's agent gets, as the phone can give it to Pyn: the core note, the binding rules, the
 * newest handoff cards and the open threads. The engine builds the same pieces in beyin_v3_companion.excerpt; this
 * file follows its section rules so the phone's Pyn starts from what the desktop's does, in a smaller budget.
 */

export const COMPANION = '🔮 850-Companion';
export const CORE = `${COMPANION}/Core.md`;
export const RULES = `${COMPANION}/Kurallar.md`;
export const LAST_SESSION = `${COMPANION}/Last-Session.md`;
export const THREADS = `${COMPANION}/Threads.md`;

/** Characters each piece may take in the system prompt. A phone model's context is small; rules weigh most. */
export const BUDGET = { core: 2500, rules: 2500, lastSession: 1500, threads: 1500 } as const;

export interface Memory {
  core: string | null;
  rules: string | null;
  lastSession: string | null;
  threads: string | null;
}

export const EMPTY_MEMORY: Memory = { core: null, rules: null, lastSession: null, threads: null };

const PIN = /<!--\s*beyin:pin\s*-->/i;
const SCOPED = /\[(?:kapsam|scope):[^\]]*\]/i;

/** Text without a leading BOM and YAML front matter. */
function body(text: string): string {
  const plain = text.replace(/^﻿/, '');
  const front = /^---\r?\n[\s\S]*?\r?\n---\r?\n?/.exec(plain);
  return front ? plain.slice(front[0].length) : plain;
}

/** Lines outside fenced code blocks, with their offsets: a heading inside an example is not a boundary. */
function liveLines(text: string): Array<{ start: number; line: string }> {
  const out: Array<{ start: number; line: string }> = [];
  let fence: string | null = null;
  let at = 0;
  for (const line of text.split('\n')) {
    const mark = /^\s{0,3}(`{3,}|~{3,})/.exec(line);
    if (mark) {
      if (fence === null) fence = mark[1][0];
      else if (mark[1][0] === fence) fence = null;
    } else if (fence === null) {
      out.push({ start: at, line: line.replace(/\r$/, '') });
    }
    at += line.length + 1;
  }
  return out;
}

/** Threads.md: the active section only (the engine's ACTIVE headings), closed threads stay out. */
export function threadsExcerpt(text: string): string {
  const plain = body(text);
  const lines = liveLines(plain);
  const active = lines.find(({ line }) => /^## (?:(?:Active|Open)(?: Threads)?|Aktif[^\n]*|A[çc][ıi]k(?:[ \t][^\n]*)?)\s*$/i.test(line));
  if (!active) return plain.trim();
  const closed = lines.find(({ start, line }) => start > active.start && /^## (?:Closed|Kapan|Kapalı)/i.test(line));
  return plain.slice(active.start, closed ? closed.start : undefined).trim();
}

/** Last-Session.md: the cards above "## Previous Sessions" / "## Önceki", newest first as the agents write them. */
export function lastSessionExcerpt(text: string): string {
  const plain = body(text);
  const previous = liveLines(plain).find(({ line }) => /^## (?:Previous|Önceki)/i.test(line));
  return (previous ? plain.slice(0, previous.start) : plain).trim();
}

/** The rule items of Kurallar.md: a "- " item and its indented continuation lines. */
function ruleItems(text: string): string[] {
  const items: string[] = [];
  let current: string[] | null = null;
  for (const { line } of liveLines(text)) {
    if (/^[-*] /.test(line)) {
      if (current) items.push(current.join('\n'));
      current = [line];
    } else if (current && /^\s+\S/.test(line)) {
      current.push(line);
    } else {
      if (current) items.push(current.join('\n'));
      current = null;
    }
  }
  if (current) items.push(current.join('\n'));
  return items;
}

/**
 * Kurallar.md as rules: pinned rules first, then the rest in file order. A rule scoped to one project
 * ("[kapsam: Binam]") stays out, as the engine leaves it out when no project is active. A file with no list
 * items is given as it is.
 */
export function rulesExcerpt(text: string): string {
  const plain = body(text);
  const items = ruleItems(plain).filter((item) => !SCOPED.test(item) && !/\(buraya kendi kuralın\)/.test(item));
  if (!items.length) return plain.trim();
  const pinned = items.filter((item) => PIN.test(item));
  const rest = items.filter((item) => !PIN.test(item));
  return [...pinned, ...rest].map((item) => item.replace(PIN, '').trimEnd()).join('\n');
}

/** Cut to a budget at a line end where one is near, and say it was cut. */
export function clip(text: string, limit: number): string {
  if (text.length <= limit) return text;
  const cut = text.slice(0, limit);
  const end = cut.lastIndexOf('\n');
  return (end > limit * 0.6 ? cut.slice(0, end) : cut) + '\n…(kesildi)';
}

/** The memory as the model gets it: each piece cut to its budget, secret shapes masked. */
export function memoryFrom(texts: Memory): Memory {
  const shape = (text: string | null, pick: (text: string) => string, limit: number) => {
    if (text === null) return null;
    const picked = pick(text).trim();
    return picked ? clip(redact(picked).text, limit) : null;
  };
  return {
    core: shape(texts.core, body, BUDGET.core),
    rules: shape(texts.rules, rulesExcerpt, BUDGET.rules),
    lastSession: shape(texts.lastSession, lastSessionExcerpt, BUDGET.lastSession),
    threads: shape(texts.threads, threadsExcerpt, BUDGET.threads),
  };
}
