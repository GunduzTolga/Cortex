import { getSecret, removeSecret, setSecret } from './storage';

/**
 * GitHub, as the desktop's Faz 1 uses it (desktop/electron/services/github.ts): the "Cortex Kasa" GitHub App's device
 * flow, no client secret (the device flow's tokens refresh without one), access only to the repositories the App is
 * installed on, and only their contents. The phone reads the vault's tree and blobs, and opens new files; it never
 * changes or deletes one.
 */

export const GITHUB_APP = { clientId: 'Iv23li1ZAbnrpvdJiZ7u', slug: 'cortex-kasa' };
const WEB = 'https://github.com';
const API = 'https://api.github.com';

export class GithubError extends Error {
  constructor(
    message: string,
    readonly status = 0,
  ) {
    super(message);
  }
}

interface Tokens {
  access: string;
  /** When the access token stops working, ms. */
  expires: number;
  refresh: string | null;
}

const TOKENS = 'github.tokens';

async function readTokens(): Promise<Tokens | null> {
  const raw = await getSecret(TOKENS);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Tokens;
  } catch {
    return null;
  }
}

async function keepTokens(answer: Record<string, unknown>): Promise<void> {
  if (typeof answer.access_token !== 'string') throw new GithubError('GitHub giriş jetonu vermedi.');
  const seconds = typeof answer.expires_in === 'number' ? answer.expires_in : 8 * 3600;
  const tokens: Tokens = {
    access: answer.access_token,
    expires: Date.now() + seconds * 1000 - 60_000,
    refresh: typeof answer.refresh_token === 'string' ? answer.refresh_token : null,
  };
  await setSecret(TOKENS, JSON.stringify(tokens));
}

const OFFLINE = 'GitHub’a ulaşılamadı: internet bağlantını kontrol et.';

async function postForm(path: string, fields: Record<string, string>): Promise<Record<string, unknown>> {
  let response: Response;
  try {
    response = await fetch(WEB + path, {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams(fields).toString(),
    });
  } catch {
    // No network, or the phone holds back a background app's network (data saver, battery saver).
    throw new GithubError(OFFLINE, 0);
  }
  if (!response.ok) throw new GithubError(`GitHub cevap vermedi (${response.status}).`, response.status);
  return (await response.json()) as Record<string, unknown>;
}

export interface DeviceCode {
  userCode: string;
  verifyUrl: string;
  deviceCode: string;
  interval: number;
  expiresAt: number;
}

/** The code the person types at github.com/login/device. */
export async function startSignIn(): Promise<DeviceCode> {
  const answer = await postForm('/login/device/code', { client_id: GITHUB_APP.clientId });
  if (typeof answer.device_code !== 'string' || typeof answer.user_code !== 'string') throw new GithubError('GitHub kod vermedi.');
  return {
    userCode: answer.user_code,
    verifyUrl: 'https://github.com/login/device',
    deviceCode: answer.device_code,
    interval: typeof answer.interval === 'number' ? answer.interval : 5,
    expiresAt: Date.now() + (typeof answer.expires_in === 'number' ? answer.expires_in : 900) * 1000,
  };
}

export type SignInCheck = 'done' | 'pending' | 'slower' | 'offline' | 'expired' | 'denied';

const PENDING = 'github.pending';

/**
 * One ask whether the person has entered the code yet. A failed request is `offline`, never the end of the sign-in:
 * while the person is in the browser the phone may hold back this app's network, and the next ask (or the one made
 * when the app comes back to the front) goes through.
 */
export async function checkSignIn(code: DeviceCode): Promise<SignInCheck> {
  if (Date.now() >= code.expiresAt) {
    await forgetPendingSignIn();
    return 'expired';
  }
  let answer: Record<string, unknown>;
  try {
    answer = await postForm('/login/oauth/access_token', {
      client_id: GITHUB_APP.clientId,
      device_code: code.deviceCode,
      grant_type: 'urn:ietf:params:oauth:grant-type:device_code',
    });
  } catch {
    return 'offline';
  }
  if (typeof answer.access_token === 'string') {
    await keepTokens(answer);
    await forgetPendingSignIn();
    return 'done';
  }
  if (answer.error === 'authorization_pending') return 'pending';
  if (answer.error === 'slow_down') return 'slower';
  await forgetPendingSignIn();
  return answer.error === 'expired_token' ? 'expired' : 'denied';
}

/** The code being entered, kept so a sign-in survives Android closing the app while the person is in the browser. */
export async function rememberPendingSignIn(code: DeviceCode): Promise<void> {
  await setSecret(PENDING, JSON.stringify(code));
}

export async function pendingSignIn(): Promise<DeviceCode | null> {
  const raw = await getSecret(PENDING);
  if (!raw) return null;
  try {
    const code = JSON.parse(raw) as DeviceCode;
    return Date.now() < code.expiresAt ? code : null;
  } catch {
    return null;
  }
}

export async function forgetPendingSignIn(): Promise<void> {
  await removeSecret(PENDING);
}

export async function signOut(): Promise<void> {
  await removeSecret(TOKENS);
}

export const signedIn = async () => (await readTokens()) !== null;

let renewing: Promise<string> | null = null;

/** A token that works now: refreshed without a secret when it has run out, once however many ask for it at the same time. */
async function token(): Promise<string> {
  const tokens = await readTokens();
  if (!tokens) throw new GithubError('GitHub’a giriş yapılmamış.', 401);
  if (Date.now() < tokens.expires) return tokens.access;
  renewing ??= renew().finally(() => {
    renewing = null;
  });
  return renewing;
}

const EXPIRED = 'GitHub girişinin süresi doldu; yeniden giriş yap.';

/** A refresh token works once. What is kept is read again here: whoever asked just before may have renewed it already. */
async function renew(): Promise<string> {
  const tokens = await readTokens();
  if (!tokens) throw new GithubError('GitHub’a giriş yapılmamış.', 401);
  if (Date.now() < tokens.expires) return tokens.access;
  if (!tokens.refresh) throw new GithubError(EXPIRED, 401);
  const answer = await postForm('/login/oauth/access_token', { client_id: GITHUB_APP.clientId, grant_type: 'refresh_token', refresh_token: tokens.refresh });
  // Signed out, or signed in anew, while GitHub was asked: that stands.
  const same = (await readTokens())?.refresh === tokens.refresh;
  if (typeof answer.access_token === 'string') {
    if (same) await keepTokens(answer);
    return answer.access_token;
  }
  // Only a refusal of the refresh token itself ends the sign-in, as on the desktop (services/github.ts, renew); any
  // other answer without a token (GitHub busy, too many asks) passes.
  if (answer.error === 'bad_refresh_token' || answer.error === 'invalid_grant') {
    if (same) await removeSecret(TOKENS);
    throw new GithubError(EXPIRED, 401);
  }
  throw new GithubError('GitHub girişi şu an yenilenemedi; biraz sonra yeniden dene.', 0);
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const bearer = await token();
  let response: Response;
  try {
    response = await fetch(API + path, {
      ...init,
      headers: {
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        Authorization: `Bearer ${bearer}`,
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init.headers ?? {}),
      },
    });
  } catch {
    throw new GithubError(OFFLINE, 0);
  }
  if (!response.ok) {
    let detail = '';
    try {
      detail = String(((await response.json()) as { message?: unknown }).message ?? '');
    } catch {
      /* no body */
    }
    throw new GithubError(detail || `GitHub isteği reddetti (${response.status}).`, response.status);
  }
  return (await response.json()) as T;
}

export interface Repo {
  fullName: string;
  defaultBranch: string;
  private: boolean;
  /** What is in it: a Cortex vault, nothing at all, or something else. */
  kind: 'vault' | 'empty' | 'other';
}

export interface RepoList {
  repos: Repo[];
  /** Where the person picks which repositories the App may see (the installation's settings on GitHub). */
  manageUrl: string;
}

/** The names a Cortex vault's top folder holds (template/): one of them, and it is a vault. */
const VAULT_MARKS = ['📥 000-Inbox', '🔮 850-Companion', '🎯 100-Command-Center', '🧠 500-Knowledge', '🏰 300-Projects', '.beyin'];

/** Whether a repository is a Cortex vault, empty, or neither, from its top folder. */
async function kindOf(fullName: string): Promise<Repo['kind']> {
  try {
    const top = await api<Array<{ name: string }>>(`/repos/${fullName}/contents/`);
    const names = new Set(top.map((one) => one.name.normalize('NFC')));
    return VAULT_MARKS.some((mark) => names.has(mark.normalize('NFC'))) ? 'vault' : 'other';
  } catch (err) {
    // GitHub answers an empty repository's contents with 404 ("This repository is empty.").
    if (err instanceof GithubError && err.status === 404) return 'empty';
    if (err instanceof GithubError && err.status === 0) throw err;
    return 'other';
  }
}

/** The repositories the App is installed on, for the person signed in: the vaults first. */
export async function listRepos(): Promise<RepoList> {
  const installs = await api<{ installations: Array<{ id: number; html_url?: string }> }>('/user/installations?per_page=100');
  const found: Array<Omit<Repo, 'kind'>> = [];
  for (const install of installs.installations) {
    const page = await api<{ repositories: Array<{ full_name: string; default_branch: string; private: boolean }> }>(
      `/user/installations/${install.id}/repositories?per_page=100`,
    );
    for (const repo of page.repositories) found.push({ fullName: repo.full_name, defaultBranch: repo.default_branch, private: repo.private });
  }
  const kinds = await Promise.all(found.map((repo) => kindOf(repo.fullName)));
  const order = { vault: 0, other: 1, empty: 2 } as const;
  const repos = found.map((repo, index) => ({ ...repo, kind: kinds[index] }));
  repos.sort((a, b) => order[a.kind] - order[b.kind] || a.fullName.localeCompare(b.fullName));
  const first = installs.installations[0];
  return { repos, manageUrl: first?.html_url ?? installUrl() };
}

/** Where the person installs the App on their vault's repository. */
export const installUrl = () => `${WEB}/apps/${GITHUB_APP.slug}/installations/new`;

export interface TreeEntry {
  path: string;
  sha: string;
  size: number;
}

const encodePath = (path: string) => path.split('/').map(encodeURIComponent).join('/');

/** Every file of the branch's tree; `truncated` when GitHub could not list them all at once. */
export async function tree(repo: string, branch: string): Promise<{ files: TreeEntry[]; truncated: boolean; commit: string }> {
  const head = await api<{ object: { sha: string } }>(`/repos/${repo}/git/ref/heads/${encodeURIComponent(branch)}`);
  const answer = await api<{ tree: Array<{ path: string; type: string; sha: string; size?: number }>; truncated: boolean }>(
    `/repos/${repo}/git/trees/${head.object.sha}?recursive=1`,
  );
  return {
    files: answer.tree.filter((one) => one.type === 'blob').map((one) => ({ path: one.path, sha: one.sha, size: one.size ?? 0 })),
    truncated: answer.truncated,
    commit: head.object.sha,
  };
}

/** GitHub's base64 (wrapped in lines) as UTF-8 text. */
export function fromBase64(content: string): string {
  const binary = atob(content.replace(/\n/g, ''));
  const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  return new TextDecoder('utf-8').decode(bytes);
}

/** A blob's text, UTF-8. */
export async function blobText(repo: string, sha: string): Promise<string> {
  const answer = await api<{ content: string; encoding: string }>(`/repos/${repo}/git/blobs/${sha}`);
  return answer.encoding === 'base64' ? fromBase64(answer.content) : answer.content;
}

/** One read of the REST API (GET, nothing else): what the projects screen and Pyn's project tools are given. */
export const getJson = <T>(path: string): Promise<T> => api<T>(path);

/** The sign-in itself, for the Android side's own request to GitHub (GuncellemePlugin.java, downloadProject). */
export const accessToken = (): Promise<string> => token();

const toBase64 = (text: string) => {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (let at = 0; at < bytes.length; at += 0x8000) binary += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  return btoa(binary);
};

/** A new file; false when one is already there (GitHub answers 422 without a sha), never overwriting it. */
export async function createFile(repo: string, branch: string, path: string, text: string, message: string): Promise<boolean> {
  try {
    await api(`/repos/${repo}/contents/${encodePath(path)}`, {
      method: 'PUT',
      body: JSON.stringify({ message, content: toBase64(text), branch }),
    });
    return true;
  } catch (err) {
    if (err instanceof GithubError && err.status === 422) return false;
    throw err;
  }
}

/**
 * A file written over the version `sha` names; the new version's sha. Null when the file is no longer that version
 * (another device wrote it, or it is gone): GitHub refuses it then, so a note is never written over unseen.
 */
export async function updateFile(repo: string, branch: string, path: string, sha: string, text: string, message: string): Promise<string | null> {
  try {
    const made = await api<{ content: { sha: string } }>(`/repos/${repo}/contents/${encodePath(path)}`, {
      method: 'PUT',
      body: JSON.stringify({ message, content: toBase64(text), branch, sha }),
    });
    return made.content.sha;
  } catch (err) {
    if (err instanceof GithubError && err.status === 409) return null;
    throw err;
  }
}
