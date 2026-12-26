import { create } from 'zustand';
import { messageOf } from '@shared/ipcError';
import { answerSince, insists, SpokenAnswer, spokenOver, type VoiceCallEvent } from '@shared/voiceCall';
import { translate } from '../i18n';
import { refusal, useApp } from '../store/app';
import { useChat } from './chatStore';
import { type CallVoice, PynSpeaker, Speaker, voiceFor, WebAudioPlayer } from './speaker';

/**
 * The voice call as the window holds it (shared/voiceCall.ts says what it is). One call at a time, on the chat in
 * front: what the person says is sent to it as a message, the answer said aloud as it comes, then it listens again.
 *
 * - starting: the helper loading Whisper (a processor takes a while; the first time, a model may be fetched);
 * - listening: the microphone heard, the orb moving with the voice;
 * - hearing: someone spoke and paused, the local Whisper writes it;
 * - thinking: sent, the answer not begun or not yet said;
 * - speaking: the answer said aloud (tap the orb: quiet);
 * - asking: the answer waits on a card in the chat; it is answered there, by hand, never by voice.
 *
 * With Pyn's own voice the person can speak while it thinks or speaks (`through`), as over another person. Pyn is held
 * from their first word (`over`), and what they said decides (shared/voiceCall.ts, spokenOver): a cough, a nod or its
 * own echo and it goes on from there; "dur" and it is quiet; anything else is their next message. An answer still being
 * written is stopped for it, unless it is in the middle of a step that does something (buying, writing a file): then
 * the message waits for that work to end, or cuts it off when it begins with a "dur" or a "hayır". With Windows' voice,
 * which the microphone would hear, nothing is heard until the answer is over. Muted, the microphone is let go.
 */

export type CallPhase = 'off' | 'starting' | 'listening' | 'hearing' | 'thinking' | 'speaking' | 'asking';

interface VoiceCallState {
  phase: CallPhase;
  muted: boolean;
  /** How loud the microphone is, 0 to 1, and whether someone speaks: the orb's. */
  level: number;
  speech: boolean;
  /** What the call is doing that the person should know: a model fetched, no voice to speak with. */
  note: string | null;
  /** No voice for the window's language on this computer: answers are read on the screen. */
  silent: boolean;
  /** Pyn answers in its own voice, not Windows'. */
  natural: boolean;
  /** It hears the person while Pyn thinks and speaks: they can speak over it. */
  through: boolean;
  /** The person is speaking over Pyn: it is held. */
  over: boolean;
  start(): Promise<void>;
  end(): void;
  toggleMute(): void;
  /** The orb tapped: quiet now, while Pyn speaks; the rest of this answer is read on the screen. */
  quiet(): void;
}

const english = () => useApp.getState().settings.language === 'en';
const language = () => (english() ? 'en' : 'tr');
const say = (key: Parameters<typeof translate>[1], values?: Record<string, string | number>) => translate(english() ? 'en' : 'tr', key, values);

/** What one call holds besides what the window draws. */
let call: {
  /** The chat it talks in; null until its first message makes a new one. */
  chat: string | null;
  /** The chat's events before the message being answered: the answer is what comes after. */
  from: number;
  /** How much of the answer's text is said (or passed to the voice) already. */
  taken: number;
  answer: SpokenAnswer | null;
  /** The pieces of one long message, written as they came (`more`). */
  pieces: string[];
  /** Sending a message: the chat in front changes to it, which is not the person leaving the call. */
  sending: boolean;
  /** The rest of this answer is not said (the orb tapped). */
  hushed: boolean;
  /** The card the call said it waits on: said once. */
  askedAbout: string | null;
  /** The helper listens now. */
  hears: boolean;
  /** What the person said over the answer, to be sent once it is over; null, nothing. */
  next: string | null;
  /** The answer is to be stopped as soon as it can be: asked for while its message was still on its way. */
  cut: boolean;
  /** What of the last answer was heard, once the person spoke over it: told to the tool with their next message. */
  heard: string | null;
  /** The sentences of this answer given to the voice. */
  said: string[];
  /** How often Pyn's own voice came back through the microphone: past ECHOES, it is not listened to while it speaks. */
  echoes: number;
  /** How often this answer was held for a sound that was no word: past NOISES, it is not held for one again. */
  noises: number;
  /** When Pyn was held for a voice heard, in `Date.now()`'s time. */
  heldAt: number;
  /** The sound it was held for last ended with Pyn's own voice, and it went on: counted among `noises` then. */
  wentOn: boolean;
  /** Seconds since the person's voice last sounded, as the helper says it while it listens. */
  quiet: number;
  /** This turn's moments, by the window's clock (shared/voiceCall.ts, CallTimes): null once told, or for a turn begun over an answer. */
  clock: { pause: number; heard: number; said: number; text: number } | null;
  speaker: CallVoice | null;
  /** How a voice tells the call it began and ended (Windows' voice and Pyn's own share them). */
  voiceEvents: { started: () => void; idle: () => void; lost: () => void };
  stopEvents: () => void;
  stopChat: () => void;
} | null = null;

/** So many echoes in a call and the microphone is taken to hear the speakers whatever is done: the call goes on a turn at a time. */
const ECHOES = 2;
const NOISES = 2;
/**
 * Pyn held, its own echo ends with it: a voice that is quiet this long (seconds) and sounded no longer than this after
 * Pyn was held (ms) was its echo, or a cough. It goes on at once instead of after Whisper wrote nothing (one to three
 * seconds). A short word ("dur") may be taken for one too: it is still written, and stops Pyn then.
 */
const ECHO_QUIET = 0.3;
const ECHO_TAIL = 250;

/** Counts call starts and ends: a start still looking for its voice when the call is ended (or started again) stops. */
let starts = 0;

export const useVoiceCall = create<VoiceCallState>((set, get) => {
  /** The person's turn. Heard all along (`through`), the helper is not told again: what they already began goes on. */
  const listen = () => {
    if (!call || get().muted) return;
    set({ phase: 'listening', level: 0, speech: false, over: false });
    hear();
  };

  const hear = () => {
    if (!call || call.hears) return;
    call.hears = true;
    void window.cortex.voiceCall.listen(get().through);
  };

  const deaf = (release = false) => {
    if (!call) return;
    call.hears = false;
    void window.cortex.voiceCall.hold(release);
  };

  /** A turn at a time from here on: Windows' voice speaks, or Pyn's comes back through the microphone. */
  const turnByTurn = () => {
    if (!call || !get().through) return;
    set({ through: false });
    goOn();
    if (get().phase !== 'listening') deaf();
  };

  /** Pyn held by the person's voice goes on from where it was. */
  const goOn = () => {
    set({ over: false, level: 0, speech: false });
    call?.speaker?.resume?.();
  };

  /** The rest of this answer is not said. */
  const hush = () => {
    if (!call) return;
    call.hushed = true;
    call.speaker?.stop();
  };

  /** The answer is over and said: listening again. */
  const afterAnswer = () => {
    if (!call) return;
    call.answer = null;
    call.hushed = false;
    call.askedAbout = null;
    if (call.next !== null) {
      const next = call.next;
      call.next = null;
      void sendSaid(next);
      return;
    }
    listen();
    if (get().muted) set({ phase: 'listening' });
  };

  /** What the person said while Pyn thought or spoke. */
  const saidOver = (text: string) => {
    if (!call) return;
    const chat = useChat.getState();
    const open = call.chat ? chat.open[call.chat] : undefined;
    const now = answerSince(open?.events ?? [], call.from);
    // Its message on its way, or the answer without its end yet: there is something to stop.
    const running = call.sending || open?.running === true || !now.ended;
    const heard = call.speaker?.heard?.() ?? '';
    // Pyn's question just said: a "tamam" or an "evet" answers it.
    const asked = !running && /\?["'”’)\]]*$/.test(heard);
    const what = spokenOver(text, call.said, asked);
    if (what === 'nothing' || what === 'nod' || what === 'echo') {
      if (what === 'nothing' && !call.wentOn) call.noises += 1;
      call.wentOn = false;
      if (what === 'echo' && (call.echoes += 1) >= ECHOES) turnByTurn();
      goOn();
      return;
    }
    call.wentOn = false;
    set({ over: false, level: 0, speech: false });
    if (what === 'words') {
      call.next = call.next === null ? text : `${call.next} ${text}`;
      if (running && !call.sending && now.working && !insists(text)) {
        // Work half done is not cut off for it: the words wait for it to end, and the chat says so.
        call.speaker?.stop();
        set({ note: say('voice.next') });
        return;
      }
    } else call.next = null;
    call.heard = heard;
    if (running) {
      call.cut = call.sending;
      if (!call.sending) chat.cancel();
    }
    hush();
    // Nothing was being said, so nothing said it is over: seen here.
    if (call && get().phase === 'thinking') follow();
  };

  const sendSaid = async (text: string) => {
    if (!call) return;
    const chat = useChat.getState();
    const active = chat.active;
    call.from = active ? (chat.open[active]?.events.length ?? 0) : 0;
    call.taken = 0;
    call.answer = new SpokenAnswer({ onScreen: say('voice.onScreen') });
    call.hushed = false;
    call.askedAbout = null;
    call.sending = true;
    call.cut = false;
    call.said = [];
    call.noises = 0;
    call.wentOn = false;
    const heard = call.heard ?? undefined;
    call.heard = null;
    set({ phase: 'thinking', over: false, level: 0, speech: false, note: get().silent ? say('voice.silent') : null });
    const mine = call;
    const id = await chat.sendSpoken(text, heard);
    if (!call || call !== mine) return;
    call.sending = false;
    if (!id) {
      // Not sent (the chat said why, where it says it): listening again.
      afterAnswer();
      return;
    }
    call.chat = id;
    if (call.cut) useChat.getState().cancel();
    follow();
  };

  /** The answer as it comes: its whole sentences said, a card waited on, its end. */
  const follow = () => {
    if (!call || !call.chat || !call.answer) return;
    const phase = get().phase;
    if (call.sending || (phase !== 'thinking' && phase !== 'speaking' && phase !== 'asking')) return;
    const open = useChat.getState().open[call.chat];
    if (!open) return;
    const now = answerSince(open.events, call.from);
    const fresh = now.text.slice(call.taken);
    call.taken = now.text.length;
    if (fresh.trim() && call.clock && !call.clock.text) call.clock.text = performance.now();
    const sentences = fresh ? call.answer.push(fresh) : [];
    const ended = now.ended && !open.running;
    if (ended || now.stepped) sentences.push(...call.answer.end());
    if (!call.hushed && sentences.length) {
      call.said.push(...sentences);
      call.speaker?.say(sentences);
    }
    if (now.asking) {
      if (phase !== 'asking') {
        // Answered by hand: what is being said over it is not heard as an answer, and Pyn says what it waits on.
        goOn();
        set({ phase: 'asking' });
      }
      if (call.askedAbout !== now.asking) {
        call.askedAbout = now.asking;
        if (!call.hushed) call.speaker?.say([say('voice.asking.said')]);
      }
      return;
    }
    if (phase === 'asking') set({ phase: call.speaker?.busy ? 'speaking' : 'thinking' });
    if (ended && !call.speaker?.busy) afterAnswer();
  };

  const heard = (event: VoiceCallEvent) => {
    if (!call) return;
    switch (event.type) {
      case 'downloading':
        set({ note: say('voice.downloading', { mb: event.mb, total: event.total || '?' }) });
        return;
      case 'ready': {
        // Pyn's own voice, where the helper speaks the window's language with it: Windows' voice stays for what it cannot say.
        const windows = call.speaker;
        if (windows && !(windows instanceof PynSpeaker) && event.voices.includes(language())) {
          call.speaker = new PynSpeaker(language(), window.cortex.voiceCall, new WebAudioPlayer(), windows, call.voiceEvents);
          set({ silent: false, natural: true, through: true });
        }
        set({ phase: 'listening', note: get().silent ? say('voice.silent') : null });
        listen();
        return;
      }
      case 'voice':
      case 'spoken':
      case 'voiceFailed':
        if (call.speaker instanceof PynSpeaker) call.speaker.word(event);
        return;
      case 'listening':
        return;
      case 'level': {
        const { phase, through, over } = get();
        if (event.quiet !== undefined) call.quiet = event.quiet;
        if (phase === 'listening') set({ level: event.level, speech: event.speech });
        else if (through && call.hears && (phase === 'thinking' || phase === 'speaking') && (event.speech || over)) {
          // A noisy room (typing, a fan) would hold it again and again: then only words stop it.
          const quiet = event.quiet ?? 0;
          if (!over) {
            if (call.noises >= NOISES || quiet >= ECHO_QUIET) return;
            call.heldAt = Date.now();
            call.speaker?.pause?.();
          } else if (quiet >= ECHO_QUIET && Date.now() - quiet * 1000 - call.heldAt < ECHO_TAIL) {
            call.noises += 0.5; // it held Pyn for a moment only
            call.wentOn = true;
            goOn();
            return;
          }
          set({ over: true, level: event.level, speech: event.speech });
        }
        return;
      }
      case 'heard':
        if (get().phase !== 'listening') return;
        call.clock = { pause: call.quiet * 1000, heard: performance.now(), said: 0, text: 0 };
        set({ phase: 'hearing', level: 0, speech: false });
        // Windows' voice: nothing more is heard until the answer is over, it would be Pyn's own.
        if (!get().through) deaf();
        return;
      case 'said': {
        const { phase, muted, through } = get();
        if (muted) {
          call.pieces = [];
          return;
        }
        call.pieces.push(event.text);
        if (event.more) return;
        const text = call.pieces.join(' ').trim();
        call.pieces = [];
        if (through && (phase === 'thinking' || phase === 'speaking')) {
          saidOver(text);
          return;
        }
        // Begun over the answer and written once it was over: it is the person's turn, and this is it.
        if (phase !== 'hearing' && !(through && phase === 'listening')) return;
        if (!text) {
          listen(); // a noise Whisper wrote nothing for
          return;
        }
        if (call.clock && phase === 'hearing') call.clock.said = performance.now();
        else call.clock = null;
        void sendSaid(text);
        return;
      }
      case 'microphone':
        set({ note: say('voice.microphone', { why: event.message }) });
        return;
      case 'ended':
        if (event.message) useApp.getState().toast({ tone: 'error', title: say('voice.ended'), detail: refusal(event.message) });
        stopCall();
        return;
    }
  };

  const stopCall = () => {
    const ending = call;
    call = null;
    starts += 1;
    if (ending) {
      if (ending.speaker?.close) ending.speaker.close();
      else ending.speaker?.stop();
      ending.stopEvents();
      ending.stopChat();
    }
    set({ phase: 'off', muted: false, level: 0, speech: false, note: null, silent: false, natural: false, through: false, over: false });
  };

  return {
    phase: 'off',
    muted: false,
    level: 0,
    speech: false,
    note: null,
    silent: false,
    natural: false,
    through: false,
    over: false,

    async start() {
      if (call || get().phase !== 'off') return;
      const start = (starts += 1);
      set({ phase: 'starting', muted: false, level: 0, speech: false, note: say('voice.loading'), silent: false, natural: false, through: false, over: false });
      const voice = await voiceFor(language());
      // Ended while the voice was looked for (End is on the screen from the first moment): it does not begin.
      if (start !== starts || call) return;
      const voiceEvents = {
        started: () => {
          if (call && get().phase === 'thinking') set({ phase: 'speaking' });
          const clock = call?.clock;
          if (!call || !clock?.text) return;
          call.clock = null;
          const { pause, heard, said, text } = clock;
          void window.cortex.voiceCall.timed({ pause, write: said - heard, answer: text - said, voice: performance.now() - text }).catch(() => undefined);
        },
        idle: () => {
          if (!call) return;
          if (get().phase === 'speaking') set({ phase: 'thinking' });
          follow();
        },
        lost: () => turnByTurn(),
      };
      const speaker = new Speaker(voice, voiceEvents, language());
      const mine = {
        chat: useChat.getState().active,
        from: 0,
        taken: 0,
        answer: null,
        pieces: [],
        sending: false,
        hushed: false,
        askedAbout: null,
        hears: false,
        next: null,
        cut: false,
        heard: null,
        said: [],
        echoes: 0,
        noises: 0,
        heldAt: 0,
        wentOn: false,
        quiet: 0,
        clock: null,
        speaker,
        voiceEvents,
        stopEvents: window.cortex.on.voiceCall(heard),
        stopChat: useChat.subscribe((state, before) => {
          if (!call) return;
          // Another chat chosen: the call was this one's, and ends.
          if (state.active !== before.active && state.active !== call.chat && !call.sending) {
            get().end();
            return;
          }
          if (state.open !== before.open) follow();
        }),
      };
      call = mine;
      set({ silent: !speaker.audible });
      try {
        // The tool that answers is started while the voice model loads (electron/services/chat.ts, warmChat).
        await window.cortex.voiceCall.start(mine.chat, useChat.getState().cli);
      } catch (err) {
        if (call === mine) stopCall();
        useApp.getState().toast({ tone: 'error', title: say('voice.ended'), detail: refusal(messageOf(err)) });
      }
    },

    end() {
      if (get().phase === 'off') return;
      if (call) void window.cortex.voiceCall.end();
      stopCall();
    },

    toggleMute() {
      if (!call) return;
      const muted = !get().muted;
      const { phase, over, through } = get();
      set({ muted, level: 0, speech: false });
      if (muted) {
        call.pieces = [];
        deaf(true);
        if (over) goOn();
        if (phase === 'hearing') set({ phase: 'listening' });
      } else if (phase === 'listening') listen();
      else if (through) hear();
    },

    quiet() {
      if (!call || get().phase !== 'speaking') return;
      hush();
    },
  };
});
