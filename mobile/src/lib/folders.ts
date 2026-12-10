/**
 * The vault's folders as the Ananas theme shows them (tema/ananas/ananas.css, "Klasör ikonları"): a system folder's
 * plain Turkish name, its icon and its tone, in place of the emoji name on disk. The names on disk never change; only
 * what is shown does. A folder the table does not know is shown by its own name, without a leading emoji.
 */

export type FolderIcon =
  | 'gelen'
  | 'yakala'
  | 'notlar'
  | 'pano'
  | 'projeler'
  | 'bilgi'
  | 'araclar'
  | 'pyn'
  | 'arsiv'
  | 'sablonlar'
  | 'gunlukler'
  | 'makbuzlar'
  | 'gorevler'
  | 'klasor';

/** The theme's tones (--ananas-ton-*): inbox slate, captures and receipts dark gold, projects and knowledge violet,
 *  tools and journals moss, tasks and the board brick, archive and templates faint. */
export type FolderTone = 'arduvaz' | 'koyu-altin' | 'menekse' | 'yosun' | 'tugla' | 'soluk' | 'muted';

export interface FolderLook {
  name: string;
  icon: FolderIcon;
  tone: FolderTone;
}

const KNOWN: Record<string, FolderLook> = {
  '📥 000-Inbox': { name: 'Gelen Kutusu', icon: 'gelen', tone: 'arduvaz' },
  '📥 000-Inbox/Yakala': { name: 'Yakalananlar', icon: 'yakala', tone: 'koyu-altin' },
  '📥 000-Inbox/Dump': { name: 'Hızlı Notlar', icon: 'notlar', tone: 'arduvaz' },
  '🎯 100-Command-Center': { name: 'Komuta Merkezi', icon: 'pano', tone: 'tugla' },
  '🏰 300-Projects': { name: 'Projeler', icon: 'projeler', tone: 'menekse' },
  '🧠 500-Knowledge': { name: 'Bilgi', icon: 'bilgi', tone: 'menekse' },
  '✅ 500-Tasks': { name: 'Görevler', icon: 'gorevler', tone: 'tugla' },
  '🛠️ 600-Arsenal': { name: 'Araçlar', icon: 'araclar', tone: 'yosun' },
  '🔮 850-Companion': { name: 'Pyn', icon: 'pyn', tone: 'muted' },
  '🔮 850-Companion/Arşiv': { name: 'Arşiv', icon: 'arsiv', tone: 'soluk' },
  '📦 900-Archive': { name: 'Arşiv', icon: 'arsiv', tone: 'soluk' },
  '📋 Templates': { name: 'Şablonlar', icon: 'sablonlar', tone: 'soluk' },
  knowledge: { name: 'Bilgi Tabanı', icon: 'bilgi', tone: 'menekse' },
  daily: { name: 'Günlükler', icon: 'gunlukler', tone: 'yosun' },
  receipts: { name: 'Makbuzlar', icon: 'makbuzlar', tone: 'koyu-altin' },
  tasks: { name: 'Görevler', icon: 'gorevler', tone: 'tugla' },
};

/** A name without the emoji the vault's system folders start with ("🧠 500-Knowledge" → "500-Knowledge"). */
export function plainName(segment: string): string {
  return segment.replace(/^[^\p{L}\p{N}]+/u, '').trim() || segment;
}

/** How a folder is shown: the theme's name, icon and tone, or its own name with a plain folder icon. */
export function folderLook(path: string): FolderLook {
  const known = KNOWN[path.normalize('NFC')];
  if (known) return known;
  return { name: plainName(path.split('/').pop() ?? path), icon: 'klasor', tone: 'muted' };
}

export interface FolderEntry {
  path: string;
  look: FolderLook;
  /** Notes anywhere under it. */
  count: number;
}

export interface FileEntry {
  path: string;
  title: string;
}

/**
 * What one folder holds among the notes on the phone ('' is the vault's top): its folders, in the order of their
 * names on disk (the vault's numbers order them), then its notes by title. The agents' instruction files at the top
 * are left out.
 */
export function listFolder(notes: Array<{ path: string; title: string }>, dir: string): { folders: FolderEntry[]; files: FileEntry[] } {
  const prefix = dir ? dir + '/' : '';
  const counts = new Map<string, number>();
  const files: FileEntry[] = [];
  for (const note of notes) {
    if (!note.path.startsWith(prefix)) continue;
    const rest = note.path.slice(prefix.length);
    const slash = rest.indexOf('/');
    if (slash < 0) {
      if (!dir && /^(AGENTS|CLAUDE)\.md$/i.test(rest)) continue;
      files.push({ path: note.path, title: note.title });
    } else {
      const folder = prefix + rest.slice(0, slash);
      counts.set(folder, (counts.get(folder) ?? 0) + 1);
    }
  }
  const folders = [...counts].map(([path, count]) => ({ path, look: folderLook(path), count }));
  folders.sort((a, b) => plainName(a.path.split('/').pop()!).localeCompare(plainName(b.path.split('/').pop()!), 'tr', { numeric: true }));
  files.sort((a, b) => a.title.localeCompare(b.title, 'tr', { numeric: true }));
  return { folders, files };
}

/** The folders a note's path passes through, from the top, each with how it is shown. */
export function trail(path: string): FolderEntry[] {
  const parts = path.split('/').slice(0, -1);
  return parts.map((_, index) => {
    const at = parts.slice(0, index + 1).join('/');
    return { path: at, look: folderLook(at), count: 0 };
  });
}

/** The folder above ('' above a top folder, null above the top). */
export function parentOf(dir: string): string | null {
  if (!dir) return null;
  const at = dir.lastIndexOf('/');
  return at < 0 ? '' : dir.slice(0, at);
}
