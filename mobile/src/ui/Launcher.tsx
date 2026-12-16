import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { App as Native } from '@capacitor/app';
import { ArrowUp, Search } from 'lucide-react';
import { type Counts, type LaunchApp, appKey, decide, favourites, greeting, matchApps, parseCounts, recordOpen, sortApps } from '../lib/launcher';
import { PineaLauncher, launcherAvailable } from '../lib/launcherNative';
import { getSetting, setSetting } from '../lib/storage';
import { PynFace } from './icons';
import { Banner, Spinner } from './kit';

/**
 * Pinea's home screen: the time, one bar that finds an app or asks Pyn, the apps opened most and every app. What is
 * typed here goes nowhere but to Pyn's own chat, and only on Enter or a tap.
 */

const COUNTS = 'launcher.counts';

function AppIcon({ app, size = 52 }: { app: LaunchApp; size?: number }) {
  return app.icon ? (
    <img src={app.icon} alt="" className="shrink-0 rounded-2xl" style={{ width: size, height: size }} />
  ) : (
    <span className="flex shrink-0 items-center justify-center rounded-2xl bg-panel-2 font-semibold text-muted" style={{ width: size, height: size }}>
      {app.label.slice(0, 1)}
    </span>
  );
}

export function Launcher({ active, onAsk }: { active: boolean; onAsk: (text: string) => void }) {
  const [apps, setApps] = useState<LaunchApp[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [counts, setCounts] = useState<Counts>(() => parseCounts(getSetting(COUNTS)));
  const [now, setNow] = useState(() => new Date());
  const box = useRef<HTMLInputElement>(null);
  const available = launcherAvailable();

  const load = useCallback(async () => {
    if (!available) return;
    try {
      const { apps: found } = await PineaLauncher.listApps({ iconSize: 96 });
      setApps(sortApps(found));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Uygulamalar okunamadı.');
    }
  }, [available]);

  // Read again each time the screen is shown and when the phone comes back to it: an app may have been added.
  useEffect(() => {
    if (active) void load();
  }, [active, load]);
  useEffect(() => {
    const listener = Native.addListener('appStateChange', ({ isActive }) => {
      if (isActive && active) void load();
      if (!isActive) setQuery('');
    });
    return () => void listener.then((one) => one.remove());
  }, [active, load]);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(timer);
  }, []);

  const open = async (app: LaunchApp) => {
    const next = recordOpen(counts, app);
    setCounts(next);
    setSetting(COUNTS, JSON.stringify(next));
    setQuery('');
    try {
      await PineaLauncher.openApp({ packageName: app.packageName, activity: app.activity });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Uygulama açılamadı.');
      void load();
    }
  };

  const ask = (text: string) => {
    setQuery('');
    onAsk(text);
  };

  const submit = () => {
    const decision = decide(query, apps ?? []);
    if (decision.kind === 'app') void open(decision.app);
    else if (decision.kind === 'pyn') ask(decision.text);
  };

  const hits = useMemo(() => (query.trim() ? matchApps(apps ?? [], query).slice(0, 8) : []), [apps, query]);
  const top = useMemo(() => favourites(apps ?? [], counts), [apps, counts]);

  return (
    <div className="pinea-zemin safe-top flex min-h-full flex-col px-5 pb-6">
      <div className="pt-10 pb-6">
        <p className="font-display text-[64px] leading-none">{now.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })}</p>
        <p className="mt-2 text-[15px] text-muted">
          {greeting(now)} · {now.toLocaleDateString('tr-TR', { weekday: 'long', day: 'numeric', month: 'long' })}
        </p>
      </div>

      <form
        className="flex items-center gap-2 rounded-2xl border-[1.5px] border-ink/80 bg-paper-2 py-1.5 pr-1.5 pl-3.5 shadow-[2px_2px_0_var(--color-ink)]"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <Search size={18} className="shrink-0 text-dim" />
        <input
          ref={box}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Uygulama ara ya da Pyn’e sor"
          enterKeyHint="go"
          autoCapitalize="none"
          className="min-w-0 flex-1 bg-transparent py-2 text-[16px] text-ink outline-none placeholder:text-dim"
        />
        <button type="submit" disabled={!query.trim()} aria-label="Git" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gold text-onGold disabled:opacity-40">
          <ArrowUp size={20} />
        </button>
      </form>

      {!available ? <p className="mt-6 text-[14px] text-muted">Ana ekran yalnız Android uygulamasında çalışır.</p> : null}
      {error ? (
        <div className="mt-4">
          <Banner tone="bad">{error}</Banner>
        </div>
      ) : null}

      {query.trim() ? (
        <div className="mt-4 space-y-1">
          {hits.map((app) => (
            <button key={appKey(app)} type="button" onClick={() => void open(app)} className="flex w-full items-center gap-3 rounded-xl px-2 py-2 text-left active:bg-panel-2">
              <AppIcon app={app} size={40} />
              <span className="truncate text-[16px]">{app.label}</span>
            </button>
          ))}
          <button type="button" onClick={() => ask(query.trim())} className="flex w-full items-center gap-3 rounded-xl px-2 py-2 text-left active:bg-panel-2">
            <PynFace size={40} />
            <span className="min-w-0 flex-1">
              <span className="block text-[12.5px] text-muted">Pyn’e sor</span>
              <span className="block truncate text-[16px]">“{query.trim()}”</span>
            </span>
          </button>
        </div>
      ) : available && apps === null && !error ? (
        <div className="mt-10 flex justify-center">
          <Spinner size={24} />
        </div>
      ) : apps ? (
        <>
          {top.length ? (
            <section className="mt-6">
              <h2 className="label mb-3 text-muted">Sık açtıkların</h2>
              <div className="grid grid-cols-5 gap-2">
                {top.map((app) => (
                  <button key={appKey(app)} type="button" onClick={() => void open(app)} className="flex flex-col items-center gap-1.5 active:opacity-60" aria-label={app.label}>
                    <AppIcon app={app} size={48} />
                  </button>
                ))}
              </div>
            </section>
          ) : null}
          <section className="mt-6">
            <h2 className="label mb-3 text-muted">Uygulamalar · {apps.length}</h2>
            <div className="grid grid-cols-4 gap-x-2 gap-y-4">
              {apps.map((app) => (
                <button key={appKey(app)} type="button" onClick={() => void open(app)} className="flex min-w-0 flex-col items-center gap-1.5 active:opacity-60">
                  <AppIcon app={app} />
                  <span className="w-full truncate text-center text-[12px]">{app.label}</span>
                </button>
              ))}
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
