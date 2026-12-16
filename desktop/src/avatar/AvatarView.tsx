import { useEffect, useRef, useState } from 'react';
import { MessageCircle, Sparkles, Square, Trash2, Upload, Volume2 } from 'lucide-react';
import { useChat } from '../chat/chatStore';
import { turnsOf } from '../chat/turns';
import { useLanguage, useT } from '../i18n/useT';
import type { Key } from '../i18n';
import { Button } from '../ui/ui';
import { GlbError } from './glb';
import { loadSaved, save } from './saved';
import { onVoices, Speaker, voicesFor, type VoiceChoice } from './speech';
import { Stage, type Loaded } from './stage';
import { speakableText } from './visemes';

/**
 * Karakter: Pyn with a face. A 3D head that blinks, looks about and moves its lips to what it
 * says, in the computer's own voice. The glowing head drawn in code (holo.ts) at first; a .glb
 * the person loads in its place (one made from their photo with Avaturn, MetaPerson or Character
 * Creator, docs/karakter.md says how), kept for the next start (saved.ts).
 *
 * A first try: it says what is typed here, Pyn's last answer when asked, and each new answer when
 * "read Pyn's answers aloud" is on. Nothing is sent anywhere: the voice is the system's, the
 * model is read from disk and kept in the window's own storage.
 */

/** One voice for the whole window, so answers are read aloud from any view once the karakter has been opened. */
const speaker = new Speaker();
const AUTO_KEY = 'cortex.karakter.auto';
const VOICE_KEY = 'cortex.karakter.voice';
const MAX_BYTES = 300 * 1024 * 1024;

type Status = { tone: 'info' | 'warn' | 'error'; key: Key; values?: Record<string, string | number> } | null;

const GLB_WORD: Record<GlbError['code'], Key> = {
  'not-glb': 'karakter.error.notGlb',
  compressed: 'karakter.error.compressed',
  external: 'karakter.error.external',
};

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* for this run */
  }
}

/** The last answer in the chat in front, as words to say. */
function lastAnswer(): string {
  const state = useChat.getState();
  const chat = state.active ? state.open[state.active] : undefined;
  if (!chat) return '';
  const turns = turnsOf(chat.events);
  for (let i = turns.length - 1; i >= 0; i -= 1) if (turns[i].text.trim()) return speakableText(turns[i].text);
  return '';
}

function describe(loaded: Loaded): Status {
  if (!loaded.mouth) return { tone: 'warn', key: 'karakter.model.noMouth', values: { count: loaded.shapes } };
  return { tone: 'info', key: loaded.visemes ? 'karakter.model.visemes' : 'karakter.model.arkit', values: { count: loaded.shapes } };
}

export function AvatarView({ visible }: { visible: boolean }) {
  const t = useT();
  const language = useLanguage();
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<Stage | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const [modelName, setModelName] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>(null);
  const [text, setText] = useState('');
  const [speaking, setSpeaking] = useState(false);
  const [silent, setSilent] = useState(false);
  const [auto, setAuto] = useState(() => stored(AUTO_KEY) === '1');
  const [voices, setVoices] = useState<VoiceChoice[]>(() => voicesFor(language));
  const [voice, setVoice] = useState(() => stored(VOICE_KEY) ?? '');

  useEffect(() => {
    if (!host.current) return;
    let live = true;
    const made = new Stage(host.current, speaker);
    stage.current = made;
    void loadSaved().then(async (kept) => {
      if (!kept || !live) return;
      try {
        const loaded = await made.loadGlb(kept.bytes);
        if (!live) return;
        setModelName(kept.name);
        setStatus(describe(loaded));
      } catch {
        await save(null);
      }
    });
    return () => {
      live = false;
      speaker.stop();
      made.dispose();
      stage.current = null;
    };
  }, []);

  useEffect(() => stage.current?.setVisible(visible), [visible]);

  useEffect(() => {
    const refresh = () => setVoices(voicesFor(language));
    refresh();
    return onVoices(refresh);
  }, [language]);

  const say = async (words: string) => {
    const spoken = words.trim();
    if (!spoken) return;
    setSpeaking(true);
    const result = await speaker.speak(spoken, { language, voice: voice || undefined });
    setSilent(!result.voiced);
    setSpeaking(false);
  };

  // Each answer Pyn finishes, read aloud while "read answers aloud" is on, whichever view is in front.
  const turnsEnded = useChat((state) => state.turnsEnded);
  const seen = useRef(turnsEnded);
  useEffect(() => {
    if (turnsEnded === seen.current) return;
    seen.current = turnsEnded;
    if (!auto) return;
    const answer = lastAnswer();
    if (answer) void say(answer);
    // Only a turn ending says anything.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turnsEnded]);

  const choose = async (picked: File | undefined) => {
    if (!picked || !stage.current) return;
    if (picked.size > MAX_BYTES) return setStatus({ tone: 'error', key: 'karakter.error.large' });
    setStatus({ tone: 'info', key: 'karakter.model.loading' });
    try {
      const bytes = await picked.arrayBuffer();
      const loaded = await stage.current.loadGlb(bytes);
      setModelName(picked.name);
      setStatus(describe(loaded));
      await save({ name: picked.name, bytes });
    } catch (error) {
      stage.current.showHolo();
      setModelName(null);
      setStatus({ tone: 'error', key: error instanceof GlbError ? GLB_WORD[error.code] : 'karakter.error.load' });
    }
  };

  const holo = async () => {
    stage.current?.showHolo();
    setModelName(null);
    setStatus(null);
    await save(null);
  };

  return (
    <div className="relative h-full overflow-hidden" style={{ background: 'radial-gradient(ellipse at 50% 40%, #0d2a3a 0%, #06121b 55%, #03080c 100%)' }} data-karakter>
      <div ref={host} className="absolute inset-0" data-karakter-stage />

      <div className="absolute left-4 top-3 max-w-[50%] text-[11px] text-cyan-100/80">
        <p className="font-black uppercase tracking-widest text-cyan-200">{modelName ?? t('karakter.holo')}</p>
        {status ? (
          <p className={status.tone === 'error' ? 'text-red-300' : status.tone === 'warn' ? 'text-amber-200' : 'text-cyan-100/70'} data-karakter-status>
            {t(status.key, status.values)}
          </p>
        ) : null}
      </div>

      <div className="absolute right-4 top-3 flex gap-2">
        <Button tone="ghost" onClick={() => void holo()} disabled={!modelName} data-karakter-holo>
          <Sparkles size={13} />
          {t('karakter.holo.show')}
        </Button>
        <Button tone="primary" onClick={() => file.current?.click()} data-karakter-load>
          <Upload size={13} />
          {t('karakter.load')}
        </Button>
        {modelName ? (
          <Button tone="danger" onClick={() => void holo()} title={t('karakter.forget')} aria-label={t('karakter.forget')}>
            <Trash2 size={13} />
          </Button>
        ) : null}
        <input
          ref={file}
          type="file"
          accept=".glb,model/gltf-binary"
          className="hidden"
          onChange={(event) => {
            void choose(event.target.files?.[0]);
            event.target.value = '';
          }}
        />
      </div>

      <div className="absolute inset-x-4 bottom-4 mx-auto flex max-w-3xl flex-col gap-2 rounded-xl border border-cyan-300/20 bg-black/40 p-3 backdrop-blur">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault();
              void say(text);
            }
          }}
          rows={2}
          placeholder={t('karakter.say.placeholder')}
          className="w-full resize-none rounded-lg border border-cyan-300/20 bg-black/30 px-3 py-2 text-[13px] text-cyan-50 placeholder:text-cyan-100/40 focus:border-cyan-300/60 focus:outline-none"
          data-karakter-text
        />
        <div className="flex flex-wrap items-center gap-2">
          {speaking ? (
            <Button tone="ghost" onClick={() => speaker.stop()} data-karakter-stop>
              <Square size={13} />
              {t('karakter.stop')}
            </Button>
          ) : (
            <Button tone="primary" onClick={() => void say(text)} disabled={!text.trim()} data-karakter-say>
              <Volume2 size={13} />
              {t('karakter.say')}
            </Button>
          )}
          <Button tone="ghost" onClick={() => void say(lastAnswer())} data-karakter-last>
            <MessageCircle size={13} />
            {t('karakter.last')}
          </Button>
          <label className="flex items-center gap-1.5 text-[11px] text-cyan-100/80">
            <input
              type="checkbox"
              checked={auto}
              onChange={(event) => {
                setAuto(event.target.checked);
                store(AUTO_KEY, event.target.checked ? '1' : '0');
              }}
              data-karakter-auto
            />
            {t('karakter.auto')}
          </label>
          {voices.length ? (
            <select
              value={voice}
              onChange={(event) => {
                setVoice(event.target.value);
                store(VOICE_KEY, event.target.value);
              }}
              className="ml-auto max-w-[14rem] rounded-md border border-cyan-300/20 bg-black/40 px-2 py-1 text-[11px] text-cyan-50"
              aria-label={t('karakter.voice')}
            >
              <option value="">{t('karakter.voice.default')}</option>
              {voices.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </select>
          ) : null}
        </div>
        {!voices.length || silent ? <p className="text-[11px] text-amber-200" data-karakter-novoice>{t('karakter.voice.none')}</p> : null}
      </div>
    </div>
  );
}
