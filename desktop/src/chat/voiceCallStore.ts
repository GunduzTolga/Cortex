import { create } from 'zustand';
import { messageOf } from '@shared/ipcError';
import { answerSince, SpokenAnswer, type VoiceCallEvent } from '@shared/voiceCall';
import { translate } from '../i18n';
import { refusal, useApp } from '../store/app';
import { useChat } from './chatStore';
import { type CallVoice, PiperSpeaker, Speaker, voiceFor, WebAudioPlayer } from './speaker';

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
 * While Pyn thinks or speaks nothing heard is sent: it never answers its own voice. Muted, the microphone is let go.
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
  /** Pyn answers in its own voice (Piper), not Windows'. */
  natural: boolean;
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
  speaker: CallVoice | null;
  /** How a voice tells the call it began and ended (Windows' voice and Pyn's own share them). */
  voiceEvents: { started: () => void; idle: () => void };
  stopEvents: () => void;
  stopChat: () => void;
} | null = null;

/** Counts call starts and ends: a start still looking for its voice when the call is ended (or started again) stops. */
let starts = 0;

export const useVoiceCall = create<VoiceCallState>((set, get) => {
  const listen = () => {
    if (!call || get().muted) return;
    set({ phase: 'listening', level: 0, speech: false });
    void window.cortex.voiceCall.listen();
  };

  /** The answer is over and said: listening again. */
  const afterAnswer = () => {
    if (!call) return;
    call.answer = null;
    call.hushed = false;
    call.askedAbout = null;
    listen();
    if (get().muted) set({ phase: 'listening' });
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
    set({ phase: 'thinking' });
    const id = await chat.sendSpoken(text);
    if (!call) return;
    call.sending = false;
    if (!id) {
      // Not sent (the chat said why, where it says it): listening again.
      afterAnswer();
      return;
    }
    call.chat = id;
    follow();
  };

  /** The answer as it comes: its whole sentences said, a card waited on, its end. */
  const follow = () => {
    if (!call || !call.chat || !call.answer) return;
    const phase = get().phase;
    if (phase !== 'thinking' && phase !== 'speaking' && phase !== 'asking') return;
    const open = useChat.getState().open[call.chat];
    if (!open) return;
    const now = answerSince(open.events, call.from);
    const fresh = now.text.slice(call.taken);
    call.taken = now.text.length;
    const sentences = fresh ? call.answer.push(fresh) : [];
    const ended = now.ended && !open.running;
    if (ended) sentences.push(...call.answer.end());
    if (!call.hushed && sentences.length) call.speaker?.say(sentences);
    if (now.asking) {
      if (phase !== 'asking') set({ phase: 'asking' });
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
        if (windows && !(windows instanceof PiperSpeaker) && event.voices.includes(language())) {
          call.speaker = new PiperSpeaker(language(), window.cortex.voiceCall, new WebAudioPlayer(), windows, call.voiceEvents);
          set({ silent: false, natural: true });
        }
        set({ phase: 'listening', note: get().silent ? say('voice.silent') : null });
        listen();
        return;
      }
      case 'voice':
      case 'spoken':
      case 'voiceFailed':
        if (call.speaker instanceof PiperSpeaker) call.speaker.heard(event);
        return;
      case 'listening':
        return;
      case 'level':
        if (get().phase === 'listening') set({ level: event.level, speech: event.speech });
        return;
      case 'heard':
        if (get().phase !== 'listening') return;
        // Nothing more is heard until the answer is over: it would be Pyn's own voice.
        set({ phase: 'hearing', level: 0, speech: false });
        void window.cortex.voiceCall.hold();
        return;
      case 'said': {
        call.pieces.push(event.text);
        if (event.more) return;
        const text = call.pieces.join(' ').trim();
        call.pieces = [];
        if (get().phase !== 'hearing') return;
        if (!text) {
          listen(); // a noise Whisper wrote nothing for
          return;
        }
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
    set({ phase: 'off', muted: false, level: 0, speech: false, note: null, silent: false, natural: false });
  };

  return {
    phase: 'off',
    muted: false,
    level: 0,
    speech: false,
    note: null,
    silent: false,
    natural: false,

    async start() {
      if (call || get().phase !== 'off') return;
      const start = (starts += 1);
      set({ phase: 'starting', muted: false, level: 0, speech: false, note: say('voice.loading'), silent: false, natural: false });
      const voice = await voiceFor(language());
      // Ended while the voice was looked for (End is on the screen from the first moment): it does not begin.
      if (start !== starts || call) return;
      const voiceEvents = {
        started: () => {
          if (call && get().phase === 'thinking') set({ phase: 'speaking' });
        },
        idle: () => {
          if (!call) return;
          if (get().phase === 'speaking') set({ phase: 'thinking' });
          follow();
        },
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
        await window.cortex.voiceCall.start();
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
      set({ muted, level: 0, speech: false });
      if (muted) {
        void window.cortex.voiceCall.hold(true);
        if (get().phase === 'hearing') set({ phase: 'listening' });
      } else if (get().phase === 'listening') listen();
    },

    quiet() {
      if (!call || get().phase !== 'speaking') return;
      call.hushed = true;
      call.speaker?.stop();
    },
  };
});
