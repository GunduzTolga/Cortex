import { useEffect, useMemo, useState } from 'react';
import { Browser } from '@capacitor/browser';
import { ArrowLeft, ShieldAlert } from 'lucide-react';
import { isUntrusted, parseNote, titleOf } from '../lib/frontmatter';
import { renderNote } from '../lib/markdown';
import { linkTarget, noteText } from '../lib/vault';
import { Spinner } from './kit';

/** A note read on the phone: its title, its body; outside content marked; [[links]] open the note they name. */
export function NoteView({ path, onOpen, onClose }: { path: string; onOpen: (path: string) => void; onClose: () => void }) {
  const [text, setText] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    setText(undefined);
    void noteText(path).then(setText);
  }, [path]);

  const parsed = useMemo(() => (text ? parseNote(text) : null), [text]);
  const html = useMemo(() => (parsed ? renderNote(parsed.body) : ''), [parsed]);

  const tap = (event: React.MouseEvent<HTMLDivElement>) => {
    const hit = linkTarget(event.target);
    if (!hit) return;
    event.preventDefault();
    if ('external' in hit) void Browser.open({ url: hit.external });
    else if (hit.note) onOpen(hit.note);
  };

  return (
    <div className="fixed inset-0 z-30 flex flex-col bg-paper">
      <div className="flex items-center gap-2 border-b border-line px-3 pt-[calc(env(safe-area-inset-top)+0.5rem)] pb-2">
        <button type="button" onClick={onClose} className="rounded-lg p-2 active:bg-panel-2" aria-label="Geri">
          <ArrowLeft size={22} />
        </button>
        <p className="min-w-0 flex-1 truncate text-[13px] text-muted">{path}</p>
      </div>
      <div className="flex-1 overflow-y-auto px-5 pt-4 pb-[calc(env(safe-area-inset-bottom)+1rem)]">
        {text === undefined ? <Spinner /> : null}
        {text === null ? <p className="text-muted">Bu not telefonda yok: özel ya da henüz eşitlenmedi.</p> : null}
        {parsed ? (
          <>
            {isUntrusted(path, parsed.front) ? (
              <p className="mb-3 flex items-center gap-2 rounded-xl bg-gold/15 px-3 py-2 text-[13px] text-warn">
                <ShieldAlert size={16} /> Dışarıdan gelen içerik (gelen kutusu ya da web)
              </p>
            ) : null}
            {!/^#\s/m.test(parsed.body.slice(0, 200)) ? <h1 className="mb-2 font-display text-2xl font-semibold">{titleOf(path, parsed)}</h1> : null}
            <div className="note text-[15.5px]" onClick={tap} dangerouslySetInnerHTML={{ __html: html }} />
          </>
        ) : null}
      </div>
    </div>
  );
}
