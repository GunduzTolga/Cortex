// A stand-in for Claude Code in its structured mode (`claude -p --input-format
// stream-json --output-format stream-json`), for the chat's tests and the
// end-to-end run (CORTEX_TEST_CLAUDE). Its lines are shaped as Claude Code
// 2.1.296 was recorded writing them (14 October). What it does is chosen by
// words in the message: "izin" asks leave for a step, "düzenle" edits a note of
// the vault - unasked where it was started with `--allowedTools Edit(/**/*.md)`
// or runs in a mode that accepts edits, as Claude Code does, and asking leave
// otherwise. Its mode is `--permission-mode`, else FAKE_CLAUDE_DEFAULT_MODE (as
// a person's own `defaultMode` in Claude Code's settings is taken where no flag
// names one), else `default`. "plan" writes a todo
// list, "yavaş" waits to be interrupted, "inatçı" waits and never heeds an
// interrupt, "hata" fails as a sign-in that has expired does, "çök" dies, "kopuk" tries its request again twice as
// with no internet (`api_retry`, as Claude Code 2.1.322 writes it) and gives up, "yoğun" tries again once for a
// provider that is busy and then answers, "limit" fails as a subscription's allowance used up does. A session named in FAKE_CLAUDE_GONE is one it no
// longer has: told to resume it, it says so and ends, as Claude Code does, at
// its start or (FAKE_CLAUDE_GONE_AT=turn) at the first message. It answers
// `initialize` FAKE_INIT_DELAY milliseconds late. Its arguments, its process
// id and every line it is sent are written to FAKE_AGENT_LOG, when set.
import fs from 'node:fs';
import path from 'node:path';

const argv = process.argv.slice(2);
const resumed = argv.includes('--resume') ? argv[argv.indexOf('--resume') + 1] : null;
const session = resumed ?? `claude-ses-${process.pid}`;
const cwd = process.cwd();
const log = (entry) => process.env.FAKE_AGENT_LOG && fs.appendFileSync(process.env.FAKE_AGENT_LOG, `${JSON.stringify(entry)}\n`);
const mode = argv.includes('--permission-mode') ? argv[argv.indexOf('--permission-mode') + 1] : (process.env.FAKE_CLAUDE_DEFAULT_MODE ?? 'default');
log({ argv, cwd, pid: process.pid, mode, invokedBy: process.env.BEYIN_INVOKED_BY ?? null });
const gone = Boolean(resumed) && resumed === process.env.FAKE_CLAUDE_GONE;
const forgotten = () => {
  process.stderr.write(`No conversation found with session ID: ${resumed}\n`);
  process.exit(1);
};
if (gone && process.env.FAKE_CLAUDE_GONE_AT !== 'turn') forgotten();

const send = (message) => process.stdout.write(`${JSON.stringify(message)}\n`);
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
let nextControl = 1;
const waiting = new Map();
let interrupted = false;
let started = false;

const control = (request) =>
  new Promise((resolve) => {
    const id = `cli-${nextControl++}`;
    waiting.set(id, resolve);
    send({ type: 'control_request', request_id: id, request });
  });
const stream = (event) => send({ type: 'stream_event', event, parent_tool_use_id: null, session_id: session });
const usage = { input_tokens: 1200, cache_read_input_tokens: 3000, cache_creation_input_tokens: 0, output_tokens: 40 };
const result = (fields) =>
  send({ type: 'result', subtype: 'success', is_error: false, session_id: session, result: '', stop_reason: 'end_turn', total_cost_usd: 0.0123, usage, modelUsage: { 'claude-haiku-5-5': { contextWindow: 200000, inputTokens: 1200 } }, permission_denials: [], ...fields });

async function turn(text) {
  if (!started) {
    started = true;
    send({ type: 'system', subtype: 'init', cwd, session_id: session, model: 'claude-haiku-5-5', permissionMode: 'default', tools: ['Read', 'Write', 'Bash'] });
  }
  if (text.includes('hata')) {
    const failed = 'Failed to authenticate. API Error: 401 OAuth access token is invalid.';
    send({ type: 'assistant', message: { id: 'synthetic-1', model: '<synthetic>', role: 'assistant', content: [{ type: 'text', text: failed }] }, parent_tool_use_id: null, session_id: session });
    result({ is_error: true, result: failed, terminal_reason: 'api_error', modelUsage: {} });
    return;
  }
  if (text.includes('çök')) {
    process.stderr.write('fake claude: boom\n');
    process.exit(3);
  }
  const retry = (attempt, status, error) => send({ type: 'system', subtype: 'api_retry', attempt, max_retries: 10, retry_delay_ms: 500 * attempt, error_status: status, error, session_id: session });
  if (text.includes('kopuk')) {
    retry(1, null, 'unknown');
    retry(2, null, 'unknown');
    // Held here while FAKE_CLAUDE_HOLD names a file that is not there: the test looks at the chat while it tries again.
    while (process.env.FAKE_CLAUDE_HOLD && !fs.existsSync(process.env.FAKE_CLAUDE_HOLD)) await sleep(20);
    const failed = 'API Error: Connection error.';
    send({ type: 'assistant', message: { id: 'synthetic-2', model: '<synthetic>', role: 'assistant', content: [{ type: 'text', text: failed }] }, parent_tool_use_id: null, session_id: session });
    result({ is_error: true, result: failed, terminal_reason: 'api_error', modelUsage: {} });
    return;
  }
  if (text.includes('limit')) {
    const failed = 'You\u2019ve hit your session limit \u00b7 resets 3pm (Europe/Istanbul)';
    send({ type: 'assistant', message: { id: 'synthetic-3', model: '<synthetic>', role: 'assistant', content: [{ type: 'text', text: failed }] }, parent_tool_use_id: null, session_id: session });
    result({ is_error: true, result: failed, terminal_reason: 'api_error', modelUsage: {} });
    return;
  }
  if (text.includes('yoğun')) retry(1, 529, 'overloaded');
  const note = path.join(cwd, 'Notes', 'Plan.md');
  stream({ type: 'message_start', message: { id: 'msg_1' } });
  stream({ type: 'content_block_start', index: 0, content_block: { type: 'thinking' } });
  stream({ type: 'content_block_delta', index: 0, delta: { type: 'thinking_delta', thinking: 'Düşünüyorum' } });
  send({ type: 'assistant', message: { id: 'msg_1', model: 'claude-haiku-5-5', role: 'assistant', usage, content: [{ type: 'thinking', thinking: 'Düşünüyorum' }, { type: 'tool_use', id: 'toolu_1', name: 'Read', input: { file_path: note } }] }, parent_tool_use_id: null, session_id: session });
  // A sub-agent's message is the sub-agent's: not the chat's.
  send({ type: 'assistant', message: { id: 'msg_sub', model: 'claude-haiku-5-5', role: 'assistant', content: [{ type: 'text', text: 'SUBAGENT' }] }, parent_tool_use_id: 'toolu_task', session_id: session });
  send({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_1', content: `Read file ${note}`, is_error: false }] }, parent_tool_use_id: null, session_id: session });
  let said = '';
  // A message said in a voice call comes with the note asking for an answer that reads well aloud (shared/voiceCall.ts).
  if (text.includes('Said aloud in a voice call')) said += 'sesli: evet. ';
  if (text.includes('plan')) {
    send({ type: 'assistant', message: { id: 'msg_p', model: 'claude-haiku-5-5', role: 'assistant', content: [{ type: 'tool_use', id: 'toolu_todo', name: 'TodoWrite', input: { todos: [{ content: 'Notu oku', status: 'completed' }, { content: 'Özet yaz', status: 'in_progress' }] } }] }, parent_tool_use_id: null, session_id: session });
  }
  if (text.includes('izin')) {
    const answer = await control({ subtype: 'can_use_tool', tool_name: 'Write', input: { file_path: note, content: 'x' }, permission_suggestions: [{ type: 'addRules', rules: [{ toolName: 'Write' }], behavior: 'allow', destination: 'localSettings' }], tool_use_id: 'toolu_2' });
    said = `izin: ${answer.behavior}${answer.updatedPermissions ? ' always' : ''}. `;
  }
  if (text.includes('pyn-araçları')) {
    // Pyn's browser tools, as Claude Code reaches an MCP server of its host's (`sdkMcpServers`): through control
    // requests. Then the hook Cortex gave at its start, asked before an edit, and leave for a browser tool.
    const mcp = (id, method, params) => control({ subtype: 'mcp_message', server_name: 'pyn-browser', message: { jsonrpc: '2.0', id, method, ...(params ? { params } : {}) } });
    const hook = (tool) => control({ subtype: 'hook_callback', callback_id: 'cortex_page', input: { hook_event_name: 'PreToolUse', tool_name: tool, tool_input: {} }, tool_use_id: `toolu_h_${tool}` });
    const init = await mcp(1, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'claude-code', version: '2' } });
    const list = await mcp(2, 'tools/list');
    const before = await hook('Edit');
    const leave = await control({ subtype: 'can_use_tool', tool_name: 'mcp__pyn-browser__browser_read', input: {}, tool_use_id: 'toolu_b1' });
    const read = await mcp(3, 'tools/call', { name: 'browser_read', arguments: {} });
    const after = await hook('Edit');
    const reading = await hook('Read');
    const decision = (answer) => answer?.hookSpecificOutput?.permissionDecision ?? 'serbest';
    said += `tarayıcı: ${init.mcp_response.result.serverInfo.name} ${list.mcp_response.result.tools.length} araç; önce ${decision(before)}; izin ${leave.behavior}; okuma ${read.mcp_response.result.isError ? 'hata' : 'tamam'}; sonra ${decision(after)}; Read ${decision(reading)}. `;
  }
  if (text.includes('gezgin')) {
    // Pyn driving the browser through a shop of the end-to-end run's (e2e/smoke.mjs): each step's outcome said back.
    const address = /https?:\/\/\S+/.exec(text)?.[0] ?? '';
    let id = 100;
    const call = async (name, args) => {
      const answer = await control({ subtype: 'mcp_message', server_name: 'pyn-browser', message: { jsonrpc: '2.0', id: id++, method: 'tools/call', params: { name, arguments: args } } });
      const result = answer.mcp_response?.result ?? { content: [], isError: true };
      return { text: result.content.filter((one) => one.type === 'text').map((one) => one.text).join('\n'), images: result.content.filter((one) => one.type === 'image').length, isError: result.isError === true };
    };
    const out = [];
    const step = async (label, name, args) => {
      const result = await call(name, args);
      // GEZGIN_LOG=<file> keeps what each step answered, for a run of e2e/smoke.mjs that fails here.
      if (process.env.GEZGIN_LOG) (await import('node:fs')).appendFileSync(process.env.GEZGIN_LOG, `--- ${label} ${JSON.stringify(args)}\n${result.text}\n`);
      out.push(`${label}:${result.isError ? 'hata' : 'tamam'}`);
      return result;
    };
    const refOf = (result, pattern) => new RegExp(`\\[(\\d+\\.\\d+)\\] ${pattern}`).exec(result.text)?.[1] ?? 'yok';
    let page = await step('aç', 'browser_open', { url: address });
    page = await step('ara', 'browser_type', { ref: refOf(page, 'searchbox "Ara"'), text: 'kitap', submit: true });
    out.push(page.text.includes('Sonuçlar: kitap') ? 'sonuç' : 'sonuç-yok');
    page = await step('geri', 'browser_back', {});
    page = await step('seç', 'browser_select', { ref: refOf(page, 'combobox "Ülke"'), values: ['Türkiye'] });
    const images = await step('resimler', 'browser_images', {});
    const first = /\d+\. (\S+) \(/.exec(images.text)?.[1] ?? '';
    await step('indir', 'browser_download', { url: first, name: 'kapak.png' });
    await step('program', 'browser_download', { url: new URL('/kurulum.exe', address).toString() });
    const shot = await call('browser_screenshot', {});
    out.push(`resim:${shot.images}`);
    page = await step('sepet', 'browser_click', { ref: refOf(page, 'link "Sepet"') });
    page = await step('şifre', 'browser_type', { ref: refOf(page, 'textbox "Şifre"'), text: 'Gizli123' });
    await step('sipariş', 'browser_click', { ref: refOf(page, 'button "Siparişi tamamla"') });
    // A chat of the shop's: a message sent by Enter (asked, allowed), another by its send button (asked, refused).
    page = await step('sohbet', 'browser_open', { url: new URL('/mesaj', address).toString() });
    page = await step('mesaj', 'browser_type', { ref: refOf(page, 'textbox "Mesaj"'), text: 'Geçici şifren: Kx7-29', submit: true });
    page = await step('yaz', 'browser_type', { ref: refOf(page, 'textbox "Mesaj"'), text: 'İkinci mesaj' });
    await step('gönder', 'browser_click', { ref: refOf(page, 'button "Gönder"') });
    await step('pdf', 'browser_save_pdf', { name: 'sepet' });
    await step('tablo', 'save_table', { name: 'ziyaretler', columns: ['Gün', 'Ziyaret'], rows: [['1 Aralık', 1520], ['2 Aralık', 1688]] });
    await step('rapor', 'save_report_pdf', { name: 'rapor', title: 'Ziyaret raporu', markdown: '# Özet\n\n| Gün | Ziyaret |\n| --- | --- |\n| 1 Aralık | 1520 |' });
    said += `gezgin: ${out.join(' ')}. `;
  }
  if (text.includes('kasayı işle')) {
    // The vault's files written as an AI tool writes them, with nothing told to the app.
    const plan = path.join(cwd, 'Notes', 'Geri Alma.md');
    fs.writeFileSync(plan, fs.readFileSync(plan, 'utf8').replace('ikinci satır', 'Pyn’in satırı'));
    fs.writeFileSync(path.join(cwd, 'Notes', 'Pyn Ekledi.md'), '# Pyn ekledi\n');
    said += 'kasayı işledim. ';
  }
  if (text.includes('düzenle')) {
    if (argv.includes('Edit(/**/*.md)') || mode === 'acceptEdits' || mode === 'auto' || mode === 'bypassPermissions') said += 'düzenledim: sormadan. ';
    else {
      const answer = await control({ subtype: 'can_use_tool', tool_name: 'Edit', input: { file_path: note, old_string: '# Plan', new_string: '# Yeni plan' }, tool_use_id: 'toolu_3' });
      said += `düzenledim: ${answer.behavior}. `;
    }
  }
  if (text.includes('inatçı')) {
    stream({ type: 'message_start', message: { id: 'msg_2' } });
    stream({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'Durmayacağım…' } });
    for (;;) await sleep(1000);
  }
  if (text.includes('yavaş')) {
    stream({ type: 'message_start', message: { id: 'msg_2' } });
    stream({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'Uzun sürecek…' } });
    while (!interrupted) await sleep(20);
    interrupted = false;
    result({ subtype: 'error_during_execution', is_error: false });
    return;
  }
  stream({ type: 'message_start', message: { id: 'msg_2' } });
  stream({ type: 'content_block_start', index: 0, content_block: { type: 'text' } });
  stream({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: `${said}Merhaba` } });
  stream({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: ' dünya, [[Ideas]] notuna baktım.' } });
  // The whole message after its pieces: already shown, not shown again.
  send({ type: 'assistant', message: { id: 'msg_2', model: 'claude-haiku-5-5', role: 'assistant', usage, content: [{ type: 'text', text: `${said}Merhaba dünya, [[Ideas]] notuna baktım.` }] }, parent_tool_use_id: null, session_id: session });
  result({});
}

let buffer = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => {
  buffer += chunk;
  let at;
  while ((at = buffer.indexOf('\n')) >= 0) {
    const line = buffer.slice(0, at).trim();
    buffer = buffer.slice(at + 1);
    if (!line) continue;
    const message = JSON.parse(line);
    log({ in: message });
    if (message.type === 'control_response') {
      waiting.get(message.response.request_id)?.(message.response.response);
      waiting.delete(message.response.request_id);
    } else if (message.type === 'control_request' && message.request.subtype === 'initialize') {
      const ready = () => send({ type: 'control_response', response: { subtype: 'success', request_id: message.request_id, response: { models: [{ value: 'default', displayName: 'Default (recommended)' }, { value: 'haiku', displayName: 'Haiku' }, { value: 'opus', displayName: 'Opus' }], current_permission_mode: 'default' } } });
      setTimeout(ready, Number(process.env.FAKE_INIT_DELAY) || 0);
    } else if (message.type === 'control_request' && message.request.subtype === 'interrupt') {
      interrupted = true;
      send({ type: 'control_response', response: { subtype: 'success', request_id: message.request_id, response: {} } });
    } else if (message.type === 'user') {
      if (gone) forgotten();
      void turn(message.message.content.map((part) => part.text ?? '').join(' '));
    }
  }
});
process.stdin.on('end', () => process.exit(0));
