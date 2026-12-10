import { useEffect, useMemo, useState } from 'react';
import { Inbox, Search, ShieldAlert } from 'lucide-react';
import { type Hit, type Searchable, search } from '../lib/search';
import { INBOX } from '../lib/capture';
import { inputClass } from './kit';

/** Search over the notes on the phone; with nothing typed, the newest captures in the inbox. */
export function Notes({ notes, onOpen }: { notes: Searchable[]; onOpen: (path: string) => void }) {
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<Hit[]>([]);

  useEffect(() => {
    const timer = setTimeout(() => setHits(query.trim() ? search(notes, query, 40) : []), 150);
    return () => clearTimeout(timer);
  }, [query, notes]);

  const inbox = useMemo(
    () =>
      notes
        .filter((note) => note.path.startsWith('📥 000-Inbox/'))
        .sort((a, b) => b.path.localeCompare(a.path))
        .slice(0, 30),
    [notes],
  );

  return (
    <div className="px-4 pb-4">
      <div className="sticky top-0 z-10 -mx-4 bg-paper px-4 pt-3 pb-2">
        <label className="relative block">
          <Search size={18} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-dim" />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`${notes.length} notta ara`} className={`${inputClass} pl-10`} enterKeyHint="search" />
        </label>
      </div>
      {query.trim() ? (
        <ul className="space-y-2">
          {hits.length === 0 ? <p className="py-6 text-center text-muted">Bulunamadı.</p> : null}
          {hits.map((hit) => (
            <li key={hit.path}>
              <button type="button" onClick={() => onOpen(hit.path)} className="w-full rounded-xl border border-line bg-paper-2 px-3.5 py-3 text-left active:bg-panel-2">
                <p className="flex items-center gap-1.5 font-semibold">
                  {hit.untrusted ? <ShieldAlert size={14} className="shrink-0 text-warn" /> : null}
                  <span className="truncate">{hit.title}</span>
                </p>
                <p className="mt-0.5 truncate text-[12px] text-dim">{hit.path}</p>
                <p className="mt-1 line-clamp-2 text-[13.5px] leading-snug text-muted">{hit.snippet}</p>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <>
          <p className="mt-2 mb-2 flex items-center gap-2 text-[13px] font-semibold tracking-wide text-muted uppercase">
            <Inbox size={15} /> Gelen kutusu
          </p>
          <ul className="space-y-2">
            {inbox.length === 0 ? <p className="py-4 text-muted">{INBOX} boş.</p> : null}
            {inbox.map((note) => (
              <li key={note.path}>
                <button type="button" onClick={() => onOpen(note.path)} className="w-full rounded-xl border border-line bg-paper-2 px-3.5 py-3 text-left active:bg-panel-2">
                  <p className="truncate font-semibold">{note.title}</p>
                  <p className="mt-0.5 truncate text-[12px] text-dim">{note.path.split('/').pop()}</p>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
