import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildCard, INBOX } from '../src/lib/capture';
import { ago, cardOf, daysWaiting, inInbox, inboxSummary, PYN_ORIGIN, sortCards } from '../src/lib/waiting';

const NOW = new Date('2026-12-18T10:00:00+03:00');
const card = (front: string, name = '2026-12-18-0900-x.md', body = '# Başlık\n') => cardOf(`${INBOX}/${name}`, `---\n${front}\n---\n${body}`);

test('the inbox is the capture folder, Markdown only', () => {
  assert.equal(inInbox(`${INBOX}/a.md`), true);
  assert.equal(inInbox(`${INBOX}/ek.png`), false);
  assert.equal(inInbox('📥 000-Inbox/Dump/a.md'), false);
  assert.equal(inInbox('knowledge/a.md'), false);
});

test('who wrote a card: Pyn, a quick note, an assistant through MCP, another app', () => {
  const pyn = cardOf(`${INBOX}/a.md`, buildCard({ title: 'Bir şey', text: 'metin', origin: PYN_ORIGIN, now: NOW }).text);
  assert.equal(pyn.by, 'Pyn');
  assert.equal(cardOf(`${INBOX}/b.md`, buildCard({ text: 'metin', now: NOW }).text).by, 'Hızlı not');
  assert.equal(card('arac: "mcp"\nuygulama: "claude-code"').by, 'Claude Code');
  assert.equal(card('arac: "mcp"\nuygulama: "Kendi aracım"').by, 'Kendi aracım');
  assert.equal(card('arac: "mcp"').by, 'Bir yapay zekâ aracı');
  assert.equal(card('arac: "eklenti"\nuygulama: "Cone Browser"').by, 'Cone Browser');
  assert.equal(card('tur: yakala').by, 'Bilinmiyor');
});

test('a card waits until its status moves on; a rule proposal is marked', () => {
  assert.equal(card('durum: bekliyor').waiting, true);
  assert.equal(card('tur: yakala').waiting, true);
  assert.equal(card('durum: islendi').waiting, false);
  assert.equal(card('baslik: "Kural önerisi: kısa cevap"').rule, true);
  assert.equal(card('baslik: "KURAL ÖNERİSİ: kısa cevap"').rule, true);
  assert.equal(card('baslik: "Bir kural önerisi hakkında"').rule, false);
});

test('newest first; the time from yakalandi, else from the name', () => {
  const old = card('yakalandi: "2026-12-01T09:00:00+03:00"', 'z.md');
  const fresh = card('yakalandi: "2026-12-18T09:30:00+03:00"', 'a.md');
  const named = card('tur: yakala', '2026-12-10-0800-adli.md');
  const none = card('tur: yakala', 'adsiz.md');
  assert.deepEqual(sortCards([none, old, named, fresh]).map((one) => one.path.split('/').pop()), ['a.md', '2026-12-10-0800-adli.md', 'z.md', 'adsiz.md']);
  assert.equal(daysWaiting(old, NOW), 17);
  assert.equal(daysWaiting(none, NOW), null);
});

test('a pile older than three days means the sorting has stopped', () => {
  const recent = card('yakalandi: "2026-12-17T09:00:00+03:00"');
  const stale = card('yakalandi: "2026-12-04T09:00:00+03:00"');
  const done = card('durum: islendi\nyakalandi: "2026-11-01T09:00:00+03:00"');
  assert.deepEqual(inboxSummary([recent, done], NOW), { waiting: 1, oldestDays: 1, stuck: false });
  assert.deepEqual(inboxSummary([recent, stale, done], NOW), { waiting: 2, oldestDays: 14, stuck: true });
  assert.deepEqual(inboxSummary([], NOW), { waiting: 0, oldestDays: null, stuck: false });
});

test('a time in words', () => {
  const at = (minutes: number) => NOW.getTime() - minutes * 60000;
  assert.equal(ago(at(1), NOW), 'az önce');
  assert.equal(ago(at(12), NOW), '12 dk önce');
  assert.equal(ago(at(180), NOW), '3 saat önce');
  assert.equal(ago(at(26 * 60), NOW), 'dün');
  assert.equal(ago(at(5 * 24 * 60), NOW), '5 gün önce');
  assert.equal(ago(null, NOW), '');
});
