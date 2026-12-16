import { useEffect, useRef, useState } from 'react';
import { ArrowUp, BookOpen, ChevronDown, KeyRound, ListChecks, NotebookPen, Plus, Search } from 'lucide-react';
import sitting from '../../../tema/ananas/marka/pyn-oturan-512.png';
import type { Memory } from '../lib/companion';
import { ChatError, type Message, type Model, SUGGESTED_MODELS, type Step, type VaultTools, listModels, systemPrompt, turn } from '../lib/chat';
import { setSetting } from '../lib/storage';
import { PynFace } from './icons';
import { ModelPicker } from './ModelPicker';
import { Browser } from '@capacitor/browser';
import { renderNote } from '../lib/markdown';
import { linkTarget } from '../lib/vault';
import { Banner, Button, Sheet } from './kit';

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

const SUGGESTIONS = ['Bugün neler var?', 'Gelen kutumda neler birikti?', 'Açık görevlerimi özetle'];

export function Chat({
  model,
  tools,
  memory,
  onSettings,
  onOpen,
  onModel,
  ask: incoming,
}: {
  model: Model | null;
  tools: VaultTools;
  memory: Memory;
  onSettings: () => void;
  onOpen: (path: string) => void;
  onModel: () => void;
  /** A question typed on the home screen; a new id is a new question. */
  ask?: { id: number; text: string } | null;
}) {
  const [messages, setMessages] = useState<Message[]>(load);
  const [session, setSession] = useState(() => sessionId());
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState<Step[]>([]);
  const [asking, setAsking] = useState<{ title: string; text: string; answer: (yes: boolean) => void } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const [picking, setPicking] = useState(false);
  const [others, setOthers] = useState<string[]>([]);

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

  const send = async (given?: string) => {
    const text = (given ?? draft).trim();
    if (!text || busy || !model) return;
    const asked: Message = { role: 'user', content: text };
    const before = [...messages, asked];
    setMessages(before);
    setDraft('');
    setBusy(true);
    setError(null);
    setLive([]);
    try {
      const added = await turn({ ...model, session }, [{ role: 'system', content: systemPrompt(null, memory, new Date()) }, ...before], confirmTools, (step) => setLive((now) => [...now, step]));
      setMessages([...before, ...added]);
    } catch (err) {
      setError(err instanceof ChatError ? err.message : err instanceof Error ? err.message : 'Bir şey ters gitti.');
    }
    setLive([]);
    setBusy(false);
  };

  // The home screen's question is sent as if typed here; without a model (or mid-turn) it waits in the box.
  const taken = useRef<number | null>(null);
  useEffect(() => {
    if (!incoming || taken.current === incoming.id) return;
    taken.current = incoming.id;
    if (model && !busy) void send(incoming.text);
    else setDraft(incoming.text);
  }, [incoming]);

  const shown = shownOf(messages);
  // Pyn's turns as the desktop shows them: one face beside each run of steps and answers.
  const blocks: Array<{ user: string } | { pyn: Shown[] }> = [];
  for (const one of shown) {
    const last = blocks[blocks.length - 1];
    if (one.role === 'user') blocks.push({ user: one.text });
    else if (last && 'pyn' in last) last.pyn.push(one);
    else blocks.push({ pyn: [one] });
  }
  const working = busy || live.length > 0;
  const lastBlock = blocks[blocks.length - 1];
  const liveInLast = Boolean(lastBlock && 'pyn' in lastBlock);

  const ask = (text: string) => {
    setDraft(text);
    requestAnimationFrame(() => box.current?.focus());
  };

  const startOver = () => {
    setMessages([]);
    setError(null);
    setSession(sessionId(true));
  };

  const openPicker = async () => {
    setPicking(true);
    if (model) setOthers((await listModels(model.base, model.key)).filter((one) => !SUGGESTED_MODELS.includes(one)));
  };

  const tapLink = (event: React.MouseEvent<HTMLDivElement>) => {
    const hit = linkTarget(event.target);
    if (!hit) return;
    event.preventDefault();
    if ('external' in hit) void Browser.open({ url: hit.external });
    else if (hit.note) onOpen(hit.note);
  };

  const pynRows = (items: Shown[], key: string) =>
    items.map((one, index) =>
      one.role === 'step' ? (
        <StepLine key={key + index} step={one.step!} />
      ) : (
        <div key={key + index} className="note" onClick={tapLink} dangerouslySetInnerHTML={{ __html: renderNote(one.text) }} />
      ),
    );

  const liveRows = (
    <>
      {live.map((step, index) => (
        <StepLine key={'live' + index} step={step} />
      ))}
      {busy ? <p className="text-[14px] text-muted">Pyn düşünüyor…</p> : null}
    </>
  );

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-4 pt-3 pb-4">
        {!model ? (
          <div className="flex flex-col items-center px-2 pt-6 text-center">
            <img src={sitting} alt="" className="h-36 w-36" />
            <p className="mt-3 font-display text-[26px] leading-tight">Merhaba, ben Pyn.</p>
            <p className="mt-2 text-[14.5px] leading-relaxed text-muted">Benimle konuşmak için Ayarlar’a OpenCode Go anahtarını gir.</p>
            <Button tone="gold" className="mt-5 w-full" onClick={onSettings}>
              <KeyRound size={17} /> Anahtarı gir
            </Button>
          </div>
        ) : null}
        {model && !shown.length && !working ? (
          <div className="flex flex-col items-center px-2 pt-6 text-center">
            <img src={sitting} alt="" className="h-36 w-36" />
            <p className="mt-3 font-display text-[26px] leading-tight">Merhaba, ben Pyn.</p>
            <p className="mt-2 text-[14.5px] leading-relaxed text-muted">Notlarında arar, görevlerine bakar, istersen gelen kutuna not bırakırım.</p>
            <div className="mt-5 flex w-full flex-col gap-2">
              {SUGGESTIONS.map((one) => (
                <button key={one} type="button" onClick={() => ask(one)} className="rounded-xl border border-line bg-paper-2 px-4 py-3 text-left text-[14.5px] active:bg-panel-2">
                  {one}
                </button>
              ))}
            </div>
          </div>
        ) : null}
        {shown.length ? (
          <div className="mb-2 flex justify-end">
            <button type="button" onClick={startOver} disabled={busy} className="label flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-muted active:bg-panel-2 disabled:opacity-40">
              <Plus size={13} /> Yeni sohbet
            </button>
          </div>
        ) : null}
        <div className="space-y-4">
          {blocks.map((block, index) =>
            'user' in block ? (
              <div key={index} className="flex justify-end">
                <div className="ml-10 rounded-2xl rounded-br-md border border-line bg-paper-2 px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap">{block.user}</div>
              </div>
            ) : (
              <div key={index} className="flex gap-3">
                <PynFace size={28} busy={working && index === blocks.length - 1} />
                <div className="min-w-0 flex-1 space-y-2 pt-0.5">
                  {pynRows(block.pyn, String(index))}
                  {index === blocks.length - 1 && working ? liveRows : null}
                </div>
              </div>
            ),
          )}
          {working && !liveInLast ? (
            <div className="flex gap-3">
              <PynFace size={28} busy />
              <div className="min-w-0 flex-1 space-y-2 pt-1">{liveRows}</div>
            </div>
          ) : null}
          {error ? <Banner tone="bad">{error}</Banner> : null}
          <div ref={end} />
        </div>
      </div>
      <div className="bg-paper px-3 pt-1 pb-2">
        <div className={`rounded-2xl border bg-paper-2 px-3.5 pt-2.5 pb-2 transition-colors ${model ? 'border-line focus-within:border-ink' : 'border-line opacity-60'}`}>
          <textarea
            ref={box}
            value={draft}
            onChange={(event) => {
              setDraft(event.target.value);
              const area = event.target;
              area.style.height = 'auto';
              area.style.height = `${Math.min(area.scrollHeight, 160)}px`;
            }}
            placeholder={model ? 'Pyn’e yaz…' : 'Önce anahtar gir'}
            rows={1}
            disabled={!model}
            className="block max-h-40 min-h-7 w-full resize-none bg-transparent text-[15.5px] leading-relaxed outline-none placeholder:text-dim"
          />
          <div className="mt-1.5 flex items-center gap-2">
            {model ? (
              <button type="button" onClick={() => void openPicker()} className="flex min-w-0 items-center gap-1 rounded-lg py-1 pr-1 text-[12.5px] text-muted active:text-ink">
                <span className="truncate">{model.model}</span>
                <ChevronDown size={14} className="shrink-0" />
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => {
                void send();
                if (box.current) box.current.style.height = 'auto';
              }}
              disabled={busy || !draft.trim() || !model}
              className="ml-auto flex h-10 w-10 shrink-0 items-center justify-center rounded-full border-[1.5px] border-ink bg-gold text-onGold disabled:border-line disabled:bg-panel-2 disabled:text-dim"
              aria-label="Gönder"
            >
              <ArrowUp size={19} />
            </button>
          </div>
        </div>
      </div>
      {picking && model ? (
        <ModelPicker
          current={model.model}
          others={others}
          onPick={(one) => {
            setSetting('model', one.trim() || null);
            setPicking(false);
            onModel();
          }}
          onClose={() => setPicking(false)}
        />
      ) : null}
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
      <Icon size={14} className="shrink-0 text-dim" />
      <span className="truncate">
        {STEP_WORDS[step.name] ?? step.name}
        {step.detail ? `: ${step.detail}` : ''}
      </span>
    </p>
  );
}
