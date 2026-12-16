import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { App as Native } from '@capacitor/app';
import { House, ListChecks, MessageCircle, NotebookText, Plus, Settings as Gear } from 'lucide-react';
import { DEFAULT_BASE, DEFAULT_MODEL, KEY_NAME, type Model, type VaultTools } from './lib/chat';
import { GithubError, type Repo, signOut, signedIn } from './lib/github';
import { scheduleReminders } from './lib/notify';
import { CORE, EMPTY_MEMORY, LAST_SESSION, type Memory, RULES, THREADS, memoryFrom } from './lib/companion';
import { type Searchable, search } from './lib/search';
import { getSecret, getSetting, setSetting } from './lib/storage';
import { type Task, sortTasks } from './lib/tasks';
import { type SyncProgress, captureNote, forgetVault, loadVault, noteText, openTasks, searchable, syncVault, vaultState } from './lib/vault';
import { PineaLauncher, launcherAvailable } from './lib/launcherNative';
import { Capture } from './ui/Capture';
import { Chat } from './ui/Chat';
import { Launcher } from './ui/Launcher';
import { Banner, Button, Spinner } from './ui/kit';
import { NoteView } from './ui/NoteView';
import { Notes } from './ui/Notes';
import { Settings } from './ui/Settings';
import { Setup } from './ui/Setup';
import { Tasks } from './ui/Tasks';
import { PynFace } from './ui/icons';
import { parentOf } from './lib/folders';

/**
 * Cortex on the phone: a thin window on the vault's GitHub repository. The notes are read from GitHub into the phone
 * (never a private one), searched and read here; a capture is written back as a new inbox card; Pyn answers with the
 * person's own OpenCode Go key. Nothing here edits or deletes a note.
 */

type Tab = 'ana' | 'pyn' | 'notlar' | 'gorevler' | 'ayarlar';

/** Back from the background after this long, the vault is synced again. */
const STALE_MS = 3 * 60 * 1000;

/** Shown first only while Cortex is the phone's home screen (Settings › Ana ekran). */
const HOME_TAB = { id: 'ana' as Tab, label: 'Ana ekran', Icon: House };

const TABS: Array<{ id: Tab; label: string; Icon: typeof MessageCircle }> = [
  { id: 'pyn', label: 'Pyn', Icon: MessageCircle },
  { id: 'notlar', label: 'Notlar', Icon: NotebookText },
  { id: 'gorevler', label: 'Görevler', Icon: ListChecks },
  { id: 'ayarlar', label: 'Ayarlar', Icon: Gear },
];

interface Problem {
  text: string;
  /** The way out is another repository. */
  repo?: boolean;
}

function syncError(err: unknown): Problem {
  if (err instanceof GithubError) {
    if (err.status === 0) return { text: 'İnternete ulaşılamadı; telefondaki notlarla devam ediliyor.' };
    if (err.status === 401) return { text: 'GitHub oturumu düştü: Ayarlar’dan çıkıp yeniden giriş yap.' };
    // GitHub answers an empty repository's branch with 409 ("Git Repository is empty.").
    if (err.status === 409) return { text: 'Seçtiğin depo boş: kasanın deposu bu değil. Kasanın deposunu seç.', repo: true };
    if (err.status === 404) return { text: 'Depo ya da dalı bulunamadı: Cortex Kasa bu depoyu artık göremiyor olabilir. Kasanın deposunu yeniden seç.', repo: true };
    return { text: `GitHub: ${err.message}` };
  }
  return { text: err instanceof Error ? err.message : 'Eşitleme yapılamadı.' };
}

export function App() {
  const [phase, setPhase] = useState<'loading' | 'setup' | 'main'>('loading');
  const [repo, setRepo] = useState<string | null>(getSetting('repo'));
  const [home, setHome] = useState(() => launcherAvailable() && getSetting('launcher') === 'on');
  const [tab, setTab] = useState<Tab>(home ? 'ana' : 'pyn');
  const [pynAsk, setPynAsk] = useState<{ id: number; text: string } | null>(null);
  const [notes, setNotes] = useState<Searchable[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [memory, setMemory] = useState<Memory>(EMPTY_MEMORY);
  const [syncing, setSyncing] = useState(false);
  const [progress, setProgress] = useState<SyncProgress | null>(null);
  const [error, setError] = useState<Problem | null>(null);
  const [syncedAt, setSyncedAt] = useState<number | null>(null);
  const [reminders, setReminders] = useState(0);
  const [opened, setOpened] = useState<string[]>([]);
  const [folder, setFolder] = useState('');
  const [capturing, setCapturing] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [model, setModel] = useState<Model | null>(null);
  const busy = useRef(false);

  const loadModel = useCallback(async () => {
    const key = await getSecret(KEY_NAME);
    setModel(key ? { key, base: getSetting('base') ?? DEFAULT_BASE, model: getSetting('model') ?? DEFAULT_MODEL } : null);
  }, []);

  /** What the screens show, from the notes on the phone. */
  const refresh = useCallback(async () => {
    const state = vaultState();
    setSyncedAt(state?.syncedAt ?? null);
    setNotes(await searchable());
    const open = sortTasks(await openTasks());
    setTasks(open);
    const [core, rules, lastSession, threads] = await Promise.all([CORE, RULES, LAST_SESSION, THREADS].map((path) => noteText(path)));
    setMemory(memoryFrom({ core, rules, lastSession, threads }));
    try {
      setReminders(await scheduleReminders(open));
    } catch {
      setReminders(0);
    }
  }, []);

  const sync = useCallback(async () => {
    const name = getSetting('repo');
    const branch = getSetting('branch') ?? 'main';
    if (!name || busy.current) return;
    busy.current = true;
    setSyncing(true);
    setError(null);
    try {
      await syncVault(name, branch, setProgress);
      await refresh();
    } catch (err) {
      setError(syncError(err));
    }
    setProgress(null);
    setSyncing(false);
    busy.current = false;
  }, [refresh]);

  useEffect(() => {
    void loadModel();
    void (async () => {
      const name = getSetting('repo');
      if (!name || !(await signedIn())) {
        setPhase('setup');
        return;
      }
      if (await loadVault(name)) await refresh();
      setPhase('main');
      void sync();
    })();
  }, [loadModel, refresh, sync]);

  // Back to the app after a while: what changed on the desktop meanwhile.
  useEffect(() => {
    const listener = Native.addListener('appStateChange', ({ isActive }) => {
      const state = vaultState();
      if (isActive && phase === 'main' && (!state || Date.now() - state.syncedAt > STALE_MS)) void sync();
    });
    return () => void listener.then((one) => one.remove());
  }, [phase, sync]);

  // Opened by the home button, or the home button pressed while open: the home screen, with nothing left on top.
  useEffect(() => {
    if (!launcherAvailable()) return;
    void PineaLauncher.homeState()
      .then((state) => {
        if (!state.enabled && getSetting('launcher') === 'on') {
          setSetting('launcher', null);
          setHome(false);
        } else if (state.enabled && state.openedAsHome) {
          setHome(true);
          setTab('ana');
        }
      })
      .catch(() => undefined);
    const listener = PineaLauncher.addListener('home', () => {
      setOpened([]);
      setCapturing(false);
      setHome(true);
      setTab('ana');
    });
    return () => void listener.then((one) => one.remove());
  }, []);

  const first: Tab = home ? 'ana' : 'pyn';
  const tabs = home ? [HOME_TAB, ...TABS] : TABS;

  // Android's back: the open note, then the sheet, then the first tab, then out (never out of the home screen).
  const back = useRef<() => void>(() => undefined);
  back.current = () => {
    if (opened.length) setOpened((now) => now.slice(0, -1));
    else if (capturing) setCapturing(false);
    else if (phase === 'setup' && repo) setPhase('main');
    else if (tab === 'notlar' && folder) setFolder(parentOf(folder) ?? '');
    else if (tab !== first) setTab(first);
    else if (!home) void Native.exitApp();
  };
  useEffect(() => {
    const listener = Native.addListener('backButton', () => back.current());
    return () => void listener.then((one) => one.remove());
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(timer);
  }, [toast]);

  const tools: VaultTools = useMemo(
    () => ({
      search: async (query) => search(notes, query, 10),
      read: async (path) => {
        const known = vaultState()?.notes ?? {};
        const found = known[path] ? path : known[path + '.md'] ? path + '.md' : null;
        if (!found || known[found].private) return null;
        const text = await noteText(found);
        return text === null ? null : { text, untrusted: known[found].untrusted };
      },
      tasks: async () => tasks,
      capture: async (title, text) => {
        const made = await captureNote({ title, text });
        void sync();
        return made.path;
      },
      confirm: async () => false,
    }),
    [notes, tasks, sync],
  );

  const chooseRepo = async (chosen: Repo) => {
    if (chosen.fullName !== getSetting('repo')) {
      await forgetVault();
      setNotes([]);
      setTasks([]);
      setMemory(EMPTY_MEMORY);
    }
    setSetting('repo', chosen.fullName);
    setSetting('branch', chosen.defaultBranch);
    setRepo(chosen.fullName);
    setPhase('main');
    if (await loadVault(chosen.fullName)) await refresh();
    void sync();
  };

  const leave = async () => {
    if (!window.confirm('GitHub oturumu kapatılsın ve telefondaki notlar silinsin mi? Kasadaki notlara dokunulmaz.')) return;
    await signOut();
    await forgetVault();
    setSetting('repo', null);
    setSetting('branch', null);
    try {
      localStorage.removeItem('cortex.chat');
    } catch {
      /* nothing kept */
    }
    try {
      await scheduleReminders([]);
    } catch {
      /* no reminders */
    }
    setNotes([]);
    setTasks([]);
    setMemory(EMPTY_MEMORY);
    setRepo(null);
    setReminders(0);
    setTab(first);
    setPhase('setup');
  };

  if (phase === 'loading') {
    return (
      <div className="flex h-[100dvh] items-center justify-center">
        <Spinner size={28} />
      </div>
    );
  }

  if (phase === 'setup') {
    return (
      <div className="safe-top safe-bottom h-[100dvh] overflow-y-auto">
        <Setup onRepo={(chosen) => void chooseRepo(chosen)} current={repo} onBack={repo ? () => setPhase('main') : undefined} />
      </div>
    );
  }

  const firstSync = syncing && !notes.length;

  return (
    <div className="flex h-[100dvh] flex-col">
      <header className={`safe-top border-b border-line bg-paper${tab === 'ana' ? ' hidden' : ''}`}>
        <div className="flex items-center gap-3 px-4 py-2.5">
          <PynFace size={34} busy={syncing} />
          <div className="min-w-0 flex-1">
            <p className="font-display text-[22px] leading-tight">{tab === 'pyn' ? 'Cortex' : TABS.find((one) => one.id === tab)?.label}</p>
            <p className="truncate text-[12px] text-muted">
              {syncing ? (progress?.total ? `Eşitleniyor ${progress.done}/${progress.total}` : 'Eşitleniyor…') : repo}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setCapturing(true)}
            className="press flex h-11 w-11 items-center justify-center rounded-full border-[1.5px] border-ink bg-gold text-onGold"
            aria-label="Hızlı not"
          >
            <Plus size={22} />
          </button>
        </div>
        {syncing ? (
          <div className="h-0.5 bg-line">
            <div className="h-full bg-gold transition-all" style={{ width: progress?.total ? `${Math.round((progress.done / progress.total) * 100)}%` : '30%' }} />
          </div>
        ) : null}
      </header>

      {error ? (
        <div className="space-y-2 px-4 pt-3">
          <Banner tone="bad">{error.text}</Banner>
          {error.repo ? (
            <Button tone="gold" className="w-full" onClick={() => setPhase('setup')}>
              Depoyu değiştir
            </Button>
          ) : null}
        </div>
      ) : null}

      <main className="min-h-0 flex-1 overflow-y-auto">
        {firstSync && tab !== 'ana' ? (
          <div className="flex flex-col items-center gap-3 px-8 py-16 text-center">
            <Spinner size={26} />
            <p className="font-semibold">Kasa ilk kez telefona alınıyor</p>
            <p className="text-[14px] text-muted">{progress?.total ? `${progress.done} / ${progress.total} not` : 'Notların listesi okunuyor…'}</p>
            <p className="text-[12.5px] text-dim">Özel notlar telefona alınmaz.</p>
          </div>
        ) : null}
        {/* Pyn stays mounted on the other tabs: a turn in progress, or a write waiting for approval, is not lost. */}
        <div className={firstSync || tab !== 'pyn' ? 'hidden' : 'h-full'}>
          <Chat model={model} tools={tools} memory={memory} ask={pynAsk} onSettings={() => setTab('ayarlar')} onOpen={(path) => setOpened([path])} onModel={() => void loadModel()} />
        </div>
        {home ? (
          <div className={tab === 'ana' ? 'h-full' : 'hidden'}>
            <Launcher
              active={tab === 'ana'}
              onAsk={(text) => {
                setPynAsk({ id: Date.now(), text });
                setTab('pyn');
              }}
            />
          </div>
        ) : null}
        {firstSync || tab === 'pyn' || tab === 'ana' ? null : tab === 'notlar' ? (
          <Notes notes={notes} folder={folder} onFolder={setFolder} onOpen={(path) => setOpened([path])} />
        ) : tab === 'gorevler' ? (
          <Tasks tasks={tasks} onOpen={(path) => setOpened([path])} />
        ) : (
          <Settings
            repo={repo ?? ''}
            notes={notes.length}
            syncedAt={syncedAt}
            syncing={syncing}
            reminders={reminders}
            onSync={() => void sync()}
            onChangeRepo={() => setPhase('setup')}
            onSignOut={() => void leave()}
            onModel={() => void loadModel()}
            home={home}
            onHome={setHome}
          />
        )}
      </main>

      <nav className="safe-bottom border-t border-line bg-paper">
        <div className={`grid ${home ? 'grid-cols-5' : 'grid-cols-4'}`}>
          {tabs.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => (id === tab && id === 'notlar' ? setFolder('') : setTab(id))}
              aria-current={tab === id ? 'page' : undefined}
              className={`label flex flex-col items-center gap-1 pt-2 pb-1.5 ${tab === id ? 'text-ink' : 'text-dim'}`}
            >
              <span className={`rounded-full px-4 py-1 transition-colors ${tab === id ? 'bg-gold/30' : ''}`}>
                <Icon size={21} strokeWidth={tab === id ? 2.2 : 1.8} />
              </span>
              {label}
            </button>
          ))}
        </div>
      </nav>

      {opened.length ? <NoteView path={opened[opened.length - 1]} onOpen={(path) => setOpened((now) => [...now, path])} onClose={() => setOpened((now) => now.slice(0, -1))} /> : null}

      {capturing ? (
        <Capture
          onClose={() => setCapturing(false)}
          onSaved={(path, redacted) => {
            setCapturing(false);
            setToast(`Gelen kutusuna yazıldı: ${path.split('/').pop()}${redacted ? ' (gizli bilgi maskelendi)' : ''}`);
            void sync();
          }}
        />
      ) : null}

      {toast ? (
        <div className="pointer-events-none fixed inset-x-4 bottom-24 z-50 rounded-xl bg-ink px-4 py-3 text-[14px] text-paper shadow-lg">{toast}</div>
      ) : null}
    </div>
  );
}
