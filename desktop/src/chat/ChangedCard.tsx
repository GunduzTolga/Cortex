import { useState } from 'react';
import { ChevronRight, FileMinus, FilePen, FilePlus, FolderInput, Redo2, Undo2 } from 'lucide-react';
import type { ChangedFile } from '@shared/chat';
import { messageOf } from '@shared/ipcError';
import { type DiffLine, lineDiff } from '../../core/lineDiff';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { refusal, useApp } from '../store/app';
import { useLabel } from '../notes/notesStore';
import { Spinner } from '../ui/ui';
import { openNote } from './noteLinks';
import type { Turn } from './turns';

/**
 * Under an answer that changed notes: which, what in them (its lines out and in), and all of it taken back with one
 * press - and put in place again with another (electron/services/undo.ts).
 */

const HOW: Record<ChangedFile['how'], { icon: React.ReactNode; word: Key }> = {
  changed: { icon: <FilePen size={13} />, word: 'chat.changed.changed' },
  added: { icon: <FilePlus size={13} />, word: 'chat.changed.added' },
  removed: { icon: <FileMinus size={13} />, word: 'chat.changed.removed' },
  moved: { icon: <FolderInput size={13} />, word: 'chat.changed.moved' },
};
const SHOWN = 6;

function Differences({ lines }: { lines: DiffLine[] }) {
  return (
    <pre className="max-h-72 overflow-auto rounded-md bg-paper-2 py-1 font-mono text-[11px] leading-relaxed" data-chat-diff>
      {lines.map((one, at) => (
        <div
          key={at}
          className={`whitespace-pre-wrap break-words px-2 ${one.kind === 'out' ? 'bg-red-50 text-red-800' : one.kind === 'in' ? 'bg-emerald-50 text-emerald-800' : 'text-zinc-500'}`}
          data-chat-diff-line={one.kind}
        >
          {one.kind === 'gap' ? '⋯' : `${one.kind === 'out' ? '−' : one.kind === 'in' ? '+' : ' '} ${one.text}`}
        </div>
      ))}
    </pre>
  );
}

function FileRow({ chat, turn, file, undone }: { chat: string; turn: string; file: ChangedFile; undone: boolean }) {
  const t = useT();
  const label = useLabel(file.path);
  const [lines, setLines] = useState<DiffLine[] | null | 'none'>(null);
  const { icon, word } = HOW[file.how];
  const there = file.how === 'removed' ? undone : file.how === 'added' ? !undone : true;
  const show = async () => {
    if (lines) return setLines(null);
    const change = await window.cortex.chat.change(chat, turn, file.path).catch(() => null);
    const found = change ? lineDiff(change.before, change.after) : [];
    setLines(found.length ? found : 'none');
  };
  return (
    <li data-chat-changed-file={file.path} data-chat-changed-how={file.how}>
      <div className="flex items-center gap-2 py-1">
        <span className="shrink-0 text-zinc-400">{icon}</span>
        {there ? (
          <button type="button" onClick={(event) => openNote(file.path, event.ctrlKey || event.metaKey)} className="min-w-0 truncate text-left text-[12.5px] text-zinc-700 hover:underline" title={file.path}>
            {label}
          </button>
        ) : (
          <span className="min-w-0 truncate text-[12.5px] text-zinc-400 line-through" title={file.path}>
            {label}
          </span>
        )}
        <span className="shrink-0 text-[11px] text-zinc-400">{t(word)}</span>
        {file.how === 'moved' ? null : (
          <button type="button" onClick={() => void show()} aria-expanded={Boolean(lines)} className="ml-auto flex shrink-0 items-center gap-0.5 text-[11px] text-zinc-500 hover:text-darkDelegation" data-chat-changed-show>
            <ChevronRight size={12} className={lines ? 'rotate-90' : ''} />
            {t('chat.changed.show')}
          </button>
        )}
      </div>
      {lines === 'none' ? <p className="pb-1.5 text-[11px] text-zinc-400">{t('chat.changed.noDiff')}</p> : lines ? <Differences lines={lines} /> : null}
    </li>
  );
}

export function ChangedCard({ chat, changed, busy }: { chat: string; changed: NonNullable<Turn['changed']>; busy: boolean }) {
  const t = useT();
  const [all, setAll] = useState(false);
  const [working, setWorking] = useState(false);
  const files = all ? changed.files : changed.files.slice(0, SHOWN);
  const turn = async () => {
    setWorking(true);
    try {
      await window.cortex.chat.undo(chat, changed.turn, changed.undone);
    } catch (err) {
      useApp.getState().toast({ tone: 'error', title: t('chat.changed.failed'), detail: refusal(messageOf(err)) });
    } finally {
      setWorking(false);
    }
  };
  return (
    <section className="mt-3 rounded-xl border border-zinc-200 px-3 py-2" data-chat-changed={changed.undone ? 'undone' : 'done'}>
      <div className="flex items-center gap-2">
        <h3 className="min-w-0 flex-1 text-[12px] font-semibold text-darkDelegation">{t(changed.undone ? 'chat.changed.undone' : 'chat.changed.title', { count: changed.files.length })}</h3>
        <button
          type="button"
          disabled={working || busy}
          onClick={() => void turn()}
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-darkDelegation/25 px-2.5 py-1 text-[11.5px] font-semibold text-darkDelegation hover:border-darkDelegation disabled:opacity-40"
          data-chat-undo={changed.undone ? 'again' : 'back'}
        >
          {working ? <Spinner size={12} /> : changed.undone ? <Redo2 size={13} /> : <Undo2 size={13} />}
          {t(changed.undone ? 'chat.changed.redo' : 'chat.changed.undo')}
        </button>
      </div>
      <ul className="mt-0.5 divide-y divide-zinc-50">
        {files.map((file) => (
          <FileRow key={file.path} chat={chat} turn={changed.turn} file={file} undone={changed.undone} />
        ))}
      </ul>
      {changed.files.length > SHOWN && !all ? (
        <button type="button" onClick={() => setAll(true)} className="py-1 text-[11.5px] text-zinc-500 hover:text-darkDelegation">
          {t('chat.changed.more', { count: changed.files.length - SHOWN })}
        </button>
      ) : null}
      {changed.kept.length ? (
        <p className="pb-1 text-[11.5px] text-warn" data-chat-changed-kept>
          {t('chat.changed.kept', { names: changed.kept.map((one) => one.split('/').at(-1)?.replace(/\.md$/i, '') ?? one).join(', ') })}
        </p>
      ) : null}
    </section>
  );
}
