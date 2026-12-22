import { useState } from 'react';
import { ChevronDown, ChevronRight, ScrollText } from 'lucide-react';
import { isMine, type Task } from '../lib/tasks';
import { ago, capturedAt, inboxSummary, type InboxCard } from '../lib/waiting';
import { Banner } from './kit';
import { ThemeIcon } from './icons';
import { PynOrb } from './Orb';
import { Tasks } from './Tasks';

/** How many waiting cards the screen lists; the rest are a tap away in the inbox folder. */
const SHOWN = 12;

/**
 * Seni bekleyenler: everything waiting, on one screen. The person's open tasks first (late, today, coming), the ones
 * an AI tool has folded under them, then the capture inbox: the cards waiting to be sorted, who wrote each one (Pyn, a
 * quick note, Claude Code…), the rules Pyn proposed, and a plain warning when the pile has stopped moving. A task is
 * finished or put off from its note; the cards are only read here, and sorted by an agent on a computer.
 */
export function Waiting({ tasks, cards, onOpen, onInbox }: { tasks: Task[]; cards: InboxCard[]; onOpen: (path: string) => void; onInbox: () => void }) {
  const now = new Date();
  const summary = inboxSummary(cards, now);
  const waiting = cards.filter((card) => card.waiting);
  const mine = tasks.filter(isMine);
  const theirs = tasks.filter((task) => !isMine(task));
  const [shown, setShown] = useState(false);
  return (
    <div className="pb-6">
      {mine.length ? (
        <Tasks tasks={mine} onOpen={onOpen} />
      ) : (
        <p className="px-4 pt-4 text-[14px] text-muted">Seni bekleyen görev yok. Tarihi olan görevler o sabah hatırlatılır.</p>
      )}

      {theirs.length ? (
        <section className="pt-1">
          <button type="button" aria-expanded={shown} onClick={() => setShown(!shown)} className="flex min-h-11 w-full items-center gap-2 px-4 text-left active:bg-panel-2">
            <PynOrb size={18} />
            <span className="label flex-1 text-muted">Pyn ve ajanlarda · {theirs.length}</span>
            <ChevronDown size={16} className={`text-dim transition-transform ${shown ? 'rotate-180' : ''}`} />
          </button>
          {shown ? (
            <>
              <p className="px-4 text-[12.5px] leading-relaxed text-dim">Bunlar seni beklemiyor: ajan bir bilgisayarda çalışınca ilerler. Artık gerekmeyeni açıp kapatabilirsin.</p>
              <Tasks tasks={theirs} onOpen={onOpen} />
            </>
          ) : null}
        </section>
      ) : null}

      <section className="px-4 pt-3">
        <p className="label mb-2 text-muted">Gelen kutusu · {summary.waiting ? `${summary.waiting} kart bekliyor` : 'boş'}</p>
        {summary.stuck ? (
          <div className="mb-3">
            <Banner tone="warn">
              En eski kart {summary.oldestDays} gündür bekliyor: kartları ayıklayan ajan (sunucu ya da masaüstü) çalışmıyor olabilir.
            </Banner>
          </div>
        ) : null}
        {waiting.length ? (
          <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper-2">
            {waiting.slice(0, SHOWN).map((card) => (
              <li key={card.path}>
                <button type="button" onClick={() => onOpen(card.path)} className="flex w-full items-start gap-3 px-3.5 py-3 text-left active:bg-panel-2">
                  <span className="mt-0.5">{card.by === 'Pyn' ? <PynOrb size={19} /> : <ThemeIcon icon="yakala" tone="arduvaz" size={19} />}</span>
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 block font-semibold">{card.title}</span>
                    <span className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[12px]">
                      <span className="rounded-full bg-panel-2 px-2 py-0.5 text-muted">{card.by}</span>
                      {card.rule ? (
                        <span className="flex items-center gap-1 rounded-full bg-menekse/12 px-2 py-0.5 text-menekse">
                          <ScrollText size={12} /> Kural önerisi
                        </span>
                      ) : null}
                      <span className="text-dim">{ago(capturedAt(card), now)}</span>
                    </span>
                  </span>
                  <ChevronRight size={16} className="mt-1 shrink-0 text-dim" />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[14px] text-muted">Ayıklanmayı bekleyen kart yok.</p>
        )}
        {waiting.length > SHOWN ? (
          <button type="button" onClick={onInbox} className="mt-2 w-full rounded-xl px-3 py-2.5 text-left text-[14px] text-muted active:bg-panel-2">
            ve {waiting.length - SHOWN} kart daha: gelen kutusunu aç
          </button>
        ) : null}
        <p className="mt-3 text-[12.5px] leading-relaxed text-dim">
          Telefon kartları yalnız ekler. Sunucudaki ya da masaüstündeki ajan onları bilgiye, göreve ya da projeye taşır; kural önerilerini Kurallar’a işler.
        </p>
      </section>
    </div>
  );
}
