import type { ButtonHTMLAttributes, ReactNode } from 'react';

/** The few pieces every screen uses, in the desktop's manner: gold for the one thing to press, ink for the rest. */

type Tone = 'gold' | 'ghost' | 'quiet' | 'danger';

const TONES: Record<Tone, string> = {
  gold: 'bg-gold text-onGold border-[1.5px] border-ink/80 shadow-[2px_2px_0_var(--color-ink)] active:translate-x-[1px] active:translate-y-[1px] active:shadow-none',
  ghost: 'border border-line bg-paper-2 text-ink active:bg-panel-2',
  quiet: 'text-muted active:text-ink',
  danger: 'border border-bad/40 text-bad active:bg-bad/10',
};

export function Button({ tone = 'ghost', className = '', children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone }) {
  return (
    <button
      type="button"
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-4 text-[15px] font-semibold transition disabled:opacity-40 ${TONES[tone]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

export function Spinner({ size = 18 }: { size?: number }) {
  return <span className="inline-block animate-spin rounded-full border-2 border-dim border-t-ink" style={{ width: size, height: size }} aria-hidden />;
}

export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-40 flex flex-col justify-end bg-ink/40" onClick={onClose}>
      <div className="max-h-[92vh] overflow-y-auto rounded-t-3xl bg-paper px-5 pt-3 pb-[calc(env(safe-area-inset-bottom)+1.5rem)]" onClick={(event) => event.stopPropagation()}>
        <div className="mx-auto mb-3 h-1.5 w-12 rounded-full bg-line" />
        <h2 className="mb-3 font-display text-xl font-semibold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

export const inputClass = 'w-full rounded-xl border border-line bg-paper-2 px-3.5 py-3 text-[15px] text-ink outline-none focus:border-ink placeholder:text-dim';

export function Banner({ tone, children }: { tone: 'bad' | 'good' | 'warn'; children: ReactNode }) {
  const colours = tone === 'bad' ? 'border-bad/40 bg-bad/10 text-bad' : tone === 'good' ? 'border-good/40 bg-good/10 text-good' : 'border-warn/40 bg-gold/15 text-warn';
  return <div className={`rounded-xl border px-3.5 py-2.5 text-[14px] leading-snug ${colours}`}>{children}</div>;
}
