import fs from 'node:fs';
import path from 'node:path';
import { shell } from 'electron';
import { MEETING_TOOLS, type MeetingTool } from '../../shared/meeting';
import { CHOICE_WORD, listOf, type PlanDraft, type PlanRule, type ProjectChoice, type ProjectList, type ProjectRow, ruleOf, type ProjectWhole, wholeOf } from '../../shared/projects';
import { askOnce } from './askOnce';
import { githubToken } from './github';
import { forgetInstalled, installable, installedVersion, installRelease } from './projectInstall';
import { readSettings } from './settings';
import { EngineFailure, runPython } from './setup';

/**
 * The person's projects for the window (shared/projects.ts). Everything read or written is the engine's: `beyin.py
 * projeler` for the list and one project whole, `beyin.py yol-haritasi` for its plan file and the agents' rule. This side
 * picks folders, and shows files and folders in the system's own window.
 *
 * The window names a project by its key and a built file by the path the engine gave: only what the engine named in its
 * last answer is ever shown, and shown is all it is: a file in its folder, never opened by its own program. The one thing
 * opened is the installer of a release, when the person presses for it (projectInstall.ts).
 */

const LIST_MS = 60_000;
const ONE_MS = 90_000;

export class ProjectsRefusal extends Error {}

let known: ProjectRow[] = [];
let opened: ProjectWhole | null = null;
let from: string | null = null;

function vaultNow(): string {
  const { vault } = readSettings();
  if (!vault) throw new ProjectsRefusal('Choose a vault to see its projects.');
  if (vault !== from) {
    known = [];
    opened = null;
    from = vault;
  }
  return vault;
}

/** One question to the engine: its answer, or its own sentence as the refusal. */
async function ask(args: string[], timeout: number, input?: string, env?: Record<string, string>): Promise<Record<string, unknown>> {
  const vault = vaultNow();
  let answer: Record<string, unknown>;
  try {
    answer = await runPython([path.join(vault, 'beyin.py'), ...args, '--json'], { cwd: vault, timeout, input, env });
  } catch (err) {
    const words = err instanceof Error ? err.message : String(err);
    // An engine from before the projects takes the command for a word it does not know.
    if (/invalid choice: '?(projeler|yol-haritasi)/.test(err instanceof EngineFailure ? err.said : words)) {
      throw new ProjectsRefusal("The vault's Cortex is an earlier version: update it in Settings → Cortex.");
    }
    throw new ProjectsRefusal(words);
  }
  if (readSettings().vault !== vault) throw new ProjectsRefusal('Another vault was opened meanwhile.');
  return answer;
}

export async function listProjects(): Promise<ProjectList> {
  const said = listOf(await ask(['projeler', 'liste'], LIST_MS));
  known = said.projects;
  return said;
}

async function rowNamed(key: unknown): Promise<ProjectRow> {
  vaultNow();
  let row = known.find((one) => one.key === key);
  if (!row) {
    await listProjects();
    row = known.find((one) => one.key === key);
  }
  if (!row) throw new ProjectsRefusal('That project is no longer there.');
  return row;
}

export async function openProject(key: unknown): Promise<ProjectWhole> {
  const row = await rowNamed(key);
  // The person's own sign-in, where there is one: a private repository's releases are read with it, by the engine.
  const token = row.repo ? await githubToken().catch(() => null) : null;
  const whole = wholeOf(await ask(['projeler', 'goster', row.key, ...(row.repo ? ['--github'] : [])], ONE_MS, undefined, token ? { CORTEX_GIT_TOKEN: token } : undefined));
  if (!whole) throw new ProjectsRefusal('The project could not be read.');
  for (const file of whole.files) {
    file.installs = installable(whole, file);
    if (file.installs) file.installed = await installedVersion(whole.name, file.name);
  }
  opened = whole;
  return whole;
}

/** `pick`: the system's folder window (electron/ipc.ts). */
export async function addProjectFolder(pick: () => Promise<string | null>): Promise<ProjectList | null> {
  vaultNow();
  const folder = await pick();
  if (!folder) return null;
  await ask(['projeler', 'klasor', 'ekle', folder], LIST_MS);
  return listProjects();
}

export async function removeProjectFolder(folder: unknown): Promise<ProjectList> {
  if (typeof folder !== 'string' || !folder) throw new ProjectsRefusal('No project folder was named.');
  await ask(['projeler', 'klasor', 'cikar', folder], LIST_MS);
  return listProjects();
}

export async function sayOfProject(key: unknown, choice: unknown): Promise<ProjectList> {
  if (typeof choice !== 'string' || !Object.hasOwn(CHOICE_WORD, choice)) throw new ProjectsRefusal('Not a status a project can have.');
  const row = await rowNamed(key);
  await ask(['projeler', 'durum', row.key, CHOICE_WORD[choice as ProjectChoice]], LIST_MS);
  return listProjects();
}

export async function beginPlan(key: unknown, goal: unknown): Promise<ProjectWhole> {
  const row = await rowNamed(key);
  if (!row.folder) throw new ProjectsRefusal('This project has no folder on this computer.');
  const words = typeof goal === 'string' ? goal.trim().slice(0, 500) : '';
  // `--hedef=…`: a goal that begins with a dash is still the goal.
  await ask(['yol-haritasi', 'kur', '--klasor', row.folder, `--ad=${row.name}`, `--hedef=${words}`, '--dil', language()], LIST_MS);
  await ruleInto(row.folder);
  await listProjects();
  return openProject(key);
}

const language = () => (readSettings().language === 'en' ? 'en' : 'tr');

/** The rule beside a plan just begun. The plan stands without it, and the window says that it is missing. */
async function ruleInto(folder: string): Promise<void> {
  await ask(['yol-haritasi', 'kural', 'ac', '--klasor', folder, '--dil', language()], LIST_MS).catch(() => undefined);
}

let drafting: AbortController | null = null;

export async function draftPlan(key: unknown, tool: unknown): Promise<PlanDraft> {
  if (!MEETING_TOOLS.includes(tool as MeetingTool)) throw new ProjectsRefusal('Choose who should write it.');
  const { folder } = await rowNamed(key);
  if (!folder) throw new ProjectsRefusal('This project has no folder on this computer.');
  drafting?.abort();
  const mine = new AbortController();
  drafting = mine;
  try {
    const asked = await ask(['yol-haritasi', 'taslak', '--klasor', folder, '--dil', language()], ONE_MS);
    let refused: unknown;
    // Asked again once: a small model now and then writes something that is no plan.
    for (let turn = 0; turn < 2; turn += 1) {
      if (mine.signal.aborted) break;
      const answer = await askOnce({ tool: tool as MeetingTool, model: tool === 'claude' ? 'sonnet' : null, system: String(asked.sistem), user: String(asked.istem), temperature: 0.2, tokens: 4000, signal: mine.signal });
      try {
        const read = await ask(['yol-haritasi', 'taslak', '--denetle', '--klasor', folder], LIST_MS, answer);
        const plan = read.plan as { biten?: unknown; toplam?: unknown };
        return { text: String(read.metin), done: Number(plan.biten) || 0, total: Number(plan.toplam) || 0, commits: Number(asked.commit) || 0 };
      } catch (err) {
        refused = err;
      }
    }
    throw mine.signal.aborted ? new ProjectsRefusal(DROPPED) : refused;
  } catch (err) {
    throw mine.signal.aborted ? new ProjectsRefusal(DROPPED) : err;
  } finally {
    if (drafting === mine) drafting = null;
  }
}

const DROPPED = 'The draft was given up.';

export function dropDraft(): void {
  drafting?.abort();
}

export async function savePlan(key: unknown, words: unknown): Promise<ProjectWhole> {
  const { folder } = await rowNamed(key);
  if (!folder) throw new ProjectsRefusal('This project has no folder on this computer.');
  if (typeof words !== 'string' || !words.trim()) throw new ProjectsRefusal('The plan is empty.');
  await ask(['yol-haritasi', 'kur', '--taslak', '--klasor', folder, '--dil', language()], LIST_MS, words);
  await ruleInto(folder);
  await listProjects();
  return openProject(key);
}

export async function ruleProject(key: unknown): Promise<ProjectList> {
  const { folder } = await rowNamed(key);
  if (!folder) throw new ProjectsRefusal('This project has no folder on this computer.');
  await ask(['yol-haritasi', 'kural', 'ac', '--klasor', folder, '--dil', language()], LIST_MS);
  return listProjects();
}

export async function revealOfProject(key: unknown, file?: unknown): Promise<void> {
  if (file !== undefined) {
    const one = opened?.key === key ? opened?.files.find((built) => built.path !== null && built.path === file) : undefined;
    if (!one?.path || !fs.existsSync(one.path)) throw new ProjectsRefusal('That built file is no longer there.');
    shell.showItemInFolder(one.path);
    return;
  }
  const { folder } = await rowNamed(key);
  if (!folder || !fs.existsSync(folder)) throw new ProjectsRefusal("The project's folder is no longer there.");
  shell.showItemInFolder(folder);
}

const TROUBLE = {
  network: 'It could not be downloaded: check the internet connection.',
  mismatch: 'What was downloaded is not the file GitHub has. It was not opened.',
  place: 'The downloaded file could not be written.',
  open: 'The installer could not be opened.',
};
let installing = false;

/** The installer of the project last opened: named by its link, which only the engine's answer has. */
export async function installOfProject(key: unknown, link: unknown, percent?: (at: number) => void): Promise<void> {
  const project = opened?.key === key ? opened : null;
  const file = project?.files.find((one) => one.installs && one.link === link);
  if (!project || !file) throw new ProjectsRefusal('That file is no longer on offer.');
  if (installing) throw new ProjectsRefusal('Another program is being downloaded.');
  installing = true;
  try {
    const token = project.github?.hidden ? await githubToken() : null;
    const trouble = await installRelease(project, file, { token, percent });
    if (trouble) throw new ProjectsRefusal(TROUBLE[trouble]);
    forgetInstalled();
  } finally {
    installing = false;
  }
}

/** The plan file shown where it is, by the name the engine found it under. */
export async function revealPlan(key: unknown): Promise<void> {
  const { folder, plan } = await rowNamed(key);
  const file = folder && plan ? path.join(folder, plan.file) : null;
  if (!file || !fs.existsSync(file)) throw new ProjectsRefusal('The roadmap is no longer there.');
  shell.showItemInFolder(file);
}

export async function planRule(): Promise<PlanRule> {
  return ruleOf(await ask(['yol-haritasi', 'kural', 'durum', '--istemci', 'hepsi'], LIST_MS));
}

export async function setPlanRule(on: unknown): Promise<PlanRule> {
  await ask(['yol-haritasi', 'kural', on === true ? 'ac' : 'kapat', '--istemci', 'hepsi', '--dil', language()], LIST_MS);
  return planRule();
}
