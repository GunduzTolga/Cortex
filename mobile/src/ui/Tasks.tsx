import { CalendarClock, ChevronRight, Circle, CircleAlert, CircleDashed, CircleDot, CirclePause } from 'lucide-react';
import { type Task, dayOf, sortTasks } from '../lib/tasks';
import { ThemeIcon } from './icons';

/** The engine's usual statuses in the person's words; any other is shown as written. */
const STATUS_WORDS: Record<string, string> = {
  open: 'açık',
  todo: 'yapılacak',
  active: 'sürüyor',
  in_progress: 'sürüyor',
  doing: 'sürüyor',
  waiting: 'bekliyor',
  bekliyor: 'bekliyor',
  blocked: 'takılı',
  someday: 'bir gün',
};

function StatusIcon({ status, late }: { status: string; late: boolean }) {
  if (late) return <CircleAlert size={19} className="shrink-0 text-bad" />;
  if (['active', 'in_progress', 'doing'].includes(status)) return <CircleDot size={19} className="shrink-0 text-warn" />;
  if (['waiting', 'bekliyor', 'blocked'].includes(status)) return <CirclePause size={19} className="shrink-0 text-muted" />;
  if (status === 'someday') return <CircleDashed size={19} className="shrink-0 text-dim" />;
  return <Circle size={19} className="shrink-0 text-dim" />;
}

const shortDay = (day: string) => new Date(day.slice(0, 10) + 'T12:00:00').toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', weekday: 'short' });

/** The open tasks: late, today, coming, and those with no date. Tapping one opens its note. */
export function Tasks({ tasks, onOpen }: { tasks: Task[]; onOpen: (path: string) => void }) {
  const today = dayOf(new Date());
  const sorted = sortTasks(tasks);
  const groups: Array<[string, Task[]]> = [
    ['Gecikmiş', sorted.filter((task) => task.due && task.due.slice(0, 10) < today)],
    ['Bugün', sorted.filter((task) => task.due?.slice(0, 10) === today)],
    ['Yakında', sorted.filter((task) => task.due && task.due.slice(0, 10) > today)],
    ['Tarihsiz', sorted.filter((task) => !task.due)],
  ];
  if (!tasks.length)
    return (
      <div className="flex flex-col items-center gap-2 px-8 py-16 text-center">
        <ThemeIcon icon="gorevler" tone="tugla" size={34} />
        <p className="mt-2 font-display text-[22px]">Açık görev yok</p>
        <p className="text-[14px] text-muted">Kasadaki görev klasöründe açık bir görev olunca burada görünür; tarihi olanlar o sabah hatırlatılır.</p>
      </div>
    );
  return (
    <div className="space-y-6 px-4 pt-3 pb-6">
      {groups.map(([label, list]) =>
        list.length ? (
          <section key={label}>
            <p className={`label mb-2 ${label === 'Gecikmiş' ? 'text-bad' : 'text-muted'}`}>
              {label} · {list.length}
            </p>
            <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper-2">
              {list.map((task) => {
                const late = Boolean(task.due && task.due.slice(0, 10) < today);
                return (
                  <li key={task.path}>
                    <button type="button" onClick={() => onOpen(task.path)} className="flex w-full items-start gap-3 px-3.5 py-3 text-left active:bg-panel-2">
                      <span className="mt-0.5">
                        <StatusIcon status={task.status} late={late} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold">{task.title}</span>
                        {task.next ? <span className="mt-0.5 block text-[13.5px] text-muted">→ {task.next}</span> : null}
                        <span className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[12px]">
                          {task.due ? (
                            <span className={`flex items-center gap-1 rounded-full px-2 py-0.5 ${late ? 'bg-bad/12 text-bad' : task.due.slice(0, 10) === today ? 'bg-gold/30 text-ink' : 'bg-panel-2 text-muted'}`}>
                              <CalendarClock size={12} /> {shortDay(task.due)}
                            </span>
                          ) : null}
                          <span className="rounded-full bg-panel-2 px-2 py-0.5 text-muted">{STATUS_WORDS[task.status] ?? task.status}</span>
                          {task.project ? (
                            <span className="flex items-center gap-1 rounded-full bg-menekse/12 px-2 py-0.5 text-menekse">
                              <ThemeIcon icon="projeler" tone="menekse" size={12} /> {task.project}
                            </span>
                          ) : null}
                          {task.priority ? <span className="rounded-full bg-panel-2 px-2 py-0.5 text-muted">öncelik: {task.priority}</span> : null}
                        </span>
                      </span>
                      <ChevronRight size={16} className="mt-1 shrink-0 text-dim" />
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null,
      )}
    </div>
  );
}
