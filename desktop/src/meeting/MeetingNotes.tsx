import { useEffect, useRef, useState } from 'react';
import { useT } from '../i18n/useT';

/** The person's own notes while the meeting goes on, under its bar: kept a moment after they stop typing, and as the field goes. */
export function MeetingNotes({ kept }: { kept: string }) {
  const t = useT();
  const [text, setText] = useState(kept);
  const latest = useRef(text);
  latest.current = text;
  const keep = () => void window.cortex.meeting.jot(latest.current).catch(() => undefined);
  useEffect(() => {
    if (text === kept) return;
    const timer = setTimeout(keep, 600);
    return () => clearTimeout(timer);
  }, [text, kept]);
  useEffect(() => keep, []);
  return (
    <div className="shrink-0 border-b border-zinc-100 bg-paper-2 px-4 py-2">
      <textarea
        className="block h-24 w-full resize-y bg-transparent text-[13px] leading-relaxed text-darkDelegation outline-none placeholder:text-zinc-400"
        value={text}
        maxLength={8000}
        autoFocus
        onChange={(event) => setText(event.target.value)}
        placeholder={t('meeting.notes.placeholder')}
        aria-label={t('meeting.notes')}
        data-meeting-notes
      />
    </div>
  );
}
