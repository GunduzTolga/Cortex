import { useState } from 'react';
import { Check, Download, RefreshCw, X } from 'lucide-react';
import { PART_MB, PART_NEEDS, type SetupPart, type SetupStatus, partsMissing, percentOfStep, wakePhraseLabel, withPart } from '@shared/setup';
import type { Key } from '../i18n';
import { useLanguage, useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { useSetup } from '../store/setup';
import { Progress } from './SetupSections';
import { Section } from './settingsParts';
import { Button, Spinner } from './ui';

/**
 * What there is to have, ticked once and set up in a row (electron/services/setupPlan.ts): on the first-run screen, and
 * in Settings where something is missing. Then the same list says how far it is.
 */

function useNames(): (part: SetupPart) => string {
  const t = useT();
  const english = useLanguage() === 'en';
  const phrase = wakePhraseLabel(useSetup((s) => s.status?.voice?.wakePhrase), english);
  return (part) => t(`plan.part.${part}` as Key, { phrase });
}

/** "2 GB", "415 MB": as a person reads it. */
function useSize(): (mb: number) => string {
  const english = useLanguage() === 'en';
  return (mb) => (mb >= 1000 ? `${(mb / 1000).toLocaleString(english ? 'en' : 'tr', { maximumFractionDigits: 1 })} GB` : `${mb} MB`);
}

/** The engine's own number once it is there; the known one before. */
const megabytes = (part: SetupPart, status: SetupStatus) =>
  (part === 'naturalVoice' ? status.voice?.natural?.downloadMb : part === 'meaning' ? status.meaning?.downloadMb : 0) || PART_MB[part];

export function PartsChooser({ status, onStarted }: { status: SetupStatus; onStarted?: () => void }) {
  const t = useT();
  const nameOf = useNames();
  const size = useSize();
  const wakeConsent = useApp((s) => s.settings.wakeConsent);
  const offered = partsMissing(status, wakeConsent);
  // Everything ticked, and what the person unticks kept as unticked: what is offered changes as the status is read again.
  const [left, setLeft] = useState<SetupPart[]>([]);
  const chosen = offered.filter((part) => !left.includes(part));
  const total = chosen.reduce((sum, part) => sum + megabytes(part, status), 0);
  const turn = (part: SetupPart, on: boolean) => {
    const next = withPart(chosen, part, on, offered);
    setLeft(offered.filter((one) => !next.includes(one)));
  };
  const start = async () => {
    if (await useSetup.getState().startPlan(chosen)) onStarted?.();
  };
  return (
    <div data-setup-parts>
      <ul className="space-y-1.5">
        {offered.map((part) => {
          const mb = megabytes(part, status);
          return (
            <li key={part}>
              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-darkDelegation/15 px-3.5 py-2.5 hover:border-darkDelegation/40">
                <input type="checkbox" className="mt-1 h-4 w-4 shrink-0 accent-darkDelegation" checked={chosen.includes(part)} onChange={(event) => turn(part, event.target.checked)} data-setup-part={part} />
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold text-darkDelegation">{nameOf(part)}</span>
                  <span className="block text-[12px] leading-snug text-zinc-500">
                    {t(`plan.part.${part}.hint` as Key)}
                    {part === 'memory' && !status.python ? ` ${t('plan.part.memory.python')}` : ''}
                  </span>
                </span>
                {mb ? <span className="mt-0.5 shrink-0 text-[11.5px] text-zinc-500">{t('plan.size', { size: size(mb) })}</span> : null}
              </label>
            </li>
          );
        })}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button tone="primary" disabled={!chosen.length || status.job !== null} onClick={() => void start()} data-setup-plan-start>
          <Download size={14} />
          {t('plan.start')}
        </Button>
        {total ? <span className="min-w-0 flex-1 text-[12px] text-zinc-500">{t('plan.total', { size: size(total) })}</span> : null}
      </div>
    </div>
  );
}

/** The parts of the plan, each as it stands: ready, being set up and how far, waiting, or not set up and why. */
export function PlanProgress() {
  const t = useT();
  const nameOf = useNames();
  const plan = useSetup((s) => s.plan);
  const steps = useSetup((s) => s.steps);
  if (!plan) return null;
  const failed = plan.failed.map((one) => one.part);
  return (
    <div data-setup-plan={plan.now ?? 'ended'}>
      <ul className="space-y-1">
        {plan.parts.map((part) => {
          const why = plan.failed.find((one) => one.part === part);
          // One whose need failed was never tried: it waits, it did not fail.
          const state = plan.done.includes(part) ? 'done' : why?.error ? 'failed' : plan.now === part ? 'now' : 'left';
          const need = PART_NEEDS[part];
          return (
            <li key={part} className="px-3 text-[13px]" data-setup-plan-part={part} data-state={state}>
              <div className="flex items-center gap-2">
                <span className="flex w-4 shrink-0 justify-center text-darkDelegation">
                  {state === 'done' ? <Check size={13} strokeWidth={3} /> : state === 'now' ? <Spinner size={12} /> : state === 'failed' ? <X size={13} className="text-red-700" /> : null}
                </span>
                <span className={state === 'left' ? 'text-zinc-500' : 'font-semibold text-darkDelegation'}>{nameOf(part)}</span>
                <span className={`text-[12px] ${state === 'failed' ? 'text-red-700' : 'text-zinc-500'}`}>{why && !why.error && need ? t('plan.state.needs', { part: nameOf(need) }) : t(`plan.state.${state}` as Key)}</span>
              </div>
              {why?.error ? <p className="ml-6 mt-0.5 text-[12px] leading-snug text-zinc-600">{why.error}</p> : null}
            </li>
          );
        })}
      </ul>
      {plan.now && steps ? <Progress key={steps.job} job={steps.job} lines={steps.lines} /> : null}
      {!plan.now && failed.length ? (
        <div className="mt-2 px-3">
          <Button tone="ghost" onClick={() => void useSetup.getState().startPlan(failed)} data-setup-plan-again>
            <RefreshCw size={13} />
            {t('plan.again')}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** In Settings, first: what is missing here, chosen and set up together; how it goes while it does. */
export function MissingSection({ status }: { status: SetupStatus | null }) {
  const t = useT();
  const plan = useSetup((s) => s.plan);
  const wakeConsent = useApp((s) => s.settings.wakeConsent);
  if (!status) return null;
  // The wake phrase alone is a choice made in Settings › Sesle yazma, not something missing.
  const missing = partsMissing(status, wakeConsent);
  // Shown until it ends, and after that only what failed and has not been set up since by its own button.
  const telling = Boolean(plan?.now) || Boolean(plan?.failed.some(({ part }) => missing.includes(part)));
  if (!telling && !missing.some((part) => part !== 'wake')) return null;
  return (
    <Section title={t('plan.missing')} data="missing">
      {telling ? (
        <PlanProgress />
      ) : (
        <div className="px-3">
          <p className="mb-2.5 text-[11.5px] leading-relaxed text-zinc-500">{t('plan.missing.hint')}</p>
          <PartsChooser status={status} />
        </div>
      )}
    </Section>
  );
}

/** In the window's bar while it goes on: which of how many, and how far; pressed, Settings. */
export function PlanPill() {
  const t = useT();
  const nameOf = useNames();
  const plan = useSetup((s) => s.plan);
  const steps = useSetup((s) => s.steps);
  if (!plan?.now) return null;
  const percent = steps?.lines.length ? percentOfStep(steps.lines[steps.lines.length - 1]) : null;
  return (
    <button
      type="button"
      onClick={() => useApp.getState().openSettings(true, 'general')}
      title={t('plan.pill.hint', { part: nameOf(plan.now) })}
      className="flex shrink-0 items-center gap-1.5 rounded-full border border-darkDelegation/25 bg-gold/20 px-2.5 py-0.5 text-[11px] font-semibold text-darkDelegation hover:border-darkDelegation"
      data-setup-pill={plan.now}
    >
      <Spinner size={11} />
      {t('plan.pill', { at: plan.parts.indexOf(plan.now) + 1, total: plan.parts.length })}
      {percent === null ? null : <span className="font-mono text-[10.5px]">%{percent}</span>}
    </button>
  );
}
