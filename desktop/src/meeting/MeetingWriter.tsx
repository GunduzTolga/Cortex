import { MEETING_GOES_TO, MEETING_TOOL_NAME, type MeetingTool } from '@shared/meeting';
import { useChat } from '../chat/chatStore';
import { useT } from '../i18n/useT';
import { Row, Segments } from '../ui/settingsParts';
import { inputClass } from '../ui/ui';
import { useMeeting, writerOf } from './meetingStore';
import { useReadyTools, useToolModels } from './meetingTools';

/** Who writes the note now: the one tool that is ready, or of several the one picked; null, the words alone. */
export function useWriter(): { tool: MeetingTool | null; model: string | null; tools: MeetingTool[] } {
  const tools = useReadyTools();
  const prefs = useMeeting((s) => s.prefs);
  const wordsOnly = useMeeting((s) => s.wordsOnly);
  const tool = writerOf(prefs, wordsOnly, tools);
  // A model named for another tool is not this one's.
  return { tool, model: tool === prefs.tool ? prefs.model : null, tools };
}

/**
 * Who writes the note, and where that sends what was said. With one tool added there is nothing to ask: it writes, and
 * is named. Only of several is one picked. With none the words are written, and a note can be made once one is added.
 */
export function MeetingWriter() {
  const t = useT();
  const { tool, model, tools } = useWriter();
  const { choose, onlyWords } = useMeeting.getState();
  const wordsOnly = useMeeting((s) => s.wordsOnly);
  const models = useToolModels(tool);
  const quiet = 'font-semibold text-darkDelegation underline underline-offset-2 hover:no-underline';
  return (
    <div data-meeting-writer={tool ?? 'none'}>
      {tools.length > 1 ? (
        <div className="px-3 py-1.5">
          <p className="mb-1.5 text-[13px] font-semibold text-darkDelegation">{t('meeting.writer')}</p>
          <div className="overflow-x-auto">
            <Segments<MeetingTool | 'none'>
              label={t('meeting.writer')}
              data="meeting-tool"
              chosen={tool ?? 'none'}
              onChoose={(id) => (id === 'none' ? onlyWords(true) : choose({ tool: id, model: null }))}
              options={[...tools.map((id) => ({ id, label: MEETING_TOOL_NAME[id] })), { id: 'none' as const, label: t('meeting.writer.none') }]}
            />
          </div>
        </div>
      ) : (
        <p className="px-3 py-1.5 text-[13px] text-darkDelegation" data-meeting-writer-one>
          <b className="font-semibold">{tool ? t('meeting.writer.one', { tool: MEETING_TOOL_NAME[tool] }) : tools.length ? t('meeting.writer.words') : t('meeting.writer.missing')}</b>{' '}
          <button type="button" className={`text-[12px] ${quiet}`} onClick={() => (tools.length ? onlyWords(!wordsOnly) : useChat.getState().openAuth())} data-meeting-only-words={tools.length ? wordsOnly : 'add'}>
            {t(!tools.length ? 'meeting.writer.add' : wordsOnly ? 'meeting.writer.make' : 'meeting.writer.onlyWords')}
          </button>
        </p>
      )}
      {tool && models && models.models.length > 1 ? (
        <Row label={t('office.settings.model')}>
          <select className={`${inputClass.replace('w-full', '')} h-8 w-56 shrink-0`} value={model ?? ''} onChange={(event) => choose({ tool, model: event.target.value || null })} data-meeting-model>
            <option value="">{t(models.loaded.length ? 'office.settings.model.loaded' : 'meeting.model.usual')}</option>
            {models.models.map((name) => (
              <option key={name} value={name}>
                {(models.loaded.includes(name) ? '● ' : '') + name}
              </option>
            ))}
          </select>
        </Row>
      ) : null}
      <p className="px-3 text-[11.5px] leading-relaxed text-zinc-500" data-meeting-goes={tool ?? 'none'}>
        {!tool ? t(tools.length ? 'meeting.goes.none' : 'meeting.goes.missing') : MEETING_GOES_TO[tool] ? t('meeting.goes.out', { who: MEETING_GOES_TO[tool] }) : t('meeting.goes.local')}
      </p>
    </div>
  );
}
