import { type ReactNode, useEffect, useState } from 'react';
import { RotateCw, Trash2 } from 'lucide-react';
import type { MeetingItem } from '@shared/meeting';
import { useT } from '../i18n/useT';
import { useConfirm } from '../notes/NotesMenus';
import { Button, inputClass, Modal, Spinner, Switch } from '../ui/ui';
import { useMeeting } from './meetingStore';
import { MeetingWriter, useWriter } from './MeetingWriter';

/**
 * What would be written of a meeting, before it is: the summary, what was decided, who does what, what is left open,
 * each with its minute. Only the tasks ticked become tasks. Closed, it waits in the bar; nothing is in the vault until
 * it is saved, and thrown away, nothing of it is left.
 */

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-1 text-[10px] font-black uppercase tracking-widest text-zinc-400">{title}</h3>
      {children}
    </section>
  );
}

const At = ({ at }: { at: string }) => (at ? <span className="ml-1.5 text-[11px] tabular-nums text-zinc-400">{at}</span> : null);

function Items({ items, data }: { items: MeetingItem[]; data: string }) {
  return (
    <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-darkDelegation" data-meeting-items={data}>
      {items.map((one, index) => (
        <li key={index}>
          {one.text}
          <At at={one.at} />
        </li>
      ))}
    </ul>
  );
}

export function MeetingReview() {
  const t = useT();
  const askFirst = useConfirm();
  const status = useMeeting((s) => s.status);
  const open = useMeeting((s) => s.reviewing) && status?.phase === 'review';
  const transcript = useMeeting((s) => s.prefs.transcript);
  const { review, choose, save, run } = useMeeting.getState();
  const [name, setName] = useState('');
  const [picked, setPicked] = useState<number[]>([]);
  const [isPrivate, setPrivate] = useState(false);
  const [saving, setSaving] = useState(false);
  const { tool, model } = useWriter();
  const draft = status?.draft ?? null;
  useEffect(() => {
    setName(status?.name ?? '');
    setPicked([]);
    // The note made anew is another note.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft, open]);
  if (!status || !open) return null;
  // Nobody was heard; what the person wrote themselves is kept all the same.
  const empty = status.lines === 0 && !status.notes;

  const discard = async () => {
    if (empty || (await askFirst({ title: t('meeting.discard.title'), detail: t('meeting.discard.detail'), action: t('meeting.discard') }))) void run(() => window.cortex.meeting.discard());
  };
  return (
    <Modal
      open
      title={t('meeting.review')}
      onClose={() => review(false)}
      dismissOnBackdrop={false}
      footer={
        <>
          <Button tone="danger" className="mr-auto" onClick={() => void discard()} data-meeting-discard>
            <Trash2 size={13} />
            {t('meeting.discard')}
          </Button>
          {empty ? null : (
            <Button
              tone="primary"
              disabled={saving || (!draft && !transcript && !status.notes)}
              onClick={async () => {
                setSaving(true);
                await save({ name, tasks: picked, transcript, isPrivate });
                setSaving(false);
              }}
              data-meeting-save
            >
              {saving ? <Spinner size={12} /> : null}
              {t(draft ? 'meeting.save' : 'meeting.save.words')}
            </Button>
          )}
        </>
      }
    >
      <div className="space-y-4" data-meeting-review={draft ? 'note' : empty ? 'empty' : 'words'}>
        {status.trouble ? (
          <p className="text-[12.5px] leading-relaxed text-red-700" role="alert" data-meeting-trouble>
            {status.trouble}
          </p>
        ) : null}
        {empty ? null : <input className={inputClass} value={name} maxLength={120} onChange={(event) => setName(event.target.value)} placeholder={t('meeting.name')} aria-label={t('meeting.name')} data-meeting-review-name />}
        {draft ? (
          <>
            <Part title={t('meeting.summary')}>
              <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-darkDelegation" data-meeting-summary>
                {draft.summary}
              </p>
            </Part>
            {draft.decisions.length ? (
              <Part title={t('meeting.decisions')}>
                <Items items={draft.decisions} data="decisions" />
              </Part>
            ) : null}
            {draft.tasks.length ? (
              <Part title={t('meeting.tasks')}>
                <p className="mb-1.5 text-[11.5px] text-zinc-500">{t('meeting.tasks.hint')}</p>
                {draft.tasks.map((one, index) => (
                  <label key={index} className="flex cursor-pointer items-start gap-2.5 rounded-lg px-1.5 py-1 text-[13px] leading-relaxed text-darkDelegation hover:bg-zinc-50">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 shrink-0 accent-[var(--color-gold)]"
                      checked={picked.includes(index)}
                      onChange={(event) => setPicked((was) => (event.target.checked ? [...was, index] : was.filter((other) => other !== index)))}
                      data-meeting-task={index}
                    />
                    <span className="min-w-0 flex-1">
                      {one.who ? <b>{one.who}: </b> : null}
                      {one.text}
                      {one.due ? <span className="ml-1.5 text-[11.5px] font-semibold text-zinc-500">{one.due}</span> : null}
                      <At at={one.at} />
                    </span>
                  </label>
                ))}
              </Part>
            ) : null}
            {draft.open.length ? (
              <Part title={t('meeting.open')}>
                <Items items={draft.open} data="open" />
              </Part>
            ) : null}
            <p className="text-[11.5px] leading-relaxed text-zinc-500">{t('meeting.review.hint')}</p>
          </>
        ) : empty ? null : (
          <div className="-mx-3 space-y-2" data-meeting-again-part>
            {status.lines ? <p className="px-3 text-[13px] leading-relaxed text-zinc-600">{t('meeting.words', { count: status.lines })}</p> : null}
            {status.lines ? <MeetingWriter /> : null}
            {status.lines && tool ? (
              <div className="px-3">
                <Button tone="ghost" onClick={() => void run(() => window.cortex.meeting.note(tool, model))} data-meeting-again>
                  <RotateCw size={12} />
                  {t('meeting.again')}
                </Button>
              </div>
            ) : null}
          </div>
        )}
        {status.notes ? (
          <Part title={t('meeting.notes')}>
            <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-zinc-600" data-meeting-own-notes>
              {status.notes}
            </p>
          </Part>
        ) : null}
        {empty ? null : (
          <div className="-mx-3 border-t border-zinc-100 pt-2">
            <Switch checked={transcript} onChange={(on) => choose({ transcript: on })} label={t('meeting.transcript')} hint={t('meeting.transcript.hint')} data-meeting-transcript />
            <Switch checked={isPrivate} onChange={setPrivate} label={t('meeting.private')} hint={t('meeting.private.hint')} data-meeting-private />
          </div>
        )}
      </div>
    </Modal>
  );
}
