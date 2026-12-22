import { useEffect, useMemo, useState } from 'react';
import { Browser } from '@capacitor/browser';
import { ArrowLeft, CalendarClock, Check, ShieldAlert, X } from 'lucide-react';
import { type Front, type FrontValue, isUntrusted, parseNote, titleOf } from '../lib/frontmatter';
import { trail } from '../lib/folders';
import { ThemeIcon } from './icons';
import { renderNote } from '../lib/markdown';
import type { TaskChange } from '../lib/taskEdit';
import { dayAfter, dayOf, realDay, type Task } from '../lib/tasks';
import { linkTarget, noteText } from '../lib/vault';
import { Button, inputClass, Sheet, Spinner } from './kit';

interface Props {
  path: string;
  /** The open task this note is, if it is one: it can be finished, put off or dropped here. */
  task?: Task;
  onChange: (path: string, change: TaskChange, words: string) => void;
  onOpen: (path: string) => void;
  onClose: () => void;
}

/** A note read on the phone: its title, its body; outside content marked; [[links]] open the note they name. */
export function NoteView({ path, task, onChange, onOpen, onClose }: Props) {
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
        <Trail path={path} />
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
            <h1 className="mb-4 font-display text-[28px] leading-tight">{titleOf(path, parsed)}</h1>
            <Properties front={parsed.front} />
            <div className="note text-[15.5px]" onClick={tap} dangerouslySetInnerHTML={{ __html: html }} />
          </>
        ) : null}
      </div>
      {task ? <TaskBar key={task.path} onChange={(change, words) => onChange(task.path, change, words)} /> : null}
    </div>
  );
}

const dayWords = (day: string) => new Date(day + 'T12:00:00').toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', weekday: 'long' });

/** What can be done with an open task, under its note: each goes to GitHub at once and can be taken back. */
function TaskBar({ onChange }: { onChange: (change: TaskChange, words: string) => void }) {
  const [later, setLater] = useState(false);
  const now = new Date();
  const [day, setDay] = useState('');
  const put = (due: string) => onChange({ due }, `Ertelendi: ${dayWords(due)}.`);
  return (
    <>
      <div className="flex gap-2 border-t border-line bg-paper px-4 pt-3 pb-[calc(env(safe-area-inset-bottom)+0.75rem)]">
        <Button tone="gold" className="flex-1 !px-2" onClick={() => onChange({ status: 'done' }, 'Bitti.')}>
          <Check size={18} /> Bitti
        </Button>
        <Button className="flex-1 !px-2" onClick={() => setLater(true)}>
          <CalendarClock size={18} /> Ertele
        </Button>
        <Button className="!px-3.5" onClick={() => onChange({ status: 'cancelled' }, 'İptal edildi.')} aria-label="Görevi iptal et">
          <X size={18} /> İptal
        </Button>
      </div>
      {later ? (
        <Sheet title="Ne zamana?" onClose={() => setLater(false)}>
          <div className="grid gap-2">
            {(
              [
                ['Yarın', 1],
                ['Bir hafta sonra', 7],
                ['Bir ay sonra', 30],
              ] as const
            ).map(([label, days]) => (
              <Button key={label} className="!justify-between" onClick={() => put(dayAfter(now, days))}>
                {label} <span className="font-normal text-muted">{dayWords(dayAfter(now, days))}</span>
              </Button>
            ))}
            <div className="mt-1 flex gap-2">
              <input type="date" aria-label="Başka bir gün" className={`${inputClass} min-w-0 flex-1`} min={dayOf(now)} value={day} onChange={(event) => setDay(event.target.value)} />
              <Button tone="gold" disabled={!realDay(day)} onClick={() => put(day)}>
                Bu güne
              </Button>
            </div>
          </div>
        </Sheet>
      ) : null}
    </>
  );
}

/** Where the note is, as the desktop's path bar shows it: its folders by their shown names, then the note. */
function Trail({ path }: { path: string }) {
  const folders = trail(path);
  const top = folders[0];
  return (
    <p className="flex min-w-0 flex-1 items-center gap-1.5 text-[13px] text-muted">
      {top ? <ThemeIcon icon={top.look.icon} tone={top.look.tone} size={15} /> : null}
      <span className="truncate">{folders.map((one) => one.look.name).join(' / ') || 'Kasa'}</span>
    </p>
  );
}

const HIDDEN = new Set(['title', 'baslik', 'başlık']);

const shown = (value: FrontValue): string =>
  value === null ? '—' : value === true ? 'evet' : value === false ? 'hayır' : Array.isArray(value) ? value.map(shown).join(', ') : String(value);

/** The frontmatter as the desktop's "Özellikler" box: a key and its value a line, tags as pills. */
function Properties({ front }: { front: Front }) {
  const rows = front.filter(([key, value]) => !HIDDEN.has(key.toLowerCase()) && value !== '' && !(Array.isArray(value) && !value.length));
  if (!rows.length) return null;
  return (
    <div className="mb-5 rounded-xl border border-line px-3.5 pt-2.5 pb-2">
      <p className="label mb-1.5 text-dim">Özellikler</p>
      <dl className="grid grid-cols-[minmax(4.5rem,auto)_1fr] gap-x-4 gap-y-1.5 text-[13.5px]">
        {rows.map(([key, value]) => (
          <div key={key} className="contents">
            <dt className="truncate text-muted">{key}</dt>
            <dd className="min-w-0 break-words">
              {/^tags?$/i.test(key) ? (
                <span className="flex flex-wrap gap-1">
                  {(Array.isArray(value) ? value : String(value).split(/[\s,]+/))
                    .map((one) => shown(one).replace(/^#/, ''))
                    .filter(Boolean)
                    .map((one) => (
                      <span key={one} className="tag">
                        #{one}
                      </span>
                    ))}
                </span>
              ) : (
                <span className="line-clamp-3">{shown(value)}</span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
