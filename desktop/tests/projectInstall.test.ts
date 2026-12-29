import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { shell } from 'electron';
import { folder, installable, installRelease, programsOf, safeName, versionAmong } from '../electron/services/projectInstall';
import { type ProjectFile, type ProjectWhole, wholeOf } from '../shared/projects';

/**
 * A project's own installer downloaded from its release and opened (electron/services/projectInstall.ts): only the file
 * GitHub says it is, only of the person's own repositories, and the sign-in shown to GitHub alone. The network and the
 * opening are stood in for.
 */

const BYTES = Buffer.from('MZ kurulum '.repeat(5000));
const SHA = createHash('sha256').update(BYTES).digest('hex');
const LINK = 'https://github.com/ayse/Stok/releases/download/v1.4.0/Stok-Setup-1.4.0.exe';

function project(over: { file?: Record<string, unknown>; row?: Record<string, unknown> } = {}): { whole: ProjectWhole; file: ProjectFile } {
  const whole = wholeOf({
    proje: {
      ad: 'Stok', anahtar: 'stok', durum: 'suruyor', repo: 'ayse/Stok',
      ciktilar: [{ tur: 'exe', yer: 'yayin', ad: 'Stok-Setup-1.4.0.exe', surum: '1.4.0', tarih: '2026-12-20', boyut: BYTES.length, link: LINK, ozet: SHA, kimlik: 42, ...over.file }],
      ...over.row,
    },
  });
  assert.ok(whole);
  return { whole, file: whole.files[0] };
}

const opened = (t: { mock: typeof test.mock }, answer = '') => {
  const files: string[] = [];
  t.mock.method(shell, 'openPath', async (file: string) => (files.push(file), answer));
  return files;
};
const serve = (bytes: Buffer, seen: { url: string; headers?: unknown }[] = []) => async (url: string, init?: RequestInit) => {
  seen.push({ url, headers: init?.headers });
  return new Response(new Uint8Array(bytes));
};

test('offered for a release of the person’s own repository, of this system’s kind, with a digest to hold it against', () => {
  const { whole, file } = project();
  assert.equal(installable(whole, file, 'win32'), true);
  assert.equal(installable(whole, file, 'darwin'), false);
  assert.equal(installable(whole, file, 'linux'), false);
  for (const over of [
    { file: { ozet: undefined } },
    { file: { ozet: 'A'.repeat(64) } },
    { file: { kimlik: undefined } },
    { file: { boyut: undefined } },
    { file: { boyut: 9 * 1024 ** 3 } },
    { file: { tur: 'apk' } },
    { file: { yer: 'derleme' } },
    { row: { yabanci: true, durum_kaynak: 'secim' } },
    { row: { repo: 'GunduzTolga/Cortex' } },
    { row: { repo: null } },
  ]) {
    const other = project(over);
    assert.equal(installable(other.whole, other.file, 'win32'), false, JSON.stringify(over));
  }
});

test('downloaded, told as it comes, checked and opened; the one before it is not kept', async (t) => {
  const files = opened(t);
  const { whole, file } = project();
  fs.mkdirSync(folder(), { recursive: true });
  fs.writeFileSync(path.join(folder(), 'eski.exe'), 'eski');
  const told: number[] = [];
  assert.equal(await installRelease(whole, file, { token: null, platform: 'win32', fetch: serve(BYTES), percent: (at) => told.push(at) }), null);
  assert.deepEqual(files, [path.join(folder(), 'Stok-Setup-1.4.0.exe')]);
  assert.deepEqual(fs.readFileSync(files[0]), BYTES);
  assert.deepEqual(fs.readdirSync(folder()), ['Stok-Setup-1.4.0.exe']);
  assert.equal(told.at(-1), 100);
});

test('a file that is not the one GitHub names is neither opened nor kept', async (t) => {
  const files = opened(t);
  const { whole, file } = project();
  const other = Buffer.from(BYTES);
  other[3] ^= 1;
  for (const bytes of [other, BYTES.subarray(0, 100), Buffer.concat([BYTES, Buffer.from('x')])]) {
    assert.equal(await installRelease(whole, file, { token: null, platform: 'win32', fetch: serve(bytes) }), 'mismatch');
  }
  assert.equal(await installRelease(whole, file, { token: null, platform: 'win32', fetch: async () => Promise.reject(new Error('ağ yok')) }), 'network');
  assert.deepEqual(files, []);
  assert.deepEqual(fs.readdirSync(folder()), []);
});

test('of a private repository the sign-in goes to GitHub alone, never along to where the file lies', async (t) => {
  const files = opened(t);
  const { whole, file } = project();
  const asked: [string, Record<string, string>][] = [];
  const seen: { url: string; headers?: unknown }[] = [];
  const signed = 'https://release-assets.githubusercontent.com/github-production-release-asset/1?sig=x';
  const where = (to: string | null) => async (url: string, headers: Record<string, string>) => (asked.push([url, headers]), to);
  assert.equal(await installRelease(whole, file, { token: 'ghu_gizli', platform: 'win32', fetch: serve(BYTES, seen), where: where(signed) }), null);
  assert.deepEqual([asked[0][0], asked[0][1].Authorization], ['https://api.github.com/repos/ayse/Stok/releases/assets/42', 'Bearer ghu_gizli']);
  assert.deepEqual(seen, [{ url: signed, headers: undefined }]);
  assert.equal(files.length, 1);
  for (const to of [null, 'http://release-assets.githubusercontent.com/x', 'https://kotu.example/x', 'https://githubusercontent.com.kotu.example/x']) {
    assert.equal(await installRelease(whole, file, { token: 'ghu_gizli', platform: 'win32', fetch: serve(BYTES, seen), where: where(to) }), 'network', String(to));
  }
  assert.equal(seen.length, 1);
});

test('a name from GitHub never leaves the folder or names a device', async (t) => {
  assert.equal(safeName('../../baslangic/kotu.exe'), 'baslangic-kotu.exe');
  assert.equal(safeName('C:\\Windows\\x.exe'), 'C-Windows-x.exe');
  assert.equal(safeName('CON.exe'), 'kurulum-CON.exe');
  assert.equal(safeName('...'), 'kurulum-dosyasi');
  assert.equal(safeName('Çay Defteri Setup 1.0.exe'), 'Çay Defteri Setup 1.0.exe');
  const files = opened(t, 'Bu dosyayı açacak uygulama yok');
  const { whole, file } = project({ file: { ad: '..\\..\\Stok.exe' } });
  assert.equal(await installRelease(whole, file, { token: null, platform: 'win32', fetch: serve(BYTES) }), 'open');
  assert.equal(path.dirname(files[0]), folder());
});

test('the version on this computer is read from what Windows lists as installed', () => {
  const said = [
    '',
    'HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{a}',
    '    DisplayName    REG_SZ    Stok 1.3.0',
    '    DisplayVersion    REG_SZ    1.3.0',
    '    EstimatedSize    REG_DWORD    0x3e8',
    '',
    'HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{b}',
    '    DisplayName    REG_SZ    Stok Takip Pro',
    '    DisplayVersion    REG_SZ    9.0',
    '',
    'HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{c}',
    '    DisplayName    REG_SZ    Adsız',
    '',
  ].join('\r\n');
  const programs = programsOf(said);
  assert.deepEqual(programs, [{ name: 'Stok 1.3.0', version: '1.3.0' }, { name: 'Stok Takip Pro', version: '9.0' }]);
  assert.equal(versionAmong(programs, 'Stok', 'Stok-Setup-1.4.0.exe'), '1.3.0');
  assert.equal(versionAmong(programs, 'depo', 'Stok_Takip_Pro_9.1_x64-setup.exe'), '9.0', 'by its installer where the project is called otherwise');
  assert.equal(versionAmong(programs, 'Kasa', 'Kasa-1.0.exe'), null);
});
