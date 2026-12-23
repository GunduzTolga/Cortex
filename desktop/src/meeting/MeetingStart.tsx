import { useEffect, useState } from 'react';
import { Copy, Mic } from 'lucide-react';
import { useChat } from '../chat/chatStore';
import { useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { copyText } from '../ui/copyText';
import { Button, inputClass, Modal, Switch } from '../ui/ui';
import { useMeeting } from './meetingStore';
import { MeetingWriter, useWriter } from './MeetingWriter';

/** What is asked before a meeting is heard: its name, whose sound, who writes the note, and that the others know. */
export function MeetingStart() {
  const t = useT();
  const open = useMeeting((s) => s.asking);
  const prefs = useMeeting((s) => s.prefs);
  const [name, setName] = useState('');
  const [told, setTold] = useState(false);
  const [busy, setBusy] = useState(false);
  const { tool, ready } = useWriter();
  const { ask, choose, start } = useMeeting.getState();
  // Each meeting has its own people: that they were told is not kept from the one before.
  useEffect(() => {
    if (!open) return;
    setName('');
    setTold(false);
    void useChat.getState().refreshClis();
  }, [open]);
  const begin = async () => {
    setBusy(true);
    // The writer offered is the one meant, chosen or not.
    choose({ tool });
    await start(name);
    setBusy(false);
  };
  return (
    <Modal
      open={open}
      title={t('meeting.title')}
      onClose={() => ask(false)}
      width="max-w-xl"
      dismissOnBackdrop={false}
      footer={
        <>
          <Button tone="quiet" onClick={() => ask(false)}>
            {t('auth.cancel')}
          </Button>
          <Button tone="primary" disabled={!told || !ready || busy} onClick={() => void begin()} data-meeting-begin>
            <Mic size={13} />
            {t('meeting.begin')}
          </Button>
        </>
      }
    >
      <div className="space-y-3" data-meeting-start>
        <p className="px-3 text-[12.5px] leading-relaxed text-zinc-600">{t('meeting.intro')}</p>
        <div className="px-3">
          <input className={inputClass} value={name} maxLength={120} onChange={(event) => setName(event.target.value)} placeholder={t('meeting.name')} aria-label={t('meeting.name')} data-meeting-name />
        </div>
        <Switch checked={prefs.system} onChange={(system) => choose({ system, tool })} label={t('meeting.system')} hint={t('meeting.system.hint')} data-meeting-system />
        <MeetingWriter />
        <div className="mx-3 rounded-xl border border-zinc-200 bg-paper-2 px-3.5 py-3">
          <p className="text-[12.5px] font-semibold text-darkDelegation">{t('meeting.tell')}</p>
          <div className="mt-1.5 flex items-start gap-2">
            <p className="min-w-0 flex-1 text-[12.5px] leading-relaxed text-zinc-600">“{t('meeting.tell.words')}”</p>
            <Button
              tone="ghost"
              className="h-8 shrink-0"
              onClick={() => {
                copyText(t('meeting.tell.words'));
                useApp.getState().toast({ tone: 'success', title: t('meeting.tell.copied') });
              }}
              data-meeting-copy
            >
              <Copy size={12} />
              {t('meeting.tell.copy')}
            </Button>
          </div>
          <label className="mt-2.5 flex cursor-pointer items-center gap-2 text-[12.5px] font-semibold text-darkDelegation">
            <input type="checkbox" className="h-4 w-4 accent-[var(--color-gold)]" checked={told} onChange={(event) => setTold(event.target.checked)} data-meeting-told />
            {t('meeting.told')}
          </label>
        </div>
        <p className="px-3 text-[11.5px] leading-relaxed text-zinc-500">{t('meeting.tips')}</p>
      </div>
    </Modal>
  );
}
