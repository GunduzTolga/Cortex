import { createHash } from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { gunzipSync, gzipSync } from 'node:zlib';
import { app } from 'electron';
import type { ChangedFile } from '../../shared/chat';
import { writeWhole } from './fileWrite';

/**
 * What an answer changed in the vault, and the way back (src/chat/ChangedCard.tsx).
 *
 * The AI tools write notes with hands of their own - an edit, a command - so nothing stands between them and a file.
 * The vault's text files are looked at before a turn and again after it instead: what differs is what the turn changed,
 * and what each file was is kept, in the app's own folder, by its digest and once. Only a file that has a new time or
 * size since the last look is read again.
 *
 * What is not the answer's is left out: what the person saved from the notes screen meanwhile, what the engine writes
 * of its own (receipts, the day's log). While the vault is synced, the daily work writes or another chat answers, only
 * the files the answer's own steps name are taken for its. Undone, a file goes back to what it was only if it still is
 * what the turn left: written since, it is not touched and said so. A note the turn added goes to the vault's bin.
 */

const TEXT = /\.(md|markdown|txt|canvas|base|csv)$/i;
const ENGINE = /^(receipts\/|daily\/|knowledge\/v3\/|knowledge\/(index|log)\.md$|.*\/Last-Session\.md$)/;
const FILE_MAX = 1_000_000;
const FILES_MAX = 40_000;
const DEPTH_MAX = 24;
const AT_ONCE = 16;
const TURNS_KEPT = 60;
/** A turn does not wait longer for the look before it: the first look of a large vault goes on beside it. */
const WAIT_MS = 1_500;
const DIFF_MAX = 200_000;

interface Seen {
  time: number;
  size: number;
  sha: string;
}
type Look = Map<string, Seen>;

interface KeptChange {
  path: string;
  /** What it was before the turn and after it, by digest; null where it was not there. */
  before: string | null;
  after: string | null;
}
interface KeptTurn {
  id: string;
  chat: string;
  at: number;
  changes: KeptChange[];
}

export interface TurnLook {
  vault: string;
  startedAt: number;
  before: Promise<Look | null>;
  /** Written by the person from the app while the turn went on. */
  person: Set<string>;
  /** Something else wrote into the vault meanwhile: only what the steps name is the answer's. */
  others: boolean;
}

const home = (vault: string) => path.join(app.getPath('userData'), 'onceki', createHash('sha256').update(vault).digest('hex').slice(0, 16));
const blobOf = (vault: string, sha: string) => path.join(home(vault), 'icerik', sha.slice(0, 2), `${sha}.gz`);

let looks: { vault: string; seen: Look } | null = null;
/** The vault's bin (services/vaultNotes.ts), given by the IPC module: the whole-vault reader is imported by nothing the chat imports. */
let bin: ((relative: string) => Promise<unknown>) | null = null;
export function undoBin(trash: (relative: string) => Promise<unknown>): void {
  bin = trash;
}

let line: Promise<unknown> = Promise.resolve();
const open = new Set<TurnLook>();

/** The vault's text files as they are, hidden folders and links left out; null when there are too many to keep. */
async function filesOf(vault: string): Promise<Array<{ path: string; time: number; size: number }> | null> {
  const out: Array<{ path: string; time: number; size: number }> = [];
  const folders: Array<{ inside: string; depth: number }> = [{ inside: '', depth: 0 }];
  while (folders.length) {
    const part = folders.splice(0, AT_ONCE);
    await Promise.all(
      part.map(async ({ inside, depth }) => {
        const entries = await fs.readdir(path.join(vault, inside), { withFileTypes: true }).catch(() => []);
        await Promise.all(
          entries.map(async (entry) => {
            if (entry.name.startsWith('.') || entry.isSymbolicLink()) return;
            const relative = inside ? `${inside}/${entry.name}` : entry.name;
            if (entry.isDirectory()) {
              if (depth < DEPTH_MAX) folders.push({ inside: relative, depth: depth + 1 });
            } else if (entry.isFile() && TEXT.test(entry.name) && !ENGINE.test(relative)) {
              const stat = await fs.lstat(path.join(vault, relative)).catch(() => null);
              if (stat && stat.size <= FILE_MAX) out.push({ path: relative, time: stat.mtimeMs, size: stat.size });
            }
          }),
        );
      }),
    );
    if (out.length > FILES_MAX) return null;
  }
  return out;
}

/** What is being kept now, by its file: notes that hold the same are looked at together, and one file holds them all. */
const keeping = new Map<string, Promise<void>>();

function keep(vault: string, sha: string, bytes: Buffer): Promise<void> {
  const file = blobOf(vault, sha);
  let going = keeping.get(file);
  if (!going) {
    going = keepAs(file, bytes).finally(() => keeping.delete(file));
    keeping.set(file, going);
  }
  return going;
}

async function keepAs(file: string, bytes: Buffer): Promise<void> {
  const there = () => fs.access(file).then(() => true, () => false);
  if (await there()) return;
  await fs.mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
  const temp = `${file}.${process.pid}.${Math.random().toString(36).slice(2)}`;
  await fs.writeFile(temp, gzipSync(bytes), { mode: 0o600 });
  try {
    await fs.rename(temp, file);
  } catch (err) {
    await fs.rm(temp, { force: true });
    // There already, put by another Cortex: it is named by what it holds, so it is the same.
    if (!(await there())) throw err;
  }
}

async function contentOf(vault: string, sha: string): Promise<Buffer | null> {
  const bytes = await fs.readFile(blobOf(vault, sha)).then(gunzipSync, () => null);
  return bytes && createHash('sha256').update(bytes).digest('hex') === sha ? bytes : null;
}

function read<T>(file: string, fallback: T): Promise<T> {
  return fs.readFile(file, 'utf8').then((text) => JSON.parse(text) as T).catch(() => fallback);
}

/** The vault looked at, one look at a time: what is new or changed since the last is read and kept. */
function look(vault: string): Promise<Look | null> {
  const next = line.then(async () => {
    const before: Look = looks?.vault === vault ? looks.seen : new Map(await read<Array<[string, Seen]>>(path.join(home(vault), 'son.json'), []));
    const files = await filesOf(vault);
    if (!files) return null;
    const seen: Look = new Map();
    let changed = files.length !== before.size;
    for (let at = 0; at < files.length; at += AT_ONCE) {
      await Promise.all(
        files.slice(at, at + AT_ONCE).map(async (file) => {
          const had = before.get(file.path);
          if (had && had.time === file.time && had.size === file.size) {
            seen.set(file.path, had);
            return;
          }
          const bytes = await fs.readFile(path.join(vault, file.path)).catch(() => null);
          if (!bytes) return;
          const sha = createHash('sha256').update(bytes).digest('hex');
          await keep(vault, sha, bytes);
          seen.set(file.path, { time: file.time, size: file.size, sha });
          changed = true;
        }),
      );
    }
    looks = { vault, seen };
    if (changed) writeWhole(path.join(home(vault), 'son.json'), JSON.stringify([...seen]), 0o600);
    return seen;
  });
  line = next.catch(() => undefined);
  return next.catch(() => null);
}

/** Looked at once when a vault is opened, so the first turn has only what changed since to read. */
export function warmUndo(vault: string | null): void {
  if (vault) void look(vault).then(() => prune(vault));
}

/** Before a turn: what the vault is now. Waited for a moment only. */
export async function turnBegins(vault: string): Promise<TurnLook> {
  const turn: TurnLook = { vault, startedAt: Date.now(), before: look(vault), person: new Set(), others: false };
  // Another answer going on in the same vault: neither can be told from the other by the files alone.
  for (const one of open) if (one.vault === vault) one.others = turn.others = true;
  open.add(turn);
  await Promise.race([turn.before, new Promise((done) => setTimeout(done, WAIT_MS))]);
  return turn;
}

/** A file the person wrote, moved or deleted from the app: not the answer's. A folder stands for all in it. */
export function personWrote(...paths: unknown[]): void {
  for (const one of open) for (const file of paths) if (typeof file === 'string') one.person.add(file);
}

/** The sync or the daily work writes into the vault now. */
export function othersWrite(): void {
  for (const one of open) one.others = true;
}

const isUnder = (file: string, places: Iterable<string>) => [...places].some((one) => file === one || file.startsWith(`${one}/`));

/** After a turn: what it changed, kept to be undone; null when nothing, or when it cannot be told. */
export async function turnEnds(turn: TurnLook, chat: string, id: string, stepPaths: readonly string[]): Promise<ChangedFile[] | null> {
  open.delete(turn); // the next answer may begin at once, and is no other one going on beside it
  const before = await turn.before;
  const after = before && (await look(turn.vault));
  if (!before || !after) return null;
  const named = new Set(stepPaths.map((one) => one.split('\\').join('/')));
  const changes: KeptChange[] = [];
  for (const file of new Set([...before.keys(), ...after.keys()])) {
    const was = before.get(file);
    const is = after.get(file);
    if (was?.sha === is?.sha) continue;
    // Read after the turn began, and never before it: what it was is not known, so there is no way back to offer.
    if (was && was.time > turn.startedAt) continue;
    if (isUnder(file, turn.person) || (turn.others && !named.has(file))) continue;
    changes.push({ path: file, before: was?.sha ?? null, after: is?.sha ?? null });
  }
  if (!changes.length) return null;
  const file = path.join(home(turn.vault), 'turlar.json');
  const turns = (await read<KeptTurn[]>(file, [])).filter((one) => one.id !== id);
  turns.push({ id, chat, at: Date.now(), changes });
  writeWhole(file, JSON.stringify(turns.slice(-TURNS_KEPT)), 0o600);
  return shown(changes);
}

/** The changes as the window shows them: a file gone here and there again there, unchanged, was moved. */
export function shown(changes: readonly KeptChange[]): ChangedFile[] {
  const gone = changes.filter((one) => one.after === null);
  const taken = new Set<string>();
  const out: ChangedFile[] = [];
  for (const one of changes) {
    if (one.after === null) continue;
    const from = one.before === null ? gone.find((other) => other.before === one.after && !taken.has(other.path)) : undefined;
    if (from) taken.add(from.path);
    out.push({ path: one.path, how: from ? 'moved' : one.before === null ? 'added' : 'changed', ...(from ? { from: from.path } : {}) });
  }
  for (const one of gone) if (!taken.has(one.path)) out.push({ path: one.path, how: 'removed' });
  return out.sort((a, b) => a.path.localeCompare(b.path, 'tr'));
}

async function turnOf(vault: string, id: unknown): Promise<KeptTurn | null> {
  return (await read<KeptTurn[]>(path.join(home(vault), 'turlar.json'), [])).find((one) => one.id === id) ?? null;
}

/** Where a kept path is on the disk: inside the vault, through no link. */
async function placeOf(vault: string, relative: string): Promise<string | null> {
  const parts = relative.split('/');
  if (path.isAbsolute(relative) || parts.some((one) => !one || one === '.' || one === '..' || one.includes('\\'))) return null;
  let at = vault;
  for (const part of parts) {
    at = path.join(at, part);
    const stat = await fs.lstat(at).catch(() => null);
    if (stat?.isSymbolicLink()) return null;
  }
  return at;
}

/**
 * A turn's changes taken back, or (`again`) put in place again. Each file only from exactly what the turn left (or
 * what it was, when done again); the others are named in `kept`.
 */
export async function undoTurn(vault: string, id: unknown, again = false): Promise<{ done: number; kept: string[] }> {
  const turn = await turnOf(vault, id);
  if (!turn) return { done: 0, kept: [] };
  const work = line.then(async () => {
    let done = 0;
    const kept: string[] = [];
    for (const change of turn.changes) {
      const [from, to] = again ? [change.before, change.after] : [change.after, change.before];
      const place = await placeOf(vault, change.path);
      const bytes = place ? await fs.readFile(place).catch(() => null) : null;
      const now = bytes ? createHash('sha256').update(bytes).digest('hex') : null;
      if (now === to) {
        done += 1; // as wanted already
        continue;
      }
      const content = to === null ? null : await contentOf(vault, to);
      if (!place || now !== from || (to === null ? !bin : !content)) {
        kept.push(change.path);
        continue;
      }
      try {
        if (content) writeWhole(place, content.toString('utf8'));
        else await bin?.(change.path);
        done += 1;
      } catch {
        kept.push(change.path);
      }
    }
    return { done, kept };
  });
  line = work.catch(() => undefined);
  const result = await work;
  void look(vault);
  return result;
}

/** One file of a turn, before and after, for its differences to be read. */
export async function changeOf(vault: string, id: unknown, file: unknown): Promise<{ before: string; after: string } | null> {
  const change = (await turnOf(vault, id))?.changes.find((one) => one.path === file);
  if (!change) return null;
  const text = async (sha: string | null) => (sha === null ? '' : ((await contentOf(vault, sha))?.toString('utf8') ?? null));
  const [before, after] = [await text(change.before), await text(change.after)];
  return before === null || after === null || before.length + after.length > DIFF_MAX ? null : { before, after };
}

/** What no kept turn and no look names any more is let go. */
async function prune(vault: string): Promise<void> {
  const folder = path.join(home(vault), 'icerik');
  await (line = line.then(async () => {
    const needed = new Set([...(looks?.vault === vault ? looks.seen.values() : [])].map((one) => one.sha));
    if (!needed.size) return;
    for (const turn of await read<KeptTurn[]>(path.join(home(vault), 'turlar.json'), [])) for (const one of turn.changes) for (const sha of [one.before, one.after]) if (sha) needed.add(sha);
    for (const part of await fs.readdir(folder).catch(() => [])) {
      for (const name of await fs.readdir(path.join(folder, part)).catch(() => [])) if (!needed.has(name.replace(/\.gz$/, ''))) await fs.rm(path.join(folder, part, name), { force: true }).catch(() => undefined);
    }
  }).catch(() => undefined));
}
