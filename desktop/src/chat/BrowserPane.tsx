import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Download, ExternalLink, FilePlus2, FolderOpen, Globe, Hand, Play, RotateCw, Square, Trash2, X } from 'lucide-react';
import { messageOf } from '@shared/ipcError';
import { panelAddress, type AgentStepShown, type PanelState } from '@shared/browserPanel';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { useConfirm } from '../notes/NotesMenus';
import { useApp } from '../store/app';
import { escapeLayers } from '../ui/escapeLayers';
import { useEscapeLayer } from '../ui/useEscapeLayer';
import { Button, Spinner } from '../ui/ui';
import { useBrowserPanel } from './browserPanelStore';

/**
 * The browser beside Pyn's chat (electron/services/browserPanel.ts): its buttons and address bar here, and below them
 * the place where the main process draws the page.
 *
 * The page is not part of this window's page: it is a view of its own, drawn over this one where `slot` is. So the
 * place is told to the main process whenever it moves or changes size, and taken away - the page hidden - when it
 * would cover something of this window's: another view in front, a dialog open, no page yet (the start below shows
 * instead), a page that did not load.
 */

const DOWNLOAD_SAID: Record<NonNullable<PanelState['download']>['state'], Key> = {
  saving: 'browser.download.saving',
  saved: 'browser.download.saved',
  refused: 'browser.download.refused',
  failed: 'browser.download.failed',
};

const STEP_SAID: Record<AgentStepShown['kind'], Key> = {
  open: 'browser.step.open',
  read: 'browser.step.read',
  click: 'browser.step.click',
  type: 'browser.step.type',
  select: 'browser.step.select',
  press: 'browser.step.press',
  scroll: 'browser.step.scroll',
  back: 'browser.step.back',
  wait: 'browser.step.wait',
  look: 'browser.step.look',
  download: 'browser.step.download',
  save: 'browser.step.save',
  ask: 'browser.step.ask',
};

/**
 * Pyn at work in the browser (electron/services/browserAgent.ts): what it is doing, and Stop; or, when the person
 * clicked or typed in the page while it worked, that the browser is theirs until they say go on.
 */
function AgentStrip({ agent }: { agent: PanelState['agent'] }) {
  const t = useT();
  if (!agent.driving) return null;
  if (agent.paused) {
    return (
      <div className="flex shrink-0 items-center gap-2 border-b border-darkDelegation/15 bg-gold/25 px-3 py-1.5 text-[12px] text-darkDelegation" data-browser-agent="paused">
        <Hand size={13} className="shrink-0" />
        <span className="min-w-0 flex-1 truncate font-semibold">{t('browser.agent.paused')}</span>
        <button type="button" className="flex shrink-0 items-center gap-1 rounded-md border border-darkDelegation/30 px-2 py-0.5 font-semibold hover:border-darkDelegation" onClick={() => void window.cortex.browserPanel.agentResume()} data-browser-agent-resume>
          <Play size={12} />
          {t('browser.agent.resume')}
        </button>
        <button type="button" className="shrink-0 rounded-md px-2 py-0.5 font-semibold text-zinc-600 hover:text-bad" onClick={() => void window.cortex.browserPanel.agentStop()} title={t('browser.agent.stop.title')} data-browser-agent-stop>
          {t('browser.agent.stop')}
        </button>
      </div>
    );
  }
  const step = agent.step ? t(STEP_SAID[agent.step.kind], { target: agent.step.target }) : '';
  return (
    <div className="flex shrink-0 items-center gap-2 border-b border-darkDelegation/15 bg-gold/25 px-3 py-1.5 text-[12px] text-darkDelegation" data-browser-agent="driving">
      <Spinner size={11} />
      <span className="shrink-0 font-semibold">{t('browser.agent.driving')}</span>
      <span className="min-w-0 flex-1 truncate text-zinc-600" data-browser-agent-step>
        {step ? `· ${step}` : ''}
      </span>
      <button type="button" className="flex shrink-0 items-center gap-1 rounded-md border-[1.5px] border-darkDelegation bg-paper px-2 py-0.5 font-semibold hover:bg-signal" onClick={() => void window.cortex.browserPanel.agentStop()} title={t('browser.agent.stop.title')} data-browser-agent-stop>
        <Square size={10} />
        {t('browser.agent.stop')}
      </button>
    </div>
  );
}

const ICON_BUTTON = 'rounded-md p-1.5 text-zinc-500 transition-colors hover:bg-zinc-100 hover:text-darkDelegation disabled:pointer-events-none disabled:opacity-35';

export function BrowserPane({ visible }: { visible: boolean }) {
  const t = useT();
  const confirm = useConfirm();
  const { state, taking, error } = useBrowserPanel();
  const slot = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const [modal, setModal] = useState(() => escapeLayers.modal());

  useEffect(() => escapeLayers.watch(() => setModal(escapeLayers.modal())), []);

  // A refusal from the main process, said once.
  useEffect(() => {
    if (!error) return;
    useApp.getState().toast({ tone: 'error', title: t('browser.start.title'), detail: error });
    useBrowserPanel.setState({ error: null });
  }, [error, t]);

  const showPage = visible && Boolean(state.url) && !state.failed && !modal;
  useEffect(() => {
    const place = slot.current;
    if (!place) return;
    let frame = 0;
    const tell = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!showPage) {
          void window.cortex.browserPanel.place(null).catch(() => undefined);
          return;
        }
        const box = place.getBoundingClientRect();
        void window.cortex.browserPanel.place({ x: box.left, y: box.top, width: box.width, height: box.height }).catch(() => undefined);
      });
    };
    tell();
    const observer = new ResizeObserver(tell);
    observer.observe(place);
    window.addEventListener('resize', tell);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener('resize', tell);
      void window.cortex.browserPanel.place(null).catch(() => undefined);
    };
  }, [showPage]);

  // Ctrl+L: the address bar, as in a browser, while the pane is in front and no dialog is up.
  useEffect(() => {
    if (!visible) return;
    const key = (event: KeyboardEvent) => {
      if (escapeLayers.modal()) return;
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === 'l') {
        event.preventDefault();
        field.current?.focus();
        field.current?.select();
      }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [visible]);

  // Escape while the address is being written puts the page's own back, as a browser does; through the stack, so a
  // dialog over the pane is the one that closes.
  useEscapeLayer(visible && typed !== null, () => {
    setTyped(null);
    field.current?.blur();
  });

  const go = async (input: string) => {
    if (!panelAddress(input)) {
      useApp.getState().toast({ tone: 'error', title: t('browser.start.title'), detail: t('browser.notWeb') });
      return;
    }
    setTyped(null);
    field.current?.blur();
    await useBrowserPanel.getState().go(input);
  };

  const forget = async () => {
    if (!(await confirm({ title: t('browser.forget'), detail: t('browser.forget.confirm'), action: t('browser.forget') }))) return;
    try {
      await window.cortex.browserPanel.forget();
      useBrowserPanel.getState().dropPage();
      useApp.getState().toast({ tone: 'success', title: t('browser.forget.done') });
    } catch (err) {
      useApp.getState().toast({ tone: 'error', title: t('browser.forget'), detail: messageOf(err) });
    }
  };

  const loading = state.loading;
  return (
    <section className="flex min-w-0 flex-1 flex-col border-r border-zinc-100" aria-label={t('browser.start.title')} data-browser-pane>
      <div className="flex h-10 shrink-0 items-center gap-0.5 border-b border-zinc-100 px-2">
        <button type="button" className={ICON_BUTTON} onClick={() => void window.cortex.browserPanel.back()} disabled={!state.canGoBack} title={t('browser.back')} aria-label={t('browser.back')} data-browser-back>
          <ArrowLeft size={15} />
        </button>
        <button type="button" className={ICON_BUTTON} onClick={() => void window.cortex.browserPanel.forward()} disabled={!state.canGoForward} title={t('browser.forward')} aria-label={t('browser.forward')} data-browser-forward>
          <ArrowRight size={15} />
        </button>
        <button
          type="button"
          className={ICON_BUTTON}
          onClick={() => void (loading ? window.cortex.browserPanel.stop() : window.cortex.browserPanel.reload())}
          disabled={!state.url}
          title={t(loading ? 'browser.stop' : 'browser.reload')}
          aria-label={t(loading ? 'browser.stop' : 'browser.reload')}
          data-browser-reload
        >
          {loading ? <Square size={13} /> : <RotateCw size={14} />}
        </button>
        <form
          className="mx-1 min-w-0 flex-1"
          onSubmit={(event) => {
            event.preventDefault();
            void go(typed ?? state.url);
          }}
        >
          <input
            ref={field}
            value={typed ?? state.url}
            onChange={(event) => setTyped(event.target.value)}
            onFocus={(event) => event.target.select()}
            onBlur={() => setTyped(null)}
            placeholder={t('browser.address')}
            aria-label={t('browser.address')}
            spellCheck={false}
            className="h-7 w-full rounded-md border border-zinc-200 bg-paper-2 px-2.5 text-[12.5px] text-zinc-700 outline-none transition-colors focus:border-zinc-400"
            data-browser-address
          />
        </form>
        <Button
          tone="primary"
          className="!h-7 !px-2.5"
          onClick={() => void useBrowserPanel.getState().takePage()}
          disabled={!state.url || Boolean(state.failed) || taking}
          title={t('browser.add.title')}
          data-browser-add
        >
          {taking ? <Spinner size={11} /> : <FilePlus2 size={13} />}
          {t('browser.add')}
        </Button>
        <button type="button" className={ICON_BUTTON} onClick={() => void window.cortex.browserPanel.outside()} disabled={!state.url} title={t('browser.outside')} aria-label={t('browser.outside')} data-browser-outside>
          <ExternalLink size={14} />
        </button>
        <button type="button" className={ICON_BUTTON} onClick={() => void forget()} title={t('browser.forget')} aria-label={t('browser.forget')} data-browser-forget>
          <Trash2 size={14} />
        </button>
        <button type="button" className={ICON_BUTTON} onClick={() => useBrowserPanel.getState().hide()} title={t('browser.close')} aria-label={t('browser.close')} data-browser-close>
          <X size={15} />
        </button>
      </div>
      <AgentStrip agent={state.agent} />
      {state.download ? (
        <div className="flex shrink-0 items-center gap-2 border-b border-zinc-100 bg-paper-2 px-3 py-1.5 text-[12px] text-zinc-600" data-browser-download={state.download.state}>
          <Download size={13} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate" title={state.download.name}>
            {t(DOWNLOAD_SAID[state.download.state], { name: state.download.name })}
          </span>
          {state.download.state === 'refused' ? (
            <button type="button" className="shrink-0 font-semibold text-darkDelegation hover:underline" onClick={() => void window.cortex.browserPanel.downloadOutside()}>
              {t('browser.download.outside')}
            </button>
          ) : state.download.state === 'saved' ? (
            <button type="button" className="flex shrink-0 items-center gap-1 font-semibold text-darkDelegation hover:underline" onClick={() => void window.cortex.browserPanel.showDownloads()} data-browser-download-folder>
              <FolderOpen size={13} />
              {t('browser.download.folder')}
            </button>
          ) : null}
        </div>
      ) : null}
      <div ref={slot} className="relative min-h-0 flex-1 bg-white" data-browser-slot>
        {!state.url ? (
          <div className="flex h-full items-center justify-center p-8" data-browser-start>
            <div className="max-w-md text-center">
              <Globe size={28} className="mx-auto text-zinc-300" />
              <h2 className="mt-3 font-display text-2xl text-darkDelegation">{t('browser.start.title')}</h2>
              <p className="mt-2 text-[13px] leading-relaxed text-zinc-600">{t('browser.start.body')}</p>
              <p className="mt-3 text-[11.5px] leading-relaxed text-zinc-400">{t('browser.start.private')}</p>
            </div>
          </div>
        ) : state.failed ? (
          <div className="flex h-full items-center justify-center p-8" data-browser-failed>
            <div className="max-w-md text-center">
              <p className="text-[13px] text-zinc-600">{t('browser.failed', { description: state.failed.description })}</p>
              <p className="mt-1 truncate text-[11.5px] text-zinc-400">{state.failed.url}</p>
              <div className="mt-4 flex justify-center gap-2">
                <Button tone="primary" onClick={() => void go(state.failed?.url || state.url)}>
                  {t('browser.failed.again')}
                </Button>
                <Button tone="quiet" onClick={() => void window.cortex.browserPanel.outside()}>
                  {t('browser.outside')}
                </Button>
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}
