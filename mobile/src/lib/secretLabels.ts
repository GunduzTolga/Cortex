/**
 * Values that only their label tells: `şifre: Kedi2024x`, `**Parola:** …`, `DbPassword=…`, a table cell beside "Wi-Fi
 * şifresi", the line under a `## Şifre` heading. The engine's rules (template/.claude/scripts/beyin_v3_secrets.py) say
 * the same with patterns no browser runs, so these are written anew, line by line; tests/fixtures/v3/parola-satirlari.json
 * holds the two together. The engine's rules for command lines and XML are not here.
 */

const WORD =
  '(?:api[_ -]?key|access[_ -]?token|token|secret[_ -]?(?:access[_ -]?)?key(?:[_ -]?base)?|private[_ -]?key|' +
  '(?:client|encryption|signing|master)[_ -]?(?:key|secret)|(?:account|shared[_ -]?access)[_ -]?key|secret|password|passwd|' +
  'pass[_ -]?phrase|(?:parola|[şs][iİ]fre)(?:m[ıi]z|n[ıi]z|s[ıi]|m|n)?|' +
  '(?:ap[iİ]|er[iİ][şs][iİ]m|g[iİ]zl[iİ]|[öo]zel)[ _-]?anahtar(?:lar[ıi]|[ıi](?:m[ıi]z|n[ıi]z|m|n)?)?)';
const AFTER_NAME = '(?![\\p{L}\\p{N}_])';
const MARKS = '["\'*_~`]{0,6}';
const QUALIFIER = '(?:[ \\t]+(?:\\([^()\\r\\n]{1,40}\\)|\\[[^\\[\\]\\r\\n]{1,40}\\]|#?\\d{1,2}))?';
const SEPARATOR = '[ \\t]*(?::=|=>|::(?=[ \\t])|:|=(?!=))[*_~]{0,3}(?:==)?[ \\t]*';
const VALUE = '["\'`]{0,3}([^\\s"\'`,;]{8,512})';

const LINE = new RegExp(`(${WORD})${AFTER_NAME}(${MARKS}${QUALIFIER}${MARKS}${SEPARATOR})${VALUE}`, 'giu');
const LOGIN = new RegExp(
  `(?:kullan[ıi]c[ıi]|user[ _-]?name|user|login|e-?(?:posta|mail)|mail|hesap)(?:[ ]ad(?:[ıi]|res[ıi]))?[ \\t]*(?:[/&+,|–-]|ve|and|ile)[ \\t]*${WORD}${AFTER_NAME}` +
    `${MARKS}${SEPARATOR}["'\`]{0,3}[^\\s"'\`,;|]{1,80}["'\`]{0,3}(?:[ \\t]*[/,;|&–-][ \\t]*|[ \\t]+(?:(?:ve|and|ile)[ \\t]+)?)["'\`]{0,3}([^\\s"'\`,;]{8,512})`,
  'giu',
);
const CELL = new RegExp(`\\|[ \\t]*${MARKS}(?:[^|\\r\\n]{1,40}[ ])?(?<![\\p{L}\\p{N}_])${WORD}${AFTER_NAME}${MARKS}:?${MARKS}[ \\t]*\\|[ \\t]*${MARKS}([^|\\s]{8,512}?)${MARKS}[ \\t]*(?=\\||$)`, 'giu');
const HEADING = new RegExp(`^[ \\t]*(?:#{1,6}[ \\t]+(?:[^#]{1,40}[ ])?${WORD}[ \\t]*:?[ \\t]*#{0,6}|(\\*\\*|__)(?:[^*_]{1,40}[ ])?${WORD}\\1)[ \\t]*$`, 'iu');
/** "Şifre:" on a line of its own, or in a list: its value may stand in a code block right below. */
const LABEL_ONLY = new RegExp(`^[ \\t>]*(?:[-*+][ \\t]+)?(?:\\*\\*|__)?(?:[^:=]{1,40}[ ])?${WORD}(?:\\*\\*|__)?[ \\t]*:(?:\\*\\*|__)?[ \\t]*$`, 'iu');
const FENCE = /^[ \t>]{0,16}(`{3,}|~{3,})[a-z+.-]{0,20}[ \t]*$/i;
const ALONE = /^[ \t]*(?:[-*+][ \t]+)?`{0,3}(?!\[\[|!\[|[#|])([^\s`]{8,512})`{0,3}[ \t]*$/u;

const PLACEHOLDERS = new Set(
  ('pass passwd password secret token apikey api_key api-key passphrase changeme change_me change-me changeit placeholder redacted none null empty ' +
    'undefined your_password your-password your_secret your-secret your_token your-token your_api_key your-api-key parola şifre sifre').split(' '),
);
const TEMPLATE = /^(?:\$(?:[A-Z_][A-Z0-9_]*|[a-z_]+|\{[^{}\s]+\}|\([^()\s]+\))|#\{[^{}\s]+\}|\{\{?[^{}]*\}?\}?|%[A-Za-z_][A-Za-z0-9_]*%|<[^<>]+>|\[[^[\]]+\]|[A-Z]+(?:_[A-Z0-9]+)+=?)$/;
/** Where a secret comes from, not the secret: settings.SECRET, os.getenv(…), form.cleaned_data[…]. */
const REFERENCE = /^[a-z_][a-zA-Z_]*(?:\.[a-zA-Z_]+|\([^()]*\)?|\[[^[\]]*\]?)+$/;
const COUNT_OR_DATE = /^(?:\d{1,3}(?:[.,]\d{3})+|\d{1,2}([./-])\d{1,2}\1\d{2,4}|\d{4}-\d{2}-\d{2}(?:T[\d:]+)?)$/;
const ADDRESS = /^<?[a-z][a-z0-9+.-]{1,20}:\/\//i;
/** "Şifre: değiştirilmedi." says how the password is, not what it is. */
const STATUS =
  /^(?:(?:değiştiril|değiş|yenilen|sıfırlan|güncellen|doğrulan|belirlen|ertelen|unutul)(?:[dt][ıiuü]|m[ae]d[ıi]|(?:m[ae]y)?[ae]c[ae]k|(?:m[ae])?m[ıiuü]ş(?:t[ıiuü]r)?)|unchanged)$/;

const isWord = (text: string) => /^\p{L}+$/u.test(text) && (/[çğıöşüÇĞİÖŞÜ]/.test(text) || (text.slice(1) === text.slice(1).toLowerCase() && text.length < 16));

/** Whether what stands behind a label explains the field instead of filling it. `plain`: the label has no marks and is no "token". */
function explains(raw: string, plain: boolean): boolean {
  if (raw.includes('[REDACTED]')) return true;
  const text = raw.replace(/^[ .,:!?()[\]}*_~"'`\\]+|[ .,:!?()[\]}*_~"'`\\]+$/g, '');
  if (!text || PLACEHOLDERS.has(text.toLowerCase()) || /^([*•x._?-])\1*$/i.test(text)) return true;
  if (TEMPLATE.test(raw) || TEMPLATE.test(text) || REFERENCE.test(raw) || COUNT_OR_DATE.test(text) || ADDRESS.test(text) || STATUS.test(text)) return true;
  // One plain word may be the password itself ("parola: fenerbahce"), but not where the label is marked up or says "token".
  return !plain && isWord(text);
}

const fillsHeading = (value: string) => /\d/.test(value) && !explains(value, false) && !/^(?:\/|\.\.?\/|~\/)/.test(value) && !/^[^\s!@#$%^&*]+\.(?:md|txt|pdf|kdbx|docx?|xlsx?|json|png|jpe?g)$/i.test(value);

/** A cell beside a label holds the value when it mixes letters and digits and is no type, model, date or path. */
function fillsCell(value: string): boolean {
  if (explains(value, false) || /^(?:\/|\.\.?\/|~\/)/.test(value) || !/\d/.test(value) || !/\p{L}/u.test(value)) return false;
  const pieces = value.split(/[-_./:+=()[\],@]/);
  return pieces.length === 1 || !pieces.every((one) => /^(?:[A-Za-z]*\d{0,4}|\d+[A-Za-z]{0,3}|\d{2}T\d{2})$/.test(one));
}

/** The name is a word of its own, behind an underscore, or the capital part of a camelCase name (dbPassword). */
function begins(line: string, at: number): boolean {
  const before = line[at - 1];
  if (before === undefined || before === '_' || !/[\p{L}\p{N}]/u.test(before)) return true;
  return /[a-z0-9]/.test(before) && /[A-Z]/.test(line[at]);
}

/** Where the values stand in the text, as [start, stop). */
export function labelledValues(text: string): Array<[number, number]> {
  const found: Array<[number, number]> = [];
  let offset = 0;
  let heading = 0; // lines left in which the value of a heading may stand
  let label = 0; // the same for a label on its own, whose value counts only inside a code block
  const lines = text.split('\n');
  for (const [at, line] of lines.entries()) {
    const add = (match: RegExpExecArray, value: string) => {
      const start = offset + match.index + match[0].lastIndexOf(value);
      found.push([start, start + value.length]);
    };
    for (const match of line.matchAll(LOGIN)) if (/\d|^[a-z]{16,}$/.test(match[1]) && !explains(match[1], false)) add(match, match[1]);
    for (const match of line.matchAll(LINE)) {
      const [, name, between, value] = match;
      const plain = !/token/i.test(name) && !/[*_~`()[\]]/.test(between);
      if (begins(line, match.index) && !explains(value, plain)) add(match, value);
    }
    for (const match of line.matchAll(CELL)) if (fillsCell(match[1])) add(match, match[1]);
    const bare = line.replace(/\r$/, '');
    const fence = heading > 0 || label > 0 ? FENCE.exec(bare) : null;
    const alone = fence && lines[at + 2]?.trim().startsWith(fence[1]) ? /^[ \t>]{0,16}(\S{8,512})[ \t]*$/.exec(lines[at + 1].replace(/\r$/, '')) : null;
    if (alone && fillsHeading(alone[1])) {
      const start = offset + line.length + 1 + alone[0].lastIndexOf(alone[1]);
      found.push([start, start + alone[1].length]);
    }
    label = LABEL_ONLY.test(bare) ? 3 : bare.trim() ? 0 : label - 1;
    if (HEADING.test(bare)) heading = 3;
    else if (heading > 0) {
      const alone = ALONE.exec(bare);
      if (alone && fillsHeading(alone[1])) add(alone, alone[1]);
      heading = bare.trim() ? 0 : heading - 1;
    }
    offset += line.length + 1;
  }
  return found;
}
