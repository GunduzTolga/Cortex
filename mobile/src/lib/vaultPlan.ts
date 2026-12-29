import { isPrivate, isUntrusted, parseNote, titleOf } from './frontmatter';
import type { TreeEntry } from './github';

/**
 * Which of the vault's files the phone keeps, and which it fetches again: Markdown notes only, outside hidden and
 * tool folders, under a size a phone reads comfortably; only those whose blob changed since the last sync.
 */

export interface Kept {
  sha: string;
  /** A private note: kept as its path and sha only, so it is not fetched again; its text and title never kept. */
  private: boolean;
  title: string;
  untrusted: boolean;
}

/**
 * How notes' headers are read; a new number has the notes already on the phone read again (`reread`). 2: a header
 * written as JSON (22 December: every finished task had shown as open, and a private note written so was kept). 3: the
 * Turkish words for private (`özel: true`, `görünürlük: gizli`): a note marked so was kept with its text. 4: `etiketler:
 * [özel]`, `#özel` on a line of its own, tags in quotes side by side, and `visibility: private` inside another property.
 */
export const READER = 4;

/** What the phone keeps of a note besides its text. */
export function keptOf(path: string, sha: string, text: string): Kept {
  const parsed = parseNote(text);
  if (isPrivate(parsed.front)) return { sha, private: true, title: '', untrusted: false };
  return { sha, private: false, title: titleOf(path, parsed), untrusted: isUntrusted(path, parsed.front) };
}

/**
 * The notes an earlier reader kept, read again from their text on the phone: `hide` names the private ones among
 * them, whose text must go. A note whose text is missing is left out, so the next sync fetches it.
 */
export async function reread(
  kept: Record<string, Kept>,
  textOf: (path: string) => Promise<string | undefined>,
): Promise<{ notes: Record<string, Kept>; hide: string[] }> {
  const notes: Record<string, Kept> = {};
  const hide: string[] = [];
  for (const [path, meta] of Object.entries(kept)) {
    if (meta.private) {
      notes[path] = meta;
      continue;
    }
    const text = await textOf(path);
    if (text === undefined) continue;
    notes[path] = keptOf(path, meta.sha, text);
    if (notes[path].private) hide.push(path);
  }
  return { notes, hide };
}

export const NOTE_LIMIT = 1024 * 1024;

const SKIPPED_TOP = new Set(['node_modules', '.git', '.obsidian', '.trash', '.claude', '.agents', '.github', '.opencode', '.codex']);

/** Whether a file of the tree is a note the phone keeps. */
export function wanted(entry: TreeEntry): boolean {
  if (!/\.md$/i.test(entry.path) || entry.size > NOTE_LIMIT) return false;
  const parts = entry.path.split('/');
  if (SKIPPED_TOP.has(parts[0])) return false;
  // Hidden folders and files (`.beyin-…`, `.yakala-…` temporaries) are the tools', not notes.
  return !parts.some((part) => part.startsWith('.'));
}

/** What to fetch (new or changed) and what to drop (gone from the tree, or no longer wanted). */
export function plan(kept: Record<string, Kept>, files: TreeEntry[], whole = true): { fetch: TreeEntry[]; drop: string[] } {
  const notes = files.filter(wanted);
  const present = new Set(notes.map((one) => one.path));
  return {
    fetch: notes.filter((one) => kept[one.path]?.sha !== one.sha),
    // A list GitHub cut short (a very large vault) does not say what is gone: the notes it lacks stay.
    drop: whole ? Object.keys(kept).filter((path) => !present.has(path)) : [],
  };
}
