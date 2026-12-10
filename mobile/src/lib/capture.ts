import { redact } from './secrets';

/**
 * A capture from the phone, written as the engine's own Yakala card (beyin_v3_mcp.capture): the inbox folder, the file
 * name (`YYYY-MM-DD-HHMM-<slug>.md`, `-2`… when the name is taken), the frontmatter (each value written as JSON, as
 * yakala._dump does) and the body. `yakala listele` / `isle` and the desktop app see it as any capture. The phone only
 * ever opens a new file there: it never changes a note, so it never meets the desktop's or the server's edits.
 */

export const INBOX = '📥 000-Inbox/Yakala';
export const TEXT_LIMIT = 200 * 1024;

/** yakala.slug: Turkish ı/İ to i/I, accents dropped, lower case, dashes, at most 48 characters, else "not". */
export function slug(text: string, limit = 48): string {
  const plain = String(text ?? '')
    .replace(/ı/g, 'i')
    .replace(/İ/g, 'I')
    .normalize('NFKD')
    .replace(/[^\x00-\x7f]/g, '')
    .toLowerCase();
  const dashed = plain.replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return dashed.slice(0, limit).replace(/-+$/, '') || 'not';
}

const two = (value: number) => String(value).padStart(2, '0');

/** The local time with its offset, to the second: Python's datetime.now().astimezone().isoformat(timespec='seconds'). */
export function isoLocal(date: Date): string {
  const offset = -date.getTimezoneOffset();
  const sign = offset >= 0 ? '+' : '-';
  const abs = Math.abs(offset);
  return (
    `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}T${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}` +
    `${sign}${two(Math.floor(abs / 60))}:${two(abs % 60)}`
  );
}

const oneLine = (text: string) => text.replace(/\s+/g, ' ').trim();

export interface Card {
  /** The card's path in the vault, the first one tried (`-2`… when it is taken). */
  name: string;
  text: string;
  /** How many secrets were masked in it. */
  redacted: number;
}

/** The card for a capture: its first file name (without the folder) and its text. */
export function buildCard(input: { title?: string; text: string; origin?: string; now?: Date }): Card {
  // A NUL byte makes the file look broken to other programs; the engine refuses it in note writes (#1306), and
  // every writer of a card (the capture screen, Pyn's tool) comes through here.
  if (`${input.title ?? ''}${input.text}${input.origin ?? ''}`.includes('\u0000')) throw new Error('Notta yazdırılamayan bir karakter (NUL) var.');
  const now = input.now ?? new Date();
  const titleMasked = redact(oneLine(input.title ?? '') || firstWords(input.text) || 'Not');
  const textMasked = redact(input.text);
  const title = titleMasked.text;
  const meta: Array<[string, unknown]> = [
    ['tur', 'yakala'],
    ['durum', 'bekliyor'],
    ['kaynak_turu', 'metin'],
    ['baslik', title],
    ['yakalandi', isoLocal(now)],
    ['arac', 'telefon'],
    ['uygulama', oneLine(input.origin ?? '') || 'Cortex Telefon'],
    ['visibility', 'internal'],
    ['untrusted', true],
  ];
  const front = ['---', ...meta.map(([key, value]) => `${key}: ${JSON.stringify(value)}`), '---'].join('\n');
  const body = ['# ' + title, '', '## Neden', '', '_(not yok)_', '', '## Icerik', '', textMasked.text.trimEnd()].join('\n');
  const stamp = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}`;
  return { name: `${stamp}-${slug(title)}.md`, text: `${front}\n\n${body.trimEnd()}\n`, redacted: titleMasked.count + textMasked.count };
}

/** The name to try after `name` was taken: `-2`, `-3`… as the engine does (at most 999). */
export function nextName(name: string, attempt: number): string {
  return attempt <= 1 ? name : name.replace(/\.md$/, `-${attempt}.md`);
}

/** A title from the first words of a text with none given. */
export function firstWords(text: string): string {
  const line = oneLine(text.split(/\r?\n/).find((one) => one.trim()) ?? '');
  return line.length > 60 ? line.slice(0, 60).replace(/\s+\S*$/, '') + '…' : line;
}

export function checkText(text: string, title = ''): string | null {
  if (!text.trim()) return 'Boş not kaydedilmez.';
  if (new TextEncoder().encode(text).length > TEXT_LIMIT) return 'Not 200 KB’tan uzun; kısaltıp yeniden dene.';
  if (text.includes('\u0000') || title.includes('\u0000')) return 'Notta yazdırılamayan bir karakter (NUL) var.';
  return null;
}
