import { useState } from 'react';
import { Bug, Copy } from 'lucide-react';
import { useLanguage, useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { copyText } from './copyText';
import { reportLink, reportText, systemOf } from './reportText';
import { Section } from './settingsParts';
import { Button, inputClass } from './ui';

/**
 * A problem told to Cortex's makers (Settings › Hakkında): what the person writes, and under it the versions a fix
 * needs - the app, the engine, the system. All of it is shown before it goes anywhere; no note, name or folder is in
 * it, and nothing is sent from here: the browser opens the report's page, filled in, for the person to send.
 */

export function ReportProblem({ engine }: { engine: string | null }) {
  const t = useT();
  const language = useLanguage();
  const app = useApp((s) => s.version);
  const [words, setWords] = useState('');
  const text = reportText(words, { app, engine, system: systemOf(navigator.userAgent), language });
  return (
    <Section title={t('report.title')} data="report">
      <p className="mb-2 px-3 text-[11.5px] leading-relaxed text-zinc-500">{t('report.hint')}</p>
      <div className="px-3">
        <textarea className={`${inputClass} h-24 resize-none py-2`} value={words} maxLength={3500} placeholder={t('report.placeholder')} aria-label={t('report.title')} onChange={(event) => setWords(event.target.value)} data-report-words />
        <p className="mt-1.5 font-mono text-[10.5px] text-zinc-400" data-report-about>
          {text.split('\n').at(-1)}
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          <a href={reportLink(words, text)} target="_blank" rel="noreferrer" className="flex h-9 items-center gap-1.5 rounded-lg border-[1.5px] border-darkDelegation bg-gold px-3 text-[12px] font-semibold text-onGold hover:bg-signal" data-report-open>
            <Bug size={13} />
            {t('report.open')}
          </a>
          <Button
            tone="ghost"
            onClick={() => {
              copyText(text);
              useApp.getState().toast({ tone: 'success', title: t('report.copied') });
            }}
            data-report-copy
          >
            <Copy size={13} />
            {t('report.copy')}
          </Button>
        </div>
      </div>
    </Section>
  );
}
