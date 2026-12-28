import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import { versionCode } from '../scripts/surum-kodu.mjs';
import { newer, newestOf } from '../src/lib/update';

const DIGEST = 'a'.repeat(64);
const asset = (version: string, extra: Record<string, unknown> = {}) => ({
  name: `Cortex-Telefon-${version}.apk`,
  size: 5_000_000,
  digest: `sha256:${DIGEST}`,
  browser_download_url: `https://github.com/GunduzTolga/Cortex/releases/download/v1.0.90/Cortex-Telefon-${version}.apk`,
  ...extra,
});
const release = (assets: ReturnType<typeof asset>[], extra: Record<string, unknown> = {}) => ({ draft: false, prerelease: false, html_url: 'https://github.com/sayfa', assets, ...extra });

test('the newest APK that is newer than the one installed', () => {
  const releases = [release([]), release([asset('0.6.1')]), release([asset('0.10.0')]), release([asset('0.9.9')])];
  const found = newestOf(releases, '0.6.0');
  assert.deepEqual([found?.version, found?.sha256, found?.size], ['0.10.0', DIGEST, 5_000_000]);
  assert.match(found?.url ?? '', /Cortex-Telefon-0\.10\.0\.apk$/);
  assert.equal(newestOf(releases, '0.10.0'), null, 'the one installed is not offered again');
  assert.equal(newestOf(releases, '1.0.0'), null, 'nor an older one');
  assert.equal(newestOf([], '0.6.0'), null);
});

test('drafts, pre-releases, other files and an APK GitHub gives no digest for are passed over', () => {
  assert.equal(newestOf([release([asset('0.7.0')], { draft: true }), release([asset('0.7.0')], { prerelease: true })], '0.6.0'), null);
  assert.equal(newestOf([release([asset('0.7.0', { digest: null }), asset('0.7.1', { digest: 'md5:1' })])], '0.6.0'), null);
  assert.equal(newestOf([release([asset('0.7.0', { name: 'Cortex-Setup-1.0.90.exe' }), asset('0.7.0', { name: 'Cortex-Telefon-0.7.0.apk.exe' })])], '0.6.0'), null);
});

test('versions are compared as numbers', () => {
  assert.equal(newer('0.10.0', '0.9.9'), true);
  assert.equal(newer('0.6.0', '0.6.0'), false);
  assert.equal(newer('0.5.9', '0.6.0'), false);
});

test("Android's own count grows with the version, past every APK built before it", () => {
  const codes = ['0.6.0', '0.6.1', '0.7.0', '0.10.0', '1.0.0', '1.0.1'].map(versionCode);
  assert.deepEqual(codes, [...codes].sort((a, b) => a - b));
  assert.ok(codes[0] > 10_000, 'the runs mobile.yml counted by until 0.6');
  assert.throws(() => versionCode('0.6'), /1\.2\.3/);
});

test('the Android side takes files only from where the releases are', () => {
  const java = fs.readFileSync('android/app/src/main/java/io/github/gunduztolga/cortex/GuncellemePlugin.java', 'utf8');
  const from = /RELEASES = "([^"]+)"/.exec(java)?.[1] ?? '';
  assert.ok(asset('0.7.0').browser_download_url.startsWith(from) && from.startsWith('https://github.com/'), from);
});
