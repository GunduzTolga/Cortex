import { useState } from 'react';
import { Check } from 'lucide-react';
import { DEFAULT_MODEL, SUGGESTED_MODELS } from '../lib/chat';
import { Button, Sheet, inputClass } from './kit';

const MAKERS: Array<[string, string]> = [
  ['deepseek', 'DeepSeek'],
  ['kimi', 'Kimi (Moonshot)'],
  ['glm', 'GLM (Z.ai)'],
  ['mimo', 'MiMo (Xiaomi)'],
  ['minimax', 'MiniMax'],
  ['qwen', 'Qwen (Alibaba)'],
  ['claude', 'Claude (Anthropic)'],
  ['gemini', 'Gemini (Google)'],
  ['gpt', 'GPT (OpenAI)'],
];

/** A model's maker and, from its name, what it is for: a short line under its name. */
export function describe(model: string): string {
  const name = model.toLowerCase();
  const maker = MAKERS.find(([prefix]) => name.startsWith(prefix))?.[1];
  const kind = /flash|mini|lite|fast/.test(name) ? 'hızlı, hafif' : /pro|plus|max/.test(name) ? 'daha güçlü, daha yavaş' : '';
  const parts = [maker, kind, model === DEFAULT_MODEL ? 'varsayılan' : ''].filter(Boolean);
  return parts.join(' · ');
}

/** The model list in the app's own sheet: the suggested ones, the account's others, or a name typed in. */
export function ModelPicker({ current, others, onPick, onClose }: { current: string; others: string[]; onPick: (model: string) => void; onClose: () => void }) {
  const [own, setOwn] = useState(SUGGESTED_MODELS.includes(current) || others.includes(current) ? '' : current);
  const row = (one: string) => (
    <button
      key={one}
      type="button"
      onClick={() => onPick(one)}
      className={`flex w-full items-center gap-3 rounded-xl border px-4 py-3 text-left active:bg-panel-2 ${one === current ? 'border-ink bg-gold/15' : 'border-line bg-paper-2'}`}
    >
      <span className="min-w-0 flex-1">
        <span className="block truncate font-semibold">{one}</span>
        <span className="block text-[12.5px] text-muted">{describe(one)}</span>
      </span>
      {one === current ? <Check size={18} className="shrink-0" /> : null}
    </button>
  );
  return (
    <Sheet title="Pyn’in modeli" onClose={onClose}>
      <div className="space-y-4">
        <div className="space-y-2">
          <p className="label text-muted">Önerilen</p>
          {SUGGESTED_MODELS.map(row)}
        </div>
        {others.length ? (
          <div className="space-y-2">
            <p className="label text-muted">Hesabındaki diğer modeller</p>
            <p className="text-[12.5px] text-muted">Bazıları başka bir biçim ister ve telefondan çalışmayabilir.</p>
            {others.map(row)}
          </div>
        ) : null}
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (own.trim()) onPick(own.trim());
          }}
        >
          <p className="label text-muted">Başka bir model</p>
          <div className="flex gap-2">
            <input value={own} onChange={(event) => setOwn(event.target.value)} placeholder="model adı" autoCapitalize="none" autoCorrect="off" className={inputClass} />
            <Button type="submit" disabled={!own.trim()}>
              Kullan
            </Button>
          </div>
        </form>
      </div>
    </Sheet>
  );
}
