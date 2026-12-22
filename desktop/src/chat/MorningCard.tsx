import { CalendarCheck2, FileText, Inbox, ListTodo } from 'lucide-react';
import type { DailySorted, DailyStatus, DailyTask } from '@shared/dailyWork';
import { useT } from '../i18n/useT';
import { useDailyStatus } from '../store/daily';
import { useChat } from './chatStore';
import { openNote } from './noteLinks';

/**
 * The day on Pyn's first screen, under the field (electron/services/dailyWork.ts): what is late, due today and soon;
 * what Pyn sorted from the inbox, each a click from its note; last week's note; what is left for the person. Nothing
 * to say, nothing drawn.
 */

const TASKS = 5;
const SORTED = 4;

/** Whether the card has anything to say; the settings' switches say what may be in it. */
export function morningHas(status: DailyStatus | null): boolean {
  if (!status) return false;
  const { brief, sorted, prefs } = status;
  const left = brief ? brief.byHand + brief.stuck + brief.rules : 0;
  const day = prefs.brief && brief && (brief.lateCount || brief.todayCount || brief.soonCount || brief.weekNote);
  return Boolean(day || (prefs.inbox && (left || sorted.length)));
}

const row = 'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-zinc-50';

function TaskRow({ task }: { task: DailyTask }) {
  const t = useT();
  const when = task.days < 0 ? t('daily.late', { count: -task.days }) : task.days === 0 ? t('daily.today') : task.days === 1 ? t('daily.tomorrow') : t('daily.inDays', { count: task.days });
  return (
    <button type="button" className={row} onClick={() => openNote(task.path, true)} data-daily-task={task.path}>
      <ListTodo size={14} className={`shrink-0 ${task.days < 0 ? 'text-red-600' : 'text-zinc-400'}`} />
      <span className="min-w-0 flex-1 truncate text-[13px] text-zinc-700">{task.title}</span>
      <span className={`shrink-0 text-[11.5px] tabular-nums ${task.days < 0 ? 'font-semibold text-red-700' : task.days === 0 ? 'font-semibold text-darkDelegation' : 'text-zinc-500'}`}>{when}</span>
    </button>
  );
}

function SortedRow({ one }: { one: DailySorted }) {
  const t = useT();
  const target = one.note ?? one.task;
  const body = (
    <>
      <FileText size={14} className="mt-0.5 shrink-0 self-start text-zinc-400" />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[13px] text-zinc-700">{one.title}</span>
        <span className="block truncate text-[11.5px] text-zinc-500">{one.summary}</span>
      </span>
    </>
  );
  // One card may give both: each has its own way in, and a card with nothing to keep has none.
  return target ? (
    <div className="flex items-center gap-1" data-daily-sorted={target}>
      <button type="button" className={`${row} min-w-0 flex-1`} onClick={() => openNote(target, true)}>
        {body}
      </button>
      {(['note', 'task'] as const).map((kind) =>
        one[kind] ? (
          <button key={kind} type="button" onClick={() => openNote(one[kind] as string, true)} className="shrink-0 rounded bg-zinc-100 px-1.5 py-0.5 text-[10.5px] font-semibold text-zinc-600 hover:bg-zinc-200" data-daily-open={kind}>
            {t(kind === 'note' ? 'daily.sorted.note' : 'daily.sorted.task')}
          </button>
        ) : null,
      )}
    </div>
  ) : (
    <div className="flex items-center gap-2 px-2 py-1.5" data-daily-sorted="">
      {body}
      <span className="shrink-0 text-[11px] text-zinc-400">{t('daily.sorted.none')}</span>
    </div>
  );
}

export function MorningCard() {
  const t = useT();
  const status = useDailyStatus();
  if (!status || !morningHas(status)) return null;
  const { brief, sorted, prefs } = status;
  const day = prefs.brief ? brief : null;
  const tasks = day ? [...day.late, ...day.today, ...day.soon] : [];
  const more = day ? day.lateCount + day.todayCount + day.soonCount - Math.min(tasks.length, TASKS) : 0;
  const left = brief && prefs.inbox ? brief.byHand + brief.stuck + brief.rules : 0;
  return (
    <section className="mt-6 rounded-xl border border-zinc-200 bg-paper-2 p-2 shadow-[0_1px_2px_rgba(27,23,18,0.06)]" aria-label={t('daily.card')} data-morning-card>
      {tasks.length ? (
        <div data-morning-tasks>
          <h2 className="px-2 pb-1 pt-1 text-[12px] font-semibold text-darkDelegation">{t('daily.card')}</h2>
          {tasks.slice(0, TASKS).map((task) => (
            <TaskRow key={task.path} task={task} />
          ))}
          {more > 0 ? <p className="px-2 pb-1 pl-8 text-[11.5px] text-zinc-500">{t('daily.more', { count: more })}</p> : null}
        </div>
      ) : null}
      {prefs.inbox && sorted.length ? (
        <div className={tasks.length ? 'mt-1 border-t border-zinc-100 pt-1' : ''} data-morning-sorted>
          <h2 className="px-2 pb-1 pt-1 text-[12px] font-semibold text-darkDelegation">{t('daily.sorted')}</h2>
          {sorted.slice(0, SORTED).map((one) => (
            <SortedRow key={`${one.at}-${one.note ?? one.task ?? one.title}`} one={one} />
          ))}
        </div>
      ) : null}
      {day?.weekNote ? (
        <button type="button" className={`${row} mt-1`} onClick={() => openNote(day.weekNote as string, true)} data-morning-week>
          <CalendarCheck2 size={14} className="shrink-0 text-zinc-400" />
          <span className="min-w-0 flex-1 truncate text-[13px] text-zinc-700">{t('daily.weekNote')}</span>
        </button>
      ) : null}
      {left ? (
        <div className="mt-1 flex items-center gap-2 px-2 py-1.5" data-morning-left>
          <Inbox size={14} className="shrink-0 text-zinc-400" />
          <span className="min-w-0 flex-1 truncate text-[12px] text-zinc-500">{t('daily.left', { count: left })}</span>
          <button
            type="button"
            className="shrink-0 rounded-full border border-zinc-200 px-2.5 py-0.5 text-[11.5px] text-zinc-600 hover:border-zinc-400"
            onClick={() => {
              useChat.getState().setDraft('new', t('daily.left.draft'));
              document.querySelector<HTMLTextAreaElement>('[data-chat-input]')?.focus();
            }}
          >
            {t('daily.left.ask')}
          </button>
        </div>
      ) : null}
    </section>
  );
}
