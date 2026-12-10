import { useEffect, useRef, useState } from 'react';
import { Browser } from '@capacitor/browser';
import { Check, Copy, ExternalLink, Github } from 'lucide-react';
import { type DeviceCode, GithubError, type Repo, installUrl, listRepos, signedIn, startSignIn, waitForSignIn } from '../lib/github';
import pyn from '../assets/pyn.png';
import { Banner, Button, Spinner } from './kit';

/**
 * The first run: sign in to GitHub with the code (the "Cortex Kasa" app, as on the desktop), then pick the vault's
 * repository among those the app may see. The vault itself is synced after (App.tsx).
 */
export function Setup({ onRepo }: { onRepo: (repo: Repo) => void }) {
  const [step, setStep] = useState<'start' | 'code' | 'repos'>('start');
  const [code, setCode] = useState<DeviceCode | null>(null);
  const [repos, setRepos] = useState<Repo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const stopped = useRef(false);

  useEffect(() => {
    stopped.current = false;
    void signedIn().then((yes) => yes && void loadRepos());
    return () => {
      stopped.current = true;
    };
  }, []);

  const loadRepos = async () => {
    setBusy(true);
    setError(null);
    try {
      setRepos(await listRepos());
      setStep('repos');
    } catch (err) {
      setError(err instanceof GithubError ? err.message : 'Depolar okunamadı.');
      setStep('start');
    }
    setBusy(false);
  };

  const begin = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await startSignIn();
      setCode(next);
      setStep('code');
      setBusy(false);
      void Browser.open({ url: next.verifyUrl });
      if (await waitForSignIn(next, () => stopped.current)) await loadRepos();
      else if (!stopped.current) {
        setError('Kodun süresi doldu ya da giriş reddedildi; yeniden dene.');
        setStep('start');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GitHub’a ulaşılamadı.');
      setStep('start');
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code.userCode);
      setCopied(true);
    } catch {
      /* the code is on screen to type */
    }
  };

  return (
    <div className="flex min-h-full flex-col px-6 py-8">
      <div className="mb-8">
        <img src={pyn} alt="" className="mb-3 h-20 w-20" />
        <h1 className="font-display text-3xl font-semibold">Cortex, telefonda</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-muted">
          Kasan GitHub’daki özel deponda duruyor. Telefon notlarını oradan okur, hızlı notları gelen kutusuna yazar. Bilgisayarın ya da sunucun kapalıyken de çalışır.
        </p>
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
        <div className="space-y-4">
          <p className="text-[15px]">Açılan GitHub sayfasına bu kodu gir:</p>
          <button type="button" onClick={() => void copy()} className="flex w-full items-center justify-between rounded-2xl border-[1.5px] border-ink bg-paper-2 px-5 py-4 font-mono text-3xl font-bold tracking-widest">
            {code.userCode}
            {copied ? <Check size={22} className="text-good" /> : <Copy size={22} className="text-muted" />}
          </button>
          <Button className="w-full" onClick={() => void Browser.open({ url: code.verifyUrl })}>
            <ExternalLink size={16} />
            GitHub’ı yeniden aç
          </Button>
          <p className="flex items-center gap-2 text-[14px] text-muted">
            <Spinner size={14} /> Giriş bekleniyor…
          </p>
        </div>
      ) : null}
      {step === 'repos' ? (
        <div className="space-y-3">
          <p className="text-[15px] font-semibold">Kasanın deposu hangisi?</p>
          {busy ? <Spinner /> : null}
          {repos && repos.length === 0 ? (
            <Banner tone="warn">
              “Cortex Kasa” uygulaması hiçbir depoya kurulu değil. Masaüstünde GitHub yedeğini açtıysan aynı hesapla giriş yaptığından emin ol; yoksa uygulamayı kasanın deposuna kur.
            </Banner>
          ) : null}
          {(repos ?? []).map((repo) => (
            <button key={repo.fullName} type="button" onClick={() => onRepo(repo)} className="flex w-full items-center justify-between rounded-xl border border-line bg-paper-2 px-4 py-3.5 text-left active:bg-panel-2">
              <span className="font-semibold">{repo.fullName}</span>
              <span className="text-[12px] text-muted">{repo.private ? 'özel' : 'herkese açık'}</span>
            </button>
          ))}
          <div className="flex gap-2 pt-2">
            <Button className="flex-1" onClick={() => void loadRepos()}>
              Yenile
            </Button>
            <Button className="flex-1" onClick={() => void Browser.open({ url: installUrl() })}>
              Depo ekle
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
