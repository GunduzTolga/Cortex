import { type ComponentType, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { App as Native } from '@capacitor/app';
import { Inbox, NotebookText, Plus, Settings as Gear } from 'lucide-react';
import { DEFAULT_BASE, DEFAULT_MODEL, KEY_NAME, type Model, type VaultTools } from './lib/chat';
import { GithubError, type Repo, signOut, signedIn } from './lib/github';
import { scheduleReminders } from './lib/notify';
import { CORE, EMPTY_MEMORY, LAST_SESSION, type Memory, RULES, THREADS, memoryFrom } from './lib/companion';
import { findProject, forgetProjects, listProjects, projectStatus } from './lib/projects';
import { type Searchable, search } from './lib/search';
import { getSecret, getSetting, setSetting } from './lib/storage';
import type { TaskChange } from './lib/taskEdit';
import { type Task, dayOf, isMine, sortTasks } from './lib/tasks';
import { type SyncProgress, TaskMoved, captureNote, changeTask, forgetVault, inboxCards, loadVault, noteText, openTasks, searchable, syncVault, vaultState } from './lib/vault';
import { INBOX } from './lib/capture';
import { type InboxCard, PYN_ORIGIN } from './lib/waiting';
import { Capture } from './ui/Capture';
import { Chat } from './ui/Chat';
import { Banner, Button, Spinner } from './ui/kit';
import { NoteView } from './ui/NoteView';
import { Notes } from './ui/Notes';
import { Projects } from './ui/Projects';
import { Settings } from './ui/Settings';
import { Setup } from './ui/Setup';
import { PynOrb } from './ui/Orb';
import { Waiting } from './ui/Waiting';
import { PynFace } from './ui/icons';
import { parentOf } from './lib/folders';

/**
 * Cortex on the phone: a thin window on the vault's GitHub repository. The notes are read from GitHub into the phone
 * (never a private one), searched and read here; a capture is written back as a new inbox card; Pyn answers with the
 * person's own OpenCode Go key. Nothing here edits or deletes a note. The person's other repositories are followed
 * read only under Kasa › Projeler.
 *
 * Four tabs, as few as the phone needs: Pyn, Kasa (the notes and the projects), Seni bekleyenler (the open tasks and
 * the inbox cards waiting to be sorted) and Ayarlar.
 */

type Tab = 'pyn' | 'kasa' | 'bekleyen' | 'ayarlar';
type Shelf = 'notlar' | 'projeler';

/** Back from the background after this long, the vault is synced again. */
const STALE_MS = 3 * 60 * 1000;

const PynTab = ({ size }: { size?: number }) => <PynOrb size={size} />;

const TABS: Array<{ id: Tab; label: string; title: string; Icon: ComponentType<{ size?: number; strokeWidth?: number }> }> = [
  { id: 'pyn', label: 'Pyn', title: 'Cortex', Icon: PynTab },
  { id: 'kasa', label: 'Kasa', title: 'Kasa', Icon: NotebookText },
  { id: 'bekleyen', label: 'Bekleyen', title: 'Seni bekleyenler', Icon: Inbox },
  { id: 'ayarlar', label: 'Ayarlar', title: 'Ayarlar', Icon: Gear },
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
  const [tab, setTab] = useState<Tab>('pyn');
  const [notes, setNotes] = useState<Searchable[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [cards, setCards] = useState<InboxCard[]>([]);
  const [shelf, setShelf] = useState<Shelf>('notlar');
  const [memory, setMemory] = useState<Memory>(EMPTY_MEMORY);
  const [syncing, setSyncing] = useState(false);
  const [progress, setProgress] = useState<SyncProgress | null>(null);
  const [error, setError] = useState<Problem | null>(null);
  const [syncedAt, setSyncedAt] = useState<number | null>(null);
  const [reminders, setReminders] = useState(0);
  const [opened, setOpened] = useState<string[]>([]);
  const [folder, setFolder] = useState('');
  const [project, setProject] = useState<string | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [toast, setToast] = useState<{ text: string; undo?: () => void } | null>(null);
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
    setCards(await inboxCards());
    const [core, rules, lastSession, threads] = await Promise.all([CORE, RULES, LAST_SESSION, THREADS].map((path) => noteText(path)));
    setMemory(memoryFrom({ core, rules, lastSession, threads }));
    try {
      setReminders(await scheduleReminders(open.filter(isMine)));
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

  // Android's back: the open note, then the sheet, then the first tab, then out.
  const back = useRef<() => void>(() => undefined);
  back.current = () => {
    if (opened.length) setOpened((now) => now.slice(0, -1));
    else if (capturing) setCapturing(false);
    else if (phase === 'setup' && repo) setPhase('main');
    else if (tab === 'kasa' && shelf === 'notlar' && folder) setFolder(parentOf(folder) ?? '');
    else if (tab === 'kasa' && shelf === 'projeler' && project) setProject(null);
    else if (tab !== 'pyn') setTab('pyn');
    else void Native.exitApp();
  };
  useEffect(() => {
    const listener = Native.addListener('backButton', () => back.current());
    return () => void listener.then((one) => one.remove());
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), toast.undo ? 8000 : 3500);
    return () => clearTimeout(timer);
  }, [toast]);

  /** A task finished, dropped or put off from its note: said with a way back, for as long as the message stands. */
  const change = async (path: string, next: TaskChange, words: string, back = true) => {
    setOpened([]);
    try {
      const before = await changeTask(path, next);
      await refresh();
      setToast({ text: words, undo: back ? () => void change(path, before, 'Geri alındı.', false) : undefined });
    } catch (err) {
      setToast({ text: err instanceof Error ? err.message : 'Görev değiştirilemedi.' });
      if (err instanceof TaskMoved) void sync();
    }
  };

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
      tasks: async () => sortTasks(await openTasks()),
      capture: async (title, text) => {
        const made = await captureNote({ title, text, origin: PYN_ORIGIN });
        void sync();
        return made.path;
      },
      changeTask: async (path, next) => {
        try {
          await changeTask(path, next);
        } catch (err) {
          if (err instanceof TaskMoved) void sync();
          throw err;
        }
        await refresh();
      },
      confirm: async () => false,
      projects: async () => (await listProjects(getSetting('repo'))).projects,
      project: async (name) => {
        const found = findProject((await listProjects(getSetting('repo'))).projects, name);
        return found ? projectStatus(found, { readme: true }) : null;
      },
    }),
    [notes, refresh, sync],
  );

  const chooseRepo = async (chosen: Repo) => {
    if (chosen.fullName !== getSetting('repo')) {
      await forgetVault();
      forgetProjects();
      setProject(null);
      setNotes([]);
      setTasks([]);
      setCards([]);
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
    forgetProjects();
    setProject(null);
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
    setCards([]);
    setMemory(EMPTY_MEMORY);
    setRepo(null);
    setReminders(0);
    setTab('pyn');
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
  const today = dayOf(new Date());
  // The tab's count: tasks due today or late, what the reminders are for.
  const due = tasks.filter((task) => isMine(task) && task.due && task.due.slice(0, 10) <= today).length;
  const openInbox = () => {
    setTab('kasa');
    setShelf('notlar');
    setFolder(INBOX);
  };

  return (
    <div className="flex h-[100dvh] flex-col">
      <header className="safe-top border-b border-line bg-paper">
        <div className="flex items-center gap-3 px-4 py-2.5">
          <PynFace size={34} busy={syncing} />
          <div className="min-w-0 flex-1">
            <p className="font-display text-[22px] leading-tight">{TABS.find((one) => one.id === tab)?.title}</p>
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
        {firstSync ? (
          <div className="flex flex-col items-center gap-3 px-8 py-16 text-center">
            <Spinner size={26} />
            <p className="font-semibold">Kasa ilk kez telefona alınıyor</p>
            <p className="text-[14px] text-muted">{progress?.total ? `${progress.done} / ${progress.total} not` : 'Notların listesi okunuyor…'}</p>
            <p className="text-[12.5px] text-dim">Özel notlar telefona alınmaz.</p>
          </div>
        ) : null}
        {/* Pyn stays mounted on the other tabs: a turn in progress, or a write waiting for approval, is not lost. */}
        <div className={firstSync || tab !== 'pyn' ? 'hidden' : 'h-full'}>
          <Chat model={model} tools={tools} memory={memory} onSettings={() => setTab('ayarlar')} onOpen={(path) => setOpened([path])} onModel={() => void loadModel()} />
        </div>
        {firstSync || tab === 'pyn' ? null : tab === 'kasa' ? (
          <>
            <div className="flex gap-1 px-4 pt-3" role="tablist" aria-label="Kasa">
              {(['notlar', 'projeler'] as const).map((one) => (
                <button
                  key={one}
                  type="button"
                  role="tab"
                  aria-selected={shelf === one}
                  onClick={() => (shelf === one ? (one === 'notlar' ? setFolder('') : setProject(null)) : setShelf(one))}
                  className={`label flex-1 rounded-full px-3 py-2 transition-colors ${shelf === one ? 'bg-ink text-paper' : 'bg-panel-2 text-muted'}`}
                >
                  {one === 'notlar' ? 'Notlar' : 'Projeler'}
                </button>
              ))}
            </div>
            {shelf === 'notlar' ? (
              <Notes notes={notes} folder={folder} onFolder={setFolder} onOpen={(path) => setOpened([path])} />
            ) : (
              <Projects vault={repo} selected={project} onSelect={setProject} />
            )}
          </>
        ) : tab === 'bekleyen' ? (
          <Waiting tasks={tasks} cards={cards} onOpen={(path) => setOpened([path])} onInbox={openInbox} />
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
          />
        )}
      </main>

      <nav className="safe-bottom border-t border-line bg-paper">
        <div className="grid grid-cols-4">
          {TABS.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => (id === tab && id === 'kasa' ? (shelf === 'notlar' ? setFolder('') : setProject(null)) : setTab(id))}
              aria-current={tab === id ? 'page' : undefined}
              aria-label={id === 'bekleyen' && due ? `${label}, ${due} görev bugün ya da gecikmiş` : undefined}
              className={`label flex flex-col items-center gap-1 pt-2 pb-1.5 ${tab === id ? 'text-ink' : 'text-dim'}`}
            >
              <span className={`relative rounded-full px-4 py-1 transition-colors ${tab === id ? 'bg-gold/30' : ''}`}>
                <Icon size={21} strokeWidth={tab === id ? 2.2 : 1.8} />
                {id === 'bekleyen' && due ? (
                  <span className="absolute -top-0.5 right-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-bad px-1 text-[10px] leading-none font-bold text-paper">
                    {due}
                  </span>
                ) : null}
              </span>
              {label}
            </button>
          ))}
        </div>
      </nav>

      {opened.length ? (
        <NoteView
          path={opened[opened.length - 1]}
          task={tasks.find((one) => one.path === opened[opened.length - 1])}
          onChange={(path, next, words) => void change(path, next, words)}
          onOpen={(path) => setOpened((now) => [...now, path])}
          onClose={() => setOpened((now) => now.slice(0, -1))}
        />
      ) : null}

      {capturing ? (
        <Capture
          onClose={() => setCapturing(false)}
          onSaved={(path, redacted) => {
            setCapturing(false);
            setToast({ text: `Gelen kutusuna yazıldı: ${path.split('/').pop()}${redacted ? ' (gizli bilgi maskelendi)' : ''}` });
            void sync();
          }}
        />
      ) : null}

      {toast ? (
        <div role="status" className="pointer-events-none fixed inset-x-4 bottom-24 z-50 flex items-center gap-3 rounded-xl bg-ink px-4 py-3 text-[14px] text-paper shadow-lg">
          <span className="line-clamp-3 min-w-0 flex-1">{toast.text}</span>
          {toast.undo ? (
            <button
              type="button"
              onClick={() => {
                const undo = toast.undo;
                setToast(null);
                undo?.();
              }}
              className="pointer-events-auto -my-2 -mr-2 min-h-11 shrink-0 rounded-lg px-3 font-semibold text-gold active:opacity-70"
            >
              Geri al
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
