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

/** A token that works now: refreshed without a secret when it has run out. */
async function token(): Promise<string> {
  const tokens = await readTokens();
  if (!tokens) throw new GithubError('GitHub’a giriş yapılmamış.', 401);
  if (Date.now() < tokens.expires) return tokens.access;
  if (!tokens.refresh) throw new GithubError('GitHub girişinin süresi doldu; yeniden giriş yap.', 401);
  const answer = await postForm('/login/oauth/access_token', { client_id: GITHUB_APP.clientId, grant_type: 'refresh_token', refresh_token: tokens.refresh });
  if (typeof answer.access_token !== 'string') {
    await removeSecret(TOKENS);
    throw new GithubError('GitHub girişinin süresi doldu; yeniden giriş yap.', 401);
  }
  await keepTokens(answer);
  return answer.access_token;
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
}

/** The repositories the App is installed on, for the person signed in. */
export async function listRepos(): Promise<Repo[]> {
  const installs = await api<{ installations: Array<{ id: number }> }>('/user/installations?per_page=100');
  const repos: Repo[] = [];
  for (const install of installs.installations) {
    const page = await api<{ repositories: Array<{ full_name: string; default_branch: string; private: boolean }> }>(
      `/user/installations/${install.id}/repositories?per_page=100`,
    );
    for (const repo of page.repositories) repos.push({ fullName: repo.full_name, defaultBranch: repo.default_branch, private: repo.private });
  }
  return repos.sort((a, b) => a.fullName.localeCompare(b.fullName));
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

/** A blob's text, UTF-8. */
export async function blobText(repo: string, sha: string): Promise<string> {
  const answer = await api<{ content: string; encoding: string }>(`/repos/${repo}/git/blobs/${sha}`);
  if (answer.encoding !== 'base64') return answer.content;
  const binary = atob(answer.content.replace(/\n/g, ''));
  const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  return new TextDecoder('utf-8').decode(bytes);
}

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
