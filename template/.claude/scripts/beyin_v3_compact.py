"""Lossless size control for the two companion handoff files (#96): rotate, never delete.

Runs only as the explicit `beyin.py companion-compact` command: no timer, no model call,
no interpretation of the text. When Last-Session.md or Threads.md is over its limit, the
Previous/Closed history section and then the oldest dated entries move verbatim into a
private monthly archive beside the companion files, until the file fits. The newest entry
of every container (the handoff, each thread) always stays. Every line either stays or
moves; nothing is rewritten, summarized or dropped, except that a plain relative `../` link in
moved text gets one more `../` so it still reaches the same file from Arşiv/.

Decisions (`**Karar:**`, `**Karar (Ad):**`, `**Decision:**`) in the moved text are also copied,
whole and once each, to Kararlar.md beside the companion files with the heading of
the card they came from, so a decision stays in plain sight after its card is archived.
"""
import bisect
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import os
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import time
import unicodedata
from urllib.parse import unquote

from beyin_v3_companion import LIMITS, directory, read_limits

LINE = re.compile(r'[^\n]*\n|[^\n]+$')
HEADING = re.compile(r'(#{1,6})[ \t]')
FENCE = re.compile(r' {0,3}(`{3,}|~{3,})')
# Month names for dates written out as `12 Ekim 2026` or `12 October 2026`. A day range such
# as `4→5 Ekim 2026` or `26–27 Eylül 2026` dates the entry by its last day.
MONTHS = {name: number for number, names in enumerate((
    ('ocak', 'january'), ('şubat', 'subat', 'february'), ('mart', 'march'), ('nisan', 'april'),
    ('mayıs', 'mayis', 'may'), ('haziran', 'june'), ('temmuz', 'july'), ('ağustos', 'agustos', 'august'),
    ('eylül', 'eylul', 'september'), ('ekim', 'october'), ('kasım', 'kasim', 'november'),
    ('aralık', 'aralik', 'december')), 1) for name in names}
_DATE = (r'(?:\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])'
         r'|(?:\d{1,2}[ \t]*[-–→][ \t]*)?(\d{1,2})[ \t]+('
         + '|'.join(sorted(MONTHS, key=len, reverse=True)) + r')[ \t]+(\d{4}))(?!\d)')
DATE = re.compile(r'(?<!\d)' + _DATE, re.IGNORECASE)
CLOCK = re.compile(r'(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)')
ITEM = re.compile(r'(?:[-*+]|\d{1,3}[.)])[ \t]')
LEADING = re.compile(r'(?:(?:[-*+>]|\d{1,3}[.)])[ \t]+)?[*_`\[(]*' + _DATE, re.IGNORECASE)
# The same section names the context extractor already treats as history.
HISTORY = {'Last-Session.md': re.compile(r'(?i)## (?:Previous|Önceki)'),
           'Threads.md': re.compile(r'(?i)## (?:Closed|Kapan|Kapalı)')}
# Headings up to this level are containers, never entries: Last-Session cards sit under
# its title; in Threads every ### heading is a thread whose newest update stays.
CONTAINER = {'Last-Session.md': 1, 'Threads.md': 3}
# A dated line directly under the Active section (or the title) may be a whole thread,
# not an update of one, so in Threads only updates inside a named thread heading move.
ACTIVE = re.compile(r'(?i)#{1,2}[ \t]+(?:Active|Aktif|Açık|Acik|Open)|#[ \t]')
ADDED_HISTORY = {'Last-Session.md': '## Önceki oturumlar', 'Threads.md': '## Kapanan konular'}
ARCHIVE_DIRECTORY = 'Arşiv'
POINTER = 'Arşivlenen metin: `{}`'
BACKUP = '{} karakter tam metin yedeği (needs_rewrite)'
POINTER_LINE = re.compile(r'Arşivlenen metin: `[^`\n]+`[ \t]*\r?\n?$')
LOCK_NAME = '.beyin-compact.lock'
DECISIONS = 'Kararlar.md'
DECISION = re.compile(r'[ \t]*(?:[-*+][ \t]+(?:\[[ xX]\][ \t]+)?)?\*\*(?:Karar(?:[ \t]+\d+)?(?:[ \t]+\([^*\n)]{1,40}\))?|Decision):[ \t]*\*\*', re.I)
# A bold label that opens a line (`**Dosyalar:** ...`) or a rule: a decision never runs on into one.
CARD_FIELD = re.compile(r'\*\*[^*\n]{1,48}(?::\*\*|\*\*:)')
RULE = re.compile(r'[ \t]{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$')
# The field of a topic that says where it stands now, bold or plain.
THREAD_FIELD = re.compile(
    r'(?i)(?:\*\*)?(status|durum|next(?: step)?|sonraki ad[ıi]m|s[ıi]radaki ad[ıi]m)(?:[ \t]*\([^\n]*?\))?[ \t]*:(?:\*\*)?(?:[ \t]|$)')
DECISION_KEY = re.compile(r'<!-- beyin-decision: ([0-9a-f]{64}) -->')


class _LockError(Exception):
    pass


def _iso(match):
    """`2026-10-12` for a DATE match, written-out dates included; None for an impossible day."""
    try:
        if not match[1]:
            return datetime.strptime(match[0], '%Y-%m-%d').strftime('%Y-%m-%d')
        month = match[2].replace('İ', 'i').lower()
        return datetime(int(match[3]), MONTHS[month], int(match[1])).strftime('%Y-%m-%d')
    except (KeyError, ValueError):
        return None


def stamp(line, heading=False):
    """(ISO date, time) of an entry-opening line, or None.

    The date (ISO, or written out as in MONTHS) must be among the first 48 characters and,
    outside headings, before any colon: `**Status:** active, 2026-10-01` is a field,
    `2026-09-24 14:05: ...` and `12 Ekim 2026: ...` are entries.
    """
    text = unicodedata.normalize('NFC', line.strip())
    date = DATE.search(text, 0, 48)
    iso = _iso(date) if date else None
    if not iso:
        return None
    colon = text.find(':')
    if not heading and 0 <= colon < date.start():
        return None
    clock = CLOCK.search(text, date.end(), date.end() + 12)
    return iso, (clock[1].zfill(2) + ':' + clock[2]) if clock else ''


def _frontmatter_end(lines):
    if not lines or lines[0].lstrip('\ufeff').rstrip('\r\n') != '---':
        return 0
    for index in range(1, len(lines)):
        if lines[index].rstrip('\r\n') in ('---', '...'):
            return index + 1
    return 0


def _open_fence(line):
    # CommonMark forbids a backtick in a backtick fence's info string; inline code
    # like ```code``` cannot swallow the lines below it.
    opened = FENCE.match(line)
    if opened and not (opened[1][0] == '`' and '`' in line[opened.end():]):
        return opened[1]
    return None


def _close_fence(line, fence):
    return re.match(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}[ \t]*$', line)


# From AvenoxBeyin 3.24.0 (#1309, issue #1289), MIT License, Copyright (c) 2026 Avenox.
# The archive sits one folder deeper (Arşiv/), so a moved link that starts with '../' gets one
# more '../' and still reaches the same file. Only the plainest form is rewritten: a one-line
# inline link or image `[text](../path)` / `![alt](<../a b.md> "title")` on a plain line of a
# paragraph the whole source parses the same way in any context. Everything else keeps its
# bytes: code, comments, HTML, math, block quotes, indented or list-nested blocks, reference
# definitions, footnotes, tables, wikilinks, autolinks, other relative forms ('x.md', './x.md')
# and targets that leave the vault. One unsure construct leaves the line, its paragraph or the
# whole file as the live note had it.
_LINK_HEAD = r'(?<![\\\[\]])(!?\[[^\[\]\\`<>\r\n]*\]\([ \t]*(?![ \t]))'  # no backtracking into the spaces
_LINK_TAIL = r'((?:[ \t]+"[^"\\`$|\r\n]*")?[ \t]*\))'
_RELINK = re.compile(_LINK_HEAD + r'(<\.\./[^<>\\&`$|\[\]\r\n]*>|\.\./[^\s()<>\\&"`$|\[\]\x00-\x1f\x7f]*)' + _LINK_TAIL)
_ANY_LINK = re.compile(_LINK_HEAD + r'(<[^<>\\`$|\[\]\r\n]*>|[^\s()<>\\`$|\[\]\x00-\x1f\x7f]*)' + _LINK_TAIL)
# One pass per kind, so a false opening of one kind (say in code) cannot swallow a real one of
# another. `%%` and `$$` toggle, so their pairing is unsure: from the first one to the end.
_RELINK_OPAQUE = [re.compile(p, re.S | re.I) for p in (
    r'<!--.*?(?:-->|\Z)', r'<\?.*?(?:\?>|\Z)', r'<!\[CDATA\[.*?(?:\]\]>|\Z)', r'<![A-Za-z].*?(?:>|\Z)',
    r'<(?:script|pre|style|textarea)\b.*?(?:</(?:script|pre|style|textarea)>|\Z)', r'(?:%%|\$\$).*')]
_RELINK_CONTAINER = r'(?:[ \t>]|(?:[-*+]|\d{1,9}[.)])(?=[ \t]))*'
_RELINK_FENCE = re.compile('(' + _RELINK_CONTAINER + ')(?:`{3}|~{3})')
_RELINK_HTML = re.compile(_RELINK_CONTAINER + '<')
_RELINK_PLAIN = re.compile(r' {0,3}(?:(?:[-*+]|\d{1,9}[.)]) {1,4}(?=[^ \t]))*(?!(?:[-*+]|\d{1,9}[.)])[ \t])[^ \t>]')
# Left after one-line inline links are blanked out, any of these makes its whole paragraph unsure.
_RELINK_RISKY = re.compile(r'[`<|$]|\[\[|\]\]|\[\^|\^\[|\]:|\]\(|://|www\.', re.I)


def _relink_line(line, depth):
    def target(match):
        bare = match[2].strip('<>')
        path = re.split('[#?]', bare, maxsplit=1)[0]
        for form in (path, unquote(path)):
            if '\\' in form or posixpath.normpath('/'.join(['d'] * depth + [form])).startswith('..'):
                return match[0]  # leaves the vault or is not a plain path: as written
        pointy = match[2][:1] == '<'
        return match[1] + '<' * pointy + '../' + match[2][pointy:] + match[3]
    return _RELINK.sub(target, line)


def _relink_safe(source):
    """Line texts that sit, at every occurrence in `source`, on a plain paragraph line."""
    lines = LINE.findall(source)
    if re.search(r'\r(?!\n)', source):
        return set()  # A bare CR is a line ending this scan does not see.
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    front, opaque = _frontmatter_end(lines), set()
    for span in (span for kind in _RELINK_OPAQUE for span in kind.finditer(source)):
        opaque.update(range(bisect.bisect_right(starts, span.start()) - 1,
                            bisect.bisect_right(starts, max(span.end() - 1, span.start()))))
    unsafe, fence, html, run = set(range(front)) | opaque, None, False, []
    for index in range(len(lines) + 1):
        bare = lines[index].rstrip('\r\n') if index < len(lines) else ''
        if not bare.strip(' \t'):
            html = False
            text = ''.join(lines[i] for i in run)
            if run and _RELINK_RISKY.search(_ANY_LINK.sub('x', text) if '](' in text else text):
                unsafe.update(run)
            run = []
            continue
        run.append(index)
        if index < front:
            continue
        fenced = _RELINK_FENCE.match(bare)
        if fenced and (fenced[1] or html or index in opaque):
            return set()  # A fence in a container, an indent or HTML: no sure code boundary.
        if fence:
            unsafe.add(index)
            fence = None if _close_fence(bare, fence) else fence
        elif fenced and (fence := _open_fence(bare)):
            unsafe.add(index)
        else:
            html = html or bool(_RELINK_HTML.match(bare))
            if not _RELINK_PLAIN.match(bare):
                unsafe.add(index)
    found = {}
    for index, line in enumerate(lines):
        key = line.rstrip('\r\n')
        found[key] = found.get(key, True) and index not in unsafe
    return {key for key, safe in found.items() if safe}


def relink_for_archive(text, source, folder):
    """`text` (lines moved out of `source` in vault folder `folder`) with plain '../' links for Arşiv/."""
    safe = _relink_safe(source) if '](' in text else ()
    depth = len(PurePosixPath(folder).parts)
    return ''.join(_relink_line(line, depth) if '](' in line and line.rstrip('\r\n') in safe else line
                   for line in LINE.findall(text))


# From AvenoxBeyin 3.34.0 (#1875, #1890), MIT License, Copyright (c) 2026 Avenox.
def _topic_fields(lines, start):
    """Lines of a topic's only `**Sonraki adım:**` or `**Durum:**`, written as a paragraph of its own.

    That field says where the topic stands now, so it is not part of the dated update above it: with
    the newest update on top, it stood below the oldest one and went into the archive with it. Several
    fields of one kind belong to their updates; then none is singled out.
    """
    found, topic, fence, boundary = {}, None, None, True
    for index in range(start, len(lines)):
        bare = lines[index].rstrip('\r\n')
        if fence:
            fence = None if _close_fence(bare, fence) else fence
            continue
        fence = _open_fence(bare)
        if fence:
            boundary = False
            continue
        heading = HEADING.match(bare)
        if heading and len(heading[1]) <= CONTAINER['Threads.md']:
            topic = index
        elif field := THREAD_FIELD.match(re.sub(r'^[ \t]*(?:[-*+][ \t]+)?', '', bare)):
            kind = 'status' if field[1].lower() in ('status', 'durum') else 'next'
            own = boundary and THREAD_FIELD.match(bare) is not None
            found.setdefault((topic, kind), []).append(index if own else None)
        boundary = not bare.strip() or bool(heading)
    return {rows[0] for rows in found.values() if len(rows) == 1 and rows[0] is not None}


def blocks(lines, name):
    """Split lines into contiguous static, entry and history blocks; together they cover every line."""
    top, history = CONTAINER[name], HISTORY[name]
    found = []
    container = None
    fence = None
    in_history = False
    boundary = True

    def begin(kind, index, key=None, level=None):
        if found:
            found[-1]['end'] = index
        found.append({'kind': kind, 'start': index, 'end': None, 'container': container, 'key': key, 'level': level})

    start = _frontmatter_end(lines)
    fields = _topic_fields(lines, start) if name == 'Threads.md' else ()
    if start:
        begin('static', 0)
    begin('static', start)
    for index in range(start, len(lines)):
        bare = lines[index].rstrip('\r\n')
        if fence:
            if re.match(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}[ \t]*$', bare):
                fence = None
            continue
        opened = FENCE.match(bare)
        # CommonMark: a backtick fence's info string cannot contain a backtick, so a line such as
        # ```code``` is inline code, not an opening fence that would swallow the cards below (#228).
        if opened and opened[1][0] == '`' and '`' in bare[opened.end():]:
            opened = None
        if opened:
            fence = opened[1]
            boundary = False
            continue
        # A dated heading opens a card (#118): up to the next heading of its own or a higher
        # level, every line is that one entry, dated lines and sub-headings included, so a
        # card moves or stays whole and an older date quoted inside it never splits it.
        card = found[-1]['level'] if found[-1]['kind'] == 'entry' else None
        heading = HEADING.match(bare)
        if heading:
            level = len(heading[1])
            if in_history and level > 2:
                continue
            in_history = False
            if level == 2 and history.match(bare):
                in_history = True
                begin('history', index)
            elif level <= top:
                container = index
                begin('static', index)
            elif card and level > card:
                pass  # A deeper heading, dated or not, stays inside the card.
            elif stamp(bare, heading=True):
                begin('entry', index, stamp(bare, heading=True), level)
            elif found[-1]['kind'] in ('history', 'entry'):
                # An undated heading closes a dated paragraph and a dated heading of the same
                # or a higher level: it is the file's own structure, not part of the old entry.
                begin('static', index)
            boundary = True
            continue
        if in_history:
            continue
        if index in fields and not card and found[-1]['kind'] == 'entry':
            # The blank line above it stays too, or the next run would read the field as part of the
            # update left above.
            begin('static', index - 1 if index > found[-1]['start'] + 1 else index)
            boundary = False
            continue
        key = stamp(bare) if bare.strip() and not card else None
        if key and (boundary or ITEM.match(bare) or LEADING.match(unicodedata.normalize('NFC', bare))):
            begin('entry', index, key)
        boundary = not bare.strip()
    found[-1]['end'] = len(lines)
    return [block for block in found if block['end'] > block['start']]


def plan(text, name, limit, pointer):
    """Decide what moves. Returns None when nothing can move (the file needs a rewrite)."""
    lines = LINE.findall(text)
    parsed = blocks(lines, name)
    newline = '\r\n' if '\r\n' in text else '\n'
    pointer_line = pointer + newline
    # Newest entry per container stays. Equal timestamps follow the container's own
    # direction: newest-first files keep the top one, append-ordered files the bottom one.
    groups = {}
    for position, block in enumerate(parsed):
        owner = block['container']
        if block['kind'] == 'entry' and (name != 'Threads.md' or (owner is not None and not ACTIVE.match(lines[owner]))):
            groups.setdefault(owner, []).append(position)
    order, protected = {}, set()
    for positions in groups.values():
        keys = [parsed[p]['key'] for p in positions]
        rising = any(a < b for a, b in zip(keys, keys[1:]))
        falling = any(a > b for a, b in zip(keys, keys[1:]))
        # Same-day entries carry no order of their own, and neither does a mixed order such as one
        # backdated card (#220), so the file's direction decides: Last-Session cards are
        # newest-first, thread updates are appended at the bottom (#163).
        newest_first = falling if rising != falling else name == 'Last-Session.md'
        for rank, p in enumerate(positions):
            order[p] = (parsed[p]['key'], -rank if newest_first else rank, p)
        protected.add(max(positions, key=order.get))
    histories = [p for p, block in enumerate(parsed) if block['kind'] == 'history']
    kept_pointers = {i for p in histories for i in range(parsed[p]['start'] + 1, parsed[p]['end'])
                     if POINTER_LINE.match(lines[i])}
    has_pointer = any(lines[i].rstrip('\r\n').rstrip() == pointer for i in kept_pointers)
    # History sections are history by definition; their body moves first, blank lines
    # included. Earlier pointer lines and one closing blank line stay, so the section
    # keeps its heading and its separation from whatever follows it.
    history_moved = set()
    for p in histories:
        body = [i for i in range(parsed[p]['start'] + 1, parsed[p]['end']) if i not in kept_pointers]
        if any(lines[i].strip() for i in body):
            if not lines[body[-1]].strip():
                body.pop()
            history_moved.update(body)
    moved_lines, moved_blocks = set(history_moved), set()

    def projected():
        moved = sum(len(lines[i]) for i in moved_lines)
        if histories:
            extra = 0 if has_pointer else len(pointer_line) + (0 if lines[parsed[histories[0]]['start']].endswith('\n') else len(newline))
        else:
            extra = (0 if not text or text.endswith('\n') else len(newline)) + len(newline + ADDED_HISTORY[name] + newline + newline + pointer_line)
        return len(text) - moved + extra

    for p in sorted((p for p in order if p not in protected), key=order.get):
        if projected() <= limit:
            break
        moved_blocks.add(p)
        moved_lines.update(range(parsed[p]['start'], parsed[p]['end']))
    if not moved_lines:
        return None
    live, archive, label = [], [], None
    for p, block in enumerate(parsed):
        span = range(block['start'], block['end'])
        if block['kind'] == 'history':
            heading = lines[block['start']] if lines[block['start']].endswith('\n') else lines[block['start']] + newline
            live.append(heading)
            if p == histories[0] and not has_pointer:
                live.append(pointer_line)
            live.extend(lines[i] for i in span if i != block['start'] and i not in moved_lines)
            body = [lines[i] for i in span if i in moved_lines]
            if body:
                archive.append(heading)
                archive.extend(body)
                label = None
        elif p in moved_blocks:
            owner = block['container']
            if owner is not None and owner != label and len(HEADING.match(lines[owner])[1]) >= 2:
                archive.append(lines[owner] if lines[owner].endswith('\n') else lines[owner] + newline)
                label = owner
            archive.extend(lines[i] for i in span)
        else:
            live.extend(lines[i] for i in span)
    live = ''.join(live)
    if not histories:
        live = (live if not live or live.endswith('\n') else live + newline) + newline + ADDED_HISTORY[name] + newline + newline + pointer_line
    if archive and not archive[-1].endswith('\n'):
        archive[-1] += newline
    return {'live': live, 'archive': ''.join(archive), 'newline': newline,
            'moved_lines': sorted(moved_lines), 'moved_chars': sum(len(lines[i]) for i in moved_lines),
            'moved_entries': len(moved_blocks), 'moved_history': bool(history_moved)}


def _wraps(above, line):
    """Whether `line` continues the decision or list item that the line `above` it holds.

    An indented line does. A line at the margin does only after a comma: otherwise it may be the
    card's next sentence, which is no part of the decision."""
    body = line.strip()
    return bool(above.strip() and body and not (
        HEADING.match(body) or ITEM.match(body) or CARD_FIELD.match(body) or RULE.match(line) or _open_fence(body)
        or body.startswith(('|', '>', '<!--'))) and (line[0] in ' \t' or above.rstrip().endswith(',')))


# From AvenoxBeyin 3.34.0 and 3.35.0 (#1890, #1975), MIT License, Copyright (c) 2026 Avenox.
def _decision_block(lines, index, moved):
    """A decision with the moved lines that belong to it: one cut at its first line says less than the
    person decided ("Teklifi gönder," without "ama onay gelmeden gönderme").

    Text on the label's own line is joined with the lines it wraps onto. Under a bare `**Karar:**`
    the list below, or indented lines, are the decision and are kept verbatim."""
    first = lines[index].rstrip('\r\n')
    following = range(index + 1, len(lines))
    if first[DECISION.match(first).end():].strip():
        for at in following:
            line = lines[at].rstrip('\r\n')
            if at not in moved or not _wraps(first, line):
                break
            first = first.rstrip() + ' ' + line.strip()
        return first
    column = len(first) - len(first.lstrip(' \t'))
    listed = ITEM.match(first.lstrip(' \t'))
    block, blank = [first], []
    for at in following:
        line = lines[at].rstrip('\r\n')
        body = line.strip()
        if at not in moved:
            break
        if not body:
            blank.append(line)
            continue
        if HEADING.match(body) or RULE.match(line) or _open_fence(body) or body.startswith('<!--') or DECISION.match(line):
            break
        bullet = ITEM.match(body)
        # In a thread an item that opens with a date is its next update.
        update = LEADING.match(unicodedata.normalize('NFC', body))
        wrapped = not update and not blank and block[-1].rstrip().endswith(',') and _wraps(block[-1], line)
        if not wrapped and len(line) - len(line.lstrip(' \t')) <= column and (
                listed or not bullet or CARD_FIELD.match(body[bullet.end():].lstrip()) or update):
            break
        block += blank + [line]
        blank = []
    return '\n'.join(block)


def decisions(text, moved_lines):
    """(card heading, decision) pairs among the moved lines, in file order, each decision whole.

    A dated card keeps its heading through deeper subsections; otherwise use the nearest
    level-2+ heading. Fenced code is skipped like
    everywhere else in the companion files.
    """
    found, heading, fence, card_level = [], None, None, None
    moved, lines = set(moved_lines), LINE.findall(text)
    for index, line in enumerate(lines):
        bare = line.rstrip('\r\n')
        if fence:  # same fence rule as blocks()
            if re.match(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}[ \t]*$', bare):
                fence = None
            continue
        opened = FENCE.match(bare)
        if opened and not (opened[1][0] == '`' and '`' in bare[opened.end():]):
            fence = opened[1]
            continue
        level = HEADING.match(line)
        if level and len(level[1]) >= 2:
            depth = len(level[1])
            if not card_level or depth <= card_level:
                heading = line.strip()
                card_level = depth if stamp(heading, heading=True) else None
        elif index in moved and DECISION.match(line):
            found.append((heading, _decision_block(lines, index, moved)))
    return found


def _decision_source_allowed(text):
    """A copied line must never broaden the source's local visibility or trust policy."""
    from beyin_v3_sync import parse
    from beyin_v3 import _rejected_inference
    try:
        metadata, _ = parse(text)
    except (ValueError, TypeError):
        return False
    return (metadata.get('visibility', 'internal') in ('internal', 'public')
            and metadata.get('trust') != 'untrusted' and metadata.get('trusted') is not False
            and metadata.get('status') != 'untrusted' and metadata.get('kind') != 'untrusted'
            and not _rejected_inference(metadata))


def _decision_ledger_check(target, vault):
    path = target / DECISIONS
    _inside(path, vault)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('decision ledger must be a real UTF-8 file inside the vault')
    if path.exists():
        from beyin_v3_sync import parse
        metadata, _ = parse(path.read_bytes().decode('utf-8'))
        if metadata.get('visibility') != 'private' and metadata.get('remote_allowed') is not False:
            raise ValueError('existing decision ledger must have remote_allowed: false or visibility: private')


def _record_decisions(target, vault, found, archive_relative, newline, source_relative=None):
    """Append each source/card/line once, without losing identical decisions in other cards."""
    path = target / DECISIONS
    _inside(path, vault)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('decision ledger must be a real UTF-8 file inside the vault')
    existing = path.read_bytes().decode('utf-8') if path.exists() else None
    known = set(DECISION_KEY.findall(existing or ''))
    fresh = []
    source_relative = source_relative or archive_relative
    for heading, line in found:
        key = hashlib.sha256(json.dumps([source_relative, heading, line], ensure_ascii=False).encode('utf-8')).hexdigest()
        if key not in known:
            known.add(key)
            fresh.append((heading, line, key))
    if not fresh:
        return 0
    if existing is None:
        existing = newline.join([
            '---', '{"kind": "note", "visibility": "internal", "remote_allowed": false, "title": "Kararlar"}', '---', '# Kararlar', '',
            '`beyin.py companion-compact` arşive taşıdığı kartlardaki karar satırlarını buraya, kartın başlığı '
            've arşiv yoluyla kelimesi kelimesine ekler. Dosya yalnız eklenerek büyür; elle düzenleyebilirsin.', ''])
    elif not existing.endswith('\n'):
        existing += newline
    added, groups = [], []
    for heading, line, key in fresh:
        if not groups or groups[-1][0] != heading:
            groups.append((heading, []))
        groups[-1][1].append((line, key))
    for heading, group in groups:
        added.append(newline + ''.join('<!-- beyin-decision: ' + key + ' -->' + newline for _, key in group))
        added.append((heading if heading else '## (başlıksız)') + newline + 'Arşiv: `' + archive_relative + '`' + newline)
        added.extend(line.replace('\n', newline) + newline for line, _ in group)
    _write(path, existing + ''.join(added))
    return len(fresh)


def _write(path, text):
    from beyin_v3_sync import atomic
    atomic(path, text)


def _inside(path, vault):
    cursor = path
    while cursor != vault and cursor != cursor.parent:
        if cursor.is_symlink():
            raise ValueError('symlink in companion archive path')
        cursor = cursor.parent
    if not path.resolve().is_relative_to(vault):
        raise ValueError('companion archive escapes vault')


@contextmanager
def _compact_lock(target, timeout=10.0, step=0.1):
    """Serialize writers that share one canonical companion directory.

    The empty file is intentionally persistent: unlinking a held advisory-lock file can
    let a later process lock a new inode while the first process still owns the old one.
    """
    lock_path = Path(target).resolve() / LOCK_NAME
    try:
        if lock_path.is_symlink():
            raise OSError('compaction lock must not be a symlink')
        handle = lock_path.open('a+b')
    except OSError as exc:
        raise _LockError(f'cannot open compaction lock {lock_path}: {exc}') from exc

    deadline = time.monotonic() + timeout
    acquired = False
    try:
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                    break
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise _LockError(f'cannot use compaction lock {lock_path}: {exc}') from exc
                if time.monotonic() >= deadline:
                    break
                time.sleep(step)
        if not acquired:
            raise TimeoutError('vault compaction lock busy; wait for completion')
        yield
    finally:
        if acquired:
            try:
                if os.name == 'nt':
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            handle.close()
        except OSError:
            pass


def compact(vault, state, dry_run=False, now=None):
    vault = Path(vault).resolve()
    target = directory(vault)
    if target is None:
        return {'status': 'needs_attention', 'reason': 'Multiple companion directories; nothing moved.', 'files': {}}
    configured, valid = read_limits(state)
    if not valid:
        # The user chose limits that can no longer be read; moving text by the defaults
        # could archive far more than they wanted.
        return {'status': 'needs_attention', 'files': {}, 'limits_file': 'invalid',
                'reason': 'companion-limits.json in the runtime state is invalid; nothing moved. Fix or remove it first.'}
    if dry_run:
        return _compact_files(vault, target, configured, dry_run=True, now=now)
    # An uninitialized vault has nothing to compact and should not gain a companion
    # directory merely because the lock lives beside the files it protects.
    if not target.is_dir():
        return {'status': 'within_limit', 'directory': target.relative_to(vault).as_posix(), 'files': {},
                'dry_run': False, 'limits_file': 'ok', 'deleted_chars': 0, 'model_calls': False}
    try:
        with _compact_lock(target):
            return _compact_files(vault, target, configured, dry_run=False, now=now)
    except TimeoutError as exc:
        return {'status': 'conflict', 'reason': str(exc), 'files': {}}
    except _LockError as exc:
        return {'status': 'needs_attention', 'reason': str(exc), 'files': {}}


_ARCHIVE_RECORD = re.compile(r'## [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} UTC, ')


def _open_merge(text, archive=False):
    """Whether an unresolved git merge stands in the text. In an archive it holds a moved record; a merge
    example quoted in moved text does not count.
    From AvenoxBeyin 3.36.0 (#2137), MIT License, Copyright (c) 2026 Avenox."""
    inside, middle, record = False, False, not archive
    for line in text.splitlines():
        if line.startswith('<<<<<<<'):
            inside, middle, record = True, False, not archive
        elif inside and line.rstrip() == '=======':
            middle = True
        elif inside and _ARCHIVE_RECORD.match(line):
            record = True
        elif inside and line.startswith('>>>>>>>'):
            if middle and record:
                return True
            inside = False
    return False


def _compact_files(vault, target, configured, dry_run=False, now=None):
    now = now or datetime.now(timezone.utc)
    month = now.astimezone().strftime('%Y-%m')  # the person's month, as the cards are dated
    relative = target.relative_to(vault).as_posix()
    files = {}
    for name in LIMITS:
        path = target / name
        limit = configured[name]
        if path.is_symlink() or not path.is_file():
            continue
        _inside(path, vault)
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            files[name] = {'status': 'needs_attention', 'reason': 'not UTF-8; nothing moved', 'limit': limit}
            continue
        report = {'chars': len(text), 'limit': limit}
        if not limit or len(text) <= limit:
            files[name] = dict(report, status='within_limit' if limit else 'limit_off')
            continue
        if _open_merge(text):
            files[name] = dict(report, status='needs_attention',
                               reason='unresolved git conflict markers; nothing moved, resolve the merge first')
            continue
        archive_name = f'{Path(name).stem}-{month}.md'
        archive_relative = f'{relative}/{ARCHIVE_DIRECTORY}/{archive_name}'
        # Last-Session.md is cut back to 70% of its limit once it crosses it: cut to the limit itself,
        # every new card put it over again. Cards stay whole, so the result can lie above that.
        # From AvenoxBeyin 3.29.0 (#1609), MIT License, Copyright (c) 2026 Avenox.
        goal = limit * 7 // 10 if name == 'Last-Session.md' else limit
        result = plan(text, name, goal, POINTER.format(archive_relative))
        report.update(archive=archive_relative)
        if result is None:
            backup = text
        else:
            report.update(chars_after=len(result['live']), moved_chars=result['moved_chars'],
                          moved_entries=result['moved_entries'], moved_history=result['moved_history'],
                          within_limit_after=len(result['live']) <= limit)
            backup = None if report['within_limit_after'] else result['live']
        # #168: a file that stays over the limit is rewritten by the agent next, which may
        # summarize. Its full remaining text goes to the archive first, verbatim, so the
        # rewrite can never be the only copy of anything.
        found = decisions(text, result['moved_lines']) if result is not None and _decision_source_allowed(text) else []
        if found:
            try:
                _decision_ledger_check(target, vault)
            except (ValueError, UnicodeError, OSError) as exc:
                files[name] = dict(report, status='needs_attention', reason=str(exc) + '; nothing moved')
                continue
        if dry_run:
            if found:
                report.update(decisions_planned=len(found))
            if backup is not None:
                report.update(backup='planned')
            if result is None:
                files[name] = dict(report, status='needs_rewrite',
                                   reason='No Previous/Closed section and no older dated entry to move; a real run backs '
                                          'up the full file to the archive first. Then rewrite the file within the limit.')
            else:
                files[name] = dict(report, status='planned')
            continue
        archive = target / ARCHIVE_DIRECTORY / archive_name
        _inside(archive, vault)
        previous = archive.read_bytes() if archive.exists() else None
        try:
            existing = previous.decode('utf-8') if previous is not None else None
        except UnicodeDecodeError:
            files[name] = dict(report, status='needs_attention', reason='existing archive is not UTF-8; nothing moved')
            continue
        if existing and _open_merge(existing, archive=True):
            files[name] = dict(report, status='needs_attention',
                               reason='unresolved git conflict markers in the archive; nothing moved, resolve the merge first')
            continue
        newline = result['newline'] if result else '\r\n' if '\r\n' in text else '\n'
        heading = '## ' + now.strftime('%Y-%m-%d %H:%M UTC') + ', ' + name + ', '
        added = []
        if result is not None:
            # Only the moved copy is adjusted for the deeper folder; the full-text backup below
            # stays byte for byte what the live file held.
            added.append(newline + heading + str(result['moved_chars']) + ' karakter taşındı' + newline + newline +
                         relink_for_archive(result['archive'], text, relative))
        if backup is not None:
            marker = BACKUP.format(len(backup))
            if existing is not None and marker in existing and backup in existing:
                report.update(backup='exists')  # an unchanged file is not copied again
            else:
                added.append(newline + heading + marker + newline + newline + backup +
                             ('' if backup.endswith('\n') else newline))
                report.update(backup='written')
        if added:
            if existing is None:
                existing = newline.join([
                    '---', '{"kind": "note", "visibility": "private", "title": "' + name + ' arşivi ' + month + '"}', '---',
                    '# ' + name + ' arşivi: ' + month, '',
                    '`beyin.py companion-compact` bu dosyaya yalnız ekleme yapar. Taşınan metin kelimesi kelimesine '
                    'korunur (yalnız `../` ile başlayan bağlantılara arşiv klasörü için bir `../` eklenir), '
                    'hiçbir şey silinmez. `visibility: private` olduğu için otomatik bağlama girmez; '
                    'gerektiğinde bu dosyayı doğrudan aç.', ''])
            elif not existing.endswith('\n'):
                existing += newline
            archive_written = existing + ''.join(added)
            current_live = path.read_bytes() if path.exists() else None
            current_archive = archive.read_bytes() if archive.exists() else None
            if current_live != raw or current_archive != previous:
                report.pop('backup', None)
                files[name] = dict(report, status='conflict',
                                   reason='file changed during compaction; nothing moved, retry')
                continue
            _write(archive, archive_written)
            # Best-effort conflict detection for writers that do not take our lock.
            # Separate reads and writes are not an atomic compare-and-swap.
            if path.read_bytes() != raw:
                # #193: Roll back only if the archive still holds this invocation's exact write.
                # A concurrent caller that already committed its own archive is never reverted.
                if archive.exists() and archive.read_bytes() == archive_written.encode('utf-8'):
                    if previous is None:
                        archive.unlink()
                    else:
                        _write(archive, previous.decode('utf-8'))
                report.pop('backup', None)
                files[name] = dict(report, status='conflict', reason='file changed during compaction; nothing moved, retry')
                continue
        if result is None:
            files[name] = dict(report, status='needs_rewrite',
                               reason='No Previous/Closed section and no older dated entry to move; full file backed up to '
                                      'the archive. Rewrite the file within the limit.')
            continue
        if found:
            # Store the searchable copy before removing its original live card.
            report.update(decisions_added=_record_decisions(target, vault, found, archive_relative, result['newline'],
                                                           source_relative=f'{relative}/{name}'))
        _write(path, result['live'])
        files[name] = dict(report, status='compacted')
    statuses = {entry['status'] for entry in files.values()}
    still_over = any(entry.get('within_limit_after') is False for entry in files.values())
    status = ('conflict' if 'conflict' in statuses else
              'needs_attention' if 'needs_attention' in statuses else
              'dry_run' if dry_run else
              'needs_rewrite' if 'needs_rewrite' in statuses or still_over else
              'compacted' if 'compacted' in statuses else 'within_limit')
    return {'status': status, 'directory': relative, 'files': files, 'dry_run': bool(dry_run),
            'limits_file': 'ok', 'deleted_chars': 0, 'model_calls': False}
