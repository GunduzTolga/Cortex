import { randomBytes, timingSafeEqual } from 'node:crypto';
import http from 'node:http';
import type { AddressInfo } from 'node:net';

/**
 * The way in for an AI tool that takes Pyn's browser as an MCP server at an address (the Agent Client Protocol's
 * `mcpServers`: OpenCode, Gemini CLI, Qwen Code; services/acpChat.ts). Claude Code and Codex carry the same calls on
 * the channel Cortex already has with them, and open nothing.
 *
 * Bound to this computer alone (127.0.0.1, a port the system picks), begun with the first tool that needs it. Each
 * tool started, or each of its sessions, is given a door of its own: a random word it must show with every request.
 * A web page cannot come in: it does not know the word, a browser says where a request comes from (`Origin`) and such
 * are refused, and so is one that calls this place by another name (a name of the page's pointed at 127.0.0.1).
 *
 *   POST /mcp    one JSON-RPC message of the MCP client's; its answer, or 202 for one that has none
 *   POST /step   the tool is about to take a step of its own (openCodePlugin.ts): `{}`, or `{"refuse": why}`
 *   POST /hello  its plugin is loaded
 */

export interface DoorGuest {
  /** One MCP message, answered as services/agentMcp.ts does; null for a notification. */
  mcp(message: unknown): Promise<Record<string, unknown> | null>;
  /** Before a step of the tool's own: null to let it go on, or why not, in words for the model. */
  step?(asked: { tool: string; session: string; call: string; args: Record<string, unknown> }): Promise<string | null>;
  hello?(): void;
}

export interface Door {
  /** `http://127.0.0.1:<port>`; the MCP server is at `/mcp` under it. */
  url: string;
  word: string;
  close(): void;
}

/** A message larger than this is not one: a page's address or a report's text is far below it. */
const BODY_MAX = 4 * 1024 * 1024;
/**
 * How often a call that waits - on the person's card, on a page - says it is still at work. OpenCode gives up on an
 * MCP call after a minute without a word (tried with 1.19.6, 26 December), and a card may wait longer than that.
 */
export const STILL_AT_WORK = { ms: 10_000 };

const guests = new Map<string, DoorGuest>();
let server: http.Server | null = null;
let opening: Promise<number> | null = null;

function guestOf(request: http.IncomingMessage, port: number): DoorGuest | null {
  if (request.headers.origin !== undefined || request.headers.host !== `127.0.0.1:${port}`) return null;
  const shown = Buffer.from(/^Bearer (\S+)$/.exec(request.headers.authorization ?? '')?.[1] ?? '');
  let found: DoorGuest | null = null;
  // Every word is compared, each in the same time whatever it shares with the one shown.
  for (const [word, guest] of guests) {
    const known = Buffer.from(word);
    if (known.length === shown.length && timingSafeEqual(known, shown)) found = guest;
  }
  return found;
}

async function bodyOf(request: http.IncomingMessage): Promise<Record<string, unknown> | null> {
  const parts: Buffer[] = [];
  let size = 0;
  for await (const part of request) {
    size += (part as Buffer).length;
    if (size > BODY_MAX) return null;
    parts.push(part as Buffer);
  }
  try {
    const read: unknown = JSON.parse(Buffer.concat(parts).toString('utf8'));
    return typeof read === 'object' && read !== null && !Array.isArray(read) ? (read as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

async function answer(request: http.IncomingMessage, response: http.ServerResponse, port: number): Promise<void> {
  const say = (status: number, body?: unknown) => {
    response.writeHead(status, body === undefined ? {} : { 'content-type': 'application/json' });
    response.end(body === undefined ? undefined : JSON.stringify(body));
  };
  const guest = guestOf(request, port);
  if (!guest) return say(403);
  // An MCP client also asks for a stream of the server's own words (GET) and ends its session (DELETE): there is neither.
  if (request.method !== 'POST') return say(405);
  const body = await bodyOf(request);
  if (!body) return say(400);
  if (request.url === '/hello') {
    guest.hello?.();
    return say(200, {});
  }
  if (request.url === '/step') {
    const text = (value: unknown) => (typeof value === 'string' ? value : '');
    const args = typeof body.args === 'object' && body.args !== null && !Array.isArray(body.args) ? (body.args as Record<string, unknown>) : {};
    const refuse = guest.step ? await guest.step({ tool: text(body.tool), session: text(body.session), call: text(body.call), args }) : null;
    return say(200, refuse ? { refuse } : {});
  }
  if (request.url !== '/mcp') return say(404);
  const params = (typeof body.params === 'object' && body.params !== null ? body.params : {}) as { _meta?: { progressToken?: unknown } };
  const token = params._meta?.progressToken;
  if (body.method !== 'tools/call' || token === undefined || !String(request.headers.accept ?? '').includes('text/event-stream')) {
    const result = await guest.mcp(body);
    return result ? say(200, result) : say(202);
  }
  // A call may wait: answered as a stream that says so now and then, its result last.
  response.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' });
  const send = (message: unknown) => response.write(`event: message\ndata: ${JSON.stringify(message)}\n\n`);
  let progress = 0;
  const timer = setInterval(() => send({ jsonrpc: '2.0', method: 'notifications/progress', params: { progressToken: token, progress: (progress += 1) } }), STILL_AT_WORK.ms);
  try {
    send(await guest.mcp(body));
  } finally {
    clearInterval(timer);
    response.end();
  }
}

function listen(): Promise<number> {
  opening ??= new Promise<number>((resolve, reject) => {
    const made = http.createServer((request, response) => {
      const port = (made.address() as AddressInfo | null)?.port ?? 0;
      answer(request, response, port).catch((err: unknown) => {
        console.warn('[browser tools]', err instanceof Error ? err.message : err);
        if (!response.headersSent) response.writeHead(500);
        response.end();
      });
    });
    // A card may wait as long as the person does: no request is ended for its age.
    made.requestTimeout = 0;
    made.once('error', reject);
    made.listen(0, '127.0.0.1', () => {
      server = made;
      made.unref();
      resolve((made.address() as AddressInfo).port);
    });
  }).catch((err: unknown) => {
    opening = null;
    throw err;
  });
  return opening;
}

/** The place begun, before the first door: where it cannot be, there are no doors and the tools go without the browser. */
export async function doorsReady(): Promise<void> {
  await listen().catch((err: unknown) => console.warn('[browser tools]', err instanceof Error ? err.message : err));
}

/** A door for one tool, or one session of it, open until it is closed; null before `doorsReady`, or where there is no place. */
export function openDoor(guest: DoorGuest): Door | null {
  const port = (server?.address() as AddressInfo | null | undefined)?.port;
  if (!port) return null;
  const word = randomBytes(32).toString('base64url');
  guests.set(word, guest);
  return { url: `http://127.0.0.1:${port}`, word, close: () => void guests.delete(word) };
}

/** Every door shut and the port let go, for a test's end; the app's own end closes them anyway. */
export function shutDoors(): void {
  guests.clear();
  server?.close();
  server?.closeAllConnections();
  server = null;
  opening = null;
}
