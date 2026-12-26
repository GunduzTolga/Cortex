import { useEffect, useRef, useState } from 'react';
import { Check, GraduationCap, Mic, PencilLine, RotateCcw, Square, X } from 'lucide-react';
import { messageOf } from '@shared/ipcError';
import { type RehearsalAsk, type RehearsalState, RESTING, rehearsed } from '@shared/rehearsal';
import type { VoiceStatus } from '@shared/setup';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { refusal } from '../store/app';
import { useSetup } from '../store/setup';
import { Bar } from './SetupSections';
import { Button, Modal, Spinner } from './ui';

/**
 * "Sesi dene" (shared/rehearsal.ts): that the microphone is heard, how surely "Hey Pyn" is recognised, what a sentence
 * is written as, and the phrase learnt from the person's own voice. Everything it says comes from the voice helper; the
 * microphone is held only while this window is open.
 */

/** Said for this long nothing came: the bar has been still. */
const STILL_MS = 5_000;

function Card({ title, icon, action, children, data }: { title: string; icon: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; data: string }) {
  return (
    <section className="rounded-xl border border-zinc-200 bg-paper-2 px-3.5 py-3" data-voice-test={data}>
      <div className="flex min-h-9 items-center gap-2">
        <span className="text-zinc-500">{icon}</span>
        <h3 className="min-w-0 flex-1 text-[13px] font-semibold text-darkDelegation">{title}</h3>
        {action}
      </div>
      <div className="mt-1 text-[12px] leading-relaxed text-zinc-600">{children}</div>
    </section>
  );
}

function MicrophoneCard({ state }: { state: RehearsalState }) {
  const t = useT();
  const heardAt = useRef(Date.now());
  const [still, setStill] = useState(false);
  if (state.level > 0.08) heardAt.current = Date.now();
  useEffect(() => {
    const timer = window.setInterval(() => setStill(Date.now() - heardAt.current > STILL_MS), 500);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <Card data="microphone" title={state.microphone || t('voiceTest.microphone')} icon={<Mic size={15} />}>
      <div className="h-2 overflow-hidden rounded-full bg-zinc-200" role="meter" aria-label={t('voiceTest.level')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(state.level * 100)}>
        <div className="h-full rounded-full bg-good transition-[width] duration-100" style={{ width: `${Math.round(state.level * 100)}%` }} />
      </div>
      <p className={`mt-1.5 ${still || state.trouble ? 'text-red-700' : ''}`} data-voice-test-heard={still ? 'still' : 'heard'}>
        {state.trouble || t(still ? 'voiceTest.still' : 'voiceTest.speak')}
      </p>
    </Card>
  );
}

function PhraseCard({ state, ask }: { state: RehearsalState; ask: (what: RehearsalAsk) => void }) {
  const t = useT();
  const on = state.doing === 'phrase';
  const opened = state.tries.filter((one) => one.opens).length;
  return (
    <Card
      data="phrase"
      title={t('voiceTest.phrase')}
      icon={<Mic size={15} />}
      action={
        <Button tone={on ? 'quiet' : 'primary'} disabled={state.phrase !== true || (state.doing !== null && !on)} onClick={() => ask(on ? 'rest' : 'phrase')} data-voice-test-phrase>
          {on ? <Square size={12} /> : <Mic size={13} />}
          {t(on ? 'voiceTest.stop' : 'voiceTest.try')}
        </Button>
      }
    >
      {state.phrase === null ? (
        <span className="flex items-center gap-2">
          <Spinner size={12} label={t('setup.working')} />
          {t('voiceTest.loading')}
        </span>
      ) : state.phrase === false ? (
        t('voiceTest.phrase.missing')
      ) : (
        <>
          <p>{on ? t('voiceTest.phrase.say') : t('voiceTest.phrase.hint')}</p>
          {state.tries.length ? (
            <>
              <ul className="mt-2 flex flex-wrap gap-1.5" aria-live="polite">
                {state.tries.map((one, at) => (
                  <li
                    key={state.tries.length - at}
                    title={t(one.opens ? 'voiceTest.phrase.opens' : 'voiceTest.phrase.shut')}
                    className={`flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11.5px] font-semibold tabular-nums ${one.opens ? 'bg-good/15 text-good' : 'bg-red-50 text-red-700'}`}
                    data-voice-test-try={one.opens ? 'opens' : 'shut'}
                  >
                    {one.opens ? <Check size={11} strokeWidth={3} /> : <X size={11} strokeWidth={3} />}%{Math.round(one.sure * 100)}
                  </li>
                ))}
              </ul>
              <p className="mt-1.5 font-semibold text-darkDelegation" data-voice-test-count>
                {t('voiceTest.phrase.count', { opened, of: state.tries.length })}
              </p>
            </>
          ) : null}
        </>
      )}
    </Card>
  );
}

const MISS: Record<'long' | 'short', Key> = { long: 'voiceTest.teach.long', short: 'voiceTest.teach.short' };

function TeachCard({ state, ask }: { state: RehearsalState; ask: (what: RehearsalAsk) => void }) {
  const t = useT();
  const { lesson, talk, learnt, doing } = state;
  // Said enough times, the words to read not begun yet.
  const between = doing === null && lesson !== null && lesson.count >= lesson.of;
  const idle = doing !== 'teach' && doing !== 'talk' && !between;
  return (
    <Card
      data="teach"
      title={t('voiceTest.teach')}
      icon={<GraduationCap size={15} />}
      action={
        idle ? (
          <Button tone="ghost" disabled={state.phrase !== true || doing !== null} onClick={() => ask('teach')} data-voice-test-teach>
            {t(state.taught ? 'voiceTest.teach.again' : 'voiceTest.teach.start')}
          </Button>
        ) : (
          <Button tone="quiet" onClick={() => ask('rest')} data-voice-test-teach-stop>
            <Square size={12} />
            {t('voiceTest.stop')}
          </Button>
        )
      }
    >
      {doing === 'teach' ? (
        <>
          <p>{t('voiceTest.teach.say')}</p>
          <div className="mt-2 flex items-center gap-1.5" aria-live="polite" aria-label={t('voiceTest.teach.count', { count: lesson?.count ?? 0, of: lesson?.of ?? 6 })} data-voice-test-lessons={lesson?.count ?? 0}>
            {Array.from({ length: lesson?.of ?? 6 }, (_, at) => (
              <span key={at} className={`h-2.5 w-2.5 rounded-full ${at < (lesson?.count ?? 0) ? 'bg-gold' : 'bg-zinc-300'}`} />
            ))}
          </div>
          {lesson?.miss ? <p className="mt-1.5 text-red-700">{t(MISS[lesson.miss])}</p> : null}
        </>
      ) : between || doing === 'talk' ? (
        <>
          <p>{t('voiceTest.teach.read')}</p>
          <blockquote className="mt-2 rounded-lg border border-zinc-200 bg-paper px-3 py-2 text-[13px] leading-relaxed text-darkDelegation">{t('voiceTest.teach.text')}</blockquote>
          {doing === 'talk' ? (
            <Bar percent={talk && talk.of ? Math.min(100, Math.round((talk.seconds / talk.of) * 100)) : 0} />
          ) : (
            <Button tone="primary" className="mt-2" onClick={() => ask('talk')} data-voice-test-read>
              <Mic size={13} />
              {t('voiceTest.teach.begin')}
            </Button>
          )}
        </>
      ) : (
        <>
          {learnt ? (
            <p className="font-semibold text-darkDelegation" aria-live="polite" data-voice-test-learnt={learnt.kept}>
              {learnt.kept ? t('voiceTest.teach.done', { before: learnt.before, after: learnt.after, of: learnt.of }) : t('voiceTest.teach.unkept')}
            </p>
          ) : (
            <p>{t('voiceTest.teach.hint')}</p>
          )}
          {state.taught ? (
            <Button tone="quiet" className="mt-1" disabled={doing !== null} onClick={() => ask('forget')} data-voice-test-forget>
              <RotateCcw size={12} />
              {t('voiceTest.teach.forget')}
            </Button>
          ) : null}
        </>
      )}
    </Card>
  );
}

function WriteCard({ state, ask }: { state: RehearsalState; ask: (what: RehearsalAsk) => void }) {
  const t = useT();
  const on = state.doing === 'write';
  return (
    <Card
      data="write"
      title={t('voiceTest.write')}
      icon={<PencilLine size={15} />}
      action={
        <Button tone={on ? 'quiet' : 'ghost'} disabled={!state.writer || state.writing || (state.doing !== null && !on)} onClick={() => ask(on ? 'rest' : 'write')} data-voice-test-write>
          {on ? <Square size={12} /> : <Mic size={13} />}
          {t(on ? 'voiceTest.stop' : 'voiceTest.write.start')}
        </Button>
      }
    >
      {state.writing || (!state.writer && !state.trouble) ? (
        <span className="flex items-center gap-2">
          <Spinner size={12} label={t('setup.working')} />
          {state.writing ? t('voiceTest.write.writing') : state.download ? t('voiceTest.downloading', state.download) : t('voiceTest.write.loading')}
        </span>
      ) : on ? (
        t('voiceTest.write.say')
      ) : state.written ? (
        <p className="text-[13px] text-darkDelegation" aria-live="polite" data-voice-test-written>
          {state.written.text ? `“${state.written.text}”` : t(state.written.silent ? 'voiceTest.write.silent' : 'voiceTest.write.nothing')}
        </p>
      ) : (
        t('voiceTest.write.hint')
      )}
    </Card>
  );
}

export function VoiceTest({ open, onClose, voice }: { open: boolean; onClose: () => void; voice: VoiceStatus }) {
  const t = useT();
  const [state, setState] = useState(RESTING);
  const [failed, setFailed] = useState<string | null>(null);
  const start = () => {
    setFailed(null);
    setState(RESTING);
    window.cortex.rehearsal.start().catch((err) => setFailed(refusal(messageOf(err))));
  };
  useEffect(() => {
    if (!open) return;
    const off = window.cortex.on.rehearsal((event) => {
      setState((before) => rehearsed(before, event));
      // The settings behind say whether the phrase was learnt.
      if (event.type === 'learnt' || event.type === 'forgotten') void useSetup.getState().refresh();
    });
    start();
    return () => {
      off();
      void window.cortex.rehearsal.end();
    };
  }, [open]);
  const ask = (what: RehearsalAsk) => void window.cortex.rehearsal.ask(what).catch(() => undefined);
  const why = failed ?? state.message;
  return (
    <Modal open={open} title={t('voiceTest.title')} onClose={onClose} width="max-w-xl">
      <div className="space-y-3" data-voice-test-window>
        <p className="px-1 text-[12px] leading-relaxed text-zinc-500">{t('voiceTest.intro')}</p>
        {why ? (
          <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-[12px] text-red-700" role="alert">
            <p>{why}</p>
            <Button tone="ghost" className="mt-2" onClick={start}>
              <RotateCcw size={12} />
              {t('voiceTest.retry')}
            </Button>
          </div>
        ) : null}
        {state.on ? (
          <>
            <MicrophoneCard state={state} />
            {voice.wakePhrase === 'pyn not al' ? null : (
              <>
                <PhraseCard state={state} ask={ask} />
                {state.phrase === false ? null : <TeachCard state={state} ask={ask} />}
              </>
            )}
            <WriteCard state={state} ask={ask} />
          </>
        ) : why ? null : (
          <p className="flex items-center gap-2 px-1 text-[12px] text-zinc-600">
            <Spinner size={12} label={t('setup.working')} />
            {t('voiceTest.starting')}
          </p>
        )}
      </div>
    </Modal>
  );
}
