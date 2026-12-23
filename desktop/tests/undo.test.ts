import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { lineDiff } from '../core/lineDiff';
import { listVaultTrash, trashVaultEntry } from '../electron/services/vaultNotes';
import { updateSettings } from '../electron/services/settings';
import { changeOf, othersWrite, personWrote, shown, turnBegins, turnEnds, undoBin, undoTurn, warmUndo } from '../electron/services/undo';

/**
 * What an answer changed in the vault, and the way back (electron/services/undo.ts): on a real folder, written to as
 * an AI tool writes - straight to the files, with nothing told to the app.
 */

undoBin(trashVaultEntry);

function vaultOf(files: Record<string, string>): string {
  const vault = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'kasa-geri-')));
  for (const [name, text] of Object.entries(files)) write(vault, name, text);
  updateSettings((settings) => {
    settings.vault = vault;
  });
  return vault;
}
/** Written with a time of its own: two writes within one tick of the disk's clock are told apart by their size or time. */
let tick = Date.now() - 1_000_000;
function write(vault: string, name: string, text: string): void {
  const file = path.join(vault, name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  tick += 1000;
  fs.utimesSync(file, tick / 1000, tick / 1000);
}
const read = (vault: string, name: string) => fs.readFileSync(path.join(vault, name), 'utf8');
const there = (vault: string, name: string) => fs.existsSync(path.join(vault, name));

/** A turn of the chat in which `work` is done to the vault. */
async function turn(vault: string, id: string, work: () => void | Promise<void>, steps: string[] = []) {
  const look = await turnBegins(vault);
  await work();
  return turnEnds(look, 'sohbet', id, steps);
}

test('a note changed, one added, one deleted and one moved are told apart, taken back, and put in place again', async () => {
  const vault = vaultOf({ 'Plan.md': '# Plan\r\n\r\nİğne, ışık, ₺120\r\n', 'Eski.md': 'eski', 'Notlar/Fikir.md': 'fikir', 'Dokunulmaz.md': 'aynı' });
  const files = await turn(vault, 't1', () => {
    write(vault, 'Plan.md', '# Yeni plan\n');
    write(vault, 'Yeni/Not.md', 'yeni');
    fs.rmSync(path.join(vault, 'Eski.md'));
    fs.mkdirSync(path.join(vault, 'Arşiv'));
    fs.renameSync(path.join(vault, 'Notlar/Fikir.md'), path.join(vault, 'Arşiv/Fikir.md'));
  });
  assert.deepEqual(files, [
    { path: 'Arşiv/Fikir.md', how: 'moved', from: 'Notlar/Fikir.md' },
    { path: 'Eski.md', how: 'removed' },
    { path: 'Plan.md', how: 'changed' },
    { path: 'Yeni/Not.md', how: 'added' },
  ]);
  assert.deepEqual(await undoTurn(vault, 't1'), { done: 5, kept: [] });
  assert.equal(read(vault, 'Plan.md'), '# Plan\r\n\r\nİğne, ışık, ₺120\r\n', 'byte for byte, its Windows line ends too');
  assert.equal(read(vault, 'Eski.md'), 'eski');
  assert.equal(read(vault, 'Notlar/Fikir.md'), 'fikir');
  assert.ok(!there(vault, 'Yeni/Not.md') && !there(vault, 'Arşiv/Fikir.md'));
  assert.ok((await listVaultTrash()).some((one) => one.from === 'Yeni/Not.md'), 'a note the answer added goes to the bin, not away');
  assert.deepEqual(await undoTurn(vault, 't1', true), { done: 5, kept: [] });
  assert.equal(read(vault, 'Plan.md'), '# Yeni plan\n');
  assert.equal(read(vault, 'Yeni/Not.md'), 'yeni');
  assert.ok(!there(vault, 'Eski.md') && !there(vault, 'Notlar/Fikir.md') && there(vault, 'Arşiv/Fikir.md'));
  assert.equal(read(vault, 'Dokunulmaz.md'), 'aynı');
});

test('a note written again since is not touched, and is named', async () => {
  const vault = vaultOf({ 'A.md': 'bir', 'B.md': 'bir' });
  await turn(vault, 't2', () => {
    write(vault, 'A.md', 'iki');
    write(vault, 'B.md', 'iki');
  });
  write(vault, 'A.md', 'üç: kişinin kendi yazdığı');
  assert.deepEqual(await undoTurn(vault, 't2'), { done: 1, kept: ['A.md'] });
  assert.equal(read(vault, 'A.md'), 'üç: kişinin kendi yazdığı');
  assert.equal(read(vault, 'B.md'), 'bir');
});

test('what is not the answer’s is not told as its: the person’s own save, the engine’s records, hidden files, a turn that changed nothing', async () => {
  const vault = vaultOf({ 'Benim.md': 'bir', 'Pynin.md': 'bir', '.obsidian/workspace.json': '{}' });
  const files = await turn(vault, 't3', () => {
    personWrote('Benim.md');
    write(vault, 'Benim.md', 'kişi yazdı');
    write(vault, 'Pynin.md', 'Pyn yazdı');
    write(vault, 'receipts/abc.md', 'makbuz');
    write(vault, 'daily/2026-12-23.md', 'gün');
    write(vault, '🔮 850-Companion/Last-Session.md', 'kart');
    write(vault, '.gizli/x.md', 'x');
    write(vault, 'resim.png', 'x');
  });
  assert.deepEqual(files, [{ path: 'Pynin.md', how: 'changed' }]);
  assert.equal(await turn(vault, 't4', () => undefined), null);
});

test('two notes that hold the same are kept once, where Windows will not have one file put over another', async (t) => {
  // 23 December, the Windows run: both were kept at once under the one name what they hold gives; the second was refused
  // (EPERM), the whole look with it, and the answer's changes were not shown. Two empty notes are enough for that.
  const rename = fsp.rename.bind(fsp);
  t.mock.method(fsp, 'rename', async (from: string, to: string) => {
    if (fs.existsSync(to)) throw Object.assign(new Error('EPERM: operation not permitted, rename'), { code: 'EPERM' });
    await rename(from, to);
  });
  const vault = vaultOf(Object.fromEntries(Array.from({ length: 12 }, (_one, n) => [`Not ${n}.md`, `aynı ${tick}`])));
  assert.deepEqual(await turn(vault, 't-ayni', () => write(vault, 'Not 3.md', 'başka')), [{ path: 'Not 3.md', how: 'changed' }]);
  assert.deepEqual(await undoTurn(vault, 't-ayni'), { done: 1, kept: [] });
  assert.equal(read(vault, 'Not 3.md'), read(vault, 'Not 4.md'));
});

test('while something else writes, or another answer goes on, only what the steps name is the answer’s', async () => {
  const vault = vaultOf({ 'A.md': 'bir', 'B.md': 'bir' });
  const both = () => {
    write(vault, 'A.md', `iki ${tick}`);
    write(vault, 'B.md', `iki ${tick}`);
  };
  const synced = await turn(vault, 't5', () => {
    othersWrite();
    both();
  }, ['A.md']);
  assert.deepEqual(synced, [{ path: 'A.md', how: 'changed' }]);
  const first = await turnBegins(vault);
  const second = await turnBegins(vault);
  both();
  assert.deepEqual(await turnEnds(first, 'bir', 't6', ['A.md']), [{ path: 'A.md', how: 'changed' }]);
  assert.deepEqual(await turnEnds(second, 'iki', 't7', ['B.md']), [{ path: 'B.md', how: 'changed' }]);
});

test('what an answer changed is kept past a restart; a path out of the vault or through a link is never written', { skip: process.platform === 'win32' }, async () => {
  const vault = vaultOf({ 'Klasör/A.md': 'bir' });
  await turn(vault, 't8', () => write(vault, 'Klasör/A.md', 'iki'));
  assert.deepEqual(await changeOf(vault, 't8', 'Klasör/A.md'), { before: 'bir', after: 'iki' });
  assert.equal(await changeOf(vault, 't8', '../dışarı.md'), null);
  assert.deepEqual(await undoTurn(vault, 'yok'), { done: 0, kept: [] });
  // The folder put aside and a link of its name made to another place, holding the same words.
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'disari-'));
  fs.writeFileSync(path.join(outside, 'A.md'), 'iki');
  fs.rmSync(path.join(vault, 'Klasör'), { recursive: true });
  fs.symlinkSync(outside, path.join(vault, 'Klasör'));
  assert.deepEqual(await undoTurn(vault, 't8'), { done: 0, kept: ['Klasör/A.md'] });
  assert.equal(fs.readFileSync(path.join(outside, 'A.md'), 'utf8'), 'iki');
  // What is kept is the person's alone.
  const home = path.join(os.tmpdir(), 'cortex-desktop-test', 'undo.test', 'onceki');
  for (const entry of fs.readdirSync(home, { recursive: true, withFileTypes: true })) {
    if (entry.isFile()) assert.equal(fs.statSync(path.join(entry.parentPath, entry.name)).mode & 0o077, 0, entry.name);
  }
  warmUndo(null);
});

test('a file moved is one line, its two halves matched by what they hold', () => {
  assert.deepEqual(shown([
    { path: 'a.md', before: 'x', after: null },
    { path: 'b.md', before: null, after: 'x' },
    { path: 'c.md', before: null, after: 'x' },
  ]), [{ path: 'b.md', how: 'moved', from: 'a.md' }, { path: 'c.md', how: 'added' }]);
});

test('the lines out and in, with what stands beside them', () => {
  const show = (before: string, after: string) => lineDiff(before, after).map((one) => ({ same: ' ', out: '-', in: '+', gap: '…' })[one.kind] + one.text);
  assert.deepEqual(show('a\nb\nc\nd\ne\nf\ng\n', 'a\nb\nc\nX\ne\nf\ng\n'), ['…', ' b', ' c', '-d', '+X', ' e', ' f', '…']);
  assert.deepEqual(show('', 'yeni\nnot'), ['+yeni', '+not']);
  assert.deepEqual(show('eski\r\nnot\r\n', ''), ['-eski', '-not']);
  assert.deepEqual(show('aynı\r\n', 'aynı\n'), [], 'only the line ends differ: nothing to read');
  const long = Array.from({ length: 3000 }, (_, at) => `satır ${at}`).join('\n');
  assert.equal(lineDiff(long, long.replaceAll('satır', 'line')).length, 6000, 'a whole note rewritten is shown so, and in no time');
});
