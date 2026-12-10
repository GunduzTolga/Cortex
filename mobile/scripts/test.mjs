import { build } from 'esbuild';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import { glob } from 'node:fs/promises';
import path from 'node:path';

/**
 * The tests run on the real source, as the desktop's do: each test is bundled with esbuild and node:test runs the
 * bundles. Only the pure modules are tested here (no Capacitor plugin is loaded under Node).
 */
const outdir = path.resolve('.tmp-tests');
fs.rmSync(outdir, { recursive: true, force: true });

const entryPoints = [];
for await (const file of glob('tests/*.test.ts')) entryPoints.push(file);
if (!entryPoints.length) {
  console.error('No tests found.');
  process.exit(1);
}

await build({
  entryPoints,
  outdir,
  bundle: true,
  platform: 'node',
  target: 'node22',
  format: 'esm',
  outExtension: { '.js': '.mjs' },
  logLevel: 'warning',
});

const compiled = fs.readdirSync(outdir).filter((f) => f.endsWith('.test.mjs')).map((f) => path.join(outdir, f));
const child = spawn(process.execPath, ['--test', ...compiled], { stdio: 'inherit', env: { ...process.env, TZ: 'Europe/Istanbul' } });
child.on('exit', (code) => process.exit(code ?? 1));
