import { useEffect } from 'react';
import { Play } from 'lucide-react';
import { TALK_TOOL_NAME, type TalkTool } from '@shared/office';
import { useChat } from '../chat/chatStore';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { useTalkModels, useTalkTools, type TalkToolState } from '../office/talkPrefs';
import { useDaily, useDailyStatus } from '../store/daily';
import { Row, Section, Segments } from './settingsParts';
import { Button, Spinner, Switch, inputClass } from './ui';

/**
 * What this computer does in a server's place (Settings › Günlük işler): the inbox, the week, the morning. Each its own
 * switch, all off at first. The first two are read by a model the person picks; it is asked for only once one of them
 * is on, and the morning summary never asks for one.
 */

const STATE_WORD: Record<TalkToolState, Key> = { ready: 'office.talk.ready', off: 'office.talk.off', signedOut: 'office.talk.signedOut' };

function Note({ children, tone = 'muted', data }: { children: React.ReactNode; tone?: 'muted' | 'error'; data?: string }) {
  return (
    <p className={`px-3 text-[11.5px] leading-relaxed ${tone === 'error' ? 'text-red-700' : 'text-zinc-500'}`} data-daily-note={data}>
      {children}
    </p>
  );
}

const clock = (ms: number) => {
  const when = new Date(ms);
  return `${String(when.getHours()).padStart(2, '0')}:${String(when.getMinutes()).padStart(2, '0')}`;
};

export function DailyWorkSection({ open }: { open: boolean }) {
  const t = useT();
  const status = useDailyStatus();
  const change = useDaily((state) => state.change);
  useEffect(() => {
    if (open) void useChat.getState().refreshClis();
  }, [open]);
  const tools = useTalkTools();
  const prefs = status?.prefs;
  const reads = Boolean(prefs && (prefs.inbox || prefs.week));
  const ready = tools.some((one) => one.id === prefs?.tool && one.state === 'ready');
  const models = useTalkModels(reads && prefs ? prefs.tool : null, ready);
  if (!status || !prefs) return null;
  const names = models ? [...models.models, ...(prefs.model && !models.models.includes(prefs.model) ? [prefs.model] : [])] : [];
  const any = reads || prefs.brief;
  return (
    <Section title={t('daily.title')} data="daily">
      <p className="mb-1.5 px-3 text-[11.5px] leading-relaxed text-zinc-500">{t('daily.hint')}</p>
      <Switch checked={prefs.brief} onChange={(brief) => void change({ brief })} label={t('daily.brief')} hint={t('daily.brief.hint')} data-daily-brief />
      <Switch checked={prefs.inbox} onChange={(inbox) => void change({ inbox })} label={t('daily.inbox')} hint={t('daily.inbox.hint')} data-daily-inbox />
      {prefs.inbox ? <Switch checked={prefs.privateCards} onChange={(privateCards) => void change({ privateCards })} label={t('daily.private')} hint={!prefs.privateCards && status.brief?.privateCards ? `${t('daily.private.hint')} ${t('daily.private.waiting', { count: status.brief.privateCards })}` : t('daily.private.hint')} data-daily-private /> : null}
      <Switch checked={prefs.week} onChange={(week) => void change({ week })} label={t('daily.week')} hint={t('daily.week.hint')} data-daily-week />
      {reads ? (
        <div data-daily-reader>
          <Row label={t('daily.tool')}>
            <Segments<TalkTool>
              label={t('daily.tool')}
              data="daily-tool"
              chosen={prefs.tool}
              onChoose={(tool) => void change({ tool })}
              options={tools.map(({ id, state }) => ({
                id,
                title: t(STATE_WORD[state]),
                label: (
                  <>
                    <span className={`h-1.5 w-1.5 rounded-full ${state === 'ready' ? 'bg-emerald-500' : 'bg-zinc-300'}`} />
                    {TALK_TOOL_NAME[id]}
                  </>
                ),
              }))}
            />
          </Row>
          {!prefs.tool ? <Note data="pick">{t('daily.tool.pick')}</Note> : null}
          {prefs.tool && !ready ? (
            <Note data="not-ready">{t(prefs.tool === 'claude' ? 'office.settings.tool.signedOut' : 'office.settings.tool.off', { tool: TALK_TOOL_NAME[prefs.tool] })}</Note>
          ) : null}
          {prefs.tool && ready ? (
            <Row label={t('office.settings.model')}>
              {!models ? (
                <span className="text-[12px] text-zinc-500">{t('office.settings.model.loading')}</span>
              ) : (
                <select className={`${inputClass.replace('w-full', '')} h-8 w-56 shrink-0`} value={prefs.model ?? ''} onChange={(event) => void change({ model: event.target.value || null })} data-daily-model>
                  <option value="">{t(prefs.tool === 'claude' ? 'office.settings.model.quick' : 'office.settings.model.loaded')}</option>
                  {names.map((name) => (
                    <option key={name} value={name}>
                      {(models.loaded.includes(name) ? '● ' : '') + name}
                    </option>
                  ))}
                </select>
              )}
            </Row>
          ) : null}
          {prefs.tool ? <Note data="tool">{t('daily.tool.note')}</Note> : null}
        </div>
      ) : null}
      {any ? (
        <div className="mt-2 space-y-1.5" data-daily-state={status.running ? 'running' : status.trouble ? 'trouble' : 'idle'}>
          {status.trouble ? (
            <Note tone="error" data="trouble">
              {status.trouble}
            </Note>
          ) : null}
          <div className="flex items-center gap-3 px-3">
            <Button tone="ghost" disabled={status.running || (reads && !prefs.tool)} onClick={() => void useDaily.getState().now()} data-daily-now>
              {status.running ? <Spinner size={12} /> : <Play size={13} />}
              {t(status.running ? 'daily.running' : 'daily.now')}
            </Button>
            {status.lastRunAt && !status.running ? (
              <span className="text-[11.5px] text-zinc-500" data-daily-last>
                {status.sorted.length ? t('daily.last.sorted', { time: clock(status.lastRunAt), count: status.sorted.length }) : t('daily.last', { time: clock(status.lastRunAt) })}
              </span>
            ) : null}
          </div>
        </div>
      ) : null}
    </Section>
  );
}
