import { useCallback, useEffect, useRef, useState } from 'react';
import { App as Native } from '@capacitor/app';
import { Browser } from '@capacitor/browser';
import { Clipboard } from '@capacitor/clipboard';
import { Check, CircleDashed, Copy, Github, Settings2, ShieldCheck, WifiOff } from 'lucide-react';
import {
  type DeviceCode,
  GithubError,
  type Repo,
  type RepoList,
  checkSignIn,
  forgetPendingSignIn,
  installUrl,
  listRepos,
  pendingSignIn,
  rememberPendingSignIn,
  signedIn,
  startSignIn,
} from '../lib/github';
import pyn from '../assets/pyn.png';
import { Banner, Button, Spinner } from './kit';

/**
 * The first run: sign in to GitHub with the code (the "Cortex Kasa" app, as on the desktop), then pick the vault's
 * repository among those the app may see. The vault itself is synced after (App.tsx).
 *
 * The code is shown first and the browser opens only when the person asks, with the code already copied. While they
 * are in the browser Android may hold back this app's network or close it: a failed ask is tried again, the app asks
 * at once when it comes back to the front, and the code is kept so a restarted app carries on with it.
 */
export function Setup({ onRepo, current, onBack }: { onRepo: (repo: Repo) => void; current?: string | null; onBack?: () => void }) {
  const [step, setStep] = useState<'start' | 'code' | 'repos'>('start');
  const [code, setCode] = useState<DeviceCode | null>(null);
  const [list, setList] = useState<RepoList | null>(null);
  const repos = list?.repos ?? null;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [offline, setOffline] = useState(false);
  const [interval, setIntervalSeconds] = useState(5);
  const asking = useRef(false);

  const loadRepos = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      setList(await listRepos());
      setStep('repos');
    } catch (err) {
      setError(err instanceof GithubError ? err.message : 'Depolar okunamadı.');
      // Signed in but offline: the list is asked again with Yenile, not a new sign-in.
      setStep(err instanceof GithubError && err.status === 0 ? 'repos' : 'start');
    }
    setBusy(false);
  }, []);

  useEffect(() => {
    void (async () => {
      if (await signedIn()) {
        await loadRepos();
        return;
      }
      // A sign-in started before Android closed the app: carry on with its code.
      const pending = await pendingSignIn();
      if (pending) {
        setCode(pending);
        setIntervalSeconds(pending.interval);
        setStep('code');
      }
    })();
  }, [loadRepos]);

  /** One ask whether the code has been entered; never two at once. */
  const ask = useCallback(async () => {
    if (!code || asking.current) return;
    asking.current = true;
    const result = await checkSignIn(code);
    asking.current = false;
    if (result === 'done') {
      setOffline(false);
      await loadRepos();
    } else if (result === 'pending') {
      setOffline(false);
    } else if (result === 'slower') {
      setIntervalSeconds((now) => now + 5);
    } else if (result === 'offline') {
      setOffline(true);
    } else {
      setError(result === 'expired' ? 'Kodun süresi doldu. Yeniden başla; yeni bir kod gelir.' : 'GitHub’da giriş onaylanmadı. Yeniden dene.');
      setCode(null);
      setStep('start');
    }
  }, [code, loadRepos]);

  // While the code is out: ask every few seconds, and at once when the app comes back from the browser.
  useEffect(() => {
    if (step !== 'code' || !code) return;
    const timer = setInterval(() => void ask(), interval * 1000);
    const listener = Native.addListener('appStateChange', ({ isActive }) => {
      if (isActive) void ask();
    });
    return () => {
      clearInterval(timer);
      void listener.then((one) => one.remove());
    };
  }, [step, code, interval, ask]);

  const begin = async () => {
    setBusy(true);
    setError(null);
    setCopied(false);
    setOffline(false);
    try {
      const next = await startSignIn();
      await rememberPendingSignIn(next);
      setCode(next);
      setIntervalSeconds(next.interval);
      setStep('code');
    } catch (err) {
      setError(err instanceof GithubError ? err.message : 'GitHub’a ulaşılamadı.');
    }
    setBusy(false);
  };

  const copy = async (): Promise<boolean> => {
    if (!code) return false;
    try {
      await Clipboard.write({ string: code.userCode });
      setCopied(true);
      return true;
    } catch {
      return false;
    }
  };

  const copyAndOpen = async () => {
    if (!code) return;
    await copy();
    await Browser.open({ url: code.verifyUrl });
  };

  const cancel = async () => {
    await forgetPendingSignIn();
    setCode(null);
    setCopied(false);
    setOffline(false);
    setStep('start');
  };

  return (
    <div className="flex min-h-full flex-col px-6 py-8">
      <div className="mb-8">
        <img src={pyn} alt="" className="mb-3 h-20 w-20" />
        <h1 className="font-display text-3xl font-semibold">Cortex, telefonda</h1>
        {step === 'start' ? (
          <p className="mt-2 text-[15px] leading-relaxed text-muted">
            Kasan GitHub’daki özel deponda duruyor. Telefon notlarını oradan okur, hızlı notları gelen kutusuna yazar. Bilgisayarın ya da sunucun kapalıyken de çalışır.
          </p>
        ) : null}
      </div>
      {error ? (
        <div className="mb-4">
          <Banner tone="bad">{error}</Banner>
        </div>
      ) : null}
      {step === 'start' ? (
        <div className="space-y-3">
          <Button tone="gold" className="w-full" onClick={() => void begin()} disabled={busy}>
            {busy ? <Spinner /> : <Github size={18} />}
            GitHub ile bağlan
          </Button>
          <p className="text-[13px] leading-relaxed text-muted">Masaüstündeki “Cortex Kasa” uygulamasıyla aynı giriş: yalnız kasanın deposunu görür.</p>
        </div>
      ) : null}
      {step === 'code' && code ? (
        <div className="space-y-5">
          <div>
            <p className="mb-2 text-[13px] font-semibold tracking-wide text-muted uppercase">Giriş kodun</p>
            <button
              type="button"
              onClick={() => void copy()}
              className="flex w-full items-center justify-between rounded-2xl border-[1.5px] border-ink bg-paper-2 px-5 py-4 font-mono text-3xl font-bold tracking-widest"
              aria-label="Kodu kopyala"
            >
              {code.userCode}
              {copied ? <Check size={22} className="text-good" /> : <Copy size={22} className="text-muted" />}
            </button>
            {copied ? <p className="mt-1.5 text-[13px] text-good">Kod kopyalandı.</p> : null}
          </div>

          <ol className="space-y-2.5 text-[15px] leading-snug">
            <li className="flex gap-3">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gold text-[13px] font-bold text-onGold">1</span>
              <span>Aşağıdaki sarı düğmeye bas: kod kopyalanır ve GitHub açılır.</span>
            </li>
            <li className="flex gap-3">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gold text-[13px] font-bold text-onGold">2</span>
              <span>
                GitHub’da ilk kutuya uzun bas, <b>Yapıştır</b>’a dokun. Sonra <b>Continue</b> ve <b>Authorize</b>.
              </span>
            </li>
            <li className="flex gap-3">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gold text-[13px] font-bold text-onGold">3</span>
              <span>Cortex’e geri dön. Giriş kendiliğinden tamamlanır.</span>
            </li>
          </ol>

          <div className="space-y-2.5">
            <Button tone="gold" className="w-full" onClick={() => void copyAndOpen()}>
              <Copy size={17} /> Kodu kopyala ve GitHub’ı aç
            </Button>
            <Button className="w-full" onClick={() => void ask()}>
              GitHub’da onayladım
            </Button>
          </div>

          <p className="flex items-center gap-2 text-[14px] text-muted">
            {offline ? (
              <>
                <WifiOff size={15} /> İnternet bekleniyor; bağlantı gelince giriş devam eder.
              </>
            ) : (
              <>
                <Spinner size={14} /> GitHub’daki onay bekleniyor…
              </>
            )}
          </p>
          <Button tone="quiet" className="w-full" onClick={() => void cancel()}>
            Vazgeç, baştan başla
          </Button>
        </div>
      ) : null}
      {step === 'repos' ? (
        <div className="space-y-3">
          <p className="text-[17px] font-semibold">Kasanın deposu hangisi?</p>
          <p className="text-[14px] leading-relaxed text-muted">
            Masaüstünde Ayarlar › GitHub’da yazan depo. Cortex kasası olan depo yeşil işaretli.
          </p>
          {busy ? (
            <p className="flex items-center gap-2 text-[14px] text-muted">
              <Spinner size={14} /> Depolara bakılıyor…
            </p>
          ) : null}
          {repos && repos.length === 0 ? (
            <Banner tone="warn">“Cortex Kasa” hiçbir depoyu göremiyor. Aşağıdan GitHub’da kasanın deposunu seç, sonra Yenile’ye bas.</Banner>
          ) : null}
          {repos && repos.length > 0 && !repos.some((repo) => repo.kind === 'vault') ? (
            <Banner tone="warn">Bu depoların hiçbiri Cortex kasası gibi görünmüyor. Kasanın deposu listede yoksa aşağıdan GitHub’da ekle.</Banner>
          ) : null}
          {(repos ?? []).map((repo) => (
            <button
              key={repo.fullName}
              type="button"
              disabled={repo.kind === 'empty'}
              onClick={() => onRepo(repo)}
              className={`flex w-full items-center gap-3 rounded-xl border px-4 py-3.5 text-left active:bg-panel-2 disabled:opacity-50 ${
                repo.kind === 'vault' ? 'border-good/60 bg-good/10' : 'border-line bg-paper-2'
              }`}
            >
              {repo.kind === 'vault' ? <ShieldCheck size={20} className="shrink-0 text-good" /> : <CircleDashed size={20} className="shrink-0 text-dim" />}
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold">{repo.fullName}</span>
                <span className="block text-[12.5px] text-muted">
                  {repo.kind === 'vault' ? 'Cortex kasası' : repo.kind === 'empty' ? 'Boş depo: seçilemez' : 'Kasa gibi görünmüyor'}
                  {repo.fullName === current ? ' · şu an seçili' : ''}
                </span>
              </span>
            </button>
          ))}
          <div className="space-y-2 pt-2">
            <Button className="w-full" onClick={() => void Browser.open({ url: list?.manageUrl ?? installUrl() })}>
              <Settings2 size={16} /> GitHub’da hangi depoları görsün
            </Button>
            <p className="text-[12.5px] leading-relaxed text-muted">
              Açılan sayfada “Only select repositories” altında kasanın deposunu ekle, <b>Save</b>’e bas, sonra buraya dönüp Yenile’ye bas.
            </p>
            <Button tone="quiet" className="w-full" onClick={() => void loadRepos()} disabled={busy}>
              Yenile
            </Button>
            {onBack ? (
              <Button tone="quiet" className="w-full" onClick={onBack}>
                Vazgeç, geri dön
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
