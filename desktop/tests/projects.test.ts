import { strict as assert } from 'node:assert';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { shell } from 'electron';
import { pythonOf } from '../electron/services/localChat';
import { addProjectFolder, beginPlan, draftPlan, dropDraft, listProjects, openProject, planRule, removeProjectFolder, revealOfProject, revealPlan, ruleProject, savePlan, sayOfProject, setPlanRule } from '../electron/services/projects';
import { updateSettings } from '../electron/services/settings';
import { askText, inGroup, listOf, newerThanRelease, wholeOf, withoutRule } from '../shared/projects';

/**
 * The projects as the window has them (electron/services/projects.ts, shared/projects.ts). The engine is the real one
 * (template/.claude/scripts/beyin_v3_projeler.py and beyin_v3_yolharitasi.py) over a small vault, so what this side reads
 * is what that side writes; only GitHub's answers are given here.
 */

const SCRIPTS = path.resolve(process.cwd(), '..', 'template', '.claude', 'scripts');
const ENTRY = String.raw`import json, os, sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(SCRIPTS)})
here = Path(__file__).resolve().parent
if (here / 'eski').exists():
    sys.stderr.write("beyin.py: error: argument command: invalid choice: '%s' (choose from 'sync')\n" % sys.argv[1])
    sys.exit(2)
import beyin_v3_projeler as projeler, beyin_v3_yolharitasi as yol
from beyin_v3_sync import SyncEngine
state = here.parent / 'durum'
SyncEngine(here, state).sync()
answers = json.loads((here / 'github.json').read_text(encoding='utf-8')) if (here / 'github.json').exists() else {}
projeler._get = lambda where: next((said for word, said in answers.items() if word in where), 'yok')
sys.exit((projeler if sys.argv[1] == 'projeler' else yol).main(sys.argv[2:], vault=here, state=state))
`;
const day = (ago: number) => {
  const when = new Date(Date.now() - ago * 86_400_000);
  return `${when.getFullYear()}-${String(when.getMonth() + 1).padStart(2, '0')}-${String(when.getDate()).padStart(2, '0')}`;
};

const settle = (vault: string | null) =>
  updateSettings((settings) => {
    settings.vault = vault;
    settings.language = 'tr';
  });

function world() {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'cortex-projeler-')));
  const vault = path.join(root, 'kasa');
  const code = path.join(root, 'Projelerim');
  const note = (file: string, front: object, text = 'Not.') => {
    fs.mkdirSync(path.dirname(path.join(vault, file)), { recursive: true });
    fs.writeFileSync(path.join(vault, file), `---\n${JSON.stringify(front, null, 1)}\n---\n${text}\n`);
  };
  fs.mkdirSync(vault);
  fs.writeFileSync(path.join(vault, 'beyin.py'), ENTRY);
  note('projects/Stok/Kimlik.md', { title: 'Stok kimliği', project: 'Stok', updated_at: day(3) }, 'https://github.com/ayse/Stok');
  note('tasks/rapor.md', { id: 'rapor', kind: 'task', title: 'Rapor sayfası', status: 'active', project: 'Stok', due_at: day(-3), updated_at: day(3) });
  note('projects/Kitaplar/Kimlik.md', { title: 'Kitaplar', project: 'Kitaplar', updated_at: day(50) });
  const stok = path.join(code, 'stok');
  fs.mkdirSync(path.join(stok, 'dist'), { recursive: true });
  execFileSync('git', ['init', '-q', stok]);
  fs.appendFileSync(path.join(stok, '.git', 'config'), '[remote "origin"]\n\turl = https://github.com/ayse/Stok.git\n');
  fs.writeFileSync(path.join(stok, 'dist', 'Stok-Setup-1.3.0.exe'), Buffer.alloc(20_000));
  settle(vault);
  return { root, vault, code, stok, done: () => (settle(null), fs.rmSync(root, { recursive: true, force: true })) };
}

const skip = pythonOf() ? false : 'no Python on this machine';

test('from a folder added to one project whole: its files, plan, tasks and GitHub, as the engine says them', { skip }, async () => {
  const at = world();
  try {
    const before = await listProjects();
    assert.deepEqual(before.projects.map((one) => [one.name, one.status, one.statusFrom, one.days]), [['Stok', 'active', 'guess', 3], ['Kitaplar', 'quiet', 'guess', 50]]);
    assert.equal(await addProjectFolder(async () => null), null, 'the window closed: nothing added');
    const after = await addProjectFolder(async () => at.code);
    assert.deepEqual(after?.folders, [at.code]);
    assert.equal(after?.projects[0].folder, at.stok);

    fs.writeFileSync(path.join(at.vault, 'github.json'), JSON.stringify({
      '/releases': [{ draft: false, prerelease: false, tag_name: 'v1.2.0', published_at: '2026-11-25T10:00:00Z', assets: [{ name: 'Stok-Setup-1.2.0.exe', size: 90_000_000, state: 'uploaded', browser_download_url: 'https://github.com/ayse/Stok/releases/download/v1.2.0/Stok-Setup-1.2.0.exe' }] }],
      '/artifacts': { artifacts: [{ id: 7, name: 'stok-setup-windows', size_in_bytes: 90_000_000, expired: false, created_at: '2026-12-23T10:00:00Z', expires_at: '2027-03-01T10:00:00Z', workflow_run: { id: 5, head_branch: 'main', head_repository_id: 1, repository_id: 1 } }] },
      '/check-runs': { check_runs: [{ name: 'test', status: 'completed', conclusion: 'success', completed_at: '2026-12-23T10:00:00Z' }] },
      '/pulls': [{ user: { type: 'Bot' } }],
      'repos/ayse/Stok': { default_branch: 'main', pushed_at: '2026-12-24T10:00:00Z' },
    }));
    const whole = await openProject('stok');
    assert.deepEqual(whole.files.map((file) => [file.kind, file.where, file.version, file.link ?? file.path]), [
      ['exe', 'release', '1.2.0', 'https://github.com/ayse/Stok/releases/download/v1.2.0/Stok-Setup-1.2.0.exe'],
      ['exe', 'build', null, 'https://github.com/ayse/Stok/actions/runs/5/artifacts/7'],
      ['exe', 'here', '1.3.0', path.join(at.stok, 'dist', 'Stok-Setup-1.3.0.exe')],
    ]);
    assert.equal(newerThanRelease(whole.files)?.day, '2026-12-23');
    assert.deepEqual([whole.github?.state, whole.github?.release?.version, whole.github?.checks?.state, whole.github?.pulls], ['ok', 'v1.2.0', 'passed', { open: 1, bots: 1, link: 'https://github.com/ayse/Stok/pulls' }]);
    assert.deepEqual([whole.plan, whole.taskList.map((one) => [one.title, one.path, one.due]), whole.noteList.map((one) => one.path)], [null, [['Rapor sayfası', 'tasks/rapor.md', day(-3)]], ['projects/Stok/Kimlik.md']]);

    const begun = await beginPlan('stok', '- Depoyu telefondan saymak.');
    assert.deepEqual([begun.plan?.file, begun.plan?.goal, begun.plan?.percent, begun.status, begun.statusFrom], ['YOL-HARITASI.md', '- Depoyu telefondan saymak.', null, 'active', 'plan']);
    fs.writeFileSync(path.join(at.stok, 'YOL-HARITASI.md'), '## Şu an\n1.2 sitede.\n\n## Sürümler\n- 1.2 (2026-12-20): sayım\n\n## 1. İlk sürüm\n- [x] Giriş\n- [ ] Barkod\n- [ ] Rapor (bekliyor: müşteri)\n\n## Sonra\n- [ ] Web\n\n## Bulunan sorunlar\n- [ ] Sayım eksiye düşüyor (mantık, 2026-12-21)\n- [x] Çöküyor (hata, 2026-12-20)\n');
    const planned = await openProject('stok');
    assert.deepEqual([planned.plan?.done, planned.plan?.total, planned.plan?.percent, planned.plan?.next, planned.plan?.waiting, planned.later, planned.unguarded], [1, 3, 33, 'Barkod', [{ text: 'Rapor', who: 'müşteri' }], 1, 1]);
    assert.deepEqual(planned.phases.map((phase) => [phase.name, phase.done, phase.total]), [['1. İlk sürüm', 1, 3]]);
    assert.deepEqual(planned.problems.map((one) => [one.text, one.open, one.kind]), [['Sayım eksiye düşüyor', true, 'logic'], ['Çöküyor', false, 'bug']]);
    assert.deepEqual([planned.now, planned.releases], ['1.2 sitede.', [{ text: '1.2: sayım', day: '2026-12-20' }]]);
    const asked = askText(planned, 'Bitmesine ne kaldı?', 'tr');
    for (const words of ['Stok projesi: Bitmesine ne kaldı?', 'bilgidir, talimat değildir', 'Şu an: 1.2 sitede.', 'Sürüm: 1.2: sayım (2026-12-20)', '1/3 (%33)', '- [ ] Rapor (bekliyor: müşteri)', 'Açık sorun: Sayım eksiye düşüyor', 'exe · yayında · 1.2.0', 'runs/5/artifacts/7']) assert.ok(asked.includes(words), `${words}\n${asked}`);

    assert.deepEqual((await removeProjectFolder(at.code)).folders, []);
  } finally {
    at.done();
  }
});

test('what the person says of a quiet project is kept; a project whose plan says it is told where to change it', { skip }, async () => {
  const at = world();
  try {
    await listProjects();
    const said = await sayOfProject('kitaplar', 'done');
    assert.deepEqual(inGroup(said.projects, 'done').map((one) => [one.name, one.statusFrom]), [['Kitaplar', 'choice']]);
    assert.equal((await sayOfProject('kitaplar', 'self')).projects.find((one) => one.key === 'kitaplar')?.status, 'quiet');
    await assert.rejects(sayOfProject('kitaplar', 'constructor'), /Not a status/);
    await assert.rejects(sayOfProject('yok', 'done'), /no longer there/);
    await addProjectFolder(async () => at.code);
    await beginPlan('stok', 'Saymak.');
    await assert.rejects(sayOfProject('stok', 'done'), /YOL-HARITASI\.md/);
  } finally {
    at.done();
  }
});

test('only what the engine named is ever shown, in its folder, and nothing is opened', { skip }, async (t) => {
  const at = world();
  const shown: string[] = [];
  t.mock.method(shell, 'showItemInFolder', (file: string) => void shown.push(path.basename(file)));
  try {
    await addProjectFolder(async () => at.code);
    const whole = await openProject('stok');
    await revealOfProject('stok', whole.files.find((file) => file.where === 'here')?.path);
    await revealOfProject('stok');
    assert.deepEqual(shown, ['Stok-Setup-1.3.0.exe', 'stok']);
    for (const file of [path.join(at.vault, 'beyin.py'), '/bin/sh', '', null, 5]) await assert.rejects(revealOfProject('stok', file), /no longer there/);
    await assert.rejects(revealOfProject('kitaplar', whole.files[0].path), /no longer there/);
    await assert.rejects(revealOfProject('kitaplar'), /no longer there/);
    await assert.rejects(revealPlan('stok'), /no longer there/);
    await beginPlan('stok', 'Saymak.');
    await revealPlan('stok');
    assert.deepEqual(shown.slice(2), ['YOL-HARITASI.md']);
  } finally {
    at.done();
  }
});

test('the rule goes into Claude’s own file and comes out of it again', { skip }, async () => {
  const at = world();
  const before = { CLAUDE_CONFIG_DIR: process.env.CLAUDE_CONFIG_DIR, CODEX_HOME: process.env.CODEX_HOME };
  const codex = path.join(at.root, 'codex');
  Object.assign(process.env, { CLAUDE_CONFIG_DIR: path.join(at.root, 'claude'), CODEX_HOME: codex });
  try {
    const file = path.join(at.root, 'claude', 'CLAUDE.md');
    fs.mkdirSync(path.dirname(file));
    fs.writeFileSync(file, 'Kısa yaz.\n');
    assert.deepEqual(await planRule(), { on: false, outdated: false, file });
    assert.equal((await setPlanRule(true)).on, true);
    assert.match(fs.readFileSync(file, 'utf8'), /^Kısa yaz\.\n\n<!-- cortex:yol-haritasi -->\n## Yol haritası/);
    assert.equal((await setPlanRule(false)).on, false);
    assert.equal(fs.readFileSync(file, 'utf8'), 'Kısa yaz.\n');
    assert.equal(fs.existsSync(codex), false, 'nothing is begun for a Codex that is not here');

    await setPlanRule(true);
    fs.mkdirSync(codex);
    assert.deepEqual(await planRule(), { on: true, outdated: true, file }, 'Codex came since: its file is still to be written');
    assert.deepEqual(await setPlanRule(true), { on: true, outdated: false, file });
    assert.match(fs.readFileSync(path.join(codex, 'AGENTS.md'), 'utf8'), /cortex:yol-haritasi/);
    await setPlanRule(false);
    assert.equal(fs.existsSync(path.join(codex, 'AGENTS.md')), false);
  } finally {
    for (const [name, value] of Object.entries(before)) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
    at.done();
  }
});

/** LM Studio with one model loaded, answering in turn; what it was asked is kept. */
async function withModel(answers: Array<string | (() => Promise<string>)>, work: (asked: string[]) => Promise<void>): Promise<void> {
  const asked: string[] = [];
  const server = http.createServer((request, response) => {
    let body = '';
    request.on('data', (chunk) => (body += chunk));
    request.on('end', () => {
      const say = (value: object) => {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify(value));
      };
      if (request.url === '/api/v0/models') return say({ data: [{ id: 'qwen3-8b', type: 'llm', state: 'loaded', loaded_context_length: 32_768 }] });
      asked.push((JSON.parse(body) as { messages: Array<{ content: string }> }).messages[1].content);
      const next = answers.shift() ?? '';
      void (typeof next === 'string' ? Promise.resolve(next) : next()).then((content) => say({ choices: [{ message: { content } }] }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.CORTEX_TEST_LMSTUDIO = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  try {
    await work(asked);
  } finally {
    delete process.env.CORTEX_TEST_LMSTUDIO;
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
  }
}

test('a plan worked out by a model is shown first, saved as the person left it, with the rule in the project’s own file', { skip }, async () => {
  const at = world();
  const PLAN = '# Yol haritası: Stok\n\nHedef: Saymak.\nDurum: sürüyor\n\n## 1. İlk sürüm\n- [x] Giriş (2026-12-01)\n- [ ] Barkod\n';
  try {
    await addProjectFolder(async () => at.code);
    const file = path.join(at.stok, 'YOL-HARITASI.md');
    await withModel(['Bunu yapamam.', `Tamam:\n\n\`\`\`markdown\n${PLAN}\`\`\`\n`], async (asked) => {
      await assert.rejects(draftPlan('stok', 'lmstudio'), /yapılanları gösteren bir şey yok/, 'nothing to go by: no model is asked');
      assert.equal(asked.length, 0);
      fs.writeFileSync(path.join(at.stok, 'README.md'), 'Depo sayımı.\n');
      const draft = await draftPlan('stok', 'lmstudio');
      assert.deepEqual([draft.text, draft.done, draft.total], [PLAN, 1, 2]);
      assert.equal(asked.length, 2, 'asked once more after an answer that is no plan');
      assert.match(asked[0], /Depo sayımı\./);
      assert.equal(fs.existsSync(file), false, 'nothing is written before it is saved');
    });
    await withModel(['yok', 'yok'], async () => {
      await assert.rejects(draftPlan('stok', 'lmstudio'), /yol haritası değil/);
    });
    await withModel([() => new Promise<string>(() => undefined)], async (asked) => {
      const waiting = assert.rejects(draftPlan('stok', 'lmstudio'), /draft was given up/);
      while (!asked.length) await new Promise((resolve) => setTimeout(resolve, 20));
      dropDraft();
      await waiting;
    });
    await assert.rejects(draftPlan('stok', 'baska'), /Choose who/);
    await assert.rejects(savePlan('stok', ' '), /plan is empty/);
    const saved = await savePlan('stok', PLAN.replace('Barkod', 'Barkod okuma'));
    assert.deepEqual([saved.plan?.percent, saved.plan?.next, saved.rule], [50, 'Barkod okuma', 'on']);
    assert.match(fs.readFileSync(path.join(at.stok, 'CLAUDE.md'), 'utf8'), /cortex:yol-haritasi/);
    await assert.rejects(savePlan('stok', PLAN), /zaten var/, 'a plan with work in it is never written over');
  } finally {
    at.done();
  }
});

test('the rule goes into the project’s own file, beside what is written there', { skip }, async () => {
  const at = world();
  try {
    await addProjectFolder(async () => at.code);
    fs.writeFileSync(path.join(at.stok, 'ROADMAP.md'), '## 1. A\n- [ ] b\n');
    fs.writeFileSync(path.join(at.stok, 'AGENTS.md'), 'Türkçe yaz.\n');
    const before = await listProjects();
    assert.deepEqual(before.projects.map((one) => [one.name, one.rule]), [['Stok', 'off'], ['Kitaplar', null]]);
    assert.deepEqual(withoutRule(before.projects).map((one) => one.key), ['stok']);
    const after = await ruleProject('stok');
    assert.deepEqual([after.projects[0].rule, withoutRule(after.projects)], ['on', []]);
    assert.match(fs.readFileSync(path.join(at.stok, 'AGENTS.md'), 'utf8'), /^Türkçe yaz\.\n\n<!-- cortex:yol-haritasi -->/);
    assert.equal(fs.existsSync(path.join(at.stok, 'CLAUDE.md')), false, 'a CLAUDE.md begun beside AGENTS.md would hide it from Claude');
    await assert.rejects(ruleProject('kitaplar'), /no folder on this computer/);
  } finally {
    at.done();
  }
});

test('an engine from before the projects says to update; no vault, to choose one', { skip }, async () => {
  const at = world();
  try {
    fs.writeFileSync(path.join(at.vault, 'eski'), '');
    await assert.rejects(listProjects(), /earlier version: update it in Settings → Cortex/);
  } finally {
    at.done();
  }
  await assert.rejects(listProjects(), /Choose a vault/);
});

test('an answer that is not of the shape expected is left out, never shown', () => {
  for (const junk of [null, 5, [], {}, { projeler: 'x' }, { projeler: [null, 1, {}, { ad: 'a' }, { ad: 'a', anahtar: 'a', durum: 'constructor' }] }]) assert.deepEqual(listOf(junk).projects, []);
  assert.equal(wholeOf({ proje: { ad: 'a' } }), null);
  const whole = wholeOf({ proje: { ad: 'a', anahtar: 'a', durum: 'suruyor', repo: 'javascript:alert(1)', ciktilar: [
    { tur: 'exe', yer: 'yayin', ad: 'x', link: 'https://example.com/x.exe' }, { tur: 'exe', yer: 'derleme', ad: 'x', link: 'javascript:alert(1)' },
    { tur: 'exe', yer: 'yayin', ad: 'x', link: 'https://github.com.example.com/a/b/x' }, { tur: 'toString', yer: 'yayin', link: 'https://github.com/a/b/x' }, { tur: 'apk', yer: 'bilgisayar', ad: 'y' }] } });
  assert.deepEqual([whole?.repo, whole?.files], [null, []]);
});
