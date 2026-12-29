import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { type DeviceCode, checkSignIn, listRepos, pendingSignIn, rememberPendingSignIn, signedIn, signOut, startSignIn, updateFile } from '../src/lib/github';

const realFetch = globalThis.fetch;
afterEach(async () => {
  globalThis.fetch = realFetch;
  await signOut();
});

const code = (): DeviceCode => ({ userCode: 'ABCD-1234', verifyUrl: 'https://github.com/login/device', deviceCode: 'dc', interval: 5, expiresAt: Date.now() + 60_000 });

function answers(...replies: Array<Record<string, unknown> | 'offline'>) {
  globalThis.fetch = (async () => {
    const next = replies.shift();
    if (next === 'offline') throw new TypeError('Unable to resolve host "github.com": No address associated with hostname');
    return new Response(JSON.stringify(next), { status: 200 });
  }) as typeof fetch;
}

test('a failed ask while in the browser is offline, never the end of the sign-in', async () => {
  const pending = code();
  await rememberPendingSignIn(pending);
  answers('offline', { error: 'authorization_pending' }, { error: 'slow_down' }, { access_token: 't', expires_in: 28800, refresh_token: 'r' });
  assert.equal(await checkSignIn(pending), 'offline');
  assert.deepEqual(await pendingSignIn(), pending);
  assert.equal(await checkSignIn(pending), 'pending');
  assert.equal(await checkSignIn(pending), 'slower');
  assert.equal(await signedIn(), false);
  assert.equal(await checkSignIn(pending), 'done');
  assert.equal(await signedIn(), true);
  assert.equal(await pendingSignIn(), null);
});

test('a refused or expired code ends the sign-in and is forgotten', async () => {
  const pending = code();
  await rememberPendingSignIn(pending);
  answers({ error: 'access_denied' });
  assert.equal(await checkSignIn(pending), 'denied');
  assert.equal(await pendingSignIn(), null);
  assert.equal(await checkSignIn({ ...pending, expiresAt: Date.now() - 1 }), 'expired');
});

test('no network at the start says so in Turkish', async () => {
  answers('offline');
  await assert.rejects(startSignIn(), /GitHub’a ulaşılamadı: internet bağlantını kontrol et/);
});

test('the repository list puts the vault first and marks an empty repository', async () => {
  const pending = code();
  await rememberPendingSignIn(pending);
  answers({ access_token: 't', expires_in: 28800, refresh_token: 'r' });
  assert.equal(await checkSignIn(pending), 'done');
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  globalThis.fetch = (async (input: string | URL | Request) => {
    const path = new URL(String(input)).pathname;
    if (path === '/user/installations') return json({ installations: [{ id: 7, html_url: 'https://github.com/settings/installations/7' }] });
    if (path === '/user/installations/7/repositories')
      return json({
        repositories: [
          { full_name: 'me/Cortex-Vault-Test', default_branch: 'main', private: true },
          { full_name: 'me/site', default_branch: 'main', private: false },
          { full_name: 'me/Cortex-Vault', default_branch: 'main', private: true },
        ],
      });
    if (path === '/repos/me/Cortex-Vault-Test/contents/') return json({ message: 'This repository is empty.' }, 404);
    if (path === '/repos/me/site/contents/') return json([{ name: 'index.html' }]);
    if (path === '/repos/me/Cortex-Vault/contents/') return json([{ name: '📥 000-Inbox' }, { name: 'README.md' }]);
    return json({ message: 'Not Found' }, 404);
  }) as typeof fetch;
  const list = await listRepos();
  assert.deepEqual(
    list.repos.map((one) => [one.fullName, one.kind]),
    [
      ['me/Cortex-Vault', 'vault'],
      ['me/site', 'other'],
      ['me/Cortex-Vault-Test', 'empty'],
    ],
  );
  assert.equal(list.manageUrl, 'https://github.com/settings/installations/7');
});

test('a file is written over the version it was read at; one changed meanwhile is left alone', async () => {
  const pending = code();
  answers({ access_token: 't', expires_in: 28800, refresh_token: 'r' });
  assert.equal(await checkSignIn(pending), 'done');
  const sent: Array<{ method?: string; path: string; body: Record<string, unknown> }> = [];
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
    sent.push({ method: init?.method, path: new URL(String(input)).pathname, body });
    return body.sha === 'eski'
      ? new Response(JSON.stringify({ message: 'does not match' }), { status: 409 })
      : new Response(JSON.stringify({ content: { sha: 'yeni' } }), { status: 200 });
  }) as typeof fetch;
  assert.equal(await updateFile('me/Kasa', 'main', 'tasks/iş 1.md', 'simdiki', 'ş', 'Telefon'), 'yeni');
  assert.equal(await updateFile('me/Kasa', 'main', 'tasks/iş 1.md', 'eski', 'ş', 'Telefon'), null);
  assert.deepEqual(sent[0], { method: 'PUT', path: '/repos/me/Kasa/contents/tasks/i%C5%9F%201.md', body: { message: 'Telefon', content: 'xZ8=', branch: 'main', sha: 'simdiki' } });
});

/** Signed in with a token that has already run out; `renew` answers each ask for a new one. */
async function signedInLongAgo(renew: (refresh: string) => Promise<Record<string, unknown>> | Record<string, unknown>): Promise<string[]> {
  const pending = code();
  await rememberPendingSignIn(pending);
  answers({ access_token: 'eski', expires_in: 1, refresh_token: 'r1' });
  assert.equal(await checkSignIn(pending), 'done');
  const asked: string[] = [];
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = String(input);
    if (url.includes('/login/oauth/access_token')) {
      const refresh = new URLSearchParams(String(init?.body)).get('refresh_token') ?? '';
      asked.push(refresh);
      return new Response(JSON.stringify(await renew(refresh)), { status: 200 });
    }
    asked.push(String((init?.headers as Record<string, string>).Authorization));
    return new Response(JSON.stringify({ installations: [] }), { status: 200 });
  }) as typeof fetch;
  return asked;
}

test('two screens asking at once renew the sign-in once, and nobody is signed out', async () => {
  const used = new Set<string>();
  const asked = await signedInLongAgo(async (refresh) => {
    await new Promise((resolve) => setTimeout(resolve, 5));
    if (used.has(refresh)) return { error: 'bad_refresh_token' };
    used.add(refresh);
    return { access_token: 'yeni', expires_in: 28800, refresh_token: 'r2' };
  });
  await Promise.all([listRepos(), listRepos(), listRepos()]);
  assert.deepEqual(asked, ['r1', 'Bearer yeni', 'Bearer yeni', 'Bearer yeni']);
  assert.equal(await signedIn(), true);
  await listRepos();
  assert.equal(asked.filter((one) => one.startsWith('r')).length, 1, 'the new one is kept');
});

test('GitHub being busy does not sign the person out; a refused refresh token does', async () => {
  let answer: Record<string, unknown> = { error: 'slow_down' };
  await signedInLongAgo(() => answer);
  await assert.rejects(listRepos(), /şu an yenilenemedi/);
  assert.equal(await signedIn(), true);
  answer = { error: 'bad_refresh_token' };
  await assert.rejects(listRepos(), /yeniden giriş yap/);
  assert.equal(await signedIn(), false);
});

test('signed out while GitHub was asked: it stays so', async () => {
  await signedInLongAgo(async () => {
    await signOut();
    return { access_token: 'yeni', expires_in: 28800, refresh_token: 'r2' };
  });
  await listRepos();
  assert.equal(await signedIn(), false);
});
