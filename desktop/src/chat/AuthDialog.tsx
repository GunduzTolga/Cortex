import { useEffect, useState } from 'react';
import { Check, KeyRound, LogIn, Plus, RefreshCw, Trash2 } from 'lucide-react';
import type { CliAuth, CliId, InstallProgress } from '@shared/chat';
import { messageOf } from '@shared/ipcError';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { Button, Modal, Spinner, inputClass } from '../ui/ui';
import { useChat } from './chatStore';
import { HermesSection } from './HermesSection';

/**
 * Signing in to the AI tools Pyn talks through (electron/services/auth.ts):
 * each tool, whether it is signed in as it says itself, its own sign-in a
 * click away in a window of its own, and a key where the tool takes one. A
 * key is typed here and goes to the main process; it is never shown again,
 * only whether one is kept.
 */

export const TOOL_NAMES: Record<string, string> = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode', gemini: 'Gemini CLI', qwen: 'Qwen Code', lmstudio: 'LM Studio', ollama: 'Ollama' };
/** A tool by its own name; the server's Pyn by its name in the language shown (electron/services/hermesChat.ts, hermesName). */
export const toolName = (id: string, t: ReturnType<typeof useT>): string | undefined => (id === 'hermes' ? t('auth.tool.hermes') : TOOL_NAMES[id]);
const NOTES: Record<string, Key> = {
  claude: 'auth.note.claude',
  codex: 'auth.note.codex',
  opencode: 'auth.note.opencode',
  gemini: 'auth.note.gemini',
  qwen: 'auth.note.qwen',
  lmstudio: 'auth.note.lmstudio',
  ollama: 'auth.note.ollama',
};

/**
 * A sign-in still going on after this long is not the usual minute in the browser: what to do is said under it (K2:
 * the browser that never opened, or an account the tool does not take, left "Giriş sürüyor" turning for ten minutes).
 */
export const LOGIN_SLOW_AFTER = 75_000;

/** What only this tool's sign-in needs said: Claude Code asks for a paid plan, which a sign-in that will not finish may be for want of. */
const PLAN_NOTES: Partial<Record<CliId, Key>> = { claude: 'auth.login.plan.claude' };
export function PlanNote({ tool }: { tool: CliId }) {
  const t = useT();
  const key = PLAN_NOTES[tool];
  return key ? (
    <span className="mt-0.5 block text-[11.5px] font-normal leading-relaxed text-zinc-600" data-auth-plan-note={tool}>
      {t(key)}
    </span>
  ) : null;
}

/** What a sign-in going on for too long says: try again, or give up and sign in from a terminal; and the plan its tool asks for. */
export function LoginSlow({ tool, after = LOGIN_SLOW_AFTER }: { tool: CliId; after?: number }) {
  const t = useT();
  const [slow, setSlow] = useState(after <= 0);
  useEffect(() => {
    if (after <= 0) return;
    const timer = window.setTimeout(() => setSlow(true), after);
    return () => window.clearTimeout(timer);
  }, [after]);
  return slow ? (
    <>
      <span className="mt-1 block text-[11.5px] font-normal leading-relaxed text-darkDelegation" data-auth-login-slow>
        {t('auth.login.slow')}
      </span>
      <PlanNote tool={tool} />
    </>
  ) : null;
}

/** Why an install from here ended without its tool (CliAuth.installEnded), as a sentence that says what to do; `{name}` is the tool. */
export const installFailedKey = (ended: CliAuth['installEnded']): Key =>
  ended === 'network' ? 'onboarding.tools.installFailed.network' : ended === 'blocked' ? 'onboarding.tools.installFailed.blocked' : ended === 'timeout' ? 'onboarding.tools.installFailed.timeout' : 'onboarding.tools.installFailed';

const megabytes = (bytes: number) => Math.round(bytes / (1024 * 1024));

/** A download's progress as words: its percent and megabytes where the server said how long it is, else the megabytes come so far. */
export function progressWords(progress: InstallProgress | null): { key: Key; values: Record<string, number> } | null {
  if (!progress || progress.got <= 0) return null;
  if (!progress.total || progress.total < progress.got) return { key: 'onboarding.tools.install.progressSome', values: { got: megabytes(progress.got) } };
  return { key: 'onboarding.tools.install.progress', values: { percent: Math.floor((progress.got / progress.total) * 100), got: megabytes(progress.got), total: megabytes(progress.total) } };
}

/**
 * How far the download of a tool Cortex is installing has come, asked of the main process every second while it is
 * shown (K4: "Kuruluyor" stood still for however long 170 MB took). Nothing for Claude Code, whose installer shows its
 * own progress in its console.
 */
export function InstallProgressLine({ tool }: { tool: CliId }) {
  const t = useT();
  const [progress, setProgress] = useState<InstallProgress | null>(null);
  useEffect(() => {
    let shown = true;
    const ask = () => void window.cortex.chat.installProgress(tool).then((now) => shown && setProgress(now), () => undefined);
    ask();
    const timer = window.setInterval(ask, 1000);
    return () => {
      shown = false;
      window.clearInterval(timer);
    };
  }, [tool]);
  const words = progressWords(progress);
  return words ? (
    <span className="mt-0.5 block text-[11.5px] tabular-nums text-zinc-500" data-install-progress={tool}>
      {t(words.key, words.values)}
    </span>
  ) : null;
}

/**
 * An AI tool added to Cortex: installed and offered in the chat. One that is not - not installed, or signed in only in a
 * terminal and never added here (Codex, 1 November), or removed - has only "Ekle" (2 November).
 */
const addedOf = (tool: CliAuth): boolean => tool.installed && (Boolean(tool.local) || tool.chosen !== false);

/**
 * What the tool says of its own saved sign-in, for a tool added to Cortex; one a chat was just refused for is said to be
 * refused, whatever the tool says. One not added is said to be so, whatever sign-in it keeps.
 */
function Status({ tool, refused }: { tool: CliAuth; refused: boolean }) {
  const t = useT();
  const [words, colours]: [Key, string] = tool.local
    ? !tool.installed
      ? ['auth.status.missing', 'bg-zinc-100 text-zinc-400']
      : tool.signedIn
        ? ['auth.status.running', 'bg-good/15 text-good']
        : ['auth.status.off', 'bg-bad/10 text-bad']
    : !addedOf(tool)
      ? tool.installed || tool.canInstall
        ? ['auth.status.notAdded', 'bg-zinc-100 text-zinc-500']
        : ['auth.status.missing', 'bg-zinc-100 text-zinc-400']
      : refused && tool.signedIn !== false
          ? ['auth.status.refused', 'bg-bad/10 text-bad']
          : tool.signedIn === true
            ? ['auth.status.in', 'bg-good text-white']
            : tool.signedIn === false
              ? ['auth.status.out', 'bg-gold/25 text-darkDelegation']
              : ['auth.status.unknown', 'bg-zinc-100 text-zinc-500'];
  const signed = words === 'auth.status.in';
  return (
    <span className={`flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${colours}`} data-auth-status={words}>
      {signed ? <Check size={11} strokeWidth={3} /> : null}
      {t(words)}
    </span>
  );
}

/** What "Ekle" does for this tool, said before it is pressed. */
function addNote(tool: CliAuth): Key {
  if (tool.old) return 'auth.add.note.old';
  if (tool.installed && tool.signedIn) return 'auth.add.note.signedIn';
  const keyOnly = tool.id === 'opencode' || tool.id === 'gemini' || tool.id === 'qwen';
  if (!tool.installed) return keyOnly ? 'auth.add.note.installKey' : 'auth.add.note.install';
  return keyOnly ? 'auth.add.note.key' : 'auth.add.note.login';
}

function ToolRow({ tool, focused, refused }: { tool: CliAuth; focused: boolean; refused: boolean }) {
  const t = useT();
  const name = toolName(tool.id, t) ?? tool.id;
  const toast = useApp((s) => s.toast);
  // Opened for this tool (a chat's "Giriş yap", the first-run screen) where a key is its only way in: its field is open.
  const [keying, setKeying] = useState(focused && !tool.canLogin && tool.key === 'cortex');
  const [key, setKey] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [busy, setBusy] = useState(false);
  // "Sil" asked for: what goes with it said, and asked once more.
  const [removing, setRemoving] = useState<'ask' | 'running' | null>(null);
  const [adding, setAdding] = useState(false);
  // Its sign-in's window open. Its installer's is the window's (chatStore.ts), so the empty chat and this row say the same.
  const [signingIn, setSigningIn] = useState(false);
  const installing = useChat((state) => (state.installing?.id === tool.id ? state.installing : null));
  const failed = (err: unknown) => toast({ tone: 'error', title: t('auth.failed'), detail: messageOf(err) });

  // The sign-in's window closed, or the tool says it is signed in: "finish signing in" is no longer what goes on.
  // Only its own: another tool's sign-in ending left this one's still going on (as on the first-run screen, 30 October).
  useEffect(() => {
    if (!signingIn) return;
    return window.cortex.on.authChanged((cli) => {
      if (cli === tool.id) setSigningIn(false);
    });
  }, [signingIn, tool.id]);
  useEffect(() => {
    if (tool.signedIn) setSigningIn(false);
  }, [tool.signedIn]);

  const login = async () => {
    try {
      await window.cortex.chat.login(tool.id);
      setSigningIn(true);
    } catch (err) {
      failed(err);
    }
  };
  // "Vazgeç" while its sign-in goes on: its hidden console ended; how to sign in from a terminal is said after.
  const cancelLogin = async () => {
    setSigningIn(false);
    try {
      await window.cortex.chat.cancelLogin(tool.id);
    } catch (err) {
      failed(err);
    }
    void useChat.getState().loadAuth();
  };
  // "Ekle": installed where it is not (the window's own install, so the empty chat says the same), added to the chat,
  // its sign-in opened where it is not signed in; a tool that only takes a key has its key asked here after.
  const add = async () => {
    setAdding(true);
    try {
      let auth: CliAuth[];
      // Not installed: its install chooses it and opens its sign-in once it is in place (Claude Code's installer runs
      // in a console of its own and is not waited on); asked once, not twice.
      if (!tool.installed) {
        await useChat.getState().install(tool.id);
        auth = await window.cortex.chat.auth();
      } else auth = await window.cortex.chat.addTool(tool.id);
      useChat.setState({ auth });
      void useChat.getState().refreshClis();
      const now = auth.find((one) => one.id === tool.id);
      if (now?.key === 'cortex' && !now.canLogin && !now.signedIn) setKeying(true);
      else if (now?.canLogin && !now.signedIn) setSigningIn(true);
    } catch (err) {
      failed(err);
    }
    setAdding(false);
  };
  const remove = async () => {
    setRemoving('running');
    try {
      useChat.setState({ auth: await window.cortex.chat.removeTool(tool.id) });
      void useChat.getState().refreshClis();
      setKeying(false);
      setSigningIn(false);
      toast({ tone: 'success', title: t('auth.removed', { name }) });
    } catch (err) {
      failed(err);
      void useChat.getState().loadAuth();
    }
    setRemoving(null);
  };
  const save = async () => {
    if (!key.trim()) return;
    setBusy(true);
    try {
      const auth = await window.cortex.chat.setKey(tool.id, key.trim(), tool.baseUrl && baseUrl.trim() ? baseUrl.trim() : undefined);
      useChat.setState({ auth });
      setKey('');
      setBaseUrl('');
      setKeying(false);
      toast({ tone: 'success', title: t('auth.key.saved', { name }) });
    } catch (err) {
      failed(err);
    }
    setBusy(false);
  };
  const added = addedOf(tool);
  const busyInstalling = Boolean(installing && !installing.failed);

  return (
    <li className={`rounded-xl border px-4 py-3 ${focused ? 'border-darkDelegation/40 bg-paper-2' : 'border-zinc-100'}`} data-auth-tool={tool.id}>
      <div className="flex items-center gap-2">
        <p className="flex-1 text-[13.5px] font-semibold text-darkDelegation">{name}</p>
        <Status tool={tool} refused={refused} />
      </div>
      {tool.detail ? <p className="mt-0.5 truncate text-[11.5px] text-zinc-500" data-auth-detail>{tool.detail}</p> : null}
      {tool.local?.models ? (
        <p className="mt-0.5 truncate text-[11.5px] text-zinc-500" data-auth-detail>
          {tool.local.loaded.length ? t('auth.local.loaded', { count: tool.local.models, loaded: tool.local.loaded.join(', ') }) : t('auth.local.none', { count: tool.local.models })}
        </p>
      ) : null}
      {tool.local?.shortContext ? <p className="mt-1 text-[11.5px] font-semibold text-bad" data-auth-short>{t('auth.local.short', { tokens: tool.local.shortContext })}</p> : null}
      {refused && tool.signedIn && added ? <p className="mt-1 text-[11.5px] font-semibold text-bad" data-auth-expired>{t('auth.expired')}</p> : null}
      {tool.strayKey && added ? <p className="mt-1 text-[11.5px] leading-relaxed text-darkDelegation" data-auth-stray-key>{t('auth.strayKey', { variable: tool.strayKey })}</p> : null}
      {tool.terminal?.length && added ? <p className="mt-1 text-[11.5px] leading-relaxed text-zinc-600" data-auth-terminal>{t('auth.terminal')}</p> : null}
      {!tool.local && !added && (tool.installed || tool.canInstall || tool.old) ? (
        <p className="mt-1 text-[11.5px] text-zinc-600" data-auth-not-added>
          {t(addNote(tool), { name, version: tool.old ?? '' })}
        </p>
      ) : null}
      <p className="mt-1.5 text-[11.5px] leading-relaxed text-zinc-400">{t(NOTES[tool.id])}</p>
      {!tool.local && !added && (tool.installed || tool.canInstall) ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <Button tone="primary" onClick={() => void add()} disabled={adding || busyInstalling} data-auth-add>
            {adding ? <Spinner size={12} /> : <Plus size={13} />}
            {t('auth.add')}
          </Button>
        </div>
      ) : null}
      {added ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          {/* Always there for a tool added: signed in or not, its sign-in is opened again from scratch (2 November). */}
          {tool.canLogin ? (
            <Button tone={tool.signedIn ? 'ghost' : 'primary'} onClick={() => void login()} data-auth-login>
              <LogIn size={13} />
              {t(tool.signedIn ? 'auth.login.again' : 'auth.login')}
            </Button>
          ) : null}
          {tool.key ? (
            <Button tone={tool.signedIn || tool.canLogin ? 'ghost' : 'primary'} onClick={() => setKeying(!keying)} data-auth-key>
              <KeyRound size={13} />
              {t('auth.key')}
            </Button>
          ) : null}
          {!tool.local ? (
            <Button tone="quiet" className="text-bad" onClick={() => setRemoving('ask')} disabled={removing !== null} data-auth-remove>
              <Trash2 size={13} />
              {t('auth.remove')}
            </Button>
          ) : null}
        </div>
      ) : null}
      {removing ? (
        <div className="mt-2.5 rounded-lg border border-bad/30 bg-bad/5 px-3 py-2.5" data-auth-remove-ask>
          <p className="text-[12px] font-semibold text-darkDelegation">{t('auth.remove.ask', { name })}</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11.5px] leading-relaxed text-zinc-600">
            <li>{t(tool.canLogin ? 'auth.remove.signOut' : 'auth.remove.key')}</li>
            <li>{t('auth.remove.chat')}</li>
            <li>{t(tool.own ? 'auth.remove.files' : 'auth.remove.stays')}</li>
          </ul>
          <p className="mt-1 text-[11.5px] text-zinc-500">{t('auth.remove.after')}</p>
          <div className="mt-2 flex gap-1.5">
            <Button tone="danger" onClick={() => void remove()} disabled={removing === 'running'} data-auth-remove-confirm>
              {removing === 'running' ? <Spinner size={12} /> : <Trash2 size={13} />}
              {t('auth.remove')}
            </Button>
            <Button tone="quiet" onClick={() => setRemoving(null)} disabled={removing === 'running'}>
              {t('auth.cancel')}
            </Button>
          </div>
        </div>
      ) : null}
      {installing && !tool.installed ? (
        <p className={`mt-2 text-[11.5px] ${installing.failed ? 'text-bad' : 'text-zinc-500'}`} data-auth-install-state={installing.failed ? 'failed' : 'running'}>
          {t(installing.failed ? installFailedKey(tool.installEnded) : 'auth.install.waiting', { name: TOOL_NAMES[tool.id] ?? tool.id })}
          {installing.failed ? null : <InstallProgressLine tool={tool.id} />}
        </p>
      ) : signingIn ? (
        <div className="mt-2 text-[11.5px] text-zinc-500" data-auth-login-waiting>
          <p>{t('auth.login.waiting')}</p>
          <LoginSlow tool={tool.id} />
          <Button tone="quiet" className="mt-1.5 h-7" onClick={() => void cancelLogin()} data-auth-login-cancel>
            {t('auth.cancel')}
          </Button>
        </div>
      ) : tool.loginEnded && tool.signedIn !== true ? (
        <LoginEnded ended={tool.loginEnded} tool={tool.id} onRetry={() => void login()} />
      ) : null}
      {keying ? (
        <form
          className="mt-2.5 space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <input type="password" autoComplete="off" spellCheck={false} value={key} onChange={(event) => setKey(event.target.value)} placeholder={t('auth.key.placeholder')} aria-label={t('auth.key')} className={inputClass} data-auth-key-input autoFocus />
          {tool.baseUrl ? <input type="url" autoComplete="off" spellCheck={false} value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://…/v1" aria-label={t('auth.key.baseUrl')} className={inputClass} /> : null}
          <p className="text-[11px] leading-relaxed text-zinc-400">{t(tool.key === 'cli' ? 'auth.key.cli' : 'auth.key.cortex')}</p>
          <div className="flex gap-1.5">
            <Button tone="primary" type="submit" disabled={busy || !key.trim()} data-auth-key-save>
              {busy ? <Spinner size={12} /> : null}
              {t('auth.key.save')}
            </Button>
            <Button tone="quiet" onClick={() => setKeying(false)}>
              {t('auth.cancel')}
            </Button>
          </div>
        </form>
      ) : null}
    </li>
  );
}

/**
 * How the last sign-in from here ended without signing in, and what to do: again, or in a terminal where the browser
 * could not be opened from here (its address is pasted by hand). Shown in the AI tools window and on the first-run screen.
 */
export function LoginEnded({ ended, tool, onRetry }: { ended: NonNullable<CliAuth['loginEnded']>; tool?: CliId; onRetry?: () => void }) {
  // Here a Refresh button; on the first-run screen the status is read again when the person comes back to the window.
  const t = useT();
  return (
    <div className="mt-2 rounded-lg bg-bad/5 px-2.5 py-2 text-[11.5px] leading-relaxed" data-auth-login-ended={ended.end}>
      <p className="font-semibold text-bad">{t(`auth.login.ended.${ended.end}`, { code: ended.code ?? '' })}</p>
      <p className="mt-0.5 text-zinc-600">{t(onRetry ? 'auth.login.ended.hint' : 'onboarding.tools.ended.hint', { command: ended.command })}</p>
      {/* The ten minutes can go by on an account the tool does not take: said, where the tool asks for a plan (K2). */}
      {tool ? <PlanNote tool={tool} /> : null}
      {onRetry ? (
        <Button tone="quiet" className="mt-1.5 h-7" onClick={onRetry} data-auth-login-retry>
          <LogIn size={12} />
          {t('auth.login.retry')}
        </Button>
      ) : null}
    </div>
  );
}

export function AuthDialog() {
  const t = useT();
  const open = useChat((state) => state.authOpen);
  const auth = useChat((state) => state.auth);
  const failed = useChat((state) => state.authFailed);
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    setRefreshing(true);
    await useChat.getState().loadAuth();
    setRefreshing(false);
  };
  return (
    <Modal
      open={open !== null}
      title={t('auth.title')}
      onClose={() => useChat.getState().closeAuth()}
      width="max-w-xl"
      footer={
        <Button tone="ghost" onClick={() => void refresh()} disabled={refreshing}>
          <RefreshCw size={13} className={refreshing ? 'animate-spin' : ''} />
          {t('auth.refresh')}
        </Button>
      }
    >
      <p className="mb-3 text-[12.5px] leading-relaxed text-zinc-500">{t('auth.intro')}</p>
      {auth === null ? (
        <div className="flex justify-center py-8">
          <Spinner />
        </div>
      ) : (
        <ul className="space-y-2" data-auth-list>
          {auth.map((tool) => (
            <ToolRow key={tool.id} tool={tool} focused={open === tool.id} refused={failed.includes(tool.id)} />
          ))}
          <HermesSection focused={open === 'hermes'} />
        </ul>
      )}
    </Modal>
  );
}

/** For the tool chip: a tool's sign-in as a dot - signed in, not, or not known. */
export function authDot(auth: CliAuth[] | null, id: CliId): 'on' | 'off' | null {
  const tool = auth?.find((one) => one.id === id);
  if (!tool || !tool.installed || tool.signedIn === null) return null;
  return tool.signedIn ? 'on' : 'off';
}
