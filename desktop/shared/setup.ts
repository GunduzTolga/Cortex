/**
 * Setting Cortex up from the app, never from a terminal: the vault's memory
 * engine, installed or updated from the package that came with the app, and
 * voice typing for yakala (Windows). Each job runs the vault's own engine
 * (`beyin.py`) in the main process (electron/services/setup.ts); the window
 * starts it and is told how it goes.
 */

/** What writes speech: an NVIDIA card (CUDA), an AMD or Intel Arc card (Vulkan, whisper.cpp), or the processor. */
export type VoiceEngine = 'cuda' | 'vulkan' | 'islemci';

/** What writes on the processor: `small`, quick, or `large-v3-turbo`, more accurate and far slower there (beyin_v3_ses.CPU_MODELS). */
export type CpuModel = 'small' | 'large-v3-turbo';
export const CPU_MODELS: readonly CpuModel[] = ['small', 'large-v3-turbo'];

export interface VoiceStatus {
  installed: boolean;
  /** Voice typing on in yakala. */
  on: boolean;
  /** "Pyn, not al" opens yakala; while on, the microphone listens all the time. */
  wake: boolean;
  /** Yakala's window listens as it opens; typing lets the microphone go. */
  auto: boolean;
  engine: VoiceEngine;
  /** The model and where it runs, as the engine says it: `large-v3-turbo (ekran kartı, Vulkan)`. */
  model: string | null;
  /** The spoken commands' words; null from an engine that cannot set them yet. */
  commands: VoiceCommands | null;
  /** What opens yakala while the microphone listens all the time. */
  wakePhrase: WakePhrase;
  /** A recorded file can be written out (a Telegram voice note); false for a whisper.cpp setup from before 1.0.26, which `kur` again mends. */
  readsFiles?: boolean;
  /** On the processor, which model writes (`ses ayar --islemci-modeli`); null from an engine that cannot choose. */
  cpuModel?: CpuModel | null;
  /** The card writes with an earlier version's larger model file (the full large-v3-turbo): setting voice typing up again fetches the lighter one. */
  earlierModel?: boolean;
  /** The engine holds a voice call with the desktop app (`ses sohbet`); false from one before it. */
  calls?: boolean;
  /** The engine writes a meeting down (`ses toplanti`); false from one before it. */
  meets?: boolean;
  /** The settings' "Sesi dene" (`ses deneme`, shared/rehearsal.ts); false from an engine before it. */
  rehearses?: boolean;
  /** When "Hey Pyn" was learnt from the person's own voice, in the epoch's seconds; null where it was not. */
  taught?: number | null;
  /** Pyn's own voice in that call (`ses dogal-ses`); null from an engine before it. */
  natural?: NaturalVoiceStatus | null;
}

/** A language the call speaks, and Pyn's voice with it. */
export type NaturalLanguage = 'tr' | 'en';

/** The voices Pyn can answer a call in (`ses ayar --pyn-sesi`): a woman's, a man's. */
export type PynVoice = 'kadin' | 'erkek';
export const PYN_VOICES: readonly PynVoice[] = ['kadin', 'erkek'];

/**
 * Pyn's own voice in the voice call: Supertonic 3, on this computer, installed into voice typing's environment by
 * `beyin.py ses dogal-ses kur`; until it is, the call speaks with Windows' voice.
 */
export interface NaturalVoiceStatus {
  installed: boolean;
  /** The languages it speaks in now. */
  languages: NaturalLanguage[];
  /** About how much installing it downloads, in MB. */
  downloadMb: number;
  /** What it is, whose, and its license (`OpenRAIL-M`), said before anything is downloaded. */
  name: string;
  source: string;
  license: string;
  /** Where that license is read; empty where the engine names no web address. */
  licenseUrl: string;
  /** The voice chosen, and the ones there are to choose from. */
  voice: PynVoice | null;
  voices: PynVoice[];
}

/** The wake phrases there are: Pyn's name first, or last, or either of the two ('ikisi'). */
export type WakePhrase = 'pyn not al' | 'hey pyn' | 'ikisi';
export const WAKE_PHRASES: readonly WakePhrase[] = ['pyn not al', 'hey pyn', 'ikisi'];

/** What a new setup listens for, said before there is an engine to ask (beyin_v3_ses.py, DEFAULTS; held to it by tests/setupPlan.test.ts). */
export const WAKE_DEFAULT: WakePhrase = 'ikisi';

/** A wake phrase as a person says it, in quotes: “Pyn, not al”, “Hey Pyn”, or both. */
export function wakePhraseLabel(asked: WakePhrase | null | undefined, english = false): string {
  const phrase = asked ?? WAKE_DEFAULT;
  if (phrase === 'ikisi') return `“Hey Pyn” ${english ? 'or' : 'ya da'} “Pyn, not al”`;
  return phrase === 'hey pyn' ? '“Hey Pyn”' : '“Pyn, not al”';
}

/** What can be said into yakala's window, each by the words set for it (`ses ayar --komutlar`). */
export interface VoiceCommands {
  /** Writes and saves; at a sentence's end too ("…, kaydet"). */
  kaydet: string[];
  /** The picture copied last goes with the note; at a sentence's end too. */
  resim_ekle: string[];
  /** Save too, but only right after Pyn's name ("Pyn, gönder"): anywhere else they are the note's words. */
  adla_kaydet: string[];
  /** Takes the last word back; at a sentence's end too. */
  kelime_sil: string[];
  /** Takes the last sentence back; at a sentence's end too. */
  cumle_sil: string[];
  /** Empties the field, said alone. */
  sil: string[];
  /** Closes the window without saving, said alone. */
  iptal: string[];
}

export const VOICE_COMMANDS = ['kaydet', 'adla_kaydet', 'resim_ekle', 'kelime_sil', 'cumle_sil', 'sil', 'iptal'] as const;

/** A command's words as a person may set them; the engine checks them again. */
export const COMMAND_WORDS = { most: 8, longest: 40 } as const;

export interface VoicePatch {
  on?: boolean;
  wake?: boolean;
  auto?: boolean;
  /** Each command given takes these words; the others keep theirs. */
  commands?: Partial<VoiceCommands>;
  /** Every command back to its first words. */
  defaultCommands?: boolean;
  wakePhrase?: WakePhrase;
  cpuModel?: CpuModel;
  /** The voice Pyn answers the next call in. */
  pynVoice?: PynVoice;
}

export type SetupJob = 'python' | 'engine' | 'voice' | 'naturalVoice' | 'meaning';

/**
 * Meaning search as the vault's engine reports it (`beyin.py anlam durum`): a small model on this computer that finds
 * notes by what they say, not only by the words of the question. Optional; one install for every vault.
 */
export interface MeaningStatus {
  installed: boolean;
  /** About how much installing it downloads. */
  downloadMb: number;
  /** Passages of this vault read so far, and those still waiting. */
  passages: number;
  waiting: number;
}

export interface SetupStatus {
  /** A Python the engine can run on was found - one that runs, 3.11 or newer; without one nothing below can run. */
  python: boolean;
  /**
   * Why the Pythons found are not used, when none is: the newest one's version where it is too old ("3.10"), 'broken'
   * where they do not run (a `py` launcher left behind when Python was uninstalled); null when none was found.
   */
  pythonWanting: string | null;
  /** The version of the Python the app came with, to install where there is none; null when it has none with it. */
  pythonBundled: string | null;
  /** A vault is chosen. */
  vault: boolean;
  engine: EngineStatus;
  /** Voice typing as the vault's engine reports it; null where its engine has none (or there is no engine). */
  voice: VoiceStatus | null;
  /** Voice typing is for Windows only (yakala's window and hotkey are). */
  voiceSupported: boolean;
  /** Meaning search; null where the vault's engine has none. */
  meaning: MeaningStatus | null;
  /** The job going on, one at a time. */
  job: SetupJob | null;
}

export interface EngineStatus {
  /** The version of the vault's engine; null where the vault has none. */
  installed: string | null;
  /** The version that came with the app, to install or update from; null when the app has none with it. */
  bundled: string | null;
  /**
   * The vault's engine is the predecessor project's (stamped 2.x or 3.x, before Cortex began again at 1.0): it looks
   * newer than any Cortex, and its updater refuses Cortex's package, so it moves to Cortex once by the package's own
   * installer (beyin.md, 3a).
   */
  legacy?: boolean;
  /**
   * The vault's engine has the version that came with the app but not its files: a build given out under an unchanged
   * version (the package's digests against what the vault's installer last wrote, `<state>/v3-install.json`).
   */
  stale?: boolean;
}

/**
 * What there is to do about the vault's engine, one answer for every place that offers it (the settings, the first-run
 * screen, the toast at the start): install it, update it to a newer version, refresh it to the files that came with the
 * app under the same version, move a predecessor's to Cortex; null when nothing.
 */
export function engineAction(engine: EngineStatus | null | undefined): 'install' | 'update' | 'refresh' | 'migrate' | null {
  if (!engine?.bundled) return null;
  if (!engine.installed) return 'install';
  if (engine.legacy) return 'migrate';
  if (engine.bundled.localeCompare(engine.installed, undefined, { numeric: true }) > 0) return 'update';
  return engine.stale ? 'refresh' : null;
}

/** How a job goes: a step as the engine says it, then its end. */
export type SetupPush =
  | { job: SetupJob; step: string }
  /** `planned`: one of several set up in a row (SetupPlan), whose end is what is told. */
  | { job: SetupJob; done: true; ok: boolean; error?: string; warning?: string; planned?: true };

/**
 * What the person chooses to have, in the order it is set up: Pyn's memory in the vault (with Python where there is none),
 * voice typing, Pyn's own voice, "Hey Pyn", meaning search. Chosen once, set up in a row without them
 * (electron/services/setupPlan.ts).
 */
export const SETUP_PARTS = ['memory', 'voice', 'naturalVoice', 'wake', 'meaning'] as const;
export type SetupPart = (typeof SETUP_PARTS)[number];

/** What a part cannot do without: chosen with it, and not begun where that one failed. */
export const PART_NEEDS: Readonly<Partial<Record<SetupPart, SetupPart>>> = { voice: 'memory', naturalVoice: 'voice', wake: 'voice', meaning: 'memory' };

/** The choice after one is ticked or unticked: what it needs comes with it where that is not there yet, what needs it goes. */
export function withPart(chosen: readonly SetupPart[], part: SetupPart, on: boolean, offered: readonly SetupPart[]): SetupPart[] {
  const next = new Set(chosen);
  if (on) for (let one: SetupPart | undefined = part; one; one = PART_NEEDS[one]) next.add(one);
  else {
    next.delete(part);
    for (const other of SETUP_PARTS) {
      const need = PART_NEEDS[other];
      if (need && offered.includes(need) && !next.has(need)) next.delete(other);
    }
  }
  return offered.filter((one) => next.has(one));
}

export interface SetupPlan {
  parts: SetupPart[];
  done: SetupPart[];
  /** Not set up, and why; null where only what it needs failed. */
  failed: Array<{ part: SetupPart; error: string | null }>;
  /** The one being set up; null once the plan ended. */
  now: SetupPart | null;
}

/**
 * About how much each fetches, in MB, for the choice made before the engine that knows is there; the engine's own number
 * once it is. Held to the engine's by tests/setupPlan.test.ts.
 */
export const PART_MB: Readonly<Record<SetupPart, number>> = { memory: 0, voice: 2000, naturalVoice: 415, wake: 0, meaning: 250 };

/** What could be set up on this computer and is not: `wakeAllowed`, the person let the microphone listen all the time. */
export function partsMissing(status: SetupStatus | null, wakeAllowed: boolean): SetupPart[] {
  if (!status?.vault) return [];
  const memory = !status.python ? status.pythonBundled !== null : engineAction(status.engine) !== null;
  // An engine up to date that knows no such part does not get one by being asked; one about to be installed may.
  const able = status.python || memory;
  const voice = status.voiceSupported && able && (memory || status.voice !== null);
  const missing: Record<SetupPart, boolean> = {
    memory,
    voice: voice && !status.voice?.installed,
    naturalVoice: voice && (memory || Boolean(status.voice?.natural)) && !status.voice?.natural?.installed,
    wake: voice && !(status.voice?.installed && status.voice.wake && wakeAllowed),
    meaning: able && (memory || status.meaning !== null) && !status.meaning?.installed,
  };
  return SETUP_PARTS.filter((part) => missing[part]);
}

/** How far a download step has come, in percent ("%40 (650 / 1624 MB)", or "40% (…)" in English); null for any other step. */
export function percentOfStep(line: string): number | null {
  const found = /^%?(\d+)%? \(\d+ \/ \d+ MB\)$/.exec(line.trim());
  return found ? Math.min(100, Number(found[1])) : null;
}

/**
 * The keys yakala can be moved to from the settings when another app holds its own (`beyin.py yakala kur --tus`):
 * Ctrl+Alt with a letter that writes nothing with AltGr on a Turkish keyboard, or Ctrl+Shift.
 */
export const HOTKEYS = ['ctrl+alt+c', 'ctrl+alt+n', 'ctrl+alt+y', 'ctrl+shift+y'] as const;
export type Hotkey = (typeof HOTKEYS)[number];

/** A key as a person reads it: "ctrl+alt+c" is "Ctrl+Alt+C". */
export function hotkeyLabel(spec: string): string {
  return spec
    .split('+')
    .map((part) => (part.length === 1 ? part.toUpperCase() : part.charAt(0).toUpperCase() + part.slice(1).toLowerCase()))
    .join('+');
}

/** How yakala's listener says its voice helper is (beyin_v3_ses.say_listener): loading - fetching a model, with how much has come - ready, or failed. */
export type HelperState = 'yok' | 'yukleniyor' | 'hazir' | 'hata' | 'kapali';

export interface ListenerWord {
  ses: HelperState;
  /** The model it writes with, once ready ("small (işlemci)"). */
  model: string;
  /** Why it failed, while it is being started again. */
  mesaj: string;
  /** Whether it listens for the wake phrase now: true only while the wake listener really hears its microphone. */
  uyandirma: boolean;
  /** A model being fetched: MB come, and MB in all; null when none is. */
  mb: number | null;
  toplam: number | null;
  /** Why the wake phrase is not listened for though it is on: no sound from the microphone, only silence from it, or its model; null when nothing is wrong (or the engine does not say). */
  uyandirma_sorun: WakeTrouble | null;
  /** That, in the engine's Turkish sentence (what to do about it); empty when nothing is wrong. */
  uyandirma_mesaj: string;
  /** Whether the listener holds its key ('tamam'), or another app does ('mesgul'); null until it knows, or from an engine that does not say. */
  kisayol: 'tamam' | 'mesgul' | null;
  /** The microphone the wake phrase is listened for by; not there while it is not, or from an engine that does not say. */
  mikrofon?: string;
  /** Who holds it: the app ('uygulama'), or the helper itself ('yardimci'), which Windows calls Python. */
  tutan?: 'uygulama' | 'yardimci';
}

/** Why the wake listener does not hear (beyin_v3_ses.WAKE_TROUBLE): no sound comes from the microphone, only exact silence (Windows' privacy switch), or its small model would not load. */
export type WakeTrouble = 'mikrofon' | 'sessiz' | 'model';

/**
 * How yakala's listener is, as the app sees it (electron/services/tray.ts): its word; whether none has run for longer
 * than a restart takes though voice typing is set up and on - then nothing hears the key, the phrase or the microphone -
 * and the key it was set up with, as a person reads it ("Ctrl+Alt+C").
 */
export interface ListenerSeen {
  word: ListenerWord | null;
  missing: boolean;
  hotkey: string | null;
  /**
   * No listener on this computer has said a word yet (no `dinleyici.json`): one from an engine before it (1.0.32 and
   * earlier), which listens as its settings say and says nothing. The settings are taken for it, as before, and not
   * seeing it is not "not running".
   */
  quiet?: boolean;
}

export interface SetupApi {
  status(): Promise<SetupStatus>;
  /**
   * The vault just opened bound to where it is now - moved, renamed or copied, its engine still named the old place
   * (`beyin.py relocate`): once per opening, in the background. The failure's sentence, or null.
   */
  settle(): Promise<string | null>;
  /** How the listener and its voice helper are now (the settings' bar). */
  helper(): Promise<ListenerSeen>;
  /** Yakala set up again in this vault (`beyin.py yakala kur`): its listener started again, where it was found not running. */
  restartListener(): Promise<void>;
  /** Yakala's key changed to one of HOTKEYS (`beyin.py yakala kur --tus`), where another app holds the one it has. */
  hotkey(spec: Hotkey): Promise<void>;
  /** The Python that came with the app installed for this user (Windows): quietly, without asking for an administrator. */
  installPython(): Promise<SetupStatus>;
  /** The vault's engine installed, or updated, from the package that came with the app. */
  installEngine(): Promise<SetupStatus>;
  /** Voice typing set up: its own environment, its models, the engine fit for the graphics card. */
  installVoice(): Promise<SetupStatus>;
  /** Pyn's own voice for the voice call (Supertonic 3), into voice typing's environment. */
  installNaturalVoice(): Promise<SetupStatus>;
  /** Pyn's own voice taken away; voice typing stays. */
  removeNaturalVoice(): Promise<SetupStatus>;
  /** Meaning search alone, to follow its reading; null while a job goes on or where there is none. */
  meaning(): Promise<MeaningStatus | null>;
  /** Meaning search installed; this vault's notes are read after it, in the background. */
  installMeaning(): Promise<SetupStatus>;
  /** Taken away: its model, and what it kept of the notes. */
  removeMeaning(): Promise<SetupStatus>;
  voice(patch: VoicePatch): Promise<SetupStatus>;
  /** Everything chosen set up in a row, in the background; false where that is going on already. */
  startPlan(parts: SetupPart[]): Promise<boolean>;
  /** The plan going on, or the last of this run. */
  plan(): Promise<SetupPlan | null>;
}
