import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { app, shell } from 'electron';
import type { ProjectFile, ProjectWhole } from '../../shared/projects';
import { netFetch, whereTo } from './netFetch';
import { downloadPinned } from './toolPackages';

/**
 * A project's own program put on this computer from its GitHub release, for the programs that do not update themselves
 * (29 December: "sürekli sürekli exe indir güncelle"): downloaded, held against the digest GitHub gives for it, and its
 * installer opened. The person presses for each one; nothing is installed unasked.
 *
 * Offered only for a release file of a repository that is the person's (not somebody else's) with a digest to hold it
 * against, and of this system's kind. Cortex itself is not among them: it follows its own releases (updater.ts).
 */

const OWN_REPO = 'gunduztolga/cortex';
const KIND: Partial<Record<NodeJS.Platform, ProjectFile['kind']>> = { win32: 'exe', darwin: 'mac' };
const LARGEST = 3 * 1024 ** 3;
const LIMIT = 60 * 60_000;

export type InstallTrouble = 'network' | 'mismatch' | 'place' | 'open';

export const folder = () => path.join(app.getPath('userData'), 'proje-kurulum');

/** Whether this file can be installed from here. */
export function installable(project: ProjectWhole, file: ProjectFile, platform: NodeJS.Platform = process.platform): boolean {
  return Boolean(
    file.where === 'release' && file.kind === KIND[platform] && file.link && file.asset && file.size && file.size <= LARGEST && project.repo && project.repo.toLowerCase() !== OWN_REPO && !project.foreign,
  );
}

/** A name a file can have on any system, its ending kept: it comes from GitHub. */
export function safeName(name: string): string {
  const base = name.replace(/[^\p{L}\p{N}._ -]+/gu, '-').replace(/^[. -]+|[. -]+$/g, '').slice(-120);
  return /^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)/i.test(base) || !base ? `kurulum-${base || 'dosyasi'}` : base;
}

/**
 * The file's address. A public repository's is on the release itself. A private one is asked for with the person's
 * sign-in, and GitHub answers with an address of its own that works for a few minutes; the sign-in is not taken along
 * there (whereTo).
 */
async function addressOf(repo: string, file: ProjectFile, token: string | null, where = whereTo): Promise<string | null> {
  if (!token) return file.link;
  const to = await where(`https://api.github.com/repos/${repo}/releases/assets/${file.asset?.id}`, { Authorization: `Bearer ${token}`, Accept: 'application/octet-stream', 'X-GitHub-Api-Version': '2022-11-28' });
  return to && /^https:\/\/(?:[\w-]+\.)*(?:githubusercontent\.com|github\.com|blob\.core\.windows\.net|amazonaws\.com)\//.test(to) ? to : null;
}

/** Downloaded, checked and opened; what went wrong otherwise. `percent` is told as it comes in. */
export async function installRelease(
  project: ProjectWhole,
  file: ProjectFile,
  options: { token: string | null; percent?: (at: number) => void; fetch?: typeof netFetch; where?: typeof whereTo; platform?: NodeJS.Platform },
): Promise<InstallTrouble | null> {
  if (!installable(project, file, options.platform) || !file.asset || !file.size || !project.repo) return 'open';
  // One download is kept, the one being installed: the installers of a dozen projects would fill the disk.
  try {
    fs.rmSync(folder(), { recursive: true, force: true });
  } catch {
    // An installer still open holds its file (Windows); it goes the next time.
  }
  const address = await addressOf(project.repo, file, options.token, options.where);
  if (!address) return 'network';
  const target = path.join(folder(), safeName(file.name));
  const size = file.size;
  let told = -1;
  const got = await downloadPinned(address, { file: path.basename(target), sha256: file.asset.sha256, size }, target, {
    fetch: options.fetch,
    limit: LIMIT,
    onBytes: (bytes) => {
      const at = Math.min(100, Math.floor((bytes / size) * 100));
      if (at !== told) options.percent?.((told = at));
    },
  });
  if (!got.ok) return got.reason === 'unpublished' ? 'mismatch' : got.reason;
  return (await shell.openPath(got.file)) ? 'open' : null;
}

/* ------------------------------------------------------------------ */
/* Which version is on this computer                                    */
/* ------------------------------------------------------------------ */

const plain = (text: string) => text.normalize('NFKD').replace(/[^\p{L}\p{N}]+/gu, '').toLowerCase().replace(/ı/g, 'i');
const UNINSTALL = ['HKCU\\Software', 'HKLM\\Software', 'HKLM\\Software\\WOW6432Node'].map((root) => `${root}\\Microsoft\\Windows\\CurrentVersion\\Uninstall`);

/** Name and version of each program in `reg query … /s`'s answer. */
export function programsOf(answer: string): { name: string; version: string }[] {
  return answer.split(/\r?\n(?=HKEY_)/).flatMap((entry) => {
    const value = (name: string) => new RegExp(`^\\s+${name}\\s+REG_SZ\\s+(.+?)\\s*$`, 'm').exec(entry)?.[1] ?? '';
    const [name, version] = [value('DisplayName'), value('DisplayVersion')];
    return name && version ? [{ name, version }] : [];
  });
}

/** The project's program among them: named as the project or as its installer, with the version left out of the name. */
export function versionAmong(programs: { name: string; version: string }[], project: string, installer: string): string | null {
  const ours = new Set([plain(project), plain(installer.replace(/\.[a-z]+$/i, '').replace(/[ _.-]*(?:setup|installer|install|kurulum|x64|x86|win(?:32|64|dows)?|v?\d+(?:\.\d+)+)/gi, ''))].filter((one) => one.length > 2));
  return programs.find((one) => ours.has(plain(one.name.replace(one.version, '')))) ?.version ?? null;
}

let asked: { at: number; programs: Promise<{ name: string; version: string }[]> } | null = null;

/** What Windows lists as installed; asked again after a minute, since an installer opened here ends on its own. */
export function installedVersion(project: string, installer: string): Promise<string | null> {
  if (process.platform !== 'win32') return Promise.resolve(null);
  if (!asked || Date.now() - asked.at > 60_000) {
    const one = (root: string) =>
      new Promise<string>((resolve) => {
        execFile('reg.exe', ['query', root, '/s'], { windowsHide: true, timeout: 8000, maxBuffer: 16 * 1024 * 1024 }, (_err, out) => resolve(out ?? ''));
      });
    asked = { at: Date.now(), programs: Promise.all(UNINSTALL.map(one)).then((all) => all.flatMap(programsOf)) };
  }
  return asked.programs.then((programs) => versionAmong(programs, project, installer));
}

export const forgetInstalled = () => {
  asked = null;
};
