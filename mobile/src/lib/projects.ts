import { GithubError, blobText, fromBase64, getJson } from './github';
import { NAMES, type Roadmap, SIZE_MOST, parseRoadmap } from './roadmap';
import { getSetting, setSetting } from './storage';

/**
 * The person's projects on GitHub, for following them from the phone: the repositories the "Cortex Kasa" App can see
 * (the vault's own repository left out), how far each one's plan is, and for one of them what is going on: the last commits, the open pull
 * requests and issues, the last run of each workflow, the last release and the README. Read only: everything here is a
 * GET, nothing is ever written to a project.
 *
 * A part GitHub refuses (403: the App was not given that permission) is named in `missing`, so the screen and Pyn can
 * say which permission to add instead of failing the whole project.
 */

export interface Project {
  fullName: string;
  name: string;
  description: string | null;
  private: boolean;
  archived: boolean;
  fork: boolean;
  /** Nothing pushed to it yet. */
  empty: boolean;
  language: string | null;
  defaultBranch: string;
  pushedAt: string | null;
  /** Open issues and pull requests together, as GitHub counts them. */
  openCount: number;
  url: string;
}

export interface Commit {
  sha: string;
  /** The first line of the message. */
  message: string;
  author: string | null;
  date: string | null;
  url: string;
}

export interface Pull {
  number: number;
  title: string;
  draft: boolean;
  author: string | null;
  branch: string;
  updatedAt: string;
  url: string;
}

export interface Issue {
  number: number;
  title: string;
  labels: string[];
  author: string | null;
  updatedAt: string;
  url: string;
}

export interface Run {
  workflow: string;
  branch: string;
  /** queued, in_progress, completed… */
  status: string;
  /** success, failure, cancelled…; null while it runs. */
  conclusion: string | null;
  event: string;
  sha: string;
  createdAt: string;
  url: string;
}

export interface Installer {
  name: string;
  size: number;
  url: string;
  /** An APK this phone can install from here: its number at GitHub and the digest GitHub gives for it. */
  apk: { asset: string; sha256: string } | null;
}

export interface Release {
  tag: string;
  name: string | null;
  prerelease: boolean;
  publishedAt: string | null;
  url: string;
  /** What can be installed from it: APK, Windows and Mac installers. */
  installers: Installer[];
}

export type Part = 'commits' | 'pulls' | 'issues' | 'runs' | 'release' | 'readme' | 'roadmap';

export interface ProjectStatus {
  project: Project;
  commits: Commit[];
  pulls: Pull[];
  issues: Issue[];
  /** The last run of each workflow on the default branch. */
  runs: Run[];
  release: Release | null;
  readme: string | null;
  roadmap: Roadmap | null;
  /** The parts GitHub would not give (no permission for them). */
  missing: Part[];
  readAt: number;
}

/** The GitHub App permission each part needs, in GitHub's own words (its settings page shows them so). */
export const PERMISSION: Record<Part, string> = {
  commits: 'Contents',
  release: 'Contents',
  readme: 'Contents',
  roadmap: 'Contents',
  pulls: 'Pull requests',
  issues: 'Issues',
  runs: 'Actions',
};

interface RawRepo {
  full_name: string;
  name: string;
  description: string | null;
  private: boolean;
  archived?: boolean;
  fork?: boolean;
  size?: number;
  language?: string | null;
  default_branch: string;
  pushed_at?: string | null;
  open_issues_count?: number;
  html_url: string;
}

const toProject = (repo: RawRepo): Project => ({
  fullName: repo.full_name,
  name: repo.name,
  description: repo.description?.trim() || null,
  private: repo.private,
  archived: Boolean(repo.archived),
  fork: Boolean(repo.fork),
  empty: repo.size === 0,
  language: repo.language ?? null,
  defaultBranch: repo.default_branch,
  pushedAt: repo.pushed_at ?? null,
  openCount: repo.open_issues_count ?? 0,
  url: repo.html_url,
});

/** Newest push first; archived and empty repositories after the rest. */
export function sortProjects(projects: Project[]): Project[] {
  const rank = (one: Project) => (one.archived ? 2 : one.empty ? 1 : 0);
  return [...projects].sort((a, b) => rank(a) - rank(b) || (b.pushedAt ?? '').localeCompare(a.pushedAt ?? '') || a.fullName.localeCompare(b.fullName));
}

export interface ProjectList {
  projects: Project[];
  /** Where the person picks which repositories the App may see. */
  manageUrl: string | null;
  readAt: number;
}

/** A read stays fresh this long: switching tabs, or Pyn asking twice, does not ask GitHub again. */
const FRESH_MS = 2 * 60 * 1000;
let listKept: { vault: string | null; list: ProjectList } | null = null;
const statusKept = new Map<string, ProjectStatus>();
/** READMEs read for Pyn, by project: null when there is none. */
const readmeKept = new Map<string, string | null>();
/** Plans by project, each with the push it was read at: an unchanged project's plan is not asked for again. */
const planKept = new Map<string, { pushed: string | null; plan: Roadmap | null }>();

/** What was read is forgotten (signing out, another vault). */
export function forgetProjects(): void {
  listKept = null;
  statusKept.clear();
  readmeKept.clear();
  planKept.clear();
  setSetting(SHARES, null);
}

/** The repositories the App can see for the person signed in, without the vault's own repository. */
export async function listProjects(vault: string | null, options: { fresh?: boolean; now?: number } = {}): Promise<ProjectList> {
  const now = options.now ?? Date.now();
  if (!options.fresh && listKept && listKept.vault === vault && now - listKept.list.readAt < FRESH_MS) return listKept.list;
  const installs = await getJson<{ installations: Array<{ id: number; html_url?: string }> }>('/user/installations?per_page=100');
  const seen = new Map<string, Project>();
  for (const install of installs.installations) {
    for (let page = 1; page <= 5; page += 1) {
      const answer = await getJson<{ repositories: RawRepo[] }>(`/user/installations/${install.id}/repositories?per_page=100&page=${page}`);
      for (const repo of answer.repositories) seen.set(repo.full_name.toLowerCase(), toProject(repo));
      if (answer.repositories.length < 100) break;
    }
  }
  const skip = vault?.toLowerCase();
  const list: ProjectList = {
    projects: sortProjects([...seen.values()].filter((one) => one.fullName.toLowerCase() !== skip)),
    manageUrl: installs.installations[0]?.html_url ?? null,
    readAt: now,
  };
  listKept = { vault, list };
  return list;
}

/** The project a name means: "owner/name", or the name alone when only one project has it (case ignored). */
export function findProject(projects: Project[], name: string): Project | null {
  const wanted = name.trim().replace(/^https:\/\/github\.com\//i, '').replace(/\/+$/, '').toLowerCase();
  if (!wanted) return null;
  const exact = projects.find((one) => one.fullName.toLowerCase() === wanted);
  if (exact) return exact;
  const named = projects.filter((one) => one.name.toLowerCase() === wanted);
  return named.length === 1 ? named[0] : null;
}

/** A part read, an empty one when there is nothing (an empty repository, issues turned off), or `missing` when refused. */
async function part<T>(name: Part, missing: Part[], empty: T, work: () => Promise<T>): Promise<T> {
  try {
    return await work();
  } catch (err) {
    if (!(err instanceof GithubError)) throw err;
    // Offline, signed out, or out of requests for the hour: the whole read fails and says so.
    if (err.status === 0 || err.status === 401 || /rate limit/i.test(err.message)) throw err;
    if (err.status === 403) missing.push(name);
    else if (![404, 409, 410].includes(err.status)) throw err;
    return empty;
  }
}

interface Entry {
  name: string;
  type: string;
  size: number;
  sha: string;
}

/** The plan at the root of a project, or in its docs folder: found however its name is cased, the Turkish one first. A
 * link in its place is not followed, as in the engine. */
export async function readRoadmap(project: Project, fresh = false): Promise<Roadmap | null> {
  if (project.empty) return null;
  const kept = planKept.get(project.fullName);
  if (!fresh && kept && kept.pushed === project.pushedAt) return kept.plan;
  const ref = encodeURIComponent(project.defaultBranch);
  const listed = async (folder: string) => {
    const answer = await getJson<Entry[]>(`/repos/${project.fullName}/contents/${folder}?ref=${ref}`);
    return Array.isArray(answer) ? answer : [];
  };
  const plan = (entries: Entry[]) => NAMES.map((name) => entries.find((one) => one.type === 'file' && one.name.toLowerCase() === name)).find(Boolean);
  const root = await listed('');
  let found = plan(root);
  if (!found && root.some((one) => one.type === 'dir' && one.name === 'docs')) found = plan(await listed('docs'));
  const roadmap = found && found.size <= SIZE_MOST ? parseRoadmap(await blobText(project.fullName, found.sha)) : null;
  planKept.set(project.fullName, { pushed: project.pushedAt, plan: roadmap });
  return roadmap;
}

const SHARES = 'plan.shares';
const SHARES_MOST = 20;
/** What the list says of a plan: the share that is done and the next line of work. */
export interface Share {
  pushed: string | null;
  percent: number | null;
  next: string;
}

/** The shares read before, for the list to open with. */
export function keptShares(): Record<string, Share> {
  try {
    return (JSON.parse(getSetting(SHARES) ?? '{}') as Record<string, Share> | null) ?? {};
  } catch {
    return {};
  }
}

/** The share of each project's plan: only those pushed to since the last time are asked for, the newest twenty at most.
 * One that cannot be read is left without a share; the list never waits on it, nor fails for it. */
export async function readShares(projects: Project[], tell: (shares: Record<string, Share>) => void): Promise<void> {
  const before = keptShares();
  const shares: Record<string, Share> = {};
  const wanted: Project[] = [];
  for (const one of projects.filter((each) => !each.archived && !each.empty).slice(0, SHARES_MOST)) {
    const known = before[one.fullName];
    if (known) shares[one.fullName] = known;
    if (!known || known.pushed !== one.pushedAt) wanted.push(one);
  }
  tell({ ...shares });
  const next = async (): Promise<void> => {
    const one = wanted.shift();
    if (!one) return;
    try {
      const plan = await readRoadmap(one);
      shares[one.fullName] = { pushed: one.pushedAt, percent: plan?.percent ?? null, next: plan?.next ?? '' };
      tell({ ...shares });
    } catch (err) {
      // Offline or out of requests: the rest would fail the same way.
      if (err instanceof GithubError && (err.status === 0 || err.status === 401 || /rate limit/i.test(err.message))) return;
    }
    return next();
  };
  await Promise.all([next(), next(), next()]);
  setSetting(SHARES, JSON.stringify(shares));
}

const INSTALLER = /\.(apk|exe|msi|dmg|appimage)$/i;

interface RawAsset {
  id?: number;
  name: string;
  size: number;
  digest?: string | null;
  browser_download_url: string;
}

export function installerOf(one: RawAsset): Installer {
  const sha256 = /^sha256:([0-9a-f]{64})$/.exec(one.digest ?? '')?.[1];
  const apk = /\.apk$/i.test(one.name) && sha256 && Number.isSafeInteger(one.id) ? { asset: String(one.id), sha256 } : null;
  return { name: one.name, size: one.size, url: one.browser_download_url, apk };
}

const HANDED = 'projects.handed';

/** The release of each project last handed to Android's installer from here: `{repository: tag}`. */
export function handedOver(): Record<string, string> {
  try {
    const kept = JSON.parse(getSetting(HANDED) ?? '{}') as unknown;
    return kept && typeof kept === 'object' && !Array.isArray(kept) ? (kept as Record<string, string>) : {};
  } catch {
    return {};
  }
}

export const rememberHanded = (repo: string, tag: string): void => setSetting(HANDED, JSON.stringify({ ...handedOver(), [repo]: tag }));

const firstLine = (text: string) => text.split('\n', 1)[0].trim();
const README_LIMIT = 6000;

/** What is going on in one project now; `readme` reads its README too (for Pyn; the screen does not show it). */
export async function projectStatus(project: Project, options: { fresh?: boolean; readme?: boolean; now?: number } = {}): Promise<ProjectStatus> {
  const now = options.now ?? Date.now();
  const repo = project.fullName;
  const kept = statusKept.get(repo);
  if (!options.fresh && kept && now - kept.readAt < FRESH_MS && (!options.readme || readmeKept.has(repo))) return { ...kept, readme: readmeKept.get(repo) ?? null };
  const branch = encodeURIComponent(project.defaultBranch);
  const missing: Part[] = [];
  const [commits, pulls, issues, runs, release, readme, roadmap] = await Promise.all([
    part<Commit[]>('commits', missing, [], async () => {
      const answer = await getJson<Array<{ sha: string; html_url: string; author: { login: string } | null; commit: { message: string; author: { name?: string; date?: string } | null } }>>(
        `/repos/${repo}/commits?per_page=8`,
      );
      return answer.map((one) => ({
        sha: one.sha,
        message: firstLine(one.commit.message),
        author: one.author?.login ?? one.commit.author?.name ?? null,
        date: one.commit.author?.date ?? null,
        url: one.html_url,
      }));
    }),
    part<Pull[]>('pulls', missing, [], async () => {
      const answer = await getJson<Array<{ number: number; title: string; draft?: boolean; user: { login: string } | null; head: { ref: string }; updated_at: string; html_url: string }>>(
        `/repos/${repo}/pulls?state=open&sort=updated&direction=desc&per_page=10`,
      );
      return answer.map((one) => ({ number: one.number, title: one.title, draft: Boolean(one.draft), author: one.user?.login ?? null, branch: one.head.ref, updatedAt: one.updated_at, url: one.html_url }));
    }),
    part<Issue[]>('issues', missing, [], async () => {
      const answer = await getJson<
        Array<{ number: number; title: string; labels: Array<string | { name?: string }>; user: { login: string } | null; updated_at: string; html_url: string; pull_request?: unknown }>
      >(`/repos/${repo}/issues?state=open&sort=updated&direction=desc&per_page=20`);
      return answer
        .filter((one) => !one.pull_request)
        .slice(0, 10)
        .map((one) => ({
          number: one.number,
          title: one.title,
          labels: one.labels.map((label) => (typeof label === 'string' ? label : label.name ?? '')).filter(Boolean),
          author: one.user?.login ?? null,
          updatedAt: one.updated_at,
          url: one.html_url,
        }));
    }),
    part<Run[]>('runs', missing, [], async () => {
      const answer = await getJson<{
        workflow_runs: Array<{ name: string | null; head_branch: string | null; status: string; conclusion: string | null; event: string; head_sha: string; created_at: string; html_url: string }>;
      }>(`/repos/${repo}/actions/runs?branch=${branch}&per_page=30`);
      const latest = new Map<string, Run>();
      for (const one of answer.workflow_runs) {
        const workflow = one.name ?? 'İş akışı';
        if (latest.has(workflow)) continue;
        latest.set(workflow, {
          workflow,
          branch: one.head_branch ?? project.defaultBranch,
          status: one.status,
          conclusion: one.conclusion,
          event: one.event,
          sha: one.head_sha,
          createdAt: one.created_at,
          url: one.html_url,
        });
      }
      return [...latest.values()].slice(0, 8);
    }),
    part<Release | null>('release', missing, null, async () => {
      const answer = await getJson<Array<{ tag_name: string; name: string | null; draft: boolean; prerelease: boolean; published_at: string | null; html_url: string; assets?: RawAsset[] }>>(
        `/repos/${repo}/releases?per_page=5`,
      );
      const one = answer.find((each) => !each.draft);
      if (!one) return null;
      const installers = (one.assets ?? []).filter((each) => INSTALLER.test(each.name)).slice(0, 4);
      return {
        tag: one.tag_name,
        name: one.name?.trim() || null,
        prerelease: one.prerelease,
        publishedAt: one.published_at,
        url: one.html_url,
        installers: installers.map(installerOf),
      };
    }),
    options.readme
      ? part<string | null>('readme', missing, null, async () => {
          const answer = await getJson<{ content?: string; encoding?: string }>(`/repos/${repo}/readme`);
          if (typeof answer.content !== 'string') return null;
          const text = answer.encoding === 'base64' ? fromBase64(answer.content) : answer.content;
          return text.length > README_LIMIT ? text.slice(0, README_LIMIT) + '\n…(kesildi)' : text;
        })
      : Promise.resolve(readmeKept.get(repo) ?? null),
    part<Roadmap | null>('roadmap', missing, null, () => readRoadmap(project, options.fresh)),
  ]);
  if (options.readme) readmeKept.set(repo, readme);
  const status: ProjectStatus = { project, commits, pulls, issues, runs, release, readme, roadmap, missing, readAt: now };
  statusKept.set(project.fullName, status);
  return status;
}

/** The permissions to add for what GitHub would not give, each once, in GitHub's words. */
export function missingPermissions(missing: Part[]): string[] {
  return [...new Set(missing.map((one) => PERMISSION[one]))];
}

/** How long ago, in Turkish and short: "az önce", "12 dk önce", "3 sa önce", "dün", "5 gün önce", or the date. */
export function ago(iso: string | null, now = Date.now()): string {
  if (!iso) return '';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';
  const minutes = Math.floor((now - then) / 60_000);
  if (minutes < 1) return 'az önce';
  if (minutes < 60) return `${minutes} dk önce`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} sa önce`;
  const days = Math.floor(hours / 24);
  if (days === 1) return 'dün';
  if (days < 30) return `${days} gün önce`;
  return new Date(then).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' });
}

/** A run's state in one word: what the screen colours and Pyn reads. */
export function runState(run: Pick<Run, 'status' | 'conclusion'>): 'ok' | 'failed' | 'running' | 'other' {
  if (run.status !== 'completed') return 'running';
  if (run.conclusion === 'success') return 'ok';
  if (run.conclusion === 'failure' || run.conclusion === 'timed_out' || run.conclusion === 'startup_failure') return 'failed';
  return 'other';
}
