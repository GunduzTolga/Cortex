import { useEffect, useState } from 'react';
import { Browser } from '@capacitor/browser';
import { Check, ChevronRight, KeyRound, LogOut, RefreshCw, Trash2 } from 'lucide-react';
import { DEFAULT_BASE, DEFAULT_MODEL, KEY_NAME as KEY, SUGGESTED_MODELS, listModels } from '../lib/chat';
import { getSecret, getSetting, removeSecret, setSecret, setSetting } from '../lib/storage';
import { Banner, Button, Sheet, Spinner, inputClass } from './kit';

/** The account, the vault's repository and the model: what the phone was set up with, and how to change it. */
export function Settings(props: {
  repo: string;
  notes: number;
  syncedAt: number | null;
  syncing: boolean;
  reminders: number;
  onSync: () => void;
  onChangeRepo: () => void;
  onSignOut: () => void;
  onModel: () => void;
}) {
  const [hasKey, setHasKey] = useState<boolean | null>(null);
  const [key, setKey] = useState('');
  const [model, setModel] = useState(getSetting('model') ?? DEFAULT_MODEL);
  const [base, setBase] = useState(getSetting('base') ?? DEFAULT_BASE);
  const [baseDraft, setBaseDraft] = useState(base);
  const [models, setModels] = useState<string[]>(SUGGESTED_MODELS);
  const [saved, setSaved] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);

  useEffect(() => {
    void getSecret(KEY).then(async (value) => {
      setHasKey(Boolean(value));
      if (value) setModels(await listModels(base, value));
    });
  }, [base]);

  const saveKey = async () => {
    if (!key.trim()) return;
    await setSecret(KEY, key.trim());
    setKey('');
    setHasKey(true);
    setSaved('Anahtar kaydedildi.');
    props.onModel();
    setModels(await listModels(base, key.trim()));
  };

  const forgetKey = async () => {
    await removeSecret(KEY);
    setHasKey(false);
    props.onModel();
  };

  const chooseModel = (value: string) => {
    setModel(value);
    setSetting('model', value.trim() || null);
    props.onModel();
  };

  // Saved when the field is left, and only an https address: the key goes to the address, never to a half-typed one.
  const chooseBase = (value: string) => {
    const next = value.trim().replace(/\/+$/, '') || DEFAULT_BASE;
    if (!/^https:\/\/[^/\s]+\.[^/\s]+/.test(next)) {
      setBaseDraft(base);
      return;
    }
    setBaseDraft(next);
    setBase(next);
    setSetting('base', next !== DEFAULT_BASE ? next : null);
    props.onModel();
  };

  const others = models.filter((one) => !SUGGESTED_MODELS.includes(one));

  return (
    <div className="space-y-6 px-4 py-4">
      <section className="space-y-2">
        <h2 className="text-[13px] font-semibold tracking-wide text-muted uppercase">Kasa</h2>
        <div className="rounded-xl border border-line bg-paper-2 px-4 py-3">
          <p className="font-semibold">{props.repo}</p>
          <p className="mt-0.5 text-[13px] text-muted">
            {props.notes} not
            {props.syncedAt ? ` · son eşitleme ${new Date(props.syncedAt).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' })}` : ''}
          </p>
          {props.reminders ? <p className="mt-0.5 text-[13px] text-muted">{props.reminders} görev hatırlatması kurulu (o gün 09.00)</p> : null}
        </div>
        <div className="flex gap-2">
          <Button className="flex-1" onClick={props.onSync} disabled={props.syncing}>
            {props.syncing ? <Spinner size={16} /> : <RefreshCw size={16} />}
            Eşitle
          </Button>
          <Button className="flex-1" onClick={props.onChangeRepo}>
            Depoyu değiştir
          </Button>
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-[13px] font-semibold tracking-wide text-muted uppercase">Pyn: OpenCode Go</h2>
        {hasKey === null ? <Spinner /> : null}
        {hasKey ? (
          <div className="flex items-center justify-between rounded-xl border border-line bg-paper-2 px-4 py-3">
            <span className="flex items-center gap-2 font-semibold">
              <KeyRound size={16} className="text-good" /> Anahtar kayıtlı
            </span>
            <Button tone="danger" className="min-h-9 px-3 text-[13px]" onClick={() => void forgetKey()}>
              <Trash2 size={14} /> Sil
            </Button>
          </div>
        ) : null}
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void saveKey();
          }}
        >
          <input type="password" autoComplete="off" value={key} onChange={(event) => setKey(event.target.value)} placeholder={hasKey ? 'Yeni anahtar' : 'OpenCode Go API anahtarı'} className={inputClass} />
          <Button tone="gold" type="submit" disabled={!key.trim()}>
            Kaydet
          </Button>
        </form>
        <p className="text-[12.5px] leading-relaxed text-muted">
          Anahtarı opencode.ai’de OpenCode Go aboneliğinin olduğu çalışma alanındaki API Keys bölümünden al. Telefonun şifreli deposunda durur; yalnız modele giden isteklerde kullanılır.
        </p>
        <Button tone="quiet" className="min-h-8 px-0 text-[13px]" onClick={() => void Browser.open({ url: 'https://opencode.ai/auth' })}>
          opencode.ai’yi aç
        </Button>
        {saved ? <Banner tone="good">{saved}</Banner> : null}
        <button type="button" onClick={() => setPicking(true)} className="flex w-full items-center gap-3 rounded-xl border border-line bg-paper-2 px-4 py-3 text-left active:bg-panel-2">
          <span className="min-w-0 flex-1">
            <span className="block text-[12.5px] text-muted">Pyn’in modeli</span>
            <span className="block truncate font-semibold">{model}</span>
            <span className="block text-[12.5px] text-muted">{describe(model)}</span>
          </span>
          <ChevronRight size={18} className="shrink-0 text-dim" />
        </button>
        {picking ? (
          <ModelPicker
            current={model}
            others={others}
            onPick={(one) => {
              chooseModel(one);
              setPicking(false);
            }}
            onClose={() => setPicking(false)}
          />
        ) : null}
        <details className="text-[13px] text-muted">
          <summary>Gelişmiş: modelin adresi</summary>
          <input value={baseDraft} onChange={(event) => setBaseDraft(event.target.value)} onBlur={() => chooseBase(baseDraft)} className={`${inputClass} mt-2`} autoCapitalize="none" inputMode="url" />
          <p className="mt-1">OpenAI uyumlu bir uç. Varsayılan: {DEFAULT_BASE}</p>
        </details>
      </section>

      <section className="space-y-2">
        <h2 className="text-[13px] font-semibold tracking-wide text-muted uppercase">Hesap</h2>
        <Button tone="danger" className="w-full" onClick={props.onSignOut}>
          <LogOut size={16} /> GitHub’dan çık ve telefondaki notları sil
        </Button>
      </section>

      <p className="text-center text-[12px] text-dim">Cortex Telefon {__APP_VERSION__}</p>
    </div>
  );
}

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
function ModelPicker({ current, others, onPick, onClose }: { current: string; others: string[]; onPick: (model: string) => void; onClose: () => void }) {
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
          <p className="text-[13px] font-semibold tracking-wide text-muted uppercase">Önerilen</p>
          {SUGGESTED_MODELS.map(row)}
        </div>
        {others.length ? (
          <div className="space-y-2">
            <p className="text-[13px] font-semibold tracking-wide text-muted uppercase">Hesabındaki diğer modeller</p>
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
          <p className="text-[13px] font-semibold tracking-wide text-muted uppercase">Başka bir model</p>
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
