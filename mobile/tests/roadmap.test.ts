import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import { type Roadmap, parseRoadmap } from '../src/lib/roadmap';

test('a plan is read as the engine reads it (tests/v3_yolharitasi_test.py holds the same file)', () => {
  const cases = JSON.parse(fs.readFileSync('../tests/fixtures/v3/yol-haritasi.json', 'utf8')) as Array<{ text: string; plan: Roadmap }>;
  assert.ok(cases.length > 5);
  for (const { text, plan } of cases) assert.deepEqual(parseRoadmap(text), plan, text.slice(0, 60));
});

test('a hostile line does not hold the phone', () => {
  const start = performance.now();
  for (const line of ['# ' + '#'.repeat(200_000) + ' a', '- [ ] ' + '('.repeat(200_000), '- [x] ' + ' '.repeat(200_000) + 'a']) parseRoadmap(`## Bulunan sorunlar\n${line}\n`);
  assert.ok(performance.now() - start < 1000);
});
