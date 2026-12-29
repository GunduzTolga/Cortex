import { Capacitor, type PluginListenerHandle, registerPlugin } from '@capacitor/core';
import { getJson } from './github';

/**
 * The app's own updates. Every Cortex release carries the phone's APK (release.yml, `telefon`), signed with the owner's
 * key; this asks GitHub for the newest one, and the Android side (GuncellemePlugin.java) downloads it, holds its bytes
 * against the digest GitHub gives, checks that it is this app under the same key, and opens Android's installer.
 */

const RELEASES = '/repos/GunduzTolga/Cortex/releases?per_page=15';
const APK = /^Cortex-Telefon-(\d{1,3}\.\d{1,2}\.\d{1,2})\.apk$/;

interface RawRelease {
  draft: boolean;
  prerelease: boolean;
  html_url: string;
  assets?: Array<{ name: string; size: number; digest?: string | null; browser_download_url: string }>;
}

export interface Update {
  version: string;
  url: string;
  sha256: string;
  size: number;
  /** The release's page, for what changed. */
  page: string;
}

export interface Installed {
  version: string;
  /** Signed with a key made for one build (CI's debug APK): nothing installs over it. */
  trial: boolean;
  /** Android lets Cortex open its installer. */
  allowed: boolean;
}

interface Native {
  state(): Promise<Installed>;
  allow(): Promise<void>;
  download(options: { url: string; sha256: string }): Promise<void>;
  /** Another app of the person's, from a release of their repository; the version its APK says. */
  downloadProject(options: { repo: string; asset: string; sha256: string; token: string }): Promise<{ version?: string }>;
  install(): Promise<void>;
  addListener(event: 'progress', told: (at: { percent: number }) => void): Promise<PluginListenerHandle>;
}

export const native = registerPlugin<Native>('Guncelleme');
/** Only on the phone: in a browser there is nothing to install. */
export const canUpdate = Capacitor.isNativePlatform();

const parts = (version: string) => version.split('.').map((one) => Number.parseInt(one, 10) || 0);

export function newer(version: string, than: string): boolean {
  const [a, b] = [parts(version), parts(than)];
  for (let at = 0; at < 3; at += 1) if ((a[at] ?? 0) !== (b[at] ?? 0)) return (a[at] ?? 0) > (b[at] ?? 0);
  return false;
}

/** The newest APK of the published releases that is newer than `current`; one without a digest is passed over, since
 * what was downloaded could not be held against anything. */
export function newestOf(releases: RawRelease[], current: string): Update | null {
  let best: Update | null = null;
  for (const release of releases) {
    if (release.draft || release.prerelease) continue;
    for (const asset of release.assets ?? []) {
      const version = APK.exec(asset.name)?.[1];
      const sha256 = /^sha256:([0-9a-f]{64})$/.exec(asset.digest ?? '')?.[1];
      if (!version || !sha256 || !newer(version, best?.version ?? current)) continue;
      best = { version, sha256, size: asset.size, url: asset.browser_download_url, page: release.html_url };
    }
  }
  return best;
}

export const findUpdate = async (current: string): Promise<Update | null> => newestOf(await getJson<RawRelease[]>(RELEASES), current);
