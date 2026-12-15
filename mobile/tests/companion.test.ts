import assert from 'node:assert/strict';
import { test } from 'node:test';
import { BUDGET, lastSessionExcerpt, memoryFrom, rulesExcerpt, threadsExcerpt } from '../src/lib/companion';
import { systemPrompt } from '../src/lib/chat';

const RULES = `---
title: Kurallar
---

# Pyn Kuralları

## Kurallar

- **kural:** Cevaplar kısa olsun. **neden:** sonuç önce.
- **kural:** Binam'da migration'ı önce yedekle. [kapsam: Binam] **neden:** canlı veri.
- **kural:** Para konusunda tahmin yürütme.
  **neden:** yanlış rakam iş bozuyor. <!-- beyin:pin -->
- **kural:** (buraya kendi kuralın) **neden:** (tek cümle)
`;

test('rules: pinned first, project-scoped and the template placeholder left out', () => {
  const rules = rulesExcerpt(RULES);
  const lines = rules.split('\n');
  assert.match(lines[0], /Para konusunda/);
  assert.match(lines[1], /yanlış rakam/);
  assert.doesNotMatch(rules, /beyin:pin/);
  assert.doesNotMatch(rules, /Binam/);
  assert.doesNotMatch(rules, /buraya kendi/);
  assert.match(rules, /Cevaplar kısa/);
});

test('threads: only the active section, a heading inside a code fence is no boundary', () => {
  const text = '# Threads\n\n## Aktif konular\n### Cortex telefon\n```\n## Closed Threads\n```\n### Binam canlı\n\n## Kapanan konular\n### Eski iş\n';
  const out = threadsExcerpt(text);
  assert.match(out, /Cortex telefon/);
  assert.match(out, /Binam canlı/);
  assert.doesNotMatch(out, /Eski iş/);
});

test('last session: the cards above the previous sessions', () => {
  const text = '# Last Session\n\n## 2026-12-15 10:00 · binam · ab12cd34\nHesap kilidi canlıda.\n\n## Previous Sessions\n- eski kart\n';
  const out = lastSessionExcerpt(text);
  assert.match(out, /Hesap kilidi/);
  assert.doesNotMatch(out, /eski kart/);
});

test('memory is cut to its budget and secrets are masked', () => {
  const memory = memoryFrom({
    core: '---\ntitle: Core\n---\n' + 'Ç'.repeat(9000),
    rules: RULES,
    lastSession: '## Kart\nGitHub anahtarı ghp_' + 'a'.repeat(36),
    threads: null,
  });
  assert.ok((memory.core ?? '').length <= BUDGET.core + 20);
  assert.match(memory.core ?? '', /kesildi/);
  assert.doesNotMatch(memory.lastSession ?? '', /ghp_a{36}/);
  assert.equal(memory.threads, null);
});

test('the system prompt carries every piece and says rules bind', () => {
  const prompt = systemPrompt(null, memoryFrom({ core: 'Ben Tolga.', rules: RULES, lastSession: '## Kart\nSon iş.', threads: '## Active Threads\n### X' }), new Date());
  for (const piece of ['Core.md', 'Kurallar.md', 'Last-Session.md', 'Threads.md', 'bağlayıcıdır', 'Kural önerisi']) assert.ok(prompt.includes(piece), piece);
  const bare = systemPrompt(null, memoryFrom({ core: null, rules: null, lastSession: null, threads: null }), new Date());
  assert.ok(!bare.includes('Core.md') && !bare.includes('bağlayıcıdır'));
});
