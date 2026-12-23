import { execFile, spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { app } from 'electron';
import type { OutTool } from '../../shared/meeting';
import type { AskOnce } from './askOnce';
import { childEnv } from './acp';
import { type Launch, programOf } from './clis';
import { keyEnv, KEY_ENV } from './keys';
import { netFetch } from './netFetch';
import { readSettings } from './settings';

/**
 * The other tools a person adds, asked once with nothing in their hands (askOnce.ts says why): so the one they have can
 * write a meeting's note, whichever it is.
 *
 * - OpenCode (Go), Gemini CLI, Qwen Code: the key kept for the tool, sent to its own OpenAI-compatible address and to
 *   no other (a redirect is an error). No program is started, so there is no tool to take away.
 * - Codex: `codex exec`, for its ChatGPT sign-in has no other door. Every feature that is a tool is switched off, those
 *   this Codex knows (it refuses a name it does not); its settings, rules and hooks are not read, and its sandbox is
 *   read-only. What is left is its patch tool, and a patch is refused there (seen on 23 December with Codex 0.180
 *   against a stand-in API: no shell in the request, the file it was told to write not written).
 */

const TIMEOUT = 240_000;
const PROBE_TIMEOUT = 20_000;

const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);

interface Door {
  base(): string | null;
  /** The model asked when the person names none; null, the first one the address lists. */
  model: string | null;
  /** Offered where the address lists none. */
  known: string[];
}
const DOORS: Record<Exclude<OutTool, 'codex'>, Door> = {
  // The phone's own choices (mobile/src/lib/chat.ts): the models served there in OpenAI's form.
  opencode: {
    base: () => process.env.CORTEX_TEST_OPENCODE ?? 'https://opencode.ai/inference/go/openai/v1',
    model: 'deepseek-v4.1-flash',
    known: ['deepseek-v4.1-flash', 'deepseek-v4-pro', 'kimi-k3', 'kimi-k3.1-pro', 'glm-5.3', 'glm-5.3-flash', 'mimo-v2.6-pro', 'minimax-m3.1-flash'],
  },
  gemini: { base: () => 'https://generativelanguage.googleapis.com/v1beta/openai', model: 'gemini-flash-latest', known: [] },
  qwen: { base: () => keyEnv('qwen').OPENAI_BASE_URL ?? process.env.OPENAI_BASE_URL ?? null, model: null, known: [] },
};

function keyOf(tool: Exclude<OutTool, 'codex'>): string {
  const variable = KEY_ENV[tool]?.variable ?? '';
  const key = keyEnv(tool)[variable] ?? process.env[variable];
  if (!key) throw new Error(say('Bu aracın anahtarı okunamadı: Ayarlar › Yapay zeka araçları’ndan yeniden gir.', 'This tool’s key could not be read: enter it again in Settings › AI tools.'));
  return key;
}

async function get(tool: Exclude<OutTool, 'codex'>, where: string, init: RequestInit, signal?: AbortSignal): Promise<Response> {
  const base = DOORS[tool].base();
  if (!base) throw new Error(say('Bu aracın adresi yok: Ayarlar › Yapay zeka araçları’ndan gir.', 'This tool has no address: enter it in Settings › AI tools.'));
  const late = AbortSignal.timeout(TIMEOUT);
  try {
    return await netFetch(`${base.replace(/\/+$/, '')}${where}`, {
      ...init,
      headers: { ...init.headers, authorization: `Bearer ${keyOf(tool)}`, accept: 'application/json', ...(tool === 'opencode' ? { 'x-opencode-session': randomUUID() } : {}) },
      redirect: 'error',
      signal: signal ? AbortSignal.any([signal, late]) : late,
    });
  } catch (err) {
    if (late.aborted) throw new Error(say('Model zamanında cevap vermedi.', 'The model did not answer in time.'));
    if (signal?.aborted) throw err;
    throw new Error(say('Modelin sunucusuna ulaşılamadı. İnternet bağlantını denetle.', 'The model’s server could not be reached. Check the internet connection.'));
  }
}

/** The models an added tool offers, its usual one first; none where it is not asked for (Codex, Gemini). */
export async function outModels(tool: OutTool): Promise<string[]> {
  if (tool === 'codex' || tool === 'gemini') return [];
  const door = DOORS[tool];
  try {
    const response = await get(tool, '/models', {}, AbortSignal.timeout(PROBE_TIMEOUT));
    const body = response.ok ? ((await response.json()) as { data?: Array<{ id?: unknown }> }) : {};
    const ids = (body.data ?? []).flatMap((one) => (typeof one.id === 'string' ? [one.id] : []));
    if (ids.length) return door.model && ids.includes(door.model) ? [door.model, ...ids.filter((one) => one !== door.model)] : ids;
  } catch {
    /* the ones known here */
  }
  return door.known;
}

async function askKeyed(tool: Exclude<OutTool, 'codex'>, asked: AskOnce): Promise<string> {
  const model = asked.model ?? DOORS[tool].model ?? (await outModels(tool))[0];
  if (!model) throw new Error(say('Bu aracın sunucusu bir model göstermiyor.', 'This tool’s server lists no model.'));
  const response = await get(
    tool,
    '/chat/completions',
    {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      // Room to think beside the answer: these models think before they write.
      body: JSON.stringify({ model, messages: [{ role: 'system', content: asked.system }, { role: 'user', content: asked.user }], temperature: asked.temperature ?? 0.8, stream: false, max_tokens: (asked.tokens ?? 700) + 6000 }),
    },
    asked.signal,
  );
  const body = (await response.json().catch(() => null)) as { choices?: Array<{ message?: { content?: unknown } }>; error?: { message?: unknown } | string } | null;
  const content = body?.choices?.[0]?.message?.content;
  if (response.ok && typeof content === 'string' && content.trim()) return content;
  if (response.status === 401 || response.status === 403) throw new Error(say('Anahtar kabul edilmedi: Ayarlar › Yapay zeka araçları’ndan yenisini gir.', 'The key was not accepted: enter a new one in Settings › AI tools.'));
  const said = typeof body?.error === 'string' ? body.error : body?.error?.message;
  throw new Error(typeof said === 'string' && said ? said.slice(0, 300) : say('Model boş cevap verdi.', 'The model answered nothing.'));
}

// ------------------------------------------------------------------ Codex

/** Codex's features that put something in its model's hands, or read what is the person's own. */
export const CODEX_OFF = ['shell_tool', 'unified_exec', 'apps', 'browser_use', 'browser_use_external', 'computer_use', 'in_app_browser', 'multi_agent', 'hooks', 'plugins', 'remote_plugin', 'goals', 'view_image', 'tool_suggest', 'sleep_tool', 'image_generation', 'workspace_dependencies', 'code_mode_host', 'external_agent_memory_import', 'model_catalog_lookup'];

/** How Codex is started, from its own list of features; null for one that cannot be asked with its shell taken away. */
export function codexArgs(features: string, help: string, folder: string): string[] | null {
  const known = new Set(features.split(/\r?\n/).filter((line) => /\strue\s*$/.test(line) && !/\sremoved\s/.test(line)).map((line) => line.trim().split(/\s+/)[0]));
  if (!known.has('shell_tool') || !['--ignore-user-config', '--ignore-rules', '--ephemeral'].every((one) => help.includes(one))) return null;
  return [
    'exec', '--skip-git-repo-check', '-C', folder, '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules', '--color', 'never',
    ...(help.includes('--web-search') ? ['--web-search', 'disabled'] : ['-c', 'web_search="disabled"']),
    ...CODEX_OFF.filter((one) => known.has(one)).flatMap((one) => ['--disable', one]),
  ];
}

const told = (program: Launch, args: string[]) =>
  new Promise<string>((resolve) => {
    execFile(program.command, [...program.args, ...args], { env: childEnv(program.env), timeout: PROBE_TIMEOUT, windowsHide: true, maxBuffer: 1024 * 1024 }, (_err, stdout) => resolve(String(stdout ?? '')));
  });

async function askCodex(asked: AskOnce): Promise<string> {
  const program = programOf('codex');
  if (!program) throw new Error(say('Codex bulunamadı.', 'Codex was not found.'));
  const folder = path.join(app.getPath('userData'), 'office');
  fs.mkdirSync(folder, { recursive: true });
  const [features, help] = await Promise.all([told(program, ['features', 'list']), told(program, ['exec', '--help'])]);
  const args = codexArgs(features, help, folder);
  if (!args) throw new Error(say('Codex eski: Ayarlar › Yapay zeka araçları’ndan güncelle.', 'Codex is too old: update it in Settings › AI tools.'));
  return new Promise((resolve, reject) => {
    const child = spawn(program.command, [...program.args, ...args, ...(asked.model ? ['--model', asked.model] : []), '-'], {
      cwd: folder, env: childEnv(program.env), stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true, shell: false, signal: asked.signal,
    });
    let out = '';
    let errors = '';
    let late = false;
    const timer = setTimeout(() => {
      late = true;
      child.kill();
    }, TIMEOUT);
    child.stdout.setEncoding('utf8');
    child.stdout.on('data', (chunk: string) => (out += chunk));
    child.stderr.setEncoding('utf8');
    child.stderr.on('data', (chunk: string) => (errors = (errors + chunk).slice(-2000)));
    child.on('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (code === 0 && out.trim()) return resolve(out);
      const said = errors.trim().split(/\r?\n/).pop()?.slice(0, 300);
      reject(new Error(late ? say('Codex zamanında cevap vermedi.', 'Codex did not answer in time.') : said || say('Codex cevap vermedi.', 'Codex did not answer.')));
    });
    child.stdin.on('error', () => undefined);
    child.stdin.end(`${asked.system}\n\n${asked.user}`);
  });
}

export const askOut = (tool: OutTool, asked: AskOnce): Promise<string> => (tool === 'codex' ? askCodex(asked) : askKeyed(tool, asked));
