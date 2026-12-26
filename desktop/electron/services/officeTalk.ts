import path from 'node:path';
import { CORE_SCHEMA, load } from 'js-yaml';
import { splitProperties } from '../../core/vaultNotes';
import { TALK_TOOLS, type TalkLine, type TalkPerson, type TalkRequest, type TalkTool } from '../../shared/office';
import { askOnce, CLAUDE_MODELS, modelsOf } from './askOnce';
import { readSettings } from './settings';
import { readVaultNote, vaultIndex } from './vaultNotes';

/**
 * The office's live conversations (shared/office.ts): the model the person chose in the office's
 * settings writes a short scene for the team, about the notes they last worked on.
 *
 * What goes to the model is what the office's settings say goes: the titles of the notes edited
 * last and a short piece of each, the cast, how the person is addressed. Not the inbox, and no note
 * the engine marks private or from a source it does not trust: a clipboard, a mail, a forwarded
 * Telegram message caught there. A model server on this
 * machine keeps it on the machine; Claude Code sends it to Anthropic, as any of its turns does.
 * It is asked once, with no tools (services/askOnce.ts).
 */

const NOTES = 6;
const PIECE = 220;
const LINE = 120;

let writing = false;

const say = (tr: string, en: string) => (readSettings().language === 'en' ? en : tr);

export async function talkModels(tool: unknown): Promise<{ models: string[]; loaded: string[] }> {
  if (!TALK_TOOLS.includes(tool as TalkTool)) throw new Error(say('Ofis bu araçla konuşma yazamaz.', 'Not a tool the office talks through.'));
  if (tool === 'claude') return { models: CLAUDE_MODELS, loaded: [] };
  const { models, loaded } = await modelsOf(tool as TalkTool);
  return { models, loaded };
}

/** A note's body as a short plain piece: no properties block, no Markdown marks, one line. */
export function pieceOf(text: string, limit = PIECE): string {
  const body = text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
  const plain = body
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!?\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^#+\s*/gm, '')
    .replace(/[*_`>~=]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return plain.length > limit ? `${plain.slice(0, limit).trimEnd()}…` : plain;
}

/** The vault's inbox, at its top (`📥 000-Inbox`), as core/vaultNotes.ts finds it: what was caught there is the person's, not yet a note. */
const IN_INBOX = /^(?:[^/]*\s)?000-Inbox\//;

// From AvenoxBeyin 3.19.0 (#963), MIT License, Copyright (c) 2026 Avenox.
// The engine's privacy rule (beyin_v3.py normalize_privacy_metadata), which the phone applies too:
// a `private`/`gizli`/`özel` flag counts unless it is an explicit no, so `1`, `on` or `doğru` cannot open a note.
const PRIVACY_WORDS = new Set(['private', 'gizli', 'özel', 'ozel']);
/** The Turkish name of `visibility`: it hides a note when it says private, and any other word there opens nothing. */
const TURKISH_VISIBILITY = new Set(['görünürlük', 'gorunurluk']);
const PRIVACY_NO = new Set(['', 'false', 'no', 'n', 'off', '0', 'hayir', 'yok', 'yanlis', 'yanliş']);

/** Trimmed and lowercased, Turkish dotted and dotless i read as i: `GİZLİ` and `gızlı` are `gizli`. */
function privacyFold(value: string): string {
  return value.trim().normalize('NFC').replace(/İ/g, 'i').replace(/ı/g, 'i').toLowerCase().replace(/i\u0307/g, 'i').normalize('NFC');
}

function privacyFlag(value: unknown): boolean {
  if (value === null || value === undefined || value === false) return false;
  if (value === true) return true;
  if (typeof value === 'number') return value !== 0;
  if (typeof value === 'string') return !PRIVACY_NO.has(privacyFold(value));
  return true;
}

function privacyTag(value: unknown): boolean {
  const items = typeof value === 'string' ? value.split(',') : Array.isArray(value) ? value.filter((one): one is string => typeof one === 'string') : [];
  return items.some((item) => {
    return PRIVACY_WORDS.has(privacyFold(item.trim().replace(/^#+/, '')).split('/', 1)[0]);
  });
}

/**
 * The note's own properties, or null when they cannot be read: a header that will not parse may be
 * one that says private. Without js-yaml's JSON mode two equal keys are an error, not the last one.
 */
function propertiesOf(text: string): Record<string, unknown> | null {
  const { yaml } = splitProperties(text);
  if (yaml === null || !yaml.trim()) return {};
  if (yaml.length > 64 * 1024) return null;
  let parsed: unknown;
  try {
    parsed = load(yaml, { schema: CORE_SCHEMA });
  } catch {
    return null;
  }
  if (parsed === null || parsed === undefined) return {};
  return typeof parsed === 'object' && !Array.isArray(parsed) ? (parsed as Record<string, unknown>) : null;
}

/**
 * Whether the engine marks a note as not to go anywhere: private (a clipboard, a mail, a file caught,
 * `Visibility: Private`, `gizli: evet`, `özel: true`, `görünürlük: gizli`, `tags: [private]`), or from a source it does
 * not trust (`trust: untrusted`, `trusted: no`).
 * Only public and internal open a note; a visibility it does not know, or two that disagree, do not.
 */
export function keptPrivate(text: string): boolean {
  const properties = propertiesOf(text);
  if (properties === null) return true;
  const open = new Set<string>();
  for (const [key, found] of Object.entries(properties)) {
    const name = privacyFold(key);
    if (name === 'visibility') {
      const visibility = typeof found === 'string' ? privacyFold(found) : '';
      if (visibility !== 'public' && visibility !== 'internal') return true;
      open.add(visibility);
    } else if (PRIVACY_WORDS.has(name) && privacyFlag(found)) return true;
    else if (TURKISH_VISIBILITY.has(name) && typeof found === 'string' && PRIVACY_WORDS.has(privacyFold(found))) return true;
    else if ((name === 'tags' || name === 'tag') && privacyTag(found)) return true;
  }
  if (open.size > 1) return true;
  const value = (key: string) => {
    const found = Object.entries(properties).find(([name]) => name.toLowerCase() === key)?.[1];
    return typeof found === 'string' ? found.trim().toLowerCase() : found;
  };
  const trusted = value('trusted');
  if (trusted !== undefined && trusted !== null && trusted !== '' && !privacyFlag(trusted)) return true;
  return value('untrusted') === true || value('trust') === 'untrusted' || value('kaynak_guveni') === 'guvenilmeyen';
}

/** The notes worked on last, by title with a short piece: what Cortex's engine keeps left out, and what it marks private. */
async function recentNotes(): Promise<Array<{ title: string; piece: string }>> {
  const index = await vaultIndex();
  const candidates = index.notes
    .filter((note) => !note.keeper && !note.tooLarge && !/^(receipts|daily|knowledge)\//.test(note.path) && !IN_INBOX.test(note.path.normalize('NFC')))
    .sort((a, b) => b.modified - a.modified)
    .slice(0, NOTES * 4);
  const out: Array<{ title: string; piece: string }> = [];
  for (const note of candidates) {
    if (out.length >= NOTES) break;
    let text = '';
    try {
      text = (await readVaultNote(note.path)).text ?? '';
    } catch {
      text = '';
    }
    if (keptPrivate(text)) continue;
    out.push({ title: path.posix.basename(note.path).replace(/\.md$/i, ''), piece: pieceOf(text) });
  }
  return out;
}

/** What the model is asked, in the window's language. */
export function scenePrompt(
  cast: TalkPerson[],
  notes: Array<{ title: string; piece: string }>,
  userName: string | null,
  language: 'tr' | 'en',
): { system: string; user: string } {
  const people = cast.map((one) => `- ${one.id} · ${one.name} (${one.role}): ${one.bio}`).join('\n');
  const list = notes.length ? notes.map((one, i) => `${i + 1}. «${one.title}»${one.piece ? ` — ${one.piece}` : ''}`).join('\n') : '';
  if (language === 'en') {
    return {
      system: [
        "Inside Cortex, a notes app, there is a pixel-art office whose team works on the user's notes. You write its short scenes.",
        'Rules:',
        '- English, natural, a little funny, short: 4 to 6 lines.',
        '- Two or three people talk, chosen from the cast; keep who they are.',
        '- Name at least one of the notes by its title.',
        `- At most ${LINE - 30} characters a line.`,
        userName ? `- The user is called "${userName}"; the team may speak of them by that name.` : "- The user may be spoken of as the vault's owner.",
        '- Pyn is the boss: if Pyn speaks, it is very short ("Hmm.").',
        '- Answer with JSON only: {"lines":[{"who":"<cast id>","text":"..."}]}',
      ].join('\n'),
      user: `Cast:\n${people}\n\n${list ? `Notes worked on last:\n${list}` : 'No notes worked on yet: the team talks about getting started.'}`,
    };
  }
  return {
    system: [
      'Cortex adlı bir not uygulamasının içinde piksel sanatıyla çizilmiş bir ofis var; ekibi kullanıcının notları üzerinde çalışıyor. Sen bu ofisin kısa sahnelerini yazıyorsun.',
      'Kurallar:',
      '- Türkçe, doğal, biraz esprili ve kısa: 4 ila 6 satır.',
      '- Kadrodan iki ya da üç kişi konuşsun; kişiliklerini koru.',
      '- Notlardan en az birinin başlığını adıyla an.',
      `- Bir satır en fazla ${LINE - 30} karakter.`,
      userName ? `- Kullanıcıya "${userName}" denir; ekip ondan bu adla söz edebilir.` : '- Kullanıcıdan "kasanın sahibi" diye söz edilebilir.',
      '- Pyn patrondur: konuşursa çok kısa konuşur ("Hmm.").',
      '- Yalnız JSON ver: {"lines":[{"who":"<kişi id>","text":"..."}]}',
    ].join('\n'),
    user: `Kadro:\n${people}\n\n${list ? `Son çalışılan notlar:\n${list}` : 'Henüz not yok: ekip işe başlamaktan konuşsun.'}`,
  };
}

/**
 * The lines in what the model answered: its JSON, or, from a model that wrote the scene as a
 * script, "Name: line" rows. Only the cast speaks; thinking (<think>…</think>) is not a line.
 */
export function linesOf(answer: string, cast: TalkPerson[]): TalkLine[] {
  const text = answer.replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
  const ids = new Set(cast.map((one) => one.id));
  const byName = new Map(cast.map((one) => [one.name.toLocaleLowerCase('tr'), one.id]));
  const clean = (one: string) => one.replace(/\s+/g, ' ').trim().slice(0, LINE);
  const start = text.indexOf('{');
  const end = text.lastIndexOf('}');
  if (start >= 0 && end > start) {
    try {
      const value = JSON.parse(text.slice(start, end + 1)) as { lines?: unknown };
      if (Array.isArray(value.lines)) {
        const lines = value.lines
          .map((one) => one as { who?: unknown; text?: unknown })
          .map((one) => {
            const who = typeof one.who === 'string' ? one.who.trim().toLocaleLowerCase('tr') : '';
            return { who: ids.has(who) ? who : (byName.get(who) ?? ''), text: typeof one.text === 'string' ? clean(one.text) : '' };
          })
          .filter((one) => one.who && one.text);
        if (lines.length) return lines.slice(0, 8);
      }
    } catch {
      /* not JSON after all: read it as a script below */
    }
  }
  const lines: TalkLine[] = [];
  for (const row of text.split(/\r?\n/)) {
    const match = row.match(/^\s*[-*]?\s*\**([^:*]{2,24})\**\s*:\s*(.+)$/);
    if (!match) continue;
    const name = match[1].trim().toLocaleLowerCase('tr');
    const who = ids.has(name) ? name : byName.get(name);
    if (who) lines.push({ who, text: clean(match[2].replace(/^["“]|["”]$/g, '')) });
  }
  return lines.slice(0, 8);
}

export async function officeTalk(request: unknown): Promise<TalkLine[]> {
  const asked = (request && typeof request === 'object' ? request : {}) as Partial<TalkRequest>;
  if (!TALK_TOOLS.includes(asked.tool as TalkTool)) throw new Error(say('Ofis bu araçla konuşma yazamaz.', 'Not a tool the office talks through.'));
  const cast = (Array.isArray(asked.cast) ? asked.cast : [])
    .filter((one): one is TalkPerson => Boolean(one) && typeof one.id === 'string' && typeof one.name === 'string')
    .map((one) => ({ id: one.id, name: one.name, role: String(one.role ?? ''), bio: String(one.bio ?? '').slice(0, 300) }))
    .slice(0, 16);
  if (cast.length < 2) throw new Error(say('Konuşma için ofiste en az iki kişi gerek.', 'The office needs two people to talk.'));
  if (writing) throw new Error(say('Bir konuşma zaten yazılıyor.', 'A conversation is already being written.'));
  writing = true;
  try {
    const language = asked.language === 'en' ? 'en' : 'tr';
    const { system, user } = scenePrompt(cast, await recentNotes(), readSettings().userName, language);
    const answer = await askOnce({ tool: asked.tool as TalkTool, model: typeof asked.model === 'string' ? asked.model : null, system, user });
    const lines = linesOf(answer, cast);
    if (!lines.length) throw new Error(say('Model bir konuşma yazmadı; başka bir model dene.', 'The model wrote no conversation; try another model.'));
    return lines;
  } finally {
    writing = false;
  }
}
