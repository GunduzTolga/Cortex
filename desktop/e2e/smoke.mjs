import { _electron as electron } from 'playwright';
import electronBinary from 'electron';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

/**
 * Boots the built app in a real Electron process and walks it: the first
 * opening, the vault chosen, and the notes read and written as in Obsidian.
 * A build that typechecks can still die on a bad preload path, a sandbox the
 * preload does not fit, or a policy that blocks the page's own script; this
 * catches that before it reaches the owner.
 *
 * The Notes section is Krewgent's (e2e/smoke.mjs there, desktop/KAYNAK.md),
 * on a vault in the shape the owner's is: this repository's own template,
 * Cortex's folders, its `📋 Templates/Note.md` and `📥 000-Inbox/Dump`, with
 * an `.obsidian` and a `.git` beside them as Obsidian and Obsidian Git leave.
 *
 * Run with CORTEX_HIDDEN=1 (scripts/e2e.mjs sets it) the window is never shown
 * and is drawn offscreen; the pictures go through `capturePage` (`shoot`),
 * because a hidden window does not answer `page.screenshot`.
 */
const shots = path.resolve('e2e/screenshots');
fs.mkdirSync(shots, { recursive: true });

const failures = [];
const check = (label, condition, detail) => {
  if (condition) console.log(`  ok   ${label}`);
  else {
    console.log(`  FAIL ${label}${detail ? `\n       ${detail}` : ''}`);
    failures.push(label);
  }
};

const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-'));
const vaultDir = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-vault-')));
const vaultNote = (relative) => path.join(vaultDir, ...relative.split('/'));
// The engine package the app came with, stood in for: the settings offer it, the run never installs it. A Cortex
// version (1.x): a stamp of 2.x or more is the predecessor project's, whose vault is moved to Cortex, not used (install-update-4).
const enginePackages = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-paket-'));
fs.writeFileSync(path.join(enginePackages, 'beyin-v3-1.99.0.zip'), '');
// Where the chat's stand-in waits before it asks leave, for a message with "kapı" (tests/fixtures/fake-acp-agent.mjs): the run opens it from another view.
const agentGateDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-gate-'));
const agentGate = path.join(agentGateDir, 'open');
/*
  Claude Code as installed, stood in for on the app's PATH: it says only that its sign-in is kept
  (`claude auth status --json`). The first-run screen lists the tools installed; without it the
  run saw whatever the machine had - a real `claude` here, none on GitHub's Windows runner (18 October).
  The chat's own Claude is CORTEX_TEST_CLAUDE's stand-in, as before.
*/
const toolBin = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-bin-'));
/*
  Its MCP servers too (Settings › "Yapay zeka araçlarına bağla", src/ui/McpSection.tsx): what `claude mcp add` is given
  is kept in a file of the run's, and `claude mcp get cortex` says it back as Claude Code 2.1 does, or that there is
  none. The machine's own Claude Code, and its settings, are never reached.
*/
const claudeServers = path.join(toolBin, 'claude-mcp.json');
fs.writeFileSync(
  path.join(toolBin, 'claude-status.mjs'),
  "import fs from 'node:fs';\n" +
    `const servers = ${JSON.stringify(claudeServers)};\n` +
    "const [what, how, ...rest] = process.argv.slice(2);\n" +
    "if (what === 'auth' && how === 'status') console.log(JSON.stringify({ loggedIn: true, authMethod: 'claude.ai', email: 'e2e@example.com' }));\n" +
    "else if (what === 'mcp' && how === 'get' && !fs.existsSync(servers)) { console.error('No MCP server named \"cortex\". Run `claude mcp add` to add one.'); process.exit(1); }\n" +
    "else if (what === 'mcp' && how === 'get') { const kept = JSON.parse(fs.readFileSync(servers, 'utf8')); console.log(['cortex:', '  Type: stdio', '  Command: ' + kept[0], '  Args: ' + kept.slice(1).join(' ')].join('\\n')); }\n" +
    "else if (what === 'mcp' && how === 'add') { fs.writeFileSync(servers, JSON.stringify(rest.slice(rest.indexOf('--') + 1))); console.log('Added stdio MCP server cortex to user config'); }\n" +
    "else process.exit(1);\n",
);
/*
  Codex signed out, its sign-in as a browser's goes: done a moment after it is opened, while its
  console stays open a while longer. The first-run screen said nothing until the console was
  closed or the app opened again (29 October); the sign-in is asked after while it is open.
*/
const codexSignedIn = path.join(toolBin, 'codex-signed-in');
fs.writeFileSync(
  path.join(toolBin, 'codex-standin.mjs'),
  "import fs from 'node:fs';\n" +
    `const flag = ${JSON.stringify(codexSignedIn)};\n` +
    "const [what, how] = process.argv.slice(2);\n" +
    "if (what === 'login' && how === 'status') console.log(fs.existsSync(flag) ? 'Logged in using ChatGPT' : 'Not logged in');\n" +
    "else if (what === 'login') { setTimeout(() => fs.writeFileSync(flag, ''), 1500); setTimeout(() => process.exit(0), 25000); }\n" +
    "else process.exit(1);\n",
);
// Windows spells it Path: one key, so the child gets one PATH.
const pathKey = Object.keys(process.env).find((key) => key.toUpperCase() === 'PATH') ?? 'PATH';
if (process.platform === 'win32') {
  // As npm writes a script's shim: the app reads the script it names and runs it with node.
  fs.writeFileSync(path.join(toolBin, 'claude.cmd'), '@ECHO off\r\nnode "%dp0%\\claude-status.mjs" %*\r\n');
  fs.writeFileSync(path.join(toolBin, 'codex.cmd'), '@ECHO off\r\nnode "%dp0%\\codex-standin.mjs" %*\r\n');
} else {
  fs.writeFileSync(path.join(toolBin, 'claude'), `#!/bin/sh\nexec "${process.execPath}" "${path.join(toolBin, 'claude-status.mjs')}" "$@"\n`, { mode: 0o755 });
}
const write = (relative, text) => {
  fs.mkdirSync(path.dirname(vaultNote(relative)), { recursive: true });
  fs.writeFileSync(vaultNote(relative), text);
};

/*
  The vault: this repository's template, in the shape the owner's vault has
  (its `📋 Templates/Note.md`, `📥 000-Inbox/Dump`, from the installer before
  v3; a vault the v3 installer starts has neither, and a new note there starts
  empty: misc-scripts-2), the hidden parts Obsidian, git and Cortex keep, and a
  few notes of the person's.
*/
fs.cpSync(path.resolve('..', 'template'), vaultDir, { recursive: true });
write('.obsidian/workspace.json', '{"main":{}}\n');
write('.git/HEAD', 'ref: refs/heads/main\n');
write('.hidden/Secret.md', '# Secret\n');
write('Personal/Health.md', '# Health\n\nWalk every day.\n');
write('Notes/Plan.md', '---\ntags: [plan]\n---\n# Plan\n\nSee [[Health]] and [[Missing note]].\n\n- [ ] first task\n\n> [!warning] Careful\n> The body.\n');
write('Notes/Ideas.md', '# Ideas\n\nThe plan is here: [[Plan#Plan|the plan]]. #idea\n');
fs.writeFileSync(vaultNote('Latin1.md'), Buffer.from([0x63, 0x61, 0x66, 0xe9, 0x0a]));
// What Cortex's engine keeps, as it writes it: a receipt under the hash of its event_id, and the day's page generated from it.
const receipt = `receipts/${createHash('sha256').update('cortex-ad-karari-20261013').digest('hex')}.md`;
write(receipt, '---\n{\n  "kind": "receipt",\n  "event_id": "cortex-ad-karari-20261013"\n}\n---\nAd kararı verildi.\n');
write('daily/v3/2026-10-13.md', `---\n{"generated": true, "kind": "receipt-index"}\n---\n# Recorded outcomes\n\nSource: [[${receipt}]]\n`);
write('Notes/settings.json', '{\n  "theme": "ananas",\n  "count": 3\n}\n');
// Notes for the writing checks below (src/notes/NotePane.tsx, NoteEditor.tsx): typed while the disk is slow, left while in conflict, a Windows note's line endings.
write('Notes/Geri Alma.md', '# Geri alma\n\nilk satır\nikinci satır\nüçüncü satır\n');
write('Drafts/E2E Race.md', '# Race\n\nStart');
write('Drafts/E2E Slow.md', '# Slow\n\nStart');
write('Drafts/E2E Kept.md', '# Kept\n\nbase');
write('Drafts/E2E Gone.md', '# Gone\n\nbase');
write('Drafts/E2E Binned.md', '# Binned\n\nbase');
write('Drafts/E2E Windows.md', '# Windows\r\n\r\n- [ ] task\r\nline');
write('Drafts/E2E Mixed.md', 'one\r\ntwo\nthree\n');
write('Drafts/İstanbul Gezisi.md', '# İstanbul Gezisi\n\n## Işık\nGün ışığı.\n');
write('Drafts/E2E Embeds.md', '# Embeds\n\n![[İstanbul Gezisi#ışık]]\n');
write('Drafts/E2E Closing.md', '# Closing\n\nStart');
write('Drafts/E2E Switch.md', '# Switch\n\nbase');
const receiptBefore = fs.readFileSync(vaultNote(receipt), 'utf8');

/*
  A stand-in for LM Studio's server: its model list and a streamed answer,
  as LM Studio's OpenAI-compatible endpoint gives them. The chat talks to it
  directly, as it talks to the person's own LM Studio.
*/
const lmBodies = [];
const lmStudio = http.createServer((request, response) => {
  let body = '';
  request.on('data', (chunk) => (body += chunk));
  request.on('end', () => {
    if (request.url === '/api/v0/models') {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ data: [{ id: 'qwen-e2e', type: 'llm', state: 'loaded', loaded_context_length: 16384 }] }));
    } else if (request.url === '/v1/chat/completions' && JSON.parse(body).stream === false) {
      // The office's live conversation: asked once, not streamed (electron/services/officeTalk.ts).
      response.writeHead(200, { 'content-type': 'application/json' });
      // A card of the inbox (electron/services/dailyWork.ts) is answered with a word the stand-in engine writes down.
      if (JSON.parse(body).messages[0].content === 'e2e kuralları') {
        response.end(JSON.stringify({ choices: [{ message: { content: 'e2e cevabı' } }] }));
        return;
      }
      lmBodies.push(JSON.parse(body));
      response.end(JSON.stringify({ choices: [{ message: { content: '{"lines":[{"who":"defne","text":"«Plan» notuna dipnot lazım."},{"who":"pyn","text":"Hmm."}]}' } }] }));
    } else if (request.url === '/v1/chat/completions') {
      lmBodies.push(JSON.parse(body));
      response.writeHead(200, { 'content-type': 'text/event-stream' });
      for (const content of ['Yerel model ', 'burada.']) response.write(`data: ${JSON.stringify({ choices: [{ index: 0, delta: { content } }] })}\n\n`);
      response.end('data: [DONE]\n\n');
    } else {
      response.writeHead(404);
      response.end();
    }
  });
});
await new Promise((done) => lmStudio.listen(0, '127.0.0.1', done));
const lmStudioBase = `http://127.0.0.1:${lmStudio.address().port}`;

/*
  A stand-in for Pyn on a server, a Hermes Agent's API server (electron/services/hermesChat.ts,
  tests/hermesChat.test.ts for the whole of it): under the profile `pyn`, a session begun on a
  phone, a new one begun from here, a turn streamed, a command it asks leave for.
*/
const HERMES_KEY = 'e2e-hermes-key-0123456789abcdef';
const hermesSeen = [];
const hermesSessions = [{ id: 'phone_1', title: 'Telefondan', source: 'telegram', started_at: 1_761_700_000, last_active: 1_761_710_000, preview: 'yarın ne var' }];
const hermesMessages = new Map([
  [
    'phone_1',
    [
      { role: 'user', content: 'yarın ne var', timestamp: 1_761_700_000 },
      { role: 'assistant', content: 'Yarın 10:00 diş hekimi.', timestamp: 1_761_700_005 },
    ],
  ],
]);
let hermesApproval = null;
const hermes = http.createServer((request, response) => {
  let raw = '';
  request.on('data', (chunk) => (raw += chunk));
  request.on('end', () => {
    const json = (status, value) => {
      response.writeHead(status, { 'content-type': 'application/json' });
      response.end(JSON.stringify(value));
    };
    const url = new URL(request.url ?? '/', 'http://x');
    const profiled = url.pathname.match(/^\/p\/([^/]+)(\/.*)$/);
    const route = profiled ? profiled[2] : url.pathname;
    const body = raw ? JSON.parse(raw) : null;
    hermesSeen.push({ method: request.method, route, profile: profiled?.[1] ?? null, auth: request.headers.authorization, body });
    if (request.headers.authorization !== `Bearer ${HERMES_KEY}`) return json(401, { error: { message: 'Invalid API key' } });
    if (request.method === 'GET' && route === '/api/sessions') return json(200, { object: 'list', data: hermesSessions });
    if (request.method === 'POST' && route === '/api/sessions') {
      const session = { id: `api_${hermesSessions.length}`, title: body?.title ?? null, source: body?.source, started_at: Date.now() / 1000, last_active: Date.now() / 1000, preview: null };
      hermesSessions.unshift(session);
      hermesMessages.set(session.id, []);
      return json(201, { session });
    }
    const messagesOf = route.match(/^\/api\/sessions\/([^/]+)\/messages$/);
    if (request.method === 'GET' && messagesOf) return json(200, { object: 'list', data: hermesMessages.get(decodeURIComponent(messagesOf[1])) ?? [] });
    const streamOf = route.match(/^\/api\/sessions\/([^/]+)\/chat\/stream$/);
    if (request.method === 'POST' && streamOf) {
      const id = decodeURIComponent(streamOf[1]);
      if (!hermesMessages.has(id)) return json(404, { error: { message: 'Session not found' } });
      const send = (name, data = {}) => response.write(`event: ${name}\ndata: ${JSON.stringify({ session_id: id, run_id: 'run_e2e', ...data })}\n\n`);
      const finish = (text) => {
        send('assistant.delta', { delta: text });
        send('run.completed', {});
        response.end();
      };
      response.writeHead(200, { 'content-type': 'text/event-stream' });
      if (body?.input === 'izin iste') {
        send('approval.request', { request_id: 'req_1', description: 'Bir komut çalıştırmak istiyor', command: 'ls -la', choices: ['once', 'session', 'deny'] });
        hermesApproval = (choice) => finish(`izin: ${choice}`);
        return;
      }
      send('assistant.delta', { delta: 'Masaüstünden ' });
      return finish('merhaba.');
    }
    if (request.method === 'POST' && route === '/v1/runs/run_e2e/approval') {
      json(200, { resolved: 1 });
      hermesApproval?.(body?.choice);
      hermesApproval = null;
      return;
    }
    json(404, { error: { message: 'Not found' } });
  });
});
await new Promise((done) => hermes.listen(0, '127.0.0.1', done));
const hermesBase = `http://127.0.0.1:${hermes.address().port}`;
const hiddenBefore = fs.readFileSync(vaultNote('.hidden/Secret.md'), 'utf8');
const obsidianBefore = fs.readFileSync(vaultNote('.obsidian/workspace.json'), 'utf8');

/*
  Linux in a container has no GPU, and there an offscreen window's frame is
  not handed to `capturePage` (UnknownVizError) unless Chromium draws in
  software. Windows, where CI runs, draws offscreen as it is.
*/
/*
  CORTEX_SOFTWARE=1 draws in software on Windows too: there a hidden window's
  frames are not handed to `capturePage` either (UnknownVizError), and the
  pictures are wanted without a window put in front of the person.
*/
const software = process.platform === 'linux' || process.env.CORTEX_SOFTWARE === '1';
// CORTEX_HEADLESS=1: Chromium's own headless platform, for a Linux machine with neither a display nor Xvfb (a server).
// There no keyring is unlocked, so the run stops at "Pyn on a server" (its key is not saved): the checks before it hold.
// Chromium's own stand-in microphone, a tone, for the voice call's recording window (it asks for nothing on screen).
const launchArgs = ['.', `--user-data-dir=${userData}`, '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', ...(process.platform === 'linux' ? ['--no-sandbox'] : []), ...(process.env.CORTEX_HEADLESS === '1' ? ['--ozone-platform=headless'] : []), ...(software ? ['--disable-gpu'] : [])];
/** GitHub's sign-in stood in for: the app's own request reaches it through Chromium, as it would the real one. */
const githubAsked = [];
const github = http.createServer((request, response) => {
  let body = '';
  request.on('data', (chunk) => (body += chunk));
  request.on('end', () => {
    githubAsked.push(`${request.method} ${request.url} ${body}`);
    response.writeHead(200, { 'content-type': 'application/json' });
    response.end(JSON.stringify(request.url === '/login/device/code' ? { device_code: 'aygit', user_code: 'WDJB-MJHT', expires_in: 900, interval: 5 } : { error: 'authorization_pending' }));
  });
});
await new Promise((done) => github.listen(0, '127.0.0.1', done));
const launchEnv = {
  ...process.env,
  // Electron refuses to be Electron with this set, and Playwright waits out its timeout on a launch that technically succeeded.
  ELECTRON_RUN_AS_NODE: undefined,
  NODE_ENV: 'production',
  // Pyn's chat talks to a stand-in for an AI CLI (tests/fixtures/fake-acp-agent.mjs), never to one of the machine's.
  CORTEX_TEST_AGENT: path.resolve('tests/fixtures/fake-acp-agent.mjs'),
  CORTEX_TEST_CLAUDE: path.resolve('tests/fixtures/fake-claude.mjs'),
  CORTEX_TEST_CODEX: path.resolve('tests/fixtures/fake-codex.mjs'),
  FAKE_AGENT_GATE: agentGate,
  // The model servers: LM Studio's stand-in, and Ollama where nothing answers; never the machine's own.
  CORTEX_TEST_LMSTUDIO: lmStudioBase,
  CORTEX_TEST_OLLAMA: 'http://127.0.0.1:9',
  CORTEX_TEST_GITHUB: `http://127.0.0.1:${github.address().port}`,
  CORTEX_ENGINE_PACKAGES: enginePackages,
  [pathKey]: `${toolBin}${path.delimiter}${process.env[pathKey] ?? ''}`,
};
/**
 * The app, whose main process is asked again when Playwright lost its answer ("Resulting promise was garbage collected":
 * the main CI run of 2 November, and twice in a row on 28 December, on the dialog set before the vault step). What was
 * asked may have been done all the same, so whatever is asked here must bear being done twice.
 */
const launch = async () => {
  const started = await electron.launch({ args: launchArgs, env: launchEnv });
  const evaluate = started.evaluate.bind(started);
  started.evaluate = async (fn, arg) => {
    for (const end = Date.now() + 15_000; ; await new Promise((done) => setTimeout(done, 100))) {
      try {
        return await evaluate(fn, arg);
      } catch (err) {
        if (Date.now() > end || !/garbage collected/i.test(String(err))) throw err;
      }
    }
  };
  return started;
};

/*
  A run never opens the system's browser. The app hands an address the page
  asks for (a new window, a navigation away) to the system's browser, which is
  right for the person and wrong for a test: every run left example.com tabs
  open on the machine (14 October). The main process's way to the browser is
  stood in for, and what it was asked to open is read back and checked.
*/
async function holdBrowser() {
  await app.evaluate(({ shell }) => {
    globalThis.cortexOpened = [];
    shell.openExternal = async (url) => {
      globalThis.cortexOpened.push(url);
    };
  });
}
const openedOutside = () => app.evaluate(() => globalThis.cortexOpened ?? []);

let app = await launch();

/** A picture of the window, from the main process. A picture is not a check, so one that cannot be taken is said and the run goes on. */
async function shoot(name) {
  try {
    const png = await app.evaluate(async ({ BrowserWindow }) => {
      // The app's window, not the hidden one that records for a voice call (services/micWindow.ts).
      const windows = BrowserWindow.getAllWindows();
      const image = await (windows.find((one) => one.webContents.getURL().endsWith('/dist/index.html')) ?? windows[0]).webContents.capturePage();
      return image.toPNG().toString('base64');
    });
    fs.writeFileSync(path.join(shots, name), Buffer.from(png, 'base64'));
  } catch (error) {
    console.log(`       note: no picture for ${name}: ${error instanceof Error ? error.message : String(error)}`);
  }
}

const consoleErrors = [];
function listen(page) {
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('pageerror', (error) => consoleErrors.push(error.stack ?? String(error)));
}
let page = await app.firstWindow();
listen(page);
await page.waitForLoadState('domcontentloaded');
// Once the window is there: asked of the main process before it, an evaluation can be lost while the app starts.
await holdBrowser();
/** The settings' part of that name brought to the front (src/ui/SettingsDialog.tsx): one is shown at a time. */
const settingsPart = async (name) => page.locator(`[data-settings-go="${name}"]`).click();
/**
 * A stand-in engine taken away. The app may still be asking it something (the settings read its status when they open and
 * after every job), and Windows does not delete a file a program has open: waited for until it is let go.
 */
const takeAway = async (file) => {
  for (let tries = 0; ; tries += 1) {
    try {
      fs.rmSync(file);
      return;
    } catch (err) {
      if (tries >= 60 || !['EBUSY', 'EPERM', 'EACCES'].includes(err.code)) throw err;
      await new Promise((done) => setTimeout(done, 250));
    }
  }
};
const shownSoon = (locator, timeout = 10_000) => locator.first().waitFor({ timeout }).then(() => true, () => false);
/** Whether `test` comes true within a while: for what the run sees outside the window (a file). */
async function soon(test, timeout = 8_000) {
  for (const end = Date.now() + timeout; Date.now() < end; await new Promise((done) => setTimeout(done, 100))) {
    if (test()) return true;
  }
  return false;
}
/**
 * The vault's engine stood in for, for voice typing: installed, its commands kept in `folder`, what it is asked logged
 * there. Pyn's own voice (`ses dogal-ses kur`) is installed there by a marker file (`dogal-ses.json`); with it, the call
 * says a sentence it is given (`soyle`, logged as `soyle <dil> <text>`) as a tenth of a second of sound, then `soylendi`.
 */
const voiceStandIn = (folder) => String.raw`
import json, os, sys, time
folder = ${JSON.stringify(folder)}
args = sys.argv[1:]
natural = os.path.join(folder, 'dogal-ses.json')
pyn_voice = os.path.join(folder, 'pyn-sesi.txt')
def natural_status():
    on = os.path.exists(natural)
    return {'kurulu': on, 'diller': ['tr', 'en'] if on else [], 'indirme_mb': 415, 'ad': 'Supertonic 3', 'kaynak': 'Supertone Inc.',
            'lisans': 'OpenRAIL-M', 'lisans_adresi': 'https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE',
            'ses': open(pyn_voice, encoding='utf-8').read() if os.path.exists(pyn_voice) else 'kadin', 'sesler': ['kadin', 'erkek']}
with open(os.path.join(folder, 'istenen.log'), 'a', encoding='utf-8') as log:
    log.write(' '.join(args) + '\n')
kept = os.path.join(folder, 'komutlar.json')
commands = json.load(open(kept, encoding='utf-8')) if os.path.exists(kept) else {
    'kaydet': ['kaydet'], 'sil': ['sil', 'temizle', 'hepsini sil'], 'kelime_sil': ['son kelimeyi sil'],
    'cumle_sil': ['son cümleyi sil'], 'iptal': ['iptal', 'vazgeç']}
if args[:2] == ['ses', 'ayar'] and '--komutlar' in args:
    commands.update(json.loads(args[args.index('--komutlar') + 1]))
    json.dump(commands, open(kept, 'w', encoding='utf-8'))
said = os.path.join(folder, 'soz.txt')
if args[:2] == ['ses', 'ayar'] and '--uyandirma-sozu' in args:
    open(said, 'w', encoding='utf-8').write(args[args.index('--uyandirma-sozu') + 1])
if args[:2] == ['ses', 'ayar'] and '--pyn-sesi' in args:
    open(pyn_voice, 'w', encoding='utf-8').write(args[args.index('--pyn-sesi') + 1])
phrase = open(said, encoding='utf-8').read() if os.path.exists(said) else 'pyn not al'
if args[:2] == ['yakala', 'durum']:
    print(json.dumps({'status': 'tamam', 'kurulu': True}))
elif args[:3] == ['ses', 'dogal-ses', 'kur']:
    for step in ['İnternet bağlantısı denetleniyor…', 'Supertonic 3 sesi indiriliyor (yaklaşık 399 MB)…', 'Ses deneniyor…',
                 '  tr: 1,6 saniyelik söz 0,05 saniyede hazırlandı']:
        print(json.dumps({'adim': step.strip()}, ensure_ascii=False), flush=True)
        time.sleep(0.4)
    open(natural, 'w', encoding='utf-8').write('{"tamam": true}')
    print(json.dumps({'status': 'kuruldu', 'klasor': folder, 'diller': ['tr', 'en']}, ensure_ascii=False))
elif args[:3] == ['ses', 'dogal-ses', 'kaldir']:
    there = os.path.exists(natural)
    if there:
        os.remove(natural)
    print(json.dumps({'status': 'kaldirildi' if there else 'zaten-yok'}))
elif args[:2] == ['ses', 'sohbet']:
    # The voice call (the helper's converse): warm at once; once a second of the app's sound has come while it
    # listens, it says it heard "merhaba sesli". What it is sent is logged in sohbet.log: commands, and the sound.
    def say(**event):
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + '\n')
        sys.stdout.flush()
    talk = open(os.path.join(folder, 'sohbet.log'), 'a', encoding='utf-8')
    say(olay='yukleniyor')
    say(olay='hazir', aciklama='small (işlemci)', mikrofon=None, **({'konusur': ['tr', 'en']} if os.path.exists(natural) else {}))
    listening, heard, told = False, 0, False
    for line in sys.stdin:
        try:
            word = json.loads(line)
        except ValueError:
            continue
        if isinstance(word.get('soyle'), str):
            talk.write('soyle %s %s\n' % (word.get('dil'), word['soyle']))
            talk.flush()
            say(olay='ses_parcasi', no=word.get('no'), hz=44100, ses='AAAA' * 2940)
            say(olay='soylendi', no=word.get('no'))
            continue
        if 'ses' in word:
            if listening:
                heard += 1
                if heard == 1:
                    talk.write('ses\n')
                    talk.flush()
                if heard >= 33 and not told:
                    told = True
                    say(olay='seviye', deger=0.5, konusma=True)
                    say(olay='duydu', tur=1)
                    say(olay='metin', metin='merhaba sesli', tur=1, devam=False)
            continue
        talk.write(str(word.get('komut')) + '\n')
        talk.flush()
        if word.get('komut') == 'dinle':
            listening, heard = True, 0
            say(olay='dinliyor')
        elif word.get('komut') == 'dur':
            listening = False
        elif word.get('komut') == 'kapat':
            break
    talk.write('bitti\n')
    talk.close()
elif args[:2] == ['ses', 'deneme']:
    # "Sesi dene" (the helper's rehearse): each thing tried is answered at once; what it is sent goes to deneme.log.
    def say(**event):
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + '\n')
        sys.stdout.flush()
    tried = open(os.path.join(folder, 'deneme.log'), 'a', encoding='utf-8')
    learnt = os.path.join(folder, 'ogretildi')
    say(olay='yukleniyor', mikrofon=None)
    say(olay='hazir', soz=True, ogretildi=1790000000 if os.path.exists(learnt) else None)
    say(olay='yazar', aciklama='small (işlemci)')
    heard = 0
    for line in sys.stdin:
        word = json.loads(line)
        if 'ses' in word:
            heard += 1
            if heard == 1:
                tried.write('ses\n')
            if heard % 5 == 0:
                say(olay='seviye', deger=0.6)
            continue
        name = word.get('komut')
        tried.write(str(name) + '\n')
        tried.flush()
        if name in ('soz', 'yaz', 'ogren', 'siradan', 'dur'):
            say(olay='dinliyor', ne=None if name == 'dur' else name)
        if name == 'soz':
            say(olay='soz', puan=0.97, acar=True, sn=0.7)
            say(olay='soz', puan=0.41, acar=False, sn=0.7)
        elif name == 'ogren':
            for number in range(1, 7):
                say(olay='ornek', no=number, gerek=6, acar=number > 4)
        elif name == 'siradan':
            say(olay='siradan', sn=12.0, gerek=12.0)
            open(learnt, 'w').close()
            say(olay='ogrendi', once=2, sonra=6, kac=6, kaydedildi=True, ogretildi=1790000000)
        elif name == 'yaz':
            say(olay='yaziliyor')
            say(olay='metin', metin='Yarın toplantı var.')
        elif name == 'kapat':
            break
    tried.write('bitti\n')
    tried.close()
elif args[:2] == ['ses', 'toplanti']:
    # A meeting (the helper's meet): a line of the person's once a second of their sound has come; over, it ends.
    def say(**event):
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + '\n')
        sys.stdout.flush()
    say(olay='yukleniyor', mikrofon=None)
    say(olay='hazir', aciklama='small (işlemci)')
    heard = 0
    for line in sys.stdin:
        word = json.loads(line)
        if 'ses' in word:
            heard += 1
            if heard == 33:
                say(olay='metin', no=1, kim=word['kim'], bas=0.2, son=1.0, metin='Açılış beş ocakta kalsın.')
        elif word.get('komut') == 'bitir':
            say(olay='bitti')
            break
        elif word.get('komut') == 'kapat':
            break
elif args[:1] == ['toplanti']:
    # The note is the engine's own (template/.claude/scripts/beyin_v3_toplanti.py).
    from pathlib import Path
    sys.dont_write_bytecode = True
    sys.path.insert(0, ${JSON.stringify(path.resolve('..', 'template', '.claude', 'scripts'))})
    import beyin_v3_toplanti
    sys.exit(beyin_v3_toplanti.main(args[1:], vault=Path(__file__).resolve().parent, state=Path(folder) / 'durum'))
elif args[:1] == ['ses']:
    print(json.dumps({'kurulu': True, 'acik': True, 'uyandirma': False, 'otomatik_dinle': True, 'motor': 'vulkan',
                      'model': 'large-v3-turbo (ekran kartı, Vulkan)', 'komutlar': commands, 'adla_kaydet': ['gönder', 'tamam'], 'uyandirma_sozu': phrase,
                      'sohbet': True, 'toplanti': True, 'deneme': True, 'ogretildi': 1790000000 if os.path.exists(os.path.join(folder, 'ogretildi')) else None,
                      'dogal_ses': natural_status()}, ensure_ascii=False))
else:
    print('bilinmeyen komut', file=sys.stderr)
    sys.exit(2)
`;

/** Whether a picture of the brand's (tema/ananas/marka, scripts/marka_uret.py) is drawn: loaded, not a broken image's empty box. */
const drawn = (selector) =>
  page
    .waitForFunction((one) => [...document.querySelectorAll(one)].some((img) => img.complete && img.naturalWidth > 0), selector, { timeout: 10_000 })
    .then(() => true, () => false);

console.log('\nFirst opening');
check('a first run opens on the first-run screen, Pyn asking how to address the person', await shownSoon(page.locator('[data-onboarding-step="name"]'), 30_000));
const seenSitting = await drawn('[data-onboarding-pyn="sitting"]');
check(
  'in Turkish, unless chosen otherwise, cased as Turkish',
  (await page.locator('[data-onboarding-next]').textContent())?.trim() === 'Devam' && (await page.evaluate(() => document.documentElement.lang)) === 'tr',
);
await shoot('01-welcome-tr.png');
await page.locator('[data-language="en"]').click();
check(
  'English is one choice away, and the choice is kept by the main process',
  (await shownSoon(page.getByRole('button', { name: 'Next' }))) &&
    (await page.evaluate(() => document.documentElement.lang)) === 'en' &&
    (await page.evaluate(() => window.cortex.bootstrap())).settings.language === 'en',
);

console.log('\nThe window');
const windowAlone = await page.evaluate(async () => {
  const fetched = await fetch('https://example.com/').then(() => 'reached', () => 'blocked');
  const image = await new Promise((done) => {
    const img = new Image();
    img.onload = () => done('loaded');
    img.onerror = () => done('blocked');
    img.src = 'https://example.com/pixel.png';
  });
  return { node: typeof require + typeof process, bridge: Object.keys(window.cortex).sort(), fetched, image, opened: window.open('https://example.com/') === null };
});
check('the page has no node in it, and only the bridge', windowAlone.node === 'undefinedundefined' && windowAlone.bridge.join(',') === 'bootstrap,browserLink,browserPanel,chat,dailyWork,github,hermes,mcp,meeting,notes,office,on,projects,rehearsal,settings,setup,tailnet,telegram,update,vault,vaultSync,voiceCall');
check('it reaches nothing on the network: no request, no image', windowAlone.fetched === 'blocked' && windowAlone.image === 'blocked');
check('and opens no window of its own', windowAlone.opened && app.windows().length === 1);

console.log('\nThe vault');
// The system's dialog answers with the vault for this run; the window names no folder.
// Documents is a folder of this run's own: the first run makes its vault there without a dialog (services/vault.ts).
const documentsDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-belgeler-'));
await app.evaluate(({ app: electronApp, dialog }, [dir, documents]) => {
  dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [dir] });
  electronApp.setPath('documents', documents);
}, [vaultDir, documentsDir]);
/*
  The first-run screen (src/onboarding/): the name first, then each thing to
  set up in turn, each skippable but the vault; nothing is installed here.
*/
const onward = async () => {
  const skip = page.locator('[data-onboarding-skip]');
  await ((await skip.count()) ? skip : page.locator('[data-onboarding-next]')).click();
};
await page.locator('[data-onboarding-name]').fill('Tolga');
check('a name alone is offered with Bey and Hanım', await shownSoon(page.locator('[data-onboarding-name-chip="Tolga Bey"]')));
await page.locator('[data-onboarding-name-chip="Tolga Bey"]').click();
await page.locator('[data-onboarding-next]').click();
check(
  'how to address the person is kept by the main process',
  await page.waitForFunction(async () => (await window.cortex.bootstrap()).settings.userName === 'Tolga Bey', null, { timeout: 5_000 }).then(() => true, () => false),
);
check('and the next step says it', (await shownSoon(page.locator('[data-onboarding-step="vault"]'))) && (await page.locator('[data-onboarding] h1').textContent())?.includes('Tolga Bey'));
check('the vault cannot be skipped', (await page.locator('[data-onboarding-skip]').count()) === 0);
check('a vault is made in Documents without a dialog', (await shownSoon(page.locator('[data-onboarding-ready]'))) && fs.existsSync(path.join(documentsDir, 'Cortex')));
// Another folder is a button away: the run's own vault chosen through the dialog, as before.
await page.locator('[data-onboarding-vault-change]').click();
check('a vault chosen there is said by its name', await page.waitForFunction(async (name) => (await window.cortex.vault.status()).vault?.name === name, path.basename(vaultDir), { timeout: 10_000 }).then(() => true, () => false));
await shoot('01b-onboarding-vault.png');
await page.locator('[data-onboarding-next]').click();
// Everything there is to install, ticked once (26 December: a step and a button each before, each waited for).
{
  const boxes = page.locator('[data-onboarding-step="setup"] [data-setup-part]');
  const offered = await shownSoon(boxes.first(), 60_000);
  const ticked = await boxes.evaluateAll((all) => all.map((box) => `${box.getAttribute('data-setup-part')}:${box.checked}`).join(' '));
  const expected = process.platform === 'win32' ? 'memory:true voice:true naturalVoice:true wake:true meaning:true' : 'memory:true meaning:true';
  check('then what there is to set up, all of it ticked in one list', offered && ticked === expected, ticked);
  await shoot('01c-onboarding-setup.png');
  await page.locator('[data-setup-part="memory"]').uncheck();
  check(
    'what needs the one unticked goes with it, and with nothing chosen there is nothing to start',
    (await page.locator('[data-setup-part]:checked').count()) === 0 && (await page.locator('[data-setup-plan-start]').isDisabled()),
  );
}
await onward();
check('then the AI tools', await shownSoon(page.locator('[data-onboarding-step="tools"]')));
{
  const kept = await shownSoon(page.locator('[data-onboarding-tool="claude"] [data-onboarding-tool-state="onboarding.tools.kept"]'));
  // Signing in opens the tool's own console window: offered on Windows only (electron/services/auth.ts, canLogin).
  const again = (await page.locator('[data-onboarding-tool="claude"] [data-onboarding-tool-login]').count()) === (process.platform === 'win32' ? 1 : 0);
  // A model server asked just now, its model loaded, is what counts as ready without a sign-in.
  const serving = await shownSoon(page.locator('[data-onboarding-tool="lmstudio"] [data-onboarding-tool-state="onboarding.tools.serving"]'));
  check('a sign-in the tool keeps is not called ready: it may have run out, and signing in again is offered', kept && again && serving);
  if (!(kept && again && serving)) {
    // Which part, and what the rows said: a hidden window's picture can be an earlier frame.
    const rows = await page.locator('[data-onboarding-tool]').evaluateAll((items) =>
      items.map((li) => `${li.getAttribute('data-onboarding-tool')}: ${li.querySelector('[data-onboarding-tool-state]')?.getAttribute('data-onboarding-tool-state')}${li.querySelector('[data-onboarding-tool-login]') ? ' + sign-in' : ''}`),
    );
    console.log(`       kept ${kept}, sign-in offered as expected ${again}, serving ${serving}; rows: ${rows.join(' | ') || 'none'}`);
  }
}
if (process.platform === 'win32') {
  // Signed in from here while the window stays in front: no focus comes back to it, the console stays open.
  const codexRow = page.locator('[data-onboarding-tool="codex"]');
  const out = await shownSoon(codexRow.locator('[data-onboarding-tool-state="auth.status.out"]'));
  await codexRow.locator('[data-onboarding-tool-login="codex"]').click();
  const saysSigningIn = await shownSoon(codexRow.locator('[data-onboarding-tool-signing-in]'), 3_000);
  check(
    'a sign-in opened from the first run is said to be going on, and its end is shown without the console closed or the window left',
    out && saysSigningIn && (await shownSoon(codexRow.locator('[data-onboarding-tool-state="onboarding.tools.fresh"]'), 15_000)),
  );
}
await shoot('01c2-onboarding-tools.png');
await onward();
// The vault backed up on GitHub (src/ui/GithubConnect.tsx): an optional step last, skippable; here the engine was skipped,
// so it says that comes first, and nothing reaches GitHub from a run.
check(
  'then backing the vault up on GitHub, optional, after the engine it needs',
  (await shownSoon(page.locator('[data-onboarding-step="backup"]'))) && (await page.locator('[data-onboarding-backup]').textContent())?.includes('Pyn'),
);
await onward();
check(
  'the last step lists what was left, to be set up later from the settings',
  (await shownSoon(page.locator('[data-onboarding-step="done"]'))) && (await page.locator('[data-onboarding-summary="setup"]').textContent())?.includes('skipped'),
);
// The picture waits for them.
check('Pyn sits on the first step, the pineapple Pyn on the last, the logo beside the steps', (await drawn('[data-onboarding-pyn="pineapple"]')) && (await drawn('[data-onboarding] nav img')) && seenSitting);
await shoot('01d-onboarding-done.png');
await page.locator('[data-onboarding-finish]').click();
check('then Pyn opens, where the person talks to their AI', await shownSoon(page.locator('[data-chat-view]'), 15_000));
check('and the first-run screen is gone through for good', (await page.evaluate(() => window.cortex.bootstrap())).settings.onboarded === true);
await page.locator('[data-app-view="notes"]').click();
check('and the notes are one press away', await shownSoon(page.locator('[data-notes-view]'), 15_000));
check('the window is told the vault by its name', (await page.locator('[data-vault-name]').textContent())?.trim() === path.basename(vaultDir));
const indexNow = await page.evaluate(() => window.cortex.notes.index());
// The folder the vault is in, as written and as JSON writes it (a Windows path's backslashes doubled).
const around = [path.dirname(vaultDir), JSON.stringify(path.dirname(vaultDir)).slice(1, -1)];
const namesWhere = (text) => around.some((one) => text.includes(one));
check(
  'and never where it is: no absolute path in what it is sent, nor on the page',
  !namesWhere(JSON.stringify(indexNow)) && !namesWhere(JSON.stringify(await page.evaluate(() => window.cortex.bootstrap()))) && !namesWhere(await page.evaluate(() => document.body.innerHTML)),
);

/*
  The notes screen (src/notes/, electron/services/vaultNotes.ts): the vault
  read and written as in Obsidian. Its reader reads the whole vault but what
  is hidden; what it writes is the person's press, over the version read.
*/
console.log('\nNotes');
/** Whether the disk comes to say something within a few seconds: a save happens a moment after the last key, not at once. */
const onDiskSoon = async (test, ms = 6_000) => {
  for (const end = Date.now() + ms; Date.now() < end; await new Promise((done) => setTimeout(done, 100))) if (test()) return true;
  return test();
};
const notesView = page.locator('[data-notes-view]');
check(
  'the tree is the vault as Obsidian shows it, hidden folders left out',
  (await shownSoon(notesView.locator('[data-tree-path="Notes"]'))) &&
    (await notesView.locator('[data-tree-path="🎯 100-Command-Center"]').count()) === 1 &&
    (await notesView.locator('[data-tree-path^=".hidden"], [data-tree-path^=".claude"], [data-tree-path^=".obsidian"], [data-tree-path^=".git"], [data-tree-path^=".agents"]').count()) === 0 &&
    !indexNow.notes.some((note) => note.path.split('/').some((part) => part.startsWith('.'))) &&
    !indexNow.folders.some((folder) => folder.split('/').some((part) => part.startsWith('.'))),
);
// The left column keeps its own buttons: the fold button once crossed into the tabs beside it (14 October).
const navBox = await notesView.locator('[data-notes-nav]').boundingBox();
const foldBox = await notesView.locator('[data-notes-nav-fold]').boundingBox();
check('the left column’s header holds its buttons inside it', Boolean(navBox && foldBox && foldBox.x + foldBox.width <= navBox.x + navBox.width + 0.5));
check(
  'and the window cannot read past the vault or into what is hidden',
  (await page.evaluate(() => window.cortex.notes.read('../outside.md').then(() => 'read', () => 'refused'))) === 'refused' &&
    (await page.evaluate(() => window.cortex.notes.read('.hidden/Secret.md').then(() => 'read', () => 'refused'))) === 'refused' &&
    (await page.evaluate(() => window.cortex.notes.read('.obsidian/workspace.json').then(() => 'read', () => 'refused'))) === 'refused',
);
check(
  "the home names Cortex's own places where the vault has them",
  (await shownSoon(notesView.locator('[data-notes-places]'))) && (await notesView.locator('[data-notes-places] button', { hasText: 'Dashboard' }).count()) === 1,
);
await shoot('02-notes-home.png');
await notesView.locator('[data-tree-path="Notes"]').click();
await notesView.locator('[data-tree-path="Notes/Plan.md"]').click();
const reader = notesView.locator('[data-note-reader]');
check(
  'a note is read with its properties, its wiki links, the one not written yet marked, and its callout',
  (await shownSoon(reader.locator('[data-note-tag="plan"]'))) &&
    (await reader.locator('[data-note-link="Health"]:not([data-missing])').count()) === 1 &&
    (await reader.locator('[data-note-link="Missing note"][data-missing]').count()) === 1 &&
    (await reader.locator('[data-callout="warning"]').count()) === 1,
);
check('what links to it is beside it', await shownSoon(notesView.locator('[data-backlinks] [data-side-link="Notes/Ideas.md"]')));
await reader.locator('[data-note-link="Health"]').hover();
check('a link hovered shows the note it finds, over the page', await shownSoon(page.locator('[data-note-peek="Personal/Health.md"]')));
await page.mouse.move(2, 400);
await shoot('03-note-read.png');
await reader.locator('[data-task-line]').first().click();
check('a task ticked in the reading view is ticked in the file', await onDiskSoon(() => /- \[x\] first task/.test(fs.readFileSync(vaultNote('Notes/Plan.md'), 'utf8'))));
await notesView.locator('[data-note-mode="edit"]').click();
await notesView.locator('.cm-content').click();
await page.keyboard.press('Control+End');
await page.keyboard.type('\nWritten here.');
check(
  'what is written is saved a moment after the last key, through the reader, into the file',
  await onDiskSoon(() => fs.readFileSync(vaultNote('Notes/Plan.md'), 'utf8').endsWith('Written here.')),
);
check('and leaves no temporary behind', !fs.readdirSync(vaultNote('Notes')).some((name) => name.endsWith('.tmp')));
await page.waitForFunction(() => document.querySelector('[data-note-saving]')?.getAttribute('data-note-saving') === 'saved', null, { timeout: 5_000 }).catch(() => undefined);
await page.keyboard.type(' And more.');
fs.writeFileSync(vaultNote('Notes/Plan.md'), '# Plan\n\nObsidian wrote this meanwhile.\n');
await page.waitForTimeout(2_500);
check(
  'a note changed on disk while it is being written is not written over, and the screen says so',
  fs.readFileSync(vaultNote('Notes/Plan.md'), 'utf8') === '# Plan\n\nObsidian wrote this meanwhile.\n' &&
    (await notesView.locator('[data-note-banner="conflict"], [data-note-banner="changed"]').count()) === 1,
);
await shoot('04-conflict.png');
const takeDisk = notesView.locator('[data-note-take-disk]');
if (await takeDisk.count()) await takeDisk.click();
else await notesView.locator('[data-note-banner="changed"] button').click();
await page.waitForTimeout(500);
check(
  'and the version on disk can be taken',
  (await notesView.locator('[data-note-banner]').count()) === 0 && ((await notesView.locator('.cm-content').textContent()) ?? '').includes('Obsidian wrote this meanwhile.'),
);
fs.writeFileSync(vaultNote('Notes/Plan.md'), '---\ntags: [plan]\n---\n# Plan\n\nSee [[Health]].\n\n> [!warning] Careful\n> The body.\n');
await page.evaluate(() => window.dispatchEvent(new Event('focus')));
await page.waitForTimeout(800);
check(
  'writing is live preview: the lines away from the cursor are drawn, a callout as a callout',
  (await notesView.locator('.cm-line.cm-lp-callout').count()) === 2 && (await notesView.locator('.cm-editor').count()) === 1,
);
await shoot('05-note-edit.png');
await notesView.locator('[data-note-mode="read"]').click();
await notesView.locator('[data-note-title]').fill('Master plan');
await notesView.locator('[data-note-title]').press('Enter');
await page.waitForFunction(() => document.querySelector('[data-note-pane]')?.getAttribute('data-note-pane') === 'Notes/Master plan.md', null, { timeout: 5_000 }).catch(() => undefined);
check(
  'renamed by its title, every link to it follows, with its heading and its alias',
  fs.existsSync(vaultNote('Notes/Master plan.md')) &&
    !fs.existsSync(vaultNote('Notes/Plan.md')) &&
    fs.readFileSync(vaultNote('Notes/Ideas.md'), 'utf8') === '# Ideas\n\nThe plan is here: [[Master plan#Plan|the plan]]. #idea\n',
);
await notesView.locator('[data-tree-path="Latin1.md"]').click();
check('bytes that are not UTF-8 are shown and not saved', await shownSoon(notesView.locator('[data-note-banner="read-only"]')));
await notesView.locator('[data-tree-path="receipts"]').click();
const receiptRow = notesView.locator(`[data-tree-path="${receipt}"]`);
check('a receipt is shown by its event_id, not by the hash its file is named by', (await shownSoon(receiptRow)) && (await receiptRow.textContent())?.trim() === 'cortex-ad-karari-20261013');
await receiptRow.click();
check(
  'and is read, not written: the screen says Cortex keeps it',
  (await shownSoon(notesView.locator(`[data-note-pane="${receipt}"] [data-note-banner="read-only"]`))) &&
    (await notesView.locator('[data-note-crumbs]').textContent())?.includes('cortex-ad-karari-20261013') &&
    fs.readFileSync(vaultNote(receipt), 'utf8') === receiptBefore,
);
await shoot('07-receipt.png');

/*
  Nothing typed is lost (src/notes/NotePane.tsx). The main process's handlers
  are slowed or counted for these checks through Electron's own table of them
  (`ipcMain._invokeHandlers`, an internal: a check that cannot reach it fails,
  it does not pass by not running).
*/
const holdChannel = (channel, delay = 0) =>
  app.evaluate(
    ({ ipcMain }, { channel, delay }) => {
      const table = ipcMain._invokeHandlers;
      if (!(table instanceof Map) || !table.has(channel)) return false;
      globalThis.cortexHeld ??= {};
      globalThis.cortexCalls ??= {};
      const original = globalThis.cortexHeld[channel] ?? table.get(channel);
      globalThis.cortexHeld[channel] = original;
      globalThis.cortexCalls[channel] = 0;
      table.set(channel, async (...args) => {
        globalThis.cortexCalls[channel] += 1;
        if (delay) await new Promise((done) => setTimeout(done, delay));
        return original(...args);
      });
      return true;
    },
    { channel, delay },
  );
const releaseChannel = (channel) =>
  app.evaluate(({ ipcMain }, channel) => {
    const original = globalThis.cortexHeld?.[channel];
    if (original) ipcMain._invokeHandlers.set(channel, original);
    delete globalThis.cortexHeld?.[channel];
  }, channel);
const callsOf = (channel) => app.evaluate((_electron, channel) => globalThis.cortexCalls?.[channel] ?? 0, channel);
/** A note opened by its name with Ctrl+O, as the person would. */
const openNote = async (name, at) => {
  // Twice at most: on a loaded runner the switcher offered the note after the 5 s waited for it, Enter chose nothing, and
  // the switcher left over the page made the next click time out after 30 s (Windows CI and this server, 5 November).
  for (let attempt = 0; attempt < 2; attempt += 1) {
    await page.keyboard.press('Control+o');
    await notesView.locator('[data-notes-switcher-input]').fill(name);
    // Enter once the note is the one offered first: pressed before, it chose nothing and left the switcher over the page.
    if (await shownSoon(notesView.locator(`[data-switch-at="0"][data-switch-path="${at}"]`), 15_000)) {
      await page.keyboard.press('Enter');
      return shownSoon(notesView.locator(`[data-note-pane="${at}"]`));
    }
    // Not offered: the switcher is closed, so a failure is this check's own and not the next click's.
    await page.keyboard.press('Escape');
  }
  return false;
};
/** The note in front, written in at its end. */
const writeAtEnd = async (text, delay = 0) => {
  if ((await notesView.locator('[data-note-mode="edit"]').getAttribute('aria-pressed')) !== 'true') await notesView.locator('[data-note-mode="edit"]').click();
  await notesView.locator('.cm-content').click();
  await page.keyboard.press('Control+End');
  await page.keyboard.type(text, { delay });
};
const savingIs = (state, timeout = 10_000) =>
  page.waitForFunction((state) => document.querySelector('[data-note-saving]')?.getAttribute('data-note-saving') === state, state, { timeout }).then(() => true, () => false);
const clearToasts = async () => {
  for (let left = await page.locator('[data-toast-close]').count(); left > 0; left = await page.locator('[data-toast-close]').count()) await page.locator('[data-toast-close]').first().click();
};
const draft = (name) => vaultNote(`Drafts/${name}`);
const keptAside = (title) => fs.readdirSync(vaultNote('Drafts')).find((name) => new RegExp(`^${title} \\((conflict|çakışma) \\d{4}-\\d\\d-\\d\\d \\d\\d\\.\\d\\d\\)\\.md$`).test(name));

// The list drawn under a pointer that rests does not take the choice from the best match; the pointer moved does.
await page.keyboard.press('Control+o');
const secondRow = await notesView.locator('[data-switch-at="1"]').boundingBox();
await page.keyboard.press('Escape');
await page.mouse.move(secondRow.x + 60, secondRow.y + secondRow.height / 2);
await page.keyboard.press('Control+o');
await notesView.locator('[data-switch-at="1"]').waitFor();
await page.waitForTimeout(400);
const chosenRow = () => notesView.locator('[data-switch-chosen]').first().getAttribute('data-switch-at');
const restingChose = await chosenRow();
await page.mouse.move(secondRow.x + 64, secondRow.y + secondRow.height / 2, { steps: 2 });
const movedChose = await chosenRow();
await page.keyboard.press('Escape');
await page.mouse.move(4, 4);
check('in the quick switcher Enter is the best match’s while the pointer rests over the list, and the pointer’s once it is moved', restingChose === '0' && movedChose === '1', `${restingChose}, ${movedChose}`);

// Typed just after a save, while the index is still built again with the time before it (desktop-ui-1).
await openNote('E2E Race', 'Drafts/E2E Race.md');
const held = (await holdChannel('notes:index', 900)) && (await holdChannel('notes:read'));
check('the main process’s handlers can be slowed and counted for the checks below', held);
await writeAtEnd(' one');
await onDiskSoon(() => fs.readFileSync(draft('E2E Race.md'), 'utf8') === '# Race\n\nStart one');
const readsBefore = await callsOf('notes:read');
await page.keyboard.type(' two three', { delay: 30 });
const raced = await onDiskSoon(() => fs.readFileSync(draft('E2E Race.md'), 'utf8') === '# Race\n\nStart one two three', 8_000);
await savingIs('saved');
check(
  'what is typed right after a save, while the vault is read again, all reaches the disk: the note is not read again over it, and nothing says it changed',
  raced &&
    (await callsOf('notes:read')) - readsBefore <= 1 &&
    (await notesView.locator('[data-note-banner]').count()) === 0 &&
    ((await notesView.locator('.cm-content').textContent()) ?? '').endsWith('Start one two three'),
);
await releaseChannel('notes:index');
await releaseChannel('notes:read');
fs.writeFileSync(draft('E2E Race.md'), '# Race\n\nFrom outside.');
await page.evaluate(() => window.dispatchEvent(new Event('focus')));
check(
  'and a note written elsewhere, with nothing unsaved here, is still read again',
  await page.waitForFunction(() => document.querySelector('.cm-content')?.textContent?.includes('From outside.'), null, { timeout: 8_000 }).then(() => true, () => false),
);

// Typed while a slow save is running: saved once it ends (desktop-ui-5).
await openNote('E2E Slow', 'Drafts/E2E Slow.md');
await holdChannel('notes:save', 1_500);
await writeAtEnd(' a');
const wasSaving = await savingIs('saving', 5_000);
await page.keyboard.type(' b');
const slowSaved = await onDiskSoon(() => fs.readFileSync(draft('E2E Slow.md'), 'utf8') === '# Slow\n\nStart a b', 12_000);
check(
  'what is typed while a slow save runs is saved after it, with nothing more typed',
  wasSaving && slowSaved && (await savingIs('saved')) && (await notesView.locator('[data-note-banner]').count()) === 0,
);
await releaseChannel('notes:save');

// The window left: saved at once, not a second after the last key (desktop-ui-8).
await writeAtEnd(' c');
const blurred = await page.evaluate(() => {
  const label = document.querySelector('[data-note-saving]');
  const typed = performance.now();
  return new Promise((done) => {
    const seen = new MutationObserver(() => {
      if (label?.getAttribute('data-note-saving') !== 'saving') return;
      seen.disconnect();
      done(performance.now() - typed);
    });
    if (label) seen.observe(label, { attributes: true });
    window.dispatchEvent(new Event('blur'));
    setTimeout(() => done(Infinity), 3_000);
  });
});
check(
  'the window left saves the note at once',
  blurred < 500 && (await onDiskSoon(() => fs.readFileSync(draft('E2E Slow.md'), 'utf8') === '# Slow\n\nStart a b c')),
);

// Left while it says it changed on disk: what was typed is kept beside it, and said (desktop-ui-3).
await openNote('E2E Kept', 'Drafts/E2E Kept.md');
await writeAtEnd(' mine');
fs.writeFileSync(draft('E2E Kept.md'), '# Kept\n\nfrom outside');
const inConflict = await shownSoon(notesView.locator('[data-note-banner="conflict"]'));
await openNote('E2E Race', 'Drafts/E2E Race.md');
const keptToast = page.locator('[data-toast="info"]', { hasText: 'kept in a note of its own' });
check(
  'a note left while it is in conflict keeps what was typed in a note beside it, and says which',
  inConflict &&
    (await onDiskSoon(() => Boolean(keptAside('E2E Kept')))) &&
    fs.readFileSync(draft(keptAside('E2E Kept')), 'utf8') === '# Kept\n\nbase mine' &&
    fs.readFileSync(draft('E2E Kept.md'), 'utf8') === '# Kept\n\nfrom outside' &&
    (await shownSoon(keptToast)),
);
check('a toast’s close button is named, for a screen reader', await shownSoon(keptToast.locator('[data-toast-close][aria-label="Close"]'), 3_000));
await shoot('04b-kept-aside.png');
await clearToasts();

// Gone from where it was while something was unsaved in it: kept beside where it was.
await openNote('E2E Gone', 'Drafts/E2E Gone.md');
await writeAtEnd(' kept');
fs.rmSync(draft('E2E Gone.md'));
await page.evaluate(() => window.dispatchEvent(new Event('focus')));
check(
  'a note taken away while something in it is unsaved keeps that in a note where it was',
  (await onDiskSoon(() => Boolean(keptAside('E2E Gone')))) && fs.readFileSync(draft(keptAside('E2E Gone')), 'utf8') === '# Gone\n\nbase kept',
);
await shownSoon(page.locator('[data-toast="info"]', { hasText: 'kept in a note of its own' }));
await clearToasts();

// Deleted a moment after the last key: the bin has what was typed, and nothing fails after.
await openNote('E2E Binned', 'Drafts/E2E Binned.md');
await writeAtEnd(' last');
await notesView.locator('[data-note-pane="Drafts/E2E Binned.md"] button[aria-label="More"]').click();
await page.getByRole('menuitem', { name: 'Move to trash' }).click();
const binned = () => (fs.existsSync(vaultNote('.trash')) ? fs.readdirSync(vaultNote('.trash')).find((name) => name.startsWith('E2E Binned')) : undefined);
check(
  'a note deleted a moment after the last key goes to the bin with what was typed, and nothing says a save failed',
  (await onDiskSoon(() => Boolean(binned()) && !fs.existsSync(draft('E2E Binned.md')))) &&
    fs.readFileSync(vaultNote(`.trash/${binned()}`), 'utf8') === '# Binned\n\nbase last' &&
    (await shownSoon(page.locator('[data-toast="success"]', { hasText: 'in the trash' }))) &&
    (await page.locator('[data-toast="error"]').count()) === 0,
);
// Taken back, so the bin is as the checks further on expect it: empty but for what they put in it.
await page.locator('[data-toast="success"]', { hasText: 'in the trash' }).locator('[data-toast-action]').click();
await onDiskSoon(() => fs.existsSync(draft('E2E Binned.md')));
await clearToasts();

// A note written on Windows, with \r\n: opened to write in, it is not saved; written in, it keeps them (desktop-ui-6).
await holdChannel('notes:save');
await openNote('E2E Windows', 'Drafts/E2E Windows.md');
await notesView.locator('.cm-content').waitFor();
const openedQuiet = await page.evaluate(
  () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(document.querySelector('[data-note-saving]')?.getAttribute('data-note-saving'))))),
);
check(
  'a Windows note opened to write in is not saved, nor said unsaved',
  openedQuiet === 'saved' && (await callsOf('notes:save')) === 0 && fs.readFileSync(draft('E2E Windows.md'), 'utf8') === '# Windows\r\n\r\n- [ ] task\r\nline',
);
check('its task box is named in the window’s language', await shownSoon(notesView.locator('.cm-lp-task[aria-label="To do"]'), 3_000));
await writeAtEnd('!');
check(
  'and written in, it is saved with \\r\\n on every line still',
  await onDiskSoon(() => fs.readFileSync(draft('E2E Windows.md'), 'utf8') === '# Windows\r\n\r\n- [ ] task\r\nline!'),
);
const savesBefore = await callsOf('notes:save');
await openNote('E2E Mixed', 'Drafts/E2E Mixed.md');
await notesView.locator('.cm-content').waitFor();
const mixedQuiet = await page.evaluate(
  () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(document.querySelector('[data-note-saving]')?.getAttribute('data-note-saving'))))),
);
check(
  'a note with both kinds of line break is left as it is until written in',
  mixedQuiet === 'saved' && (await callsOf('notes:save')) === savesBefore && fs.readFileSync(draft('E2E Mixed.md'), 'utf8') === 'one\r\ntwo\nthree\n',
);
await releaseChannel('notes:save');

// A name with a dotted or dotless I is the same name in the switcher and in an embed (desktop-ui-12).
await page.keyboard.press('Control+o');
await notesView.locator('[data-notes-switcher-input]').fill('istanbul gezisi');
check(
  'Ctrl+O does not offer to make a note the vault has under a dotted İ',
  (await shownSoon(notesView.locator('[data-switch-at="0"]', { hasText: 'İstanbul Gezisi' }))) && (await notesView.locator('[data-switch-make]').count()) === 0,
);
await page.keyboard.press('Escape');
await openNote('E2E Embeds', 'Drafts/E2E Embeds.md');
await notesView.locator('[data-note-mode="read"]').click();
check(
  'and an embed finds the heading a link finds, Işık by ışık',
  await shownSoon(notesView.locator('[data-note-embed="Drafts/İstanbul Gezisi.md"]', { hasText: 'Gün ışığı.' })),
);
const menuRoles = await app.evaluate(({ Menu }) => {
  const roles = [];
  const walk = (items) => {
    for (const item of items) {
      roles.push(String(item.role ?? '').toLowerCase());
      if (item.submenu) walk(item.submenu.items);
    }
  };
  walk(Menu.getApplicationMenu()?.items ?? []);
  return roles;
});
check('the page cannot be reloaded from the menu, where a reload drops what a note holds unsaved', menuRoles.includes('zoomin') && !menuRoles.includes('reload') && !menuRoles.includes('forcereload'));
// The folder these notes are in closed again, as the tree was: the drag further on reaches its folder without scrolling.
if ((await notesView.locator('[data-tree-path="Drafts"]').getAttribute('aria-expanded')) === 'true') await notesView.locator('[data-tree-path="Drafts"]').click();
/*
  The settings (src/ui/SettingsDialog.tsx): what is not a note or what a note
  shows is out of the tree until every kind is asked for, and a name's leading
  emoji is left out of what is shown unless asked for; the disk is not touched.
*/
const commandCenter = notesView.locator('[data-tree-path="🎯 100-Command-Center"]');
check(
  'scripts, JSON and text files are out of the tree, and names are shown without the emoji they start with',
  (await notesView.locator('[data-tree-path="Notes/settings.json"]').count()) === 0 && (await commandCenter.textContent())?.trim() === '100-Command-Center',
);
await page.locator('[data-settings-open]').click();
check('the gear in the top bar opens the settings', await shownSoon(page.locator('[data-settings]')));
check('its close button is named, for a screen reader', (await page.locator('[role="dialog"] header button[aria-label="Close"]').count()) === 1);
check(
  'Cortex stays at the bottom right when the window is closed, unless told otherwise',
  (await page.locator('[data-settings-background]').getAttribute('aria-checked')) === 'true',
);
/*
  Cortex set up from the app (src/ui/SetupSections.tsx): this vault, a copy of
  the template, has no engine; the settings offer the one the app came with,
  and voice typing waits for it. Nothing is installed by the run.
*/
await settingsPart('cortex');
check(
  'a vault without Cortex’s memory is offered it, from the package the app came with (or told Python is needed)',
  (await shownSoon(page.locator('[data-settings-section="cortex"] [data-setup-note="none"], [data-settings-section="cortex"] [data-setup-note="no-python"]'))) &&
    ((await page.locator('[data-setup-note="no-python"]').count()) === 1 || (await page.locator('[data-setup-engine]').count()) === 1),
);
check(
  'opening a vault binds its engine to where the vault is now; this one has none, so nothing is done or said',
  (await page.evaluate(() => window.cortex.setup.settle())) === null && (await page.locator('[data-toast="error"]').count()) === 0,
);
if (process.platform === 'win32') await settingsPart('voice');
check(
  'and voice typing waits for the memory',
  process.platform !== 'win32' || (await shownSoon(page.locator('[data-settings-section="voice"] [data-setup-note="needs-engine"]'))),
);
check('and Telegram is not offered before there is a memory to write into', (await page.locator('[data-settings-section="telegram"]').count()) === 0);
check('nor has a part with nothing in it a name down the side', (await page.locator('[data-settings-go="telegram"]').count()) === 0 && (await page.locator('[data-settings-go="voice"]').count()) === (process.platform === 'win32' ? 1 : 0));
await settingsPart('general');
await page.waitForTimeout(400);
await shoot('07b-settings.png');
await page.locator('[data-settings-all-files]').click();
check('a setting changed says it was kept', await shownSoon(page.locator('[data-settings-saved="shown"]'), 3_000));
// A name being typed gets a Kaydet button beside it, gone once the field says what is kept.
await page.locator('[data-settings-name]').fill('Tolga');
check('a name being typed gets a save button', await shownSoon(page.locator('[data-settings-name-save]'), 3_000));
await page.locator('[data-settings-name]').fill('Tolga Bey');
check('and none once it is what is kept', (await page.locator('[data-settings-name-save]').count()) === 0);
await page.locator('[data-settings-name-icons]').click();
check(
  'a setting changed is kept by the main process at once',
  await page.waitForFunction(async () => {
    const { settings } = await window.cortex.bootstrap();
    return settings.allFiles && settings.nameIcons;
  }, null, { timeout: 5_000 }).then(() => true, () => false),
);
await page.keyboard.press('Escape');
check(
  'and the tree follows it: every kind of file, the names as they are on disk',
  (await shownSoon(notesView.locator('[data-tree-path="Notes/settings.json"]'))) && (await commandCenter.textContent())?.trim() === '🎯 100-Command-Center' && fs.existsSync(vaultNote('🎯 100-Command-Center')),
);
await page.keyboard.press('Control+,');
check('Ctrl+, opens them too', await shownSoon(page.locator('[data-settings]')));
await settingsPart('server');
// Settings › Eşitleme (src/ui/ServerSection.tsx): a vault that is no git repository is not offered the sync switch; GitHub's
// button is, which makes it one (src/ui/GithubConnect.tsx). Nothing reaches GitHub from a run: CORTEX_TEST_GITHUB answers.
check(
  'the server section offers no switch for a vault that is no git repository, and offers to connect it to GitHub',
  (await shownSoon(page.locator('[data-github-start]'))) && (await page.locator('[data-server-sync]').count()) === 0 &&
    (await page.locator('[data-server-pyn]').count()) === 1,
);
// Its code: pressing the button puts it on the clipboard. It said so and did not, for the page's own clipboard call is one
// of the permissions the window is refused (until 23 December). Asked by the app's own code of a stand-in that answers:
// with the answer made here instead, nobody saw that the app cancelled its own request (1.0.56 to 1.0.77).
await app.evaluate(({ clipboard }) => void (globalThis.cortexClipboard = clipboard.readText()));
await page.locator('[data-github-start]').click();
const codeShown = await shownSoon(page.locator('[data-github-code]', { hasText: 'WDJB-MJHT' }));
check('GitHub is asked for a code by the app itself, and the window’s own ban on the network does not stop it', codeShown && githubAsked[0]?.startsWith('POST /login/device/code client_id='), JSON.stringify(githubAsked));
if (codeShown) await page.locator('[data-github-open]').click();
await page.waitForTimeout(300);
check('GitHub’s code is on the screen, and on the clipboard once its button is pressed', codeShown && (await app.evaluate(({ clipboard }) => clipboard.readText())) === 'WDJB-MJHT');
await page.evaluate(() => window.cortex.github.disconnect());
await app.evaluate(({ clipboard }) => clipboard.writeText(globalThis.cortexClipboard));
// "Kodla bağlan" (src/ui/ServerSection.tsx, electron/services/tailnet.ts): nothing paired, the code goes in a field that
// does not show it; a paste that is not a code is refused in one sentence, before any helper is downloaded or started,
// and the field is emptied - the code is not kept in the window either.
const pairBlock = page.locator('[data-server-pair]');
check(
  'the server section offers to connect with a code, nothing connected yet, in a field that hides what is pasted',
  (await shownSoon(pairBlock.locator('[data-pair-state="kapali"]'))) && (await pairBlock.locator('[data-pair-code]').getAttribute('type')) === 'password',
);
await pairBlock.locator('[data-pair-code]').fill('https://pyn.example.ts.net:8642');
await pairBlock.locator('[data-pair-connect]').click();
check(
  'a paste that is not a pairing code is refused in one sentence, and the field is emptied',
  (await shownSoon(pairBlock.locator('[data-server-note="pair-refused"]', { hasText: "This is not a Cortex pairing code. Get a new code from 'Add a computer' on the phone." }))) &&
    (await pairBlock.locator('[data-pair-code]').inputValue()) === '' &&
    (await pairBlock.locator('[data-pair-state="kapali"]').count()) === 1,
);
await settingsPart('general');
await page.locator('[data-settings-name-icons]').click();
await page.keyboard.press('Escape');
check('and the emoji go again', await page.waitForFunction(() => document.querySelector('[data-tree-path="🎯 100-Command-Center"]')?.textContent?.trim() === '100-Command-Center', null, { timeout: 5_000 }).then(() => true, () => false));
/*
  Settings › "Yapay zeka araçlarına bağla" (src/ui/McpSection.tsx): a vault without Cortex's memory is told to set it
  up first and given no line. With an engine that has the gate - a stamp of 1.0.58, the template bringing the gate's
  module - and a Python, each tool's line names this vault's beyin.py, and Claude Code's stand-in, once the person said
  yes and not before, is given `claude mcp add` with it; said added only once its `mcp get` shows it.
*/
await page.keyboard.press('Control+,');
const mcpSection = page.locator('[data-settings-section="mcp"]');
await settingsPart('ai');
check(
  'the AI tools section tells a vault without Cortex’s memory to set it up first, with no line to copy',
  (await shownSoon(mcpSection.locator('[data-mcp-note="engine"]'))) && (await mcpSection.locator('[data-mcp-line]').count()) === 0,
);
await page.keyboard.press('Escape');
if ((await page.evaluate(() => window.cortex.setup.status())).python) {
  // An engine that only says its version: anything run with it ends at once (Telegram's status, in the section below).
  fs.writeFileSync(vaultNote('beyin.py'), 'import sys\nsys.exit(1)\n');
  fs.writeFileSync(vaultNote('.beyin-version'), '1.0.58\n');
  await page.keyboard.press('Control+,');
  const claudeLine = mcpSection.locator('[data-mcp-text="claude"]');
  const beyinHere = path.join(vaultDir, 'beyin.py');
  check(
    'with the gate, Claude Code, Codex and OpenCode each get a line naming this vault’s beyin.py, and Claude Code is offered',
    (await shownSoon(claudeLine, 20_000)) &&
      (await claudeLine.textContent()).startsWith('claude mcp add --scope user cortex -- ') &&
      (await claudeLine.textContent()).includes(beyinHere) &&
      (await mcpSection.locator('[data-mcp-text="codex"]').textContent()).includes(JSON.stringify(beyinHere)) &&
      JSON.parse(await mcpSection.locator('[data-mcp-text="opencode"]').textContent()).mcp.cortex.command.includes(beyinHere) &&
      (await shownSoon(mcpSection.locator('[data-mcp-claude-add]'))),
  );
  await mcpSection.locator('[data-mcp-copy="codex"]').click();
  check('a line is copied with one press, and says so', await shownSoon(mcpSection.locator('[data-mcp-copy="codex"]', { hasText: /Kopyalandı|Copied/ }), 3_000));
  await mcpSection.locator('[data-mcp-claude-add]').click();
  check('Claude Code is asked first: nothing is added before the person says yes', (await shownSoon(mcpSection.locator('[data-mcp-confirm]'))) && !fs.existsSync(claudeServers));
  await mcpSection.locator('[data-mcp-confirm-yes]').click();
  const addedNote = mcpSection.locator('[data-mcp-note="added"]');
  check(
    'said yes, Claude Code’s own add is given this vault’s gate, and it is said added once Claude Code shows it',
    (await shownSoon(addedNote, 30_000)) && JSON.parse(fs.readFileSync(claudeServers, 'utf8')).slice(-2).join('|') === `${beyinHere}|mcp`,
  );
  await addedNote.scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await shoot('07g-ai-tools.png');
  await page.keyboard.press('Escape');
  await page.keyboard.press('Control+,');
  check(
    'opened again, the section says this vault is connected and offers the button no more',
    (await shownSoon(mcpSection.locator('[data-mcp-note="this"]'), 20_000)) && (await mcpSection.locator('[data-mcp-claude-add]').count()) === 0,
  );
  await page.keyboard.press('Escape');
  await takeAway(vaultNote('beyin.py'));
  fs.rmSync(vaultNote('.beyin-version'));
}

/*
  The projects, read by the engine's own code over the test's vault (template/.claude/scripts/beyin_v3_projeler.py); only
  GitHub is stood in for, and the system's folder window.
*/
if ((await page.evaluate(() => window.cortex.setup.status())).python) {
  console.log('\nProjects');
  const projectsRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-projeler-'));
  const code = path.join(projectsRoot, 'kod');
  const stock = path.join(code, 'Stok Takip');
  fs.mkdirSync(path.join(stock, 'dist'), { recursive: true });
  fs.writeFileSync(path.join(stock, 'dist', 'Stok-Setup-1.3.0.exe'), Buffer.alloc(20_000));
  fs.writeFileSync(
    path.join(stock, 'YOL-HARITASI.md'),
    '# Yol haritası: Stok Takip\n\nHedef: Depoyu telefondan saymak.\n\n## 1. İlk sürüm\n- [x] Giriş\n- [ ] Barkod\n- [ ] Rapor (bekliyor: müşteri)\n\n## Sonra\n- [ ] Web\n\n## Bulunan sorunlar\n- [ ] Sayım eksiye düşüyor (mantık, 2026-12-21)\n',
  );
  fs.writeFileSync(
    vaultNote('beyin.py'),
    `import sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(path.resolve('..', 'template', '.claude', 'scripts'))})
if sys.argv[1] not in ('projeler', 'yol-haritasi'):
    sys.exit(1)
import beyin_v3_projeler as projeler, beyin_v3_yolharitasi as yol
from beyin_v3_sync import SyncEngine
here, state = Path(__file__).resolve().parent, Path(${JSON.stringify(path.join(projectsRoot, 'durum'))})
SyncEngine(here, state).sync()
projeler._get = lambda where: 'yok'
sys.exit((projeler if sys.argv[1] == 'projeler' else yol).main(sys.argv[2:], vault=here, state=state))
`,
  );
  await app.evaluate(({ dialog, shell }, folder) => {
    globalThis.cortexPicks ??= { open: dialog.showOpenDialog, show: shell.showItemInFolder };
    globalThis.cortexShown = [];
    dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [folder] });
    shell.showItemInFolder = (file) => void globalThis.cortexShown.push(file);
  }, code);
  const viewBefore = await page.locator('[data-app-view][aria-pressed="true"]').getAttribute('data-app-view');
  await page.locator('[data-app-view="projects"]').click();
  await page.locator('[data-projects-add-folder]').click();
  const stockRow = page.locator('[data-project="stoktakip"]');
  const stockFound = await shownSoon(stockRow, 30_000);
  if (stockFound) await stockRow.click();
  check(
    'a folder added in Projects shows what is in it, with the share of its plan that is done',
    stockFound && (await shownSoon(page.locator('[data-project-open="stoktakip"] [data-project-share="33"]'), 30_000)),
  );
  const saysWords = async (selector) => ((await shownSoon(page.locator(selector))) ? ((await page.locator(selector).first().textContent()) ?? '') : '');
  check(
    'its open phase is written out, what waits on someone and the problem still open are said',
    (await shownSoon(page.locator('[data-project-phase="0"][open]'))) &&
      (await saysWords('[data-project-card="waiting"]')).includes('müşteri') &&
      (await saysWords('[data-project-problem]')).includes('Sayım eksiye düşüyor'),
  );
  const builtHere = '[data-project-file="here:exe"]';
  const builtSaid = await saysWords(builtHere);
  if (builtSaid) await page.locator(`${builtHere} button`).click();
  const revealed = await app.evaluate(() => globalThis.cortexShown);
  check(
    'its last installer is there by its version, and is shown in its folder, not run',
    builtSaid.includes('1.3.0') && revealed.length === 1 && path.basename(revealed[0]) === 'Stok-Setup-1.3.0.exe',
    `${builtSaid} ${JSON.stringify(revealed)}`,
  );
  await shoot('07h-projects.png');
  /* A release that can be installed is Windows' and the Mac's: the main process's two answers are stood in for here. */
  const wholeStock = await page.evaluate(() => window.cortex.projects.open('stoktakip'));
  const stockLink = 'https://github.com/ayse/Stok/releases/download/v1.4.0/Stok-Setup-1.4.0.exe';
  await app.evaluate(({ ipcMain, BrowserWindow }, { whole, link }) => {
    globalThis.cortexInstalls = [];
    for (const channel of ['projects:open', 'projects:install']) ipcMain.removeHandler(channel);
    const file = { kind: 'exe', where: 'release', name: 'Stok-Setup-1.4.0.exe', version: '1.4.0', day: '2026-12-20', size: 90_000_000, link, path: null, branch: null, asset: { id: 1, sha256: 'a'.repeat(64) }, installs: true, installed: '1.3.0' };
    ipcMain.handle('projects:open', () => ({ ...whole, files: [file, ...whole.files] }));
    ipcMain.handle('projects:install', async (_event, key, wanted) => {
      globalThis.cortexInstalls.push([key, wanted]);
      for (const win of BrowserWindow.getAllWindows()) win.webContents.send('projects:installing', { key, percent: 43 });
      await new Promise((resolve) => (globalThis.cortexInstallDone = resolve));
    });
  }, { whole: wholeStock, link: stockLink });
  await page.locator('[data-projects-refresh]').click();
  const update = page.locator('[data-project-install="update"]');
  const updateSaid = await saysWords('[data-project-file="release:exe"]');
  await shoot('07i-project-update.png');
  if (await shownSoon(update)) await update.click();
  const askedFirst = await app.evaluate(() => globalThis.cortexInstalls.length);
  await page.locator('[data-project-install="yes"]').click();
  await page.locator('[data-project-installing]', { hasText: '43' }).waitFor({ timeout: 10_000 }).catch(() => {});
  const underWay = await saysWords('[data-project-installing]');
  await shoot('07j-project-installing.png');
  await app.evaluate(() => globalThis.cortexInstallDone());
  check(
    'a project with a newer release is updated from here: the version on this computer beside it, asked once more, the download told',
    updateSaid.includes('1.3.0') && askedFirst === 0 && underWay.includes('43') && (await shownSoon(update)) &&
      JSON.stringify(await app.evaluate(() => globalThis.cortexInstalls)) === JSON.stringify([['stoktakip', stockLink]]),
    `${updateSaid} | ${askedFirst} | ${underWay}`,
  );
  await page.locator('[data-projects-remove-folder]').click();
  check('and the folder taken off the list takes its project with it', await stockRow.waitFor({ state: 'detached', timeout: 20_000 }).then(() => true, () => false));
  await page.locator(`[data-app-view="${viewBefore}"]`).click();
  await app.evaluate(({ dialog, shell }) => {
    dialog.showOpenDialog = globalThis.cortexPicks.open;
    shell.showItemInFolder = globalThis.cortexPicks.show;
  });
  await takeAway(vaultNote('beyin.py'));
  // Its database may still be let go of by an engine on its way out: Windows does not delete it before that.
  fs.rmSync(code, { recursive: true, force: true });
}
/*
  Pyn's daily work (Settings › Günlük işler, src/chat/MorningCard.tsx): off at first; switched on, the inbox read by
  LM Studio's stand-in, one card one question, its answer given back to the vault's engine - stood in for by a beyin.py
  that answers as `gunluk` does - and what came of it, with the day's tasks, on Pyn's first screen.
*/
if ((await page.evaluate(() => window.cortex.setup.status())).python) {
  const dailyLog = path.join(userData, 'gunluk-e2e.txt');
  fs.writeFileSync(
    vaultNote('beyin.py'),
    `import datetime, json, os, sys
a = [x for x in sys.argv[1:] if x != '--json']
if a[:1] != ['gunluk']: sys.exit(1)
day = datetime.date.today().isoformat()
log = ${JSON.stringify(dailyLog)}
done = os.path.exists(log)
if a[1] == 'ozet': out = {'status': 'tamam', 'tarih': day, 'geciken': [{'path': 'Notes/Plan.md', 'baslik': 'Kira e2e', 'son_tarih': '2026-01-01', 'gun': -3}], 'geciken_sayi': 1, 'bugun': [], 'yakin': [], 'bekleyen_kart': 0 if done else 1, 'ozel_kart': 2}
elif a[1] == 'sirada': out = {'status': 'tamam', 'kartlar': [] if done else [{'id': 'kart-1', 'sistem': 'e2e kuralları', 'istem': 'KART'}]}
elif a[1] == 'uygula':
    open(log, 'w', encoding='utf-8').write(a[2] + '|' + sys.stdin.read())
    out = {'status': 'islendi', 'id': a[2], 'baslik': 'Isı pompası e2e', 'ozet': 'Soğukta verimi düşer.', 'not': 'Notes/Ideas.md', 'gorev': None, 'ozel': False}
else: sys.exit(1)
print(json.dumps(out, ensure_ascii=False))
`,
  );
  fs.writeFileSync(vaultNote('.beyin-version'), '1.0.71\n');
  await page.keyboard.press('Control+,');
  const daily = page.locator('[data-settings-section="daily"]');
  await settingsPart('daily');
  check(
    'the daily work is off at first, and asks for no reader',
    (await shownSoon(daily)) && (await daily.locator('[aria-checked="true"]').count()) === 0 && (await daily.locator('[data-daily-reader]').count()) === 0,
  );
  await daily.locator('[data-daily-brief]').click();
  await daily.locator('[data-daily-inbox]').click();
  check('the inbox asks who reads it', await shownSoon(daily.locator('[data-daily-note="pick"]')));
  await daily.locator('[data-daily-tool="lmstudio"]').click();
  await daily.locator('[data-daily-tool="lmstudio"][aria-pressed="true"]').waitFor();
  await daily.locator('[data-daily-now]').click();
  check(
    'asked to do it now, the model reads the card and its answer goes back to the engine',
    (await shownSoon(daily.locator('[data-daily-last]', { hasText: /1 kart|1 card/ }), 30_000)) && fs.readFileSync(dailyLog, 'utf8') === 'kart-1|e2e cevabı',
  );
  await daily.locator('[data-daily-now]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await shoot('07h-daily-work.png');
  await page.keyboard.press('Escape');
  await page.locator('[data-app-view="pyn"]').click();
  const morning = page.locator('[data-morning-card]');
  check(
    'and Pyn’s first screen shows what is late and what was sorted',
    (await shownSoon(morning.locator('[data-daily-task="Notes/Plan.md"]', { hasText: 'Kira e2e' }))) && (await shownSoon(morning.locator('[data-daily-sorted="Notes/Ideas.md"]', { hasText: 'Isı pompası e2e' }))),
  );
  await shoot('07i-morning-card.png');
  // Off again, and nothing of it stays: the checks below look at Pyn's first screen as it was.
  await page.keyboard.press('Control+,');
  await daily.locator('[data-daily-inbox]').click();
  await daily.locator('[data-daily-brief]').click();
  await page.keyboard.press('Escape');
  check('switched off, the card is gone', await morning.waitFor({ state: 'detached', timeout: 5_000 }).then(() => true, () => false));
  await page.locator('[data-app-view="notes"]').click();
  await takeAway(vaultNote('beyin.py'));
  fs.rmSync(vaultNote('.beyin-version'));
}
/*
  The spoken commands, set from the settings (src/ui/SetupSections.tsx): a
  stand-in for the vault's engine says voice typing is installed and keeps what
  it is asked. Words changed in a command's field go to the engine's own
  setting, `ses ayar --komutlar`. Windows only, as voice typing is.
*/
if (process.platform === 'win32' && (await page.evaluate(() => window.cortex.setup.status())).python) {
  const askedLog = path.join(enginePackages, 'istenen.log');
  fs.writeFileSync(vaultNote('beyin.py'), voiceStandIn(enginePackages));
  fs.writeFileSync(vaultNote('.beyin-version'), '1.99.0\n');
  await page.keyboard.press('Control+,');
  await settingsPart('voice');
  const saveWords = page.locator('[data-setup-voice-command="kaydet"]');
  check(
    'installed voice typing shows the spoken commands, each one’s words there to change',
    (await shownSoon(saveWords, 15_000)) && (await saveWords.inputValue()) === 'kaydet' &&
      (await page.locator('[data-setup-voice-command="kelime_sil"]').inputValue()) === 'son kelimeyi sil',
  );
  await page.locator('[data-setup-voice-commands]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await shoot('07c-voice-commands.png');
  await saveWords.fill('kaydet,  tamamdır ');
  check('words changed in a command’s field get a save button', await shownSoon(page.locator('[data-setup-voice-command-save]'), 3_000));
  await saveWords.press('Enter');
  check(
    'and words changed there are set with the engine’s own setting',
    await soon(() => fs.existsSync(askedLog) && fs.readFileSync(askedLog, 'utf8').includes('ses ayar --komutlar {"kaydet":["kaydet","tamamdır"]}')),
  );
  check('and shown as the engine kept them', await page.waitForFunction(() => document.querySelector('[data-setup-voice-command="kaydet"]')?.value === 'kaydet, tamamdır', null, { timeout: 5_000 }).then(() => true, () => false));
  // The wake phrase: "Pyn, not al" or "Hey Pyn", set with the engine's own setting.
  const hey = page.locator('[data-setup-voice-phrase="hey pyn"]');
  await hey.scrollIntoViewIfNeeded();
  await hey.click();
  check(
    'the wake phrase is chosen there: "Hey Pyn" set with the engine’s own setting, and shown chosen',
    (await soon(() => fs.readFileSync(askedLog, 'utf8').includes('ses ayar --uyandirma-sozu hey pyn'))) &&
      (await page.waitForFunction(() => document.querySelector('[data-setup-voice-phrase="hey pyn"]')?.getAttribute('aria-pressed') === 'true', null, { timeout: 5_000 }).then(() => true, () => false)),
  );
  await page.locator('[data-setup-voice-phrase="ikisi"]').click();
  check(
    'or both at once',
    (await soon(() => fs.readFileSync(askedLog, 'utf8').includes('ses ayar --uyandirma-sozu ikisi'))) &&
      (await page.waitForFunction(() => document.querySelector('[data-setup-voice-phrase="ikisi"]')?.getAttribute('aria-pressed') === 'true', null, { timeout: 5_000 }).then(() => true, () => false)),
  );
  await page.waitForTimeout(300);
  await shoot('07e-voice-phrase.png');
  // Listening all the time is asked for first, in the app's own words; "not now" leaves the engine unasked.
  const wake = page.locator('[data-setup-voice-wake]');
  await wake.scrollIntoViewIfNeeded();
  await wake.click();
  const asking = await shownSoon(page.locator('[data-consent="wake"]'));
  await shoot('07f-microphone-consent.png');
  await page.locator('[data-consent-no]').click();
  await page.waitForTimeout(500);
  check(
    'the microphone listens all the time only once allowed: asked first, and "not now" turns nothing on',
    asking && (await page.locator('[data-consent]').count()) === 0 && !fs.readFileSync(askedLog, 'utf8').includes('ses ayar --uyandirma ac'),
  );
  await wake.click();
  await page.locator('[data-consent-yes]').click();
  check(
    'allowed, it is turned on with the engine’s own setting, and the leave is kept',
    (await soon(() => fs.readFileSync(askedLog, 'utf8').includes('ses ayar --uyandirma ac'))) &&
      (await page.waitForFunction(async () => (await window.cortex.bootstrap()).settings.wakeConsent === true, null, { timeout: 5_000 }).then(() => true, () => false)),
  );
  /*
    "Sesi dene" (src/ui/VoiceTest.tsx): the microphone (Chromium's stand-in, through the hidden recording window) is heard,
    the phrase tried, then taught in the person's own voice, and a sentence written. Closed, its helper ends.
  */
  const tryLog = () => (fs.existsSync(path.join(path.dirname(askedLog), 'deneme.log')) ? fs.readFileSync(path.join(path.dirname(askedLog), 'deneme.log'), 'utf8').trim().split(/\r?\n/) : []);
  await page.locator('[data-setup-voice-test]').scrollIntoViewIfNeeded();
  await page.locator('[data-setup-voice-test]').click();
  await page.locator('[data-voice-test-phrase]:not([disabled])').click();
  check(
    'the voice is tried from the settings: "Hey Pyn" says how surely it was recognised, and how many would open the window',
    (await shownSoon(page.locator('[data-voice-test-try="shut"]', { hasText: '%41' }), 20_000)) && (await page.locator('[data-voice-test-try="opens"]').count()) === 1,
  );
  await page.locator('[data-voice-test-phrase]').click();
  await page.locator('[data-voice-test-teach]').click();
  await page.locator('[data-voice-test-read]').click();
  check('said six times and a text read, the phrase is learnt from the person’s own voice', await shownSoon(page.locator('[data-voice-test-learnt="true"]'), 10_000));
  await page.locator('[data-voice-test-write]').click();
  check('a sentence said is shown as it was written', await shownSoon(page.locator('[data-voice-test-written]', { hasText: 'Yarın toplantı var.' }), 10_000));
  await shoot('07g-voice-test.png');
  await page.keyboard.press('Escape');
  check(
    'its microphone was given to the helper, which ends as the window closes, and the settings say it was taught',
    (await soon(() => tryLog().at(-1) === 'bitti')) && tryLog().includes('ses') && (await page.locator('[data-voice-test-window]').count()) === 0 && (await shownSoon(page.locator('[data-setup-note="voice-test"]', { hasText: /own voice|kendi sesinle/ }), 10_000)),
    tryLog().join(' '),
  );
  // Pyn's own voice: named with its license, installed by the engine's own job, a man's voice chosen, and taken away.
  const natural = page.locator('[data-setup-natural]');
  await natural.scrollIntoViewIfNeeded();
  check(
    'Pyn’s own voice is offered where the engine holds a voice call, whose it is and its license said first; no voice to choose before it is there',
    (await natural.getAttribute('data-setup-natural')) === 'none' &&
      ((await page.locator('[data-setup-natural-license]').textContent()) ?? '').includes('Supertone Inc.') &&
      ((await page.locator('[data-setup-natural-license] a').textContent()) ?? '').includes('OpenRAIL-M') &&
      (await page.locator('[data-setup-natural-voice]').count()) === 0,
  );
  await shoot('07g-natural-voice.png');
  await page.locator('[data-setup-natural-install]').click();
  check(
    'installed by the engine’s own job, its steps shown as they come',
    (await soon(() => fs.readFileSync(askedLog, 'utf8').includes('ses dogal-ses kur'))) &&
      (await shownSoon(page.locator('[data-setup-progress="naturalVoice"]', { hasText: 'Supertonic 3' }), 5_000)) &&
      (await page.waitForFunction(() => document.querySelector('[data-setup-natural]')?.getAttribute('data-setup-natural') === 'installed', null, { timeout: 15_000 }).then(() => true, () => false)),
  );
  await page.locator('[data-setup-natural-voice="erkek"]').click();
  check(
    'a woman’s voice to begin with, a man’s chosen: kept by the engine’s own setting',
    (await soon(() => fs.readFileSync(askedLog, 'utf8').includes('ses ayar --pyn-sesi erkek'))) &&
      (await page.waitForFunction(() => document.querySelector('[data-setup-natural-voice="erkek"]')?.getAttribute('aria-pressed') === 'true', null, { timeout: 5_000 }).then(() => true, () => false)),
  );
  await shoot('07h-natural-voice-installed.png');
  await page.locator('[data-setup-natural-remove]').click();
  check(
    'and taken away by the engine’s own command',
    (await soon(() => fs.readFileSync(askedLog, 'utf8').includes('ses dogal-ses kaldir'))) &&
      (await page.waitForFunction(() => document.querySelector('[data-setup-natural]')?.getAttribute('data-setup-natural') === 'none', null, { timeout: 10_000 }).then(() => true, () => false)),
  );
  await page.keyboard.press('Escape');
  await takeAway(vaultNote('beyin.py'));
  fs.rmSync(vaultNote('.beyin-version'));
}
await notesView.locator('[data-tree-path="Notes/settings.json"]').click();
check(
  'a JSON file is shown as the text it is, read only',
  (await shownSoon(notesView.locator('[data-notes-file-text] [data-text-file="Notes/settings.json"]'))) &&
    (await notesView.locator('[data-text-file="Notes/settings.json"]').textContent())?.includes('"theme": "ananas"'),
);
await shoot('08-text-file.png');
await page.keyboard.press('Control+o');
await notesView.locator('[data-notes-switcher-input]').fill('heal');
await page.keyboard.press('Enter');
check('Ctrl+O finds a note by a few letters and opens it', await shownSoon(notesView.locator('[data-note-pane="Personal/Health.md"]')));
await notesView.locator('[data-notes-nav-tab="search"]').click();
await notesView.locator('[data-notes-search]').fill('careful');
check('a search finds a word in any note', await shownSoon(notesView.locator('[data-search-hit="Notes/Master plan.md"]')));
await notesView.locator('[data-notes-nav-tab="files"]').click();
check('back from the search, the tree’s folders are open as they were', await shownSoon(notesView.locator('[data-tree-path="Notes/Ideas.md"]')));
// Dragged onto a folder of the tree, a note moves there, and what linked to it by name still finds it.
await notesView.locator('[data-tree-path="Notes/Ideas.md"]').dragTo(notesView.locator('[data-tree-path="Personal"]'));
check(
  'a note dragged onto a folder moves into it',
  (await onDiskSoon(() => fs.existsSync(vaultNote('Personal/Ideas.md')) && !fs.existsSync(vaultNote('Notes/Ideas.md')))) &&
    (await shownSoon(notesView.locator('[data-tree-path="Personal/Ideas.md"]'))),
);
await notesView.locator('[data-notes-new]').click();
check(
  'a new note is made at the top of the vault, exclusively, from Cortex’s template, filled for its name, and opened to be written',
  (await shownSoon(notesView.locator('[data-note-pane="Untitled.md"]'))) && /^---\ntitle: "Untitled"\ncreated: \d{4}-\d{2}-\d{2}\n/.test(fs.readFileSync(vaultNote('Untitled.md'), 'utf8')),
);
const inboxBefore = fs.readdirSync(vaultNote('📥 000-Inbox/Dump')).filter((name) => name.endsWith('.md'));
await page.keyboard.press('Control+Shift+n');
check(
  'Ctrl+Shift+N captures a note into Cortex’s inbox',
  await onDiskSoon(() => fs.readdirSync(vaultNote('📥 000-Inbox/Dump')).filter((name) => name.endsWith('.md')).length === inboxBefore.length + 1),
);
// Deleted from the tree: into the vault's own bin, with an Undo; and from the bin's list, back where it was.
const healthText = fs.readFileSync(vaultNote('Personal/Health.md'), 'utf8');
await notesView.locator('[data-tree-path="Personal/Health.md"]').click({ button: 'right' });
await page.getByRole('menuitem', { name: 'Move to trash' }).click();
check(
  'a note deleted goes to the vault’s own bin, not away',
  (await onDiskSoon(() => !fs.existsSync(vaultNote('Personal/Health.md')) && fs.existsSync(vaultNote('.trash/Health.md')))) &&
    (await shownSoon(page.locator('[data-toast-action]'))),
);
await page.locator('[data-toast-action]').click();
check(
  'and Undo brings it back where it was, as it was',
  (await onDiskSoon(() => fs.existsSync(vaultNote('Personal/Health.md')) && !fs.existsSync(vaultNote('.trash/Health.md')))) &&
    fs.readFileSync(vaultNote('Personal/Health.md'), 'utf8') === healthText,
);
await notesView.locator('[data-tree-path="Personal/Health.md"]').click({ button: 'right' });
await page.getByRole('menuitem', { name: 'Move to trash' }).click();
await onDiskSoon(() => fs.existsSync(vaultNote('.trash/Health.md')));
await notesView.locator('[data-notes-nav-tab="trash"]').click();
check(
  'the bin lists it, with a count on its tab',
  (await shownSoon(notesView.locator('[data-bin-item="Health.md"]'))) && (await notesView.locator('[data-bin-count]').textContent())?.trim() === '1',
);
await shoot('09-bin.png');
await notesView.locator('[data-bin-item="Health.md"]').hover();
await notesView.locator('[data-bin-item="Health.md"] [data-bin-restore]').click();
check(
  'and restores it from there',
  (await onDiskSoon(() => fs.existsSync(vaultNote('Personal/Health.md')))) && fs.readFileSync(vaultNote('Personal/Health.md'), 'utf8') === healthText,
);
await notesView.locator('[data-notes-nav-tab="files"]').click();

/*
  Pyn (src/chat/, electron/services/chat.ts): the person writes, a CLI
  started in the vault answers over ACP. Here the CLI is the stand-in.
*/
console.log('\nPyn');
await page.locator('[data-app-view="pyn"]').click();
check('Pyn opens on a new chat: the greeting and the field', await shownSoon(page.locator('[data-chat-empty] [data-chat-input]')));
// The tools' sign-ins, from the tool chip: each tool listed with what it says of itself. Nothing is pressed in it: a sign-in opens a window.
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-chip-footer]').click();
check(
  'the tools’ sign-ins open from the tool chip, every tool listed, the model servers and Pyn on a server with them',
  (await shownSoon(page.locator('[data-auth-list]'), 30_000)) &&
    (await page.locator('[data-auth-tool]').count()) === 8 &&
    (await page.locator('[data-auth-tool="lmstudio"]').count()) === 1 &&
    (await page.locator('[data-auth-tool="hermes"]').count()) === 1,
);
await shoot('15-auth.png');
await page.keyboard.press('Escape');
await page.locator('[data-auth-list]').waitFor({ state: 'detached' });
await page.locator('[data-settings-open]').click();
await settingsPart('ai');
await page.locator('[data-settings-auth]').click();
check('and from the settings', (await shownSoon(page.locator('[data-auth-list]'), 30_000)) && (await page.locator('[data-settings]').count()) === 0);
await page.keyboard.press('Escape');
await page.locator('[data-auth-list]').waitFor({ state: 'detached' });
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="test"]').click();
await page.locator('[data-chat-input]').fill('merhaba Pyn');
await page.keyboard.press('Enter');
check('a message gets its answer streamed in, its words first', await shownSoon(page.locator('[data-chat-text]', { hasText: 'Merhaba dünya' })));
check('the chat is listed, named by its first words', await shownSoon(page.locator('[data-chat-item]', { hasText: 'merhaba Pyn' })));
check(
  'its steps folded into one line of activity, its context as a ring',
  // Its words come first and its steps after them: waited for, or a slow machine is looked at too soon.
  (await shownSoon(page.locator('[data-chat-fold="activity"]'))) && (await shownSoon(page.locator('[data-chat-context]'))) && (await page.locator('[data-chat-fold="activity"]').count()) === 1 && (await page.locator('[data-chat-context]').count()) === 1,
);
check('and nothing on the page names where the vault is', !namesWhere(await page.evaluate(() => document.body.innerHTML)));
await shoot('10-pyn.png');
await page.locator('[data-chat-input]').fill('izin iste');
await page.keyboard.press('Enter');
check('a step the CLI asks leave for is a card over the field', await shownSoon(page.locator('[data-chat-permission]')));
await shoot('11-permission.png');
await page.locator('[data-chat-answer-option="allow_once"]').click();
check('and the answer reaches the CLI', await shownSoon(page.locator('[data-chat-text]', { hasText: 'izin: once' })));
await page.locator('[data-chat-send]').waitFor();
/*
  The card and the keyboard (src/chat/permissionKey.ts). Asked while the person
  is in the notes - the stand-in holds its question until the gate opens - the
  card is said by a notice and a mark on Pyn's tab; Enter typed in a note writes
  a line and answers nothing; the notice leads back; Enter on "Reject" rejects.
  Had the note's Enter answered, the stand-in would have said "once".
*/
const waitingNotice = page.locator('[data-toast="info"]', { hasText: 'Pyn is waiting for you' });
await page.locator('[data-chat-input]').fill('izin iste, kapıda bekle');
await page.keyboard.press('Enter');
await page.locator('[data-chat-stop]').waitFor();
await page.locator('[data-app-view="notes"]').click();
fs.writeFileSync(agentGate, '');
check(
  'a step asked while the chat is not in front is said by a notice and a mark on Pyn’s tab',
  (await shownSoon(waitingNotice)) && (await shownSoon(page.locator('[data-app-view="pyn"] [data-app-view-waiting]'))),
);
await shoot('11b-waiting.png');
await notesView.locator('[data-tree-path="Untitled.md"]').click();
await notesView.locator('[data-note-mode="edit"]').click();
await notesView.locator('.cm-content').click();
await page.keyboard.press('Control+End');
const enterInNote = await page.evaluate(() => Boolean(document.activeElement?.closest('.cm-content')));
await page.keyboard.press('Enter');
await notesView.locator('[data-note-mode="read"]').click();
// An Enter that had answered would have taken the notice and the card with it: then the run goes on to say so, not stop.
const ledBack = await waitingNotice
  .locator('[data-toast-action]')
  .click({ timeout: 5_000 })
  .then(
    () => true,
    () => page.locator('[data-app-view="pyn"]').click().then(() => false),
  );
check(
  'and the notice leads back to the chat and its card, and goes; the chat is marked in the list',
  ledBack &&
    (await page.locator('[data-app-view="pyn"]').getAttribute('aria-pressed')) === 'true' &&
    (await shownSoon(page.locator('[data-chat-permission]'), 3_000)) &&
    (await waitingNotice.count()) === 0 &&
    (await page.locator('[data-chat-item] [data-chat-waiting]').count()) === 1,
);
if (await page.locator('[data-chat-permission]').count()) {
  await page.locator('[data-chat-answer-option="reject_once"]').focus();
  await page.keyboard.press('Enter');
}
check(
  'Enter in a note answered nothing, and Enter on “Reject” rejects',
  enterInNote && (await shownSoon(page.locator('[data-chat-text]', { hasText: 'izin: reject' }))) && (await page.locator('[data-chat-text]', { hasText: 'izin: once' }).count()) === 1,
);
check('the mark on Pyn’s tab goes with the card', await page.locator('[data-app-view-waiting]').waitFor({ state: 'detached', timeout: 5_000 }).then(() => true, () => false));
await page.locator('[data-chat-send]').waitFor();
// With the chat in front and nothing focused, Enter is "once", as the card says.
await page.locator('[data-chat-input]').fill('izin iste');
await page.keyboard.press('Enter');
await page.locator('[data-chat-permission]').waitFor();
await page.evaluate(() => document.activeElement?.blur());
await page.keyboard.press('Enter');
check('with the chat in front and nothing focused, Enter allows once', await shownSoon(page.locator('[data-chat-text]', { hasText: 'izin: once' }).nth(1)));
await page.locator('[data-chat-send]').waitFor();
await page.locator('[data-chat-input]').fill('yavaş olsun');
await page.keyboard.press('Enter');
await page.locator('[data-chat-stop]').click();
check('Stop ends an answer, and says so', await shownSoon(page.locator('[data-chat-stopped="cancelled"]')));
await page.locator('[data-chat-send]').waitFor();
await page.locator('[data-chat-input]').fill('giriş yapmadım');
await page.keyboard.press('Enter');
await page.locator('[data-chat-sign-in]').click();
check('a tool not signed in says so, and its card opens the sign-ins', await shownSoon(page.locator('[data-auth-list]'), 30_000));
await page.keyboard.press('Escape');
await page.locator('[data-auth-list]').waitFor({ state: 'detached' });
// Claude Code, in its own stream of JSON: a new chat with its stand-in.
await page.locator('[data-chat-new]').click();
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="test-claude"]').click();
await page.locator('[data-chat-input]').fill('izin iste');
await page.keyboard.press('Enter');
check('Claude Code asks leave on the same card', await shownSoon(page.locator('[data-chat-permission]')));
await page.locator('[data-chat-answer-option="allow_once"]').click();
check(
  'and answers, with the models it named on its chip',
  (await shownSoon(page.locator('[data-chat-text]', { hasText: 'izin: allow' }))) && (await page.locator('[data-chat-chip="model"]').textContent())?.trim() === 'Default (recommended)',
);
await shoot('12-claude.png');
// What an answer changed in the vault, under it: the notes, the lines, and all of it taken back (electron/services/undo.ts).
await page.locator('[data-chat-input]').fill('kasayı işle');
await page.keyboard.press('Enter');
const changedCard = page.locator('[data-chat-changed]');
check(
  'the notes an answer changed are told under it',
  (await shownSoon(changedCard.locator('[data-chat-changed-file="Notes/Geri Alma.md"][data-chat-changed-how="changed"]'), 20_000)) &&
    (await changedCard.locator('[data-chat-changed-file="Notes/Pyn Ekledi.md"][data-chat-changed-how="added"]').count()) === 1 &&
    (await changedCard.locator('[data-chat-changed-file]').count()) === 2,
);
await changedCard.locator('[data-chat-changed-file="Notes/Geri Alma.md"] [data-chat-changed-show]').click();
check(
  'with the lines out and in',
  (await shownSoon(changedCard.locator('[data-chat-diff-line="out"]', { hasText: 'ikinci satır' }))) && (await changedCard.locator('[data-chat-diff-line="in"]', { hasText: 'Pyn’in satırı' }).count()) === 1,
);
await shoot('12b-changed-notes.png');
await changedCard.locator('[data-chat-undo="back"]').click();
check(
  'taken back with one press: the note as it was, the added one in the bin',
  (await shownSoon(page.locator('[data-chat-changed="undone"]'))) &&
    fs.readFileSync(vaultNote('Notes/Geri Alma.md'), 'utf8') === '# Geri alma\n\nilk satır\nikinci satır\nüçüncü satır\n' &&
    !fs.existsSync(vaultNote('Notes/Pyn Ekledi.md')) &&
    fs.existsSync(vaultNote('.trash/Pyn Ekledi.md')),
);
await page.locator('[data-chat-undo="again"]').click();
check('and put in place again', (await shownSoon(page.locator('[data-chat-changed="done"]'))) && fs.readFileSync(vaultNote('Notes/Geri Alma.md'), 'utf8').includes('Pyn’in satırı') && fs.existsSync(vaultNote('Notes/Pyn Ekledi.md')));
await page.locator('[data-chat-undo="back"]').click();
await page.locator('[data-chat-changed="undone"]').waitFor();
// Codex, through its app server: a command it asks to run, and its final answer, which comes whole.
await page.locator('[data-chat-new]').click();
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="test-codex"]').click();
await page.locator('[data-chat-input]').fill('izin iste');
await page.keyboard.press('Enter');
check('Codex asks to run a command on the same card', await shownSoon(page.locator('[data-chat-permission]')));
await page.locator('[data-chat-answer-option="allow_once"]').click();
check(
  'and its final answer comes, on the model the server marks',
  (await shownSoon(page.locator('[data-chat-text]', { hasText: 'komut: accept.' }))) && (await page.locator('[data-chat-chip="model"]').textContent())?.trim() === 'GPT-6-Luna',
);
await shoot('13-codex.png');
// A note an answer links to opens beside the chat; the panel lists what the chat touched; one opens in the notes from there.
await page.locator('[data-chat-text] .kg-wikilink', { hasText: 'Ideas' }).first().click();
check(
  'a note an answer links to opens beside the chat, and the chat stays',
  (await shownSoon(page.locator('[data-chat-side-note="Personal/Ideas.md"]'))) && (await page.locator('[data-app-view="pyn"]').getAttribute('aria-pressed')) === 'true',
);
// Changed on disk with the chat in front, as the AI writes a note: read again beside the chat, the notes never opened.
fs.appendFileSync(vaultNote('Personal/Ideas.md'), '\nPyn added this line.\n');
check(
  'a note changed on disk is read again beside the chat, with the notes not in front',
  await shownSoon(page.locator('[data-chat-side-note="Personal/Ideas.md"]', { hasText: 'Pyn added this line.' })),
);
await page.locator('[data-chat-side-back]').click();
check('the panel lists the notes the chat touched', await shownSoon(page.locator('[data-chat-side-item="Personal/Ideas.md"]')));
await shoot('14-side.png');
await page.locator('[data-chat-side-item="Personal/Ideas.md"]').click();
await page.locator('[data-chat-side-open]').click();
check(
  'and one opens in the notes from there, to be written',
  (await shownSoon(notesView.locator('[data-note-pane="Personal/Ideas.md"]'))) && (await page.locator('[data-app-view="notes"]').getAttribute('aria-pressed')) === 'true',
);
// LM Studio, talked to directly: the model loaded in its app answers, no other program between.
await page.locator('[data-app-view="pyn"]').click();
await page.locator('[data-chat-new]').click();
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="lmstudio"]').click();
await page.locator('[data-chat-input]').fill('merhaba yerel');
await page.keyboard.press('Enter');
check(
  'LM Studio answers in the chat, on the model loaded in its app, unasked',
  (await shownSoon(page.locator('[data-chat-text]', { hasText: 'Yerel model burada.' }))) &&
    lmBodies.length === 1 &&
    lmBodies[0].model === 'qwen-e2e' &&
    lmBodies[0].messages.at(-1)?.content === 'merhaba yerel' &&
    ((await page.locator('[data-chat-chip="model"]').textContent()) ?? '').includes('qwen-e2e'),
);
check('and it is offered its one tool, which only saves to the inbox', JSON.stringify(lmBodies[0].tools ?? []).includes('save_to_inbox'));
// Kept for later from the field, beside Send: Ctrl+Enter asks the model nothing. This vault has no engine, so the inbox says why it cannot.
const askedBefore = lmBodies.length;
await page.locator('[data-chat-input]').fill('sonra bakılacak https://example.com/yazi');
await page.keyboard.press('Control+Enter');
check(
  'Ctrl+Enter keeps what is written for the inbox instead, and the model is not asked',
  (await page.locator('[data-chat-inbox]').count()) === 1 &&
    (await shownSoon(page.locator('[data-toast="error"]', { hasText: 'Could not add it to the inbox' }))) &&
    lmBodies.length === askedBefore &&
    (await page.locator('[data-chat-input]').inputValue()) === 'sonra bakılacak https://example.com/yazi',
);
await page.locator('[data-toast="error"]', { hasText: 'Could not add it to the inbox' }).locator('button').last().click();
await page.locator('[data-chat-input]').fill('');
await shoot('13b-lmstudio.png');

/*
  The browser beside the chat (electron/services/browserPanel.ts, src/chat/BrowserPane.tsx): a page of this run's,
  opened in the pane on the chat's left, in a session of its own; only web addresses are followed, a new window opens
  in the pane, and the page is added to the next message by the person's button - its text goes to the tool, the chat
  shows its name. A dialog over the pane hides the page, which is drawn above the window's own.
*/
console.log('\nThe browser beside the chat');
const siteAgents = [];
const site = http.createServer((request, response) => {
  siteAgents.push(String(request.headers['user-agent'] ?? ''));
  response.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'set-cookie': 'oturum=e2e; Path=/' });
  if (request.url === '/ikinci') response.end('<!doctype html><title>İkinci sayfa</title><p>Burası ikinci.</p>');
  else
    response.end(
      '<!doctype html><title>Sipariş 4711</title><h1>Sipariş 4711</h1><p>Teslim: E2E-PANEL-24-ARALIK</p>' +
        '<a id="dosya" href="file:///etc/hosts">dosya</a> <a id="yeni" href="/ikinci" target="_blank">yeni pencere</a>',
    );
});
await new Promise((done) => site.listen(0, '127.0.0.1', done));
const sitePort = site.address().port;
const siteBase = `http://127.0.0.1:${sitePort}`;
// The pane's page as the main process has it: the view on the window, its session, where it is drawn.
const panelSeen = () =>
  app.evaluate(({ BrowserWindow, session }) => {
    const win = BrowserWindow.getAllWindows()[0];
    const own = session.fromPartition('persist:pyn-tarayici');
    const view = win.contentView.children.find((one) => one.webContents && one.webContents.session === own);
    if (!view) return { windows: BrowserWindow.getAllWindows().length, view: false };
    const contents = view.webContents;
    return {
      windows: BrowserWindow.getAllWindows().length,
      view: true,
      url: contents.getURL(),
      title: contents.getTitle(),
      visible: view.getVisible(),
      bounds: view.getBounds(),
      notDefault: contents.session !== session.defaultSession,
    };
  });
const panelSoon = async (test, timeout = 15_000) => {
  for (const end = Date.now() + timeout; Date.now() < end; await new Promise((done) => setTimeout(done, 150))) {
    const seen = await panelSeen();
    if (test(seen)) return seen;
  }
  return null;
};
// Pyn begins to work in it before the person ever opened it: it comes beside the chat by itself. The window listened
// only from the first press of the button, and Pyn said "opened" with nothing to see (26 December).
await app.evaluate(({ BrowserWindow }, state) => BrowserWindow.getAllWindows()[0].webContents.send('browserPanel:state', state), {
  made: false, url: '', title: '', loading: false, canGoBack: false, canGoForward: false, failed: null, download: null,
  agent: { driving: true, paused: false, step: null, chatId: 'e2e' },
});
check('Pyn begins to work in the browser: it comes beside the chat without its button pressed', await shownSoon(page.locator('[data-browser-pane]')));
// Beside it in the narrowest window, the chat keeps every button inside: the send button was past the edge.
const roomy = await app.evaluate(({ BrowserWindow }) => {
  const win = BrowserWindow.getAllWindows()[0];
  const before = win.getBounds();
  win.setSize(win.getMinimumSize()[0], before.height);
  return before;
});
await page.waitForTimeout(400);
const cutOff = await page.evaluate(() =>
  [...document.querySelectorAll('[data-chat-main] button, [data-chat-main] textarea')]
    .filter((one) => one.getBoundingClientRect().width && one.getBoundingClientRect().right > window.innerWidth)
    .map((one) => one.title || one.textContent),
);
check('beside the browser in the narrowest window, no button of the chat is cut off', cutOff.length === 0, cutOff);
await app.evaluate(({ BrowserWindow }, bounds) => BrowserWindow.getAllWindows()[0].setBounds(bounds), roomy);
await page.locator('[data-browser-close]').click();
await page.locator('[data-browser-pane]').waitFor({ state: 'detached' });
await page.locator('[data-browser-toggle]').click();
check(
  'the browser opens beside the chat, on its left, and asks for an address: no page is loaded unasked',
  (await shownSoon(page.locator('[data-browser-pane] [data-browser-start]'))) &&
    (await page.locator('[data-chat-composer]').isVisible()) &&
    (await page.locator('[data-chat-list]').count()) === 0 &&
    siteAgents.length === 0,
);
await page.locator('[data-browser-address]').fill(`127.0.0.1:${sitePort}`);
await page.keyboard.press('Enter');
const opened = await panelSoon((seen) => seen.view && seen.title === 'Sipariş 4711' && seen.visible);
const paneBox = await page.locator('[data-browser-slot]').boundingBox();
const composerBox = await page.locator('[data-chat-composer]').boundingBox();
check(
  'a local address written bare is opened over http, in a session of its own, drawn in the pane left of the chat',
  opened !== null &&
    opened.url === `${siteBase}/` &&
    opened.notDefault &&
    paneBox !== null &&
    composerBox !== null &&
    Math.abs(opened.bounds.x - Math.round(paneBox.x)) <= 2 &&
    opened.bounds.width > 200 &&
    opened.bounds.x + opened.bounds.width <= composerBox.x + 2,
);
check('the page is told a browser, never Cortex or Electron', siteAgents.length > 0 && siteAgents.every((agent) => !/Electron|cortex/i.test(agent)));
await shoot('13c-tarayici.png');
// A link to a file is not followed; a link asking for a new window opens here, in the pane.
await app.evaluate(({ BrowserWindow, session }) => {
  const own = session.fromPartition('persist:pyn-tarayici');
  const view = BrowserWindow.getAllWindows()[0].contentView.children.find((one) => one.webContents && one.webContents.session === own);
  return view.webContents.executeJavaScript('document.getElementById("dosya").click()', true);
});
await new Promise((done) => setTimeout(done, 600));
const afterFile = await panelSeen();
check('a link to a file on this computer is not followed', afterFile.url === `${siteBase}/` && afterFile.windows === 1);
await app.evaluate(({ BrowserWindow, session }) => {
  const own = session.fromPartition('persist:pyn-tarayici');
  const view = BrowserWindow.getAllWindows()[0].contentView.children.find((one) => one.webContents && one.webContents.session === own);
  return view.webContents.executeJavaScript('document.getElementById("yeni")?.click()', true);
});
const second = await panelSoon((seen) => seen.title === 'İkinci sayfa');
check('a link asking for a new window opens in the pane, and no window is made', second !== null && second.url === `${siteBase}/ikinci` && second.windows === 1);
await page.locator('[data-browser-back]').click();
check('Back goes to the page before', (await panelSoon((seen) => seen.title === 'Sipariş 4711')) !== null);
// Added by the person's button, sent with the next message: the tool reads it in its block, the chat shows its name.
await page.locator('[data-browser-add]').click();
check(
  'Add the page puts it on the next message by its name; its text stays out of the window',
  (await shownSoon(page.locator('[data-chat-page]', { hasText: 'Sipariş 4711' }))) &&
    (await page.locator('[data-chat-page]').getAttribute('title')) === `${siteBase}/` &&
    !((await page.locator('body').textContent()) ?? '').includes('E2E-PANEL-24-ARALIK'),
);
const askedBeforePage = lmBodies.length;
await page.locator('[data-chat-input]').fill('bu siparişi özetle');
await page.keyboard.press('Enter');
await soon(() => lmBodies.length > askedBeforePage, 15_000);
const pageAsked = String(lmBodies.at(-1)?.messages?.at(-1)?.content ?? '');
check(
  'sent, the tool is told the person’s words and then the page, fenced as a page’s',
  lmBodies.length === askedBeforePage + 1 && pageAsked.startsWith('bu siparişi özetle') && pageAsked.includes('E2E-PANEL-24-ARALIK') && pageAsked.includes(`${siteBase}/`),
);
check(
  'the chat shows the message with the page’s name, never its text, and the next message has no page',
  (await shownSoon(page.locator('[data-chat-user-page]', { hasText: 'Sipariş 4711' }))) &&
    !((await page.locator('[data-chat-transcript]').textContent()) ?? '').includes('E2E-PANEL-24-ARALIK') &&
    (await page.locator('[data-chat-page]').count()) === 0,
);
// To a tool Cortex cannot hold to asking once a page is added (an ACP tool: the run's stand-in), the page goes only when
// the person, warned, says so. The chat list is where a new chat begins: the pane is closed for it, and kept its page.
await page.locator('[data-browser-close]').click();
await page.locator('[data-chat-new]').click();
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="test"]').click();
await page.locator('[data-browser-toggle]').click();
check('opened again, the pane has the page it had', (await panelSoon((seen) => seen.title === 'Sipariş 4711' && seen.visible)) !== null);
await page.locator('[data-browser-add]').click();
await shownSoon(page.locator('[data-chat-page]'));
await page.locator('[data-chat-input]').fill('bunu özetle');
await page.keyboard.press('Enter');
check(
  'to a tool not held to asking after a page, nothing is sent before the person is warned',
  (await shownSoon(page.locator('[data-note-confirm]', { hasText: 'Send it all the same' }))) && (await page.locator('[data-chat-user]', { hasText: 'bunu özetle' }).count()) === 0,
);
await page.keyboard.press('Escape');
check(
  'said no, nothing is sent: the words and the page stay on the message',
  (await page.locator('[data-note-confirm]').waitFor({ state: 'detached' }).then(() => true, () => false)) &&
    (await page.locator('[data-chat-page]').count()) === 1 &&
    (await page.locator('[data-chat-input]').inputValue()) === 'bunu özetle' &&
    (await page.locator('[data-chat-user]', { hasText: 'bunu özetle' }).count()) === 0,
);
await page.keyboard.press('Enter');
await page.locator('[data-note-confirm]').click();
check(
  'said yes, it is sent, the page shown by its name',
  (await shownSoon(page.locator('[data-chat-user]', { hasText: 'bunu özetle' }))) && (await shownSoon(page.locator('[data-chat-user-page]', { hasText: 'Sipariş 4711' }))) && (await page.locator('[data-chat-page]').count()) === 0,
);
await shownSoon(page.locator('[data-chat-text]', { hasText: 'Merhaba dünya' }));
// A dialog over the pane: the page, drawn above the window's own, is taken away while it is up.
await page.locator('[data-browser-forget]').click();
await shownSoon(page.locator('[data-note-confirm]'));
check('a dialog over the pane hides the page while it is up', (await panelSoon((seen) => seen.visible === false)) !== null);
await page.locator('[data-note-confirm]').click();
/** Zero once they are gone: the blank page is on the screen while the data behind it is still being deleted. */
const cookiesLeft = async () => {
  for (let tries = 0; ; tries += 1) {
    const left = await app.evaluate(async ({ session }) => (await session.fromPartition('persist:pyn-tarayici').cookies.get({})).length);
    if (!left || tries >= 40) return left;
    await page.waitForTimeout(100);
  }
};
check(
  'Delete browser data forgets the pages, their history and their cookies, and the pane asks for an address again',
  (await shownSoon(page.locator('[data-browser-start]'))) && (await cookiesLeft()) === 0 && !(await page.locator('[data-browser-back]').isEnabled()),
);
await page.locator('[data-browser-close]').click();
check('closed, the chat is as it was, with its list and the browser button', (await shownSoon(page.locator('[data-chat-list]'))) && (await page.locator('[data-browser-toggle]').count()) === 1);
site.close();

/*
  Pyn driving the browser (electron/services/browserAgent.ts): Claude Code's stand-in calls Pyn's browser tools on its
  own control channel, against a shop of this run's. The pane comes forward by itself and says what Pyn does; Pyn's
  script reads the page in a world of its own and the input is a person's (the DevTools protocol); a password field
  and the button that sends the order are asked on the chat's card, and the order refused is never sent; files land in
  Downloads/Pyn, a program never does.
*/
console.log('\nPyn drives the browser');
const shopHits = [];
const shopMessages = [];
const picture = Buffer.from(
  await app.evaluate(({ nativeImage }) => nativeImage.createFromBitmap(Buffer.alloc(120 * 120 * 4, 0x90), { width: 120, height: 120 }).toPNG().toString('base64')),
  'base64',
);
const shop = http.createServer((request, response) => {
  shopHits.push(`${request.method} ${request.url}`);
  const html = (body) => {
    response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    response.end(`<!doctype html><meta charset="utf-8">${body}`);
  };
  const url = new URL(request.url ?? '/', 'http://x');
  if (request.method === 'POST' && url.pathname === '/gonder') {
    let body = '';
    request.setEncoding('utf8');
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      shopMessages.push(body);
      response.end('ok');
    });
    return;
  }
  if (url.pathname === '/resim1.png' || url.pathname === '/resim2.png') {
    response.writeHead(200, { 'content-type': 'image/png' });
    response.end(picture);
  } else if (url.pathname === '/kurulum.exe') {
    response.writeHead(200, { 'content-type': 'application/octet-stream', 'content-disposition': 'attachment; filename="kurulum.exe"' });
    response.end('MZ');
  } else if (url.pathname === '/ara') html(`<title>Arama</title><h1>Sonuçlar: ${url.searchParams.get('q') ?? ''}</h1>`);
  else if (url.pathname === '/sepet')
    html('<title>Sepet</title><h1>Sepet</h1><form method="post" action="/odeme"><label>Şifre <input type="password" name="sifre"></label> <button>Siparişi tamamla</button></form>');
  else if (url.pathname === '/odeme') html('<title>Ödendi</title><p>Ödendi</p>');
  else if (url.pathname === '/mesaj')
    // A chat as Telegram Web has one: no form; an editable box where Enter sends, and a send button named by its label.
    html(
      '<title>Mesajlar</title><h1>Ayşe ile sohbet</h1><ul id="m"></ul>' +
        '<div id="k" contenteditable="true" role="textbox" aria-label="Mesaj" style="border:1px solid #888;min-height:2em"></div>' +
        '<button id="g" aria-label="Gönder">➤</button><script>' +
        'const k = document.getElementById("k");' +
        'const send = () => { const t = k.innerText.trim(); if (!t) return; fetch("/gonder", { method: "POST", body: t });' +
        ' const li = document.createElement("li"); li.textContent = t; document.getElementById("m").append(li); k.textContent = ""; };' +
        'k.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });' +
        'document.getElementById("g").addEventListener("click", send);</script>',
    );
  else
    html(
      '<title>Kitapçı</title><h1>Kitapçı</h1><form action="/ara"><input type="search" name="q" aria-label="Ara"></form>' +
        '<label>Ülke <select name="ulke"><option>Almanya</option><option>Türkiye</option></select></label>' +
        '<p><img src="/resim1.png" alt="Kapak bir" width="120" height="120"> <img src="/resim2.png" alt="Kapak iki" width="120" height="120"></p>' +
        '<p><a href="/sepet">Sepet</a></p>',
    );
});
await new Promise((done) => shop.listen(0, '127.0.0.1', done));
const shopBase = `http://127.0.0.1:${shop.address().port}`;
const pynDownloads = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-indirilenler-'));
await app.evaluate(({ app }, folder) => app.setPath('downloads', folder), pynDownloads);
const pynFolder = path.join(pynDownloads, 'Pyn');
await page.locator('[data-chat-new]').click();
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="test-claude"]').click();
check('before Pyn works in it, the browser is not beside the chat', (await page.locator('[data-browser-pane]').count()) === 0);
await page.locator('[data-chat-input]').fill(`gezgin ${shopBase}/`);
await page.keyboard.press('Enter');
const secretCard = page.locator('[data-chat-permission]', { hasText: 'secret field' });
check(
  'Pyn working in the browser brings it beside the chat, and the pane says what it does, with a Stop',
  (await shownSoon(page.locator('[data-browser-pane] [data-browser-agent="driving"]'), 20_000)) && (await page.locator('[data-browser-agent-stop]').isVisible()),
);
const lastSaid = async () => ((await page.locator('[data-chat-text]').last().textContent({ timeout: 2_000 }).catch(() => '')) ?? '').slice(0, 600);
check(
  'typing into a password field is asked on the chat’s card, which says the length and never the password',
  (await shownSoon(secretCard, 30_000)) &&
    ((await secretCard.locator('[data-chat-permission-title]').textContent()) ?? '').includes('“Şifre”') &&
    ((await secretCard.locator('[data-chat-permission-title]').textContent()) ?? '').includes('(8 characters)') &&
    !((await secretCard.textContent()) ?? '').includes('Gizli123') &&
    (await secretCard.locator('[data-chat-answer-option="allow_always"]').count()) === 0,
  await lastSaid(),
);
check(
  'while it asks, the pane says Pyn is asking in the chat',
  ((await page.locator('[data-browser-agent-step]').textContent({ timeout: 5_000 }).catch(() => '')) ?? '').includes('Asking you in the chat'),
);
await shoot('13c-tarayici-pyn.png');
await secretCard.locator('[data-chat-answer-option="allow_once"]').click();
const orderCard = page.locator('[data-chat-permission]', { hasText: 'Siparişi tamamla' });
check(
  'the button that sends the order is asked too, and says it sends the page’s form',
  (await shownSoon(orderCard, 20_000)) && ((await orderCard.textContent()) ?? '').includes('This sends the page') && ((await orderCard.textContent()) ?? '').includes(`${shopBase}/sepet`),
);
// While the order is asked, the basket is still in the pane, with the password typed in its field.
const typedPassword = await app.evaluate(({ BrowserWindow, session }) => {
  const own = session.fromPartition('persist:pyn-tarayici');
  const view = BrowserWindow.getAllWindows()[0].contentView.children.find((one) => one.webContents && one.webContents.session === own);
  return view.webContents.executeJavaScript('document.querySelector("input[type=password]")?.value ?? null', true);
});
check('the password allowed is in its field, typed as a person types', typedPassword === 'Gizli123', String(typedPassword));
await orderCard.locator('[data-chat-answer-option="reject_once"]').click();
const messageCard = page.locator('[data-chat-permission]', { hasText: 'To be sent: «Geçici şifren: Kx7-29»' });
check(
  'a message sent by Enter in a chat’s box, with no form, is asked, and the card says the whole message and the page',
  (await shownSoon(messageCard, 20_000)) && ((await messageCard.textContent()) ?? '').includes('(Mesajlar)'),
  await lastSaid(),
);
await shoot('13c-tarayici-mesaj.png');
await messageCard.locator('[data-chat-answer-option="allow_once"]').click();
const sendCard = page.locator('[data-chat-permission]', { hasText: 'In the message box (Mesajlar): «İkinci mesaj»' });
check('the chat’s send button is asked too, with what is in the box', await shownSoon(sendCard, 20_000), await lastSaid());
await sendCard.locator('[data-chat-answer-option="reject_once"]').click();
const driven = page.locator('[data-chat-text]', { hasText: 'gezgin:' });
await shownSoon(driven, 60_000);
const drivenText = (await driven.textContent()) ?? '';
check(
  'each step was done on the real page: opened, searched, back, chosen, pictures listed and one downloaded, a program refused, looked at, the basket opened, the password typed, the order refused, a message sent, another refused',
  drivenText.includes(
    'aç:tamam ara:tamam sonuç geri:tamam seç:tamam resimler:tamam indir:tamam program:hata resim:1 sepet:tamam şifre:tamam sipariş:hata sohbet:tamam mesaj:tamam yaz:tamam gönder:hata',
  ),
  drivenText,
);
check(
  'the search went through the page’s own form; the refused order was never sent; of the two messages, the one allowed went',
  shopHits.includes('GET /ara?q=kitap') && !shopHits.includes('POST /odeme') && shopMessages.join('|') === 'Geçici şifren: Kx7-29',
  `${shopHits.filter((hit) => hit.startsWith('POST')).join(', ')} · ${shopMessages.join('|')}`,
);
check(
  'files land in Downloads/Pyn: the picture, the page as a PDF, the table as Excel, the report; the program does not',
  drivenText.includes('pdf:tamam tablo:tamam rapor:tamam') &&
    fs.existsSync(path.join(pynFolder, 'kapak.png')) &&
    fs.readFileSync(path.join(pynFolder, 'kapak.png')).subarray(1, 4).toString() === 'PNG' &&
    fs.readFileSync(path.join(pynFolder, 'sepet.pdf')).subarray(0, 5).toString() === '%PDF-' &&
    fs.readFileSync(path.join(pynFolder, 'ziyaretler.xlsx')).subarray(0, 2).toString() === 'PK' &&
    fs.readFileSync(path.join(pynFolder, 'rapor.pdf')).subarray(0, 5).toString() === '%PDF-' &&
    !fs.readdirSync(pynFolder).some((name) => name.endsWith('.exe')),
  fs.existsSync(pynFolder) ? fs.readdirSync(pynFolder).join(', ') : 'no folder',
);
check(
  'the last file saved is said over the page, with its folder a click away',
  ((await page.locator('[data-browser-download="saved"]').textContent({ timeout: 5_000 }).catch(() => '')) ?? '').includes('rapor.pdf') &&
    (await page.locator('[data-browser-download-folder]').count()) === 1,
);
check('its turn over, the pane no longer says Pyn works', await page.locator('[data-browser-agent]').waitFor({ state: 'detached', timeout: 10_000 }).then(() => true, () => false));
check('the report window is gone: the app has its one window', (await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)) === 1);
await page.locator('[data-browser-close]').click();
shop.close();
fs.rmSync(pynDownloads, { recursive: true, force: true });

/*
  Talking with Pyn (shared/voiceCall.ts): a chat offers a voice call where the vault engine's voice typing holds one.
  The engine is stood in for (voiceStandIn's `ses sohbet`); the microphone is Chromium's stand-in, a tone, recorded by
  the hidden recording window as a real one is. What the helper says was heard goes to the chat as a spoken message,
  the tool is asked for an answer that reads well aloud, and once the answer is over the call listens again. Muted, the
  helper is told to stop listening; ended, its input is closed and it ends. Pyn's own voice is installed there, so the
  answer is said by the helper (its stand-in) and played in the window, and the helper hears on through it (what is
  said over Pyn: tests/voiceCallStore.test.ts). Windows only, as voice typing is.
*/
if (process.platform === 'win32' && (await page.evaluate(() => window.cortex.setup.status())).python) {
  console.log('\nTalking with Pyn');
  const talkDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-sesli-'));
  const talkLog = () => (fs.existsSync(path.join(talkDir, 'sohbet.log')) ? fs.readFileSync(path.join(talkDir, 'sohbet.log'), 'utf8').trim().split(/\r?\n/) : []);
  fs.writeFileSync(vaultNote('beyin.py'), voiceStandIn(talkDir));
  fs.writeFileSync(vaultNote('.beyin-version'), '1.99.0\n');
  // Pyn's own voice installed: the answer is said by the helper (`soyle`) and its sound played in the window.
  fs.writeFileSync(path.join(talkDir, 'dogal-ses.json'), '{"tamam": true}');
  // The settings read the voice status anew.
  await page.keyboard.press('Control+,');
  await page.waitForTimeout(1_500);
  await page.keyboard.press('Escape');
  await page.locator('[data-chat-new]').click();
  await page.locator('[data-chat-chip="cli"]').click();
  await page.locator('[data-chat-choice="test-claude"]').click();
  const talk = page.locator('[data-voice-start]');
  check('a chat offers a voice call where the engine’s voice typing holds one', await shownSoon(talk, 15_000));
  await talk.click();
  const listening = await shownSoon(page.locator('[data-voice-call="listening"]'), 20_000);
  check('the call takes the message field’s place, Pyn’s orb listening once the helper is warm', listening && (await page.locator('[data-chat-input]').count()) === 0, talkLog().join(' '));
  await shoot('13f-sesli-sohbet.png');
  check('the microphone is held for it and its sound reaches the helper', await soon(() => talkLog().includes('ses'), 15_000), talkLog().join(' '));
  check(
    'what was said goes to the chat as a spoken message, and the tool is asked for an answer to be read aloud',
    (await shownSoon(page.locator('[data-chat-user]', { hasText: 'merhaba sesli' }), 15_000)) &&
      (await page.locator('[data-chat-user-spoken]').count()) === 1 &&
      (await shownSoon(page.locator('[data-chat-text]', { hasText: 'sesli: evet.' }))),
  );
  check(
    'the answer is said in Pyn’s own voice: each sentence given to the helper in the window’s language',
    await soon(() => talkLog().some((one) => /^soyle en .*evet/.test(one)), 15_000),
    talkLog().join(' '),
  );
  check(
    'once the answer is over it listens again; with Pyn’s own voice the helper heard all along, told once',
    (await shownSoon(page.locator('[data-voice-call="listening"]'), 40_000)) && talkLog().filter((one) => one === 'dinle').length === 1 && !talkLog().includes('dur'),
    talkLog().join(' '),
  );
  await shoot('13f-sesli-sohbet-cevap.png');
  await page.locator('[data-voice-mute]').click();
  check(
    'muted, the helper is told to stop listening and the orb says so',
    (await page.locator('[data-voice-mute]').getAttribute('aria-pressed')) === 'true' && (await soon(() => talkLog().includes('dur'), 5_000)),
    talkLog().join(' '),
  );
  await page.locator('[data-voice-end]').click();
  check(
    'ended, the message field is back and the helper’s input is closed: it ends',
    (await shownSoon(page.locator('[data-chat-input]'))) && (await page.locator('[data-voice-call]').count()) === 0 && (await soon(() => talkLog().includes('bitti'), 10_000)),
    talkLog().join(' '),
  );
  /*
    A meeting written down (shared/meeting.ts), from the same window and with the same stand-in microphone: the words
    alone, so no model is asked. The computer's own sound is left out: Chromium's stand-in screen takes its place here.
  */
  await page.locator('[data-meeting-toggle]').click();
  const begin = page.locator('[data-meeting-begin]');
  // Who writes the note is asked only where several tools are ready; here one is, or none, and the words alone are taken.
  const several = page.locator('[data-meeting-tool="none"]');
  if (await several.count()) await several.click();
  else if (await page.locator('[data-meeting-only-words="false"]').count()) await page.locator('[data-meeting-only-words="false"]').click();
  await page.locator('[data-meeting-system]').click();
  await page.locator('[data-meeting-name]').fill('Shop opening');
  const early = await begin.isEnabled();
  await page.locator('[data-meeting-told]').check();
  check('a meeting begins only once the person says the others were told', !early && (await begin.isEnabled()));
  await shoot('13g-toplanti-basla.png');
  await begin.click();
  check(
    'it is written down in a bar over every view, each line as it is said, and no voice call is offered beside it',
    (await shownSoon(page.locator('[data-meeting-bar="recording"] [data-meeting-said]', { hasText: 'Açılış beş ocakta kalsın.' }), 20_000)) && (await talk.count()) === 0,
  );
  await shoot('13g-toplanti.png');
  await page.locator('[data-meeting-notes-toggle]').click();
  await page.locator('[data-meeting-notes]').fill('who has the sign?');
  await page.locator('[data-meeting-pause="pause"]').click();
  check('paused, it does not listen, and goes on when told', (await shownSoon(page.locator('[data-meeting-bar="paused"]'))) && (await page.locator('[data-meeting-pause="resume"]').click(), await shownSoon(page.locator('[data-meeting-bar="recording"]'))));
  await page.locator('[data-meeting-finish]').click();
  const words = await shownSoon(page.locator('[data-meeting-review="words"]'), 30_000);
  check('over, what would be kept is shown, and nothing is in the vault yet', words && !fs.existsSync(vaultNote('notes/meetings')));
  await shoot('13g-toplanti-not.png');
  await page.locator('[data-meeting-save]').click();
  const savedAt = Date.now();
  const saved = () => (fs.existsSync(vaultNote('notes/meetings')) ? fs.readdirSync(vaultNote('notes/meetings')) : []);
  check(
    'saved, the words are a note of the vault, marked as not to be taken for a source, and what the person wrote is one beside it',
    (await soon(() => saved().length === 2, 60_000)) &&
      saved().some((one) => /"trust": "untrusted"[\s\S]*Açılış beş ocakta kalsın\./.test(fs.readFileSync(vaultNote(`notes/meetings/${one}`), 'utf8'))) &&
      saved().some((one) => /## My notes\s+who has the sign\?/.test(fs.readFileSync(vaultNote(`notes/meetings/${one}`), 'utf8'))) && (await page.locator('[data-meeting-bar]').waitFor({ state: 'detached', timeout: 10_000 }).then(() => true, () => false)),
    // What the app said of it, where it did not come: the log of a run is all there is to read of another machine.
    `${saved().join(' ')} | ${((Date.now() - savedAt) / 1000).toFixed(1)} s | ${(await page.locator('[data-toast]').allInnerTexts()).join(' / ').replace(/\s+/g, ' ')}`,
  );
  await page.locator('[data-app-view="pyn"]').click();
  fs.rmSync(vaultNote('notes/meetings'), { recursive: true, force: true });
  await takeAway(vaultNote('beyin.py'));
  fs.rmSync(vaultNote('.beyin-version'));
  fs.rmSync(talkDir, { recursive: true, force: true });
}

/*
  Cortex Browser's link (electron/services/browserLink.ts, shared/browser-link-contract.json): a browser on this
  computer, stood in for by a socket of this run's, finds Cortex by the meeting file in the app's data, is let in once
  by the person on a card, and has its question answered by the tool last written to in Cortex - here Claude Code's
  stand-in. The conversation is a chat of Cortex's, marked as the browser's; a page added to a question is shown by its
  name, and the card asked after it says so and offers no leave for good. The leave is taken back in the settings.
*/
console.log('\nCortex Browser');
await page.locator('[data-chat-new]').click();
await page.locator('[data-chat-chip="cli"]').click();
await page.locator('[data-chat-choice="test-claude"]').click();
await page.locator('[data-chat-input]').fill('merhaba');
await page.keyboard.press('Enter');
await shownSoon(page.locator('[data-chat-text]', { hasText: 'Merhaba dünya' }));
await page.locator('[data-chat-send]').waitFor();
const meetingFile = path.join(userData, 'browser-link.json');
const readMeeting = () => JSON.parse(fs.readFileSync(meetingFile, 'utf8'));
const mainPid = await app.evaluate(() => process.pid);
check(
  'Cortex writes its meeting file at its start, and listens for no browser until it is asked to',
  readMeeting().version === 1 && readMeeting().pipe === null && typeof readMeeting().exe === 'string' && readMeeting().pid === mainPid && JSON.parse(fs.readFileSync(path.join(userData, 'settings.json'), 'utf8')).browserLink === null,
);
/*
  The browser starts Cortex hidden and with the link opened when it finds no pipe to connect to (`Cortex.exe --gizli
  --tarayici`). Started so while Cortex runs, the second launch hands its arguments to the one that runs and goes: the
  window is left as it was, not brought to the front, and the listener is opened and kept on from then.
*/
const shownBefore = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].isVisible());
await app.evaluate(({ app: electronApp }) => {
  globalThis.cortexSecond = null;
  electronApp.on('second-instance', (_event, argv) => {
    globalThis.cortexSecond = argv;
  });
});
// Counted as windows, not as Playwright's pages: the browser pane's page, made earlier in the run, is one of those.
const secondExit = await new Promise((done) => {
  const second = spawn(electronBinary, [...launchArgs, '--gizli', '--tarayici'], { env: launchEnv, stdio: 'ignore' });
  second.on('exit', (code) => done(code));
  second.on('error', () => done(-1));
});
let secondArgv = null;
for (const end = Date.now() + 20_000; Date.now() < end && !secondArgv; await new Promise((done) => setTimeout(done, 100))) secondArgv = await app.evaluate(() => globalThis.cortexSecond);
check(
  'started a second time with --gizli, Cortex stays as it was: the launch is heard, and no window comes to the front',
  secondExit !== -1 && Array.isArray(secondArgv) && secondArgv.includes('--gizli') && (await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].isVisible())) === shownBefore && (await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)) === 1,
);
check(
  'and with --tarayici it opens the link: the meeting file names a pipe now, and the link is kept on',
  (await soon(() => typeof readMeeting().pipe === 'string' && readMeeting().pipe.length > 0)) && readMeeting().pid === mainPid && JSON.parse(fs.readFileSync(path.join(userData, 'settings.json'), 'utf8')).browserLink === 'on',
);
const meeting = readMeeting();
/** The browser's end: every line Cortex writes, and whether the link was closed. */
const browserHeard = [];
let browserClosed = false;
const browserSocket = net.connect(meeting.pipe);
await new Promise((done, failed) => {
  browserSocket.once('connect', done);
  browserSocket.once('error', failed);
});
{
  let rest = '';
  browserSocket.setEncoding('utf8');
  browserSocket.on('data', (chunk) => {
    rest += chunk;
    for (let at = rest.indexOf('\n'); at >= 0; at = rest.indexOf('\n')) {
      browserHeard.push(JSON.parse(rest.slice(0, at)));
      rest = rest.slice(at + 1);
    }
  });
  browserSocket.on('error', () => undefined);
  browserSocket.on('close', () => (browserClosed = true));
}
const browserSay = (message) => browserSocket.write(`${JSON.stringify(message)}\n`);
const browserEvents = (id) => browserHeard.filter((one) => one.type === 'event' && one.id === id);
const browserEnded = (id) => soon(() => browserEvents(id).some((one) => one.kind === 'done' || one.kind === 'error'), 30_000);
browserSay({ type: 'hello', protocol: 1, client: 'cortex-browser', client_version: '0.0.1', token: null });
await soon(() => browserHeard.some((one) => one.type === 'pairing'));
const pairingCode = browserHeard.find((one) => one.type === 'pairing')?.code;
check(
  'a browser that connects for the first time is told to wait, with a code, and the person is asked on a card that shows the same code',
  browserHeard[0]?.state === 'waiting' &&
    /^\d{4}$/.test(String(pairingCode)) &&
    (await shownSoon(page.locator('[data-browser-link-ask]'))) &&
    (await page.locator('[data-browser-link-code]').textContent())?.trim() === pairingCode &&
    !browserHeard.some((one) => one.type === 'hello_ok'),
);
await shoot('13c-browser-ask.png');
await page.locator('[data-browser-link-allow]').click();
await soon(() => browserHeard.some((one) => one.type === 'hello_ok'));
const welcomed = browserHeard.find((one) => one.type === 'hello_ok') ?? {};
const keptSettings = fs.readFileSync(path.join(userData, 'settings.json'), 'utf8');
check(
  'allowed, it is given a token, and told the tool and the vault that answer; Cortex keeps the token’s digest alone',
  typeof welcomed.token === 'string' &&
    welcomed.token.length >= 43 &&
    welcomed.protocol === 1 &&
    welcomed.tool?.id === 'test-claude' &&
    // How it asks leave, and that a page added holds it to asking (shared/browserLink.ts, LinkTool).
    welcomed.tool?.permission === 'ask' &&
    welcomed.tool?.can_ask === true &&
    welcomed.vault_name === path.basename(vaultDir) &&
    !keptSettings.includes(welcomed.token) &&
    JSON.parse(keptSettings).browserLinkToken === createHash('sha256').update(String(welcomed.token)).digest('hex') &&
    (await page.locator('[data-browser-link-ask]').count()) === 0,
);
browserSay({ type: 'ask', id: 'a1', conversation: 'e2e-c1', text: 'tarayıcıdan merhaba, planı düzenle', page: null });
await browserEnded('a1');
const firstAnswer = browserEvents('a1');
check(
  'its question is answered by the tool last written to in Cortex: starting, thinking, answering, the words, done',
  firstAnswer.filter((one) => one.kind === 'status').map((one) => one.phase).join() === 'starting,thinking,answering' &&
    // The tool that answers is said with the first status, and once.
    firstAnswer[0]?.tool?.id === 'test-claude' &&
    firstAnswer[0]?.tool?.can_ask === true &&
    firstAnswer.filter((one) => one.tool).length === 1 &&
    // Without a page, a note of the vault is Pyn's to edit unasked, as in any chat of Cortex's.
    firstAnswer.filter((one) => one.kind === 'text').map((one) => one.text).join('') === 'düzenledim: sormadan. Merhaba dünya, [[Ideas]] notuna baktım.' &&
    !firstAnswer.some((one) => one.kind === 'permission') &&
    firstAnswer.at(-1)?.kind === 'done' &&
    firstAnswer.at(-1)?.cancelled === false &&
    !JSON.stringify(browserHeard).includes('Düşünüyorum'),
  JSON.stringify(firstAnswer).slice(0, 800),
);
const browserChatItem = page.locator('[data-chat-item]', { has: page.locator('[data-chat-origin="browser"]', { hasText: /^(Tarayıcı|Browser)$/ }) });
check('the conversation is in Cortex’s chat list, marked as the browser’s', (await shownSoon(browserChatItem)) && (await browserChatItem.count()) === 1);
await browserChatItem.click();
check(
  'and reads there as any chat: the question, and Pyn’s answer',
  (await shownSoon(page.locator('[data-chat-user]', { hasText: 'tarayıcıdan merhaba, planı düzenle' }))) && (await shownSoon(page.locator('[data-chat-text]', { hasText: 'Merhaba dünya' }))),
);
// A page added to the next question, a step the tool asks leave for, and the same edit of a note as before.
browserSay({ type: 'ask', id: 'a2', conversation: 'e2e-c1', text: 'izin iste, bu sayfaya göre planı düzenle', page: { title: 'Örnek sayfa', url: 'https://example.com/yazi', text: 'E2E-SAYFA-METNI', truncated: false } });
await soon(() => browserEvents('a2').some((one) => one.kind === 'permission'), 30_000);
const browserCard = browserEvents('a2').find((one) => one.kind === 'permission')?.permission ?? {};
check(
  'a page added to a question is shown in the chat by its title and address, never its text',
  (await shownSoon(page.locator('[data-chat-user-page]', { hasText: 'Örnek sayfa' }))) &&
    (await page.locator('[data-chat-user-page]').getAttribute('title')) === 'https://example.com/yazi' &&
    !(await page.locator('[data-chat-transcript]').textContent()).includes('E2E-SAYFA-METNI'),
);
check(
  'the card after it says so, here and in the browser, and neither offers to allow for good',
  (await shownSoon(page.locator('[data-chat-permission] [data-chat-permission-after-page]'))) &&
    (await page.locator('[data-chat-permission] [data-chat-answer-option="allow_once"]').count()) === 1 &&
    (await page.locator('[data-chat-permission] [data-chat-answer-option="allow_always"]').count()) === 0 &&
    browserCard.after_page === true &&
    Array.isArray(browserCard.options) &&
    browserCard.options.map((one) => one.kind).join() === 'allow_once,reject_once',
);
await shoot('13d-browser-card.png');
await page.locator('[data-chat-permission] [data-chat-answer-option="allow_once"]').click();
check(
  'answered on the card in Cortex, the browser’s card is closed with what was chosen',
  await soon(() => browserEvents('a2').some((one) => one.kind === 'permission_closed' && one.permission === browserCard.id && one.option === 'allow')),
);
// The note Pyn edited unasked a moment ago: with a page in the conversation, the same edit is asked for.
await soon(() => browserEvents('a2').filter((one) => one.kind === 'permission').length === 2, 30_000);
const editCard = browserEvents('a2').filter((one) => one.kind === 'permission')[1]?.permission ?? {};
check(
  'once a page is in the conversation, an edit of a note is no longer made unasked: it comes as a card, here and in the browser',
  editCard.title === 'Edit Notes/Plan.md' &&
    editCard.after_page === true &&
    (await shownSoon(page.locator('[data-chat-permission] [data-chat-permission-title]', { hasText: 'Edit Notes/Plan.md' }))),
);
await page.locator('[data-chat-permission] [data-chat-answer-option="allow_once"]').click();
await browserEnded('a2');
check(
  'and the answer goes on once the person has allowed each step',
  browserEvents('a2').filter((one) => one.kind === 'text').map((one) => one.text).join('').startsWith('izin: allow. düzenledim: allow.') && browserEvents('a2').at(-1)?.kind === 'done',
);
// "Save to Cortex": this vault has no engine yet, and the browser is told so in a sentence rather than left waiting.
browserSay({ type: 'capture', id: 'k1', title: 'Örnek sayfa', url: 'https://example.com/yazi', note: 'sonra bak' });
await soon(() => browserHeard.some((one) => one.type === 'captured' && one.id === 'k1'), 30_000);
const browserKept = browserHeard.find((one) => one.type === 'captured' && one.id === 'k1') ?? {};
check('a page it asks to keep is answered: here, that the vault cannot keep it yet', browserKept.ok === false && browserKept.code === 'capture_failed' && typeof browserKept.detail === 'string' && browserKept.detail.length > 0);
// The settings say the link as it is, and take the leave back.
await page.locator('[data-settings-open]').click();
const linkSection = page.locator('[data-settings-section="browser-link"]');
await settingsPart('browser');
await linkSection.scrollIntoViewIfNeeded();
check('the settings say a browser is connected', await shownSoon(linkSection.locator('[data-browser-link-state="connected"]')));
await shoot('13e-browser-settings.png');
await linkSection.locator('[data-browser-link-unpair]').click();
check(
  '"Remove permission" closes the browser’s link and forgets its token',
  (await shownSoon(linkSection.locator('[data-browser-link-state="none"]'))) &&
    (await soon(() => browserClosed)) &&
    browserHeard.at(-1)?.type === 'bye' &&
    browserHeard.at(-1)?.reason === 'unpaired' &&
    JSON.parse(fs.readFileSync(path.join(userData, 'settings.json'), 'utf8')).browserLinkToken === null &&
    (await linkSection.locator('[data-browser-link-unpair]').count()) === 0,
);
// The switch: off, nothing listens and the file names no pipe; on again, it is another pipe.
await linkSection.locator('[data-browser-link-on]').click();
check(
  'switched off in the settings, the listener is closed: the meeting file names no pipe and says the person closed it, and so do the settings',
  (await shownSoon(linkSection.locator('[data-browser-link-on="off"]'))) &&
    (await soon(() => readMeeting().pipe === null && readMeeting().off === true)) &&
    JSON.parse(fs.readFileSync(path.join(userData, 'settings.json'), 'utf8')).browserLink === 'off' &&
    (await shownSoon(linkSection.locator('[data-browser-link-turned-off]'))),
);
// The browser starts Cortex for the link again, as it does when it finds no pipe: closed by the person, it stays closed.
await app.evaluate(() => {
  globalThis.cortexSecond = null;
});
await new Promise((done) => {
  const again = spawn(electronBinary, [...launchArgs, '--gizli', '--tarayici'], { env: launchEnv, stdio: 'ignore' });
  again.on('exit', done);
  again.on('error', done);
});
let againArgv = null;
for (const end = Date.now() + 20_000; Date.now() < end && !againArgv; await new Promise((done) => setTimeout(done, 100))) againArgv = await app.evaluate(() => globalThis.cortexSecond);
// The launch was heard; whatever it would have opened has had its time to open.
await new Promise((done) => setTimeout(done, 500));
check(
  'a link the person closed is not opened by the browser starting Cortex for it',
  Array.isArray(againArgv) &&
    againArgv.includes('--tarayici') &&
    readMeeting().pipe === null &&
    readMeeting().off === true &&
    JSON.parse(fs.readFileSync(path.join(userData, 'settings.json'), 'utf8')).browserLink === 'off' &&
    (await linkSection.locator('[data-browser-link-on="off"]').count()) === 1,
);
await linkSection.locator('[data-browser-link-on]').click();
check(
  'switched on again by the person, it listens under a name drawn anew, and the file says nothing of having been closed',
  (await shownSoon(linkSection.locator('[data-browser-link-on="on"]'))) &&
    (await soon(() => typeof readMeeting().pipe === 'string' && readMeeting().pipe !== meeting.pipe)) &&
    !('off' in readMeeting()) &&
    (await linkSection.locator('[data-browser-link-turned-off]').count()) === 0,
);
const lastPipe = readMeeting().pipe;
await page.keyboard.press('Escape');
await page.locator('[data-settings]').waitFor({ state: 'detached' });
browserSocket.destroy();

/*
  Pyn on a server (electron/services/hermesChat.ts, src/chat/HermesSection.tsx): set up in the
  sign-ins - its address, its profile, its key, never shown again - then offered in the tool chip
  as Pyn. A session begun on a phone is continued from its last messages; a new chat begins one
  with its first message; a command it asks leave for is the same card. To the person it is Pyn:
  the name of the agent behind it is nowhere on screen.
*/
// Pyn on a server keeps its key with the system's store (safeStorage). A machine with no unlocked keyring (a server run
// with CORTEX_HEADLESS=1) has none: there the key cannot be kept, and the section is skipped and said so - before, the
// run stopped at its first check and nothing after it was ever checked there. Windows CI always has the store.
const keyStore = await app.evaluate(({ safeStorage }) => safeStorage.isEncryptionAvailable());
if (keyStore || process.env.CORTEX_HEADLESS !== '1') {
  console.log('\nPyn on a server');
  await page.locator('[data-app-view="pyn"]').click();
  await page.locator('[data-chat-new]').click();
  await page.locator('[data-chat-chip="cli"]').click();
  check('it is not offered in the tool chip before its address is given', (await page.locator('[data-chat-choice="hermes"]').count()) === 0);
  await page.locator('[data-chat-chip-footer]').click();
  const hermesCard = page.locator('[data-auth-tool="hermes"]');
  await hermesCard.waitFor();
  // Written as the server's page or Hermes's own path would have it: the closing `/` and `/p/…/` are taken off.
  await hermesCard.locator('[data-hermes-url]').fill(`${hermesBase}/`);
  await hermesCard.locator('[data-hermes-profile]').fill('/p/pyn/');
  await hermesCard.locator('[data-hermes-key]').fill(HERMES_KEY);
  await hermesCard.locator('[data-hermes-save]').click();
  check(
    'its address, profile and key are saved; the key is not shown again, nor kept as written',
    (await shownSoon(hermesCard.locator('[data-hermes-test]'))) &&
      (await hermesCard.locator('[data-hermes-key]').inputValue()) === '' &&
      (await hermesCard.locator('[data-hermes-url]').inputValue()) === hermesBase &&
      (await hermesCard.locator('[data-hermes-profile]').inputValue()) === 'pyn' &&
      !(await page.evaluate(() => document.body.innerHTML)).includes(HERMES_KEY) &&
      !fs.readFileSync(path.join(userData, 'keys.json'), 'utf8').includes(HERMES_KEY),
  );
  await hermesCard.locator('[data-hermes-test]').click();
  check('the connection is tried as a chat asks it: the sessions it lists are counted', await shownSoon(page.locator('[data-toast="success"]', { hasText: 'Pyn answered. Recent sessions: 1' })));
  await shoot('15b-pyn-server-setup.png');
  await page.keyboard.press('Escape');
  await page.locator('[data-auth-list]').waitFor({ state: 'detached' });
  await page.locator('[data-chat-chip="cli"]').click();
  await page.locator('[data-chat-choice="hermes"]').click();
  check(
    'then it is offered as Pyn on the server, its sessions on a chip before the first message',
    (await shownSoon(page.locator('[data-chat-chip="session"]'))) && (await page.locator('[data-chat-chip="cli"]').textContent())?.trim() === 'Pyn on the server',
  );
  await page.locator('[data-chat-chip="session"]').click();
  check('the session begun on the phone is listed by its title', await shownSoon(page.locator('[data-chat-choice="phone_1"]', { hasText: 'Telefondan' })));
  await page.locator('[data-chat-choice="phone_1"]').click();
  check(
    'chosen, it is shown from its last messages, the person’s and Pyn’s',
    (await shownSoon(page.locator('[data-chat-text]', { hasText: 'Yarın 10:00 diş hekimi.' }))) && (await page.locator('[data-chat-user]', { hasText: 'yarın ne var' }).count()) === 1,
  );
  await page.locator('[data-chat-input]').fill('masaüstünden devam');
  await page.keyboard.press('Enter');
  check(
    'and the next message goes on in it, under the profile, with the key; the answer streamed in',
    (await shownSoon(page.locator('[data-chat-text]', { hasText: 'Masaüstünden merhaba.' }))) &&
      hermesSeen.some((one) => one.method === 'POST' && one.route === '/api/sessions/phone_1/chat/stream' && one.profile === 'pyn' && one.auth === `Bearer ${HERMES_KEY}` && one.body?.input === 'masaüstünden devam') &&
      !hermesSeen.some((one) => one.method === 'POST' && one.route === '/api/sessions'),
  );
  await shoot('13c-pyn-server.png');
  await page.locator('[data-chat-send]').waitFor();
  await page.locator('[data-chat-new]').click();
  await page.locator('[data-chat-chip="cli"]').click();
  await page.locator('[data-chat-choice="hermes"]').click();
  await page.locator('[data-chat-input]').fill('izin iste');
  await page.keyboard.press('Enter');
  check(
    'a new chat begins a session of its own with its first message, marked as begun here',
    await soon(() => hermesSeen.some((one) => one.method === 'POST' && one.route === '/api/sessions' && one.body?.source === 'cortex-desktop')),
  );
  check(
    'a command it asks leave for is the same card, with the choices it offers',
    (await shownSoon(page.locator('[data-chat-permission]'))) && (await page.locator('[data-chat-answer-option]').count()) === 3,
  );
  await page.locator('[data-chat-answer-option="allow_once"]').click();
  check('and the answer reaches it', await shownSoon(page.locator('[data-chat-text]', { hasText: 'izin: once' })));
  check('the name of the agent behind it is nowhere on screen', !(await page.evaluate(() => document.body.innerText)).includes('Hermes'));
  await page.locator('[data-chat-send]').waitFor();
} else {
  console.log('\nPyn on a server\n  skip no unlocked keyring here (safeStorage): its key cannot be kept; checked on Windows CI');
}
await page.locator('[data-app-view="graph"]').click();
await page.waitForTimeout(1_500);
const graphSize = await page.locator('[data-notes-graph="vault"]').evaluate((element) => ({ nodes: Number(element.dataset.graphNodes), edges: Number(element.dataset.graphEdges) }));
check('the graph draws the vault’s notes and the links between them', graphSize.nodes >= 4 && graphSize.edges >= 2);
await page.locator('[data-notes-graph="vault"] [data-graph-toggle="receipts"]').click();
await page.waitForTimeout(500);
const withReceipts = await page.locator('[data-notes-graph="vault"]').evaluate((element) => Number(element.dataset.graphNodes));
check('receipts are left out of the vault’s graph until asked for', withReceipts === graphSize.nodes + 1);
await page.locator('[data-notes-graph="vault"] [data-graph-toggle="receipts"]').click();

// Its guide (src/notes/GraphGuide.tsx), beside it: what the graph is and what to do from it. 30 October: a person
// who opened the graph did not know what it was for.
const guide = page.locator('[data-notes-graph="vault"] [data-graph-guide]');
const stat = async (key) => Number(await guide.locator(`[data-graph-stat="${key}"] span`).first().textContent());
check('beside the graph, a guide says how many notes and links there are', (await guide.isVisible()) && (await stat('notes')) >= 4 && (await stat('links')) >= 2);
const waiting = guide.locator('[data-graph-section="unlinked"] [data-graph-note]').first();
const waitingPath = (await waiting.getAttribute('data-graph-note')) ?? '';
await waiting.hover();
check(
  'a note it lists as waiting for a link lights its point when hovered, and the corner says what it is',
  waitingPath !== '' && (await page.locator('[data-graph-hovered]').getAttribute('data-graph-hovered')) === waitingPath,
);
await page.locator('[data-notes-graph="vault"] [data-graph-guide] h2').hover();
check('and lets it go when the pointer leaves', await page.locator('[data-graph-hovered]').waitFor({ state: 'detached', timeout: 3_000 }).then(() => true, () => false));
const drafts = guide.locator('[data-graph-folder="Drafts"]');
await drafts.click();
const chosen = (await drafts.getAttribute('aria-pressed')) === 'true';
await drafts.click();
check('a folder chosen in its key is marked, and chosen again let go', chosen && (await drafts.getAttribute('aria-pressed')) === 'false');
await guide.locator('[data-graph-guide-fold]').click();
const folded = (await guide.count()) === 0 && (await page.locator('[data-graph-guide-open]').isVisible());
await page.locator('[data-graph-guide-open]').click();
check('the guide folds away and comes back', folded && (await guide.isVisible()));
await guide.locator('[data-graph-ask-pyn]').click();
const asked = await page
  .locator('[data-chat-input]')
  .inputValue({ timeout: 5_000 })
  .catch(() => '');
check(
  'asking Pyn to link them puts the request, naming them, in a new chat’s field, and does not send it',
  (await page.locator('[data-app-view="pyn"]').getAttribute('aria-pressed')) === 'true' && asked.includes(`[[${waitingPath.replace(/[.]md$/i, '')}]]`),
);
await page.locator('[data-chat-input]').fill('');
await page.locator('[data-app-view="graph"]').click();
await shoot('06-graph.png');

/*
  The office (src/office/): Claude Design's drawings and engine in their own
  tab. A room clicked shows what goes on in it with the vault's own counts; a
  character's chip opens its card; the gear, the office's settings.
*/
console.log('\nOffice');
await page.locator('[data-app-view="office"]').click();
check('the office opens in its own tab, its map drawn and its log begun', (await shownSoon(page.locator('[data-office-view] [data-ofis-canvas]'))) && (await page.locator('[data-ofis-line]').count()) >= 1);
check('and greets the person as they asked to be addressed', (await page.locator('[data-ofis-line]').allTextContents()).some((line) => line.includes('Tolga Bey')));
await page.waitForTimeout(1_500);
await shoot('16-office.png');
// The brain around the map is fitted to the canvas and centred (the frame is 1168 by 832, the map
// 976 by 672 inside it at 96, 48): Pyn's room's middle (tile 7, 8) is found from the canvas's size.
const officeBox = await page.locator('[data-ofis-canvas]').boundingBox();
if (officeBox) {
  const zoom = Math.min(4, Math.min(officeBox.width / 1168, officeBox.height / 832));
  await page.mouse.click(officeBox.x + officeBox.width / 2 + (7 * 16 + 8 - 488) * zoom, officeBox.y + officeBox.height / 2 + (8 * 16 + 8 - 368) * zoom);
}
check(
  'a room clicked says what goes on in it, counted from the vault',
  (await shownSoon(page.locator('[data-ofis-room="pyn"]'))) && /\d+ notes changed today/.test((await page.locator('[data-ofis-room-status]').textContent()) ?? ''),
);
// The manager is the vault's owner, and Tolga, who wrote Cortex, has a desk of his own.
check(
  'the office and its manager carry the name the person gave, Tolga is at his desk',
  ((await page.locator('[data-ofis-name]').textContent()) ?? '').includes("Tolga Bey's brain") &&
    ((await page.locator('[data-ofis-chip="mudur"]').textContent()) ?? '').includes('Tolga Bey') &&
    ((await page.locator('[data-ofis-chip="tolga"]').textContent()) ?? '').includes('Tolga'),
);
await page.locator('[data-ofis-chip="tolga"]').click();
await page.waitForTimeout(900);
await shoot('16b-office-tolga.png');
await page.locator('[data-ofis-chip="defne"]').click();
check(
  'a character’s chip opens its card, with the tool it works with',
  (await shownSoon(page.locator('[data-ofis-card="defne"]'))) && ((await page.locator('[data-ofis-card="defne"]').textContent()) ?? '').includes('Works with Claude'),
);
await page.waitForTimeout(800);
await shoot('17-office-card.png');
await page.locator('[data-ofis-gear]').click();
check('the gear opens the office’s settings, live conversations off', (await shownSoon(page.locator('[data-ofis-settings]'))) && (await page.locator('[data-ofis-live]').getAttribute('aria-checked')) === 'false');
// Live conversations by a model chosen here: LM Studio's stand-in writes one about the vault's notes, and the team says it.
await page.locator('[data-ofis-live]').click();
await page.locator('[data-ofis-tool="lmstudio"]').click();
check('the tool’s models are offered, the loaded one marked', await shownSoon(page.locator('[data-ofis-model="qwen-e2e"]')));
await page.locator('[data-ofis-model="qwen-e2e"]').click();
await page.locator('[data-ofis-talk]').click();
check(
  'and the model chosen writes the team a conversation, said in the office and logged',
  (await shownSoon(page.locator('[data-ofis-line]', { hasText: '«Plan» notuna dipnot lazım.' }), 15_000)) &&
    lmBodies.some((one) => one.stream === false && one.model === 'qwen-e2e' && JSON.stringify(one.messages).includes('Defne')),
);
await shoot('18-office-settings.png');
// The same choice in the app's settings (Settings → Office): one choice, changed in either place.
await page.keyboard.press('Escape');
await page.keyboard.press('Control+,');
const officeSection = page.locator('[data-settings-section="office"]');
await settingsPart('office');
check(
  'the app’s settings show the office’s choice: live, LM Studio, the model chosen',
  (await shownSoon(officeSection.locator('[data-settings-office-model]'))) &&
    (await officeSection.locator('[data-settings-office-live]').getAttribute('aria-checked')) === 'true' &&
    (await officeSection.locator('[data-settings-office-tool="lmstudio"]').getAttribute('aria-pressed')) === 'true' &&
    (await officeSection.locator('[data-settings-office-model]').inputValue()) === 'qwen-e2e',
);
await officeSection.locator('[data-settings-office-every="30"]').click();
await officeSection.scrollIntoViewIfNeeded();
await page.waitForTimeout(300);
await shoot('07d-settings-office.png');
await page.keyboard.press('Escape');
await page.locator('[data-ofis-gear]').click();
check('and a change made there is the office’s too', ((await page.locator('.ofis-segments button[aria-pressed="true"]').textContent()) ?? '').includes('30'));
await page.locator('[data-ofis-live]').click();
await page.keyboard.press('Escape');
check('and Escape closes them', await page.locator('[data-ofis-settings]').waitFor({ state: 'detached', timeout: 3_000 }).then(() => true, () => false));
check(
  'nothing was written into what is hidden',
  fs.readFileSync(vaultNote('.hidden/Secret.md'), 'utf8') === hiddenBefore && fs.readFileSync(vaultNote('.obsidian/workspace.json'), 'utf8') === obsidianBefore,
);
// The graph left in front: the app opens on it again, with neither the notes nor the chat drawn to read the vault for it.
await page.locator('[data-app-view="graph"]').click();

/*
  Last before the restart, because Playwright waits for a navigation it saw
  begin even when the app refused it: the page asks to go to the network, and
  the main process says where it still is.
*/
await page.evaluate(() => {
  window.location.href = 'https://example.com/';
});
await page.waitForTimeout(800);
const stillAt = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map((one) => one.webContents.getURL()));
check('and the page does not navigate away', stillAt.length === 1 && stillAt[0].startsWith('file:') && stillAt[0].endsWith('/dist/index.html'));
check('what it asked for went to the system’s browser instead (stood in for: nothing was opened)', (await openedOutside()).filter((url) => url === 'https://example.com/').length === 2);

/*
  Closed and opened again: the vault and the language are the app's own
  settings, in its data folder, and the window opens where it was.
*/
console.log('\nOpened again');
await app.close();
check(
  'closed, Cortex leaves its meeting file: the browser finds the program to start by it; it names no pipe, and nothing listens on the last one',
  fs.existsSync(meetingFile) &&
    typeof readMeeting().exe === 'string' &&
    readMeeting().pipe === null &&
    !('off' in readMeeting()) &&
    (await new Promise((done) => {
      const probe = net.connect(lastPipe);
      probe.once('connect', () => (probe.destroy(), done(false)));
      probe.once('error', () => done(true));
    })),
);
app = await launch();
page = await app.firstWindow();
await page.waitForLoadState('domcontentloaded');
await holdBrowser();
listen(page);
check('the vault chosen is opened again, with nothing to choose', await shownSoon(page.locator('[data-vault-screen]'), 30_000));
check(
  'on the graph, as it was left, and it draws the vault’s notes with nothing else opened to read them',
  (await page.locator('[data-app-view="graph"]').getAttribute('aria-pressed')) === 'true' &&
    (await page
      .waitForFunction(() => Number(document.querySelector('[data-notes-graph="vault"]')?.getAttribute('data-graph-nodes')) >= 4, null, { timeout: 10_000 })
      .then(
        () => true,
        () => false,
      )) &&
    (await page.locator('[data-notes-view]').count()) === 0 &&
    (await page.locator('[data-chat-view]').count()) === 0,
);
check('in the language chosen', (await page.evaluate(() => document.documentElement.lang)) === 'en');
check(
  'opened again with the link kept on, it listens without being asked, under another name, for the process that runs now',
  (await soon(() => readMeeting().pid !== meeting.pid && typeof readMeeting().pipe === 'string')) && readMeeting().pipe !== lastPipe && readMeeting().pipe !== meeting.pipe,
);
check('and the settings file is in the app’s data, not in the vault', fs.existsSync(path.join(userData, 'settings.json')) && !fs.readdirSync(vaultDir).includes('settings.json'));

// The policy's refusals of the probes above are what was asked for; anything else the window logged is a fault.
const unexpected = consoleErrors.filter((text) => !text.includes('https://example.com/'));
check('the window logged no errors but the refusals asked for', unexpected.length === 0 && consoleErrors.length >= 2);
if (unexpected.length) console.log(unexpected.map((e) => `       ${e}`).join('\n'));

await page.locator('[data-app-view="notes"]').click();
const notesAgain = page.locator('[data-notes-view]');
await notesAgain.waitFor();

/*
  Another vault chosen while the note open is in conflict (src/notes/NotePane.tsx):
  what was typed is kept beside the note in the vault it was read from, and the
  pane left writes nothing into the vault chosen - here a copy of this one, its
  note at the same path as this one was read, which a save over that version
  would have gone through.
*/
const otherVault = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-e2e-other-')));
fs.mkdirSync(path.join(otherVault, 'Drafts'));
fs.writeFileSync(path.join(otherVault, 'Drafts', 'E2E Switch.md'), '# Switch\n\nbase');
const chooseVaultTo = async (dir) => {
  await app.evaluate(({ dialog }, dir) => {
    dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [dir] });
  }, dir);
  await page.locator('[data-settings-open]').click();
  await settingsPart('general');
  await page.locator('[data-settings-vault-change]').click();
  const named = await page
    .waitForFunction((name) => document.querySelector('[data-settings-vault]')?.textContent === name, path.basename(dir), { timeout: 10_000 })
    .then(() => true, () => false);
  await page.keyboard.press('Escape');
  return named;
};
await page.keyboard.press('Control+o');
await notesAgain.locator('[data-notes-switcher-input]').fill('E2E Switch');
await page.keyboard.press('Enter');
await shownSoon(notesAgain.locator('[data-note-pane="Drafts/E2E Switch.md"]'));
if ((await notesAgain.locator('[data-note-mode="edit"]').getAttribute('aria-pressed')) !== 'true') await notesAgain.locator('[data-note-mode="edit"]').click();
await notesAgain.locator('.cm-content').click();
await page.keyboard.press('Control+End');
await page.keyboard.type(' mine');
fs.writeFileSync(vaultNote('Drafts/E2E Switch.md'), '# Switch\n\nfrom outside');
const switchConflict = await shownSoon(notesAgain.locator('[data-note-banner="conflict"]'));
const counted = (await holdChannel('notes:save')) && (await holdChannel('notes:read'));
const switched = await chooseVaultTo(otherVault);
/*
  The pane left goes before the one for the vault chosen reads its note, and
  the window's calls reach the main process in order: once that read is asked,
  a save from the pane left would have been asked too. The one save counted is
  the one made before the vault was chosen.
*/
for (const end = Date.now() + 8_000; Date.now() < end && (await callsOf('notes:read')) === 0; ) await new Promise((done) => setTimeout(done, 100));
check(
  'another vault chosen while a note is in conflict: what was typed is kept beside it in the vault it was read from, and nothing is written into the vault chosen',
  switchConflict &&
    counted &&
    switched &&
    (await callsOf('notes:read')) >= 1 &&
    (await callsOf('notes:save')) === 1 &&
    fs.readFileSync(path.join(otherVault, 'Drafts', 'E2E Switch.md'), 'utf8') === '# Switch\n\nbase' &&
    Boolean(keptAside('E2E Switch')) &&
    fs.readFileSync(draft(keptAside('E2E Switch') ?? 'none'), 'utf8') === '# Switch\n\nbase mine' &&
    fs.readFileSync(vaultNote('Drafts/E2E Switch.md'), 'utf8') === '# Switch\n\nfrom outside',
);
await releaseChannel('notes:save');
await releaseChannel('notes:read');
check('and the vault left, chosen again, is open again', await chooseVaultTo(vaultDir));
await clearToasts();
fs.rmSync(otherVault, { recursive: true, force: true });

// Quit a moment after the last key: what was typed is saved before the window goes (electron/main.ts, desktop-ui-8).
await page.keyboard.press('Control+o');
await notesAgain.locator('[data-notes-switcher-input]').fill('E2E Closing');
await page.keyboard.press('Enter');
const closingOpen = await shownSoon(notesAgain.locator('[data-note-pane="Drafts/E2E Closing.md"]'));
if ((await notesAgain.locator('[data-note-mode="edit"]').getAttribute('aria-pressed')) !== 'true') await notesAgain.locator('[data-note-mode="edit"]').click();
await notesAgain.locator('.cm-content').click();
await page.keyboard.press('Control+End');
await page.keyboard.type(' closed');
// The keys are in the note before it is closed: what is checked is the save on quit, not the typing. Which of the three
// failed is said (1 November, once on the Windows runner, with nothing to tell which).
const typedIn = await shownSoon(notesAgain.locator('[data-note-pane="Drafts/E2E Closing.md"] .cm-content', { hasText: 'Start closed' }), 5_000);
await app.close();
const closedText = fs.readFileSync(vaultNote('Drafts/E2E Closing.md'), 'utf8');
check('a note written a moment before Cortex quits is saved before the window goes', closingOpen && typedIn && closedText === '# Closing\n\nStart closed');
if (!(closingOpen && typedIn && closedText === '# Closing\n\nStart closed')) console.log(`       opened ${closingOpen}, typed ${typedIn}, saved ${JSON.stringify(closedText)}`);

/*
  The page dying - out of memory on a large vault, the GPU process gone on a laptop - is loaded again by itself
  (electron/main.ts, desktop-shell-9): before, the window stayed a blank sheet, and the icon's "Cortex'i aç" brought
  the same blank page back. Opened again for it: a page that crashed cannot be driven further.
*/
console.log('\nThe page dying');
app = await launch();
page = await app.firstWindow();
await page.waitForLoadState('domcontentloaded');
const beforeCrash = await shownSoon(page.locator('[data-vault-screen]'), 30_000);
// Its end and the page loaded after it are heard in the main process: a question put to the dying page is never answered.
await app.evaluate(({ BrowserWindow }) => {
  if (globalThis.cortexPage) return; // asked again: it was crashed already
  const contents = BrowserWindow.getAllWindows()[0].webContents;
  globalThis.cortexPage = { gone: null, loaded: 0 };
  contents.on('render-process-gone', (_event, details) => {
    globalThis.cortexPage.gone = details.reason;
  });
  contents.on('did-finish-load', () => {
    if (globalThis.cortexPage.gone) globalThis.cortexPage.loaded += 1;
  });
  contents.forcefullyCrashRenderer();
});
const answered = (promise, ms = 5_000) => Promise.race([promise.catch(() => null), new Promise((done) => setTimeout(() => done(null), ms))]);
let backAfterCrash = false;
for (const end = Date.now() + 30_000; Date.now() < end && !backAfterCrash; await new Promise((done) => setTimeout(done, 250))) {
  const seen = await answered(app.evaluate(() => globalThis.cortexPage));
  if (!seen?.gone || !seen.loaded) continue;
  backAfterCrash = Boolean(
    await answered(app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.executeJavaScript('Boolean(document.querySelector("[data-vault-screen]"))'))),
  );
}
check('a page that dies is loaded again by itself, the vault on screen again', beforeCrash && backAfterCrash);
await app.close();
fs.rmSync(userData, { recursive: true, force: true });
fs.rmSync(vaultDir, { recursive: true, force: true });
fs.rmSync(agentGateDir, { recursive: true, force: true });

console.log(`\n${failures.length ? `${failures.length} check(s) failed` : 'All smoke checks passed'}`);
process.exit(failures.length ? 1 : 0);
