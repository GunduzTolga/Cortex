import fs from 'node:fs';
import path from 'node:path';
import { shell } from 'electron';
import { CHOICE_WORD, listOf, type PlanRule, type ProjectChoice, type ProjectList, type ProjectRow, ruleOf, type ProjectWhole, wholeOf } from '../../shared/projects';
import { readSettings } from './settings';
import { EngineFailure, runPython } from './setup';

/**
 * The person's projects for the window (shared/projects.ts). Everything read or written is the engine's: `beyin.py
 * projeler` for the list and one project whole, `beyin.py yol-haritasi` for its plan file and the agents' rule. This side
 * picks folders, and shows files and folders in the system's own window.
 *
 * The window names a project by its key and a built file by the path the engine gave: only what the engine named in its
 * last answer is ever shown, and shown is all it is: a file in its folder, never opened by its own program.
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
async function ask(args: string[], timeout: number): Promise<Record<string, unknown>> {
  const vault = vaultNow();
  let answer: Record<string, unknown>;
  try {
    answer = await runPython([path.join(vault, 'beyin.py'), ...args, '--json'], { cwd: vault, timeout });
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
  const whole = wholeOf(await ask(['projeler', 'goster', row.key, ...(row.repo ? ['--github'] : [])], ONE_MS));
  if (!whole) throw new ProjectsRefusal('The project could not be read.');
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
  await ask(['yol-haritasi', 'kur', '--klasor', row.folder, `--ad=${row.name}`, `--hedef=${words}`, '--dil', readSettings().language === 'en' ? 'en' : 'tr'], LIST_MS);
  await listProjects();
  return openProject(key);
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

/** The plan file shown where it is, by the name the engine found it under. */
export async function revealPlan(key: unknown): Promise<void> {
  const { folder, plan } = await rowNamed(key);
  const file = folder && plan ? path.join(folder, plan.file) : null;
  if (!file || !fs.existsSync(file)) throw new ProjectsRefusal('The roadmap is no longer there.');
  shell.showItemInFolder(file);
}

export async function planRule(): Promise<PlanRule> {
  return ruleOf(await ask(['yol-haritasi', 'kural', 'durum'], LIST_MS));
}

export async function setPlanRule(on: unknown): Promise<PlanRule> {
  await ask(['yol-haritasi', 'kural', on === true ? 'ac' : 'kapat', '--dil', readSettings().language === 'en' ? 'en' : 'tr'], LIST_MS);
  return planRule();
}
