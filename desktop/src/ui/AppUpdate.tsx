import { useEffect, useState } from 'react';
import { Download, RefreshCw } from 'lucide-react';
import type { UpdateState } from '@shared/api';
import { appLanguage } from '@shared/language';
import { translate } from '../i18n';
import { useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { Bar } from './SetupSections';
import { Button, Spinner } from './ui';

/**
 * The app's own update where it is seen: in the window's bar while one comes down and until it is installed - the notice
 * said once could be closed, and then nothing told of it - and in Settings › Hakkında, with the button that asks now.
 */

/** Installed now, the app closing and opening again; while a setup runs it is said that it waits. */
export function installUpdateNow(): void {
  void window.cortex.update.install().then((answer) => {
    if (answer.reason !== 'busy') return;
    void useApp.getState().toast({ tone: 'info', title: 'Cortex', detail: translate(appLanguage(useApp.getState().settings.language), 'app.update.busy') });
  });
}

function useUpdateState(): [UpdateState, (state: UpdateState) => void] {
  const [state, setState] = useState<UpdateState>({ kind: 'none' });
  useEffect(() => {
    let told = false;
    const stop = window.cortex.on.updateState((next) => {
      told = true;
      setState(next);
    });
    // One told while this was asked is the newer.
    void window.cortex.update.state().then((now) => (told ? undefined : setState(now)), () => undefined);
    return stop;
  }, []);
  return [state, setState];
}

export function UpdatePill() {
  const t = useT();
  const [state] = useUpdateState();
  const look = 'flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold';
  if (state.kind === 'ready') {
    return (
      <button type="button" onClick={installUpdateNow} title={t('app.update.detail')} className={`${look} border-darkDelegation bg-gold text-onGold`} data-update-pill="ready">
        <Download size={12} />
        {t('update.pill.ready', { version: state.version })}
      </button>
    );
  }
  if (state.kind !== 'downloading') return null;
  return (
    <span className={`${look} border-darkDelegation/25 text-zinc-600`} data-update-pill="downloading">
      <Spinner size={11} />
      {t('update.pill.downloading', { version: state.version })}
      {state.percent === null ? null : <span className="font-mono text-[10.5px]">%{state.percent}</span>}
    </span>
  );
}

/** What is said of it, in a sentence; nothing before it was asked. */
export function updateWords(t: ReturnType<typeof useT>, state: UpdateState, version: string): string | null {
  switch (state.kind) {
    case 'checking':
      return t('update.checking');
    case 'current':
      return !state.latest ? t('update.none') : t(state.latest === version ? 'update.current' : 'update.ahead', { latest: state.latest });
    case 'downloading':
      return t('update.downloading', { version: state.version });
    case 'ready':
      return t('update.ready', { version: state.version });
    case 'failed':
      return state.version ? t('update.failed.download', { version: state.version }) : t('update.failed.check');
    default:
      return null;
  }
}

export function UpdateRow({ version }: { version: string }) {
  const t = useT();
  const [state, setState] = useUpdateState();
  // A build that follows no release has nothing to ask.
  if (state.kind === 'none') return null;
  const words = updateWords(t, state, version);
  const busy = state.kind === 'checking' || state.kind === 'downloading';
  return (
    <div className="px-3 py-2" data-settings-update={state.kind}>
      {state.kind === 'ready' ? (
        <Button tone="primary" onClick={installUpdateNow} data-settings-update-install>
          <Download size={13} />
          {t('update.install')}
        </Button>
      ) : (
        <Button tone="ghost" disabled={busy} onClick={() => void window.cortex.update.check().then(setState, () => undefined)} data-settings-update-check>
          {busy ? <Spinner size={12} /> : <RefreshCw size={13} />}
          {t('update.check')}
        </Button>
      )}
      {words ? (
        <p className={`mt-1.5 text-[12px] ${state.kind === 'failed' ? 'text-red-700' : 'text-zinc-600'}`} role="status">
          {words}
        </p>
      ) : null}
      {state.kind === 'downloading' ? <Bar percent={state.percent} /> : null}
    </div>
  );
}
