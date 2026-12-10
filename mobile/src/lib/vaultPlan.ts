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
export function plan(kept: Record<string, Kept>, files: TreeEntry[]): { fetch: TreeEntry[]; drop: string[] } {
  const notes = files.filter(wanted);
  const present = new Set(notes.map((one) => one.path));
  return {
    fetch: notes.filter((one) => kept[one.path]?.sha !== one.sha),
    drop: Object.keys(kept).filter((path) => !present.has(path)),
  };
}
