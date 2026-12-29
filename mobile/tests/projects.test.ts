import assert from 'node:assert/strict';
import fs from 'node:fs';
import { afterEach, beforeEach, test } from 'node:test';
import { type DeviceCode, checkSignIn, rememberPendingSignIn, signOut } from '../src/lib/github';
import { type Project, type Share, ago, findProject, forgetProjects, handedOver, installerOf, listProjects, missingPermissions, projectStatus, readRoadmap, readShares, rememberHanded, runState, sortProjects } from '../src/lib/projects';

const realFetch = globalThis.fetch;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

beforeEach(async () => {
  forgetProjects();
  const pending: DeviceCode = { userCode: 'A', verifyUrl: 'v', deviceCode: 'dc', interval: 5, expiresAt: Date.now() + 60_000 };
  await rememberPendingSignIn(pending);
  globalThis.fetch = (async () => json({ access_token: 't', expires_in: 28800, refresh_token: 'r' })) as typeof fetch;
  assert.equal(await checkSignIn(pending), 'done');
});

afterEach(async () => {
  globalThis.fetch = realFetch;
  await signOut();
});

/** GitHub answering by path (query left out), and every request it was asked, in order. */
function github(routes: Record<string, () => Response>): string[] {
  const asked: string[] = [];
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = new URL(String(input));
    assert.equal(init?.method ?? 'GET', 'GET', 'only reads');
    asked.push(url.pathname + url.search);
    const route = routes[url.pathname];
    return route ? route() : json({ message: 'Not Found' }, 404);
  }) as typeof fetch;
  return asked;
}

const repo = (name: string, extra: Record<string, unknown> = {}) => ({
  full_name: `me/${name}`,
  name,
  description: null,
  private: true,
  default_branch: 'main',
  pushed_at: '2026-12-01T00:00:00Z',
  open_issues_count: 0,
  size: 10,
  html_url: `https://github.com/me/${name}`,
  ...extra,
});

test('the list: every repository the App sees but the vault, newest push first, archived and empty last', async () => {
  const asked = github({
    '/user/installations': () => json({ installations: [{ id: 7, html_url: 'https://github.com/settings/installations/7' }] }),
    '/user/installations/7/repositories': () =>
      json({
        repositories: [
          repo('Cortex-Vault'),
          repo('eski', { archived: true, pushed_at: '2026-12-10T00:00:00Z' }),
          repo('Cortex', { pushed_at: '2026-12-10T00:00:00Z', description: '  İkinci beyin ', language: 'TypeScript', open_issues_count: 3 }),
          repo('bos', { size: 0, pushed_at: null }),
          repo('tolga-sunucu', { pushed_at: '2026-12-05T00:00:00Z' }),
        ],
      }),
  });
  const list = await listProjects('me/cortex-vault');
  assert.deepEqual(
    list.projects.map((one) => one.name),
    ['Cortex', 'tolga-sunucu', 'bos', 'eski'],
  );
  const cortex = list.projects[0];
  assert.equal(cortex.description, 'İkinci beyin');
  assert.equal(cortex.openCount, 3);
  assert.equal(list.projects[2].empty, true);
  assert.equal(list.manageUrl, 'https://github.com/settings/installations/7');
  assert.equal(asked.length, 2, 'fewer than a page: no second page asked');

  await listProjects('me/cortex-vault');
  assert.equal(asked.length, 2, 'kept for a while: not asked again');
  await listProjects('me/cortex-vault', { fresh: true });
  assert.equal(asked.length, 4, 'refreshed on request');
});

test('a full page asks for the next one', async () => {
  const first = Array.from({ length: 100 }, (_, index) => repo(`r${index}`));
  const asked = github({
    '/user/installations': () => json({ installations: [{ id: 7 }] }),
    '/user/installations/7/repositories': () => json({ repositories: asked.at(-1)?.endsWith('&page=1') ? first : [repo('son')] }),
  });
  const list = await listProjects(null);
  assert.equal(list.projects.length, 101);
  assert.equal(list.manageUrl, null);
});

const project = (extra: Partial<Project> = {}): Project => ({
  fullName: 'me/Cortex',
  name: 'Cortex',
  description: null,
  private: true,
  archived: false,
  fork: false,
  empty: false,
  language: null,
  defaultBranch: 'main',
  pushedAt: null,
  openCount: 0,
  url: 'https://github.com/me/Cortex',
  ...extra,
});

test('a name finds its project: owner/name, a GitHub link, or a name only one project has', () => {
  const all = [project(), project({ fullName: 'me/site', name: 'site' }), project({ fullName: 'org/site', name: 'site' })];
  assert.equal(findProject(all, 'cortex')?.fullName, 'me/Cortex');
  assert.equal(findProject(all, 'ME/CORTEX')?.fullName, 'me/Cortex');
  assert.equal(findProject(all, 'https://github.com/org/site/')?.fullName, 'org/site');
  assert.equal(findProject(all, 'site'), null, 'two have it');
  assert.equal(findProject(all, ' '), null);
});

const RUN = { head_branch: 'main', event: 'push', head_sha: 'abc', html_url: 'u' };

test('a project: commits, pull requests, issues without the pull requests, the last run of each workflow, the last release', async () => {
  const readme = Buffer.from('# Cortex\nİkinci beyin', 'utf8').toString('base64');
  const asked = github({
    '/repos/me/Cortex/commits': () =>
      json([{ sha: 'abcdef1234567', html_url: 'c', author: { login: 'me' }, commit: { message: 'Telefon: projeler\n\nAyrıntı', author: { name: 'Me', date: '2026-12-10T09:00:00Z' } } }]),
    '/repos/me/Cortex/pulls': () => json([{ number: 9, title: 'Projeler', draft: true, user: { login: 'me' }, head: { ref: 'dal' }, updated_at: '2026-12-10T00:00:00Z', html_url: 'p' }]),
    '/repos/me/Cortex/issues': () =>
      json([
        { number: 9, title: 'Projeler', labels: [], user: { login: 'me' }, updated_at: 'x', html_url: 'p', pull_request: {} },
        { number: 4, title: 'Hata', labels: [{ name: 'bug' }, 'acil'], user: null, updated_at: '2026-12-09T00:00:00Z', html_url: 'i' },
      ]),
    '/repos/me/Cortex/actions/runs': () =>
      json({
        workflow_runs: [
          { ...RUN, name: 'Mobile', status: 'in_progress', conclusion: null, created_at: '2026-12-10T10:00:00Z' },
          { ...RUN, name: 'Mobile', status: 'completed', conclusion: 'success', created_at: '2026-12-09T10:00:00Z' },
          { ...RUN, name: 'Verify', status: 'completed', conclusion: 'failure', created_at: '2026-12-10T09:00:00Z' },
        ],
      }),
    '/repos/me/Cortex/releases': () =>
      json([
        { tag_name: 'v2', name: 'taslak', draft: true, prerelease: false, published_at: null, html_url: 'd' },
        { tag_name: 'v1.0.69', name: ' ', draft: false, prerelease: false, published_at: '2026-12-08T00:00:00Z', html_url: 'r' },
      ]),
    '/repos/me/Cortex/readme': () => json({ content: readme.replace(/(.{10})/g, '$1\n'), encoding: 'base64' }),
  });
  const status = await projectStatus(project({ defaultBranch: 'ana dal' }), { readme: true });
  assert.deepEqual(status.commits, [{ sha: 'abcdef1234567', message: 'Telefon: projeler', author: 'me', date: '2026-12-10T09:00:00Z', url: 'c' }]);
  assert.deepEqual(status.pulls, [{ number: 9, title: 'Projeler', draft: true, author: 'me', branch: 'dal', updatedAt: '2026-12-10T00:00:00Z', url: 'p' }]);
  assert.deepEqual(
    status.issues.map((one) => [one.number, one.labels, one.author]),
    [[4, ['bug', 'acil'], null]],
  );
  assert.deepEqual(
    status.runs.map((one) => [one.workflow, one.status]),
    [
      ['Mobile', 'in_progress'],
      ['Verify', 'completed'],
    ],
  );
  assert.deepEqual(status.release, { tag: 'v1.0.69', name: null, prerelease: false, publishedAt: '2026-12-08T00:00:00Z', url: 'r', installers: [] });
  assert.equal(status.readme, '# Cortex\nİkinci beyin');
  assert.deepEqual(status.missing, []);
  assert.ok(asked.some((one) => one === '/repos/me/Cortex/actions/runs?branch=ana%20dal&per_page=30'), asked.join('\n'));

  const count = asked.length;
  const again = await projectStatus(project({ defaultBranch: 'ana dal' }));
  assert.equal(asked.length, count, 'kept for a while');
  assert.equal(again.readme, '# Cortex\nİkinci beyin');
});

test('a part GitHub refuses is named, not thrown; an empty repository and turned-off issues are just empty', async () => {
  const refused = () => json({ message: 'Resource not accessible by integration' }, 403);
  github({
    '/repos/me/Cortex/commits': () => json({ message: 'Git Repository is empty.' }, 409),
    '/repos/me/Cortex/pulls': refused,
    '/repos/me/Cortex/issues': () => json({ message: 'Issues are disabled for this repo' }, 410),
    '/repos/me/Cortex/actions/runs': refused,
    '/repos/me/Cortex/releases': () => json([]),
  });
  const status = await projectStatus(project());
  assert.deepEqual([status.commits, status.pulls, status.issues, status.runs, status.release], [[], [], [], [], null]);
  assert.deepEqual([...status.missing].sort(), ['pulls', 'runs']);
  assert.deepEqual(missingPermissions(['pulls', 'runs', 'commits', 'release']), ['Pull requests', 'Actions', 'Contents']);
});

test('offline or out of requests: the read fails and says so', async () => {
  globalThis.fetch = (async () => {
    throw new TypeError('offline');
  }) as typeof fetch;
  await assert.rejects(projectStatus(project()), /internet bağlantını kontrol et/);
  github({ '/repos/me/Cortex/pulls': () => json({ message: 'API rate limit exceeded for user ID 1.' }, 403), '/repos/me/Cortex/releases': () => json([]) });
  await assert.rejects(projectStatus(project(), { fresh: true }), /rate limit/);
});

test('sorting keeps the newest push first among the live ones', () => {
  const sorted = sortProjects([
    project({ fullName: 'a/old', pushedAt: '2026-01-01T00:00:00Z' }),
    project({ fullName: 'a/none', pushedAt: null }),
    project({ fullName: 'a/new', pushedAt: '2026-12-01T00:00:00Z' }),
  ]);
  assert.deepEqual(
    sorted.map((one) => one.fullName),
    ['a/new', 'a/old', 'a/none'],
  );
});

test('how long ago, in Turkish', () => {
  const now = Date.parse('2026-12-11T12:00:00Z');
  assert.equal(ago('2026-12-11T11:59:40Z', now), 'az önce');
  assert.equal(ago('2026-12-11T11:48:00Z', now), '12 dk önce');
  assert.equal(ago('2026-12-11T09:00:00Z', now), '3 sa önce');
  assert.equal(ago('2026-12-10T11:00:00Z', now), 'dün');
  assert.equal(ago('2026-12-06T12:00:00Z', now), '5 gün önce');
  assert.match(ago('2026-01-02T12:00:00Z', now), /2026/);
  assert.equal(ago(null, now), '');
  assert.equal(ago('yok', now), '');
});

test('a run in one word', () => {
  assert.equal(runState({ status: 'completed', conclusion: 'success' }), 'ok');
  assert.equal(runState({ status: 'completed', conclusion: 'failure' }), 'failed');
  assert.equal(runState({ status: 'completed', conclusion: 'timed_out' }), 'failed');
  assert.equal(runState({ status: 'in_progress', conclusion: null }), 'running');
  assert.equal(runState({ status: 'completed', conclusion: 'cancelled' }), 'other');
});

const entry = (name: string, extra: Record<string, unknown> = {}) => ({ name, type: 'file', size: 100, sha: 'plan1', ...extra });
const blob = (text: string) => () => json({ content: Buffer.from(text).toString('base64'), encoding: 'base64' });

test("a project's plan: at its root however it is cased, else in docs; a link in its place is not followed", async () => {
  github({ '/repos/me/Cortex/contents/': () => json([entry('ROADMAP.md', { sha: 'x' }), entry('Yol-Haritasi.md')]), '/repos/me/Cortex/git/blobs/plan1': blob('# Yol haritası: C\n- [x] a\n- [ ] İkinci iş\n') });
  const plan = await readRoadmap(project());
  assert.deepEqual([plan?.name, plan?.percent, plan?.next], ['C', 50, 'İkinci iş']);

  forgetProjects();
  github({ '/repos/me/Cortex/contents/': () => json([entry('docs', { type: 'dir' })]), '/repos/me/Cortex/contents/docs': () => json([entry('ROADMAP.md')]), '/repos/me/Cortex/git/blobs/plan1': blob('- [x] a') });
  assert.equal((await readRoadmap(project()))?.percent, 100);

  forgetProjects();
  const asked = github({ '/repos/me/Cortex/contents/': () => json([entry('YOL-HARITASI.md', { type: 'symlink' }), entry('ROADMAP.md', { size: 9_000_000 })]) });
  assert.equal(await readRoadmap(project()), null);
  assert.equal(asked.length, 1, 'neither is read');
});

test("the list's shares: told as they come, asked again only for a project pushed to since", async () => {
  const kept = new Map<string, string>();
  (globalThis as { localStorage?: unknown }).localStorage = { getItem: (key: string) => kept.get(key) ?? null, setItem: (key: string, value: string) => kept.set(key, value), removeItem: (key: string) => kept.delete(key) };
  try {
    const one = project({ pushedAt: '2026-12-01T00:00:00Z' });
    const none = project({ fullName: 'me/duz', name: 'duz' });
    const routes = { '/repos/me/Cortex/contents/': () => json([entry('YOL-HARITASI.md')]), '/repos/me/Cortex/git/blobs/plan1': blob('- [x] a\n- [ ] b\n- [ ] c'), '/repos/me/duz/contents/': () => json([entry('README.md')]) };
    let asked = github(routes);
    let last: Record<string, Share> = {};
    await readShares([one, none, project({ fullName: 'me/eski', archived: true })], (now) => (last = now));
    assert.deepEqual([last['me/Cortex'].percent, last['me/Cortex'].next, last['me/duz'].percent, last['me/eski']], [33, 'b', null, undefined]);
    assert.equal(asked.length, 3);
    asked = github(routes);
    await readShares([one, none], (now) => (last = now));
    assert.deepEqual([asked.length, last['me/Cortex'].percent], [0, 33], 'nothing pushed: nothing asked');
    await readShares([{ ...one, pushedAt: '2026-12-02T00:00:00Z' }, none], (now) => (last = now));
    assert.equal(asked.length, 2);
    globalThis.fetch = (async () => {
      throw new TypeError('offline');
    }) as typeof fetch;
    await readShares([{ ...one, pushedAt: '2026-12-03T00:00:00Z' }], (now) => (last = now));
    assert.equal(last['me/Cortex'].percent, 33, 'offline: what was known stands');
  } finally {
    delete (globalThis as { localStorage?: unknown }).localStorage;
  }
});

test('an APK of a release can be installed from here only with its number and digest; what was last installed is remembered', async () => {
  const page = 'https://github.com/me/Oyun/releases/download/v2/';
  const asset = (name: string, extra: Record<string, unknown> = {}) => ({ id: 9, name, size: 5, digest: `sha256:${'a'.repeat(64)}`, browser_download_url: page + name, ...extra });
  assert.deepEqual(installerOf(asset('oyun.apk')), { name: 'oyun.apk', size: 5, url: page + 'oyun.apk', apk: { asset: '9', sha256: 'a'.repeat(64) } });
  for (const other of [asset('oyun.exe'), asset('oyun.apk', { digest: null }), asset('oyun.apk', { digest: 'sha256:kisa' }), asset('oyun.apk', { id: undefined }), asset('oyun.apk', { id: 1.5 })]) {
    assert.equal(installerOf(other).apk, null, JSON.stringify(other));
  }
  const kept = new Map<string, string>();
  (globalThis as { localStorage?: unknown }).localStorage = { getItem: (key: string) => kept.get(key) ?? null, setItem: (key: string, value: string) => kept.set(key, value), removeItem: (key: string) => kept.delete(key) };
  try {
    assert.deepEqual(handedOver(), {});
    rememberHanded('me/Oyun', 'v1');
    rememberHanded('me/Oyun', 'v2');
    rememberHanded('me/Not', 'v5');
    assert.deepEqual(handedOver(), { 'me/Oyun': 'v2', 'me/Not': 'v5' });
    for (const [key] of kept) kept.set(key, '[1');
    assert.deepEqual(handedOver(), {});
  } finally {
    delete (globalThis as { localStorage?: unknown }).localStorage;
  }
});

test('the Android side shows the sign-in to GitHub alone, and never installs Cortex this way', () => {
  const plugin = fs.readFileSync('android/app/src/main/java/io/github/gunduztolga/cortex/GuncellemePlugin.java', 'utf8');
  assert.equal(plugin.split('"Authorization"').length, 2, 'one request carries it');
  const address = plugin.slice(plugin.indexOf('private String addressOf('), plugin.indexOf('private JSObject other('));
  assert.match(address, /"https:\/\/api\.github\.com\/repos\/"/);
  assert.match(address, /setInstanceFollowRedirects\(false\)[\s\S]*"Authorization"/, 'and is not followed on with it');
  assert.match(plugin, /getPackageName\(\)\.equals\(next\.packageName\)\) throw/);
});
