import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Bot, Brain, Building2, Check, CloudCog, FolderOpen, Globe, Info, KeyRound, ListChecks, Mic, Presentation, Send, SlidersHorizontal, Sunrise } from 'lucide-react';
import { RELEASES_PAGE } from '@shared/api';
import { useChat } from '../chat/chatStore';
import { useT } from '../i18n/useT';
import type { Key } from '../i18n';
import { type SettingsPart, useApp } from '../store/app';
import { useSaved } from '../store/saved';
import { useSetup } from '../store/setup';
import { BrowserLinkSection } from './BrowserLinkSection';
import { DailyWorkSection } from './DailyWorkSection';
import { LanguageSwitch } from './LanguageSwitch';
import { McpSection } from './McpSection';
import { OfficeTalkSection } from './OfficeTalkSection';
import { ReportProblem } from './ReportProblem';
import { UpdateRow } from './AppUpdate';
import { MissingSection } from './SetupParts';
import { CortexSetup, useSetupStatus, VoiceSetup } from './SetupSections';
import { ServerSection } from './ServerSection';
import { TelegramSection } from './TelegramSection';
import { Row, SaveButton, Section, Segments } from './settingsParts';
import { Button, Modal, Switch, inputClass } from './ui';

/**
 * The app's settings, from the gear in the top bar or Ctrl+,: their parts by name down the side and one of them shown
 * at a time - they were one list of eleven parts, some 2,400 pixels long. The language
 * and the vault, how the notes tree shows the vault, the AI tools' sign-ins,
 * and Cortex's own setup, its engine in the vault and voice typing
 * (SetupSections.tsx), so that nothing is installed from a terminal, the vault
 * connected to the person's AI tools through its MCP gate (McpSection), Cortex Browser's leave to ask Pyn here (BrowserLinkSection), what this computer does in a server's place (DailyWorkSection), and notes
 * from the phone through Telegram (TelegramSection). Each change is the main process's to keep (electron/services/settings.ts)
 * and takes effect at once; there is nothing to save.
 */

const PARTS: ReadonlyArray<{ id: SettingsPart; name: Key; icon: ReactNode }> = [
  { id: 'general', name: 'settings.general', icon: <SlidersHorizontal size={14} /> },
  { id: 'ai', name: 'settings.ai', icon: <Bot size={14} /> },
  { id: 'cortex', name: 'setup.engine', icon: <Brain size={14} /> },
  { id: 'daily', name: 'daily.title', icon: <Sunrise size={14} /> },
  { id: 'voice', name: 'setup.voice', icon: <Mic size={14} /> },
  { id: 'server', name: 'server.title', icon: <CloudCog size={14} /> },
  { id: 'telegram', name: 'telegram.title', icon: <Send size={14} /> },
  { id: 'browser', name: 'settings.browserLink', icon: <Globe size={14} /> },
  { id: 'office', name: 'settings.office', icon: <Building2 size={14} /> },
  { id: 'about', name: 'settings.about', icon: <Info size={14} /> },
];

/** One part, drawn and kept drawn while another is in front: what it read is not read again at every look. */
function Part({ id, shown, children }: { id: SettingsPart; shown: SettingsPart; children: ReactNode }) {
  return (
    <div hidden={id !== shown} data-settings-part={id}>
      {children}
    </div>
  );
}

/** The parts that have anything in them: one with nothing to set here (voice typing off Windows) has no name down the side. */
function useFilled(box: React.RefObject<HTMLDivElement | null>, open: boolean): ReadonlySet<string> {
  const [filled, setFilled] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    const element = box.current;
    if (!open || !element) return;
    const look = () => {
      const now = [...element.querySelectorAll<HTMLElement>('[data-settings-part]')].filter((one) => one.querySelector('[data-settings-section]')).map((one) => one.dataset.settingsPart ?? '');
      setFilled((had) => (now.length === had.size && now.every((one) => had.has(one)) ? had : new Set(now)));
    };
    look();
    const watcher = new MutationObserver(look);
    watcher.observe(element, { childList: true, subtree: true });
    return () => watcher.disconnect();
  }, [box, open]);
  return filled;
}

export function SettingsDialog() {
  const t = useT();
  const open = useApp((s) => s.settingsOpen);
  const settings = useApp((s) => s.settings);
  const vault = useApp((s) => s.vault.vault);
  const version = useApp((s) => s.version);
  const close = () => useApp.getState().openSettings(false);
  const set = useApp.getState().setSettings;
  const setup = useSetupStatus(open);
  const asked = useApp((s) => s.settingsPart);
  const box = useRef<HTMLDivElement>(null);
  const filled = useFilled(box, open);
  // A part asked for that has nothing in it here: the first one.
  const part = filled.size && !filled.has(asked) ? 'general' : asked;
  useEffect(() => {
    box.current?.closest('[data-modal-body]')?.scrollTo({ top: 0 });
  }, [part]);
  const side = (
    <nav aria-label={t('settings.title')} className="space-y-0.5" data-settings-nav>
      {PARTS.filter((one) => filled.has(one.id)).map((one) => (
        <button
          key={one.id}
          type="button"
          onClick={() => useApp.getState().openSettings(true, one.id)}
          aria-current={one.id === part ? 'page' : undefined}
          className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left text-[12.5px] transition-colors ${one.id === part ? 'bg-zinc-100 font-semibold text-darkDelegation' : 'text-zinc-500 hover:bg-zinc-50 hover:text-darkDelegation'}`}
          data-settings-go={one.id}
        >
          <span className="shrink-0">{one.icon}</span>
          <span className="min-w-0">{t(one.name)}</span>
        </button>
      ))}
    </nav>
  );
  return (
    <Modal open={open} title={t('settings.title')} onClose={close} width="max-w-3xl" status={<SavedNote />} side={side}>
      <div data-settings ref={box}>
        <Part id="general" shown={part}>
          <MissingSection status={setup} />
          <Section title={t('settings.general')} data="general">
            <Row label={t('settings.language')}>
              <LanguageSwitch />
            </Row>
            <Row label={t('settings.name')}>
              <NameField />
            </Row>
            <Row label={t('settings.theme')}>
              <Segments
                options={[
                  { id: 'system', label: t('settings.theme.system') },
                  { id: 'light', label: t('settings.theme.light') },
                  { id: 'dark', label: t('settings.theme.dark') },
                ]}
                chosen={settings.theme}
                onChoose={(theme) => void set({ theme })}
                label={t('settings.theme')}
                data="settings-theme"
              />
            </Row>
            <Switch checked={settings.background} onChange={(on) => void set({ background: on })} label={t('settings.background')} hint={t('settings.background.hint')} data-settings-background />
            {vault ? (
              <Row label={t('settings.vault')}>
                <span className="min-w-0 truncate text-[12px] text-zinc-500" data-settings-vault>
                  {vault.name}
                </span>
                <Button tone="ghost" className="h-8 shrink-0" onClick={() => void useApp.getState().chooseVault(t('app.vault.failed'))} data-settings-vault-change>
                  <FolderOpen size={13} />
                  {t('settings.vault.change')}
                </Button>
              </Row>
            ) : null}
            {vault ? <SampleRow close={close} /> : null}
          </Section>
          <Section title={t('settings.notes')} data="notes">
            <Switch checked={settings.allFiles} onChange={(on) => void set({ allFiles: on })} label={t('settings.allFiles')} hint={t('settings.allFiles.hint')} data-settings-all-files />
            <Switch checked={settings.nameIcons} onChange={(on) => void set({ nameIcons: on })} label={t('settings.nameIcons')} hint={t('settings.nameIcons.hint')} data-settings-name-icons />
          </Section>
        </Part>
        <Part id="ai" shown={part}>
          <Section title={t('settings.ai')} data="ai">
            <p className="mb-2.5 px-3 text-[11.5px] leading-relaxed text-zinc-500">{t('settings.ai.hint')}</p>
            <div className="px-3">
              <Button
                tone="ghost"
                onClick={() => {
                  close();
                  useChat.getState().openAuth();
                }}
                data-settings-auth
              >
                <KeyRound size={13} />
                {t('auth.manage')}
              </Button>
            </div>
          </Section>
          <McpSection open={open} />
        </Part>
        <Part id="cortex" shown={part}>
          <CortexSetup status={setup} />
        </Part>
        <Part id="daily" shown={part}>
          <DailyWorkSection open={open} />
        </Part>
        <Part id="voice" shown={part}>
          <VoiceSetup status={setup} />
        </Part>
        <Part id="server" shown={part}>
          <ServerSection open={open} onClose={close} />
        </Part>
        <Part id="telegram" shown={part}>
          <TelegramSection open={open} />
        </Part>
        <Part id="browser" shown={part}>
          <BrowserLinkSection open={open} />
        </Part>
        <Part id="office" shown={part}>
          <OfficeTalkSection />
        </Part>
        <Part id="about" shown={part}>
          <Section title={t('settings.onboarding')} data="onboarding">
            <div className="px-3">
              <Button
                tone="ghost"
                onClick={() => {
                  close();
                  useSetup.setState({ again: true });
                  void set({ onboarded: false });
                }}
                data-settings-onboarding
              >
                <ListChecks size={13} />
                {t('settings.onboarding.open')}
              </Button>
            </div>
          </Section>
          <Section title={t('settings.about')} data="about">
            <p className="px-3 font-mono text-[12px] text-zinc-500">{t('settings.version', { version })}</p>
            <UpdateRow version={version} />
            {/* The app's own update (electron/services/updater.ts): off, nothing is asked of GitHub; the installers' page is always a click away. */}
            <Switch checked={settings.autoUpdate} onChange={(on) => void set({ autoUpdate: on })} label={t('settings.autoUpdate')} hint={t('settings.autoUpdate.hint')} data-settings-auto-update />
            <p className="px-3 pt-1 text-[11.5px]">
              <a className="font-semibold text-zinc-600 underline" href={RELEASES_PAGE} target="_blank" rel="noreferrer" data-settings-releases>
                {t('settings.releases')}
              </a>
            </p>
          </Section>
          <ReportProblem engine={setup?.engine.installed ?? null} />
        </Part>
      </div>
    </Modal>
  );
}

/** The sample vault (electron/services/sampleVault.ts): opened to show Cortex to somebody, and left again. */
function SampleRow({ close }: { close: () => void }) {
  const t = useT();
  const sample = useApp((s) => s.vault.sample === true);
  return (
    <>
      <Row label={t('settings.sample')}>
        <Button
          tone="ghost"
          className="h-8 shrink-0"
          onClick={() => {
            close();
            void useApp.getState().sampleVault(!sample, t('app.vault.failed'));
          }}
          data-settings-sample={sample ? 'leave' : 'open'}
        >
          <Presentation size={13} />
          {t(sample ? 'app.sample.leave' : 'settings.sample.open')}
        </Button>
      </Row>
      <p className="px-3 text-[11.5px] leading-relaxed text-zinc-500">{t('settings.sample.hint')}</p>
    </>
  );
}

/** How Pyn and the office address the person: kept when the field is left or Enter is pressed. */
/** "Kaydedildi" for a moment after a setting is kept: every change is kept at once, and says so. */
function SavedNote() {
  const t = useT();
  const at = useSaved((s) => s.at);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (!at) return;
    setShown(true);
    const timer = setTimeout(() => setShown(false), 2200);
    return () => clearTimeout(timer);
  }, [at]);
  return (
    <span
      role="status"
      aria-live="polite"
      className={`flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 transition-opacity ${shown ? 'opacity-100' : 'opacity-0'}`}
      data-settings-saved={shown ? 'shown' : 'hidden'}
    >
      <Check size={12} />
      {t('settings.saved')}
    </span>
  );
}

function NameField() {
  const t = useT();
  const saved = useApp((s) => s.settings.userName);
  const [name, setName] = useState(saved ?? '');
  useEffect(() => setName(saved ?? ''), [saved]);
  // Compared as the main process keeps a name (settings.ts tidyName: spaces run together): compared trimmed only,
  // "Deniz  Hanım" stayed "changed" against the kept "Deniz Hanım" and its Save button never went (29 October).
  // Any white space, as tidyName's \s is: a pasted non-breaking space or a tab kept the button there too (30 October).
  const tidy = (value: string) => value.replace(/\s+/g, ' ').trim();
  const changed = tidy(name) !== (saved ?? '');
  const keep = () => {
    if (changed) void useApp.getState().setSettings({ userName: tidy(name) || null });
  };
  // The dialog closed with Escape takes the field away without a blur: a name typed and not yet kept is kept then.
  const latest = useRef(keep);
  latest.current = keep;
  useEffect(() => () => latest.current(), []);
  return (
    <>
    {changed ? <SaveButton onSave={keep} data="settings-name-save" /> : null}
    <input
      className={`${inputClass.replace('w-full', '')} h-8 w-56 shrink-0`}
      value={name}
      maxLength={40}
      placeholder={t('settings.name.placeholder')}
      onChange={(event) => setName(event.target.value)}
      onBlur={keep}
      onKeyDown={(event) => {
        if (event.key === 'Enter') keep();
      }}
      data-settings-name
    />
    </>
  );
}
