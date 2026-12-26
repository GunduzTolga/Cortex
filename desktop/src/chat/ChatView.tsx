import { useEffect, useMemo, useRef, useState } from 'react';
import { BookOpen, Download, Globe, Info, PencilLine, Plus, ShieldQuestion, Trash2, Users, X } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';
// Pyn greeting in a new chat: the logo itself; the seal (it, on its paper disc) stays the app's icon.
import face from '../../../tema/ananas/marka/pyn-logo-512.png';
import { PAGE_HELD_CLIS, type ChatSummary, type CliId } from '@shared/chat';
import { messageOf } from '@shared/ipcError';
import type { Key } from '../i18n';
import { useLanguage, useT } from '../i18n/useT';
import { noteFor, useNotes } from '../notes/notesStore';
import { useConfirm, usePrompt } from '../notes/NotesMenus';
import { useApp } from '../store/app';
import { useSetup } from '../store/setup';
import { useMeeting } from '../meeting/meetingStore';
import { VoiceCallDock } from './VoiceCall';
import { useVoiceCall } from './voiceCallStore';
import { useView } from '../store/view';
import { Button, Spinner } from '../ui/ui';
import { BrowserPane } from './BrowserPane';
import { useBrowserPanel } from './browserPanelStore';
import { installFailedKey, toolName } from './AuthDialog';
import { useChat, waitingChats } from './chatStore';
import { closeMemoryNote, memoryNoteClosed, memoryOff } from './memoryNote';
import { Composer } from './Composer';
import { MorningCard } from './MorningCard';
import { spendWords } from './spend';
import { SidePane } from './SidePane';
import { Transcript } from './Transcript';
import { notesOf, turnsOf, usageOf, waitingOn } from './turns';
import { escapeLayers } from '../ui/escapeLayers';

/**
 * Pyn: Cortex's first screen, where the person talks to their own AI. The
 * chats of this vault on the left, newest first; the chat in front in the
 * middle; a new chat is the greeting and the field, and becomes a chat with
 * its first message - none is made before that, and none at start.
 */

const SUGGESTIONS: Key[] = ['chat.suggest.continue', 'chat.suggest.inbox', 'chat.suggest.today'];
/** In the sample vault, questions its notes answer. */
const SAMPLE_SUGGESTIONS: Key[] = ['chat.suggest.sample.opening', 'chat.suggest.sample.prices', 'chat.suggest.sample.machine'];

/** The chats in the groups a person looks for them in: today, yesterday, this week, before. */
function groupsOf(chats: ChatSummary[]): Array<{ label: Key; chats: ChatSummary[] }> {
  const day = new Date();
  day.setHours(0, 0, 0, 0);
  const today = day.getTime();
  const yesterday = today - 86_400_000;
  const week = today - 6 * 86_400_000;
  const groups: Array<{ label: Key; chats: ChatSummary[] }> = [
    { label: 'chat.group.today', chats: [] },
    { label: 'chat.group.yesterday', chats: [] },
    { label: 'chat.group.week', chats: [] },
    { label: 'chat.group.older', chats: [] },
  ];
  for (const chat of chats) groups[chat.updatedAt >= today ? 0 : chat.updatedAt >= yesterday ? 1 : chat.updatedAt >= week ? 2 : 3].chats.push(chat);
  return groups.filter((one) => one.chats.length);
}

function ChatList() {
  const t = useT();
  const language = useLanguage();
  const chats = useChat((state) => state.chats);
  const active = useChat((state) => state.active);
  const open = useChat((state) => state.open);
  const clis = useChat((state) => state.clis);
  const waiting = useChat(useShallow((state) => waitingChats(state.open)));
  const confirm = useConfirm();
  const prompt = usePrompt();
  const groups = useMemo(() => groupsOf(chats), [chats]);
  // A tool no longer offered (a server forgotten) by its own name, never its id ("hermes" was shown; 29 October).
  const cliName = (id: string) => clis?.find((one) => one.id === id)?.name ?? toolName(id, t) ?? id;
  // The hour alone for today's; an older chat says its day too (one 40 days old said only "18:36").
  const time = (at: number) => {
    const when = new Date(at);
    const hour = when.toLocaleTimeString(language, { hour: '2-digit', minute: '2-digit' });
    return when.toDateString() === new Date().toDateString() ? hour : `${when.toLocaleDateString(language, { day: 'numeric', month: 'short' })} ${hour}`;
  };

  const remove = async (chat: ChatSummary) => {
    if (!(await confirm({ title: t('chat.remove.title', { name: chat.title || t('chat.untitled') }), detail: t('chat.remove.detail'), action: t('chat.remove.action') }))) return;
    await useChat.getState().remove(chat.id);
  };
  const rename = async (chat: ChatSummary) => {
    const title = await prompt({ title: t('chat.rename'), label: t('chat.rename.label'), value: chat.title, action: t('chat.rename.action'), check: (value) => (value.trim() ? null : t('chat.rename.empty')) });
    if (title) await useChat.getState().rename(chat.id, title);
  };

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-zinc-100" data-chat-list>
      <div className="flex h-10 shrink-0 items-center border-b border-zinc-100 px-2">
        <button
          type="button"
          onClick={() => void useChat.getState().select(null)}
          className={`flex w-full items-center gap-2 rounded-md px-2 py-1 text-[12px] font-semibold transition-colors ${active === null ? 'bg-zinc-100 text-darkDelegation' : 'text-zinc-500 hover:bg-zinc-50 hover:text-darkDelegation'}`}
          title={`${t('chat.new')} (Ctrl+K)`}
          data-chat-new
        >
          <Plus size={14} />
          {t('chat.new')}
          <span className="ml-auto font-mono text-[10px] font-normal text-zinc-400">Ctrl K</span>
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-4">
        {!chats.length ? <p className="px-2.5 pt-3 text-[11.5px] leading-relaxed text-zinc-400">{t('chat.list.empty')}</p> : null}
        {groups.map((group) => (
          <div key={group.label}>
            <p className="px-2.5 pb-1 pt-3.5 text-[10px] font-semibold uppercase tracking-widest text-zinc-400">{t(group.label)}</p>
            <ul className="space-y-px">
              {group.chats.map((chat) => (
                <li key={chat.id} className="group relative">
                  <button
                    type="button"
                    onClick={() => void useChat.getState().select(chat.id)}
                    className={`w-full rounded-md px-2.5 py-1.5 pr-12 text-left transition-colors ${chat.id === active ? 'bg-zinc-100' : 'hover:bg-zinc-50'}`}
                    data-chat-item={chat.id}
                  >
                    <span className={`flex items-center gap-1.5 truncate text-[13px] ${chat.id === active ? 'font-semibold text-darkDelegation' : 'text-zinc-600'}`}>
                      {/* A chat waiting on the person's leave says so, over its running dot: it does not go on until answered. */}
                      {waiting[chat.id] ? (
                        <ShieldQuestion size={13} className="shrink-0 text-darkDelegation" aria-label={t('chat.waiting.badge')} data-chat-waiting />
                      ) : open[chat.id]?.running ? (
                        <span className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-warn" data-chat-running />
                      ) : null}
                      <span className="truncate">{chat.title || t('chat.untitled')}</span>
                    </span>
                    <span className="flex items-center gap-1 truncate text-[10.5px] text-zinc-400">
                      <span className="truncate">
                        {cliName(chat.cli)} · {time(chat.updatedAt)}
                      </span>
                      {/* Begun from Cortex Browser (shared/browserLink.ts): said, as the chat is otherwise like any other. */}
                      {chat.origin === 'browser' ? (
                        <span className="shrink-0 rounded bg-zinc-100 px-1 text-[9.5px] font-semibold uppercase tracking-wide text-zinc-500" title={t('chat.origin.browser.title')} data-chat-origin="browser">
                          {t('chat.origin.browser')}
                        </span>
                      ) : null}
                      {(() => {
                        // What the chat has cost, at the API's price where the tool tells one (src/chat/spend.ts).
                        const spent = spendWords(chat.spend, language, t);
                        return spent ? (
                          <span className="ml-auto shrink-0 tabular-nums" title={spent.title} data-chat-spend={chat.id}>
                            {spent.short}
                          </span>
                        ) : null;
                      })()}
                    </span>
                  </button>
                  {/* Shown on hover and on keyboard focus: hover only, Tab never reached rename and delete. */}
                  <span className="absolute right-1.5 top-1.5 hidden gap-0.5 group-focus-within:flex group-hover:flex">
                    <button type="button" onClick={() => void rename(chat)} title={t('chat.rename')} aria-label={t('chat.rename')} className="rounded p-1 text-zinc-400 hover:bg-zinc-200 hover:text-darkDelegation">
                      <PencilLine size={12} />
                    </button>
                    <button type="button" onClick={() => void remove(chat)} title={t('chat.remove')} aria-label={t('chat.remove')} className="rounded p-1 text-zinc-400 hover:bg-red-50 hover:text-bad" data-chat-remove>
                      <Trash2 size={12} />
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </aside>
  );
}

/**
 * One line above the field while the chat answers without the vault's memory (memoryNote.ts): the chat went on as if
 * it knew the vault, and nothing said it did not (S8). Gone when the setup is finished, or closed by the person.
 */
function MemoryOffNote({ cli, big }: { cli: CliId | null; big: boolean }) {
  const t = useT();
  const status = useSetup((s) => s.status);
  const [closed, setClosed] = useState(memoryNoteClosed);
  if (closed || !memoryOff(status, cli)) return null;
  return (
    <div className={`mx-auto mb-2 flex w-full max-w-[46rem] items-start gap-1.5 text-[11.5px] text-zinc-500 ${big ? '' : 'px-6'}`} data-chat-notice="memory-off">
      <Info size={13} className="mt-0.5 shrink-0" />
      <span className="min-w-0 flex-1">{t('chat.notice.memoryOff')}</span>
      <button type="button" onClick={() => useApp.getState().openSettings(true, 'cortex')} className="shrink-0 font-semibold text-darkDelegation hover:underline" data-chat-memory-settings>
        {t('chat.notice.memoryOff.open')}
      </button>
      <button
        type="button"
        onClick={() => {
          closeMemoryNote();
          setClosed(true);
        }}
        title={t('chat.notice.dismiss')}
        aria-label={t('chat.notice.dismiss')}
        className="shrink-0 rounded p-0.5 text-zinc-400 hover:text-darkDelegation"
        data-chat-memory-dismiss
      >
        <X size={13} />
      </button>
    </div>
  );
}

export function ChatView({ visible }: { visible: boolean }) {
  const t = useT();
  const sample = useApp((s) => s.vault.sample === true);
  const askFirst = useConfirm();
  const toast = useApp((s) => s.toast);
  const state = useChat();
  const { clis, active, open, cli, drafts, error, auth } = state;
  // Claude Code being installed, from here or from the sign-ins: its installer's window, then its sign-in's (chatStore.ts).
  const installing = state.installing?.id === 'claude' ? state.installing : null;
  const chat = active ? open[active] : null;
  const summary = active ? state.chats.find((one) => one.id === active) : null;
  const turns = useMemo(() => turnsOf(chat?.events ?? []), [chat?.events]);
  const usage = useMemo(() => usageOf(chat?.events ?? []), [chat?.events]);
  const asked = chat?.running ? waitingOn(turns) : null;
  // The notes this chat touched, for the panel beside it: read again when the vault's index is.
  const revision = useNotes((s) => s.revision);
  const touched = useMemo(
    () => notesOf(turns, noteFor, (target, kind) => useNotes.getState().resolve(target, '', kind)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [turns, revision],
  );
  const side = state.side;
  const draftKey = active ?? 'new';
  // The browser beside the chat (src/chat/BrowserPane.tsx): shown, the page takes the room and the chat narrows beside it.
  const browserShown = useBrowserPanel((s) => s.shown);
  const addedPage = useBrowserPanel((s) => s.page);
  // A voice call takes the message field's place; one is offered where the engine's voice typing holds calls.
  const calling = useVoiceCall((s) => s.phase !== 'off');
  // Not in a meeting: one of them has the microphone.
  const inMeeting = useMeeting((s) => Boolean(s.status && ['starting', 'recording', 'paused', 'finishing'].includes(s.status.phase)));
  const canTalk = useSetup((s) => Boolean(s.status?.voice?.installed && s.status.voice.calls)) && !inMeeting;
  const canMeet = useSetup((s) => Boolean(s.status?.voice?.installed && s.status.voice.meets));
  const meetingOff = useMeeting((s) => s.status?.phase === 'off');

  useEffect(() => {
    void useChat.getState().boot();
    // Listened to from the start, not from the first press of its button: Pyn opened a page and no browser was seen (26 December).
    useBrowserPanel.getState().boot();
    // The notes are read for what an answer links to: a link to a note not yet read would show as one not written, and make it.
    if (!useNotes.getState().index) void useNotes.getState().refresh();
  }, []);

  // A new chat in front, or another tool chosen for it: what that tool offers before the first message (Hermes: its
  // sessions to continue; the others: the model and the mode it starts with).
  useEffect(() => {
    if (!active && clis) void useChat.getState().loadOffer();
  }, [active, cli, clis]);

  // Another vault chosen while the window is open: its chats and its notes, not the last one's (they stayed until a restart).
  const vaultSeq = useApp((s) => s.vaultSeq);
  useEffect(() => {
    if (!vaultSeq) return;
    void useChat.getState().vaultChanged();
    void useNotes.getState().refresh();
  }, [vaultSeq]);

  // A refusal from the main process - a CLI gone, a message too long - said once.
  useEffect(() => {
    if (!error) return;
    toast({ tone: 'error', title: t('chat.failed'), detail: error });
    useChat.setState({ error: null });
  }, [error, toast, t]);

  /*
    A card that comes while its chat is not in front - another view, another
    chat - is said once, with the way to it, until it is answered or seen: the
    chat waited on the person with nothing on screen to say so (desktop-ui-m1).
    The badges on Pyn's tab and in the list stay while it waits.
  */
  const waiting = useChat(useShallow((s) => waitingChats(s.open)));
  const seen = useRef(new Set<string>());
  const told = useRef(new Map<string, { chat: string; toast: string }>());
  useEffect(() => {
    const cards = new Set(Object.values(waiting));
    for (const [chatId, card] of Object.entries(waiting)) {
      if (seen.current.has(card)) continue;
      seen.current.add(card);
      if (visible && chatId === active) continue;
      const title = useChat.getState().chats.find((one) => one.id === chatId)?.title || t('chat.untitled');
      const toastId = useApp.getState().toast({
        tone: 'info',
        title: t('chat.waiting.title'),
        detail: t('chat.waiting.detail', { name: title }),
        sticky: true,
        action: {
          label: t('chat.waiting.go'),
          run: () => {
            useView.getState().setView('pyn');
            void useChat.getState().select(chatId);
          },
        },
      });
      told.current.set(card, { chat: chatId, toast: toastId });
    }
    // Answered, ended, or its chat in front now: the notice goes. A card answered is not asked again.
    for (const [card, notice] of told.current) {
      if (cards.has(card) && !(visible && notice.chat === active)) continue;
      useApp.getState().dismissToast(notice.toast);
      told.current.delete(card);
    }
    for (const card of seen.current) if (!cards.has(card)) seen.current.delete(card);
  }, [waiting, visible, active, t]);

  // Ctrl+K: a new chat, while Pyn is in front.
  useEffect(() => {
    if (!visible) return;
    const key = (event: KeyboardEvent) => {
      // Not behind a dialog: with the AI tools window open, the chat behind it was swapped for a new one (29 October).
      if (escapeLayers.modal()) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        void useChat.getState().select(null);
      }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [visible]);

  if (clis === null) {
    return (
      <div className="flex h-full items-center justify-center">
        <Spinner />
      </div>
    );
  }
  const available = clis.filter((one) => one.available);
  const composer = (big: boolean) =>
    calling ? (
      <VoiceCallDock big={big} />
    ) : (
      <Composer
        big={big}
        focusKey={`${draftKey}:${visible}`}
        chatKey={draftKey}
        draft={drafts[draftKey] ?? ''}
        onDraft={(text) => state.setDraft(draftKey, text)}
        onSend={async (text, attachments) => {
          // A page to a tool not held to asking after it goes only when the person, warned, says so (electron/services/chat.ts).
          const tool = summary?.cli ?? cli;
          let unguarded = false;
          if (addedPage && tool && !PAGE_HELD_CLIS.includes(tool)) {
            const name = clis.find((one) => one.id === tool)?.name ?? toolName(tool, t) ?? tool;
            const yes = await askFirst({ title: t('browser.unguarded.title'), detail: t('browser.unguarded.body', { tool: name }), action: t('browser.unguarded.send') });
            if (!yes) return false;
            unguarded = true;
          }
          const sent = await state.send(text, false, attachments, addedPage?.id, unguarded);
          if (sent && addedPage) useBrowserPanel.getState().pageSent();
          return sent;
        }}
        page={addedPage}
        onDropPage={() => useBrowserPanel.getState().dropPage()}
        onStop={() => state.cancel()}
        running={Boolean(chat?.running)}
        clis={clis}
        cli={summary?.cli ?? cli}
        onCli={(id) => state.setCli(id)}
        cliFixed={Boolean(summary)}
        options={chat?.options ?? (summary || state.offeredCli !== cli ? [] : state.offered)}
        onOption={(option, value) => void state.setOption(option, value)}
        usage={usage}
        asked={asked}
        onAnswer={(option) => asked && state.answer(asked.id, option)}
        visible={visible}
        auth={state.auth}
        onAuth={() => state.openAuth(summary?.cli ?? cli ?? undefined)}
        onTalk={canTalk ? () => void useVoiceCall.getState().start() : undefined}
      />
    );

  const corner =
    'flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-paper-2 px-2.5 py-1 text-[11.5px] text-zinc-500 shadow-[0_1px_2px_rgba(27,23,18,0.06)] hover:border-zinc-400 hover:text-darkDelegation';
  return (
    <div className="flex h-full min-h-0" data-chat-view>
      {/* With the browser shown, the page takes the list's room, as in the person's picture: the page wide, the chat beside it. */}
      {browserShown ? <BrowserPane visible={visible} /> : <ChatList />}
      <main className={browserShown ? 'relative flex w-[clamp(22rem,38%,46rem)] shrink-0 flex-col' : 'relative flex min-w-0 flex-1 flex-col'} data-chat-main>
        {!browserShown ? (
          <div className="absolute right-4 top-3 z-10 flex gap-1.5">
            {canMeet && meetingOff && !calling ? (
              <button type="button" onClick={() => useMeeting.getState().ask(true)} title={t('meeting.toggle.title')} className={corner} data-meeting-toggle>
                <Users size={13} />
                {t('meeting.toggle')}
              </button>
            ) : null}
            <button type="button" onClick={() => void useBrowserPanel.getState().show()} title={t('browser.toggle.title')} className={corner} data-browser-toggle>
              <Globe size={13} />
              {t('browser.toggle')}
            </button>
            {chat && !side.open ? (
              <button type="button" onClick={() => state.showSide()} title={t('chat.side.title')} className={corner} data-chat-side-toggle>
                <BookOpen size={13} />
                {t('chat.side.toggle')}
                {touched.length ? <span className="rounded-full bg-zinc-100 px-1.5 text-[10px] font-semibold tabular-nums text-zinc-600">{touched.length}</span> : null}
              </button>
            ) : null}
          </div>
        ) : null}
        {chat ? (
          <>
            {/* Keyed by its chat: another chat opens at its last message and follows its answer, not at the scroll of the one before. */}
            <Transcript key={active} chat={active} turns={turns} running={chat.running} onSignIn={() => summary && state.openAuth(summary.cli)} onRetry={(text) => {
                void state.send(text, true);
                // The button is gone once the message is sent again: the cursor back in the field, as after Send.
                document.querySelector<HTMLTextAreaElement>('[data-chat-input]')?.focus();
              }}
            />
            <MemoryOffNote cli={summary?.cli ?? cli} big={false} />
            {composer(false)}
          </>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-6 py-10" data-chat-empty>
            <div className="w-full max-w-[46rem]">
              <div className="mb-6 flex items-center gap-4">
                <img src={face} alt="" className="h-14 w-14 shrink-0" data-chat-face />
                <div>
                  <h1 className="font-display text-3xl text-darkDelegation">{t('chat.hello')}</h1>
                  <p className="mt-1 text-[13.5px] text-zinc-500">{t('chat.hello.sub')}</p>
                </div>
              </div>
              {available.length ? (
                <>
                  <MemoryOffNote cli={cli} big />
                  {composer(true)}
                  <div className="mt-3 flex flex-wrap gap-2">
                    {(sample ? SAMPLE_SUGGESTIONS : SUGGESTIONS).map((one) => (
                      // A suggestion fills the field, and does not send: the person reads it first.
                      <button
                        key={one}
                        type="button"
                        onClick={() => {
                          state.setDraft('new', t(one));
                          // The field takes the cursor, so Enter sends what was put in it (it stayed on the chip and filled it again).
                          document.querySelector<HTMLTextAreaElement>('[data-chat-input]')?.focus();
                        }}
                        className="rounded-full border border-zinc-200 px-3 py-1 text-[12px] text-zinc-500 transition-colors hover:border-zinc-400 hover:text-darkDelegation"
                        data-chat-suggestion
                      >
                        {t(one)}
                      </button>
                    ))}
                  </div>
                  <MorningCard />
                </>
              ) : (
                <div className="rounded-xl border border-zinc-200 bg-paper-2 px-4 py-3 text-[13px] leading-relaxed text-zinc-600" data-chat-no-cli>
                  {t('chat.noCli', { names: clis.map((one) => one.name).join(', ') })}
                  {/* Every tool installable from here, not Claude Code only: OpenCode could not be had from this screen (1 November). */}
                  <div className="mt-3 flex flex-wrap gap-2" data-chat-install-list>
                    {(auth ?? [])
                      .filter((one) => !one.installed && one.canInstall)
                      .map((one, i) => (
                        <Button
                          key={one.id}
                          tone={i === 0 ? 'primary' : 'ghost'}
                          disabled={Boolean(installing && !installing.failed)}
                          onClick={() => {
                            state.install(one.id).catch((err: unknown) => toast({ tone: 'error', title: t('auth.failed'), detail: messageOf(err) }));
                          }}
                          data-chat-install={one.id}
                        >
                          <Download size={13} />
                          {t('chat.noCli.install', { name: toolName(one.id, t) ?? one.id })}
                        </Button>
                      ))}
                    <Button tone="quiet" onClick={() => state.openAuth()} data-chat-open-auth>
                      {t('chat.noCli.tools')}
                    </Button>
                  </div>
                  {installing ? (
                    <p className={`mt-2 text-[12px] ${installing.failed ? 'text-bad' : 'text-zinc-500'}`} data-chat-install-state={installing.failed ? 'failed' : 'running'}>
                      {t(installing.failed ? installFailedKey(state.auth?.find((one) => one.id === installing.id)?.installEnded) : 'auth.install.waiting', { name: toolName(installing.id, t) ?? installing.id })}
                    </p>
                  ) : null}
                </div>
              )}
            </div>
          </div>
        )}
      </main>
      {chat && side.open && !browserShown ? <SidePane notes={touched} /> : null}
    </div>
  );
}
