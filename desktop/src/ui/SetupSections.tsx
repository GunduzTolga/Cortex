import { useEffect, useState } from 'react';
import { AudioLines, Check, Download, Keyboard, Mic, Play, RefreshCw, RotateCcw, Trash2 } from 'lucide-react';
import { COMMAND_WORDS, CPU_MODELS, HOTKEYS, VOICE_COMMANDS, WAKE_PHRASES, engineAction, hotkeyLabel, percentOfStep, wakePhraseLabel } from '@shared/setup';
import type { CpuModel, Hotkey, ListenerWord, MeaningStatus, NaturalVoiceStatus, PynVoice, SetupJob, SetupStatus, VoiceCommands, VoiceStatus, WakePhrase, WakeTrouble } from '@shared/setup';
import type { CallTimesSaid } from '@shared/voiceCall';
import type { Key } from '../i18n';
import { useLanguage, useT } from '../i18n/useT';
import { useApp } from '../store/app';
import { useSetup } from '../store/setup';
import { Row, SaveButton, Section, Segments } from './settingsParts';
import { Button, Spinner, Switch, inputClass } from './ui';
import { VoiceTest } from './VoiceTest';

/**
 * Cortex set up from the settings window (shared/setup.ts): the memory
 * engine in the vault, installed or updated from the package that came with
 * the app, and voice typing for yakala, with its steps shown as they come.
 * What is there to do is one button; nothing is asked of a terminal.
 */

const ENGINE_NAME: Record<'cuda' | 'vulkan' | 'islemci', Key> = {
  cuda: 'setup.voice.engine.cuda',
  vulkan: 'setup.voice.engine.vulkan',
  islemci: 'setup.voice.engine.islemci',
};

function Note({ children, tone = 'muted', data }: { children: React.ReactNode; tone?: 'muted' | 'error'; data?: string }) {
  return (
    <p className={`px-3 text-[11.5px] leading-relaxed ${tone === 'error' ? 'text-red-700' : 'text-zinc-500'}`} data-setup-note={data}>
      {children}
    </p>
  );
}

/** A bar: how far, or, without a percent, that something is going on. */
export function Bar({ percent }: { percent: number | null }) {
  return (
    <div
      className="mt-2 h-1.5 overflow-hidden rounded-full bg-zinc-200"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent ?? undefined}
      data-setup-bar={percent ?? 'busy'}
    >
      <div className={`h-full rounded-full bg-darkDelegation transition-[width] duration-500 ${percent === null ? 'setup-busy w-1/4' : ''}`} style={percent === null ? undefined : { width: `${percent}%` }} />
    </div>
  );
}

/** What a job said last, its spinner beside it; a download's percent as a bar. */
export function Progress({ job, lines }: { job: SetupJob; lines: string[] }) {
  const t = useT();
  const last = lines.length ? percentOfStep(lines[lines.length - 1]) : null;
  // How long it has run, so a step with no percent (Python's quiet installer) is seen moving (1 November).
  const [began] = useState(() => Date.now());
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.floor((Date.now() - began) / 1000);
  return (
    <div className="mx-3 mt-2 rounded-xl border border-zinc-100 bg-zinc-50 px-3 py-2" data-setup-progress={job}>
      <div className="flex items-center gap-2 text-[12px] font-semibold text-darkDelegation">
        <Spinner size={12} label={t('setup.working')} />
        {t(job === 'python' ? 'setup.python.working' : job === 'engine' ? 'setup.engine.working' : job === 'naturalVoice' ? 'setup.natural.working' : job === 'meaning' ? 'setup.meaning.working' : 'setup.voice.working')}
        <span className="ml-auto font-mono text-[11px] font-normal text-zinc-500" data-setup-elapsed>
          {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
        </span>
      </div>
      <Bar percent={last} />
      {lines.length ? (
        <ul className="mt-1.5 space-y-0.5 font-mono text-[11px] text-zinc-500">
          {lines.map((line, i) => (
            <li key={i} className="truncate">
              {line}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Why the Pythons found are not used, said before what to do about it: one too old, or a launcher with nothing behind it. */
export function pythonWantingText(t: ReturnType<typeof useT>, wanting: string | null): string | null {
  if (wanting === 'broken') return t('setup.python.broken');
  return wanting ? t('setup.python.tooOld', { version: wanting }) : null;
}

/** The engine's button, as there is something to do about it (shared/setup.ts, engineAction). */
export function engineButtonText(t: ReturnType<typeof useT>, engine: SetupStatus['engine']): string {
  const action = engineAction(engine);
  const bundled = engine.bundled ?? '';
  return action === 'update' ? t('setup.engine.update', { bundled }) : action === 'refresh' ? t('setup.engine.refresh') : action === 'migrate' ? t('setup.engine.migrate', { bundled }) : t('setup.engine.install');
}

function EngineSection({ status }: { status: SetupStatus }) {
  const t = useT();
  const steps = useSetup((s) => s.steps);
  const error = useSetup((s) => s.error);
  const run = useSetup((s) => s.run);
  const { installed, bundled } = status.engine;
  const busy = status.job !== null;
  const action = engineAction(status.engine);
  const wanting = pythonWantingText(t, status.pythonWanting);
  return (
    <Section title={t('setup.engine')} data="cortex">
      {!status.python ? (
        // Python offered here too, not only on the first-run screen: someone past it has nowhere else to find it (desktop-shell-1).
        <>
          <Note tone="error" data="no-python">
            {/* Why first - one too old, a launcher with nothing behind it, or none at all - then what the app can do. */}
            {wanting ? `${wanting} ` : status.pythonBundled ? `${t('setup.python.none')} ` : null}
            {status.pythonBundled ? (
              t('setup.python.bundled', { version: status.pythonBundled })
            ) : (
              <>
                {wanting ? null : `${t('setup.python.missing')} `}
                <a className="font-semibold underline" href="https://www.python.org/downloads/windows/" target="_blank" rel="noreferrer">
                  python.org
                </a>
              </>
            )}
          </Note>
          {status.pythonBundled ? (
            <div className="mt-2 px-3">
              <Button tone="ghost" disabled={busy} onClick={() => void run('python')} data-setup-python>
                <Download size={13} />
                {t('onboarding.python.install', { version: status.pythonBundled })}
              </Button>
            </div>
          ) : null}
        </>
      ) : installed ? (
        <Note data="installed">
          {action === 'update'
            ? t('setup.engine.older', { installed, bundled: bundled ?? '' })
            : action === 'refresh'
              ? t('setup.engine.stale', { installed })
              : action === 'migrate' || status.engine.legacy
                ? t('setup.engine.legacy', { installed, bundled: bundled ?? '' })
                : t('setup.engine.current', { installed })}
        </Note>
      ) : (
        <Note data="none">{bundled ? t('setup.engine.none') : t('setup.engine.noneNoPackage')}</Note>
      )}
      {status.python && action ? (
        <div className="mt-2 px-3">
          <Button tone="ghost" disabled={busy} onClick={() => void run('engine')} data-setup-engine={action}>
            {installed ? <RefreshCw size={13} /> : <Download size={13} />}
            {engineButtonText(t, status.engine)}
          </Button>
        </div>
      ) : null}
      {steps?.job === 'python' ? <Progress job="python" lines={steps.lines} /> : null}
      {steps?.job === 'engine' ? <Progress job="engine" lines={steps.lines} /> : null}
      {error?.job === 'engine' || error?.job === 'python' ? (
        <div className="mt-2">
          <Note tone="error" data={`${error.job}-error`}>
            {error.text}
          </Note>
        </div>
      ) : null}
      {status.meaning ? <MeaningBlock meaning={status.meaning} status={status} /> : null}
    </Section>
  );
}

/**
 * Meaning search (shared/setup.ts, MeaningStatus): what it does, what it fetches, and that it stays on this computer.
 * Installed, how much of the vault it has read.
 */
function MeaningBlock({ meaning, status }: { meaning: MeaningStatus; status: SetupStatus }) {
  const t = useT();
  const steps = useSetup((s) => s.steps);
  const error = useSetup((s) => s.error);
  const run = useSetup((s) => s.run);
  const remove = useSetup((s) => s.removeMeaning);
  const busy = status.job !== null;
  const going = steps?.job === 'meaning' || status.job === 'meaning';
  // While it reads the vault the count goes on under the person's eyes.
  const reading = meaning.installed && meaning.waiting > 0;
  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(() => {
      void window.cortex.setup.meaning().then(
        (next) => next && useSetup.setState((state) => (state.status ? { status: { ...state.status, meaning: next } } : {})),
        () => undefined,
      );
    }, 3000);
    return () => clearInterval(timer);
  }, [reading]);
  return (
    <div className="mt-3 border-t border-zinc-100 pt-3" data-setup-meaning={meaning.installed ? 'installed' : 'none'}>
      <Row label={t('setup.meaning.title')}>
        <span className="flex items-center gap-1.5 text-[12px] text-zinc-600" data-setup-meaning-state>
          <span className={`h-1.5 w-1.5 rounded-full ${meaning.installed ? 'bg-emerald-500' : 'bg-zinc-300'}`} />
          {meaning.installed ? t(meaning.waiting ? 'setup.meaning.reading' : 'setup.meaning.on', { count: meaning.passages, left: meaning.waiting }) : t('setup.meaning.off')}
        </span>
      </Row>
      <Note data="meaning">{t('setup.meaning.hint')}</Note>
      <div className="mt-2 px-3">
        {!meaning.installed || going ? (
          <Button tone="ghost" disabled={busy} onClick={() => void run('meaning')} data-setup-meaning-install>
            {going ? <Spinner size={12} /> : <Download size={13} />}
            {t('setup.meaning.install', { mb: meaning.downloadMb })}
          </Button>
        ) : (
          <Button tone="ghost" disabled={busy} onClick={() => void remove()} data-setup-meaning-remove>
            <Trash2 size={13} />
            {t('setup.meaning.remove')}
          </Button>
        )}
      </div>
      {going ? <Progress job="meaning" lines={steps?.job === 'meaning' ? steps.lines : []} /> : null}
      {error?.job === 'meaning' ? (
        <div className="mt-2">
          <Note tone="error" data="meaning-error">
            {error.text}
          </Note>
        </div>
      ) : null}
    </div>
  );
}

/** A command's words, comma separated; kept when the field is left or Enter is pressed. */
function CommandWords({ name, words, busy }: { name: keyof VoiceCommands; words: string[]; busy: boolean }) {
  const set = useSetup((s) => s.voice);
  const shown = words.join(', ');
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const asked = text
    .split(',')
    .map((one) => one.trim().replace(/\s+/g, ' '))
    .filter(Boolean);
  const changed = asked.join(', ') !== shown;
  const keep = () => {
    if (changed) void set({ commands: { [name]: asked } });
    else setText(shown);
  };
  return (
    <>
    {changed ? <SaveButton onSave={keep} data="setup-voice-command-save" /> : null}
    <input
      className={`${inputClass.replace('w-full', '')} h-8 w-56 shrink-0`}
      value={text}
      disabled={busy}
      maxLength={COMMAND_WORDS.most * (COMMAND_WORDS.longest + 2)}
      onChange={(event) => setText(event.target.value)}
      onBlur={keep}
      onKeyDown={(event) => {
        if (event.key === 'Enter') keep();
      }}
      data-setup-voice-command={name}
    />
    </>
  );
}

/** What can be said into yakala's window, each command's words editable. */
function VoiceCommandsBlock({ commands, busy }: { commands: VoiceCommands; busy: boolean }) {
  const t = useT();
  const set = useSetup((s) => s.voice);
  return (
    <div className="mt-3" data-setup-voice-commands>
      <h4 className="px-3 text-[12px] font-bold text-darkDelegation">{t('setup.voice.commands')}</h4>
      <Note>{t('setup.voice.commands.intro')}</Note>
      {VOICE_COMMANDS.map((name) => (
        <div key={name} className="flex items-start gap-3 px-3 py-1.5">
          <span className="min-w-0 flex-1">
            <span className="block text-[13px] font-semibold text-darkDelegation">{t(`setup.voice.cmd.${name}` as Key)}</span>
            <span className="block text-[11.5px] leading-snug text-zinc-500">{t(`setup.voice.cmd.${name}.hint` as Key)}</span>
          </span>
          <CommandWords name={name} words={commands[name]} busy={busy} />
        </div>
      ))}
      <div className="mt-1 px-3">
        <Button tone="ghost" disabled={busy} onClick={() => void set({ defaultCommands: true })} data-setup-voice-commands-reset>
          <RotateCcw size={13} />
          {t('setup.voice.commands.reset')}
        </Button>
      </div>
    </div>
  );
}

const WAKE_TROUBLE: Record<WakeTrouble, Key> = {
  mikrofon: 'setup.voice.wake.trouble.mikrofon',
  sessiz: 'setup.voice.wake.trouble.sessiz',
  model: 'setup.voice.wake.trouble.model',
};

/**
 * The voice getting ready, as yakala's listener says it: a model being fetched (how far), loading,
 * ready, or failed and tried again. The app opens at once while this goes on in the background:
 * here it is seen, not a voice that seems not to work. And what keeps it from working though it is
 * set up: no listener running, the wake phrase not hearing its microphone. The key another app holds
 * is said apart (`HotkeyBusy`): it is there with voice typing off too.
 */
export function VoiceHelperBar() {
  const t = useT();
  const english = useLanguage() === 'en';
  const listener = useSetup((s) => s.listener);
  const busy = useSetup((s) => s.listenerBusy);
  const restart = useSetup((s) => s.restartListener);
  const phrase = wakePhraseLabel(useSetup((s) => s.status?.voice?.wakePhrase), english);
  if (listener.missing) {
    // Nothing runs that hears the key, the phrase or the microphone: set up again, it starts (windows-e2e-5).
    return (
      <div className="mx-3 mt-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5" data-setup-voice-helper="calismiyor">
        <p className="text-[12px] font-semibold text-red-700">{t('setup.voice.listener.missing')}</p>
        <p className="mt-1 text-[11.5px] leading-relaxed text-zinc-600">{t('setup.voice.listener.missingHint', { phrase })}</p>
        <Button tone="ghost" className="mt-1.5" disabled={busy} onClick={() => void restart()} data-setup-voice-listener-restart>
          {busy ? <Spinner size={12} label={t('setup.working')} /> : <Play size={13} />}
          {t('setup.voice.listener.restart')}
        </Button>
      </div>
    );
  }
  const word = listener.word;
  if (!word || word.ses === 'yok' || word.ses === 'kapali') return null;
  return (
    <>
      <HelperState word={word} phrase={phrase} />
      <WakeTroubleNote word={word} english={english} />
      {word.uyandirma && word.mikrofon ? (
        <p className="px-3 text-[11.5px] leading-relaxed text-zinc-500" data-setup-voice-hears={word.tutan ?? ''}>
          {t(word.tutan === 'yardimci' ? 'setup.voice.hears.python' : 'setup.voice.hears', { microphone: word.mikrofon })}
        </p>
      ) : null}
    </>
  );
}

function HelperState({ word, phrase }: { word: ListenerWord; phrase: string }) {
  const t = useT();
  if (word.ses === 'hazir') {
    return (
      <p className="mx-3 mt-1 flex items-center gap-1.5 text-[12px] font-semibold text-good" data-setup-voice-helper="hazir">
        <Check size={13} strokeWidth={3} />
        {word.model ? t('setup.voice.helper.ready', { model: word.model }) : t('setup.voice.helper.readyBare')}
      </p>
    );
  }
  if (word.ses === 'hata') {
    return (
      <div className="mt-1" data-setup-voice-helper="hata">
        <Note tone="error">{t('setup.voice.helper.error', { message: word.mesaj })}</Note>
      </div>
    );
  }
  const percent = word.mb !== null && word.toplam ? Math.min(100, Math.floor((word.mb * 100) / word.toplam)) : null;
  return (
    <div className="mx-3 mt-2 rounded-xl border border-gold/50 bg-gold/10 px-3 py-2.5" data-setup-voice-helper="yukleniyor">
      <div className="flex items-center gap-2 text-[12px] font-semibold text-darkDelegation">
        <Spinner size={12} label={t('setup.working')} />
        {percent !== null ? t('setup.voice.helper.downloading', { mb: word.mb ?? 0, total: word.toplam ?? 0, percent }) : t('setup.voice.helper.loading')}
      </div>
      <Bar percent={percent} />
      <p className="mt-1.5 text-[11.5px] leading-relaxed text-zinc-500">{t('setup.voice.helper.hint', { phrase })}</p>
    </div>
  );
}

/** The wake phrase that cannot hear, and why (voice-4). */
function WakeTroubleNote({ word, english }: { word: ListenerWord; english: boolean }) {
  const t = useT();
  if (!word.uyandirma_sorun) return null;
  // The engine's sentence says what to do, Windows' privacy switch by name; it is Turkish.
  const why = !english && word.uyandirma_mesaj ? word.uyandirma_mesaj : t(WAKE_TROUBLE[word.uyandirma_sorun]);
  return (
    <div className="mt-1" data-setup-voice-wake-trouble={word.uyandirma_sorun}>
      <Note tone="error">{t('setup.voice.wake.trouble', { why })}</Note>
    </div>
  );
}

/**
 * The key another app holds, and the keys yakala can move to (yakala-6). Said with voice typing or without it: yakala's
 * listener holds the key either way, and the key is how most people take a note. Where the vault has its engine, which
 * sets yakala up again on the key chosen.
 */
export function HotkeyBusy() {
  const t = useT();
  const listener = useSetup((s) => s.listener);
  const busy = useSetup((s) => s.listenerBusy);
  const move = useSetup((s) => s.hotkey);
  if (listener.missing || listener.word?.kisayol !== 'mesgul') return null;
  const key = listener.hotkey ?? hotkeyLabel(HOTKEYS[0]);
  return (
    <div className="mx-3 mt-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5" data-setup-voice-key-busy>
      <p className="flex items-center gap-1.5 text-[12px] font-semibold text-red-700">
        <Keyboard size={13} />
        {t('setup.voice.key.busy', { key })}
      </p>
      <p className="mt-1 text-[11.5px] leading-relaxed text-zinc-600">{t('setup.voice.key.busyHint')}</p>
      <div className="mt-1.5 flex items-center gap-2">
        <Segments<Hotkey>
          label={t('setup.voice.key.choose')}
          data="setup-voice-key"
          chosen={HOTKEYS.find((one) => hotkeyLabel(one) === key) ?? null}
          onChoose={(spec) => {
            if (hotkeyLabel(spec) !== key) void move(spec);
          }}
          disabled={busy}
          options={HOTKEYS.map((one) => ({ id: one, label: hotkeyLabel(one) }))}
        />
        {busy ? <Spinner size={12} label={t('setup.working')} /> : null}
      </div>
    </div>
  );
}

/**
 * Pyn's own voice in the voice call (shared/setup.ts NaturalVoiceStatus): installed from here, a woman's or a man's
 * chosen, taken away from here. Whose it is and its license are said before anything is downloaded.
 */
function NaturalVoiceBlock({ natural, status }: { natural: NaturalVoiceStatus; status: SetupStatus }) {
  const t = useT();
  const steps = useSetup((s) => s.steps);
  const error = useSetup((s) => s.error);
  const run = useSetup((s) => s.run);
  const remove = useSetup((s) => s.removeNatural);
  const set = useSetup((s) => s.voice);
  const busy = status.job !== null;
  const language = (one: string) => t(one === 'en' ? 'setup.natural.english' : 'setup.natural.turkish');
  return (
    <div className="mt-3 border-t border-zinc-100 pt-3" data-setup-natural={natural.installed ? 'installed' : 'none'}>
      <Row label={t('setup.natural.title')}>
        <span className="flex items-center gap-1.5 text-[12px] text-zinc-600" data-setup-natural-state>
          <AudioLines size={13} />
          {natural.installed ? t('setup.natural.installed', { languages: natural.languages.map(language).join(', ') }) : t('setup.natural.none')}
        </span>
      </Row>
      <Note data="natural">{t('setup.natural.hint')}</Note>
      <CallTimesLine />
      <p className="mt-1 px-3 text-[11.5px] leading-relaxed text-zinc-500" data-setup-natural-license>
        {t('setup.natural.voice', { name: natural.name, source: natural.source })}{' '}
        {natural.licenseUrl ? (
          <a className="font-semibold underline" href={natural.licenseUrl} target="_blank" rel="noreferrer">
            {t('setup.natural.license', { license: natural.license })}
          </a>
        ) : (
          t('setup.natural.license', { license: natural.license })
        )}
      </p>
      {natural.installed && natural.voices.length > 1 ? (
        <div className="mt-1">
          <Row label={t('setup.natural.choose')}>
            <Segments<PynVoice>
              label={t('setup.natural.choose')}
              data="setup-natural-voice"
              chosen={natural.voice}
              onChoose={(voice) => {
                if (voice !== natural.voice) void set({ pynVoice: voice });
              }}
              disabled={busy}
              options={natural.voices.map((one) => ({ id: one, label: t(one === 'erkek' ? 'setup.natural.man' : 'setup.natural.woman') }))}
            />
          </Row>
          <Note>{t('setup.natural.choose.hint')}</Note>
        </div>
      ) : null}
      <div className="mt-2 flex flex-wrap gap-2 px-3">
        {!natural.installed || status.job === 'naturalVoice' ? (
          <Button tone="ghost" disabled={busy} onClick={() => void run('naturalVoice')} data-setup-natural-install>
            <Download size={13} />
            {t('setup.natural.install', { mb: natural.downloadMb })}
          </Button>
        ) : (
          <Button tone="ghost" disabled={busy} onClick={() => void remove()} data-setup-natural-remove>
            <Trash2 size={13} />
            {t('setup.natural.remove')}
          </Button>
        )}
      </div>
      {steps?.job === 'naturalVoice' ? <Progress job="naturalVoice" lines={steps.lines} /> : status.job === 'naturalVoice' ? <Progress job="naturalVoice" lines={[]} /> : null}
      {error?.job === 'naturalVoice' ? (
        <div className="mt-2">
          <Note tone="error" data="natural-error">
            {error.text}
          </Note>
        </div>
      ) : null}
    </div>
  );
}

/** Where the last voice calls' time went, once there were any: what is slow on this computer is said, not guessed. */
function CallTimesLine() {
  const t = useT();
  const language = useLanguage();
  const [times, setTimes] = useState<CallTimesSaid | null>(null);
  useEffect(() => void window.cortex.voiceCall.times().then(setTimes, () => undefined), []);
  if (!times) return null;
  const seconds = (ms: number) => (ms / 1000).toLocaleString(language === 'en' ? 'en' : 'tr', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return <Note data="call-times">{t('setup.voice.times', { turns: times.turns, pause: seconds(times.pause), write: seconds(times.write), answer: seconds(times.answer), voice: seconds(times.voice) })}</Note>;
}

/** "Sesi dene": the window that tries the voice, and whether the phrase was learnt from the person's own (VoiceTest.tsx). */
function VoiceTestBlock({ voice, busy }: { voice: VoiceStatus; busy: boolean }) {
  const t = useT();
  const language = useLanguage();
  const [open, setOpen] = useState(false);
  const day = voice.taught ? new Date(voice.taught * 1000).toLocaleDateString(language === 'en' ? 'en' : 'tr', { day: 'numeric', month: 'long' }) : null;
  return (
    <div className="mt-1">
      <Row label={t('setup.voice.test')}>
        <Button tone="ghost" disabled={busy} onClick={() => setOpen(true)} data-setup-voice-test>
          <AudioLines size={13} />
          {t('voiceTest.try')}
        </Button>
      </Row>
      <Note data="voice-test">{day ? t('setup.voice.test.taught', { day }) : t('setup.voice.test.hint')}</Note>
      <VoiceTest open={open} onClose={() => setOpen(false)} voice={voice} />
    </div>
  );
}

function VoiceSection({ status }: { status: SetupStatus }) {
  const t = useT();
  const english = useLanguage() === 'en';
  const steps = useSetup((s) => s.steps);
  const error = useSetup((s) => s.error);
  const run = useSetup((s) => s.run);
  const set = useSetup((s) => s.voice);
  const voice = status.voice;
  const busy = status.job !== null;
  // Listening all the time counts once it is allowed here: on in the engine without it, the microphone does not listen.
  const wakeConsent = useApp((s) => s.settings.wakeConsent);
  // The voice helper failing to start, again and again (an environment left half built, a Python removed since): set
  // up again from here, which mends its environment, where before nothing in the app could (voice-8).
  const helperFailing = useSetup((s) => s.listener.word?.ses === 'hata');
  return (
    <Section title={t('setup.voice')} data="voice">
      {status.engine.installed ? <HotkeyBusy /> : null}
      {!status.engine.installed ? (
        <Note data="needs-engine">{t('setup.voice.needsEngine')}</Note>
      ) : !voice ? (
        status.job === 'voice' ? null : <Note data="old-engine">{t('setup.voice.oldEngine')}</Note>
      ) : voice.installed ? (
        <>
          {voice.on ? <VoiceHelperBar /> : null}
          {voice.rehearses ? <VoiceTestBlock voice={voice} busy={busy} /> : null}
          <Switch checked={voice.on} onChange={(on) => void set({ on })} label={t('setup.voice.on')} hint={t('setup.voice.on.hint')} data-setup-voice-on />
          <Switch checked={voice.auto} onChange={(auto) => void set({ auto })} label={t('setup.voice.auto')} hint={t('setup.voice.auto.hint')} data-setup-voice-auto />
          <Switch
            checked={voice.wake && wakeConsent}
            onChange={(wake) => void set({ wake })}
            label={t('setup.voice.wake', { phrase: wakePhraseLabel(voice.wakePhrase, english) })}
            hint={t('setup.voice.wake.hint', { phrase: wakePhraseLabel(voice.wakePhrase, english) })}
            data-setup-voice-wake
          />
          <Row label={t('setup.voice.phrase')}>
            <Segments<WakePhrase>
              label={t('setup.voice.phrase')}
              data="setup-voice-phrase"
              chosen={voice.wakePhrase}
              onChoose={(wakePhrase) => void set({ wakePhrase })}
              options={WAKE_PHRASES.map((phrase) => ({ id: phrase, label: phrase === 'ikisi' ? t('setup.voice.phrase.both') : wakePhraseLabel(phrase) }))}
            />
          </Row>
          <Note data="phrase">{t(voice.wakePhrase === 'hey pyn' ? 'setup.voice.phrase.hey' : voice.wakePhrase === 'ikisi' ? 'setup.voice.phrase.ikisi' : 'setup.voice.phrase.notAl')}</Note>
          <Note data="engine">{t('setup.voice.engine', { engine: t(ENGINE_NAME[voice.engine]), model: voice.model ?? '' })}</Note>
          {voice.engine === 'islemci' && voice.cpuModel ? (
            // On the processor, the model is a choice between quick and accurate: large-v3-turbo took half a minute a sentence on a laptop.
            <>
              <Row label={t('setup.voice.cpuModel')}>
                <Segments<CpuModel>
                  label={t('setup.voice.cpuModel')}
                  data="setup-voice-cpu-model"
                  chosen={voice.cpuModel}
                  onChoose={(cpuModel) => void set({ cpuModel })}
                  options={CPU_MODELS.map((one) => ({ id: one, label: t(one === 'small' ? 'setup.voice.cpuModel.small' : 'setup.voice.cpuModel.large') }))}
                />
              </Row>
              <Note data="cpu-model">{t('setup.voice.cpuModel.hint')}</Note>
            </>
          ) : null}
          {voice.commands ? <VoiceCommandsBlock commands={voice.commands} busy={busy} /> : null}
          {voice.readsFiles === false ? <Note data="update">{t('setup.voice.update.hint')}</Note> : null}
          {voice.readsFiles !== false && voice.earlierModel ? <Note data="lighter">{t('setup.voice.lighter.hint')}</Note> : null}
          {voice.calls && voice.natural ? <NaturalVoiceBlock natural={voice.natural} status={status} /> : null}
        </>
      ) : (
        <Note data="not-installed">{t('setup.voice.intro')}</Note>
      )}
      {voice?.installed && voice.readsFiles !== false && helperFailing ? <Note data="repair">{t('setup.voice.repair.hint')}</Note> : null}
      {status.engine.installed && status.python && (status.job === 'voice' || (voice && (!voice.installed || voice.readsFiles === false || helperFailing || voice.earlierModel))) ? (
        <div className="mt-2 px-3">
          <Button tone="ghost" disabled={busy} onClick={() => void run('voice')} data-setup-voice>
            <Mic size={13} />
            {t(
              !voice?.installed
                ? 'setup.voice.install'
                : voice.readsFiles === false
                  ? 'setup.voice.update'
                  : helperFailing
                    ? 'setup.voice.repair'
                    : voice.earlierModel
                      ? 'setup.voice.lighter'
                      : 'setup.voice.repair',
            )}
          </Button>
        </div>
      ) : null}
      {steps?.job === 'voice' ? <Progress job="voice" lines={steps.lines} /> : status.job === 'voice' ? <Progress job="voice" lines={[]} /> : null}
      {error?.job === 'voice' ? (
        <div className="mt-2">
          <Note tone="error" data="voice-error">
            {error.text}
          </Note>
        </div>
      ) : null}
    </Section>
  );
}

/** The setup's status read while the settings are open, and again when the person comes back to the window. */
export function useSetupStatus(open: boolean): SetupStatus | null {
  const status = useSetup((s) => s.status);
  const refresh = useSetup((s) => s.refresh);
  useEffect(() => {
    if (!open) return;
    void refresh();
    // Back from where Python or a model was installed: read again, not at the app's next start.
    const back = () => void refresh();
    window.addEventListener('focus', back);
    return () => window.removeEventListener('focus', back);
  }, [open, refresh]);
  return status?.vault ? status : null;
}

/** Cortex's engine in the vault, and meaning search. */
export function CortexSetup({ status }: { status: SetupStatus | null }) {
  return status ? <EngineSection status={status} /> : null;
}

/** Voice typing, where it is for (Windows). */
export function VoiceSetup({ status }: { status: SetupStatus | null }) {
  return status?.voiceSupported ? <VoiceSection status={status} /> : null;
}
