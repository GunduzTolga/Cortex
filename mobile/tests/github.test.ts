import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { type DeviceCode, checkSignIn, pendingSignIn, rememberPendingSignIn, signedIn, signOut, startSignIn } from '../src/lib/github';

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
