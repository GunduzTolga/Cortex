import { _electron as electron } from 'playwright';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Whether Cortex can live in a Microsoft Store package (MSIX): a trial on a throwaway Windows, never a release.
 *
 *   node store/deneme.mjs <folder of the installed Cortex> <kapali|acik>
 *
 * A Store app's writes to AppData and the registry are its own unless its manifest says otherwise. Cortex's engine keeps
 * its memory under %LOCALAPPDATA%\beyin-v3, and Claude Code, which runs outside the package, reads it through the
 * vault's hooks. So the app is packed, installed and opened here, sets up a vault, and then the same things are looked
 * for from outside. `kapali` is the ordinary package, `acik` one that asks for its writes not to be virtualised
 * (`unvirtualizedResources`, which the Store has to allow).
 *
 * It only measures: every line is written down, and the run is not failed by what it finds.
 */
const [, , installedAt, kind] = process.argv;
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, 'sonuc', kind);
fs.rmSync(out, { recursive: true, force: true });
fs.mkdirSync(out, { recursive: true });
const LOCAL = process.env.LOCALAPPDATA;
const ROAMING = process.env.APPDATA;
const found = {};
const log = (text) => {
  console.log(text);
  fs.appendFileSync(path.join(out, 'gunluk.txt'), text + '\n');
};
const tell = (name, value) => {
  found[name] = value;
  log(`  ${name}: ${typeof value === 'string' ? value : JSON.stringify(value)}`);
};
// Without the module path PowerShell 7 (the runner's shell) left behind: Windows PowerShell finds no certificate drive with it.
const psEnv = Object.fromEntries(Object.entries(process.env).filter(([key]) => key.toUpperCase() !== 'PSMODULEPATH'));
const ps = (script, timeout = 300_000) => {
  const done = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', `$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; ${script}`], { encoding: 'utf8', timeout, env: psEnv });
  if (done.status !== 0) throw new Error(`PowerShell: ${(done.stderr || done.stdout || String(done.error)).slice(0, 1500)}`);
  return done.stdout.trim();
};
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const listed = (dir) => {
  try {
    return fs.readdirSync(dir).slice(0, 40);
  } catch (err) {
    return `yok (${err.code})`;
  }
};
/** A question of the page or the main process, never fatal. */
const attempt = async (name, work, ms = 240_000) => {
  try {
    const value = await Promise.race([work(), sleep(ms).then(() => { throw new Error(`${ms / 1000} sn içinde cevap yok`); })]);
    tell(name, value ?? null);
    return value;
  } catch (err) {
    tell(name, `HATA ${String(err?.message ?? err).slice(0, 700)}`);
    return null;
  }
};

// ------------------------------------------------------------------ the package
const work = path.join(path.parse(here).root, `magaza-${kind}`); // outside AppData and Temp, so nothing here is redirected
fs.rmSync(work, { recursive: true, force: true });
const layout = path.join(work, 'paket');
fs.cpSync(installedAt, layout, { recursive: true });
for (const name of fs.readdirSync(layout)) if (/^Uninstall/i.test(name)) fs.rmSync(path.join(layout, name));
const version = JSON.parse(fs.readFileSync(path.join(here, '..', 'package.json'), 'utf8')).version;
const open = kind === 'acik';
fs.writeFileSync(
  path.join(layout, 'AppxManifest.xml'),
  fs
    .readFileSync(path.join(here, 'AppxManifest.xml'), 'utf8')
    .replace('Version="{SURUM}"', `Version="${version}.0"`)
    .replace('    {SANALLASTIRMA}\n', open ? '    <desktop6:FileSystemWriteVirtualization>disabled</desktop6:FileSystemWriteVirtualization>\n    <desktop6:RegistryWriteVirtualization>disabled</desktop6:RegistryWriteVirtualization>\n' : '')
    .replace('    {YETKI}\n', open ? '    <rescap:Capability Name="unvirtualizedResources" />\n' : ''),
);
log(`\n== ${kind}: Cortex ${version}`);
ps(`Add-Type -AssemblyName System.Drawing; New-Item -ItemType Directory -Force '${layout}\\Assets' | Out-Null
$from = [System.Drawing.Image]::FromFile('${layout}\\resources\\pyn-muhur-200.png')
foreach ($size in 44,50,150) { $to = New-Object System.Drawing.Bitmap $size,$size; $g = [System.Drawing.Graphics]::FromImage($to); $g.DrawImage($from,0,0,$size,$size); $g.Dispose(); $to.Save('${layout}\\Assets\\Logo' + $size + '.png'); $to.Dispose() }`);
const kit = ps(`(Get-ChildItem 'C:\\Program Files (x86)\\Windows Kits\\10\\bin\\10.*\\x64\\makeappx.exe' | Sort-Object FullName | Select-Object -Last 1).DirectoryName`);
const msix = path.join(work, 'cortex-deneme.msix');
ps(`$said = & '${kit}\\makeappx.exe' pack /o /d '${layout}' /p '${msix}' 2>&1 | Out-String; if ($LASTEXITCODE) { throw $said.Substring([Math]::Max(0, $said.Length - 1200)) }`);
// Signed with a certificate this machine alone is told to trust, made for this run.
ps(`$c = New-SelfSignedCertificate -Type Custom -Subject 'CN=CortexDeneme' -KeyUsage DigitalSignature -CertStoreLocation 'Cert:\\CurrentUser\\My' -TextExtension @('2.5.29.37={text}1.3.6.1.5.5.7.3.3','2.5.29.19={text}')
Export-Certificate -Cert $c -FilePath '${work}\\deneme.cer' | Out-Null; Import-Certificate -FilePath '${work}\\deneme.cer' -CertStoreLocation 'Cert:\\LocalMachine\\TrustedPeople' | Out-Null
$said = & '${kit}\\signtool.exe' sign /fd SHA256 /sha1 $c.Thumbprint '${msix}' 2>&1 | Out-String; if ($LASTEXITCODE) { throw $said }`);
tell('paket MB', Math.round(fs.statSync(msix).size / 1e6));
ps(`Get-AppxPackage Cortex.Deneme | Remove-AppxPackage; Add-AppxPackage -Path '${msix}'`);
const family = ps(`(Get-AppxPackage Cortex.Deneme).PackageFamilyName`);
tell('kuruldu', family);
const inside = path.join(LOCAL, 'Packages', family, 'LocalCache');

// ------------------------------------------------------------------ opened, a first day
const userData = path.join(work, 'veri');
const documents = path.join(work, 'belgeler');
fs.mkdirSync(documents, { recursive: true });
const env = Object.fromEntries(Object.entries(process.env).filter(([key, value]) => value !== undefined && !['ELECTRON_RUN_AS_NODE', 'NODE_OPTIONS'].includes(key.toUpperCase())));
env.CORTEX_NO_UPDATE = '1';
let app = null;
try {
  const before = { hafiza: listed(path.join(LOCAL, 'beyin-v3')) };
  tell('önce, dışarıda', before);
  app = await electron.launch({ executablePath: path.join(LOCAL, 'Microsoft', 'WindowsApps', 'cortex-deneme.exe'), cwd: documents, args: [`--user-data-dir=${userData}`], env, timeout: 120_000 });
  const page = await app.firstWindow({ timeout: 120_000 });
  await page.waitForLoadState('domcontentloaded');
  await attempt('ana süreç', () => app.evaluate(({ app: own, safeStorage }) => ({ exe: own.getPath('exe'), store: process.windowsStore === true, packaged: own.isPackaged, sifreleme: safeStorage.isEncryptionAvailable(), appData: own.getPath('appData') })));
  await page.locator('[data-onboarding-step="name"]').waitFor({ timeout: 60_000 });
  await app.evaluate(({ app: own }, dir) => own.setPath('documents', dir), documents);
  await page.locator('[data-onboarding-name]').fill('Deneme');
  await page.locator('[data-onboarding-next]').click();
  await page.locator('[data-onboarding-step="vault"] [data-onboarding-ready]').waitFor({ timeout: 60_000 });
  const vault = path.join(documents, 'Cortex');
  tell('kasa açıldı', fs.existsSync(vault));
  await page.screenshot({ path: path.join(out, 'kasa.png') }).catch(() => undefined);
  await attempt('motor kurulumu', async () => (await page.evaluate(() => window.cortex.setup.installEngine())).engine, 420_000);

  // Written by the app's own process, looked for from outside.
  const marks = { yerel: path.join(LOCAL, 'cortex-deneme-izi.txt'), araclar: path.join(LOCAL, 'Cortex', 'tools', 'deneme', 'iz.txt'), baslangic: path.join(ROAMING, 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Startup', 'cortex-deneme.txt'), ev: path.join(process.env.USERPROFILE, '.cortex-deneme-izi') };
  await attempt('uygulama yazdı', () =>
    app.evaluate((_electron, files) => {
      const f = process.getBuiltinModule('node:fs');
      const p = process.getBuiltinModule('node:path');
      const done = {};
      for (const [name, file] of Object.entries(files)) {
        try {
          f.mkdirSync(p.dirname(file), { recursive: true });
          f.writeFileSync(file, 'iz');
          done[name] = 'yazdı';
        } catch (err) {
          done[name] = String(err.message).slice(0, 160);
        }
      }
      return done;
    }, marks),
  );
  tell('dışarıdan görünen izler', Object.fromEntries(Object.entries(marks).map(([name, file]) => [name, fs.existsSync(file)])));
  await attempt('kayıt defteri (uygulama yazıyor)', () =>
    app.evaluate(() => {
      const { spawnSync } = process.getBuiltinModule('node:child_process');
      const done = spawnSync('reg.exe', ['add', 'HKCU\\Software\\CortexDeneme', '/v', 'iz', '/d', '1', '/f'], { encoding: 'utf8' });
      return `${done.status} ${done.stdout || done.stderr}`.trim();
    }),
  );
  const reg = (key, value) => spawnSync('reg.exe', ['query', key, '/v', value], { encoding: 'utf8' }).status === 0;
  tell('kayıt defteri dışarıdan görünüyor', reg('HKCU\\Software\\CortexDeneme', 'iz'));
  await attempt('Windows’la başlama (uygulamanın gördüğü)', () => app.evaluate(({ app: own }) => own.getLoginItemSettings()));
  tell('Windows’la başlama kaydı dışarıda', spawnSync('reg.exe', ['query', 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run'], { encoding: 'utf8' }).stdout.trim().slice(0, 500));

  // ---------------------------------------------------------------- from outside, as Claude Code
  const python = process.env.BEYIN_PYTHON;
  const outside = (args, input) => {
    const done = spawnSync(python, args, { cwd: vault, encoding: 'utf8', input, timeout: 180_000, env: { ...env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' } });
    return `${done.status} ${(done.stdout || '').trim().slice(0, 1500)} ${(done.stderr || '').trim().slice(-600)}`.trim();
  };
  const runtime = path.join(vault, '.beyin-runtime.json');
  tell('kasanın işaret ettiği hafıza', fs.existsSync(runtime) ? fs.readFileSync(runtime, 'utf8').slice(0, 500) : 'yok');
  tell('dışarıda LOCALAPPDATA/beyin-v3', listed(path.join(LOCAL, 'beyin-v3')));
  tell('kutunun içinde beyin-v3', listed(path.join(inside, 'Local', 'beyin-v3')));
  fs.writeFileSync(path.join(vault, 'Kuvars.md'), '# Kuvars planı\n\nKuvars taşınması Salı günü yapılacak, KVRS-7731.\n');
  await attempt('uygulamanın motoru eşitledi', () =>
    app.evaluate((_electron, [py, dir]) => {
      const { spawnSync } = process.getBuiltinModule('node:child_process');
      const done = spawnSync(py, ['beyin.py', 'sync', '--json'], { cwd: dir, encoding: 'utf8', env: { ...process.env, PYTHONUTF8: '1' } });
      return `${done.status} ${(done.stdout || done.stderr).slice(0, 500)}`;
    }, [python, vault]),
  );
  tell('dışarıdan arama', outside(['beyin.py', 'context', 'Kuvars taşınması ne zaman', '--json']));
  // The very command Claude Code runs, as the engine wrote it into the vault's settings.
  const claudeSettings = path.join(vault, '.claude', 'settings.local.json');
  const hook = fs.existsSync(claudeSettings) ? JSON.parse(fs.readFileSync(claudeSettings, 'utf8')).hooks?.UserPromptSubmit?.[0]?.hooks?.[0]?.command : null;
  tell('Claude Code’un komutu', hook ?? 'yok');
  if (hook) {
    const input = JSON.stringify({ hook_event_name: 'UserPromptSubmit', session_id: 'deneme', cwd: vault, prompt: 'Kuvars taşınması ne zaman' });
    const done = spawnSync(hook, { shell: true, cwd: vault, encoding: 'utf8', input, timeout: 60_000, env: { ...env, CLAUDE_PROJECT_DIR: vault, PYTHONUTF8: '1' } });
    tell('dışarıdan kanca (Claude Code gibi)', `${done.status} ${(done.stdout || '').slice(0, 1200)} ${(done.stderr || '').slice(-500)}`.trim());
  }
  tell('dışarıdan doctor', outside(['beyin.py', 'doctor', '--json']));
  tell('sonra, dışarıda beyin-v3', listed(path.join(LOCAL, 'beyin-v3')));
  tell('sonra, kutuda beyin-v3', listed(path.join(inside, 'Local', 'beyin-v3')));
  // The app does not install its Python where the machine has one, as this one has: its installer is run from the app's own process instead.
  await attempt('gelen Python’un kurucusu (uygulamanın içinden)', () =>
    app.evaluate((_electron, dir) => {
      const f = process.getBuiltinModule('node:fs');
      const p = process.getBuiltinModule('node:path');
      const { spawnSync } = process.getBuiltinModule('node:child_process');
      const from = p.join(process.resourcesPath, 'python');
      const name = f.readdirSync(from).find((one) => one.endsWith('.exe.paket'));
      const exe = p.join(dir, 'python-kur.exe');
      f.copyFileSync(p.join(from, name), exe);
      const done = spawnSync(exe, ['/quiet', 'InstallAllUsers=0', 'PrependPath=0', 'Include_launcher=0', 'Include_test=0'], { timeout: 300_000 });
      return `${name} → ${done.status} ${done.error ?? ''}`.trim();
    }, documents), 360_000);
  tell('Python dışarıda', listed(path.join(LOCAL, 'Programs', 'Python')));
  tell('Python kutuda', listed(path.join(inside, 'Local', 'Programs', 'Python')));
  const pythonOutside = fs.existsSync(path.join(LOCAL, 'Programs', 'Python')) ? fs.readdirSync(path.join(LOCAL, 'Programs', 'Python')).map((one) => path.join(LOCAL, 'Programs', 'Python', one, 'python.exe')).find((one) => fs.existsSync(one)) : null;
  const pythonInside = fs.existsSync(path.join(inside, 'Local', 'Programs', 'Python')) ? fs.readdirSync(path.join(inside, 'Local', 'Programs', 'Python')).map((one) => path.join(inside, 'Local', 'Programs', 'Python', one, 'python.exe')).find((one) => fs.existsSync(one)) : null;
  const which = pythonOutside ?? pythonInside;
  if (which) {
    const done = spawnSync(which, ['-c', 'import sys, sqlite3, ssl; print(sys.version.split()[0], sys.prefix)'], { encoding: 'utf8', timeout: 60_000 });
    tell('o Python dışarıdan çalışıyor mu', `${done.status} ${(done.stdout || done.stderr || '').trim().slice(0, 300)}`);
  }
  await page.screenshot({ path: path.join(out, 'son.png') }).catch(() => undefined);
} catch (err) {
  tell('DURDU', String(err?.stack ?? err).slice(0, 2500));
} finally {
  await Promise.race([app?.close().catch(() => undefined), sleep(30_000)]);
  spawnSync('taskkill.exe', ['/F', '/T', '/IM', 'Cortex.exe']);
}
try {
  ps(`Get-AppxPackage Cortex.Deneme | Remove-AppxPackage`);
  tell('kaldırınca dışarıda beyin-v3', listed(path.join(LOCAL, 'beyin-v3')));
  tell('kaldırınca kutu', listed(inside));
} catch (err) {
  tell('kaldırma', String(err).slice(0, 500));
}
fs.writeFileSync(path.join(out, 'sonuc.json'), JSON.stringify(found, null, 1));
process.exit(0);
