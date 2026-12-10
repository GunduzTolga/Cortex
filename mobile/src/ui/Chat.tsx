import { useEffect, useRef, useState } from 'react';
import { ArrowUp, BookOpen, ListChecks, NotebookPen, RotateCcw, Search } from 'lucide-react';
import { ChatError, type Message, type Model, type Step, type VaultTools, systemPrompt, turn } from '../lib/chat';
import { Browser } from '@capacitor/browser';
import { renderNote } from '../lib/markdown';
import { linkTarget } from '../lib/vault';
import { Banner, Button, Sheet, Spinner } from './kit';

/**
 * Pyn on the phone. The conversation is kept on the phone (localStorage, the last 60 messages) until "Yeni sohbet";
 * each turn goes to the model with the vault's tools; a capture the model asks for is shown first and written only
 * when the person approves it.
 */

const KEPT = 'cortex.chat';
const SESSION = 'cortex.chat.session';

/** The conversation's id, kept with it; a new one for every new conversation. */
function sessionId(fresh = false): string {
  try {
    const kept = fresh ? null : localStorage.getItem(SESSION);
    if (kept) return kept;
    const made = crypto.randomUUID();
    localStorage.setItem(SESSION, made);
    return made;
  } catch {
    return crypto.randomUUID();
  }
}

interface Shown {
  role: 'user' | 'assistant' | 'step';
  text: string;
  step?: Step;
}

function load(): Message[] {
  try {
    const raw = localStorage.getItem(KEPT);
    return raw ? (JSON.parse(raw) as Message[]) : [];
  } catch {
    return [];
  }
}

const STEP_ICONS = { search_notes: Search, read_note: BookOpen, list_tasks: ListChecks, capture_note: NotebookPen } as const;
const STEP_WORDS: Record<string, string> = { search_notes: 'Notlarda aradı', read_note: 'Notu okudu', list_tasks: 'Görevlere baktı', capture_note: 'Not yazmak istedi' };

/** The messages as shown: the person's and Pyn's words, and the tool steps between them. */
function shownOf(messages: Message[]): Shown[] {
  const out: Shown[] = [];
  for (const message of messages) {
    if (message.role === 'user' && message.content) out.push({ role: 'user', text: message.content });
    if (message.role === 'assistant') {
      for (const call of message.tool_calls ?? []) {
        let detail = '';
        try {
          const args = JSON.parse(call.function.arguments || '{}') as Record<string, unknown>;
          detail = String(args.query ?? args.path ?? args.title ?? '');
        } catch {
          /* no detail */
        }
        out.push({ role: 'step', text: detail, step: { kind: 'tool', name: call.function.name, detail } });
      }
      if (message.content) out.push({ role: 'assistant', text: message.content });
    }
  }
  return out;
}

export function Chat({ model, tools, core, onSettings, onOpen }: { model: Model | null; tools: VaultTools; core: string | null; onSettings: () => void; onOpen: (path: string) => void }) {
  const [messages, setMessages] = useState<Message[]>(load);
  const [session, setSession] = useState(() => sessionId());
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState<Step[]>([]);
  const [asking, setAsking] = useState<{ title: string; text: string; answer: (yes: boolean) => void } | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    try {
      localStorage.setItem(KEPT, JSON.stringify(messages.slice(-60)));
    } catch {
      /* kept for this session */
    }
    end.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, live, busy]);

  const confirmTools: VaultTools = {
    ...tools,
    confirm: (title, text) => new Promise<boolean>((resolve) => setAsking({ title, text, answer: resolve })),
  };

  const send = async () => {
    const text = draft.trim();
    if (!text || busy || !model) return;
    const asked: Message = { role: 'user', content: text };
    const before = [...messages, asked];
    setMessages(before);
    setDraft('');
    setBusy(true);
    setError(null);
    setLive([]);
    try {
      const added = await turn({ ...model, session }, [{ role: 'system', content: systemPrompt(null, core, new Date()) }, ...before], confirmTools, (step) => setLive((now) => [...now, step]));
      setMessages([...before, ...added]);
    } catch (err) {
      setError(err instanceof ChatError ? err.message : err instanceof Error ? err.message : 'Bir şey ters gitti.');
    }
    setLive([]);
    setBusy(false);
  };

  const shown = shownOf(messages);

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-4 py-3">
        {!model ? (
          <div className="space-y-3 py-6">
            <Banner tone="warn">Pyn’le konuşmak için Ayarlar’dan OpenCode Go anahtarını gir.</Banner>
            <Button tone="gold" className="w-full" onClick={onSettings}>
              Ayarlar’a git
            </Button>
          </div>
        ) : null}
        {model && !shown.length && !busy ? (
          <div className="py-10 text-center">
            <p className="font-display text-2xl font-semibold">Merhaba, ben Pyn.</p>
            <p className="mt-2 text-[14.5px] text-muted">Notlarında arayabilir, görevlerine bakabilir, gelen kutuna not bırakabilirim.</p>
          </div>
        ) : null}
        <div className="space-y-3">
          {shown.map((one, index) =>
            one.role === 'user' ? (
              <div key={index} className="ml-10 rounded-2xl rounded-br-md bg-gold/25 px-3.5 py-2.5 text-[15px] whitespace-pre-wrap">
                {one.text}
              </div>
            ) : one.role === 'assistant' ? (
              <div
                key={index}
                className="note mr-4 text-[15px]"
                onClick={(event) => {
                  const hit = linkTarget(event.target);
                  if (!hit) return;
                  event.preventDefault();
                  if ('external' in hit) void Browser.open({ url: hit.external });
                  else if (hit.note) onOpen(hit.note);
                }}
                dangerouslySetInnerHTML={{ __html: renderNote(one.text) }}
              />
            ) : (
              <StepLine key={index} step={one.step!} />
            ),
          )}
          {live.map((step, index) => (
            <StepLine key={'live' + index} step={step} />
          ))}
          {busy ? (
            <p className="flex items-center gap-2 text-[14px] text-muted">
              <Spinner size={14} /> Pyn düşünüyor…
            </p>
          ) : null}
          {error ? <Banner tone="bad">{error}</Banner> : null}
          <div ref={end} />
        </div>
      </div>
      <div className="border-t border-line bg-paper px-3 pt-2 pb-2">
        <div className="flex items-end gap-2">
          {messages.length ? (
            <button type="button" onClick={() => {
                setMessages([]);
                setError(null);
                setSession(sessionId(true));
              }}
              disabled={busy} className="mb-1 rounded-lg p-2 text-muted active:bg-panel-2" aria-label="Yeni sohbet">
              <RotateCcw size={20} />
            </button>
          ) : null}
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={model ? 'Pyn’e yaz…' : 'Önce anahtar gir'}
            rows={1}
            disabled={!model}
            className="max-h-36 min-h-11 flex-1 resize-none rounded-2xl border border-line bg-paper-2 px-3.5 py-2.5 text-[15px] outline-none focus:border-ink"
          />
          <button
            type="button"
            onClick={() => void send()}
            disabled={busy || !draft.trim() || !model}
            className="mb-0.5 flex h-11 w-11 items-center justify-center rounded-full border-[1.5px] border-ink bg-gold text-onGold disabled:opacity-40"
            aria-label="Gönder"
          >
            <ArrowUp size={20} />
          </button>
        </div>
        {model ? <p className="mt-1 px-1 text-[11px] text-dim">{model.model}</p> : null}
      </div>
      {asking ? (
        <Sheet
          title="Pyn not yazmak istiyor"
          onClose={() => {
            asking.answer(false);
            setAsking(null);
          }}
        >
          <p className="font-semibold">{asking.title || 'Not'}</p>
          <p className="mt-2 max-h-60 overflow-y-auto rounded-xl bg-paper-2 p-3 text-[14px] whitespace-pre-wrap">{asking.text}</p>
          <p className="mt-2 text-[12.5px] text-muted">Gelen kutusuna (📥 000-Inbox/Yakala) yeni bir kart olarak yazılır.</p>
          <div className="mt-4 flex gap-2">
            <Button
              className="flex-1"
              onClick={() => {
                asking.answer(false);
                setAsking(null);
              }}
            >
              Reddet
            </Button>
            <Button
              tone="gold"
              className="flex-1"
              onClick={() => {
                asking.answer(true);
                setAsking(null);
              }}
            >
              Yaz
            </Button>
          </div>
        </Sheet>
      ) : null}
    </div>
  );
}

function StepLine({ step }: { step: Step }) {
  const Icon = STEP_ICONS[step.name as keyof typeof STEP_ICONS] ?? Search;
  return (
    <p className="flex items-center gap-2 text-[13px] text-muted">
      <Icon size={14} className="shrink-0" />
      <span className="truncate">
        {STEP_WORDS[step.name] ?? step.name}
        {step.detail ? `: ${step.detail}` : ''}
      </span>
    </p>
  );
}
