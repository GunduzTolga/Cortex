import { AGENT_INSTRUCTIONS, AGENT_SERVER, AGENT_TOOLS, LOOKING_TOOLS } from '../../shared/browserAgent';
import { callAgentTool } from './browserAgent';

/**
 * Pyn's browser tools as an MCP server (shared/browserAgent.ts, AGENT_TOOLS), answered in the main process for one
 * chat: each JSON-RPC message the chat's AI tool sends, and what it is answered. Claude Code carries the messages on
 * its own control channel (an SDK server: services/claudeChat.ts, `mcp_message`), so no port and no pipe is opened.
 */

/** The protocol versions answered, newest first: the one the client asks for when it is one of them. */
const VERSIONS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
/** Calls under way, by chat and request id: the client's `notifications/cancelled` ends one. */
const calls = new Map<string, AbortController>();

export function agentToolList(): Array<Record<string, unknown>> {
  return AGENT_TOOLS.map((tool) => ({
    name: tool.name,
    description: tool.description,
    inputSchema: tool.inputSchema,
    annotations: { readOnlyHint: LOOKING_TOOLS.has(tool.name), openWorldHint: !tool.name.startsWith('save_') },
  }));
}

/** One message of the client's, answered: the JSON-RPC response to a request, or null for a notification. */
export async function answerMcp(chatId: string, message: unknown): Promise<Record<string, unknown> | null> {
  if (typeof message !== 'object' || message === null) return null;
  const { id, method, params } = message as { id?: unknown; method?: unknown; params?: unknown };
  const given = (typeof params === 'object' && params !== null ? params : {}) as Record<string, unknown>;
  if (id === undefined || id === null) {
    if (method === 'notifications/cancelled') calls.get(`${chatId} ${String(given.requestId)}`)?.abort();
    return null;
  }
  const ok = (result: unknown) => ({ jsonrpc: '2.0', id, result });
  const fail = (code: number, text: string) => ({ jsonrpc: '2.0', id, error: { code, message: text } });
  switch (method) {
    case 'initialize': {
      const asked = typeof given.protocolVersion === 'string' && VERSIONS.includes(given.protocolVersion) ? given.protocolVersion : VERSIONS[1];
      return ok({ protocolVersion: asked, capabilities: { tools: { listChanged: false } }, serverInfo: { name: AGENT_SERVER, title: 'Pyn browser', version: '1.0.0' }, instructions: AGENT_INSTRUCTIONS });
    }
    case 'ping':
      return ok({});
    case 'tools/list':
      return ok({ tools: agentToolList() });
    case 'tools/call': {
      if (typeof given.name !== 'string') return fail(-32602, 'A call names its tool.');
      const key = `${chatId} ${String(id)}`;
      const stop = new AbortController();
      calls.set(key, stop);
      try {
        return ok(await callAgentTool(chatId, given.name, given.arguments, stop.signal));
      } finally {
        calls.delete(key);
      }
    }
    default:
      return fail(-32601, `No method ${String(method)}.`);
  }
}
