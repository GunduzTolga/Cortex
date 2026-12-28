import { useCallback, useEffect, useRef, useState } from 'react';
import { App as Native } from '@capacitor/app';
import { Browser } from '@capacitor/browser';
import { Download, ExternalLink } from 'lucide-react';
import { type Installed, type Update, canUpdate, findUpdate, native } from '../lib/update';
import { Banner, Button, Spinner } from './kit';

/** Asked again when the app comes back after this long; the button in Ayarlar asks at once. */
const EVERY_MS = 6 * 60 * 60 * 1000;

export type Step = 'none' | 'asking' | 'current' | 'found' | 'downloading' | 'permission' | 'handed' | 'failed';

export interface Updating {
  step: Step;
  update: Update | null;
  installed: Installed | null;
  percent: number;
  words: string;
  /** Asks GitHub now. */
  ask: () => void;
  /** Downloads and opens Android's installer; asks for Android's permission first where it is missing. */
  start: () => void;
  /** Opens Android's permission page; the update goes on when the person comes back with it given. */
  allow: () => void;
}

const said = (err: unknown) => (err instanceof Error && err.message ? err.message : 'Güncelleme yapılamadı.');

export function useUpdate(active: boolean): Updating {
  const [step, setStep] = useState<Step>('none');
  const [update, setUpdate] = useState<Update | null>(null);
  const [installed, setInstalled] = useState<Installed | null>(null);
  const [percent, setPercent] = useState(0);
  const [words, setWords] = useState('');
  const asked = useRef(0);
  const busy = useRef(false);
  const now = useRef<Step>('none');
  const go = useCallback((next: Step, why = '') => {
    now.current = next;
    setStep(next);
    setWords(why);
  }, []);

  const ask = useCallback(
    async (quiet: boolean) => {
      if (!canUpdate || busy.current) return;
      busy.current = true;
      asked.current = Date.now();
      if (!quiet) go('asking');
      try {
        const own = await native.state();
        const found = await findUpdate(own.version);
        setInstalled(own);
        setUpdate(found);
        go(found ? 'found' : quiet ? 'none' : 'current');
      } catch (err) {
        // Offline at the opening is no news; the person who pressed the button is told.
        if (!quiet) go('failed', said(err));
      }
      busy.current = false;
    },
    [go],
  );

  const install = useCallback(async () => {
    const own = await native.state();
    setInstalled(own);
    if (!own.allowed) {
      go('permission');
      return;
    }
    await native.install();
    go('handed');
  }, [go]);

  const start = useCallback(async () => {
    if (!update || busy.current) return;
    busy.current = true;
    setPercent(0);
    go('downloading');
    const listener = await native.addListener('progress', (at) => setPercent(at.percent));
    try {
      await native.download({ url: update.url, sha256: update.sha256 });
      await install();
    } catch (err) {
      go('failed', said(err));
    }
    void listener.remove();
    busy.current = false;
  }, [go, install, update]);

  useEffect(() => {
    if (active) void ask(true);
  }, [active, ask]);

  useEffect(() => {
    if (!canUpdate) return;
    const listener = Native.addListener('appStateChange', ({ isActive }) => {
      if (!isActive) return;
      // Back from Android's permission page with it given: what was downloaded is installed without another press.
      if (now.current === 'permission') {
        void native
          .state()
          .then((own) => {
            if (!own.allowed || now.current !== 'permission') return undefined;
            go('handed'); // before the installer opens: a second return must not open it twice
            return install();
          })
          .catch((err) => go('failed', said(err)));
      }
      else if (now.current === 'handed') go('found'); // the installer was closed without installing
      else if (active && Date.now() - asked.current > EVERY_MS) void ask(true);
    });
    return () => void listener.then((one) => one.remove());
  }, [active, ask, go, install]);

  return { step, update, installed, percent, words, ask: () => void ask(false), start: () => void start(), allow: () => void native.allow().catch((err) => go('failed', said(err))) };
}

/** The update as the person meets it: over the tabs when there is one, and in Ayarlar. */
export function UpdateCard({ updating, onLater }: { updating: Updating; onLater?: () => void }) {
  const { step, update, installed, percent, words } = updating;
  if (!update) return step === 'failed' ? <Banner tone="bad">{words}</Banner> : null;
  const mb = `${Math.max(1, Math.round(update.size / 1_048_576))} MB`;
  return (
    <div className="space-y-2.5 rounded-xl border border-gold/60 bg-gold/15 px-3.5 py-3" data-update={step}>
      <p className="text-[15px] font-semibold">Cortex {update.version} hazır</p>
      {installed?.trial ? (
        <>
          <p className="text-[13.5px] leading-snug text-muted">
            Telefondaki kurulum deneme anahtarıyla imzalı, yenisi üstüne kurulamıyor. Son bir kez: yenisini indir, bu uygulamayı kaldır, indirdiğini kur. Sonraki sürümler buradan tek dokunuşla gelecek.
          </p>
          <Button tone="gold" className="w-full" onClick={() => void Browser.open({ url: update.url })}>
            <Download size={16} /> İndir ({mb})
          </Button>
        </>
      ) : step === 'downloading' ? (
        <div className="flex items-center gap-3">
          <span className="h-2 flex-1 overflow-hidden rounded-full bg-panel-2">
            <span className="block h-full rounded-full bg-gold transition-all" style={{ width: `${percent}%` }} />
          </span>
          <span className="text-[13px] tabular-nums">%{percent}</span>
        </div>
      ) : step === 'permission' ? (
        <>
          <p className="text-[13.5px] leading-snug text-muted">İndi. Android bir kez izin istiyor: açılan sayfada “Bu kaynaktan izin ver”i aç ve geri dön; kurulum kendiliğinden sürer.</p>
          <Button tone="gold" className="w-full" onClick={updating.allow}>
            İzin sayfasını aç
          </Button>
        </>
      ) : step === 'handed' ? (
        <p className="flex items-center gap-2 text-[13.5px] text-muted">
          <Spinner size={14} /> Android’in kurulum ekranında “Güncelle”ye bas.
        </p>
      ) : (
        <>
          {step === 'failed' ? <p className="text-[13.5px] leading-snug text-bad">{words}</p> : null}
          <div className="flex gap-2">
            <Button tone="gold" className="flex-1" onClick={updating.start}>
              <Download size={16} /> {step === 'failed' ? 'Yeniden dene' : `Güncelle (${mb})`}
            </Button>
            {onLater ? <Button onClick={onLater}>Sonra</Button> : null}
          </div>
        </>
      )}
      <button type="button" onClick={() => void Browser.open({ url: update.page })} className="flex items-center gap-1.5 text-[12.5px] text-muted">
        <ExternalLink size={13} /> Ne değişti
      </button>
    </div>
  );
}
