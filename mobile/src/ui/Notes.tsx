import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ChevronRight, FileText, Search, ShieldAlert, X } from 'lucide-react';
import { type Hit, type Searchable, search } from '../lib/search';
import { folderLook, listFolder, parentOf, trail } from '../lib/folders';
import { ThemeIcon } from './icons';
import { inputClass } from './kit';

/**
 * The notes on the phone, as the desktop's file tree shows them: the vault's folders with the theme's icons and plain
 * names, opened one level at a time; a search over all of them; and the newest captures in the inbox.
 */
export function Notes({ notes, folder, onFolder, onOpen }: { notes: Searchable[]; folder: string; onFolder: (dir: string) => void; onOpen: (path: string) => void }) {
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<Hit[]>([]);

  useEffect(() => {
    const timer = setTimeout(() => setHits(query.trim() ? search(notes, query, 40) : []), 150);
    return () => clearTimeout(timer);
  }, [query, notes]);

  const here = useMemo(() => listFolder(notes, folder), [notes, folder]);
  const inbox = useMemo(
    () =>
      notes
        .filter((note) => note.path.startsWith('📥 000-Inbox/'))
        .sort((a, b) => b.path.split('/').pop()!.localeCompare(a.path.split('/').pop()!))
        .slice(0, 5),
    [notes],
  );

  return (
    <div className="px-4 pb-6">
      <div className="sticky top-0 z-10 -mx-4 bg-paper px-4 pt-3 pb-2">
        <label className="relative block">
          <Search size={18} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-dim" />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`${notes.length} notta ara`} className={`${inputClass} pr-10 pl-10`} enterKeyHint="search" />
          {query ? (
            <button type="button" onClick={() => setQuery('')} className="absolute top-1/2 right-2 -translate-y-1/2 rounded-lg p-1.5 text-dim active:bg-panel-2" aria-label="Aramayı temizle">
              <X size={16} />
            </button>
          ) : null}
        </label>
      </div>

      {query.trim() ? (
        <div className="mt-1">
          <p className="label mb-2 text-muted">{hits.length ? `${hits.length} sonuç` : 'Sonuç yok'}</p>
          {hits.length ? (
            <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper-2">
              {hits.map((hit) => (
                <li key={hit.path}>
                  <button type="button" onClick={() => onOpen(hit.path)} className="w-full px-3.5 py-3 text-left active:bg-panel-2">
                    <p className="flex items-center gap-1.5 font-semibold">
                      {hit.untrusted ? <ShieldAlert size={14} className="shrink-0 text-warn" /> : null}
                      <span className="truncate">{hit.title}</span>
                    </p>
                    <Where path={hit.path} />
                    <p className="mt-1 line-clamp-2 text-[13.5px] leading-snug text-muted">{hit.snippet}</p>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-6 text-center text-muted">“{query.trim()}” hiçbir notta geçmiyor.</p>
          )}
        </div>
      ) : folder ? (
        <div className="mt-1">
          <div className="mb-3 flex items-center gap-1">
            <button type="button" onClick={() => onFolder(parentOf(folder) ?? '')} className="-ml-2 rounded-lg p-2 active:bg-panel-2" aria-label="Üst klasör">
              <ArrowLeft size={20} />
            </button>
            <ThemeIcon {...folderLook(folder)} size={22} />
            <h2 className="ml-1.5 min-w-0 flex-1 truncate font-display text-[21px]">{folderLook(folder).name}</h2>
          </div>
          {trail(folder + '/x').length > 1 ? (
            <p className="mb-3 flex flex-wrap items-center gap-1 text-[12px] text-dim">
              {trail(folder + '/x')
                .slice(0, -1)
                .map((one) => (
                  <button key={one.path} type="button" onClick={() => onFolder(one.path)} className="flex items-center gap-1 rounded px-1 py-0.5 active:bg-panel-2">
                    {one.look.name} <ChevronRight size={12} />
                  </button>
                ))}
            </p>
          ) : null}
          <Listing folders={here.folders} files={here.files} onFolder={onFolder} onOpen={onOpen} />
          {!here.folders.length && !here.files.length ? <p className="py-6 text-center text-muted">Bu klasörde telefona alınmış not yok.</p> : null}
        </div>
      ) : (
        <div className="mt-1 space-y-6">
          <section>
            <p className="label mb-2 text-muted">Klasörler</p>
            <Listing folders={here.folders} files={here.files} onFolder={onFolder} onOpen={onOpen} />
            {!notes.length ? <p className="py-6 text-center text-muted">Telefonda henüz not yok.</p> : null}
          </section>
          {inbox.length ? (
            <section>
              <p className="label mb-2 text-muted">Gelen kutusunda son</p>
              <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper-2">
                {inbox.map((note) => (
                  <li key={note.path}>
                    <button type="button" onClick={() => onOpen(note.path)} className="flex w-full items-center gap-3 px-3.5 py-3 text-left active:bg-panel-2">
                      {note.untrusted ? <ShieldAlert size={18} className="shrink-0 text-warn" /> : <FileText size={18} className="shrink-0 text-dim" />}
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-semibold">{note.title}</span>
                        <span className="block truncate text-[12px] text-dim">{note.path.split('/').pop()?.replace(/\.md$/, '')}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>
      )}
    </div>
  );
}

function Listing({
  folders,
  files,
  onFolder,
  onOpen,
}: {
  folders: ReturnType<typeof listFolder>['folders'];
  files: ReturnType<typeof listFolder>['files'];
  onFolder: (dir: string) => void;
  onOpen: (path: string) => void;
}) {
  if (!folders.length && !files.length) return null;
  return (
    <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper-2">
      {folders.map((one) => (
        <li key={one.path}>
          <button type="button" onClick={() => onFolder(one.path)} className="flex w-full items-center gap-3 px-3.5 py-3 text-left active:bg-panel-2">
            <ThemeIcon icon={one.look.icon} tone={one.look.tone} size={20} />
            <span className={`min-w-0 flex-1 truncate ${one.look.icon === 'pyn' ? 'font-bold' : 'font-medium'}`}>{one.look.name}</span>
            <span className="font-mono text-[11px] text-dim">{one.count}</span>
            <ChevronRight size={16} className="shrink-0 text-dim" />
          </button>
        </li>
      ))}
      {files.map((one) => (
        <li key={one.path}>
          <button type="button" onClick={() => onOpen(one.path)} className="flex w-full items-center gap-3 px-3.5 py-3 text-left active:bg-panel-2">
            <FileText size={18} className="shrink-0 text-dim" />
            <span className="min-w-0 flex-1 truncate">{one.title}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Where a note is, as its folders are shown: the last two, with the first one's icon. */
function Where({ path }: { path: string }) {
  const folders = trail(path);
  if (!folders.length) return null;
  const top = folders[0];
  return (
    <p className="mt-0.5 flex items-center gap-1.5 text-[12px] text-dim">
      <ThemeIcon icon={top.look.icon} tone={top.look.tone} size={13} />
      <span className="truncate">{folders.map((one) => one.look.name).join(' / ')}</span>
    </p>
  );
}
