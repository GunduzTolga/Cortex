import { INBOX } from './capture';
import { type Front, foldToken, frontText, parseNote, titleOf } from './frontmatter';

/**
 * What waits besides the tasks: the cards in the capture inbox (📥 000-Inbox/Yakala). An agent on the server or the
 * desktop sorts them into knowledge/, tasks/ and projects/ (Cortex-Vault docs/kasa-duzeni.md); the phone only adds.
 * Each card says who wrote it and how long it has waited, so a pile nobody sorts shows, and a rule Pyn proposed is
 * marked as one.
 */

/** Pyn's own captures on the phone carry this as their `uygulama`; a quick note carries "Cortex Telefon". */
export const PYN_ORIGIN = 'Pyn (telefon)';

/** A card waiting longer than this many days means the agent that sorts the inbox has stopped. */
export const STUCK_DAYS = 3;

const DAY_MS = 24 * 60 * 60 * 1000;

export interface InboxCard {
  path: string;
  title: string;
  /** Who wrote it, in the person's words. */
  by: string;
  /** When it was captured, as written (ISO), or null. */
  at: string | null;
  /** Still waiting to be sorted: `durum: bekliyor`, or no status at all. */
  waiting: boolean;
  /** A rule Pyn proposed ("Kural önerisi: …"), for the desktop's agent to write into Kurallar.md. */
  rule: boolean;
}

/** The writers an MCP capture names (`uygulama`), in their own spelling. */
const TOOLS: Record<string, string> = {
  'claude-code': 'Claude Code',
  claude: 'Claude',
  codex: 'Codex',
  opencode: 'OpenCode',
  cursor: 'Cursor',
};

export function inInbox(path: string): boolean {
  return path.normalize('NFC').startsWith(INBOX + '/') && /\.md$/i.test(path);
}

/** Who wrote a card: Pyn or a quick note on the phone, an assistant through MCP, or the app the card names. */
export function writerOf(front: Front): string {
  const tool = foldToken(frontText(front, 'arac') ?? '');
  const app = frontText(front, 'uygulama') ?? '';
  if (tool === 'telefon') return app === PYN_ORIGIN ? 'Pyn' : 'Hızlı not';
  if (tool === 'mcp') return TOOLS[foldToken(app)] ?? (app || 'Bir yapay zekâ aracı');
  return app || frontText(front, 'arac') || 'Bilinmiyor';
}

export function cardOf(path: string, text: string): InboxCard {
  const parsed = parseNote(text);
  const title = titleOf(path, parsed);
  const status = foldToken(frontText(parsed.front, 'durum') ?? frontText(parsed.front, 'status') ?? 'bekliyor');
  return {
    path,
    title,
    by: writerOf(parsed.front),
    at: frontText(parsed.front, 'yakalandi'),
    waiting: status === 'bekliyor',
    rule: foldToken(title).startsWith('kural önerisi'),
  };
}

/** When a card was captured: its `yakalandi`, else the stamp its name starts with (`2026-12-18-1054-…`). */
export function capturedAt(card: InboxCard): number | null {
  const written = card.at ? Date.parse(card.at) : NaN;
  if (!Number.isNaN(written)) return written;
  const stamp = /(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})/.exec(card.path.split('/').pop() ?? '');
  if (!stamp) return null;
  const [, year, month, day, hour, minute] = stamp.map(Number);
  return new Date(year, month - 1, day, hour, minute).getTime();
}

/** Newest first; a card with no time last. */
export function sortCards(cards: InboxCard[]): InboxCard[] {
  return [...cards].sort((a, b) => (capturedAt(b) ?? -Infinity) - (capturedAt(a) ?? -Infinity) || a.path.localeCompare(b.path));
}

/** Whole days a card has waited. */
export function daysWaiting(card: InboxCard, now: Date): number | null {
  const at = capturedAt(card);
  return at === null ? null : Math.max(0, Math.floor((now.getTime() - at) / DAY_MS));
}

/** The waiting cards: how many, the oldest one's days, and whether the sorting has stopped. */
export function inboxSummary(cards: InboxCard[], now: Date): { waiting: number; oldestDays: number | null; stuck: boolean } {
  const waiting = cards.filter((card) => card.waiting);
  const days = waiting.map((card) => daysWaiting(card, now)).filter((value): value is number => value !== null);
  const oldestDays = days.length ? Math.max(...days) : null;
  return { waiting: waiting.length, oldestDays, stuck: oldestDays !== null && oldestDays > STUCK_DAYS };
}

/** A capture time in words: "az önce", "12 dk önce", "3 saat önce", "dün", "5 gün önce". */
export function ago(at: number | null, now: Date): string {
  if (at === null) return '';
  const minutes = Math.max(0, Math.floor((now.getTime() - at) / 60000));
  if (minutes < 2) return 'az önce';
  if (minutes < 60) return `${minutes} dk önce`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} saat önce`;
  const days = Math.floor(hours / 24);
  return days === 1 ? 'dün' : `${days} gün önce`;
}
