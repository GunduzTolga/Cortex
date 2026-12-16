import { piecesOf, timeOfChar, timelineOf, type SpeechLanguage, type Timeline } from './visemes';

/**
 * The karakter's voice: the computer's own (the Web Speech voices, on Windows the ones under
 * Settings › Time & language › Speech), saying a text a few sentences at a time, with a clock the
 * mouth follows. The clock starts when the voice starts and is set again at every word the voice
 * says it has reached, so the letters' timeline (visemes.ts) stays on the voice even when the
 * voice is faster or slower than it guessed.
 *
 * Nothing leaves the computer: these are the system's voices, no service is called. A computer
 * with no voice for the language still moves the mouth, silently, so the face can be tried.
 */

export interface VoiceChoice {
  id: string;
  name: string;
  lang: string;
}

/** The voices for a language, the computer's local ones first. */
export function voicesFor(language: SpeechLanguage): VoiceChoice[] {
  if (typeof speechSynthesis === 'undefined') return [];
  return speechSynthesis
    .getVoices()
    .filter((voice) => voice.lang.toLowerCase().startsWith(language))
    .sort((a, b) => Number(b.localService) - Number(a.localService))
    .map((voice) => ({ id: voice.voiceURI, name: voice.name, lang: voice.lang }));
}

/** Calls `then` whenever the system's list of voices changes (it is filled after the page opens). */
export function onVoices(then: () => void): () => void {
  if (typeof speechSynthesis === 'undefined') return () => undefined;
  speechSynthesis.addEventListener('voiceschanged', then);
  return () => speechSynthesis.removeEventListener('voiceschanged', then);
}

export interface SpeakOptions {
  language: SpeechLanguage;
  /** A voice's id from voicesFor; the first for the language when left out. */
  voice?: string;
  rate?: number;
}

export class Speaker {
  private timeline: Timeline | null = null;
  /** performance.now() at the timeline's zero. */
  private zero = 0;
  private run = 0;
  private silentTimer: ReturnType<typeof setTimeout> | null = null;
  /** The silent piece's wait, let go when it is stopped. */
  private release: (() => void) | null = null;

  /** Where the mouth is in the piece being said, in milliseconds, or null when nothing is said. */
  position(): { timeline: Timeline; at: number } | null {
    return this.timeline ? { timeline: this.timeline, at: performance.now() - this.zero } : null;
  }

  get speaking() {
    return this.timeline !== null;
  }

  /**
   * Says `text`; resolves when it has been said, or stopped. `voiced` is false when there was no
   * voice for the language and the mouth moved without sound.
   */
  async speak(text: string, options: SpeakOptions): Promise<{ voiced: boolean }> {
    this.stop();
    const run = ++this.run;
    const rate = options.rate ?? 1;
    const available = typeof speechSynthesis !== 'undefined' ? speechSynthesis.getVoices() : [];
    const voice =
      available.find((one) => one.voiceURI === options.voice) ??
      available.find((one) => one.lang.toLowerCase().startsWith(options.language) && one.localService) ??
      available.find((one) => one.lang.toLowerCase().startsWith(options.language));
    for (const piece of piecesOf(text)) {
      if (run !== this.run) break;
      const timeline = timelineOf(piece, options.language, rate);
      if (voice) await this.voiced(piece, timeline, voice, rate, run);
      else await this.silent(timeline, run);
    }
    if (run === this.run) this.timeline = null;
    return { voiced: Boolean(voice) };
  }

  stop() {
    this.run += 1;
    this.timeline = null;
    if (this.silentTimer) clearTimeout(this.silentTimer);
    this.silentTimer = null;
    this.release?.();
    this.release = null;
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
  }

  private voiced(piece: string, timeline: Timeline, voice: SpeechSynthesisVoice, rate: number, run: number): Promise<void> {
    return new Promise((done) => {
      const utterance = new SpeechSynthesisUtterance(piece);
      utterance.voice = voice;
      utterance.lang = voice.lang;
      utterance.rate = rate;
      utterance.onstart = () => {
        if (run !== this.run) return;
        this.timeline = timeline;
        this.zero = performance.now();
      };
      utterance.onboundary = (event) => {
        if (run !== this.run || event.name === 'sentence') return;
        const at = timeOfChar(timeline, event.charIndex);
        const zero = performance.now() - at;
        // Only a real drift moves the clock: a jump back and forth of a few frames shows as a stutter.
        if (Math.abs(zero - this.zero) > 60) this.zero = zero;
      };
      const finish = () => {
        if (run === this.run) this.timeline = null;
        done();
      };
      utterance.onend = finish;
      utterance.onerror = finish;
      speechSynthesis.speak(utterance);
    });
  }

  private silent(timeline: Timeline, run: number): Promise<void> {
    return new Promise((done) => {
      if (run !== this.run) return done();
      this.timeline = timeline;
      this.zero = performance.now();
      this.release = done;
      this.silentTimer = setTimeout(() => {
        this.silentTimer = null;
        this.release = null;
        if (run === this.run) this.timeline = null;
        done();
      }, timeline.duration + 150);
    });
  }
}
