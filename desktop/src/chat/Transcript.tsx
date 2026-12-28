import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Brain, Check, ChevronRight, FileText, Globe, Image as ImageIcon, Info, ListChecks, Mic, PencilLine, Search, Terminal, WifiOff, Wrench, X } from 'lucide-react';
// Pyn beside its answers, the logo's small copy (drawn for 24-36 px). While Pyn is still writing, it pulses.
import face from '../../../tema/ananas/marka/pyn-logo-96.png';
import { turkishOf } from '@shared/refusalsTr';
import type { Key } from '../i18n';
import { useLanguage, useT } from '../i18n/useT';
import { NoteMarkdown } from '../notes/NoteMarkdown';
import { noteFor, useNotes } from '../notes/notesStore';
import { Spinner } from '../ui/ui';
import { ChangedCard } from './ChangedCard';
import { captureNoteLinks, openNote } from './noteLinks';
import type { Step, Turn } from './turns';

/**
 * A chat as it reads: what the person wrote on the right, Pyn's answers on
 * the left - the words first, the thinking and the steps each folded into one
 * line above them. A note the answer links to, or a step touched, opens in
 * the panel beside the chat (SidePane.tsx); with Ctrl, in the notes. The view follows the answer as it comes while the person is at
 * its foot, and stays where they scrolled to when they are not.
 */

const KIND_ICONS: Record<string, React.ReactNode> = {
  read: <FileText size={13} />,
  edit: <PencilLine size={13} />,
  delete: <X size={13} />,
  move: <PencilLine size={13} />,
  search: <Search size={13} />,
  execute: <Terminal size={13} />,
  fetch: <Globe size={13} />,
  think: <Brain size={13} />,
};

/** A note the CLI named, opened beside the chat; a path that is not a note of the vault is shown, not opened. */
function PathChip({ path }: { path: string }) {
  const note = useNotes((state) => (path.toLowerCase().endsWith('.md') ? noteFor(path) : null) ?? null);
  return note ? (
    <button type="button" onClick={(event) => openNote(note, event.ctrlKey || event.metaKey)} className="max-w-[16rem] truncate rounded bg-zinc-100 px-1.5 py-px font-mono text-[10.5px] text-zinc-600 hover:bg-zinc-200 hover:text-darkDelegation" data-chat-path={path}>
      {path}
    </button>
  ) : (
    <span className="max-w-[16rem] truncate rounded bg-zinc-50 px-1.5 py-px font-mono text-[10.5px] text-zinc-400">{path}</span>
  );
}

function StepRow({ step }: { step: Step }) {
  const [open, setOpen] = useState(false);
  const status =
    step.status === 'completed' ? (
      <Check size={12} className="text-good" />
    ) : step.status === 'failed' ? (
      <X size={12} className="text-bad" />
    ) : (
      <Spinner size={11} />
    );
  return (
    <li className="py-1" data-chat-step={step.id} data-chat-step-status={step.status}>
      <button type="button" onClick={() => setOpen(!open)} disabled={!step.output} className="flex w-full items-center gap-2 text-left disabled:cursor-default">
        <span className="shrink-0 text-zinc-400">{KIND_ICONS[step.kind] ?? <Wrench size={13} />}</span>
        <span className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-zinc-600">{step.title || step.kind}</span>
        <span className="shrink-0">{status}</span>
      </button>
      {step.paths.length ? (
        <div className="mt-1 flex flex-wrap gap-1 pl-[1.3rem]">
          {step.paths.map((one) => (
            <PathChip key={one} path={one} />
          ))}
        </div>
      ) : null}
      {open && step.output ? <pre className="mt-1.5 ml-[1.3rem] max-h-48 overflow-auto whitespace-pre-wrap rounded-md bg-zinc-50 p-2 font-mono text-[11px] leading-relaxed text-zinc-600">{step.output}</pre> : null}
    </li>
  );
}

/** A folded line - the thinking, the activity - opened by a click. */
function Fold({ icon, label, busy, children, data }: { icon: React.ReactNode; label: string; busy: boolean; children: React.ReactNode; data: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mb-2" data-chat-fold={data}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="group flex items-center gap-1.5 text-[11.5px] text-zinc-400 hover:text-zinc-600">
        <ChevronRight size={12} className={`transition-transform ${open ? 'rotate-90' : ''}`} />
        <span className={busy ? 'animate-pulse' : ''}>{icon}</span>
        <span className={busy ? 'animate-pulse' : ''}>{label}</span>
      </button>
      {open ? <div className="mt-1.5 border-l-2 border-zinc-100 pl-3">{children}</div> : null}
    </div>
  );
}

const ERRORS: Record<string, Key> = {
  'provider.quota': 'chat.error.quota',
  limit: 'chat.error.limit',
  network: 'chat.error.network',
  'not-started': 'chat.error.notStarted',
  'not-found': 'chat.error.notFound',
  'start-timeout': 'chat.error.startTimeout',
  'local-busy': 'chat.error.localBusy',
  auth: 'chat.error.auth',
  'env-key': 'chat.error.envKey',
  'old-tool': 'chat.error.oldTool',
  'provider-auth': 'chat.error.providerAuth',
  'provider-key': 'chat.error.providerKey',
  model: 'chat.error.model',
  stopped: 'chat.error.stopped',
  unsupported: 'chat.error.unsupported',
  'local-off': 'chat.error.localOff',
};

/*
  An answer's words, drawn again only when they change. Each streamed piece
  reads the chat into new turns, and every answer of it was parsed and drawn
  again from its Markdown: about 180 ms a frame at forty answers, so typing,
  scrolling and switching views stuttered while Pyn wrote (desktop-ui-4). The
  words are a string, compared by value, so an answer that did not change is
  left as it is; only the one still coming is drawn again. Its links still
  follow the notes' index (NoteMarkdown.tsx reads it itself).
*/
const AnswerText = memo(function AnswerText({ text }: { text: string }) {
  return <NoteMarkdown path="" source={text} offset={0} />;
});

function Answer({ turn, live, chat, onSignIn, onRetry }: { turn: Turn; live: boolean; chat: string | null; onSignIn?: () => void; onRetry?: () => void }) {
  const t = useT();
  const language = useLanguage();
  const working = live && !turn.end;
  const answered = turn.asked.filter((one) => one.answer !== undefined);
  return (
    <div className="flex gap-3" data-chat-answer>
      <img src={face} alt="" className={`mt-0.5 h-7 w-7 shrink-0${working ? ' animate-pulse' : ''}`} data-chat-face={working ? 'thinking' : 'idle'} />
      <div className="min-w-0 flex-1">
        {turn.notices.includes('new-session') ? (
          <p className="mb-2 flex items-start gap-1.5 text-[11.5px] text-zinc-500" data-chat-notice="new-session">
            <Info size={13} className="mt-0.5 shrink-0" />
            {t('chat.notice.newSession')}
          </p>
        ) : null}
        {turn.thought ? (
          <Fold data="thought" icon={<Brain size={12} />} label={t(working && !turn.text ? 'chat.thinking' : 'chat.thought')} busy={working && !turn.text}>
            <p className="max-h-64 overflow-y-auto whitespace-pre-wrap text-[12.5px] italic leading-relaxed text-zinc-500">{turn.thought}</p>
          </Fold>
        ) : null}
        {turn.steps.length || answered.length ? (
          <Fold data="activity" icon={<ListChecks size={12} />} label={t('chat.activity', { count: turn.steps.length + answered.length })} busy={working && turn.steps.some((one) => one.status === 'pending' || one.status === 'in_progress')}>
            <ul className="divide-y divide-zinc-50">
              {turn.steps.map((step) => (
                <StepRow key={step.id} step={step} />
              ))}
            </ul>
            {answered.map((one) => (
              <p key={one.id} className="py-1 text-[11.5px] text-zinc-500">
                {t(one.answer && one.options.find((option) => option.id === one.answer)?.kind.startsWith('allow') ? 'chat.permission.allowed' : 'chat.permission.refused', { title: one.title || one.kind })}
              </p>
            ))}
          </Fold>
        ) : null}
        {turn.plan?.length ? (
          <ul className="mb-2 space-y-0.5 text-[12.5px] text-zinc-600" data-chat-plan>
            {turn.plan.map((entry, at) => (
              <li key={at} className="flex items-start gap-2">
                <span className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-sm border ${entry.status === 'completed' ? 'border-good bg-good' : entry.status === 'in_progress' ? 'border-warn bg-gold/40' : 'border-zinc-300'}`} />
                <span className={entry.status === 'completed' ? 'text-zinc-400 line-through' : ''}>{entry.content}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {turn.text ? (
          <div className="kg-chat text-[14px]" data-chat-text>
            <AnswerText text={turn.text} />
          </div>
        ) : working && !turn.retrying && !turn.thought && !turn.steps.length ? (
          <p className="flex items-center gap-2 text-[12.5px] text-zinc-400" data-chat-working>
            <Spinner size={12} />
            {t('chat.working')}
          </p>
        ) : null}
        {/* The tool asking its provider again: said while it does, where "working" stood for minutes with no internet (S3). */}
        {working && turn.retrying ? (
          <p className="mt-1 flex items-center gap-2 text-[12.5px] text-zinc-500" data-chat-retrying={turn.retrying}>
            <WifiOff size={13} className="shrink-0" />
            {t(turn.retrying === 'network' ? 'chat.retry.network' : 'chat.retry.busy')}
          </p>
        ) : null}
        {turn.end?.kind === 'error' ? (
          <div className="mt-2 rounded-lg border border-red-200 bg-red-50/60 px-3 py-2" data-chat-error={turn.end.error ?? ''}>
            <p className="flex items-center gap-1.5 text-[12.5px] font-semibold text-bad">
              <AlertTriangle size={13} />
              {t(ERRORS[turn.end.error ?? ''] ?? 'chat.error.other')}
            </p>
            {/* What the main process said, in English; a CLI's own words are left as they came. */}
            <p className="mt-0.5 break-words font-mono text-[11px] text-zinc-500">{language === 'en' ? turn.end.message : turkishOf(turn.end.message)}</p>
            {(turn.end.error === 'auth' || turn.end.error === 'env-key' || turn.end.error === 'provider-auth' || turn.end.error === 'provider-key') && onSignIn ? (
              <button type="button" onClick={onSignIn} className="mt-2 rounded-lg border-[1.5px] border-darkDelegation bg-gold px-2.5 py-1 text-[11.5px] font-semibold text-onGold hover:bg-signal" data-chat-sign-in>
                {t('chat.signIn')}
              </button>
            ) : null}
            {/* The message again, without typing it again: the field is emptied once a message is taken (29 October). */}
            {onRetry ? (
              <button type="button" onClick={onRetry} className="ml-1.5 mt-2 rounded-lg border border-darkDelegation/25 px-2.5 py-1 text-[11.5px] font-semibold text-darkDelegation hover:border-darkDelegation" data-chat-retry>
                {t('chat.retry')}
              </button>
            ) : null}
          </div>
        ) : turn.end?.kind === 'done' && turn.end.reason === 'end_turn' && !turn.text.trim() && !turn.steps.length && !turn.asked.length ? (
          // Only Pyn's face was shown for a model that answered nothing, or only thought (29 October).
          <p className="mt-1 text-[11.5px] text-zinc-400" data-chat-no-answer>
            {t('chat.end.empty')}
          </p>
        ) : turn.end?.kind === 'done' && turn.end.reason !== 'end_turn' ? (
          <p className="mt-1 text-[11.5px] text-zinc-400" data-chat-stopped={turn.end.reason}>
            {t(turn.end.reason === 'cancelled' ? 'chat.stopped' : turn.end.reason === 'max_tokens' ? 'chat.end.length' : turn.end.reason === 'refusal' ? 'chat.end.refusal' : 'chat.end.other', { reason: turn.end.reason })}
          </p>
        ) : null}
        {turn.changed && chat ? <ChangedCard chat={chat} changed={turn.changed} busy={live} /> : null}
      </div>
    </div>
  );
}

export function Transcript({ turns, running, chat, onSignIn, onRetry }: { turns: Turn[]; running: boolean; chat: string | null; onSignIn?: () => void; onRetry?: (text: string) => void }) {
  const t = useT();
  const box = useRef<HTMLDivElement>(null);
  // Following the answer while the person is at the foot of the chat; left where they are when they scrolled up.
  const atFoot = useRef(true);
  const length = useMemo(() => turns.reduce((sum, turn) => sum + turn.text.length + turn.thought.length + turn.steps.length + (turn.changed ? 1 : 0), 0), [turns]);
  useLayoutEffect(() => {
    const element = box.current;
    if (element && atFoot.current) element.scrollTop = element.scrollHeight;
  }, [length, turns.length, running]);
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const scrolled = () => {
      atFoot.current = element.scrollHeight - element.scrollTop - element.clientHeight < 48;
    };
    element.addEventListener('scroll', scrolled, { passive: true });
    return () => element.removeEventListener('scroll', scrolled);
  }, []);
  return (
    <div ref={box} className="min-h-0 flex-1 overflow-y-auto" data-chat-transcript onClickCapture={captureNoteLinks}>
      <div className="mx-auto flex max-w-[46rem] flex-col gap-6 px-6 pb-8 pt-8">
        {turns.map((turn, at) => (
          <div key={at} className="flex flex-col gap-4">
            {turn.user ? (
              <div className="ml-auto flex max-w-[85%] flex-col items-end gap-1.5">
                {/* What went with the message, by name (2 November notes); the files themselves stay on this computer. */}
                {turn.user.attachments?.length ? (
                  <div className="flex flex-wrap justify-end gap-1.5" data-chat-user-attachments>
                    {turn.user.attachments.map((one, index) => (
                      <span key={index} className="flex max-w-[16rem] items-center gap-1.5 rounded-lg border border-zinc-200 bg-zinc-50 px-2 py-1 text-[12px] text-zinc-600">
                        {one.kind === 'image' ? <ImageIcon size={13} className="shrink-0 text-zinc-500" /> : <FileText size={13} className="shrink-0 text-zinc-500" />}
                        <span className="truncate">{one.name}</span>
                      </span>
                    ))}
                  </div>
                ) : null}
                {/* A web page added to the message in Cortex Browser: its title and address; its text went to the tool and is not kept here. */}
                {turn.user.page ? (
                  <span className="flex max-w-[24rem] items-center gap-1.5 rounded-lg border border-zinc-200 bg-zinc-50 px-2 py-1 text-[12px] text-zinc-600" title={turn.user.page.url} aria-label={`${t('chat.user.page')}: ${turn.user.page.title || turn.user.page.url}`} data-chat-user-page>
                    <Globe size={13} className="shrink-0 text-zinc-500" />
                    <span className="min-w-0">
                      <span className="block truncate">{turn.user.page.title || turn.user.page.url}</span>
                      {turn.user.page.title ? <span className="block truncate font-mono text-[10.5px] text-zinc-400">{turn.user.page.url}</span> : null}
                    </span>
                  </span>
                ) : null}
                {turn.user.text ? (
                  <div className="whitespace-pre-wrap break-words rounded-2xl rounded-br-md border border-zinc-200/80 bg-paper-2 px-4 py-2.5 text-[14px] leading-relaxed text-darkDelegation" data-chat-user>
                    {turn.user.text}
                  </div>
                ) : null}
                {/* Said in a voice call, written by Whisper on this computer: a word may be heard wrong. */}
                {turn.user.spoken ? (
                  <span className="flex items-center gap-1 text-[11px] text-zinc-400" data-chat-user-spoken>
                    <Mic size={11} />
                    {t('voice.spoken')}
                  </span>
                ) : null}
              </div>
            ) : null}
            <Answer
              turn={turn}
              live={running && at === turns.length - 1}
              chat={chat}
              onSignIn={onSignIn}
              onRetry={onRetry && !running && at === turns.length - 1 && turn.end?.kind === 'error' && turn.user ? () => onRetry(turn.user?.text ?? '') : undefined}
            />
          </div>
        ))}
      </div>
    </div>
  );
}
