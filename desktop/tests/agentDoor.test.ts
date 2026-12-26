import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import test, { after } from 'node:test';
import { fileURLToPath } from 'node:url';
import { type Door, STILL_AT_WORK, doorsReady, openDoor, shutDoors } from '../electron/services/agentDoor';
import { openCodeAsks, openCodeCard, openCodeEnv } from '../electron/services/openCodePlugin';

/**
 * The way in for the AI tools that take Pyn's browser as an MCP server at an address (electron/services/agentDoor.ts):
 * who is let in, and what a call that waits hears; and what OpenCode is started with (openCodePlugin.ts).
 */

after(shutDoors);

const post = (door: Door, to: string, body: unknown, headers: Record<string, string> = {}) =>
  fetch(door.url + to, { method: 'POST', headers: { 'content-type': 'application/json', authorization: `Bearer ${door.word}`, ...headers }, body: typeof body === 'string' ? body : JSON.stringify(body) });

/** A request with a header `fetch` does not let a caller set. */
const statusOf = (door: Door, headers: Record<string, string>) =>
  new Promise<number>((resolve, reject) => {
    const asked = http.request(`${door.url}/mcp`, { method: 'POST', headers: { authorization: `Bearer ${door.word}`, ...headers } }, (answer) => {
      answer.resume();
      resolve(answer.statusCode ?? 0);
    });
    asked.once('error', reject);
    asked.end('{"jsonrpc":"2.0","id":1,"method":"ping"}');
  });

test('only a program that shows its word comes in, from this computer, and never a web page', async () => {
  assert.equal(openDoor({ mcp: async () => null }), null, 'no door before the place is there');
  await doorsReady();
  const heard: unknown[] = [];
  const door = openDoor({
    mcp: async (message) => {
      heard.push(message);
      return { jsonrpc: '2.0', id: 1, result: {} };
    },
  }) as Door;
  assert.match(door.url, /^http:\/\/127\.0\.0\.1:\d+$/);
  const ping = { jsonrpc: '2.0', id: 1, method: 'ping' };
  assert.equal((await post(door, '/mcp', ping)).status, 200);

  assert.equal((await post(door, '/mcp', ping, { authorization: '' })).status, 403, 'no word');
  assert.equal((await post(door, '/mcp', ping, { authorization: `Bearer ${'a'.repeat(door.word.length)}` })).status, 403, 'another word');
  // A page the person is on: a browser says where its request comes from, even to an address that answers it.
  assert.equal(await statusOf(door, { origin: 'https://kotu.example' }), 403);
  // A name of the page's own, pointed at this computer: the word would go with it, the name gives it away.
  assert.equal(await statusOf(door, { host: 'kotu.example' }), 403);

  assert.equal((await post(door, '/mcp', 'bozuk{')).status, 400);
  assert.equal((await post(door, '/baska', ping)).status, 404);
  assert.equal((await fetch(`${door.url}/mcp`, { headers: { authorization: `Bearer ${door.word}` } })).status, 405, 'no stream of the server’s own words');
  assert.equal(heard.length, 1, 'nothing refused reached the browser');

  // Another program's door is another word, and one shut lets nobody in.
  const other = openDoor({ mcp: async () => ({ jsonrpc: '2.0', id: 1, result: { baska: true } }) }) as Door;
  assert.notEqual(other.word, door.word);
  door.close();
  assert.equal((await post(door, '/mcp', ping)).status, 403);
  assert.deepEqual(((await (await post(other, '/mcp', ping)).json()) as { result: unknown }).result, { baska: true });
});

test('a call that waits on the person says it is still at work, and a notification has no answer', async () => {
  await doorsReady();
  const before = STILL_AT_WORK.ms;
  STILL_AT_WORK.ms = 15;
  try {
    const door = openDoor({
      mcp: async (message) => {
        const { id } = message as { id?: number };
        if (id === undefined) return null;
        await new Promise((done) => setTimeout(done, 80));
        return { jsonrpc: '2.0', id, result: { bitti: true } };
      },
    }) as Door;
    const call = { jsonrpc: '2.0', id: 7, method: 'tools/call', params: { name: 'browser_open', _meta: { progressToken: 'p1' } } };
    const answer = await post(door, '/mcp', call, { accept: 'application/json, text/event-stream' });
    assert.equal(answer.headers.get('content-type'), 'text/event-stream');
    const said = (await answer.text())
      .split('\n')
      .filter((line) => line.startsWith('data: '))
      .map((line) => JSON.parse(line.slice(6)) as { method?: string; params?: { progressToken: string }; id?: number; result?: unknown });
    assert.ok(said.length >= 3, `${said.length} messages`);
    assert.ok(said.slice(0, -1).every((one) => one.method === 'notifications/progress' && one.params?.progressToken === 'p1'));
    assert.deepEqual(said.at(-1), { jsonrpc: '2.0', id: 7, result: { bitti: true } });
    assert.equal((await post(door, '/mcp', { jsonrpc: '2.0', method: 'notifications/initialized' })).status, 202);
  } finally {
    STILL_AT_WORK.ms = before;
  }
});

test('OpenCode is started with the plugin and the browser beside what the person set, never in its place', () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'opencode-plugin-'));
  const door: Door = { url: 'http://127.0.0.1:1', word: 'kelime', close: () => undefined };
  type Config = { plugin: string[]; mcp: Record<string, { url: string; headers?: Record<string, string> }>; model?: string };
  const configOf = (env: Record<string, string> | null) => JSON.parse(env?.OPENCODE_CONFIG_CONTENT ?? '') as Config;

  const plain = openCodeEnv(door, undefined, folder);
  assert.equal(plain?.CORTEX_DOOR, door.url);
  assert.equal(configOf(plain).plugin.length, 1);
  assert.ok(fs.existsSync(fileURLToPath(configOf(plain).plugin[0])));
  assert.equal(configOf(plain).mcp['pyn-browser'].url, `${door.url}/mcp`);

  const theirs = configOf(openCodeEnv(door, JSON.stringify({ model: 'a/b', plugin: ['kendi'], mcp: { notlar: { url: 'http://x' } } }), folder));
  assert.equal(theirs.model, 'a/b');
  assert.equal(theirs.plugin[0], 'kendi');
  assert.deepEqual(Object.keys(theirs.mcp), ['notlar', 'pyn-browser']);
  // Not read as settings: OpenCode is started as it was, and the browser is asked for first (acpChat.ts, mayRead).
  assert.equal(openCodeEnv(door, 'bozuk{', folder), null);
});

test('after a page, what OpenCode does is asked, what only looks is not; the card says the step whole', () => {
  for (const tool of ['bash', 'write', 'edit', 'apply_patch', 'webfetch', 'websearch', 'bilinmeyen_arac', 'notlar_sil']) assert.equal(openCodeAsks(tool), true, tool);
  for (const tool of ['read', 'glob', 'grep', 'list', 'todowrite', 'task', 'pyn-browser_browser_click']) assert.equal(openCodeAsks(tool), false, tool);

  const card = (tool: string, args: Record<string, unknown>) => openCodeCard(tool, args, (text) => text.replaceAll('/kasa', '‹Kasa›'), (file) => file.replace('/kasa/', ''), true);
  assert.equal(card('bash', { command: 'rm -rf /kasa' }).title, 'rm -rf ‹Kasa›');
  assert.deepEqual(card('write', { filePath: '/kasa/Not.md', content: 'x' }).paths, ['Not.md']);
  // An address can carry what was read out with it: shown to its end.
  assert.match(card('webfetch', { url: 'https://a.b/?q=gizli' }).title, /https:\/\/a\.b\/\?q=gizli/);
  assert.match(card('notlar_sil', { id: 5 }).title, /notlar_sil \{"id":5\}/);
  assert.deepEqual(card('bash', {}).options.map((one) => one.kind), ['allow_once', 'reject_once'], 'never "always"');
});
