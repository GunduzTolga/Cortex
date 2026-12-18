/**
 * Pyn's voice in a call (shared/voiceCall.ts): the answer said aloud with the voices of this computer only. Chromium
 * speaks with the operating system's own (Windows' speech voices; `localService`): a voice that would send the words
 * to a server is never chosen. Sentences are said one after another as they come; with no voice for the window's
 * language, nothing is said and the answer is read on the screen.
 */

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

export class Speaker {
  private queue: string[] = [];
  private speaking = false;
  private timer: ReturnType<typeof setTimeout> | null = null;
  /** Counts what was said: an end from an utterance stopped before is not the end of the one after it. */
  private turn = 0;

  constructor(
    private readonly voice: SpeechSynthesisVoice | null,
    private readonly events: { started: () => void; idle: () => void },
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
    const said = new SpeechSynthesisUtterance(text);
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
