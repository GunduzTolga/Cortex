import assert from 'node:assert/strict';
import fs from 'node:fs';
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

// The formats below come from AvenoxBeyin 3.20-3.22 (MIT License, Copyright (c) 2026 Avenox), as in the engine's
// tests/v3_secret_patterns_formats_test.py. Every token is built at run time from repeated synthetic characters.

/** Each value is masked alone, in a sentence, quoted and as a query value; each kept text stays as written. */
function family(values: string[], kept: string[]) {
  for (const value of values) {
    for (const text of [value, `Anahtar: ${value} (sentetik).`, `"${value}"`, `key=${value}&x=1`]) {
      const result = redact(text);
      assert.ok(result.count >= 1, text);
      assert.ok(!result.text.includes(value.slice(8)), text);
    }
  }
  for (const text of kept) assert.deepEqual(redact(text), { text, count: 0 }, text);
}

test('masks webhook addresses and more provider formats', () => {
  family(
    [
      'hooks.slack.com/services/T' + 'A'.repeat(10) + '/B' + 'B'.repeat(10) + '/' + 'c'.repeat(24),
      'https://discord.com/api/webhooks/' + '1'.repeat(18) + '/' + 'd'.repeat(68),
      'https://canary.discord.com/api/v10/webhooks/' + '4'.repeat(19) + '/' + 'k'.repeat(68),
      '2'.repeat(10) + ':AA' + 'e'.repeat(33),
      'shpat_' + 'f'.repeat(32),
      'shpss_' + '0'.repeat(32),
      'dop_v1_' + 'a'.repeat(64),
      'dor_v1_' + 'b'.repeat(64),
      'pypi-AgEIcHlwaS5vcmc' + 'g'.repeat(60),
      'lin_api_' + 'h'.repeat(40),
      'dp.pt.' + 'i'.repeat(43),
      'dp.st.prd.' + 'i'.repeat(40),
      'dp.said.' + 'i'.repeat(44),
      'ntn_' + '3'.repeat(11) + 'j'.repeat(35),
    ],
    [
      'Webhook adresi hooks.slack.com/services/ altında oluşturulur.',
      'https://hooks.slack.com/services/T000/B000/XXXX',
      'https://discord.com/api/webhooks/123/abc',
      'shpat_' + 'f'.repeat(31),
      'lin_api_ anahtarı',
      'dop_v1_' + 'g'.repeat(64),
      'saat 12:30:AA',
      'build 1234567:Abc',
      'ntn_' + '3'.repeat(5),
    ],
  );
});

test('masks infrastructure and platform tokens', () => {
  family(
    [
      'pplx-' + 'a'.repeat(48),
      'hvs.' + 'b'.repeat(95),
      'hvb.' + 'c'.repeat(140),
      'd'.repeat(14) + '.atlasv1.' + 'e'.repeat(65),
      'glrt-' + 'f'.repeat(20),
      'glptt-' + 'a'.repeat(40),
      'gloas-' + 'i'.repeat(64),
      'glc_' + 'j'.repeat(40),
      'glsa_' + 'k'.repeat(32) + '_' + 'b'.repeat(8),
      'AGE-SECRET-KEY-1' + 'Q'.repeat(58),
      'sntryu_' + 'c'.repeat(64),
      'sntrys_eyJ' + 'c'.repeat(60) + '=_' + 'd'.repeat(43),
      'pscale_tkn_' + 'l'.repeat(43),
      'PMAK-' + 'd'.repeat(24) + '-' + 'e'.repeat(34),
      'pul-' + 'f'.repeat(40),
      'HRKU-AA' + 'n'.repeat(58),
      'dapi' + 'a'.repeat(32),
      'ops_eyJ' + 'o'.repeat(260),
      'pnu_' + 'p'.repeat(36),
      'ico-' + 'q'.repeat(32),
      'rdme_' + 'r'.repeat(70),
      'AKCp' + 's'.repeat(69),
      'dt0c01.' + 'T'.repeat(24) + '.' + 'U'.repeat(64),
      'tk-us-' + 'v'.repeat(48),
      'sk_prod_' + '4'.repeat(24),
    ],
    [
      'pplx-' + 'a'.repeat(47),
      'hvs.' + 'b'.repeat(20),
      'pul-' + 'g'.repeat(40),
      'AGE-SECRET-KEY-1' + 'B'.repeat(58),
      'glrt- anahtarı runner kaydında kullanılır',
      'pscale_tkn_ ile başlayan anahtar',
      'sk_production_helper_function',
      'dapi_client_helper and pnu_ prefix',
    ],
  );
  // A PlanetScale token may hold dots but does not end in one: a sentence's period stays outside.
  const token = 'pscale_pw_' + 'x.y' + 'a'.repeat(40);
  for (const mark of ['.', '...', '!,', '']) assert.deepEqual(redact(`Use ${token}${mark}`), { text: `Use [REDACTED]${mark}`, count: 1 });
});

test('a value only its label tells is masked, by the lines the engine is held to as well', () => {
  const lines = JSON.parse(fs.readFileSync('../tests/fixtures/v3/parola-satirlari.json', 'utf8')) as { gizlenir: Array<[string, string]>; kalir: string[] };
  for (const [line, value] of lines.gizlenir) {
    const masked = redact(`önce\n${line}\nsonra`);
    assert.ok(!masked.text.includes(value) && masked.text.includes('[REDACTED]'), line);
    assert.ok(masked.text.startsWith('önce\n') && masked.text.endsWith('\nsonra'), line);
    assert.equal(redact(masked.text).text, masked.text, 'a second pass changes nothing');
  }
  for (const line of lines.kalir) assert.deepEqual(redact(line), { text: line, count: 0 }, line);
});

test('a key of a known shape is masked wherever it stands, by the shapes the engine is held to as well', () => {
  const shapes = JSON.parse(fs.readFileSync('../tests/fixtures/v3/anahtar-bicimleri.json', 'utf8')) as Record<string, Array<string | [string, number]>>;
  for (const [name, parts] of Object.entries(shapes).filter(([one]) => one !== '_')) {
    const key = parts.map((part) => (typeof part === 'string' ? part : part[0].repeat(part[1]).slice(0, part[1]))).join('');
    assert.deepEqual(redact(`Bunu ${key} ile dene.`), { text: 'Bunu [REDACTED] ile dene.', count: 1 }, name);
  }
});

test('a long line without a value is read once', () => {
  const begun = Date.now();
  for (const long of ['şifre '.repeat(20_000), 'a'.repeat(200_000), '| şifre '.repeat(20_000), '*'.repeat(100_000), 'kullanıcı '.repeat(20_000)]) redact(long);
  assert.ok(Date.now() - begun < 3000, String(Date.now() - begun));
});

test('masks cloud, commerce, OAuth client and webhook signing secrets', () => {
  family(
    [
      'abc8Q~' + 'Ab1_~.-x'.repeat(4),
      'SK' + '0123456789abcdef'.repeat(2),
      'ATATT3' + 'xA9_-='.repeat(31),
      'xkeysib-' + 'a1'.repeat(32) + '-' + 'Zx9'.repeat(5) + 'q',
      'rubygems_' + 'ab12'.repeat(12),
      'LTAI' + 'aB3'.repeat(6) + 'xy',
      'fo1_' + 'aB3_-'.repeat(8) + 'aBc',
      'fm2_' + 'aB3+/'.repeat(21),
      'CLOJARS_' + 'ab12'.repeat(15),
      'api_org_' + 'abcdefghij'.repeat(3) + 'abcd',
      'sha256~' + 'aB3_-'.repeat(8) + 'aBc',
      'EZAK' + 'ab3'.repeat(18),
      'duffel_test_' + 'aB3_-'.repeat(8) + 'aBc',
      'shippo_live_' + 'ab12'.repeat(10),
      'fio-u-' + 'aB3_'.repeat(16),
      'EAAA' + 'aB3_-'.repeat(12),
      'sq0atp-' + 'aB3_-'.repeat(5),
      'p8e-' + 'aB3d'.repeat(8),
      'GOCSPX-' + 'a1B2c3D4'.repeat(3) + 'e5F6',
      'whsec_' + 'g7H8i9J0'.repeat(4),
      'sb_secret_' + 'u1V2w3X4'.repeat(3) + 'y5Z6_-a',
    ],
    [
      'SK' + 'g'.repeat(32),
      'xSK' + 'a'.repeat(32),
      'LTAI' + 'a'.repeat(19),
      'shippo_live_' + 'g'.repeat(40),
      'abcdQ~' + 'a'.repeat(32),
      'sha256~ özeti dosya adında',
      'EAAA ile başlayan Square anahtarı',
      'GOCSPX- önekli istemci sırrı',
      'whsec_short1',
      'sb_secret_ anahtarı',
    ],
  );
});

test('masks AI provider, registry and Google OAuth access tokens', () => {
  family(
    [
      'gsk_' + 'a1B2c3D4'.repeat(6) + 'e5F6',
      'xai-' + 'g7H8i9J0'.repeat(9) + 'k1L2_m3N',
      'r8_' + 'o4P5q6R7'.repeat(4) + 's8T-_',
      'nvapi-' + 'u9V0w1X2'.repeat(7) + 'y3Z4_-a5',
      'dckr_pat_' + 'b6C7d8E9'.repeat(3) + 'f0-',
      'sbp_' + 'c0ffee12'.repeat(5),
      'ya29.' + 'a0AfH6SM'.repeat(12) + '_-x9',
    ],
    [
      'gsk_ önekli Groq anahtarı',
      'nvapi- anahtarı',
      'gsk_short1',
      'ya29.short',
      'Model xai-grok-4 ve xai-grok-3-mini-fast-beta denendi; xai-org/grok-1 deposu açık.',
      'pip install xai-sdk sonra xai-sdk-python örneği',
      'ya29.example adresi bir jeton değil',
    ],
  );
});

test('masks a token that holds another token as one span', () => {
  const replicate = 'r8_' + 'm7Z2'.repeat(9) + 'Q';
  for (const value of [
    'nvapi-' + 'm7Z2'.repeat(10) + '-sk-' + 'r4'.repeat(10),
    'sk-d9-' + replicate,
    'nvapi-' + 'q2'.repeat(11) + 'q-' + replicate,
    'ya29.' + 'h7m3'.repeat(4) + '-ya29.' + 'n4Z2'.repeat(5),
  ]) {
    assert.deepEqual(redact(`Before (${value}), after.`), { text: 'Before ([REDACTED]), after.', count: 1 }, value);
  }
  const groq = 'gsk_' + 'a1B2c3D4'.repeat(6) + 'e5F6';
  const github = 'ghp_' + 'a'.repeat(36);
  assert.deepEqual(redact(`${groq} ve ${github}`), { text: '[REDACTED] ve [REDACTED]', count: 2 });
});

test('masks an API-key header and an Azure SAS signature, not the prose around them', () => {
  const value = 'Synth3ticValue99';
  assert.deepEqual(redact(`Authorization: apikey ${value}`), { text: '[REDACTED]', count: 1 });
  assert.deepEqual(redact(`curl -H "Authorization: Api-Key ${value}"`), { text: 'curl -H "[REDACTED]"', count: 1 });
  assert.deepEqual(redact(`Authorization: apikey ${value}\nsonra`), { text: '[REDACTED]\nsonra', count: 1 });
  const prose = 'Authorization: API-Key credentials are required.';
  assert.deepEqual(redact(prose), { text: prose, count: 0 });
  const url = 'https://acct.blob.core.windows.net/c/b?sv=2022-11-02&';
  const signature = 'Zm9vYmFyU3ludGgz' + 'dGljS2V5OTl4eXpBQkNERUY%3D';
  for (const suffix of ['', '&se=2026', '#section', ')', '"']) {
    assert.deepEqual(redact(`${url}sig=${signature}${suffix}`), { text: `${url}[REDACTED]${suffix}`, count: 1 });
  }
  for (const text of ['https://example.com/p?sig=short&x=1', 'design=Synth3ticValue99abcdefg']) {
    assert.deepEqual(redact(text), { text, count: 0 });
  }
});

test('leaves ordinary notes and identifiers alone', () => {
  for (const text of [
    'Bugün Şifre ekranını düzelttik; Müşteri Arşiv klasörü yerinde kaldı.',
    'commit 1f0e9d3c2b4a5968778695a4b3c2d1e0f9a8b7c6 fixed the updater',
    'id 123e4567-e89b-12d3-a456-426614174000',
    '[Kurulum rehberi](https://github.com/example/repo/blob/main/docs/INSTALL.md#windows-kurulumu)',
    'task_live_rotation_helper_function and desk_test_fixture_loader_value',
    'xoxb- tokens are Slack bot tokens; AIza keys belong to Google; SG. keys to SendGrid.',
    'sha256 özeti: ' + 'ab12'.repeat(16),
    'Twilio SK ile başlar, Telegram 12:30 toplantısı.',
  ]) {
    assert.deepEqual(redact(text), { text, count: 0 }, text);
  }
});

test('a long pasted text is scanned in linear time', () => {
  for (const text of [
    'ya29.' + 'a-ya29.'.repeat(14000),
    'nvapi-'.repeat(16000),
    'pscale_pw_' + '.'.repeat(100000),
    'abc1Q~'.repeat(16000),
    '12345:A'.repeat(14000),
    '&sig='.repeat(20000),
    'a'.repeat(14) + '.atlasv1'.repeat(12000),
    'gsk_' + 'a'.repeat(52) + '-gsk_'.repeat(15000),
  ]) {
    const started = Date.now();
    redact(text);
    assert.ok(Date.now() - started < 2000, text.slice(0, 12));
  }
});
