import { useCallback, useEffect, useRef, useState } from 'react';
import { App as Native } from '@capacitor/app';
import { Smartphone } from 'lucide-react';
import { accessToken } from '../lib/github';
import { handedOver, rememberHanded } from '../lib/projects';
import { native } from '../lib/update';
import { Button } from './kit';

type Step = 'rest' | 'downloading' | 'permission' | 'handed' | 'failed';

/**
 * One of the person's own apps put on this phone from its release (GuncellemePlugin.java, downloadProject): downloaded,
 * held against GitHub's digest, then Android's installer asks. Which version is on the phone Android does not tell another
 * app; what is said is the release last installed from here.
 */
export function InstallProject({ repo, tag, name, size, apk }: { repo: string; tag: string; name: string; size: string; apk: { asset: string; sha256: string } }) {
  const [step, setStep] = useState<Step>('rest');
  const [percent, setPercent] = useState(0);
  const [words, setWords] = useState('');
  const [last, setLast] = useState(() => handedOver()[repo] ?? null);
  const now = useRef<Step>('rest');
  const go = useCallback((next: Step, why = '') => {
    now.current = next;
    setStep(next);
    setWords(why);
  }, []);

  const open = useCallback(async () => {
    if (!(await native.state()).allowed) return go('permission');
    await native.install();
    rememberHanded(repo, tag);
    setLast(tag);
    return go('handed');
  }, [go, repo, tag]);

  const failed = useCallback((err: unknown) => go('failed', err instanceof Error && err.message ? err.message : 'Kurulamadı.'), [go]);

  const start = async () => {
    if (now.current === 'downloading') return;
    setPercent(0);
    go('downloading');
    const listener = await native.addListener('progress', (at) => setPercent(at.percent));
    try {
      await native.downloadProject({ repo, asset: apk.asset, sha256: apk.sha256, token: await accessToken() });
      await open();
    } catch (err) {
      failed(err);
    }
    void listener.remove();
  };

  useEffect(() => {
    // Back from Android's permission page: with it given, what was downloaded is installed without another press.
    const listener = Native.addListener('appStateChange', ({ isActive }) => {
      if (isActive && now.current === 'permission') void open().catch(failed);
    });
    return () => void listener.then((one) => one.remove());
  }, [failed, open]);

  const same = last === tag;
  const said =
    step === 'downloading'
      ? `iniyor · %${percent}`
      : step === 'permission'
        ? 'Android bir kez izin istiyor: Cortex’in uygulama kurmasına izin ver.'
        : step === 'handed'
          ? 'Kurulum açıldı; Android orada soruyor.'
          : step === 'failed'
            ? words
            : same
              ? `${size} · bu sürümü buradan kurdun`
              : last
                ? `${size} · buradan son kurduğun: ${last}`
                : size;
  return (
    <li className="flex items-center gap-3 px-3.5 py-3" data-install-project={step}>
      <Smartphone size={18} className="shrink-0 text-menekse" />
      <span className="min-w-0 flex-1">
        <span className="block break-words text-[14.5px] leading-snug">{name}</span>
        <span className={`mt-1 block text-[12px] ${step === 'failed' ? 'text-bad' : 'text-muted'}`}>{said}</span>
      </span>
      {step === 'downloading' ? null : (
        <Button onClick={() => (step === 'permission' ? void native.allow().catch(failed) : void start())}>
          {step === 'permission' ? 'İzin ver' : step === 'failed' ? 'Yeniden dene' : same ? 'Yeniden kur' : last ? 'Güncelle' : 'Kur'}
        </Button>
      )}
    </li>
  );
}
