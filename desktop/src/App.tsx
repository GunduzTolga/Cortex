import { useEffect } from 'react';
import type { AppUpdate } from '@shared/api';
import { appLanguage } from '@shared/language';
import { engineAction } from '@shared/setup';
import { BookOpen, Building2, FolderKanban, FolderOpen, MessageCircle, Network, Settings, Undo2 } from 'lucide-react';
import logo from '../../tema/ananas/marka/pyn-logo-512.png';
import smallLogo from '../../tema/ananas/marka/pyn-logo-96.png';
import { translate, type Key } from './i18n';
import { useT } from './i18n/useT';
import { AuthDialog } from './chat/AuthDialog';
import { ChatView } from './chat/ChatView';
import { useChat, waitingChats } from './chat/chatStore';
import { MeetingBar } from './meeting/MeetingBar';
import { MeetingReview } from './meeting/MeetingReview';
import { MeetingStart } from './meeting/MeetingStart';
import { NotesView } from './notes/NotesView';
import { ProjectsView } from './projects/ProjectsView';
import { GraphView } from './notes/GraphView';
import { OfficeView } from './office/OfficeView';
import { Onboarding } from './onboarding/Onboarding';
import { NotesDialogs } from './notes/NotesMenus';
import { useNotes } from './notes/notesStore';
import { leaveOpenNotes } from './notes/openNotes';
import { refusal, useApp } from './store/app';
import { useConsent } from './store/consent';
import { useSetup } from './store/setup';
import { useView, type View } from './store/view';
import { LanguageSwitch } from './ui/LanguageSwitch';
import { SettingsDialog } from './ui/SettingsDialog';
import { BrowserLinkAsk } from './ui/BrowserLinkAsk';
import { MicConsent } from './ui/MicConsent';
import { RenderGuard } from './ui/RenderGuard';
import { escapeLayers } from './ui/escapeLayers';
import { PlanPill } from './ui/SetupParts';
import { Toasts } from './ui/Toasts';
import { Button, Spinner } from './ui/ui';
import { retryKeptAside } from './notes/NotePane';

/**
 * The window: the first-run screen until it has been gone through once
 * (src/onboarding/), the vault chosen, then its views - Pyn, where the person
 * talks to their own AI (src/chat/), first; the notes (src/notes/); the vault
 * as a graph - each drawn from the first time it is shown and kept after
 * (src/store/view.ts), so the graph is not laid out again at every switch.
 */

/** The window, inside the guard that says so when drawing it throws (src/ui/RenderGuard.tsx): a blank page before. */
export function App() {
  return (
    <RenderGuard beforeReload={leaveOpenNotes}>
      <AppWindow />
    </RenderGuard>
  );
}

function AppWindow() {
  const t = useT();
  const ready = useApp((s) => s.ready);
  const bootError = useApp((s) => s.bootError);
  const vault = useApp((s) => s.vault);
  const unreadable = useApp((s) => s.settingsUnreadable);
  const nameIcons = useApp((s) => s.settings.nameIcons);
  const theme = useApp((s) => s.settings.theme);
  const onboarded = useApp((s) => s.settings.onboarded);

  useEffect(() => {
    void useApp.getState().boot();
  }, []);
  // Text typed while the vault's folder was gone, written beside its note once the vault is back (src/notes/NotePane.tsx).
  useEffect(() => {
    if (vault.vault && !vault.missing) void retryKeptAside();
  }, [vault]);

  // The notification-area icon's "Ayarlar": the window comes back on its settings.
  // Only where the settings are: asked on the welcome screen or the first-run screen, the request was kept and the
  // settings opened by themselves once a vault was chosen; asked over a question (the microphone's), they opened
  // under it (29 October). 30 October: the screen of a vault gone missing has its settings, and they open there; asked
  // while the page still loads (a reload, the window made again, a start hidden at sign-in), it is asked again once
  // the page knows its vault, where before it was dropped.
  useEffect(() => {
    const open = () => {
      const { vault: kept, settings, ready } = useApp.getState();
      if (!ready) {
        const stop = useApp.subscribe((state) => {
          if (!state.ready) return;
          stop();
          open();
        });
        return;
      }
      if (!kept.vault || !settings.onboarded || escapeLayers.modal()) return;
      useApp.getState().openSettings(true);
    };
    return window.cortex.on.openSettings(open);
  }, []);
  // Its "listen all the time", not allowed yet: asked here, where it is explained (src/ui/MicConsent.tsx).
  useEffect(() => window.cortex.on.askWake(() => void useSetup.getState().voice({ wake: true })), []);
  // The window going for good: the note open saves what it holds first, or keeps it aside (src/notes/openNotes.ts).
  useEffect(() => window.cortex.on.flush(() => leaveOpenNotes()), []);
  // A newer Cortex downloaded (electron/services/updater.ts): said once, until it is closed or installed; one that came
  // before this window was there is asked for.
  useEffect(() => {
    let told = '';
    const tell = (update: AppUpdate | null) => {
      if (!update || update.version === told) return;
      told = update.version;
      // Read at the time it is said, in the language chosen then: this runs outside a render.
      const tr = (key: Key, values?: Record<string, string>) => translate(appLanguage(useApp.getState().settings.language), key, values);
      void useApp.getState().toast({
        tone: 'info',
        title: tr('app.update.title', { version: update.version }),
        detail: tr('app.update.detail'),
        sticky: true,
        action: {
          label: tr('app.update.restart'),
          run: () =>
            void window.cortex.update.install().then((answer) => {
              if (answer.reason === 'busy') void useApp.getState().toast({ tone: 'info', title: 'Cortex', detail: tr('app.update.busy') });
            }),
        },
      });
    };
    void window.cortex.update.ready().then(tell, () => undefined);
    return window.cortex.on.update(tell);
  }, []);
  // A word from work done in the background (yakala moved to the vault chosen): a failure stays until it is closed.
  useEffect(() => window.cortex.on.notice((word) => void useApp.getState().toast({ ...word, sticky: word.tone === 'error' })), []);

  // Light or dark on the page itself (src/index.css, `:root[data-theme='dark']`): the system's, followed as it changes,
  // or the one chosen. The main process turns the frame (electron/services/theme.ts); the page does not wait on it to
  // reach prefers-color-scheme, which a hidden or offscreen window was not given (the dark pictures came out light).
  useEffect(() => {
    const query = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      document.documentElement.dataset.theme = theme === 'dark' || (theme === 'system' && query.matches) ? 'dark' : 'light';
    };
    apply();
    query.addEventListener('change', apply);
    return () => query.removeEventListener('change', apply);
  }, [theme]);

  // The notes are named as the settings say, wherever they are shown (src/notes/notesStore.ts).
  useEffect(() => useNotes.getState().setNameIcons(nameIcons), [nameIcons]);

  // A settings file that would not be read is said once, and stays until it is closed.
  useEffect(() => {
    if (unreadable) useApp.getState().toast({ tone: 'error', title: 'Cortex', detail: t(unreadable === 'copied' ? 'app.settings.copied' : 'app.settings.left'), sticky: true });
    // Once per start: the language changing is not news.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unreadable]);

  return (
    <>
      {bootError ? (
        <p className="p-8 text-[13px] text-bad">{refusal(bootError)}</p>
      ) : !ready ? (
        <div className="flex h-full items-center justify-center">
          <Spinner label={t('app.loading')} />
        </div>
      ) : !onboarded ? (
        <Onboarding />
      ) : !vault.vault ? (
        <Welcome />
      ) : (
        <VaultScreen name={vault.vault.name} missing={vault.missing} />
      )}
      {/* The confirmations, prompts and menus every view asks with. */}
      <NotesDialogs />
      <MicConsent />
      <BrowserLinkAsk />
      <Toasts />
    </>
  );
}

/** The first opening: what the app is, and the vault to choose. The folder comes through the system's dialog, in the main process. */
function Welcome() {
  const t = useT();
  return (
    <div className="relative flex h-full items-center justify-center p-8" data-welcome>
      <div className="absolute right-4 top-3">
        <LanguageSwitch />
      </div>
      <div className="flex max-w-xl items-center gap-8">
        <img src={logo} alt="" className="kg-logo h-32 w-32 shrink-0" data-welcome-logo />
        <div>
          <h1 className="font-display text-4xl text-darkDelegation">Cortex</h1>
          <p className="mt-2 text-[15px] text-zinc-700">{t('welcome.tagline')}</p>
          <p className="mt-3 text-[13px] leading-relaxed text-zinc-600">{t('welcome.intro')}</p>
          <Button tone="primary" className="mt-5" onClick={() => void useApp.getState().chooseVault(t('app.vault.failed'))} data-welcome-choose>
            <FolderOpen size={14} />
            {t('welcome.choose')}
          </Button>
        </div>
      </div>
    </div>
  );
}

function VaultScreen({ name, missing }: { name: string; missing: boolean }) {
  const t = useT();
  const sample = useApp((state) => state.vault.sample === true);
  const view = useView((state) => state.view);
  const shown = useView((state) => state.shown);
  const setView = useView((state) => state.setView);
  const choose = () => void useApp.getState().chooseVault(t('app.vault.failed'));

  // An older Cortex in the vault than the one the app brought, a stale one or the predecessor's: said once, with the button that mends it.
  const updatable = useSetup((s) => {
    const action = engineAction(s.status?.engine);
    return action !== null && action !== 'install';
  });
  const vaultSeq = useApp((s) => s.vaultSeq);
  useEffect(() => {
    // The vault bound to where it is now (moved, renamed, copied): in the background; a failure said once, and the app goes on.
    void window.cortex.setup
      .settle()
      .then((failure) => {
        if (failure) useApp.getState().toast({ tone: 'error', title: t('setup.settle.failed'), detail: failure, sticky: true });
      })
      .catch(() => undefined);
    void (async () => {
      await useSetup.getState().refresh();
      // Listening all the time found on without leave given here (set up before Cortex asked): it does not listen until allowed.
      if (useSetup.getState().status?.voice?.wake && !useApp.getState().settings.wakeConsent) {
        if (await useConsent.getState().ask('wakeFound')) await useApp.getState().setSettings({ wakeConsent: true });
        else await useSetup.getState().voice({ wake: false });
      }
      const engine = useSetup.getState().status?.engine;
      const action = engineAction(engine);
      if (!engine?.installed || !engine.bundled || !action || action === 'install') return;
      const values = { installed: engine.installed, bundled: engine.bundled };
      // The vault's engine behind the app's own (a new version installed): brought up to it by itself, as the app was.
      // Asked, it read as a second update of what had just been installed (1 November: "zaten 42 kurdum"). Said only
      // if it fails, with the button to try again; a predecessor's engine is still asked about, as moving it is a choice.
      if (action === 'update' || action === 'refresh') {
        if (useSetup.getState().status?.job) return;
        await useSetup.getState().run('engine');
        const failed = useSetup.getState().error;
        if (failed?.job !== 'engine') return;
        useApp.getState().toast({
          tone: 'error',
          title: t('setup.update.autoFailed', values),
          detail: failed.text,
          sticky: true,
          action: { label: t('setup.update.action'), run: () => void useSetup.getState().run('engine') },
        });
        return;
      }
      useApp.getState().toast({
        tone: 'info',
        title: t('setup.update.migrateTitle', values),
        detail: t('setup.update.migrateDetail', values),
        sticky: true,
        action: { label: t('setup.update.migrateAction'), run: () => void useSetup.getState().run('engine') },
      });
    })();
    // Once per vault opened: chosen again counts, the same folder name or not.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, vaultSeq]);

  // A vault gone from disk is said when the window comes back to it too, not only at the start.
  useEffect(() => {
    const back = () => void useApp.getState().refreshVault();
    window.addEventListener('focus', back);
    return () => window.removeEventListener('focus', back);
  }, []);

  /*
    The vault's notes are read again here, whichever view is in front: when they
    change on disk, when the window comes back (where the platform cannot watch
    the vault), and when a turn of Pyn's ends (it may have written some). Only
    the notes screen did, and only while it was in front, so the chat's panel,
    the links in its answers, the graph and the office showed the vault as it
    was until the notes were opened (desktop-ui-7). A change on disk asks only
    about what changed (electron/services/vaultNotes.ts), which is cheap; coming
    back to the window walks the folders again, as every reading did before 1.0.62.
    Read at the start too, where none is yet: with the graph or the office in
    front from the last run, nothing else read it, and they showed no notes.
  */
  useEffect(() => {
    if (missing) return;
    const again = () => void useNotes.getState().refresh();
    // The window come back to: another program may have written a moment ago, before the watcher said so.
    const back = () => void useNotes.getState().refresh(true);
    if (!useNotes.getState().index) again();
    const stop = window.cortex.on.notesChanged(again);
    window.addEventListener('focus', back);
    return () => {
      stop();
      window.removeEventListener('focus', back);
    };
  }, [missing]);
  const turnsEnded = useChat((s) => s.turnsEnded);
  useEffect(() => {
    if (turnsEnded && !missing) void useNotes.getState().refresh();
    // A turn ended, not the vault found again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turnsEnded]);
  // Pyn waiting on the person for a step, seen from any view: a mark on its tab (src/chat/ChatView.tsx says it once more).
  const waiting = useChat((s) => Object.keys(waitingChats(s.open)).length > 0);

  // Ctrl+, opens the settings, as in most desktop apps.
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key === ',') {
        event.preventDefault();
        // Not over another dialog or question: over the microphone's, the settings opened beneath it and a click on
        // its "Allow" went through to a settings switch behind (29 October).
        if (escapeLayers.modal()) return;
        useApp.getState().openSettings(true);
      }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, []);

  const views: Array<[View, React.ReactNode, Key]> = [
    ['pyn', <MessageCircle key="pyn" size={13} />, 'app.view.pyn'],
    ['projects', <FolderKanban key="projects" size={13} />, 'app.view.projects'],
    ['notes', <BookOpen key="notes" size={13} />, 'app.view.notes'],
    ['graph', <Network key="graph" size={13} />, 'app.view.graph'],
    ['office', <Building2 key="office" size={13} />, 'app.view.office'],
  ];

  return (
    <div className="flex h-full min-h-0 flex-col bg-white" data-vault-screen>
      <div className="flex h-10 shrink-0 items-center gap-1 border-b border-zinc-100 px-3" role="group" aria-label={t('app.view')}>
        <img src={smallLogo} alt="" className="kg-logo mr-2 h-6 w-6" />
        {views.map(([one, icon, words]) => (
          <button
            key={one}
            type="button"
            onClick={() => setView(one)}
            aria-pressed={view === one}
            data-app-view={one}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[10px] font-black uppercase tracking-widest transition-colors ${
              view === one ? 'bg-zinc-100 text-darkDelegation' : 'text-zinc-400 hover:text-zinc-600'
            }`}
          >
            {icon}
            {t(words)}
            {one === 'pyn' && waiting ? (
              <span className="h-2 w-2 shrink-0 rounded-full border border-darkDelegation bg-gold" title={t('chat.waiting.badge')} aria-label={t('chat.waiting.badge')} role="img" data-app-view-waiting />
            ) : null}
          </button>
        ))}
        <div className="ml-auto flex min-w-0 items-center gap-3">
          <PlanPill />
          {sample ? (
            <button type="button" onClick={() => void useApp.getState().sampleVault(false, t('app.vault.failed'))} className="flex shrink-0 items-center gap-1.5 rounded-full border border-darkDelegation/25 bg-gold/20 px-2.5 py-0.5 text-[11px] font-semibold text-darkDelegation hover:border-darkDelegation" data-sample-leave>
              <Undo2 size={12} />
              {t('app.sample.leave')}
            </button>
          ) : null}
          <span className="truncate text-[11px] text-zinc-400" data-vault-name>
            {name}
          </span>
          <button type="button" onClick={choose} title={t('app.vault.change')} aria-label={t('app.vault.change')} className="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-darkDelegation" data-vault-change>
            <FolderOpen size={14} />
          </button>
          <button
            type="button"
            onClick={() => useApp.getState().openSettings(true)}
            title={t('app.settings.open')}
            aria-label={t('settings.title')}
            className="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-darkDelegation"
            data-settings-open
          >
            <span className="relative block">
              <Settings size={14} />
              {updatable ? (
                <span className="absolute -right-1 -top-1 h-2 w-2 rounded-full border border-darkDelegation bg-gold" title={t('setup.update.dot')} data-settings-update-dot />
              ) : null}
            </span>
          </button>
          <LanguageSwitch />
        </div>
      </div>
      <MeetingBar />
      <div className="relative min-h-0 flex-1">
        {missing ? (
          <div className="flex h-full flex-col items-center justify-center gap-4 p-8 text-center" data-vault-missing>
            <p className="max-w-md text-[13px] text-zinc-600">{t('app.vault.missing', { name })}</p>
            <Button tone="primary" onClick={choose}>
              <FolderOpen size={14} />
              {t('welcome.choose')}
            </Button>
          </div>
        ) : (
          <>
            {/*
              A view not in front is hidden; the one in front says nothing of
              its visibility, so nothing in the hidden one shows through.
            */}
            {shown.has('pyn') ? (
              <div className="kg-layer absolute inset-0" style={view === 'pyn' ? undefined : { visibility: 'hidden' }} aria-hidden={view !== 'pyn'}>
                <ChatView visible={view === 'pyn'} />
              </div>
            ) : null}
            {shown.has('projects') ? (
              <div className="kg-layer absolute inset-0" style={view === 'projects' ? undefined : { visibility: 'hidden' }} aria-hidden={view !== 'projects'}>
                <ProjectsView visible={view === 'projects'} />
              </div>
            ) : null}
            {shown.has('notes') ? (
              <div className="kg-layer absolute inset-0" style={view === 'notes' ? undefined : { visibility: 'hidden' }} aria-hidden={view !== 'notes'}>
                <NotesView visible={view === 'notes'} onGraph={() => setView('graph')} />
              </div>
            ) : null}
            {shown.has('graph') ? (
              <div className="kg-layer absolute inset-0" style={view === 'graph' ? undefined : { visibility: 'hidden' }} aria-hidden={view !== 'graph'}>
                <GraphView visible={view === 'graph'} />
              </div>
            ) : null}
            {shown.has('office') ? (
              <div className="kg-layer absolute inset-0" style={view === 'office' ? undefined : { visibility: 'hidden' }} aria-hidden={view !== 'office'}>
                <OfficeView visible={view === 'office'} />
              </div>
            ) : null}
          </>
        )}
      </div>
      <SettingsDialog />
      <AuthDialog />
      <MeetingStart />
      <MeetingReview />
    </div>
  );
}
