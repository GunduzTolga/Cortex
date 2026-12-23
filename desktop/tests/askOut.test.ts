import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { askOnce, modelsOf } from '../electron/services/askOnce';
import { CODEX_OFF, codexArgs } from '../electron/services/askOut';
import { saveKey } from '../electron/services/keys';
import { updateSettings } from '../electron/services/settings';

/**
 * The other tools a person adds, asked once with nothing in their hands (electron/services/askOut.ts): a key's own
 * address by a server that answers as it does, Codex by a program that writes down how it was started.
 */

updateSettings((settings) => {
  settings.language = 'tr';
});

async function withServer(answer: (request: http.IncomingMessage, body: string, response: http.ServerResponse) => void, work: (seen: Array<{ url: string; headers: http.IncomingHttpHeaders; body: string }>) => Promise<void>): Promise<void> {
  const seen: Array<{ url: string; headers: http.IncomingHttpHeaders; body: string }> = [];
  const server = http.createServer((request, response) => {
    let body = '';
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      seen.push({ url: request.url ?? '', headers: request.headers, body });
      answer(request, body, response);
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.CORTEX_TEST_OPENCODE = `http://127.0.0.1:${(server.address() as AddressInfo).port}/v1`;
  try {
    await work(seen);
  } finally {
    delete process.env.CORTEX_TEST_OPENCODE;
    server.closeAllConnections();
    server.close();
  }
}
const json = (response: http.ServerResponse, status: number, value: unknown) => {
  response.writeHead(status, { 'content-type': 'application/json' });
  response.end(JSON.stringify(value));
};

test('OpenCode is asked at its own address with the key kept for it, and is given no tool', async () => {
  saveKey('opencode', 'sk-deneme', null);
  await withServer(
    (request, _body, response) => (request.url === '/v1/models' ? json(response, 200, { data: [{ id: 'kimi-k3' }, { id: 'deepseek-v4.1-flash' }] }) : json(response, 200, { choices: [{ message: { content: '{"ozet": "tamam"}' } }] })),
    async (seen) => {
      assert.deepEqual((await modelsOf('opencode')).models, ['deepseek-v4.1-flash', 'kimi-k3'], 'its usual one first');
      assert.equal(await askOnce({ tool: 'opencode', model: null, system: 'kurallar', user: 'döküm' }), '{"ozet": "tamam"}');
      const { url, headers, body } = seen[1];
      const asked = JSON.parse(body) as Record<string, unknown>;
      assert.equal(url, '/v1/chat/completions');
      assert.equal(headers.authorization, 'Bearer sk-deneme');
      assert.ok(headers['x-opencode-session'], 'OpenCode refuses a request without one');
      assert.equal(asked.model, 'deepseek-v4.1-flash');
      assert.ok(!('tools' in asked));
    },
  );
});

test('a key refused, a server’s own reason and an address that sends elsewhere are said; the key goes nowhere else', async () => {
  saveKey('opencode', 'sk-deneme', null);
  const ask = () => askOnce({ tool: 'opencode', model: null, system: 's', user: 'u' });
  await withServer((_request, _body, response) => json(response, 401, { error: { message: 'Invalid API key' } }), async () => assert.rejects(ask(), /Anahtar kabul edilmedi/));
  await withServer((_request, _body, response) => json(response, 429, { error: { message: 'Go limit reached' } }), async () => assert.rejects(ask(), /Go limit reached/));
  let elsewhere = 0;
  const other = http.createServer((_request, response) => {
    elsewhere += 1;
    response.end();
  });
  await new Promise<void>((resolve) => other.listen(0, '127.0.0.1', resolve));
  await withServer(
    (_request, _body, response) => {
      response.writeHead(307, { location: `http://127.0.0.1:${(other.address() as AddressInfo).port}/` });
      response.end();
    },
    async () => assert.rejects(ask(), /ulaşılamadı/),
  );
  other.close();
  assert.equal(elsewhere, 0);
  await withServer((_request, _body, response) => json(response, 500, {}), async () => assert.deepEqual((await modelsOf('opencode')).models[0], 'deepseek-v4.1-flash', 'its list not told: the ones known here'));
});

const FEATURES = 'shell_tool   stable   true\nweb_search_request  removed  true\nview_image  stable  true\nartifact  under development  false\nhooks  stable  true\n';
const HELP = '--ignore-user-config --ignore-rules --ephemeral --web-search <MODE>';

test('Codex is started with every tool it knows switched off, and not at all where its shell cannot be', () => {
  const args = codexArgs(FEATURES, HELP, '/bos') ?? [];
  assert.deepEqual(args.slice(args.indexOf('--sandbox'), args.indexOf('--sandbox') + 2), ['--sandbox', 'read-only']);
  assert.deepEqual(args.filter((_one, at) => args[at - 1] === '--disable'), ['shell_tool', 'hooks', 'view_image'], 'only names this Codex has: it refuses another');
  assert.deepEqual(args.slice(args.indexOf('--web-search'), args.indexOf('--web-search') + 2), ['--web-search', 'disabled']);
  assert.ok(CODEX_OFF.includes('shell_tool') && CODEX_OFF.includes('apps'));
  assert.equal(codexArgs('hooks  stable  true\n', HELP, '/bos'), null, 'a Codex that does not name its shell');
  assert.equal(codexArgs(FEATURES, '--ephemeral', '/bos'), null, 'one that would read the person’s own settings, their MCP servers with them');
});

test('Codex answers with its last message, and is told the rules and the words on its input', { skip: process.platform === 'win32' ? 'a program on the PATH is a .exe there' : false }, async () => {
  const bin = fs.mkdtempSync(path.join(os.tmpdir(), 'codex-'));
  const seen = path.join(bin, 'goren.json');
  fs.writeFileSync(
    path.join(bin, 'codex'),
    `#!${process.execPath}
const args = process.argv.slice(2);
if (args[0] === 'features') { process.stdout.write(${JSON.stringify(FEATURES)}); process.exit(0); }
if (args.includes('--help')) { process.stdout.write(${JSON.stringify(HELP)}); process.exit(0); }
require('fs').writeFileSync(${JSON.stringify(seen)}, JSON.stringify({ args, girdi: require('fs').readFileSync(0, 'utf8') }));
process.stderr.write('codex\\n'); process.stdout.write('{"ozet": "tamam"}\\n');
`,
    { mode: 0o755 },
  );
  const before = process.env.PATH;
  process.env.PATH = `${bin}${path.delimiter}${before}`;
  try {
    assert.equal((await askOnce({ tool: 'codex', model: null, system: 'kurallar', user: '--dangerously-bypass-approvals-and-sandbox' })).trim(), '{"ozet": "tamam"}');
    const { args, girdi } = JSON.parse(fs.readFileSync(seen, 'utf8')) as { args: string[]; girdi: string };
    assert.equal(girdi, 'kurallar\n\n--dangerously-bypass-approvals-and-sandbox', 'words, never an argument');
    assert.equal(args.at(-1), '-');
    assert.ok(!args.some((one) => one.includes('dangerously')));
  } finally {
    process.env.PATH = before;
  }
});
