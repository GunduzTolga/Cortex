import { type ReactNode, useEffect, useState } from 'react';
import { FileText, Pause, PenLine, Play, Square } from 'lucide-react';
import { clockOf, type MeetingSide } from '@shared/meeting';
import { useT } from '../i18n/useT';
import { useConfirm } from '../notes/NotesMenus';
import { Button, Spinner } from '../ui/ui';
import { useMeeting } from './meetingStore';
import { MeetingNotes } from './MeetingNotes';
import { useWriter } from './MeetingWriter';

/**
 * The meeting under the top bar, in every view: what is being heard and since when, what is being made of it, a note
 * waiting to be looked at, or a meeting Cortex closed in the middle of. Nothing where there is none.
 */

function useClock(seconds: number, from: number | null): string {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!from) return;
    const timer = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(timer);
  }, [from]);
  return clockOf(seconds + (from ? (Date.now() - from) / 1000 : 0));
}

/** How loud a side is, as five bars on a scale of decibels. */
function Level({ side, label }: { side: MeetingSide; label: string }) {
  const peak = useMeeting((s) => s.levels[side]);
  const bars = peak > 0 ? Math.max(0, Math.min(5, Math.ceil(((20 * Math.log10(peak) + 50) / 50) * 5))) : 0;
  return (
    <span className="flex shrink-0 items-center gap-1 text-[11px] text-zinc-500" data-meeting-level={side}>
      {label}
      <span className="flex h-3 items-end gap-[2px]" aria-hidden>
        {[1, 2, 3, 4, 5].map((one) => (
          <span key={one} className={`w-[3px] rounded-sm transition-colors ${one <= bars ? 'bg-emerald-500' : 'bg-zinc-200'}`} style={{ height: `${25 + one * 15}%` }} />
        ))}
      </span>
    </span>
  );
}

export function MeetingBar() {
  const t = useT();
  const askFirst = useConfirm();
  const status = useMeeting((s) => s.status);
  const { listen, run, review } = useMeeting.getState();
  const { tool, model } = useWriter();
  const [writing, setWriting] = useState(false);
  useEffect(() => listen(), [listen]);
  const clock = useClock(status?.seconds ?? 0, status?.countingFrom ?? null);
  if (!status) return null;
  const { phase, trouble } = status;
  const api = window.cortex.meeting;

  const row = (what: string, children: ReactNode, tone = 'bg-gold/15') => (
    <div className={`flex min-h-10 shrink-0 items-center gap-3 border-b border-zinc-100 px-4 py-1 text-[12.5px] text-darkDelegation ${tone}`} data-meeting-bar={what}>
      {children}
    </div>
  );
  const name = status.name || t('meeting.unnamed');

  if (phase === 'off') {
    const left = status.unfinished[0];
    if (trouble) {
      return row(
        'trouble',
        <>
          <span className="min-w-0 flex-1 text-red-700" role="alert">
            {trouble}
          </span>
          <Button tone="ghost" className="h-7" onClick={() => void run(() => api.discard())} data-meeting-close>
            {t('common.close')}
          </Button>
        </>,
      );
    }
    if (!left) return null;
    const [day, hour] = left.startedAt.split('T');
    return row(
      'unfinished',
      <>
        <FileText size={14} className="shrink-0 text-zinc-500" />
        <span className="min-w-0 flex-1 truncate">{t('meeting.unfinished', { name: left.name || t('meeting.unnamed'), when: `${day} ${hour.slice(0, 5)}` })}</span>
        <Button tone="ghost" className="h-7" onClick={() => void run(() => api.takeUp(left.id, tool, model))} data-meeting-take-up>
          {t('meeting.unfinished.make')}
        </Button>
        <Button
          tone="quiet"
          className="h-7"
          onClick={async () => {
            if (await askFirst({ title: t('meeting.discard.title'), detail: t('meeting.discard.detail'), action: t('meeting.discard') })) void run(() => api.drop(left.id));
          }}
          data-meeting-drop
        >
          {t('meeting.discard')}
        </Button>
      </>,
    );
  }

  if (phase === 'recording' || phase === 'paused' || phase === 'starting') {
    const silent = status.silent.me ?? status.silent.other;
    const said = status.last ? `${t(status.last.side === 'me' ? 'meeting.me' : 'meeting.other')}: ${status.last.text}` : null;
    const note = status.loading ? (status.loading.total ? t('meeting.fetching', { mb: status.loading.mb, total: status.loading.total }) : t('meeting.loading')) : (said ?? t('meeting.waiting'));
    const bar = row(
      phase,
      <>
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${phase === 'recording' ? 'animate-pulse bg-red-500' : 'bg-zinc-300'}`} aria-hidden />
        <span className="max-w-[16rem] shrink-0 truncate font-semibold">{name}</span>
        <span className="shrink-0 tabular-nums" data-meeting-clock>
          {clock}
        </span>
        {phase === 'recording' ? (
          <>
            <Level side="me" label={t('meeting.me')} />
            {status.system ? <Level side="other" label={t('meeting.other')} /> : null}
          </>
        ) : null}
        <span className={`min-w-0 flex-1 truncate ${trouble || silent ? 'text-red-700' : 'text-zinc-500'}`} title={trouble ?? silent ?? said ?? undefined} data-meeting-said={silent ? 'silent' : trouble ? 'trouble' : 'line'}>
          {phase === 'paused' ? t('meeting.paused') : phase === 'starting' ? t('meeting.starting') : (trouble ?? silent ?? note)}
        </span>
        {status.behind >= 60 ? <span className="shrink-0 text-[11px] text-zinc-500" data-meeting-behind>{t('meeting.behind', { count: Math.round(status.behind / 60) })}</span> : null}
        <Button tone="ghost" className="h-7" aria-expanded={writing} onClick={() => setWriting(!writing)} title={t('meeting.notes.hint')} data-meeting-notes-toggle>
          <PenLine size={12} />
          {t('meeting.notes.write')}
        </Button>
        {phase !== 'starting' ? (
          <Button tone="ghost" className="h-7" onClick={() => void run(() => (phase === 'paused' ? api.resume() : api.pause()))} data-meeting-pause={phase === 'paused' ? 'resume' : 'pause'}>
            {phase === 'paused' ? <Play size={12} /> : <Pause size={12} />}
            {t(phase === 'paused' ? 'meeting.resume' : 'meeting.pause')}
          </Button>
        ) : null}
        <Button tone="primary" className="h-7" onClick={() => void run(() => api.finish())} data-meeting-finish>
          <Square size={11} />
          {t('meeting.finish')}
        </Button>
      </>,
    );
    return (
      <>
        {bar}
        {writing ? <MeetingNotes kept={status.notes} /> : null}
      </>
    );
  }

  if (phase === 'review') {
    return row(
      'review',
      <>
        <FileText size={14} className="shrink-0" />
        <span className="min-w-0 flex-1 truncate font-semibold">{t(status.draft ? 'meeting.ready' : 'meeting.over', { name })}</span>
        <Button tone="primary" className="h-7" onClick={() => review(true)} data-meeting-look>
          {t('meeting.look')}
        </Button>
      </>,
    );
  }

  return row(
    phase,
    <>
      <Spinner size={13} />
      <span className="max-w-[16rem] shrink-0 truncate font-semibold">{name}</span>
      <span className="min-w-0 flex-1 truncate text-zinc-500">
        {phase === 'finishing'
          ? status.behind >= 60
            ? t('meeting.finishing.behind', { count: Math.round(status.behind / 60) })
            : t('meeting.finishing')
          : status.part
            ? t('meeting.noting.part', { done: status.part.done, of: status.part.of })
            : t('meeting.noting')}
      </span>
    </>,
  );
}
