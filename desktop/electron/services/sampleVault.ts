import fs from 'node:fs/promises';
import path from 'node:path';
import { shell } from 'electron';
import { sampleNotes } from './sampleNotes';
import { readSettings, updateSettings } from './settings';

/**
 * A vault to show Cortex with (Settings › Genel): a small company's invented notes in a folder of its own in the
 * person's Documents, so that nothing of theirs is on the screen. Opened, the vault they had is remembered, and one
 * press goes back to it. Each opening begins afresh, with dates counted from today; what was there from the last time
 * goes to the system's bin.
 *
 * While it is open nothing is sent into it that is the person's own: Telegram's notes wait (services/telegram.ts).
 */

const MARK = '.cortex-ornek';

const nameOf = (language: 'tr' | 'en') => (language === 'en' ? 'Cortex Sample' : 'Cortex Örnek');

/** Whether the vault open now is the sample one. */
export const inSample = (): boolean => readSettings().sampleFrom !== null;

/** The sample's folder, empty and marked as its own: one of that name holding something else is left alone. */
async function folderFor(documents: string, name: string): Promise<string> {
  for (let n = 1; n < 50; n += 1) {
    const dir = path.join(documents, n === 1 ? name : `${name} ${n}`);
    const entries = await fs.readdir(dir).catch((err: NodeJS.ErrnoException) => (err.code === 'ENOENT' ? null : ['?']));
    if (entries?.includes(MARK)) await shell.trashItem(dir);
    else if (entries?.length) continue;
    await fs.mkdir(dir, { recursive: true });
    await fs.writeFile(path.join(dir, MARK), '');
    return dir;
  }
  throw new Error('No folder could be made for the vault in Documents. Choose one.');
}

/** The sample made anew; its folder. The vault open until now is what `leaveSample` goes back to. */
export async function makeSample(documents: string): Promise<string> {
  const language = readSettings().language === 'en' ? 'en' : 'tr';
  const dir = await folderFor(documents, nameOf(language));
  for (const [name, text] of Object.entries(sampleNotes(language))) {
    const file = path.join(dir, ...name.split('/'));
    await fs.mkdir(path.dirname(file), { recursive: true });
    await fs.writeFile(file, text, 'utf8');
  }
  return dir;
}

/** Called before the sample is taken as the vault, and with null once another one is. */
export function rememberOwn(vault: string | null): void {
  updateSettings((settings) => {
    settings.sampleFrom = vault;
  });
}
