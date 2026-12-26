import { type ChildProcess, spawn } from 'node:child_process';
import { type CallLanguage, callEventOf, type VoiceCallEvent } from '../../shared/voiceCall';

/**
 * The voice call's own side (shared/voiceCall.ts says what it is): the vault engine's voice helper started in its call
 * mode (`beyin.py ses sohbet`, which runs the helper on this pipe), the microphone held for it (the hidden recording
 * window, micWindow.ts), and what it hears passed to it as it comes. Whisper's model is the one voice typing set up;
 * nothing said leaves this computer, and nothing is written to disk.
 *
 * The helper reads a JSON object a line: `{"ses": ...}`, a piece of sound (16-bit samples at 16 kHz, in base64),
 * `{"komut": "dinle" | "dur" | "sus" | "kapat"}` (`dinle` with `"hizli": true` where it listens through the answers),
 * and `{"soyle": text, "no": n, "dil": "tr"}`, a sentence of the answer to say in Pyn's own voice. It writes its events the same way (callEventOf). Closing its input ends it, wherever the
 * engine that started it is: the app quitting ends it too.
 */

/** The most of a sentence given to Pyn's voice at once: the helper says no more of it either. */
export const SAY_MOST = 2_000;

export interface CallLaunch {
  command: string;
  args: string[];
  cwd: string;
  env: NodeJS.ProcessEnv;
}

/** What records for the call: the hidden recording window (micWindow.ts), or a test's stand-in. */
export interface CallMicrophone {
  /** Record from `microphone` (part of a device's name; null, the default), each piece to `sound`; `echo`: what the app plays taken out of it; `named`, told the microphone's name once it is open. */
  start(microphone: string | null, sound: (samples: Float32Array) => void, trouble: (why: string) => void, echo: boolean, named?: (name: string) => void): void;
  stop(): void;
}

/** The voice call needs a voice helper, and there is none to start. */
export class VoiceCallRefusal extends Error {}

/** How long the helper is given to end once its input is closed, before it is stopped. */
export const END_WAIT = 3_000;
/** Of what the helper writes to its error stream, the end is kept: what it says when it stops. */
const ERR_KEPT = 4_000;

/** Samples as the helper takes them: 16-bit, little-endian. */
export function pcm16(samples: Float32Array): Buffer {
  const out = Buffer.alloc(samples.length * 2);
  for (let at = 0; at < samples.length; at++) {
    const one = Math.max(-1, Math.min(1, samples[at] || 0));
    out.writeInt16LE(Math.round(one < 0 ? one * 32768 : one * 32767), at * 2);
  }
  return out;
}

/** A piece of sound as one line to the helper. */
export function soundLine(samples: Float32Array): string {
  return `${JSON.stringify({ ses: pcm16(samples).toString('base64') })}\n`;
}

/** Why the helper stopped, from the end of what it wrote to its error stream; null when it said nothing. */
export function stopReason(stderr: string, english: boolean): string | null {
  if (/invalid choice: '?deneme/.test(stderr)) {
    return english ? 'The vault’s engine is from before this: update it in Settings → Cortex.' : 'Kasadaki motor bundan önceki bir sürüm: Ayarlar → Cortex’ten güncelle.';
  }
  if (/invalid choice: 'sohbet'|argument command: invalid choice/.test(stderr)) {
    return english
      ? 'The vault’s engine is from before voice calls: update it in Settings → Cortex.'
      : 'Kasadaki motor sesli sohbetten önceki bir sürüm: Ayarlar → Cortex’ten güncelle.';
  }
  const lines = stderr
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  return lines.length ? lines[lines.length - 1].slice(0, 300) : null;
}

export class VoiceCall {
  private child: ChildProcess | null = null;
  private out = '';
  private err = '';
  /** The microphone the helper said to record from (the voice setting's), once it is ready. */
  private microphoneName: string | null = null;
  private ready = false;
  private recording = false;
  private sending = false;
  private over = false;

  constructor(
    private readonly launch: CallLaunch,
    private readonly microphone: CallMicrophone,
    private readonly tell: (event: VoiceCallEvent) => void,
    private readonly english: () => boolean = () => false,
    private readonly run: typeof spawn = spawn,
  ) {}

  get running(): boolean {
    return this.child !== null && !this.over;
  }

  start(): void {
    if (this.child) return;
    const child = this.run(this.launch.command, this.launch.args, {
      cwd: this.launch.cwd,
      env: this.launch.env,
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
    });
    this.child = child;
    child.stdout?.setEncoding('utf8');
    child.stderr?.setEncoding('utf8');
    child.stdout?.on('data', (data: string) => this.heard(data));
    child.stderr?.on('data', (data: string) => {
      this.err = (this.err + data).slice(-ERR_KEPT);
    });
    child.stdin?.on('error', () => undefined); // the helper gone mid-write: its exit says so
    child.on('error', (err) => this.finish(err.message));
    child.on('exit', (code) => this.finish(code === 0 ? null : stopReason(this.err, this.english())));
  }

  /**
   * Listen from now: the microphone held (once), what it hears sent, what came before dropped by the helper. `through`:
   * it is not stopped while Pyn answers, so Pyn's voice is taken out of the sound, and the helper takes a whole
   * sentence after a shorter pause (`hizli`; one before it knows no such word and waits as it did).
   */
  listen(through = false): void {
    if (!this.running || !this.ready) return;
    this.write({ komut: 'dinle', ...(through ? { hizli: true } : {}) });
    this.sending = true;
    if (!this.recording) {
      this.recording = true;
      this.microphone.start(
        this.microphoneName,
        (samples) => {
          if (this.sending && this.running) this.writeLine(soundLine(samples));
        },
        (why) => this.tell({ type: 'microphone', message: why }),
        through,
      );
    }
  }

  /**
   * Stop listening. While Pyn answers in Windows' voice the microphone stays held (listening again is at once) and nothing is sent;
   * `release`, the person muted it: the microphone is let go too.
   */
  hold(release = false): void {
    if (!this.running) return;
    this.sending = false;
    this.write({ komut: 'dur' });
    if (release && this.recording) {
      this.recording = false;
      this.microphone.stop();
    }
  }

  /** A sentence said in Pyn's own voice, numbered by the window: its sound comes back as `voice` events of that number. */
  say(text: string, number: number, language: CallLanguage): void {
    if (!this.running || !this.ready || !Number.isInteger(number)) return;
    this.write({ soyle: text.slice(0, SAY_MOST), no: number, dil: language === 'en' ? 'en' : 'tr' });
  }

  /** Pyn quiet: the helper drops what it was given to say. */
  hush(): void {
    if (this.running) this.write({ komut: 'sus' });
  }

  /** The call ended from here (or the helper said it cannot go on: `message`): the microphone let go, the helper's input closed, and it stopped if it lingers. */
  end(message: string | null = null): void {
    const child = this.child;
    if (!child || this.over) return;
    this.sending = false;
    if (this.recording) this.microphone.stop();
    this.recording = false;
    this.write({ komut: 'kapat' });
    child.stdin?.end();
    const timer = setTimeout(() => {
      if (child.exitCode === null && child.signalCode === null) child.kill();
    }, END_WAIT);
    timer.unref?.();
    this.finish(message);
  }

  private heard(data: string): void {
    this.out += data;
    let at: number;
    while ((at = this.out.indexOf('\n')) >= 0) {
      const line = this.out.slice(0, at).trim();
      this.out = this.out.slice(at + 1);
      if (!line.startsWith('{')) continue;
      let said: unknown;
      try {
        said = JSON.parse(line);
      } catch {
        continue;
      }
      const event = callEventOf(said);
      if (!event) continue;
      if (event.type === 'ready') {
        this.ready = true;
        const named = (said as Record<string, unknown>).mikrofon;
        this.microphoneName = typeof named === 'string' && named ? named : null;
      }
      if (event.type === 'ended') {
        // The helper could not go on (its model would not load): the call ends, saying why.
        this.end(event.message);
        continue;
      }
      if (!this.over) this.tell(event);
    }
    if (this.out.length > 1 << 20) this.out = ''; // no line is that long: not the helper speaking
  }

  private write(command: Record<string, unknown>): void {
    this.writeLine(`${JSON.stringify(command)}\n`);
  }

  private writeLine(line: string): void {
    const input = this.child?.stdin;
    if (!input || input.destroyed || input.writableEnded) return;
    input.write(line);
  }

  private finish(message: string | null): void {
    if (this.over) return;
    this.over = true;
    this.sending = false;
    if (this.recording) this.microphone.stop();
    this.recording = false;
    this.tell({ type: 'ended', message });
  }
}

let current: VoiceCall | null = null;

/** The one call there is: a new one ends the one before, and only the current one's events are told. */
export function startVoiceCall(launch: CallLaunch | null, microphone: CallMicrophone, tell: (event: VoiceCallEvent) => void, english: () => boolean): void {
  // The one before ended first, its end not told: the window holds one call, and its end would read as this one's.
  const before = current;
  current = null;
  before?.end();
  if (!launch) throw new VoiceCallRefusal('A voice call needs voice typing set up first (Settings → Voice typing).');
  const call: VoiceCall = new VoiceCall(
    launch,
    microphone,
    (event) => {
      if (current !== call) return;
      if (event.type === 'ended') current = null;
      tell(event);
    },
    english,
  );
  current = call;
  call.start();
}

export function listenVoiceCall(through = false): void {
  current?.listen(through);
}

export function holdVoiceCall(release: boolean): void {
  current?.hold(release);
}

export function endVoiceCall(): void {
  current?.end();
}

export function sayInVoiceCall(text: string, number: number, language: CallLanguage): void {
  current?.say(text, number, language);
}

export function hushVoiceCall(): void {
  current?.hush();
}

export function inVoiceCall(): boolean {
  return current?.running === true;
}
