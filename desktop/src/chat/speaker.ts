import { type CallLanguage, saidAs, type VoiceCallEvent } from '@shared/voiceCall';

/**
 * Pyn's voice in a call (shared/voiceCall.ts): the answer said aloud with the voices of this computer only. Where Pyn's
 * own voice is installed (PynSpeaker below) the voice helper writes each sentence's sound and it is played
 * here; else Chromium speaks with the operating system's own (Windows' speech voices; `localService`): a voice that
 * would send the words to a server is never chosen. Sentences are said one after another as they come; with no voice
 * for the window's language, nothing is said and the answer is read on the screen.
 */

/** What says the answer in a call: Windows' voice (Speaker) or Pyn's own (PynSpeaker). */
export interface CallVoice {
  /** Whether it can speak at all. */
  readonly audible: boolean;
  /** Saying something, or with something left to say. */
  readonly busy: boolean;
  say(sentences: readonly string[]): void;
  /** Quiet at once, nothing left to say. */
  stop(): void;
  /**
   * It can be spoken over: the window plays it, so the microphone's echo cancelling takes it out of what the person
   * says. `pause` holds it where it is, `resume` goes on from there, `heard` is the last of it that was said aloud.
   */
  readonly spokenOver?: boolean;
  pause?(): void;
  resume?(): void;
  heard?(): string;
  /** The call is over: what it holds let go. */
  close?(): void;
}

/** How long a voice that says it began is waited on at most, by the sentence's length: an end that never comes (a
 * voice that hangs) does not hold the call. */
const WAIT_BASE = 4_000;
const WAIT_PER_CHAR = 110;
/** How long the voices are waited for as the call starts: Chromium lists them a moment after it is first asked. */
const VOICES_WAIT = 1_500;

const synth = (): SpeechSynthesis | null => (typeof window !== 'undefined' && 'speechSynthesis' in window ? window.speechSynthesis : null);

/** The voices of this computer for a language (`tr`, `en`), the best first: one named for the language's own region. */
export function localVoices(voices: readonly SpeechSynthesisVoice[], language: 'tr' | 'en'): SpeechSynthesisVoice[] {
  const ours = voices.filter((one) => one.localService && one.lang.toLowerCase().replace('_', '-').startsWith(language));
  const home = language === 'tr' ? 'tr-tr' : 'en-us';
  return [...ours].sort((a, b) => Number(b.lang.toLowerCase().replace('_', '-') === home) - Number(a.lang.toLowerCase().replace('_', '-') === home) || Number(b.default) - Number(a.default));
}

/** The voice to speak in, once the list is there; null where this computer has none for the language. */
export async function voiceFor(language: 'tr' | 'en'): Promise<SpeechSynthesisVoice | null> {
  const speech = synth();
  if (!speech) return null;
  let voices = speech.getVoices();
  if (!voices.length) {
    voices = await new Promise<SpeechSynthesisVoice[]>((resolve) => {
      const done = () => {
        clearTimeout(timer);
        speech.removeEventListener('voiceschanged', done);
        resolve(speech.getVoices());
      };
      const timer = setTimeout(done, VOICES_WAIT);
      speech.addEventListener('voiceschanged', done);
    });
  }
  return localVoices(voices, language)[0] ?? null;
}

export class Speaker implements CallVoice {
  private queue: string[] = [];
  private speaking = false;
  private timer: ReturnType<typeof setTimeout> | null = null;
  /** Counts what was said: an end from an utterance stopped before is not the end of the one after it. */
  private turn = 0;

  constructor(
    private readonly voice: SpeechSynthesisVoice | null,
    private readonly events: { started: () => void; idle: () => void },
    private readonly language: CallLanguage = 'tr',
  ) {}

  /** Whether it can speak at all: a voice for the language is on this computer. */
  get audible(): boolean {
    return this.voice !== null && synth() !== null;
  }

  /** Saying something, or with something left to say. */
  get busy(): boolean {
    return this.speaking || this.queue.length > 0;
  }

  say(sentences: readonly string[]): void {
    if (!this.audible) return;
    this.queue.push(...sentences.filter((one) => one.trim()));
    this.next();
  }

  /** Quiet at once, nothing left to say. */
  stop(): void {
    this.queue = [];
    this.turn += 1;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    const was = this.speaking;
    this.speaking = false;
    synth()?.cancel();
    if (was) this.events.idle();
  }

  private next(): void {
    const speech = synth();
    if (this.speaking || !speech || !this.voice) return;
    const text = this.queue.shift();
    if (text === undefined) return;
    const mine = ++this.turn;
    const said = new SpeechSynthesisUtterance(saidAs(text, this.language));
    said.voice = this.voice;
    said.lang = this.voice.lang;
    said.rate = 1.05;
    const over = () => {
      if (mine !== this.turn) return;
      if (this.timer) clearTimeout(this.timer);
      this.timer = null;
      this.speaking = false;
      if (this.queue.length) this.next();
      else this.events.idle();
    };
    said.onend = over;
    said.onerror = over;
    this.speaking = true;
    this.timer = setTimeout(over, WAIT_BASE + text.length * WAIT_PER_CHAR);
    this.events.started();
    speech.speak(said);
  }
}

/** What plays Pyn's own voice: Web Audio (WebAudioPlayer), or a test's stand-in. */
export interface Player {
  /** 16-bit mono samples at `rate` played after what plays already; how long they last, in seconds. */
  play(samples: Int16Array, rate: number): number;
  /** Everything playing or waiting to, stopped. */
  stop(): void;
  /** Held where it is, and what is given meanwhile with it; `resume` plays on from there. */
  pause(): void;
  resume(): void;
  close(): void;
}

/** How loud Pyn's voice is played: the helper gives every sentence near as loud as it goes. */
const VOLUME = 0.8;
/** How long its voice fades before it is held, in seconds: cut in the middle of a wave, it clicks. */
const FADE = 0.03;

/** Pyn's voice played through the window's own audio: each piece starts where the one before ends. */
/** Beside the sound on its way out, never in it: what Pyn's orb moves with (src/chat/VoiceOrb.tsx). */
let meter: AnalyserNode | null = null;
let measured: Float32Array<ArrayBuffer> | null = null;

/** How loud Pyn's own voice is right now, 0 to 1; null where the window does not play it (Windows' voice does). */
export function voiceLoudness(): number | null {
  if (!meter) return null;
  if (measured?.length !== meter.fftSize) measured = new Float32Array(meter.fftSize);
  meter.getFloatTimeDomainData(measured);
  let sum = 0;
  for (const one of measured) sum += one * one;
  // Speech at its usual loudness is about a tenth of full scale: that is most of the way, a stressed word all of it.
  return Math.min(1, Math.sqrt(sum / measured.length) * 6.5);
}

export class WebAudioPlayer implements Player {
  private context: AudioContext | null = null;
  private gain: GainNode | null = null;
  private playing = new Set<AudioBufferSourceNode>();
  /** When, in the context's time, what was given ends. */
  private endsAt = 0;
  private held = false;
  private holding: ReturnType<typeof setTimeout> | null = null;

  play(samples: Int16Array, rate: number): number {
    const seconds = samples.length / rate;
    const context = this.open();
    if (!context || !this.gain || !samples.length) return seconds;
    const buffer = context.createBuffer(1, samples.length, rate);
    const channel = buffer.getChannelData(0);
    for (let at = 0; at < samples.length; at++) channel[at] = samples[at] / 32768;
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gain);
    const start = Math.max(context.currentTime + 0.02, this.endsAt);
    source.start(start);
    this.endsAt = start + buffer.duration;
    this.playing.add(source);
    source.onended = () => this.playing.delete(source);
    return seconds;
  }

  stop(): void {
    for (const source of this.playing) {
      try {
        source.stop();
      } catch {
        // not started yet, or ended: nothing to stop
      }
    }
    this.playing.clear();
    this.endsAt = 0;
  }

  pause(): void {
    if (this.held) return;
    this.held = true;
    const { context, gain } = this;
    if (!context || !gain) return; // nothing played yet: made held (open)
    gain.gain.setTargetAtTime(0, context.currentTime, FADE / 4);
    this.holding = setTimeout(() => {
      this.holding = null;
      if (this.held) void context.suspend().catch(() => undefined);
    }, FADE * 1000);
  }

  resume(): void {
    if (!this.held) return;
    this.held = false;
    if (this.holding) clearTimeout(this.holding);
    this.holding = null;
    const { context, gain } = this;
    if (!context || !gain) return;
    gain.gain.cancelScheduledValues(context.currentTime);
    gain.gain.setValueAtTime(VOLUME, context.currentTime);
    void context.resume().catch(() => undefined);
  }

  close(): void {
    this.stop();
    if (this.holding) clearTimeout(this.holding);
    this.holding = null;
    void this.context?.close().catch(() => undefined);
    if (meter?.context === this.context) meter = null;
    this.context = null;
    this.gain = null;
  }

  private open(): AudioContext | null {
    if (this.context) return this.context;
    if (typeof AudioContext === 'undefined') return null;
    try {
      this.context = new AudioContext();
      this.gain = this.context.createGain();
      this.gain.gain.value = VOLUME;
      this.gain.connect(this.context.destination);
      meter = this.context.createAnalyser();
      meter.fftSize = 1024;
      this.gain.connect(meter);
      // A context made without the person's click may start suspended: the call was started by one.
      if (this.held) void this.context.suspend().catch(() => undefined);
      else if (this.context.state === 'suspended') void this.context.resume().catch(() => undefined);
    } catch {
      this.context = null;
    }
    return this.context;
  }
}

/** Samples as the helper gives them: base64 of 16-bit little-endian. */
export function samplesOf(base64: string): Int16Array {
  const raw = atob(base64);
  const out = new Int16Array(raw.length >> 1);
  for (let at = 0; at < out.length; at++) {
    const value = raw.charCodeAt(at * 2) | (raw.charCodeAt(at * 2 + 1) << 8);
    out[at] = value >= 0x8000 ? value - 0x10000 : value;
  }
  return out;
}

/** How long Pyn's voice may give nothing for a sentence it has: then Windows' voice says the rest. The helper writes a sentence in about a second. */
export const VOICE_STALL = 10_000;

/** What Pyn's voice asks of the call: the voice helper's `say` and `hush` (window.cortex.voiceCall), or a test's. */
export interface VoiceSender {
  say(text: string, number: number, language: CallLanguage): unknown;
  hush(): unknown;
}

/**
 * Pyn's own voice: each sentence given to the voice helper, numbered, and its sound played as it comes, in
 * order. A sentence it cannot say (`voiceFailed`), or nothing from it for a while (VOICE_STALL), and Windows' voice
 * (`fallback`) says the rest of the call, once what was played is over. Stopped, the sound stops at once and what the
 * helper still had to say is dropped there and here: numbers below `floor` are not played. Held (`pause`, the person
 * speaks), its sound waits where it is and what still comes waits behind it.
 */
export class PynSpeaker implements CallVoice {
  private given = 0;
  private floor = 1;
  /** Sentences given and not yet all said, by number. */
  private waiting = new Map<number, string>();
  /** When what was played ends, in `now`'s time. */
  private endsAt = 0;
  /** Something was given since it was last idle. */
  private active = false;
  private told = false;
  /** Windows' voice says the rest of the call. */
  private broken = false;
  /** What Windows' voice will say once the played sound is over. */
  private handing: string[] = [];
  private handTimer: ReturnType<typeof setTimeout> | null = null;
  private idleTimer: ReturnType<typeof setTimeout> | null = null;
  private stallTimer: ReturnType<typeof setTimeout> | null = null;
  /** When it was held, in `now`'s time; null while it is not. */
  private heldAt: number | null = null;
  /** When each sentence of this answer began to be played, in order. */
  private begun: Array<{ number: number; text: string; at: number }> = [];

  constructor(
    private readonly language: CallLanguage,
    private readonly send: VoiceSender,
    private readonly player: Player,
    private readonly fallback: CallVoice,
    /** `lost`: Windows' voice says the rest of the call, which the microphone would hear. */
    private readonly events: { started: () => void; idle: () => void; lost?: () => void },
    private readonly now: () => number = () => Date.now(),
  ) {}

  get audible(): boolean {
    return true;
  }

  get busy(): boolean {
    return this.waiting.size > 0 || this.handing.length > 0 || this.clock() < this.endsAt || this.fallback.busy;
  }

  get spokenOver(): boolean {
    return !this.broken;
  }

  pause(): void {
    if (this.broken || this.heldAt !== null) return;
    this.heldAt = this.now();
    this.player.pause();
    if (this.idleTimer) clearTimeout(this.idleTimer);
    this.idleTimer = null;
  }

  resume(): void {
    if (this.heldAt === null) return;
    const held = this.now() - this.heldAt;
    // What was still to play at the pause plays that much later; sound given meanwhile was put behind it.
    if (this.endsAt > this.heldAt) this.endsAt += held;
    for (const one of this.begun) if (one.at > this.heldAt) one.at += held;
    this.heldAt = null;
    this.player.resume();
    if (this.handing.length) this.hand();
    this.settle();
  }

  /** The last sentence begun: the person heard it, or the start of it. Empty when nothing was said yet. */
  heard(): string {
    const now = this.clock();
    return this.begun.filter((one) => one.at < now).pop()?.text ?? '';
  }

  /** Now, as what is played counts it: while it is held no time passes. */
  private clock(): number {
    return this.heldAt ?? this.now();
  }

  say(sentences: readonly string[]): void {
    const fresh = sentences.map((one) => one.trim()).filter(Boolean);
    if (!fresh.length) return;
    if (this.broken) {
      this.fallback.say(fresh);
      return;
    }
    this.active = true;
    for (const text of fresh) {
      const number = ++this.given;
      this.waiting.set(number, text);
      void Promise.resolve(this.send.say(saidAs(text, this.language), number, this.language)).catch(() => this.failed(number));
    }
    this.watch();
  }

  /** The helper's word on a sentence: a piece of its sound, its end, or that it could not be said. */
  word(event: VoiceCallEvent): void {
    if (event.type !== 'voice' && event.type !== 'spoken' && event.type !== 'voiceFailed') return;
    if (event.number < this.floor || !this.waiting.has(event.number)) return;
    if (event.type === 'voiceFailed') {
      this.failed(event.number);
      return;
    }
    if (event.type === 'voice') {
      const seconds = this.player.play(samplesOf(event.samples), event.rate);
      const starts = Math.max(this.clock(), this.endsAt);
      if (this.begun[this.begun.length - 1]?.number !== event.number) this.begun.push({ number: event.number, text: this.waiting.get(event.number) ?? '', at: starts });
      this.endsAt = starts + seconds * 1000;
      if (!this.told) {
        this.told = true;
        this.events.started();
      }
    } else this.waiting.delete(event.number);
    this.watch();
    this.settle();
  }

  stop(): void {
    this.floor = this.given + 1;
    const was = this.active;
    this.waiting.clear();
    this.handing = [];
    this.clear();
    this.endsAt = 0;
    this.active = this.told = false;
    this.begun = [];
    this.player.stop();
    this.heldAt = null;
    this.player.resume();
    void Promise.resolve(this.send.hush()).catch(() => undefined);
    this.fallback.stop();
    if (was) this.events.idle();
  }

  /** The call is over: the window's audio let go. */
  close(): void {
    this.stop();
    this.player.close();
  }

  /** Windows' voice from this sentence on: what Pyn's voice was still to say goes to it once the played sound is over. */
  private failed(number: number): void {
    if (!this.waiting.has(number) || number < this.floor) return;
    this.broken = true;
    this.handing = [...this.waiting.entries()].filter(([one]) => one >= number).sort(([a], [b]) => a - b).map(([, text]) => text);
    this.waiting.clear();
    this.floor = this.given + 1;
    void Promise.resolve(this.send.hush()).catch(() => undefined);
    if (this.stallTimer) clearTimeout(this.stallTimer);
    this.stallTimer = null;
    if (this.heldAt === null) this.hand();
    this.events.lost?.();
  }

  /** What Pyn's voice could not say given to Windows', once the sound played is over. */
  private hand(): void {
    if (this.handTimer) clearTimeout(this.handTimer);
    this.handTimer = setTimeout(() => {
      this.handTimer = null;
      const rest = this.handing;
      this.handing = [];
      if (rest.length && this.fallback.audible) this.fallback.say(rest);
      this.settle();
    }, Math.max(0, this.endsAt - this.now()));
  }

  /** Nothing from the helper for a sentence it has, for a while: it is taken as one it cannot say. */
  private watch(): void {
    if (this.stallTimer) clearTimeout(this.stallTimer);
    this.stallTimer = null;
    const first = Math.min(...this.waiting.keys());
    if (!Number.isFinite(first)) return;
    this.stallTimer = setTimeout(() => this.failed(first), VOICE_STALL);
  }

  /** Idle once all given is said and played. */
  private settle(): void {
    if (this.idleTimer) clearTimeout(this.idleTimer);
    this.idleTimer = null;
    if (this.heldAt !== null || this.waiting.size || this.handing.length) return;
    this.idleTimer = setTimeout(
      () => {
        this.idleTimer = null;
        if (this.busy || !this.active) return;
        this.active = this.told = false;
        this.begun = [];
        this.events.idle();
      },
      Math.max(0, this.endsAt - this.now()) + 30,
    );
  }

  private clear(): void {
    for (const timer of [this.handTimer, this.idleTimer, this.stallTimer]) if (timer) clearTimeout(timer);
    this.handTimer = this.idleTimer = this.stallTimer = null;
  }
}
