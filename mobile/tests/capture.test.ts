import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildCard, checkText, firstWords, isoLocal, nextName, slug } from '../src/lib/capture';
import { isUntrusted, parseNote } from '../src/lib/frontmatter';

test('slug as the engine makes it', () => {
  assert.equal(slug('Toplantı Notları — İstanbul'), 'toplanti-notlari-istanbul');
  assert.equal(slug('Çağrı & Şükrü: öğle'), 'cagri-sukru-ogle');
  assert.equal(slug('!!!'), 'not');
  assert.ok(slug('a'.repeat(100)).length <= 48);
  assert.equal(slug('abc def '.repeat(10)).endsWith('-'), false);
});

test('local ISO time with its offset (Istanbul: +03:00)', () => {
  assert.equal(isoLocal(new Date(2026, 11, 10, 9, 5, 7)), '2026-12-10T09:05:07+03:00');
});

test('the Yakala card: name, JSON frontmatter, body', () => {
  const card = buildCard({ title: 'Süt al', text: 'Market dönüşü\n', now: new Date(2026, 11, 10, 18, 4, 0) });
  assert.equal(card.name, '2026-12-10-1804-sut-al.md');
  assert.equal(card.redacted, 0);
  assert.equal(
    card.text,
    [
      '---',
      'tur: "yakala"',
      'durum: "bekliyor"',
      'kaynak_turu: "metin"',
      'baslik: "Süt al"',
      'yakalandi: "2026-12-10T18:04:00+03:00"',
      'arac: "telefon"',
      'uygulama: "Cortex Telefon"',
      'visibility: "internal"',
      'untrusted: true',
      '---',
      '',
      '# Süt al',
      '',
      '## Neden',
      '',
      '_(not yok)_',
      '',
      '## Icerik',
      '',
      'Market dönüşü',
      '',
    ].join('\n'),
  );
  const parsed = parseNote(card.text);
  assert.equal(isUntrusted('📥 000-Inbox/Yakala/' + card.name, parsed.front), true);
});

test('a card with no title takes its first words; secrets are masked', () => {
  const card = buildCard({ text: '\n  anahtar ' + 'ghp_' + 'abcdefghijklmnopqrstuvwxyz0123456789' + ' burada', now: new Date(2026, 0, 2, 3, 4) });
  assert.equal(card.redacted, 2);
  assert.ok(!card.text.includes('ghp_'));
  assert.ok(card.text.includes('[REDACTED]'));
  assert.ok(card.name.startsWith('2026-01-02-0304-anahtar-redacted'));
});

test('names after a taken one, first words, checks', () => {
  assert.equal(nextName('a.md', 1), 'a.md');
  assert.equal(nextName('a.md', 3), 'a-3.md');
  assert.equal(firstWords('kısa'), 'kısa');
  assert.ok(firstWords('kelime '.repeat(30)).endsWith('…'));
  assert.equal(checkText('  '), 'Boş not kaydedilmez.');
  assert.match(checkText('a\u0000b') ?? '', /NUL/);
  assert.match(checkText('x'.repeat(200 * 1024 + 1)) ?? '', /200 KB/);
  assert.equal(checkText('tamam'), null);
  assert.match(checkText('tamam', 'Baş\u0000lık') ?? '', /NUL/, 'the title is checked too');
});

test('a card never carries a NUL byte, whoever writes it (engine #1306)', () => {
  assert.throws(() => buildCard({ title: 'A\u0000', text: 'metin' }), /NUL/);
  assert.throws(() => buildCard({ text: 'me\u0000tin' }), /NUL/);
});
