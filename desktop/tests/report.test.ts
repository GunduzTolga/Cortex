import { strict as assert } from 'node:assert';
import test from 'node:test';
import { reportLink, reportText, systemOf } from '../src/ui/reportText';

/** A problem told from Settings › Hakkında (src/ui/reportText.ts): what it holds, and what it never does. */

test('a report holds the person’s words and the versions, on lines of their own', () => {
  assert.equal(reportText('  Pencere açılmıyor \n', { app: '1.0.74', engine: '1.0.73', system: 'Windows 10.0', language: 'tr' }), 'Pencere açılmıyor\n\n---\nCortex 1.0.74 · motor 1.0.73 · Windows 10.0 · tr');
  assert.equal(reportText('', { app: '1.0.74', engine: null, system: 'Linux', language: 'en' }), '---\nCortex 1.0.74 · motor yok · Linux · en');
});

test('the system is named, and nothing else the browser part says', () => {
  assert.equal(systemOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) cortex-desktop/1.0.74 Chrome/140 Electron/43 Safari/537.36'), 'Windows 10.0');
  assert.equal(systemOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'), 'macOS 10.15.7');
  assert.equal(systemOf('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'), 'Linux');
  assert.equal(systemOf(''), 'bilinmiyor');
});

test('its page is GitHub’s own, filled in, with words that stay words', () => {
  const link = new URL(reportLink('Başlık & soru?\nikinci satır', 'gövde #1 & <b>\n\n---\nCortex 1'));
  assert.equal(`${link.origin}${link.pathname}`, 'https://github.com/GunduzTolga/Cortex/issues/new');
  assert.equal(link.searchParams.get('title'), 'Başlık & soru?');
  assert.equal(link.searchParams.get('body'), 'gövde #1 & <b>\n\n---\nCortex 1');
  assert.equal(new URL(reportLink('', '---\nCortex 1')).searchParams.get('title'), 'Sorun bildirimi');
  const long = reportLink('a', `${'ğ'.repeat(3_500)}\n\n---\nCortex 1.0.74`);
  assert.ok(long.length <= 7_000);
  assert.ok(new URL(long).searchParams.get('body')?.endsWith('ğ…\n\n---\nCortex 1.0.74'), 'the versions stay');
});
