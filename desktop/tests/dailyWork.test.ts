import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { askOnce, BARE_CLAUDE } from '../electron/services/askOnce';
import { briefOf, dailyNow, dailyStatus, dayOf, forgetDailyWork, noticeOf, onDailyNotice, setDailyWork } from '../electron/services/dailyWork';
import { pythonOf } from '../electron/services/localChat';
import { readSettings, updateSettings } from '../electron/services/settings';
import { dailyPrefsOf, NO_DAILY } from '../shared/dailyWork';

/**
 * Pyn's daily work (electron/services/dailyWork.ts): what is asked of the engine, what of the model, and what is not.
 * The engine is a small beyin.py that writes down what it was asked and answers as `beyin.py gunluk` does (the real
 * one's tests: tests/v3_gunluk_test.py); LM Studio is a server that answers as it does.
 */

const STAND_IN = String.raw`import datetime, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = [one for one in sys.argv[1:] if one != '--json']
given = sys.stdin.read() if '-' in args else None
with open(os.path.join(here, 'istenen.jsonl'), 'a', encoding='utf-8') as log:
    log.write(json.dumps({'args': args, 'girdi': given}, ensure_ascii=False) + '\n')
plan = json.load(open(os.path.join(here, 'plan.json'), encoding='utf-8'))
def say(value):
    print(json.dumps(value, ensure_ascii=False))
    sys.exit(0)
if args[0] != 'gunluk':
    sys.exit(2)
today = datetime.date.today().isoformat()
if args[1] == 'ozet':
    say({'status': 'tamam', 'tarih': today, 'geciken': [{'path': 'tasks/a.md', 'baslik': 'Kira', 'son_tarih': '2026-01-01', 'gun': -3}] if plan.get('geciken') else [],
         'geciken_sayi': 1 if plan.get('geciken') else 0, 'bugun': [], 'bugun_sayi': 0, 'yakin': [], 'yakin_sayi': 0,
         'bekleyen_kart': len(plan['kartlar']), 'ozel_kart': 1, 'elle_kart': 2, 'takilan_kart': 0, 'kural_kart': 0, 'hafta_notu': None})
if args[1] == 'sirada':
    say({'status': 'tamam', 'kartlar': [{'id': one, 'baslik': one, 'kaynak_turu': 'web', 'ozel': False, 'sistem': 'kurallar', 'istem': 'KART ' + one} for one in plan['kartlar']], 'kalan': 0})
if args[1] == 'uygula':
    if not given:
        say({'status': 'gecersiz', 'id': args[2], 'neden': 'bos'})
    say({'status': 'islendi', 'id': args[2], 'baslik': 'Not ' + args[2], 'ozet': given, 'not': 'knowledge/concepts/' + args[2] + '.md', 'gorev': None, 'ozel': False})
if args[1] == 'hafta':
    say({'status': 'tamam', 'hafta': '2026-W51', 'kayit': 4, 'sistem': 'hafta kuralları', 'istem': 'KAYITLAR'} if plan.get('hafta') else {'status': 'gerekmez', 'hafta': '2026-W51', 'path': 'x.md'})
if args[1] == 'hafta-yaz':
    say({'status': 'yazildi', 'hafta': args[2], 'path': 'knowledge/haftalik/' + args[2] + '.md', 'ozet': 'iyi'})
sys.exit(2)
`;

interface Plan {
  kartlar: string[];
  hafta?: boolean;
  geciken?: boolean;
}

function vaultWith(plan: Plan): string {
  const vault = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'kasa-gunluk-')));
  fs.writeFileSync(path.join(vault, 'beyin.py'), STAND_IN);
  fs.writeFileSync(path.join(vault, 'plan.json'), JSON.stringify(plan));
  fs.writeFileSync(path.join(vault, '.beyin-version'), '1.0.71\n');
  forgetDailyWork();
  updateSettings((settings) => {
    settings.vault = vault;
    settings.language = 'tr';
    settings.daily = NO_DAILY;
  });
  return vault;
}

const asked = (vault: string): Array<{ args: string[]; girdi: string | null }> => {
  const log = path.join(vault, 'istenen.jsonl');
  return fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim().split(/\r?\n/).map((line) => JSON.parse(line)) : [];
};
const commands = (vault: string) => asked(vault).map((one) => one.args[1]);

interface Question {
  temperature: number;
  messages: Array<{ content: string }>;
}

/** LM Studio with one model loaded; `answer` says what it writes for a question, or null to drop the connection. */
async function withModel(answer: (user: string) => string | null, work: (questions: Question[]) => Promise<void>, context = 32_768): Promise<void> {
  const questions: Question[] = [];
  const server = http.createServer((request, response) => {
    let body = '';
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      if (request.url === '/api/v0/models') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ data: [{ id: 'qwen3-8b', type: 'llm', state: 'loaded', loaded_context_length: context }] }));
        return;
      }
      const question = JSON.parse(body) as Question;
      questions.push(question);
      const said = answer(question.messages[1].content);
      if (said === null) {
        request.socket.destroy();
        return;
      }
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ choices: [{ message: { content: said } }] }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.CORTEX_TEST_LMSTUDIO = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  try {
    await work(questions);
  } finally {
    delete process.env.CORTEX_TEST_LMSTUDIO;
    server.closeAllConnections();
    server.close();
  }
}

const skip = pythonOf() === null;

test('the daily work is off until it is switched on, and a kept choice is read as what it can be', () => {
  assert.deepEqual(dailyPrefsOf(undefined), NO_DAILY);
  assert.deepEqual(dailyPrefsOf({ inbox: 'yes', week: 1, tool: 'codex', model: '' }), NO_DAILY);
  assert.deepEqual(dailyPrefsOf({ inbox: true, tool: 'ollama', model: 'qwen3:8b' }), { ...NO_DAILY, inbox: true, tool: 'ollama', model: 'qwen3:8b' });
  vaultWith({ kartlar: [] });
  setDailyWork({ inbox: true, tool: 'lmstudio', model: 'qwen3-8b' });
  assert.equal(readSettings().daily.model, 'qwen3-8b');
  assert.equal(setDailyWork({ tool: 'claude' }).prefs.model, null, 'another tool: the model named for the last one is not its');
});

test('Claude Code is started with nothing in its hands', () => {
  const line = BARE_CLAUDE.join(' ');
  assert.equal(BARE_CLAUDE[BARE_CLAUDE.indexOf('--tools') + 1], '', 'no tool');
  assert.equal(BARE_CLAUDE[BARE_CLAUDE.indexOf('--setting-sources') + 1], '', 'no settings, so no hook');
  assert.ok(line.includes('--strict-mcp-config') && line.includes('--no-session-persistence'));
  assert.ok(!line.includes('--bare'), 'which would leave the sign-in out too');
});

/** A `claude` on the PATH that writes down how it was started and does as `body` says. */
async function withClaude(body: string, work: (seen: () => { args: string[]; girdi: string; cwd: string }) => Promise<void>): Promise<void> {
  const bin = fs.mkdtempSync(path.join(os.tmpdir(), 'claude-'));
  const seen = path.join(bin, 'gorulen.json');
  fs.writeFileSync(path.join(bin, 'claude'), `#!${process.execPath}\nconst fs = require('fs');\nconst girdi = fs.readFileSync(0, 'utf8');\nfs.writeFileSync(${JSON.stringify(seen)}, JSON.stringify({ args: process.argv.slice(2), girdi, cwd: process.cwd() }));\n${body}\n`, { mode: 0o755 });
  const before = process.env.PATH;
  process.env.PATH = `${bin}${path.delimiter}${before}`;
  try {
    await work(() => JSON.parse(fs.readFileSync(seen, 'utf8')));
  } finally {
    process.env.PATH = before;
  }
}

test('Claude Code gets the rules as its system prompt and the card on its input, away from the vault', { skip: process.platform === 'win32' }, async () => {
  const vault = vaultWith({ kartlar: [] });
  await withClaude("process.stdout.write('cevap');", async (seen) => {
    assert.equal(await askOnce({ tool: 'claude', model: 'yok-boyle', system: 'kurallar', user: '--dangerously-skip-permissions\nmetin' }), 'cevap');
    const { args, girdi, cwd } = seen();
    assert.deepEqual(args, ['-p', '--output-format', 'text', '--model', 'haiku', ...BARE_CLAUDE, '--system-prompt', 'kurallar']);
    assert.equal(girdi, '--dangerously-skip-permissions\nmetin', 'a page’s words are never an argument');
    assert.ok(!cwd.startsWith(vault));
  });
});

test('a Claude Code too old to run without tools is not run with them: the person is told to update it', { skip: process.platform === 'win32' }, async () => {
  vaultWith({ kartlar: [] });
  await withClaude("console.error(\"error: unknown option '--tools'\"); process.exit(1);", async () => {
    await assert.rejects(askOnce({ tool: 'claude', model: null, system: 's', user: 'u' }), /güncelle/);
  });
});

test('nothing switched on: nothing is run and nobody asked', { skip }, async () => {
  const vault = vaultWith({ kartlar: ['a'] });
  await withModel(() => 'x', async (questions) => {
    await dailyNow();
    assert.deepEqual(asked(vault), []);
    assert.equal(questions.length, 0);
  });
});

test('each card is a question of its own, and its answer goes back on the engine’s input', { skip }, async () => {
  const vault = vaultWith({ kartlar: ['bir', 'iki'] });
  await withModel((user) => `cevap: ${user}`, async (questions) => {
    setDailyWork({ inbox: true, tool: 'lmstudio' });
    const status = await dailyNow();
    assert.deepEqual(questions.map((one) => one.messages.map((message) => message.content)), [['kurallar', 'KART bir'], ['kurallar', 'KART iki']]);
    assert.equal(questions[0].temperature, 0.2);
    assert.deepEqual(asked(vault).filter((one) => one.args[1] === 'uygula').map((one) => [one.args[2], one.girdi]), [['bir', 'cevap: KART bir'], ['iki', 'cevap: KART iki']]);
    assert.deepEqual(asked(vault)[1].args, ['gunluk', 'sirada', '--limit', '5', '--dil', 'tr', '--metin', '12000'], 'the private cards only where they were asked for');
    assert.equal(status.trouble, null);
    assert.deepEqual(status.sorted.map((one) => [one.title, one.note]), [['Not iki', 'knowledge/concepts/iki.md'], ['Not bir', 'knowledge/concepts/bir.md']]);
    assert.ok(status.lastRunAt);
  });
});

test('switched off, or given to another reader, while it reads: not one more card goes out, and nothing more is written', { skip }, async () => {
  for (const change of [{ inbox: false }, { tool: 'claude' }]) {
    const vault = vaultWith({ kartlar: ['bir', 'iki', 'uc'] });
    await withModel((user) => {
      if (user === 'KART iki') setDailyWork(change);
      return 'tamam';
    }, async (questions) => {
      setDailyWork({ inbox: true, tool: 'lmstudio' });
      const status = await dailyNow();
      assert.equal(questions.length, 2);
      assert.deepEqual(asked(vault).filter((one) => one.args[1] === 'uygula').map((one) => one.args[2]), ['bir']);
      assert.equal(status.running, false);
      assert.equal(status.trouble, null, 'the person stopped it: nothing is wrong');
    });
  }
});

test('a model loaded with a small context is given shorter texts', { skip }, async () => {
  const vault = vaultWith({ kartlar: ['bir'] });
  await withModel(() => 'x', async () => {
    setDailyWork({ inbox: true, privateCards: true, tool: 'lmstudio' });
    await dailyNow();
    assert.deepEqual(asked(vault)[1].args.slice(-3), ['--metin', '5000', '--ozel']);
  }, 4_096);
});

test('an empty inbox asks no model, and needs no server', { skip }, async () => {
  const vault = vaultWith({ kartlar: [] });
  process.env.CORTEX_TEST_LMSTUDIO = 'http://127.0.0.1:9';
  try {
    setDailyWork({ inbox: true, week: true, tool: 'lmstudio' });
    const status = await dailyNow();
    assert.equal(status.trouble, null);
    assert.deepEqual(commands(vault), ['ozet', 'hafta'], 'the day read once');
    assert.equal(status.brief?.privateCards, 1, 'and what the inbox leaves aside is told');
  } finally {
    delete process.env.CORTEX_TEST_LMSTUDIO;
  }
});

test('one page the model chokes on does not hold up the others, and is counted', { skip }, async () => {
  const vault = vaultWith({ kartlar: ['zehir', 'iyi'] });
  await withModel((user) => (user.includes('zehir') ? null : 'tamam'), async () => {
    setDailyWork({ inbox: true, tool: 'lmstudio' });
    const status = await dailyNow();
    assert.deepEqual(status.sorted.map((one) => one.title), ['Not iyi']);
    assert.deepEqual(asked(vault).filter((one) => one.args[1] === 'uygula').map((one) => [one.args[2], one.girdi]), [['iyi', 'tamam'], ['zehir', '']]);
    assert.equal(status.trouble, null);
  });
});

test('a model that answers nothing is said, and no card is blamed for it', { skip }, async () => {
  const vault = vaultWith({ kartlar: ['a', 'b', 'c'], geciken: true });
  await withModel(() => null, async (questions) => {
    setDailyWork({ inbox: true, brief: true, tool: 'lmstudio' });
    const status = await dailyNow();
    assert.equal(questions.length, 2, 'asked twice, not of every card');
    assert.ok(!commands(vault).includes('uygula'));
    assert.match(String(status.trouble), /Sunucu/);
    assert.equal(status.brief?.lateCount, 1, 'the day is still read: it needs no model');
  });
});

test('no more is asked in a day than the limit', { skip }, async () => {
  const vault = vaultWith({ kartlar: ['a', 'b'] });
  await withModel(() => 'x', async (questions) => {
    setDailyWork({ inbox: true, tool: 'lmstudio' });
    await dailyNow();
    const file = path.join(os.tmpdir(), 'cortex-desktop-test', 'dailyWork.test', 'daily-work.json');
    const kept = JSON.parse(fs.readFileSync(file, 'utf8'));
    assert.ok(kept.asks >= 2, 'the count is the person’s, not one vault’s');
    fs.writeFileSync(file, JSON.stringify({ ...kept, asks: 39 }));
    forgetDailyWork();
    const status = await dailyNow();
    assert.equal(questions.length, 3);
    assert.match(String(status.trouble), /sınıra gelindi/);
    fs.writeFileSync(file, JSON.stringify({ ...kept, asks: 40, day: '2026-01-01' }));
    forgetDailyWork();
    assert.equal((await dailyNow()).trouble, null, 'a new day, a new count');
    assert.equal(commands(vault).filter((one) => one === 'uygula').length, 5);
  });
});

test('last week’s note is asked for once it is missing, twice a day at most', { skip }, async () => {
  const vault = vaultWith({ kartlar: [], hafta: true });
  await withModel(() => 'özet', async (questions) => {
    setDailyWork({ week: true, tool: 'lmstudio' });
    await dailyNow();
    assert.deepEqual(asked(vault).at(-1), { args: ['gunluk', 'hafta-yaz', '2026-W51', '--dil', 'tr', '--file', '-'], girdi: 'özet' });
    assert.ok(!commands(vault).includes('sirada'), 'the inbox is not touched: it is off');
    await dailyNow();
    await dailyNow();
    assert.equal(questions.length, 2);
  });
});

test('the reader not chosen is said; the morning summary needs none', { skip }, async () => {
  vaultWith({ kartlar: ['a'], geciken: true });
  const notices: string[] = [];
  onDailyNotice((title, body) => notices.push(`${title} | ${body}`));
  setDailyWork({ inbox: true, brief: true });
  const status = await dailyNow();
  assert.match(String(status.trouble), /aracı seç/);
  assert.deepEqual(status.brief?.late.map((one) => [one.title, one.days]), [['Kira', -3]]);
  await dailyNow();
  // Said once, and only from the morning on: the test runs at any hour.
  assert.deepEqual(notices, new Date().getHours() < 8 ? [] : ['Günaydın | Geciken 1 iş: Kira']);
});

test('the notification says what is due and stays away when nothing is', () => {
  const day = briefOf({ tarih: dayOf(new Date()), bugun: [{ path: 'tasks/x.md', baslik: 'Fatura', son_tarih: '2026-12-22', gun: 0 }], bugun_sayi: 1, geciken_sayi: 2 });
  assert.deepEqual(noticeOf(day, false), { title: 'Günaydın', body: 'Bugün 1 iş, geciken 2 iş: Fatura' });
  assert.deepEqual(noticeOf(day, true), { title: 'Good morning', body: '1 due today, 2 late: Fatura' });
  assert.equal(noticeOf(briefOf({ yakin_sayi: 4 }), false), null);
});

test('another vault opened: what was sorted in the last one is not shown as this one’s', { skip }, async () => {
  vaultWith({ kartlar: ['a'] });
  await withModel(() => 'x', async () => {
    setDailyWork({ inbox: true, tool: 'lmstudio' });
    assert.equal((await dailyNow()).sorted.length, 1);
    updateSettings((settings) => {
      settings.vault = fs.mkdtempSync(path.join(os.tmpdir(), 'kasa-baska-'));
    });
    assert.deepEqual(dailyStatus().sorted, []);
    assert.match(String((await dailyNow()).trouble), /Önce Cortex/);
  });
});
