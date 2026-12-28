import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { app } from 'electron';
import { AGENT_SERVER } from '../../shared/browserAgent';
import type { Card } from './chatKit';
import { cutSaid } from './chatKit';
import type { Door } from './agentDoor';

/**
 * What makes OpenCode ask before a step once a web page's content is in its chat, as Claude Code's own hook does
 * (claudeChat.ts, PAGE_HOOK). OpenCode runs its steps unasked in its usual mode, and over the Agent Client Protocol
 * nothing can make it ask: a page read into the chat had only to say "run this". A plugin of OpenCode's is called
 * before each step, its sub-agents' too, and may refuse it: Cortex gives it one that asks Cortex (services/agentDoor.ts).
 *
 * The person's own OpenCode is left as it is: the plugin is added beside theirs, by the environment of the program
 * Cortex starts, and their rules hold first and last - a step they denied stays denied, one they have asked is asked.
 * (Its permissions turned to "ask" from outside, the other way tried, made a "deny" of theirs an "ask".) Tried with the
 * real OpenCode 1.19.6 (26 December).
 */

/** OpenCode's own steps that only look, or whose steps are asked for themselves (a sub-agent's). */
const FREE = new Set(['read', 'glob', 'grep', 'list', 'todowrite', 'todoread', 'task', 'question', 'lsp', 'skill', 'invalid']);

/** Pyn's browser tools as OpenCode names them, `<server>_<tool>`: they ask for what they do themselves. */
const ours = (tool: string) => tool.startsWith(`${AGENT_SERVER}_`);

export const openCodeAsks = (tool: string): boolean => !ours(tool) && !FREE.has(tool);

/**
 * The plugin, as OpenCode loads it. Its request waits as long as the person does (`timeout: false` is Bun's). The browser's
 * tools are told which chat calls them: OpenCode keeps one MCP server of a name for all its chats. Where Cortex does not
 * answer, the step is not taken.
 */
const PLUGIN = `// Written by Cortex at every start; changes here are lost.
const door = process.env.CORTEX_DOOR, word = process.env.CORTEX_DOOR_WORD;
const ask = async (to, body) => {
  const answer = await fetch(door + to, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + word }, body: JSON.stringify(body), timeout: false });
  if (!answer.ok) throw new Error('Cortex did not answer (' + answer.status + ').');
  return answer.json();
};
export const Cortex = async () => {
  if (!door || !word) return {};
  await ask('/hello', {});
  return {
    'tool.execute.before': async (input, output) => {
      if (input.tool.startsWith('${AGENT_SERVER}_')) {
        output.args._session = input.sessionID;
        return;
      }
      const { refuse } = await ask('/step', { tool: input.tool, session: input.sessionID, call: input.callID, args: output.args });
      if (refuse) throw new Error(refuse);
    },
  };
};
`;

/**
 * The environment OpenCode is started with to load it, and to have Pyn's browser tools; null where it cannot be: OpenCode
 * then goes without the plugin (acpChat.ts, `hooked`). The browser's MCP server is named here, once for the program, and
 * not with each session as the protocol has it: OpenCode keeps one server of a name for all its sessions, and two begun
 * at the same time - the new chat's and its first message's - each closed the other's ("Not connected", 26 December).
 * `given`: the settings it would be started with otherwise - the key given in Cortex is in them (keys.ts, keyEnv), or
 * the person's own - to which these are added.
 */
export function openCodeEnv(door: Door, given: string | undefined, folder: string = app.getPath('userData')): Record<string, string> | null {
  try {
    // What the person's environment already sets there is kept, the plugin added to its own.
    const kept = (given ? JSON.parse(given) : {}) as { plugin?: unknown; mcp?: unknown };
    if (typeof kept !== 'object' || kept === null || Array.isArray(kept)) return null;
    const file = path.join(folder, 'opencode', 'cortex-plugin.js');
    fs.mkdirSync(path.dirname(file), { recursive: true });
    if (!fs.existsSync(file) || fs.readFileSync(file, 'utf8') !== PLUGIN) fs.writeFileSync(file, PLUGIN);
    const plugin = [...(Array.isArray(kept.plugin) ? kept.plugin : []), pathToFileURL(file).href];
    const mcp = {
      ...(typeof kept.mcp === 'object' && kept.mcp !== null ? kept.mcp : {}),
      [AGENT_SERVER]: { type: 'remote', url: `${door.url}/mcp`, headers: { Authorization: `Bearer ${door.word}` }, oauth: false, enabled: true },
    };
    return { CORTEX_DOOR: door.url, CORTEX_DOOR_WORD: door.word, OPENCODE_CONFIG_CONTENT: JSON.stringify({ ...kept, plugin, mcp }) };
  } catch {
    return null;
  }
}

/** A step of OpenCode's as the person is asked for it: the command whole, the file, the address; anything else as it was called. */
export function openCodeCard(tool: string, args: Record<string, unknown>, say: (text: string) => string, placed: (file: string) => string, tr: boolean): Card {
  const text = (value: unknown) => (typeof value === 'string' ? value : '');
  const file = text(args.filePath) || text(args.path);
  const [title, kind] =
    tool === 'bash'
      ? [text(args.command), 'execute']
      : tool === 'webfetch' || tool === 'websearch'
        ? [`${tool}: ${text(args.url) || text(args.query)}`, 'fetch']
        : tool === 'write' || tool === 'edit'
          ? [tool, 'edit']
          : [`${tool} ${JSON.stringify(args)}`, 'other'];
  return {
    title: cutSaid(say(title || tool)),
    kind,
    paths: kind === 'edit' && file ? [placed(file)] : [],
    options: [
      { id: 'allow', name: tr ? 'Bir kez izin ver' : 'Allow once', kind: 'allow_once' },
      { id: 'deny', name: tr ? 'Reddet' : 'Reject', kind: 'reject_once' },
    ],
  };
}
