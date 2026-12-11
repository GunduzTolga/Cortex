import assert from 'node:assert/strict';
import { afterEach, beforeEach, test } from 'node:test';
import { type DeviceCode, checkSignIn, rememberPendingSignIn, signOut } from '../src/lib/github';
import { type Project, ago, findProject, forgetProjects, listProjects, missingPermissions, projectStatus, runState, sortProjects } from '../src/lib/projects';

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
  assert.deepEqual(status.release, { tag: 'v1.0.69', name: null, prerelease: false, publishedAt: '2026-12-08T00:00:00Z', url: 'r' });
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
