import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { shell } from 'electron';
import { sampleNotes } from '../electron/services/sampleNotes';
import { inSample, makeSample, rememberOwn } from '../electron/services/sampleVault';
import { readSettings, updateSettings } from '../electron/services/settings';
import { startTelegram } from '../electron/services/telegram';
import { vaultStatus } from '../electron/services/vault';

/** The vault to show Cortex with (electron/services/sampleVault.ts): invented, dated from today, and apart from the person's own. */

const today = new Date(2026, 11, 30); // the year turns inside it

for (const language of ['tr', 'en'] as const) {
  test(`every link in the sample leads to a note of it, and the days are counted from today (${language})`, () => {
    const notes = sampleNotes(language, today);
    const names = new Set(Object.keys(notes).map((one) => path.posix.basename(one, '.md')));
    assert.equal(names.size, Object.keys(notes).length, 'no two of one name: a link is to one of them');
    for (const [file, text] of Object.entries(notes)) {
      assert.match(file, /\.md$/);
      for (const [, to] of text.matchAll(/\[\[([^\]|#]+)/g)) assert.ok(names.has(to), `${file} → ${to}`);
      assert.doesNotMatch(text, /undefined|NaN|\$\{/);
    }
    const due = Object.entries(notes).filter(([file]) => file.startsWith('tasks/')).map(([, text]) => /^due: (.+)$/m.exec(text)?.[1]);
    assert.deepEqual([...due].sort(), ['2026-12-26', '2026-12-30', '2026-12-31', '2027-01-02', '2027-01-05'], 'one late, one today, the rest coming');
    assert.equal(Object.keys(sampleNotes('tr', today)).length, Object.keys(sampleNotes('en', today)).length);
  });
}

test('the sample is made in a folder of its own, anew each time, and never over something else', async () => {
  const documents = fs.mkdtempSync(path.join(os.tmpdir(), 'belgeler-'));
  updateSettings((settings) => {
    settings.language = 'tr';
  });
  fs.mkdirSync(path.join(documents, 'Cortex Örnek'));
  fs.writeFileSync(path.join(documents, 'Cortex Örnek', 'benim.md'), 'kişinin kendi notu');
  const dir = await makeSample(documents);
  assert.equal(path.basename(dir), 'Cortex Örnek 2', 'a folder of that name with something of the person’s is left alone');
  assert.ok(fs.existsSync(path.join(dir, 'tasks', 'mavi-ofis-odeme.md')));
  fs.writeFileSync(path.join(dir, 'gösterimde yazılan.md'), 'x');
  const trashed: string[] = [];
  const kept = shell.trashItem;
  shell.trashItem = async (file: string) => {
    trashed.push(file);
    fs.rmSync(file, { recursive: true });
  };
  try {
    assert.equal(await makeSample(documents), dir);
  } finally {
    shell.trashItem = kept;
  }
  assert.deepEqual(trashed, [dir], 'what was there goes to the system’s bin');
  assert.ok(!fs.existsSync(path.join(dir, 'gösterimde yazılan.md')));
  assert.equal(fs.readFileSync(path.join(documents, 'Cortex Örnek', 'benim.md'), 'utf8'), 'kişinin kendi notu');
});

test('while it is open the person’s own vault is remembered, and Telegram’s notes wait for it', async () => {
  const own = fs.mkdtempSync(path.join(os.tmpdir(), 'kendi-'));
  updateSettings((settings) => {
    settings.vault = fs.mkdtempSync(path.join(os.tmpdir(), 'ornek-'));
  });
  rememberOwn(own);
  assert.ok(inSample());
  assert.equal((await vaultStatus()).sample, true);
  assert.equal(startTelegram(), false);
  rememberOwn(null);
  assert.equal(readSettings().sampleFrom, null);
  assert.equal((await vaultStatus()).sample, undefined);
});
