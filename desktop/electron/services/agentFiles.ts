import zlib from 'node:zlib';

/**
 * The files Pyn writes from the browser (services/browserAgent.ts): a table as an Excel workbook or a CSV, and a report
 * as an HTML page for the PDF printer. Made here with nothing but Node: an .xlsx is a ZIP of a few XML files, written
 * with the cells as inline strings and numbers, so nothing on a page can become a formula; a CSV cell that would start
 * one in a spreadsheet (`=`, `+`, `-`, `@`) is written as text.
 */

export type Cell = string | number | boolean | null;

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

export function crc32(data: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of data) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

/** A ZIP of the files, each deflated, with a fixed date (a file the same each time it is written from the same rows). */
export function zip(files: Array<{ name: string; data: Buffer }>): Buffer {
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;
  // 1 January 2026, 00:00, in DOS time.
  const date = ((2026 - 1980) << 9) | (1 << 5) | 1;
  for (const file of files) {
    const name = Buffer.from(file.name, 'utf8');
    const packed = zlib.deflateRawSync(file.data);
    const crc = crc32(file.data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8);
    local.writeUInt16LE(0, 10);
    local.writeUInt16LE(date, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(packed.length, 18);
    local.writeUInt32LE(file.data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(8, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(date, 14);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(packed.length, 20);
    central.writeUInt32LE(file.data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt32LE(offset, 42);
    locals.push(local, name, packed);
    centrals.push(central, name);
    offset += local.length + name.length + packed.length;
  }
  const directory = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, directory, end]);
}

/** Text as XML holds it: the five marks escaped, and the characters XML 1.0 does not allow left out. */
export function xmlText(text: string): string {
  return text
    .replace(/[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/gu, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

/** A column's letters: 0 is A, 26 is AA. */
export function columnName(index: number): string {
  let name = '';
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  return name;
}

/** The longest text a cell of Excel holds. */
const CELL_MAX = 32767;
export const ROWS_MAX = 100_000;
export const COLUMNS_MAX = 200;

function cellXml(value: Cell, ref: string, style: number): string {
  const styled = style ? ` s="${style}"` : '';
  if (value === null || value === undefined || value === '') return '';
  if (typeof value === 'number') return Number.isFinite(value) ? `<c r="${ref}"${styled}><v>${value}</v></c>` : '';
  if (typeof value === 'boolean') return `<c r="${ref}"${styled} t="b"><v>${value ? 1 : 0}</v></c>`;
  return `<c r="${ref}"${styled} t="inlineStr"><is><t xml:space="preserve">${xmlText(String(value).slice(0, CELL_MAX))}</t></is></c>`;
}

/** An Excel workbook of one sheet: the header row in bold, frozen, with a filter. */
export function writeXlsx(columns: readonly string[], rows: ReadonlyArray<readonly Cell[]>, sheet = 'Pyn'): Buffer {
  const width = Math.min(columns.length, COLUMNS_MAX);
  const body = rows.slice(0, ROWS_MAX);
  const lines = [columns.slice(0, width), ...body.map((row) => row.slice(0, width))].map((row, at) => {
    const cells = row.map((value, column) => cellXml(value as Cell, `${columnName(column)}${at + 1}`, at === 0 ? 1 : 0)).join('');
    return `<row r="${at + 1}">${cells}</row>`;
  });
  const last = `${columnName(Math.max(width - 1, 0))}${body.length + 1}`;
  const widths = columns.slice(0, width).map((name, column) => {
    const longest = Math.max(String(name).length, ...body.slice(0, 200).map((row) => String(row[column] ?? '').length));
    return `<col min="${column + 1}" max="${column + 1}" width="${Math.min(Math.max(longest + 2, 8), 60)}" customWidth="1"/>`;
  });
  const sheetXml =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
    '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' +
    `<cols>${widths.join('')}</cols>` +
    `<sheetData>${lines.join('')}</sheetData>` +
    (width ? `<autoFilter ref="A1:${last}"/>` : '') +
    '</worksheet>';
  const name = xmlText(sheet.replace(/[\\/?*[\]:]/g, ' ').slice(0, 31) || 'Pyn');
  const files = [
    {
      name: '[Content_Types].xml',
      text:
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
        '<Default Extension="xml" ContentType="application/xml"/>' +
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' +
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' +
        '</Types>',
    },
    {
      name: '_rels/.rels',
      text:
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>' +
        '</Relationships>',
    },
    {
      name: 'xl/workbook.xml',
      text:
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' +
        `<sheets><sheet name="${name}" sheetId="1" r:id="rId1"/></sheets>` +
        (width ? `<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'${name.replace(/'/g, "''")}'!$A$1:$${columnName(width - 1)}$${body.length + 1}</definedName></definedNames>` : '') +
        '</workbook>',
    },
    {
      name: 'xl/_rels/workbook.xml.rels',
      text:
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>' +
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' +
        '</Relationships>',
    },
    {
      name: 'xl/styles.xml',
      text:
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>' +
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>' +
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' +
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>' +
        '</styleSheet>',
    },
    { name: 'xl/worksheets/sheet1.xml', text: sheetXml },
  ];
  return zip(files.map((file) => ({ name: file.name, data: Buffer.from(file.text, 'utf8') })));
}

/** One cell of a CSV: quoted when it must be, and a would-be formula kept as text. */
function csvCell(value: Cell): string {
  if (value === null || value === undefined) return '';
  let text = String(value);
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\r\n;]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** A CSV with a byte order mark, so Excel reads its Turkish letters as they are. */
export function writeCsv(columns: readonly string[], rows: ReadonlyArray<readonly Cell[]>): Buffer {
  const lines = [columns, ...rows.slice(0, ROWS_MAX)].map((row) => row.slice(0, COLUMNS_MAX).map((one) => csvCell(one as Cell)).join(','));
  return Buffer.from(`\ufeff${lines.join('\r\n')}\r\n`, 'utf8');
}

/** Rows as the model gave them, made cells: anything that is not a string, a number, a boolean or null is said as text. */
export function cellsOf(rows: unknown): Cell[][] {
  if (!Array.isArray(rows)) return [];
  return rows.slice(0, ROWS_MAX).map((row) =>
    (Array.isArray(row) ? row : [row]).slice(0, COLUMNS_MAX).map((value): Cell => {
      if (value === null || typeof value === 'string' || typeof value === 'boolean') return value;
      if (typeof value === 'number') return Number.isFinite(value) ? value : null;
      if (value === undefined) return null;
      return JSON.stringify(value);
    }),
  );
}

/* ------------------------------------------------------------------ */
/* A report: Markdown to an HTML page, for the PDF printer             */
/* ------------------------------------------------------------------ */

const escapeHtml = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** A line's marks: **bold**, *italic*, `code`; nothing else of HTML passes, links stay text. */
function inline(text: string): string {
  const parts = text.split(/(`[^`]+`)/g);
  return parts
    .map((part) => {
      if (/^`[^`]+`$/.test(part)) return `<code>${escapeHtml(part.slice(1, -1))}</code>`;
      return escapeHtml(part)
        .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
        .replace(/__([^_]+)__/g, '<strong>$1</strong>')
        .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>')
        .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '$1 ($2)');
    })
    .join('');
}

const tableRow = (line: string) =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((one) => one.trim());

/** The Markdown a model writes, as HTML: headings, paragraphs, lists, quotes, rules, tables, code blocks. */
export function markdownHtml(markdown: string): string {
  const lines = markdown.replace(/\r\n?/g, '\n').split('\n');
  const out: string[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) out.push(`<p>${paragraph.map(inline).join('<br>')}</p>`);
    paragraph = [];
  };
  for (let at = 0; at < lines.length; at += 1) {
    const line = lines[at];
    if (/^```/.test(line.trim())) {
      flush();
      const code: string[] = [];
      for (at += 1; at < lines.length && !/^```/.test(lines[at].trim()); at += 1) code.push(lines[at]);
      out.push(`<pre>${escapeHtml(code.join('\n'))}</pre>`);
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      flush();
      out.push(`<h${heading[1].length}>${inline(heading[2])}</h${heading[1].length}>`);
      continue;
    }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      flush();
      out.push('<hr>');
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && at + 1 < lines.length && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[at + 1])) {
      flush();
      const head = tableRow(line);
      const rows: string[][] = [];
      for (at += 2; at < lines.length && /^\s*\|.*\|\s*$/.test(lines[at]); at += 1) rows.push(tableRow(lines[at]));
      at -= 1;
      const numeric = head.map((_, column) => rows.length > 0 && rows.every((row) => /^[-+]?[\d.,%\s₺$€]+$/.test(row[column] ?? '') || !(row[column] ?? '')));
      out.push(
        `<table><thead><tr>${head.map((cell) => `<th>${inline(cell)}</th>`).join('')}</tr></thead><tbody>${rows
          .map((row) => `<tr>${head.map((_, column) => `<td${numeric[column] ? ' class="n"' : ''}>${inline(row[column] ?? '')}</td>`).join('')}</tr>`)
          .join('')}</tbody></table>`,
      );
      continue;
    }
    const item = /^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/.exec(line);
    if (item) {
      flush();
      const ordered = item[1] !== undefined;
      const items: string[] = [];
      for (; at < lines.length; at += 1) {
        const one = /^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/.exec(lines[at]);
        if (!one || (one[1] !== undefined) !== ordered) break;
        items.push(`<li>${inline(one[2])}</li>`);
      }
      at -= 1;
      out.push(ordered ? `<ol>${items.join('')}</ol>` : `<ul>${items.join('')}</ul>`);
      continue;
    }
    const quote = /^\s*>\s?(.*)$/.exec(line);
    if (quote) {
      flush();
      const said: string[] = [];
      for (; at < lines.length; at += 1) {
        const one = /^\s*>\s?(.*)$/.exec(lines[at]);
        if (!one) break;
        said.push(inline(one[1]));
      }
      at -= 1;
      out.push(`<blockquote>${said.join('<br>')}</blockquote>`);
      continue;
    }
    if (!line.trim()) {
      flush();
      continue;
    }
    paragraph.push(line.trim());
  }
  flush();
  return out.join('\n');
}

/** The report as a whole page: its title, the date, and the body, set for A4. No script, nothing fetched. */
export function reportPage(title: string, markdown: string, date: string): string {
  return `<!doctype html>
<html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>${escapeHtml(title)}</title>
<style>
@page { size: A4; margin: 18mm 16mm; }
body { font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: #1f1f1f; font-size: 11pt; line-height: 1.5; }
header { border-bottom: 2px solid #FEC104; margin-bottom: 14pt; padding-bottom: 6pt; }
header h1 { margin: 0; font-size: 20pt; }
header p { margin: 2pt 0 0; color: #777; font-size: 9pt; }
h1 { font-size: 17pt; } h2 { font-size: 14pt; margin-top: 16pt; } h3 { font-size: 12pt; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; font-size: 10pt; page-break-inside: auto; }
th, td { border: 1px solid #ddd; padding: 4pt 6pt; text-align: left; vertical-align: top; }
th { background: #f6f3ea; } td.n { text-align: right; font-variant-numeric: tabular-nums; }
tr { page-break-inside: avoid; }
code, pre { font-family: Consolas, "Courier New", monospace; font-size: 9.5pt; background: #f5f5f5; }
pre { padding: 6pt; white-space: pre-wrap; }
blockquote { border-left: 3px solid #FEC104; margin: 8pt 0; padding: 2pt 10pt; color: #444; }
hr { border: 0; border-top: 1px solid #ddd; }
</style></head>
<body><header><h1>${escapeHtml(title)}</h1><p>${escapeHtml(date)} · Pyn</p></header>
${markdownHtml(markdown)}
</body></html>`;
}
