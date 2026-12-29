import { createStore, del, get, set } from 'idb-keyval';
import { parseNote } from './frontmatter';
import { blobText, createFile, tree, updateFile } from './github';
import { type Searchable } from './search';
import { editTask, type TaskChange } from './taskEdit';
import { dayOf, type Task, taskOf } from './tasks';
import { type Kept, keptOf, plan, READER, reread } from './vaultPlan';
import { buildCard, INBOX, nextName } from './capture';
import { cardOf, inInbox, type InboxCard, sortCards } from './waiting';

/**
 * The phone's copy of the vault's notes, read from GitHub: an index (path → sha, title, private, untrusted) and each
 * non-private note's text, in IndexedDB. Not a vault copy: no git, no private note's text or title. What it writes
 * back is a new card in the inbox and a task's state (finished, put off), each straight to GitHub.
 */

const store = createStore('cortex-kasa', 'notlar');

export interface VaultState {
  repo: string;
  branch: string;
  commit: string;
  syncedAt: number;
  notes: Record<string, Kept>;
  /** The reader the notes were read with (vaultPlan READER); missing before there was a number. */
  reader?: number;
}

let state: VaultState | null = null;
const texts = new Map<string, string>();

export async function loadVault(repo: string): Promise<VaultState | null> {
  const kept = (await get<VaultState>('state', store)) ?? null;
  if (!kept || kept.repo !== repo) return null;
  if (kept.reader !== READER) {
    // Before anything is shown or given to Pyn: a private note an earlier version did not see as one goes first.
    const { notes, hide } = await reread(kept.notes, (path) => get<string>('note:' + path, store));
    for (const path of hide) await del('note:' + path, store);
    kept.notes = notes;
    kept.reader = READER;
    await set('state', kept, store);
  }
  state = kept;
  return state;
}

export async function forgetVault(): Promise<void> {
  if (state) for (const path of Object.keys(state.notes)) await del('note:' + path, store);
  await del('state', store);
  state = null;
  texts.clear();
}

/** A note's text, never a private one's. */
export async function noteText(path: string): Promise<string | null> {
  const meta = state?.notes[path];
  if (!meta || meta.private) return null;
  if (texts.has(path)) return texts.get(path) ?? null;
  const text = (await get<string>('note:' + path, store)) ?? null;
  if (text !== null) texts.set(path, text);
  return text;
}

export interface SyncProgress {
  done: number;
  total: number;
}

/**
 * The vault as GitHub has it now: the changed notes fetched, the gone ones dropped. Six at a time; a private note's
 * text is read once to see it is private, then dropped, never stored.
 */
export async function syncVault(repo: string, branch: string, progress: (step: SyncProgress) => void): Promise<VaultState> {
  const previous = state?.repo === repo ? state : await loadVault(repo);
  const notes: Record<string, Kept> = { ...(previous?.notes ?? {}) };
  const listed = await tree(repo, branch);
  const { fetch, drop } = plan(notes, listed.files, !listed.truncated);
  for (const path of drop) {
    delete notes[path];
    texts.delete(path);
    await del('note:' + path, store);
  }
  let done = 0;
  progress({ done, total: fetch.length });
  const queue = [...fetch];
  const worker = async () => {
    for (let entry = queue.shift(); entry; entry = queue.shift()) {
      const text = await blobText(repo, entry.sha);
      const kept = keptOf(entry.path, entry.sha, text);
      notes[entry.path] = kept;
      if (kept.private) {
        texts.delete(entry.path);
        await del('note:' + entry.path, store);
      } else {
        texts.set(entry.path, text);
        await set('note:' + entry.path, text, store);
      }
      done += 1;
      progress({ done, total: fetch.length });
    }
  };
  await Promise.all(Array.from({ length: 6 }, worker));
  state = { repo, branch, commit: listed.commit, syncedAt: Date.now(), notes, reader: READER };
  await set('state', state, store);
  return state;
}

/** Every non-private note, with its text, for search. */
export async function searchable(): Promise<Searchable[]> {
  if (!state) return [];
  const out: Searchable[] = [];
  for (const [path, meta] of Object.entries(state.notes)) {
    if (meta.private) continue;
    const text = await noteText(path);
    if (text !== null) out.push({ path, title: meta.title, text, untrusted: meta.untrusted });
  }
  return out;
}

/** The open tasks among the notes. */
export async function openTasks(): Promise<Task[]> {
  if (!state) return [];
  const tasks: Task[] = [];
  for (const [path, meta] of Object.entries(state.notes)) {
    if (meta.private) continue;
    const text = await noteText(path);
    if (text === null) continue;
    const parsed = parseNote(text);
    const task = taskOf(path, meta.title, parsed.front, parsed.body);
    if (task) tasks.push(task);
  }
  return tasks;
}

/** The task was changed on another device since the last sync: the vault is read again before another try. */
export class TaskMoved extends Error {
  constructor() {
    super('Bu görev az önce başka bir cihazda değişmiş. Yenileniyor, sonra bir daha dene.');
  }
}

const CHANGE_WORDS: Record<string, string> = { done: 'bitti', cancelled: 'iptal' };

/** A task's state changed on GitHub, then here; what gives it its state back. Never over a version not seen. */
export async function changeTask(path: string, change: TaskChange): Promise<TaskChange> {
  const meta = state?.notes[path];
  const text = await noteText(path);
  if (!state || !meta || text === null) throw new TaskMoved();
  const edited = editTask(text, change, dayOf(new Date()));
  if ('refused' in edited)
    throw new Error(
      edited.refused === 'strict'
        ? 'Bu görev kanıtla kapanıyor: bilgisayardaki Pyn’e kapattır.'
        : 'Bu görevin başlığı telefonda değiştirilemedi; notu bilgisayarda düzelt.',
    );
  const { repo, branch } = state;
  const word = change.status !== undefined ? (CHANGE_WORDS[change.status] ?? 'yeniden açıldı') : change.due ? `tarih ${change.due}` : 'tarihsiz';
  const sha = await updateFile(repo, branch, path, meta.sha, edited.text, `Telefon: görev ${word}: ${meta.title.slice(0, 80)}`);
  if (sha === null) throw new TaskMoved();
  texts.set(path, edited.text);
  await set('note:' + path, edited.text, store);
  // A sync running meanwhile puts its own list in place of this one, with the older sha: the next sync fetches the note.
  if (state?.repo === repo) {
    state.notes[path] = keptOf(path, sha, edited.text);
    await set('state', state, store);
  }
  return edited.before;
}

/** A capture written as a new card in the inbox; its path. `origin` names the writer (Pyn's own captures say so). */
export async function captureNote(input: { title?: string; text: string; origin?: string }): Promise<{ path: string; redacted: number }> {
  if (!state) throw new Error('Önce kasayı seç ve eşitle.');
  const card = buildCard({ ...input, origin: input.origin ?? 'Cortex Telefon' });
  // A taken name is tried again as -2, -3…; GitHub's 422 can also mean another refusal, so not forever.
  for (let attempt = 1; attempt <= 50; attempt += 1) {
    const path = `${INBOX}/${nextName(card.name, attempt)}`;
    const made = await createFile(state.repo, state.branch, path, card.text, `Telefon: yakala ${path.split('/').pop()}`);
    if (made) return { path, redacted: card.redacted };
  }
  throw new Error('Gelen kutusunda bu adla çok fazla not var.');
}

/** The cards in the capture inbox, newest first. A card is never private, so its text is on the phone. */
export async function inboxCards(): Promise<InboxCard[]> {
  if (!state) return [];
  const cards: InboxCard[] = [];
  for (const [path, meta] of Object.entries(state.notes)) {
    if (meta.private || !inInbox(path)) continue;
    const text = await noteText(path);
    if (text !== null) cards.push(cardOf(path, text));
  }
  return sortCards(cards);
}

export const vaultState = () => state;

/** The note an Obsidian link names (a file name or a path, without `.md`): the first non-private one of that name. */
export function findNote(name: string): string | null {
  const wanted = name.toLowerCase().replace(/\.md$/, '');
  const found = Object.entries(state?.notes ?? {}).find(([path, meta]) => {
    if (meta.private) return false;
    const plain = path.toLowerCase().replace(/\.md$/, '');
    return plain === wanted || plain.endsWith('/' + wanted);
  });
  return found ? found[0] : null;
}

/** A tap in rendered note HTML: an outside link opens in the browser, a `[[link]]` gives the note it names. */
export function linkTarget(target: EventTarget): { external: string } | { note: string | null } | null {
  const link = (target as HTMLElement).closest?.('a');
  if (!link) return null;
  if (link.dataset.external) return { external: link.getAttribute('href') ?? '' };
  return link.dataset.note ? { note: findNote(link.dataset.note) } : null;
}
