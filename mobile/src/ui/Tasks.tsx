import { CalendarClock } from 'lucide-react';
import { type Task, dayOf, sortTasks } from '../lib/tasks';

/** The open tasks: late, today, coming, and those with no date. Tapping one opens its note. */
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

export function Tasks({ tasks, onOpen }: { tasks: Task[]; onOpen: (path: string) => void }) {
  const today = dayOf(new Date());
  const sorted = sortTasks(tasks);
  const groups: Array<[string, Task[]]> = [
    ['Gecikmiş', sorted.filter((task) => task.due && task.due.slice(0, 10) < today)],
    ['Bugün', sorted.filter((task) => task.due?.slice(0, 10) === today)],
    ['Yakında', sorted.filter((task) => task.due && task.due.slice(0, 10) > today)],
    ['Tarihsiz', sorted.filter((task) => !task.due)],
  ];
  if (!tasks.length) return <p className="px-6 py-10 text-center text-muted">Açık görev yok.</p>;
  return (
    <div className="space-y-5 px-4 py-3">
      {groups.map(([label, list]) =>
        list.length ? (
          <section key={label}>
            <p className={`mb-2 text-[13px] font-semibold tracking-wide uppercase ${label === 'Gecikmiş' ? 'text-bad' : 'text-muted'}`}>
              {label} · {list.length}
            </p>
            <ul className="space-y-2">
              {list.map((task) => (
                <li key={task.path}>
                  <button type="button" onClick={() => onOpen(task.path)} className="w-full rounded-xl border border-line bg-paper-2 px-3.5 py-3 text-left active:bg-panel-2">
                    <p className="font-semibold">{task.title}</p>
                    {task.next ? <p className="mt-0.5 text-[13.5px] text-muted">→ {task.next}</p> : null}
                    <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-dim">
                      {task.due ? (
                        <span className="flex items-center gap-1">
                          <CalendarClock size={13} /> {task.due.slice(0, 10)}
                        </span>
                      ) : null}
                      <span>{STATUS_WORDS[task.status] ?? task.status}</span>
                      {task.project ? <span>{task.project}</span> : null}
                      {task.priority ? <span>öncelik: {task.priority}</span> : null}
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ) : null,
      )}
    </div>
  );
}
