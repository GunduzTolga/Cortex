import { useState } from 'react';
import { Send } from 'lucide-react';
import { checkText } from '../lib/capture';
import { captureNote } from '../lib/vault';
import { Banner, Button, Sheet, Spinner, inputClass } from './kit';

/**
 * A quick note into the vault's inbox, as a Yakala card. Speaking works through the keyboard's microphone (Gboard
 * dictates into the field); the desktop's "Yakala" processing sees the card as any capture.
 */
export function Capture({ onClose, onSaved }: { onClose: () => void; onSaved: (path: string, redacted: number) => void }) {
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    const wrong = checkText(text, title);
    if (wrong) {
      setError(wrong);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const saved = await captureNote({ title, text });
      onSaved(saved.path, saved.redacted);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Not kaydedilemedi.');
    }
    setBusy(false);
  };

  return (
    <Sheet title="Hızlı not" onClose={busy ? () => undefined : onClose}>
      <div className="space-y-3">
        <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Başlık (isteğe bağlı)" className={inputClass} />
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Ne aklında? Konuşmak için klavyenin mikrofonuna dokun."
          className={`${inputClass} min-h-40 resize-none`}
          autoFocus
        />
        {error ? <Banner tone="bad">{error}</Banner> : null}
        <p className="text-[12.5px] text-muted">Kasanın gelen kutusuna (📥 000-Inbox/Yakala) yeni bir kart olarak yazılır; bilgisayar eşitleyince orada görünür.</p>
        <Button tone="gold" className="w-full" onClick={() => void save()} disabled={busy || !text.trim()}>
          {busy ? <Spinner /> : <Send size={17} />}
          Kaydet
        </Button>
      </div>
    </Sheet>
  );
}
