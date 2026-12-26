import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowUp, AudioLines, Check, ChevronDown, FileText, Globe, Image as ImageIcon, Inbox, Paperclip, Settings2, ShieldQuestion, Square, X } from 'lucide-react';
import { ATTACHING_CLIS, type ChatAttachment, type CliAuth, type CliId, type CliInfo, type ConfigOption, type PermissionKind } from '@shared/chat';
import { messageOf } from '@shared/ipcError';
import type { Key } from '../i18n';
import { useLanguage, useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { Spinner } from '../ui/ui';
import { escapeLayers } from '../ui/escapeLayers';
import { useEscapeLayer } from '../ui/useEscapeLayer';
import { authDot, toolName } from './AuthDialog';
import { enterAnswers } from './permissionKey';
import type { Asked } from './turns';

/**
 * Where the person writes to Pyn, and what they write with: the CLI, and the
 * session's own settings - the model, the mode, how hard it thinks - as the
 * CLI offers them, each a chip that opens its list. Enter sends, Shift+Enter
 * starts a line; while an answer comes, the send button stops it. Beside it,
 * "Gelen kutusuna at" (Ctrl+Enter) keeps what is written for later in the
 * vault's inbox instead (`📥 000-Inbox/Yakala`), and nothing goes to the
 * model. How full
 * the model's context is shows as a ring. A step the CLI asks leave for is a
 * card over it, answered with a click, or Enter for once - only while the chat
 * is in front and Enter means nothing else there (permissionKey.ts).
 */

interface Choice {
  value: string;
  name: string;
  /** A tool's state, as a dot beside its name: signed in or a server up, not signed in, a server off. */
  dot?: 'on' | 'off' | 'down' | null;
}

/** A chip that opens a list over it: a long list - sixty models - gets a field to narrow it. */
function ChipSelect({
  label,
  value,
  choices,
  onChoose,
  data,
  disabled,
  footer,
}: {
  label: string;
  value: string;
  choices: Choice[];
  onChoose: (value: string) => void;
  data: string;
  disabled?: boolean;
  /** One more thing to do from the list, under it: managing the tools' sign-ins. */
  footer?: { label: string; run: () => void };
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('');
  const [toRight, setToRight] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  useEscapeLayer(open, () => setOpen(false));
  useEffect(() => {
    if (!open) return;
    setFilter('');
    const away = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener('mousedown', away);
    return () => window.removeEventListener('mousedown', away);
  }, [open]);
  const current = choices.find((one) => one.value === value);
  const query = filter.trim().toLocaleLowerCase();
  const shown = query ? choices.filter((one) => `${one.name} ${one.value}`.toLocaleLowerCase().includes(query)) : choices;
  return (
    <div ref={box} className="relative min-w-0">
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          // The list opens to the side with room for it: w-72, from the chip's left edge or up to its right one.
          setToRight((box.current?.getBoundingClientRect().left ?? 0) + 300 < window.innerWidth);
          setOpen(!open);
        }}
        title={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        data-chat-chip={data}
        className="flex w-full max-w-[14rem] items-center gap-1 rounded-md px-2 py-1 text-[11.5px] text-zinc-500 transition-colors hover:bg-zinc-100 hover:text-darkDelegation disabled:pointer-events-none disabled:opacity-60"
      >
        <span className="truncate">{current?.name ?? toolName(value, t) ?? value}</span>
        {disabled ? null : <ChevronDown size={11} className="shrink-0" />}
      </button>
      {open ? (
        <div className={`absolute bottom-full z-30 mb-1.5 w-72 overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-[0_16px_40px_-16px_rgba(27,23,18,0.45)] ${toRight ? 'left-0' : 'right-0'}`} role="listbox" aria-label={label}>
          <p className="border-b border-zinc-100 px-3 pb-1.5 pt-2 text-[10px] font-semibold uppercase tracking-widest text-zinc-400">{label}</p>
          {choices.length > 10 ? (
            <input
              autoFocus
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder={t('chat.chip.filter')}
              className="mx-2 mt-2 h-7 w-[calc(100%-1rem)] rounded-md border border-zinc-200 bg-transparent px-2 text-[12px] outline-none placeholder:text-zinc-400 focus:border-zinc-400"
            />
          ) : null}
          <ul className="max-h-72 overflow-y-auto py-1">
            {shown.map((one) => (
              <li key={one.value}>
                <button
                  type="button"
                  role="option"
                  aria-selected={one.value === value}
                  data-chat-choice={one.value}
                  onClick={() => {
                    setOpen(false);
                    if (one.value !== value) onChoose(one.value);
                  }}
                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12.5px] text-zinc-700 hover:bg-zinc-50"
                >
                  <span className="w-3.5 shrink-0 text-darkDelegation">{one.value === value ? <Check size={13} /> : null}</span>
                  <span className="truncate">{one.name}</span>
                  {one.dot ? <span className={`ml-auto h-1.5 w-1.5 shrink-0 rounded-full ${one.dot === 'on' ? 'bg-good' : one.dot === 'down' ? 'bg-bad' : 'bg-warn'}`} data-chat-choice-dot={one.dot} /> : null}
                </button>
              </li>
            ))}
            {!shown.length ? <li className="px-3 py-2 text-[12px] text-zinc-400">{t('chat.chip.none')}</li> : null}
          </ul>
          {footer ? (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                footer.run();
              }}
              className="flex w-full items-center gap-2 border-t border-zinc-100 px-3 py-2 text-left text-[12px] text-zinc-500 hover:bg-zinc-50 hover:text-darkDelegation"
              data-chat-chip-footer
            >
              <Settings2 size={13} />
              {footer.label}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** How full the model's context is: a ring, the numbers on hover. */
/** The largest file added from the window; the main process holds to the same (services/attachments.ts). */
const ATTACH_LIMIT = 20 * 1024 * 1024;

/** A file's bytes as base64, in pieces: one call over a whole file of megabytes overflows the stack. */
async function base64Of(file: Blob): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (let at = 0; at < bytes.length; at += 0x8000) binary += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  return btoa(binary);
}

function ContextRing({ used, size, cost, currency }: { used: number; size: number; cost: number | null; currency: string | null }) {
  const t = useT();
  const language = useLanguage();
  const share = size > 0 ? Math.min(1, used / size) : 0;
  const number = new Intl.NumberFormat(language);
  const r = 7;
  const around = 2 * Math.PI * r;
  const title = `${t('chat.context', { used: number.format(used), size: number.format(size), share: Math.round(share * 100) })}${cost ? ` · ${new Intl.NumberFormat(language, { style: 'currency', currency: currency ?? 'USD', maximumFractionDigits: 4 }).format(cost)}` : ''}`;
  return (
    <span title={title} aria-label={title} className="flex h-8 w-8 items-center justify-center" data-chat-context={Math.round(share * 100)}>
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden>
        <circle cx="9" cy="9" r={r} fill="none" stroke="var(--color-zinc-200)" strokeWidth="2" />
        <circle cx="9" cy="9" r={r} fill="none" stroke={share > 0.85 ? 'var(--color-bad)' : share > 0.6 ? 'var(--color-warn)' : 'var(--color-zinc-500)'} strokeWidth="2" strokeDasharray={`${around * share} ${around}`} strokeLinecap="round" transform="rotate(-90 9 9)" />
      </svg>
    </span>
  );
}

const ANSWERS: Record<PermissionKind, Key> = {
  allow_once: 'chat.permission.once',
  allow_always: 'chat.permission.always',
  reject_once: 'chat.permission.reject',
  reject_always: 'chat.permission.never',
};

/**
 * The CLI asks before a step: what it would do, and the answers it offers. Enter is "once", but only
 * with the chat in front and pressed on the page or on the card, not in a field, an editor or on a
 * button (permissionKey.ts): the chat stays drawn behind the other views, and a newline in a note
 * approved a step nobody saw (desktop-ui-2).
 */
function PermissionCard({ asked, onAnswer, visible }: { asked: Asked; onAnswer: (option: string | null) => void; visible: boolean }) {
  const t = useT();
  const card = useRef<HTMLDivElement>(null);
  const once = asked.options.find((one) => one.kind === 'allow_once');
  useEffect(() => {
    if (!visible || !once) return;
    const key = (event: KeyboardEvent) => {
      if (!enterAnswers(event, { visible, layers: escapeLayers.size(), card: card.current, body: document.body })) return;
      event.preventDefault();
      onAnswer(once.id);
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [visible, once, onAnswer]);
  return (
    <div ref={card} className="mb-2 rounded-xl border-[1.5px] border-darkDelegation bg-paper-2 px-4 py-3 shadow-[3px_3px_0_0_var(--color-shadow)]" data-chat-permission={asked.id}>
      <p className="flex items-center gap-1.5 text-[10px] font-black uppercase tracking-widest text-darkDelegation">
        <ShieldQuestion size={13} />
        {t('chat.permission.title')}
      </p>
      {/* Said whole, never cut to a line: what is asked for is what the person allows (electron/services/chatKit.ts, cardTextFor). */}
      <p className="mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono text-[12px] text-zinc-700" data-chat-permission-title>
        {asked.title || asked.kind}
      </p>
      {asked.paths.length ? <p className="mt-0.5 max-h-24 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] text-zinc-500">{asked.paths.join(' · ')}</p> : null}
      {/* The chat holds a web page's content (Cortex Browser): the step may be the page's wish and not the person's, and no leave for good is offered. */}
      {asked.afterPage ? (
        <p className="mt-2 flex items-start gap-1.5 text-[11.5px] leading-relaxed text-zinc-600" data-chat-permission-after-page>
          <Globe size={13} className="mt-0.5 shrink-0" />
          {t('chat.permission.afterPage')}
        </p>
      ) : null}
      <div className="mt-2.5 flex flex-wrap gap-1.5">
        {asked.options.map((option) => (
          <button
            key={option.id}
            type="button"
            onClick={() => {
              onAnswer(option.id);
              // The cursor back in the field: the button it was on goes with the card, and what was typed next went nowhere.
              document.querySelector<HTMLTextAreaElement>('[data-chat-input]')?.focus();
            }}
            data-chat-answer-option={option.kind}
            className={`rounded-lg px-2.5 py-1 text-[11.5px] font-semibold transition-colors ${
              option.kind === 'allow_once'
                ? 'border-[1.5px] border-darkDelegation bg-gold text-onGold hover:bg-signal'
                : option.kind.startsWith('reject')
                  ? 'border border-zinc-200 text-zinc-500 hover:border-red-300 hover:text-bad'
                  : 'border border-darkDelegation/25 text-zinc-600 hover:border-darkDelegation hover:text-darkDelegation'
            }`}
          >
            {/* A leave for this chat only (Codex's thread, a server session) is said as one: called "always", it read as
                more than was given (29 October). */}
            {t(option.kind === 'allow_always' && option.id === 'session' ? 'chat.permission.thisChat' : ANSWERS[option.kind])}
          </button>
        ))}
      </div>
    </div>
  );
}

const OPTION_ORDER = ['model', 'mode', 'thought_level'];

/** The chats whose Stop was pressed and that have not ended yet (Composer). */
const stoppingChats = new Set<string>();

export function Composer({
  draft,
  onDraft,
  onSend,
  onStop,
  running,
  clis,
  cli,
  onCli,
  cliFixed,
  options,
  onOption,
  usage,
  asked,
  onAnswer,
  visible,
  big = false,
  focusKey,
  chatKey,
  auth,
  onAuth,
  page = null,
  onDropPage,
  onTalk,
}: {
  draft: string;
  onDraft: (text: string) => void;
  onSend: (text: string, attachments?: string[]) => Promise<boolean>;
  onStop: () => void;
  running: boolean;
  clis: CliInfo[];
  cli: CliId | null;
  onCli: (cli: CliId) => void;
  /** A chat already written to keeps its CLI. */
  cliFixed: boolean;
  options: ConfigOption[];
  onOption: (option: string, value: string) => void;
  usage: { used: number; size: number; cost: number | null; currency: string | null } | null;
  asked: Asked | null;
  onAnswer: (option: string | null) => void;
  /** Whether the chat is in front: a card in a hidden chat is not answered from the keyboard. */
  visible: boolean;
  /** The first screen's: taller, and given the cursor. */
  big?: boolean;
  /** Changed, the field takes the cursor: another chat put in front. */
  focusKey: string;
  /** The chat in front (its id, or the new one's), whose Stop the button shows. */
  chatKey: string;
  /** Whether each tool is signed in, for the dots on the tool chip. */
  auth: CliAuth[] | null;
  onAuth: () => void;
  /** The browser's page added to the next message, shown by its name only; its text stays in the main process. */
  page?: { title: string; url: string; truncated: boolean } | null;
  onDropPage?: () => void;
  /** A voice call begun in this chat (src/chat/voiceCallStore.ts); absent where this computer has no voice typing to use. */
  onTalk?: () => void;
}) {
  const t = useT();
  const field = useRef<HTMLTextAreaElement>(null);
  const [sending, setSending] = useState(false);
  // Stop pressed and the turn not ended yet: a CLI may take a few seconds to stop, and the button looked the same
  // throughout, so it read as not having been pressed (29 October).
  // Kept by chat, and outside the field (stoppingChats): the field is one for every chat, and another chat brought to
  // the front was shown as stopping, its Stop doing nothing; reset when the view changed, or drawn again by the new
  // chat's screen, a chat still stopping was shown as not (30 October).
  const [, redraw] = useState(0);
  const stopping = running && stoppingChats.has(chatKey);
  const setStopping = (now: boolean) => {
    if (stoppingChats.has(chatKey) === now) return;
    if (now) stoppingChats.add(chatKey);
    else stoppingChats.delete(chatKey);
    redraw((times) => times + 1);
  };
  useEffect(() => {
    if (!running) setStopping(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, chatKey]);

  useEffect(() => {
    field.current?.focus();
  }, [focusKey]);
  // As tall as what is written, up to a third of the window.
  useLayoutEffect(() => {
    const element = field.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, window.innerHeight / 3)}px`;
  }, [draft]);

  // The cursor goes back to the field after a click on Send, Stop or a card's answer: the button it was on is taken
  // away or disabled, focus fell to the page and what was typed next went nowhere (29 October).
  const refocus = () => field.current?.focus();

  // Files added to the message (2 November notes): kept by the main process as they are added, sent by their ids.
  // Claude Code and Codex take them; another tool's button stays faint and says it does not.
  const [files, setFiles] = useState<ChatAttachment[]>([]);
  const [adding, setAdding] = useState(0);
  const picker = useRef<HTMLInputElement>(null);
  const canAttach = cli !== null && ATTACHING_CLIS.includes(cli);
  useEffect(() => setFiles([]), [chatKey]);
  const addFiles = async (list: readonly File[]) => {
    if (!list.length) return;
    if (!canAttach) {
      useApp.getState().toast({ tone: 'error', title: t('chat.attach.unsupported') });
      return;
    }
    for (const file of list.slice(0, 10 - files.length)) {
      if (file.size > ATTACH_LIMIT) {
        useApp.getState().toast({ tone: 'error', title: t('chat.attach.large', { name: file.name }) });
        continue;
      }
      setAdding((count) => count + 1);
      try {
        // A picture pasted has no name of its own: named by the hour it came, as a screenshot is.
        const name = file.name && file.name !== 'image.png' ? file.name : `${t('chat.attach.pasted')}-${new Date().toTimeString().slice(0, 8).replace(/:/g, '')}.png`;
        const kept = await window.cortex.chat.attach(name, await base64Of(file));
        setFiles((now) => [...now, kept]);
      } catch (err) {
        useApp.getState().toast({ tone: 'error', title: t('chat.attach.failed', { name: file.name }), detail: messageOf(err) });
      } finally {
        setAdding((count) => count - 1);
      }
    }
    refocus();
  };
  const ready = (draft.trim() || files.length) && !adding;
  const send = async () => {
    if (!ready || running || sending || !cli) return;
    setSending(true);
    refocus();
    const sent = await onSend(draft, files.length ? files.map((one) => one.id) : undefined);
    if (sent) setFiles([]);
    setSending(false);
    refocus();
  };

  // Kept for later, not sent: the model is not asked, so nothing answers it. The draft goes once it is kept.
  const [keeping, setKeeping] = useState(false);
  const keep = async () => {
    if (!draft.trim() || keeping) return;
    setKeeping(true);
    try {
      await window.cortex.chat.toInbox(draft);
      onDraft('');
      useApp.getState().toast({ tone: 'success', title: t('chat.inbox.saved') });
    } catch (err) {
      useApp.getState().toast({ tone: 'error', title: t('chat.inbox.failed'), detail: messageOf(err), sticky: true });
    } finally {
      setKeeping(false);
      field.current?.focus();
    }
  };

  const available = clis.filter((one) => one.available);
  const settings = [...options].sort((a, b) => {
    const at = (one: ConfigOption) => {
      const index = OPTION_ORDER.indexOf(one.category ?? one.id);
      return index < 0 ? OPTION_ORDER.length : index;
    };
    return at(a) - at(b);
  });

  return (
    <div className={`mx-auto w-full max-w-[46rem] ${big ? '' : 'px-6 pb-5'}`} data-chat-composer>
      {asked ? <PermissionCard asked={asked} onAnswer={onAnswer} visible={visible} /> : null}
      <div
        className="rounded-2xl border border-zinc-200 bg-paper-2 shadow-[0_1px_2px_rgba(27,23,18,0.06)] transition-colors focus-within:border-zinc-400"
        onDragOver={(event) => {
          if (event.dataTransfer.types.includes('Files')) event.preventDefault();
        }}
        onDrop={(event) => {
          if (!event.dataTransfer.files.length) return;
          event.preventDefault();
          void addFiles([...event.dataTransfer.files]);
        }}
      >
        {page || files.length || adding ? (
          <div className="flex flex-wrap gap-1.5 px-3 pt-2.5" data-chat-attachments>
            {page ? (
              <span className="flex max-w-[20rem] items-center gap-1.5 rounded-lg border border-zinc-200 bg-zinc-50 py-1 pl-2 pr-1 text-[12px] text-zinc-700" title={page.url} data-chat-page>
                <Globe size={13} className="shrink-0 text-zinc-500" />
                <span className="truncate">{t('browser.page.chip', { title: page.title || page.url })}</span>
                {page.truncated ? <span className="shrink-0 text-zinc-400">({t('browser.page.truncated')})</span> : null}
                {onDropPage ? (
                  <button
                    type="button"
                    onClick={() => {
                      onDropPage();
                      refocus();
                    }}
                    title={t('browser.page.remove')}
                    aria-label={t('browser.page.remove')}
                    className="rounded p-0.5 text-zinc-400 hover:bg-zinc-200 hover:text-darkDelegation"
                    data-chat-page-remove
                  >
                    <X size={11} />
                  </button>
                ) : null}
              </span>
            ) : null}
            {files.map((one) => (
              <span key={one.id} className="flex max-w-[16rem] items-center gap-1.5 rounded-lg border border-zinc-200 bg-zinc-50 py-1 pl-2 pr-1 text-[12px] text-zinc-700" data-chat-attachment={one.kind}>
                {one.kind === 'image' ? <ImageIcon size={13} className="shrink-0 text-zinc-500" /> : <FileText size={13} className="shrink-0 text-zinc-500" />}
                <span className="truncate">{one.name}</span>
                <button
                  type="button"
                  onClick={() => setFiles((now) => now.filter((other) => other.id !== one.id))}
                  title={t('chat.attach.remove')}
                  aria-label={t('chat.attach.remove')}
                  className="rounded p-0.5 text-zinc-400 hover:bg-zinc-200 hover:text-darkDelegation"
                >
                  <X size={11} />
                </button>
              </span>
            ))}
            {adding ? (
              <span className="flex items-center gap-1.5 px-1 text-[12px] text-zinc-400">
                <Spinner size={11} />
                {t('chat.attach.adding')}
              </span>
            ) : null}
          </div>
        ) : null}
        <textarea
          ref={field}
          value={draft}
          onChange={(event) => onDraft(event.target.value)}
          onPaste={(event) => {
            // A picture or file pasted is added to the message; words pasted are written as before.
            const pasted = [...event.clipboardData.files];
            if (!pasted.length) return;
            event.preventDefault();
            void addFiles(pasted);
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            if (event.ctrlKey || event.metaKey) void keep();
            else void send();
          }}
          rows={big ? 3 : 1}
          placeholder={t('chat.placeholder')}
          aria-label={t('chat.placeholder')}
          className={`block w-full resize-none bg-transparent px-4 pt-3 text-[14px] leading-relaxed text-darkDelegation outline-none placeholder:text-zinc-400 ${big ? 'min-h-[5.5rem]' : 'min-h-[2.75rem]'}`}
          data-chat-input
        />
        {/* Beside the browser the chat is narrow: what does not fit goes to a second line, where the send button was past the window's edge (26 December). */}
        <div className="flex flex-wrap items-center gap-x-0.5 gap-y-1 px-2 pb-2" data-chat-bar>
          <ChipSelect
            label={t('chat.chip.cli')}
            value={cli ?? ''}
            // A chat written to keeps its tool: its list is that tool alone, and still opens for the sign-ins under it.
            choices={(cliFixed ? clis.filter((one) => one.id === cli) : available).map((one) => ({ value: one.id, name: one.name, dot: one.local ? (one.local === 'up' ? 'on' : 'down') : authDot(auth, one.id) }))}
            onChoose={(value) => onCli(value as CliId)}
            data="cli"
            footer={{ label: t('auth.manage'), run: onAuth }}
          />
          {settings.map((option) => (
            <ChipSelect key={option.id} label={option.name} value={option.current} choices={option.choices} onChoose={(value) => onOption(option.id, value)} data={option.category ?? option.id} disabled={running} />
          ))}
          <div className="ml-auto flex items-center gap-1">
            {usage ? <ContextRing {...usage} /> : null}
            <input
              ref={picker}
              type="file"
              multiple
              hidden
              onChange={(event) => {
                const chosen = [...(event.target.files ?? [])];
                event.target.value = '';
                void addFiles(chosen);
              }}
              data-chat-attach-input
            />
            {onTalk ? (
              <button
                type="button"
                onClick={onTalk}
                disabled={running}
                title={t('voice.start.title')}
                aria-label={t('voice.start')}
                className="flex h-8 items-center gap-1 rounded-full border border-zinc-200 px-2.5 text-[12px] text-zinc-600 transition-opacity hover:border-zinc-400 hover:text-darkDelegation disabled:opacity-25"
                data-voice-start
              >
                <AudioLines size={14} />
                {t('voice.start')}
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => picker.current?.click()}
              disabled={!canAttach || files.length >= 10}
              title={canAttach ? t('chat.attach') : t('chat.attach.unsupported')}
              aria-label={t('chat.attach')}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-zinc-200 text-zinc-600 transition-opacity hover:border-zinc-400 hover:text-darkDelegation disabled:opacity-25"
              data-chat-attach
            >
              <Paperclip size={14} />
            </button>
            <button
              type="button"
              onClick={() => void keep()}
              disabled={!draft.trim() || keeping}
              title={t('chat.inbox.hint')}
              aria-label={t('chat.inbox')}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-zinc-200 text-zinc-600 transition-opacity hover:border-zinc-400 hover:text-darkDelegation disabled:opacity-25"
              data-chat-inbox
            >
              {keeping ? <Spinner size={13} /> : <Inbox size={14} />}
            </button>
            {running ? (
              <button
                type="button"
                onClick={() => {
                  if (!stopping) onStop();
                  setStopping(true);
                  refocus();
                }}
                title={t(stopping ? 'chat.stopping' : 'chat.stop')}
                aria-label={t(stopping ? 'chat.stopping' : 'chat.stop')}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-darkDelegation text-white hover:bg-zinc-700"
                data-chat-stop={stopping ? 'stopping' : 'idle'}
              >
                {stopping ? <Spinner size={12} /> : <Square size={11} fill="currentColor" />}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void send()}
                disabled={!ready || sending || !cli}
                title={t('chat.send')}
                aria-label={t('chat.send')}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-darkDelegation text-white transition-opacity hover:bg-zinc-700 disabled:opacity-25"
                data-chat-send
              >
                <ArrowUp size={15} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
