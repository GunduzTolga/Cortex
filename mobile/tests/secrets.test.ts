import assert from 'node:assert/strict';
import { test } from 'node:test';
import { redact } from '../src/lib/secrets';

test('masks the known token shapes', () => {
  const samples = [
    'ghp_' + 'a'.repeat(36),
    'github_pat_' + 'B'.repeat(40),
    'sk-' + 'c'.repeat(32),
    'AKIA' + 'D'.repeat(16),
    'glpat-' + 'e'.repeat(20),
    'xoxb-123-' + 'f'.repeat(20),
    'AIza' + 'g'.repeat(35),
    'npm_' + 'h'.repeat(36),
  ];
  for (const sample of samples) {
    const result = redact(`önce ${sample} sonra`);
    assert.equal(result.text, 'önce [REDACTED] sonra', sample);
    assert.equal(result.count, 1);
  }
});

test('masks a private key and the password in an address', () => {
  const kind = 'OPENSSH ' + 'PRIVATE KEY';
  const key = `-----BEGIN ${kind}-----\nabcd\nefgh\n-----END ${kind}-----`;
  assert.equal(redact(`x\n${key}\ny`).text, 'x\n[REDACTED]\ny');
  assert.equal(redact('https://ali:sifre@example.com/yol').text, 'https://[REDACTED]@example.com/yol');
});

test('leaves ordinary text alone', () => {
  assert.deepEqual(redact('Toplantı saat 14.00, oda sk-12'), { text: 'Toplantı saat 14.00, oda sk-12', count: 0 });
});
