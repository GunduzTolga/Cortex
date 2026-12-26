import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test, { after, beforeEach } from 'node:test';
import { app, panelPages } from 'electron';
import type { ChatEvent, ChatPush, CliId } from '../shared/chat';
import { shutDoors } from '../electron/services/agentDoor';
import { panelHost } from '../electron/services/browserPanel';
import { answerChat, forgetChats, onChatPush, sendChat, shutdownChats } from '../electron/services/chat';
import { forgetKey, saveKey } from '../electron/services/keys';
import { updateSettings } from '../electron/services/settings';

/**
 * Pyn's browser with the tools that speak the Agent Client Protocol (electron/services/acpChat.ts): OpenCode, whose
 * steps are asked of the person once a page was read, by the plugin Cortex starts it with; and one that cannot be made
 * to ask, which reads a page only after the person was told so. Driven against tests/fixtures/fake-acp-agent.mjs, put
 * where Cortex installs OpenCode, which loads the real plugin and calls it as OpenCode does.
 */

const AGENT = path.resolve('tests/fixtures/fake-acp-agent.mjs');
const PAGE = 'https://ornek.example/';
const temp = (prefix: string) => fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), prefix)));

const pushes: ChatPush[] = [];
onChatPush((message) => pushes.push(message));
const eventsOf = (chatId: string) => pushes.filter((one) => one.chatId === chatId && one.event).map((one) => one.event as ChatEvent);
async function until<T>(find: () => T | undefined | false | null, what: string, ms = 10_000): Promise<T> {
  const end = Date.now() + ms;
  for (;;) {
    const found = find();
    if (found) return found;
    if (Date.now() > end) throw new Error(`Timed out waiting for ${what}: ${JSON.stringify(pushes.slice(-4))}`);
    await new Promise((done) => setTimeout(done, 15));
  }
}
type Card = Extract<ChatEvent, { type: 'permission' }>;
const cardsOf = (chatId: string, from: number) => eventsOf(chatId).slice(from).filter((one): one is Card => one.type === 'permission');
const saidOf = (events: ChatEvent[]) => events.map((one) => (one.type === 'text' ? one.text : '')).join('');

/** One message, each card it brings answered by `answer`: what was said, and the cards' words. */
async function say(id: string | null, cli: CliId, text: string, answer: (card: Card) => string): Promise<{ id: string; said: string; cards: Card[] }> {
  const from = id ? eventsOf(id).length : 0;
  const chat = sendChat(id, cli, text).id;
  let answered = 0;
  await until(() => {
    const cards = cardsOf(chat, from);
    if (cards.length > answered) {
      const card = cards[answered++];
      answerChat(chat, card.id, answer(card));
    }
    return eventsOf(chat).slice(from).some((one) => one.type === 'done' || one.type === 'error');
  }, 'the turn to end');
  return { id: chat, said: saidOf(eventsOf(chat).slice(from)), cards: cardsOf(chat, from) };
}
/** Whether the chat is kept as one that holds a web page's content (chat.ts, stored.page). */
const holdsPage = (id: string) => {
  const kept = JSON.parse(fs.readFileSync(path.join(app.getPath('userData'), 'chats', 'index.json'), 'utf8')) as { chats?: Array<{ id: string; page?: boolean }> } | Array<{ id: string; page?: boolean }>;
  return (Array.isArray(kept) ? kept : (kept.chats ?? [])).find((one) => one.id === id)?.page === true;
};
const allow = () => 'allow';
const deny = () => 'deny';

beforeEach(() => {
  shutdownChats();
  forgetChats();
  fs.rmSync(path.join(app.getPath('userData'), 'chats'), { recursive: true, force: true });
  pushes.length = 0;
  updateSettings((settings) => {
    settings.vault = temp('acp-browser-');
    settings.language = 'tr';
  });
  // OpenCode, as Cortex installs it (electron/services/toolPackages.ts).
  const local = temp('acp-tools-');
  const folder = path.join(local, 'Cortex', 'tools', 'opencode');
  fs.mkdirSync(folder, { recursive: true });
  fs.copyFileSync(AGENT, path.join(folder, 'opencode.mjs'));
  fs.writeFileSync(path.join(folder, 'cortex-tool.json'), JSON.stringify({ program: 'opencode.mjs', version: '1' }));
  process.env.LOCALAPPDATA = local;
  process.env.CORTEX_TEST_AGENT = AGENT;
  process.env.FAKE_ACP_HTTP = '1';
  delete process.env.FAKE_ACP_NO_PLUGIN;
  panelHost({ contentView: { addChildView: () => undefined, removeChildView: () => undefined }, getContentBounds: () => ({ x: 0, y: 0, width: 1000, height: 800 }), on: () => undefined, isDestroyed: () => false, isMinimized: () => false, isVisible: () => true, webContents: { send: () => undefined, isDestroyed: () => false } } as never);
  panelPages.set(PAGE, { title: 'Örnek', agent: (op: { op: string }) => (op.op === 'read' ? { text: '# Örnek sayfa', total: 14, controls: 0 } : op.op === 'view' ? { top: 0, height: 800, total: 800, width: 1000 } : {}) });
});
after(() => {
  shutdownChats();
  shutDoors();
});

test('OpenCode opens a page when asked, and from then on its steps are asked of the person', async () => {
  // Before any page: its command runs as OpenCode runs it, no card.
  const first = await say(null, 'opencode', 'komut', deny);
  assert.match(first.said, /komut çalıştı/);
  assert.equal(first.cards.length, 0);

  const opened = await say(first.id, 'opencode', `aç ${PAGE}`, deny);
  assert.match(opened.said, /Örnek sayfa/);
  assert.equal(opened.cards.length, 0, 'opening a page asks nothing: its steps are asked after');
  assert.equal(holdsPage(first.id), true);

  const refused = await say(first.id, 'opencode', 'komut', deny);
  assert.equal(refused.cards.length, 1);
  assert.equal(refused.cards[0].title, 'echo merhaba');
  assert.match(refused.said, /komut durdu: The person did not allow this step/);
  assert.match((await say(first.id, 'opencode', 'komut', allow)).said, /komut çalıştı/);

  // The same step asked by the person's own OpenCode rule too: one card, not two.
  const ruled = await say(first.id, 'opencode', 'komut kural', allow);
  assert.equal(ruled.cards.length, 1);
  assert.match(ruled.said, /komut çalıştı/);

  // Another chat of the same program read nothing: it is not held.
  assert.equal((await say(null, 'opencode', 'komut', deny)).cards.length, 0);
});

test('the key given in Cortex still reaches OpenCode beside the plugin and the browser', async () => {
  // 1.0.82 wrote its plugin over the settings that carry the key: OpenCode went back to one it kept itself, long
  // expired, and every message was refused (27 December).
  saveKey('opencode', 'sk-verilen-anahtar', undefined);
  try {
    const { id, said } = await say(null, 'opencode', 'hangi key', deny);
    assert.match(said, /key: sk-verilen-anahtar\./);
    assert.match((await say(id, 'opencode', `aç ${PAGE}`, deny)).said, /Örnek sayfa/, 'and the browser is there too');
    assert.equal((await say(id, 'opencode', 'komut', deny)).cards.length, 1, 'and the plugin asks');
  } finally {
    forgetKey('opencode');
  }
});

test('one that cannot be made to ask is let to read a page only once the person was told', async () => {
  const no = await say(null, 'test', `aç ${PAGE}`, deny);
  assert.equal(no.cards.length, 1);
  assert.match(no.cards[0].title, /sana sormadan yapabilir/);
  assert.match(no.said, /did not let this chat use the browser/);
  assert.equal(holdsPage(no.id), false, 'nothing of the page came in');

  const yes = await say(no.id, 'test', `aç ${PAGE}`, allow);
  assert.match(yes.said, /Örnek sayfa/);
  assert.equal((await say(no.id, 'test', `aç ${PAGE}`, deny)).cards.length, 0, 'told once in a chat');
});

test('OpenCode without its plugin is as one that cannot ask, in a chat that holds a page from before too', async () => {
  const held = await say(null, 'opencode', `aç ${PAGE}`, deny);
  assert.match(held.said, /Örnek sayfa/);
  shutdownChats();
  process.env.FAKE_ACP_NO_PLUGIN = '1';
  const stopped = await say(held.id, 'opencode', 'komut', deny);
  assert.match(stopped.cards[0].title, /sana sormadan yapabilir/);
  assert.doesNotMatch(stopped.said, /komut/, 'the message did not go');
  const told = await say(null, 'opencode', `aç ${PAGE}`, deny);
  assert.equal(told.cards.length, 1);
  assert.match(told.said, /did not let this chat use the browser/);
});

test('a program that takes no MCP server at an address is started as before', async () => {
  delete process.env.FAKE_ACP_HTTP;
  const plain = await say(null, 'test', `aç ${PAGE}`, deny);
  assert.match(plain.said, /no browser/);
  assert.equal(plain.cards.length, 0);
});
