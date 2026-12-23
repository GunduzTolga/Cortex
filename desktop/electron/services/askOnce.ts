import { spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { app } from 'electron';
import { isOutTool, MEETING_TOOLS, type MeetingTool } from '../../shared/meeting';
import type { TalkTool } from '../../shared/office';
import { childEnv } from './acp';
import { askOut, outModels } from './askOut';
import { programOf } from './clis';
import { keyEnv } from './keys';
import { baseOf, findLocal, MIN_CONTEXT } from './localModels';
import { readSettings } from './settings';

/**
 * A model asked once, with nothing in its hands: text in, text out. The office's live conversations
 * (services/officeTalk.ts) and Pyn's daily work (services/dailyWork.ts) ask through here while nobody reads along,
 * and what the daily work gives it was captured from outside - a page may hold words written for the model. So it has
 * no tool, no file, no network of its own, and what it answers is only text to whoever asked.
 *
 * A model server on this machine keeps the text on the machine; Claude Code sends it to Anthropic, as any of its turns
 * does. Claude Code runs with its tools, MCP servers, skills, hooks and memory files all left out (seen on 22 December
 * against a stand-in API: no tool in the request, no hook run, no CLAUDE.md read), from a folder of the app's own,
 * and keeps no session. Programs are started without a shell.
 */

const TIMEOUT = { local: 240_000, claude: 150_000 };
/** Claude Code's models, the quickest first: what is asked here needs no more. */
export const CLAUDE_MODELS = ['haiku', 'sonnet', 'opus'];

export interface AskOnce {
  tool: MeetingTool;
  /** The model asked; null, or one no longer there, for the server's loaded one (or Claude Code's quickest). */
  model: string | null;
  system: string;
  user: string;
  /** A model server's own: how freely it writes, and how long its answer may be. */
  temperature?: number;
  tokens?: number;
  signal?: AbortSignal;
}

const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);

export async function modelsOf(tool: MeetingTool): Promise<{ models: string[]; loaded: string[]; contexts: Record<string, number> }> {
  if (tool === 'claude') return { models: CLAUDE_MODELS, loaded: [], contexts: {} };
  if (isOutTool(tool)) return { models: await outModels(tool), loaded: [], contexts: {} };
  const found = await findLocal(tool);
  const loaded = found.loaded.filter((one) => found.models.includes(one));
  return { models: [...loaded, ...found.models.filter((one) => !loaded.includes(one))], loaded, contexts: found.contexts };
}

/** The model that answers for a choice, and whether it was loaded with room for a long text; an error where the server has none. */
export async function modelFor(tool: TalkTool, chosen: string | null): Promise<{ model: string; roomy: boolean }> {
  if (tool === 'claude') return { model: chosen && CLAUDE_MODELS.includes(chosen) ? chosen : 'haiku', roomy: true };
  const { models, loaded, contexts } = await modelsOf(tool);
  const model = chosen && models.includes(chosen) ? chosen : (loaded[0] ?? models[0]);
  // No model listed is a server not running as often as one with none: said as both, where "no model" alone sent the
  // person looking for a model on a server that was closed (29 October).
  if (!model) throw new Error(say('Sunucu kapalı ya da yüklü bir modeli yok: uygulamasını açıp bir model yükle.', 'The server is not running, or has no model: open its app and load a model.'));
  // A context the server does not say is taken as a small one: Ollama cuts a longer prompt from its start, silently.
  return { model, roomy: (contexts[model] ?? 0) >= MIN_CONTEXT };
}

/** What a model server answered: the text, and what it thought before it, apart (LM Studio's `reasoning_content`). */
interface LocalAnswer {
  content: string;
  thought: string;
}

/**
 * A model server asked once, not streamed: its OpenAI-compatible chat endpoint. `think: false` asks
 * a thinking model (Qwen 3.5, GLM) to answer at once: what is asked here needs no thinking, and a
 * thinking model otherwise spends its whole budget on it and writes nothing (seen with
 * qwen3.5-9b: 700 tokens of thought, an empty answer). A server that does not know the option
 * ignores it, and gets room to think and still answer.
 */
function askLocal(tool: 'lmstudio' | 'ollama', model: string, asked: AskOnce, think: boolean): Promise<LocalAnswer> {
  const url = new URL('/v1/chat/completions', baseOf(tool));
  const tokens = asked.tokens ?? 700;
  const body = JSON.stringify({
    model,
    messages: [{ role: 'system', content: asked.system }, { role: 'user', content: asked.user }],
    temperature: asked.temperature ?? 0.8,
    stream: false,
    ...(think ? { max_tokens: tokens + 2300 } : { max_tokens: tokens, reasoning_effort: 'none' }),
  });
  return new Promise((resolve, reject) => {
    const request = http.request(
      url,
      { method: 'POST', headers: { 'content-type': 'application/json', 'content-length': Buffer.byteLength(body) }, timeout: TIMEOUT.local, signal: asked.signal },
      (response) => {
        let data = '';
        response.setEncoding('utf8');
        response.on('data', (chunk: string) => (data += chunk));
        response.on('end', () => {
          try {
            const value = JSON.parse(data) as {
              choices?: Array<{ message?: { content?: unknown; reasoning_content?: unknown; reasoning?: unknown } }>;
              error?: { message?: unknown } | string;
            };
            const message = value.choices?.[0]?.message;
            const content = message?.content;
            const thought = typeof message?.reasoning_content === 'string' ? message.reasoning_content : typeof message?.reasoning === 'string' ? message.reasoning : '';
            if (typeof content === 'string') return resolve({ content, thought });
            const said = typeof value.error === 'string' ? value.error : value.error?.message;
            reject(new Error(typeof said === 'string' ? said : say('Model boş cevap verdi.', 'The model answered nothing.')));
          } catch {
            reject(new Error(say('Model anlaşılır bir cevap vermedi.', 'The model did not answer in a way that could be read.')));
          }
        });
      },
    );
    request.on('timeout', () => request.destroy(new Error(say('Model zamanında cevap vermedi.', 'The model did not answer in time.'))));
    request.on('error', (err) =>
      reject(
        (err as NodeJS.ErrnoException).code === 'ECONNREFUSED'
          ? new Error(say('Sunucu kapalı: uygulamasını açıp bir model yükle.', 'The server is not running: open its app and load a model.'))
          : // Closed while it answered (the app quit): Node's own "socket hang up" was the sentence (29 October).
            (err as NodeJS.ErrnoException).code === 'ECONNRESET' || /socket hang up/i.test(String((err as Error).message))
            ? new Error(say('Sunucu cevabın ortasında kapandı. Uygulamasının açık olduğuna bak ve yeniden dene.', 'The server closed while it answered. Check that its app is open and try again.'))
            : err,
      ),
    );
    request.end(body);
  });
}

/** What Claude Code is started with: nothing of its own but the model. In a list of its own, so a test can hold it. */
export const BARE_CLAUDE = ['--tools', '', '--strict-mcp-config', '--setting-sources', '', '--disable-slash-commands', '--no-session-persistence'];

/** Claude Code asked once, its answer as text, from a folder of the app's own. */
function askClaude(model: string, asked: AskOnce): Promise<string> {
  const program = programOf('claude');
  if (!program) return Promise.reject(new Error(say('Claude Code bulunamadı.', 'Claude Code was not found.')));
  const folder = path.join(app.getPath('userData'), 'office');
  fs.mkdirSync(folder, { recursive: true });
  return new Promise((resolve, reject) => {
    const child = spawn(program.command, [...program.args, '-p', '--output-format', 'text', '--model', model, ...BARE_CLAUDE, '--system-prompt', asked.system], {
      cwd: folder,
      env: childEnv({ ...(program.env ?? {}), ...keyEnv('claude') }),
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
      shell: false,
      signal: asked.signal,
    });
    let out = '';
    let errors = '';
    let late = false;
    const timer = setTimeout(() => {
      late = true;
      child.kill();
    }, TIMEOUT.claude);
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
      // One too old to run with no tools is not run with them instead.
      if (/unknown option/i.test(errors)) return reject(new Error(say('Claude Code eski: Ayarlar › Yapay zeka araçları\'ndan güncelle.', 'Claude Code is too old: update it in Settings › AI tools.')));
      // Signed out or out of quota, it says so on its output, not its error stream.
      const said = (errors.trim() || out.trim()).split(/\r?\n/).pop()?.slice(0, 300);
      reject(new Error(late ? say('Claude Code zamanında cevap vermedi.', 'Claude Code did not answer in time.') : said || say('Claude Code cevap vermedi.', 'Claude Code did not answer.')));
    });
    child.stdin.on('error', () => undefined);
    child.stdin.end(asked.user);
  });
}

export async function askOnce(asked: AskOnce): Promise<string> {
  if (!MEETING_TOOLS.includes(asked.tool)) throw new Error(say('Bu araçla tek seferlik soru sorulamaz.', 'This tool cannot be asked once.'));
  if (isOutTool(asked.tool)) return askOut(asked.tool, asked);
  const { model } = await modelFor(asked.tool, asked.model);
  if (asked.tool === 'claude') return askClaude(model, asked);
  let said = await askLocal(asked.tool, model, asked, false);
  // It thought all the same (a server that ignores "no thinking"): once more, with room to think and answer.
  if (!said.content.trim() && said.thought) said = await askLocal(asked.tool, model, asked, true);
  if (!said.content.trim() && said.thought) {
    throw new Error(say('Model yalnız düşündü, bir şey yazmadı; düşünmeyen bir model seç ya da yeniden dene.', 'The model only thought and wrote nothing; pick a model that does not think, or try again.'));
  }
  return said.content;
}
