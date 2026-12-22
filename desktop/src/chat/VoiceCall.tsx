import { Mic, MicOff, PhoneOff } from 'lucide-react';
import type { Key } from '../i18n';
import { useT } from '../i18n/useT';
import { type CallPhase, useVoiceCall } from './voiceCallStore';

/**
 * The voice call in place of the message field (src/chat/voiceCallStore.ts holds it): Pyn's orb, what the call is
 * doing, mute and end. The orb moves with the person's voice while it listens, breathes while Pyn speaks, and turns
 * while the words are written or the answer thought; tapped while Pyn speaks, it is quiet. When the person speaks over
 * Pyn, the orb is theirs at once.
 */

const PHASE: Record<Exclude<CallPhase, 'off'>, Key> = {
  starting: 'voice.phase.starting',
  listening: 'voice.phase.listening',
  hearing: 'voice.phase.hearing',
  thinking: 'voice.phase.thinking',
  speaking: 'voice.phase.speaking',
  asking: 'voice.phase.asking',
};

const HINT: Partial<Record<CallPhase, Key>> = {
  listening: 'voice.hint.listening',
  speaking: 'voice.hint.speaking',
  asking: 'voice.hint.asking',
};

export function VoiceCallDock({ big = false }: { big?: boolean }) {
  const t = useT();
  const phase = useVoiceCall((s) => s.phase);
  const muted = useVoiceCall((s) => s.muted);
  const level = useVoiceCall((s) => s.level);
  const speech = useVoiceCall((s) => s.speech);
  const note = useVoiceCall((s) => s.note);
  const through = useVoiceCall((s) => s.through);
  const over = useVoiceCall((s) => s.over);
  const call = useVoiceCall.getState();
  if (phase === 'off') return null;
  const orb = over ? 'listening' : muted && phase === 'listening' ? 'muted' : phase === 'starting' || phase === 'hearing' || phase === 'thinking' ? 'thinking' : phase;
  const label = over ? t('voice.phase.listening') : muted && phase === 'listening' ? t('voice.phase.muted') : t(PHASE[phase]);
  const hintKey = over ? undefined : muted && phase === 'listening' ? 'voice.hint.muted' : phase === 'speaking' && through && !muted ? 'voice.hint.through' : HINT[phase];
  // The voice's loudness, from the microphone: the orb grows with it while someone speaks.
  const grow = orb === 'listening' ? 1 + Math.min(0.32, level * (speech ? 0.45 : 0.2)) : 1;
  return (
    <div className={big ? 'w-full' : 'px-4 pb-4 pt-2'} data-voice-call={phase} data-voice-over={over ? 'true' : 'false'} data-voice-muted={muted ? 'true' : 'false'}>
      <div className="mx-auto flex w-full max-w-[46rem] flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl border border-zinc-200 bg-paper-2 px-4 py-3 shadow-[0_10px_30px_-18px_rgba(27,23,18,0.45)]">
        <button
          type="button"
          onClick={() => call.quiet()}
          title={t('voice.orb')}
          aria-label={t('voice.orb')}
          className="relative flex h-14 w-14 shrink-0 items-center justify-center rounded-full focus-visible:outline-2 focus-visible:outline-offset-2"
          data-voice-orb={orb}
        >
          <span className="voice-orb-ring absolute inset-0 rounded-full" data-orb={orb} aria-hidden />
          <span className="voice-orb h-11 w-11 rounded-full transition-transform duration-100" data-orb={orb} style={{ transform: `scale(${grow})` }} aria-hidden />
        </button>
        <div className="min-w-[11rem] flex-1" aria-live="polite">
          <div className="text-[14px] font-semibold text-darkDelegation" data-voice-phase>
            {label}
          </div>
          {note || hintKey ? (
            <div className="mt-0.5 text-[12px] leading-snug text-zinc-500" data-voice-note>
              {note ?? (hintKey ? t(hintKey) : '')}
            </div>
          ) : null}
        </div>
        {/* In a narrow column (the notes panel open) these take a row of their own, so the words keep their width. */}
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => call.toggleMute()}
            aria-pressed={muted}
            title={t(muted ? 'voice.unmute' : 'voice.mute')}
            className="flex h-10 items-center gap-1.5 rounded-full border border-zinc-200 px-3 text-[12.5px] text-zinc-600 hover:border-zinc-400 hover:text-darkDelegation"
            data-voice-mute
          >
            {muted ? <MicOff size={15} /> : <Mic size={15} />}
            {t(muted ? 'voice.unmute' : 'voice.mute')}
          </button>
          <button
            type="button"
            onClick={() => call.end()}
            title={t('voice.end')}
            className="flex h-10 items-center gap-1.5 rounded-full bg-bad px-3.5 text-[12.5px] font-medium text-white hover:opacity-90"
            data-voice-end
          >
            <PhoneOff size={15} />
            {t('voice.end')}
          </button>
        </div>
      </div>
    </div>
  );
}
