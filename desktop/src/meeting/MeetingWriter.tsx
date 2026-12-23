import { TALK_TOOL_NAME, type TalkTool } from '@shared/office';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { useTalkModels, useTalkTools, type TalkToolState } from '../office/talkPrefs';
import { Row, Segments } from '../ui/settingsParts';
import { inputClass } from '../ui/ui';
import { useMeeting, writerOf } from './meetingStore';

const STATE_WORD: Record<TalkToolState, Key> = { ready: 'office.talk.ready', off: 'office.talk.off', signedOut: 'office.talk.signedOut' };

/** Whether the chosen model can write now; with none chosen there is nothing to wait for. */
export function useWriter(): { tool: TalkTool | null; ready: boolean } {
  const tools = useTalkTools();
  const prefs = useMeeting((s) => s.prefs);
  const chosen = useMeeting((s) => s.chosen);
  const tool = writerOf(prefs, chosen, tools);
  return { tool, ready: tool === null || tools.some((one) => one.id === tool && one.state === 'ready') };
}

/** Which model makes the note, or none, and where that sends what was said. */
export function MeetingWriter() {
  const t = useT();
  const tools = useTalkTools();
  const prefs = useMeeting((s) => s.prefs);
  const choose = useMeeting((s) => s.choose);
  const { tool, ready } = useWriter();
  const models = useTalkModels(tool, ready);
  return (
    <div data-meeting-writer={tool ?? 'none'}>
      <Row label={t('meeting.writer')}>
        <Segments<TalkTool | 'none'>
          label={t('meeting.writer')}
          data="meeting-tool"
          chosen={tool ?? 'none'}
          onChoose={(id) => choose({ tool: id === 'none' ? null : id, model: null })}
          options={[
            ...tools.map(({ id, state }) => ({
              id,
              title: t(STATE_WORD[state]),
              label: (
                <>
                  <span className={`h-1.5 w-1.5 rounded-full ${state === 'ready' ? 'bg-emerald-500' : 'bg-zinc-300'}`} />
                  {TALK_TOOL_NAME[id]}
                </>
              ),
            })),
            { id: 'none' as const, label: t('meeting.writer.none') },
          ]}
        />
      </Row>
      {tool && ready && models ? (
        <Row label={t('office.settings.model')}>
          <select className={`${inputClass.replace('w-full', '')} h-8 w-56 shrink-0`} value={prefs.model ?? ''} onChange={(event) => choose({ tool, model: event.target.value || null })} data-meeting-model>
            <option value="">{t(tool === 'claude' ? 'office.settings.model.quick' : 'office.settings.model.loaded')}</option>
            {models.models.map((name) => (
              <option key={name} value={name}>
                {(models.loaded.includes(name) ? '● ' : '') + name}
              </option>
            ))}
          </select>
        </Row>
      ) : null}
      <p className={`px-3 text-[11.5px] leading-relaxed ${tool && !ready ? 'text-red-700' : 'text-zinc-500'}`} data-meeting-goes={tool ?? 'none'}>
        {tool && !ready
          ? t(tool === 'claude' ? 'office.settings.tool.signedOut' : 'office.settings.tool.off', { tool: TALK_TOOL_NAME[tool] })
          : t(tool === 'claude' ? 'meeting.goes.claude' : tool ? 'meeting.goes.local' : 'meeting.goes.none')}
      </p>
    </div>
  );
}
