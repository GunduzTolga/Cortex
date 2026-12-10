import { Marked, type TokenizerAndRendererExtension, type Tokens } from 'marked';

/**
 * A note as HTML for reading. A note can hold outside content (a web capture), so the HTML a note carries is shown as
 * text, never run; links go out only to http(s) addresses, and an Obsidian `[[link]]` becomes a tappable name the app
 * opens itself.
 */

const escape = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const wikilink: TokenizerAndRendererExtension = {
  name: 'wikilink',
  level: 'inline',
  start: (src: string) => {
    const at = src.indexOf('[[');
    return at < 0 ? undefined : at;
  },
  tokenizer(src: string) {
    const found = /^!?\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]+))?\]\]/.exec(src);
    if (!found) return undefined;
    return { type: 'wikilink', raw: found[0], target: found[1].trim(), label: (found[2] ?? found[1]).trim() };
  },
  renderer(token) {
    const { target, label } = token as unknown as { target: string; label: string };
    return `<a href="#" data-note="${escape(target)}">${escape(label)}</a>`;
  },
};

/** Obsidian's callout kinds in the person's words, for a callout written without its own title. */
const CALLOUT_WORDS: Record<string, string> = {
  note: 'Not',
  abstract: 'Özet',
  summary: 'Özet',
  info: 'Bilgi',
  todo: 'Yapılacak',
  tip: 'İpucu',
  hint: 'İpucu',
  success: 'Tamam',
  check: 'Tamam',
  done: 'Tamam',
  question: 'Soru',
  help: 'Soru',
  faq: 'Soru',
  warning: 'Uyarı',
  caution: 'Uyarı',
  attention: 'Uyarı',
  failure: 'Olmadı',
  fail: 'Olmadı',
  missing: 'Eksik',
  danger: 'Tehlike',
  error: 'Hata',
  bug: 'Hata',
  example: 'Örnek',
  quote: 'Alıntı',
  cite: 'Alıntı',
};

const marked: Marked = new Marked({
  gfm: true,
  breaks: true,
  extensions: [wikilink],
  renderer: {
    // `> [!warning] Title` is an Obsidian callout: a tinted box with its title, as the desktop draws it.
    blockquote(token: Tokens.Blockquote) {
      const found = /^\[!([a-z-]+)\][+-]?[ \t]*([^\n]*)\n?([\s\S]*)$/i.exec(token.text);
      if (!found) return `<blockquote>\n${this.parser.parse(token.tokens)}</blockquote>\n`;
      const kind = found[1].toLowerCase();
      const title = found[2].trim() ? marked.parseInline(found[2].trim(), { async: false }) : escape(CALLOUT_WORDS[kind] ?? kind);
      const inner = found[3].trim() ? marked.parse(found[3], { async: false }) : '';
      return `<div data-callout="${kind}"><p class="callout-title">${title}</p>${inner}</div>\n`;
    },
    html(token: Tokens.HTML | Tokens.Tag) {
      return escape(token.text);
    },
    link(token: Tokens.Link) {
      const text = this.parser.parseInline(token.tokens);
      return /^https?:\/\//i.test(token.href) ? `<a href="${escape(token.href)}" data-external="1">${text}</a>` : text;
    },
    image(token: Tokens.Image) {
      // Images live in the vault's attachments, which the phone does not fetch: their name stands for them.
      return `<em>[${escape(token.text || 'görsel')}]</em>`;
    },
  },
});

/** The note's body (without frontmatter) as safe HTML. */
export function renderNote(body: string): string {
  return marked.parse(body, { async: false });
}
