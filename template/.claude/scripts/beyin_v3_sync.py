"""Explicit, in-process Markdown synchronization. No services or model calls."""
from __future__ import annotations

from contextlib import ExitStack
import hashlib
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import sys
import time
import unicodedata

# Keep adjacent installed modules importable when this file is loaded by path.
_MODULE_DIR = str(Path(__file__).resolve().parent)
if _MODULE_DIR not in sys.path:
    sys.path.insert(0, _MODULE_DIR)

from beyin_v3 import (GENERATION_KEY, HARNESSES, MAX_RECEIPT_LINKS, REJECTED_AT, RETIRED_STATUSES, MemoryStore, ReceiptConflict, _receipt_lf,
                      RevisionConflict, _json, _path_redirected, _plain_link, _rejected_inference, _stat_signature, _status_word, derived_stamp, records_generation,
                      signature_epoch,
                      rejected_dependents, resolve_supersedes, supersedes_inputs)
from beyin_v3_index import applied_keys, dir_key, exclusions as index_exclusions, prune as prune_excluded
from beyin_v3_hygiene import sensitive_excluded, sensitive_source
from beyin_v3_projections import (is_receipt_view_source, is_receipt_view_conflict, is_missing_receipt_source,
                                  project_receipts,
                                  quarantine_receipt_view_history, archived_receipt_view_aliases,
                                  _receipt_view_contents, _stored_names,
                                  RECEIPT_VIEW_SOURCES_ROW, UNREADABLE_SOURCES_ROW)
from beyin_v3_preferences import read as read_preferences
from beyin_v3_secrets import redact as redact_secrets, record as record_redactions
from beyin_v3_notes import (NoteConflict, locked as note_locked,
                            validate_source_name, require_utf8_text, require_utf8_values,
                            read as note_read_source, apply as note_apply_edits)


def _hash(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def _read_only(path):
    """True only for a file that carries the Windows read-only attribute.

    Read from the file's own attributes: os.access also answers False for a target it cannot
    query at all, such as one pending deletion, and that one is worth a retry.
    """
    try:
        return bool(os.stat(path).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
    except (OSError, AttributeError):
        return False


# Seconds between the attempts at a file another program holds; under one second in all.
WAITS = (0.015, 0.03, 0.06, 0.12, 0.24, 0.48)


def _can_be_held():
    return os.name == 'nt'


def _safe_replace(source, destination, recheck=None):
    """os.replace with the retries of _retry_sharing."""
    _retry_sharing(os.replace, source, destination, recheck)


def _retry_sharing(operation, source, destination, recheck=None):
    """A rename, retried for up to a second only for a Windows sharing violation.

    An antivirus scan, OneDrive, the search indexer or an editor can hold the target open for a
    moment there (WinError 5/32/33). A POSIX PermissionError is a real EACCES/EPERM and is raised at
    once, as is any other error and WinError 5 for a read-only target, which no wait will lift (#230).
    A caller that looked at the file before it asked passes `recheck`, which looks again after each
    wait and raises when somebody saved meanwhile.
    The longer wait and recheck after AvenoxBeyin 3.37.0, MIT License, Copyright (c) 2026 Avenox.
    """
    for wait in (*WAITS, None) if _can_be_held() else (None,):
        try:
            operation(source, destination)
            return
        except PermissionError as exc:
            if wait is None or getattr(exc, 'winerror', None) not in (5, 32, 33) or _read_only(destination):
                raise
        time.sleep(wait)
        if recheck is not None:
            recheck()


def as_on_disk(root, source, names=os.listdir, same=os.path.samefile):
    """A vault path with its folders spelled as the disk has them.

    Windows and macOS take `notes/` and a vault's own `Notes/` for one folder. A new note asked for under
    `notes/` went into `Notes/`, sync read it from there under that name, and the write failed with its file
    in place: the note "was not there" (the desktop app's Windows run, 23 December). macOS also reads one
    name written in two Unicode forms as one. Where a folder is there as asked, or is not there at all, the
    path is left as it is; on a disk that tells `notes` from `Notes` they stay two folders.
    """
    *folders, name = source.split('/')
    at, spelled = Path(root), []
    for folder in folders:
        try:
            there = names(at)
            if folder not in there:
                alike = unicodedata.normalize('NFC', folder).casefold()
                folder = next((one for one in there if unicodedata.normalize('NFC', one).casefold() == alike
                               and same(at / one, at / folder)), folder)
        except OSError:
            pass  # not there yet: made as asked
        spelled.append(folder)
        at = at / folder
    return '/'.join([*spelled, name])


def publish_new(staged, path):
    """Give a complete file in the same folder its final name, or raise FileExistsError.

    Obsidian, Yakala and sync clients do not take the note writer's lock. A name one of them used
    after the last check is never replaced, and a reader sees nothing or the whole file.
    From AvenoxBeyin 3.30.0, MIT License, Copyright (c) 2026 Avenox.
    """
    if os.name == 'nt':
        _retry_sharing(os.rename, staged, path)  # Windows refuses every existing destination.
        return
    try:
        os.link(staged, path)
    except (OSError, AttributeError):
        # A taken name, or a volume or a Python without hard links: reserve the name, which fails
        # when it is taken, then replace only that reservation.
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        try:
            os.replace(staged, path)
        except BaseException:
            os.unlink(path)
            raise
    else:
        try:
            os.unlink(staged)
        except OSError:
            pass  # published; the caller's cleanup tries this name again


def atomic(path, text, *, new=False, recheck=None):
    """Write text through a temporary file. With new, a file that appeared under the name since the
    caller's check is kept and the write raises FileExistsError. recheck: see _retry_sharing."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.beyin-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        publish_new(name, path) if new else _safe_replace(name, path, recheck)
        try:
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            # Windows does not expose directory fsync through this API.
            pass
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _finite_float(text):
    value = float(text)
    return value if math.isfinite(value) else text


# NaN, Infinity and 1e999 stay the text the note holds, at any depth: YAML reads the words as text,
# and JSON output could not hold them as numbers. One decoder for every value; json.loads would
# build a new one per call.
# From AvenoxBeyin 3.30.0 (#1687), MIT License, Copyright (c) 2026 Avenox.
_FINITE_NUMBERS = {'parse_constant': str, 'parse_float': _finite_float}
_JSON_VALUE = json.JSONDecoder(**_FINITE_NUMBERS)


def _yaml_scalar(value):
    """Decode a bounded YAML string; plain list items are never coerced."""
    value = value.strip()
    if value.startswith('"'):
        result = json.loads(value)
        if isinstance(result, str):
            return result
    elif re.fullmatch(r"'(?:[^']|'')*'", value):
        return value[1:-1].replace("''", "'")
    elif (value and value[0] not in '|>&*!#[]{}"\'`@%'
          and not re.match(r'[-?:](?:\s|$)', value)
          and not re.search(r':(?:\s|$)|\s#', value)):
        return value
    raise ValueError('unsupported YAML metadata; use JSON frontmatter')


def _quoted_scalar(value):
    """A quoted scalar ends at its closing quote; only a comment may follow it."""
    match = re.match(r'"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'', value)
    if not match or not re.fullmatch(r'\s+#.*', value[match.end():]):
        raise ValueError('unsupported YAML metadata; use JSON frontmatter')
    return _yaml_scalar(match[0])


def _plain_scalar(value):
    """A plain scalar ends at an unquoted `#` that follows whitespace or opens the value."""
    scalar = re.split(r'(?:^|\s)#', value, maxsplit=1)[0].rstrip()
    if not scalar:
        raise ValueError('unsupported YAML metadata; use JSON frontmatter')
    if scalar != value.rstrip():
        # A trailing comment must not change the type: `priority: 2 # high` stays a number.
        try:
            return _JSON_VALUE.decode(scalar)
        except json.JSONDecodeError:
            pass
    return scalar


def _yaml_sequence(value, bare=False):
    """An inline `[a, "b", 'c']` list; with `bare` also `[[[Not]], #ev]`, which YAML itself refuses."""
    if not value.endswith(']'):
        raise ValueError('unsupported YAML metadata; use JSON frontmatter')
    remaining, items = value[1:-1].strip(), []
    while remaining:
        match = re.match(r'''"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|\[\[[^\[\]]+\]\]|[^,]+''', remaining)
        if not match:
            raise ValueError('unsupported YAML metadata; use JSON frontmatter')
        item = match[0].strip()
        if bare and re.fullmatch(_LINK + r'|#[^\s#,\[\]{}"\']+', item):
            item = json.dumps(item)
        elif item[0] not in '"\'' and any(char in item for char in '[]{}'):
            raise ValueError('unsupported YAML metadata; use JSON frontmatter')
        items.append(_yaml_scalar(item))
        remaining = remaining[match.end():].strip()
        if remaining:
            if not remaining.startswith(',') or not remaining[1:].strip():
                raise ValueError('unsupported YAML metadata; use JSON frontmatter')
            remaining = remaining[1:].strip()
    return items


def _parse_yaml_value(value):
    if not value.strip():
        return None
    if value[0] in '|>&*!':
        raise ValueError('unsupported YAML metadata; use JSON frontmatter')
    try:
        return _JSON_VALUE.decode(value)
    except json.JSONDecodeError:
        # A comment may end in a quote too: `trust: 'untrusted' # sahibin 'x'`.
        if re.fullmatch(r"'(?:.*')?\s*", value) and not re.match(r"'(?:[^']|'')*'\s", value.rstrip()):
            return value.rstrip()[1:-1].replace("''", "'")
        elif value.startswith('['):
            return _yaml_sequence(value.rstrip())
        elif re.fullmatch(r'\{\{[^{}\n]*\}\}', value.rstrip()):
            # A Templater placeholder is literal text until Obsidian expands it.
            return value.rstrip()
        elif value[0] == '{':
            raise ValueError('unsupported YAML metadata; use JSON frontmatter')
        elif value[0] in '"\'':
            return _quoted_scalar(value)
        else:
            return _plain_scalar(value)


# Keys that narrow what context may show. Nested under another key they would be
# silently ignored (only top-level metadata reaches the gates), so such a source
# stays excluded with a warning, as before nested mappings were read (#179).
GATE_KEYS = ('visibility', 'trust', 'trusted', 'remote_allowed')
COMMA_LIST_KEYS = ('tags', 'aliases')
_NOT_APPLIED = 'nested {} is not applied; move it to top-level frontmatter'
# Where a record keeps the name of a property that looks like a wish to hide the note and hides nothing.
PRIVACY_HINT_KEY = 'privacy_hint'


def _mapping_value(sub_key, value):
    """One `key: value` line of a single-level nested mapping."""
    parsed = _parse_yaml_value(value)
    if isinstance(parsed, dict):
        raise ValueError('unsupported YAML metadata; use JSON frontmatter')
    if sub_key in GATE_KEYS or (sub_key in ('status', 'kind') and parsed == 'untrusted'):
        raise ValueError(_NOT_APPLIED.format(sub_key))
    return parsed


def _nested_remote_no(metadata):
    """Whether a key below another one keeps the note here: `meta:` then `Remote-Allowed: false`.

    Unlike a repository's `private: true`, that name can only speak of this note. The exact
    lowercase key is refused above in YAML (#179); any other spelling was ignored without a word.
    From AvenoxBeyin 3.34.0, MIT License, Copyright (c) 2026 Avenox.
    """
    waiting = [value for value in metadata.values() if isinstance(value, (dict, list))]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            if any(_remote_key(key) == 'remote_allowed' and value is not None and value is not True
                   for key, value in item.items()):
                return True
            item = item.values()
        waiting.extend(value for value in item if isinstance(value, (dict, list)))
    return False


# A top-level property name. Python's Unicode-aware word class lets localized Obsidian property
# names start with a letter while still rejecting digits/punctuation. Obsidian also allows
# spaces inside a name ("Due date", "Date created"), and other tools quote the name.
_TOP_KEY = re.compile(r'''(?:"([^"\\\n]+)"|'([^'\n]+)'|([^\W\d][\w-]*(?:[ \t]+[\w-]+)*)):[ \t]*(.*)''')


def _frontmatter(text):
    """(header lines, body) of a note that opens with `---`, or None when it does not."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].lstrip('\ufeff').strip() != '---':
        return None
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
    if end is None:
        raise ValueError('unterminated frontmatter')
    return lines[1:end], ''.join(lines[end + 1:])


# From AvenoxBeyin 3.19.0 (#963), MIT License, Copyright (c) 2026 Avenox.
from beyin_v3 import PRIVACY_TAG_KEYS, _fold, _privacy_key, _privacy_tag, _remote_key, effective_visibility, header_lines_wish, header_marks_private, nested_gate, normalize_privacy_metadata, normalize_trust_metadata, tag_line_words, unread_privacy_wish, without_embedded_data  # noqa: E402


def parse(text):
    """JSON frontmatter or deliberately bounded flat scalar/list YAML with single-level mapping.

    Who may see the note is settled here for every reader: `Visibility: Private`, `visibility:
    gizli`, a `private`/`gizli`/`özel` flag or a private tag becomes one lowercase `visibility`,
    and keys that name different visibilities read as private. Sync stays silent about it: its
    warnings reach the agent's opening and would name the private note. A visibility value outside
    public/internal/private stays the value, so record validation leaves the note out of the
    index with the "invalid visibility" warning, as before.
    """
    pairs = []
    metadata, body = _parse_frontmatter(text, pairs)
    if gate := nested_gate(metadata):
        raise ValueError(_NOT_APPLIED.format(gate))
    metadata = _typed_fields(metadata)
    if _nested_remote_no(metadata):
        metadata['remote_allowed'] = False
        pairs = [*pairs, ('remote_allowed', False)] if pairs else pairs
    metadata = normalize_trust_metadata(metadata, pairs or None)
    return normalize_privacy_metadata(metadata, pairs or None, keep_unknown=True)[0], body


# Text fields Obsidian may hold as a list property: `status: [aktif]` says `aktif`, `project: []` nothing.
_ONE_VALUE_FIELDS = ('project', 'kind', 'status', 'updated_at')


def _typed_fields(metadata):
    """The metadata with ids and plain fields as text, or the same object when they already are.

    `id: 202300005` is a number to YAML and JSON and a name to the person who numbers notes, and so is
    `project: 2026`. They are read as their digits, in `supersedes` too, so the number and its quoted
    form name one note. A one-item list in a text field is its item.
    From AvenoxBeyin 3.37.0, MIT License, Copyright (c) 2026 Avenox.
    """
    changes = {}
    for field in ('id', 'supersedes', *_ONE_VALUE_FIELDS):
        value = metadata.get(field)
        if field in _ONE_VALUE_FIELDS and isinstance(value, list) and len(value) < 2:
            value = changes[field] = value[0] if value else None
        if type(value) is int:
            changes[field] = str(value)
        elif field == 'supersedes' and isinstance(value, list) and any(type(item) is int for item in value):
            changes[field] = [str(item) if type(item) is int else item for item in value]
    return dict(metadata, **changes) if changes else metadata


def _top_level_pairs(found):
    # The outermost object closes last, so its (key, value) pairs, repeats included, stay in `found`.
    def hook(pairs):
        found[:] = pairs
        return dict(pairs)
    return hook


def _parse_frontmatter(text, pairs):
    split = _frontmatter(text)
    if split is None:
        return {}, text
    header, body = ''.join(split[0]).strip(), split[1]
    if header.startswith('{'):
        metadata = json.loads(header, object_pairs_hook=_top_level_pairs(pairs), **_FINITE_NUMBERS)
        if not isinstance(metadata, dict):
            raise ValueError('frontmatter must be an object')
        return metadata, body
    return _yaml_header(''.join(split[0]).splitlines()), body


UNSUPPORTED = 'unsupported YAML metadata; use JSON frontmatter'
_LINK = r'\[\[[^\[\]\n]+\]\]'
_LINKS = re.compile(rf'{_LINK}(?:[ \t]*,[ \t]*{_LINK})*')
_COMMENT = re.compile(r'(?:^|[ \t])#(?:[ \t]|$).*')
# `tags: 'iş', 'ev'`: a list whose brackets were forgotten.
_QUOTED_TAGS = re.compile(r'''(?:"[^"\\]*"|'[^']*')(?:[ \t]*,[ \t]*(?:"[^"\\]*"|'[^']*'))+''')
_BLOCK_START = re.compile(r'([|>])[-+]?(?:[ \t]+#.*)?')
# A property name with an emoji, brackets or a slash in it (`📅 tarih`, `Fiyat (TL)`, `km/saat`); also a
# decomposed `özet`, as text pasted from a macOS file name holds it.
_ODD_KEY = re.compile(r'()()([^\s:](?:[^:\t]*[^\s:])?):(?=[ \t]|$)[ \t]*(.*)')
# Words that speak of who may see or trust a note, folded; the loose ones count in a value only alone.
_SPEAKS_OF_PRIVACY = re.compile(r'priva|gizl|visib|gorun(?:ur|me)|mahrem|hassas|confid|secret|sensit|hidden|trust|guveni|guvensi'
                                r'|restrict|ifsa|\b(?:sir|sakli|dahili|(?:yalniz|sadece) (?:ben|bana)|kimseyle)\b|[\U0001F512\U0001F510\U0001F50F\U0001F648\U0001F92B\U0001F910]')
_MAY_SPEAK_OF_PRIVACY = re.compile(r'\b(?:ozel|kisisel|personal|erisim|izin|izni|paylas|access|shar(?:e|ing)|permission|remote)')


def _odd_key(line):
    match = _ODD_KEY.fullmatch(line)
    if match:
        name, kinds = match[3], [unicodedata.category(char) for char in match[3]]
        if ((name[0].isalpha() or kinds[0] == 'So') and any(map(str.isalpha, name))
                and all(char.isalnum() or char in ' _-()[]/\u200d' or kind in ('So', 'Sk', 'Mn', 'Me')
                        for char, kind in zip(name, kinds))):
            return match
    return None


def _bare_tags(value):
    """The tags of an unquoted `tags: #ev #iş` line, without their #, or None when it holds none.
    `# yorum`, a # with a space behind it, is a comment."""
    text = _COMMENT.sub('', value).strip()
    if text[:1] in tuple('"\'[') or not re.search(r'(?:^|[\s,])#[^\s#,]', text):
        return None
    return [word.lstrip('#') for word in re.split(r'[\s,]+', text) if word.strip('#')]


def _block_text(header_lines, index, folded):
    """(text, next index) of a `name: |` or `name: >-` block. A line break at its end says nothing in a
    property, so it goes whatever the sign says."""
    lines, indent = [], 0
    while index < len(header_lines):
        line = header_lines[index]
        own = len(line) - len(line.lstrip(' '))
        if line.strip() and (not own or own < indent):
            break
        indent = indent or (own if line.strip() else 0)
        lines.append(line[indent:].rstrip() if line.strip() else '')
        index += 1
    text = '\n'.join(lines).strip('\n')
    if folded:  # one line break is a space, a blank line is a line break
        text = re.sub(r'\n+', lambda run: run[0][1:] or ' ', text)
    return text or None, index


def _speaks_of_privacy(key, value):
    """Whether a property may be the owner's way to hide the note, without a word sync applies."""
    name = _fold(key)
    if _SPEAKS_OF_PRIVACY.search(name) or _MAY_SPEAK_OF_PRIVACY.search(name):
        # trust and remote_allowed are applied as written; only a value nobody could read is unclear.
        return value is None or not (key in GATE_KEYS or _remote_key(key))
    if key in ('title', 'aliases') or value is None:
        return False
    items = ([part for pair in value.items() for part in pair] if isinstance(value, dict)
             else value if isinstance(value, list) else str(value).splitlines())
    return any(len(item) <= 60 and _SPEAKS_OF_PRIVACY.search(item) or _MAY_SPEAK_OF_PRIVACY.fullmatch(item.strip(' #.'))
               for item in map(_fold, items))


# After AvenoxBeyin 3.32.0 (#1782) and 3.37.0, MIT License, Copyright (c) 2026 Avenox.
def _yaml_header(header_lines):
    """The metadata of a flat YAML header. A line that cannot be read is refused by its number.

    Lines Obsidian users write and YAML refuses (`up: [[Not]]`, `tags: #ev`), text blocks and names with
    an emoji or brackets have their plain meaning. A header with one of them was out of memory before:
    where another line may ask for privacy in words nothing applies, it stays out, so that no update
    opens such a note.
    """
    metadata, lines, fresh = {}, {}, False
    first = next((i for i, line in enumerate(header_lines) if line.strip()), 0)
    header_lines[first:first + 1] = [line.lstrip() for line in header_lines[first:first + 1]]
    index = at = 0  # the next line, and the one being read
    try:
        while index < len(header_lines):
            at = index
            line = header_lines[index]
            index += 1
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            match = _TOP_KEY.fullmatch(line)
            new = match is None
            match = match or _odd_key(line)
            if not match:
                raise ValueError(UNSUPPORTED)
            key = next(group for group in match.groups()[:3] if group)
            if key in metadata:
                raise ValueError(f'unsupported YAML metadata: line {at + 2} repeats the property of line '
                                 f'{lines[key] + 2}; keep the right one')
            lines[key], value = at, match[4]
            is_tags = _privacy_key(key) in PRIVACY_TAG_KEYS
            tags = _bare_tags(value) if is_tags else None
            if not value.strip():
                # Obsidian writes empty properties as `key:` and lists as indented `- item` blocks;
                # PyYAML and other tools write the `- item` lines at the key's own column.
                # Single-level nested mapping (e.g. Claude Code auto-memory `metadata:`) writes indented `key: val` lines.
                items, mapping, below = [], {}, []
                indent, mode = None, None
                while index < len(header_lines):
                    cur = header_lines[index]
                    if is_tags and mode != 'mapping' and (not cur.strip() or cur.lstrip().startswith('#')):
                        below += tag_line_words(cur)
                        index += 1
                        continue
                    if not cur.startswith((' ', '\t')) and not (
                            mode in (None, 'list') and indent in (None, '') and re.fullmatch(r'-[ ]+(.+)', cur)):
                        break
                    at = index
                    listed = re.fullmatch(r'( *)-[ ]+(.+)', cur)
                    mapped = re.fullmatch(r'( +)([^\W\d][\w-]*):[ \t]*(.*)', cur)
                    if mode is None and (listed or mapped):
                        mode, indent = ('list', listed[1]) if listed else ('mapping', mapped[1])
                    found = listed if mode == 'list' else mapped
                    if not found or found[1] != indent or mode == 'mapping' and found[2] in mapping:
                        # Mismatched, deeper or tabbed indentation is rejected.
                        raise ValueError(UNSUPPORTED)
                    item = found[2].strip()
                    if mode == 'mapping':
                        mapping[found[2]] = _mapping_value(found[2], found[3])
                    elif re.fullmatch(_LINK, item):
                        items.append(item)
                        new = True
                    elif is_tags and re.fullmatch(r'#[^\s#,\[\]{}"\']+', item):
                        items.append(item[1:])
                        new = True
                    else:
                        items.append(_yaml_scalar(item))
                    index += 1
                if _privacy_tag(below):
                    # `tags:` and `#iş #özel` below it: a comment to YAML, tags to the person who wrote them. Only a
                    # line that hides the note is read so. From AvenoxBeyin 3.40.0, MIT License, Copyright (c) 2026 Avenox.
                    items, mode = [*items, *below], 'list'
                metadata[key] = {'list': items, 'mapping': mapping, None: None}[mode]
            elif tags is not None:
                metadata[key], new = tags, new or value.startswith('#')
            elif is_tags and _QUOTED_TAGS.fullmatch(value.strip()):
                metadata[key] = [item[1:-1] for item in re.findall(r'''"[^"]*"|'[^']*\'''', value)]
                new = new or value[0] == '"'  # in single quotes it was read before, as one odd text
            elif '[[' in value and (links := _LINKS.fullmatch(_COMMENT.sub('', value).strip())):
                metadata[key] = links[0]
                new = new or not links[0][2:-2].strip().isdigit()  # JSON read [[2024]] as a number in two lists
            elif block := _BLOCK_START.fullmatch(value.strip()):
                metadata[key], index = _block_text(header_lines, index, block[1] == '>')
                new = True
            elif value[0] == '#' and not _COMMENT.sub('', value).strip():  # `kaynak: # linki yaz` is empty
                metadata[key], new = None, True
            else:
                try:
                    parsed = _parse_yaml_value(value)
                except ValueError:
                    if value[0] != '[':
                        raise
                    parsed, new = _yaml_sequence(value.rstrip(), bare=True), True
                    if is_tags:
                        parsed = [item.lstrip('#') for item in parsed]
                # Obsidian reads an unquoted `tags: a, b` or `aliases: a, b` as a list. Other keys keep
                # their text: `title: Merhaba, dunya` or `project: Acme, Inc` stay one string, and a
                # task update renders the parsed metadata back into the note.
                if key in COMMA_LIST_KEYS and isinstance(parsed, str) and value[:1] not in '"\'' and ',' in parsed:
                    items = [part.strip() for part in parsed.split(',') if part.strip()]
                    if len(items) > 1:
                        parsed = items
                metadata[key] = parsed
            fresh = fresh or new
    except ValueError as exc:
        if str(exc) == UNSUPPORTED or isinstance(exc, json.JSONDecodeError):
            raise ValueError(f'unsupported YAML metadata: line {at + 2}; quote its value, or use JSON frontmatter') from None
        raise
    if fresh and effective_visibility(metadata) != 'private' and metadata.get('visibility') not in ('public', 'internal'):
        for key, value in metadata.items():
            if _speaks_of_privacy(key, value):
                raise ValueError(f'unsupported YAML metadata: line {lines[key] + 2} may ask for privacy; write '
                                 'visibility: private or visibility: internal')
    return metadata


def render(metadata, body):
    return '---\n' + json.dumps(metadata, ensure_ascii=False, indent=2) + '\n---\n' + body


def _header_line(value):
    """(a quoted value or None, the comment behind the value or '') of a line's `value` part."""
    quoted = re.match(r'''\s*(?:"(?:[^"\\]|\\.)*"|'(?:[^']|'')*')''', value)
    if quoted is None and value.lstrip()[:1] in tuple('[{'):
        return None, ''  # a comment is refused there, so a # is text
    comment = re.search(r'\s+#.*', value[quoted.end():] if quoted else value)
    return quoted, comment[0] if comment else ''


def _with_value(line, value):
    """A `name: value` line with another value; the person's comment behind it stays."""
    name, colon, old = line.partition(':')
    text = old.rstrip('\r\n')
    return name + colon + ' ' + json.dumps(value, ensure_ascii=False) + _header_line(text)[1] + old[len(text):]


def _header_comments(lines):
    """The # comments among a YAML header's lines, in order; a # in a list or a quoted value is text."""
    found = []
    for line in (line.strip() for line in lines):
        if line.startswith('#'):
            found.append(line)
        elif not line.startswith('- ') and (comment := _header_line(line.partition(':')[2])[1]):
            found.append(comment.strip())
    return found


# After AvenoxBeyin 3.37.0, MIT License, Copyright (c) 2026 Avenox.
def rewrite_header(text, body, wanted):
    """The front matter of `text` holding the fields `wanted`; `body` is what parse() returned for it.

    In a header a person wrote as YAML only the lines of changed and new fields move, so the comments,
    quotes, order and line endings stay. It is used only when it reads exactly as the whole JSON header
    would; otherwise, and for a JSON header, that JSON is written. A change that would delete a comment
    is refused."""
    lines = text[:len(text) - len(body)].splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines) if i and line.strip() == '---'), None)
    whole = render(wanted, '')
    if not end or ''.join(lines[1:end]).lstrip().startswith('{'):
        return whole
    newline = '\r\n' if '\r\n' in lines[0] else '\n'
    current, comments = parse(text)[0], _header_comments(lines[1:end])
    for key, value in wanted.items():
        if key in current and _json(current[key]) == _json(value):
            continue
        end = next(i for i, line in enumerate(lines) if i and line.strip() == '---')
        at = next((i for i in range(1, end) if lines[i].startswith((key + ':', f'"{key}":', f"'{key}':"))), None)
        if at is None:
            lines.insert(end, key + ': ' + json.dumps(value, ensure_ascii=False) + newline)
            continue
        # A list may stand without indentation: `tags:`, then `- a`.
        stop = next(i for i in range(at + 1, end + 1) if i == end or not re.match(r'[ \t]|-(?:\s|$)', lines[i]))
        old, block = current.get(key), lines[at + 1:stop]
        if value and isinstance(value, dict) and isinstance(old, dict) and block:
            names = [line.partition(':')[0].strip() for line in block]
            indent = block[0][:len(block[0]) - len(block[0].lstrip())]
            lines[at + 1:stop] = [
                line if _json(old.get(name)) == _json(value[name]) else _with_value(line, value[name])
                for name, line in zip(names, block) if name in value
            ] + [indent + name + ': ' + json.dumps(value[name], ensure_ascii=False) + newline
                 for name in value if name not in names]
        else:
            lines[at:stop] = [_with_value(lines[at], value)]
    header = ''.join(lines)
    try:
        end = next(i for i, line in enumerate(lines) if i and line.strip() == '---')
        read, rest = parse(header + body)
        if (_json(read) == _json(parse(whole + body)[0]) and rest == body
                and sorted(_header_comments(lines[1:end])) == sorted(comments)):
            return header
    except (ValueError, RecursionError):
        pass
    if comments:
        raise ValueError('bu görevin başlığında # ile yazılmış yorum var ve bu değişiklik onu silerdi; yorumu başlığın '
                         'altındaki metne taşı, sync çalıştırıp yeniden dene')
    return whole


# A key that narrows what context may show, or takes the note out of the index, anywhere in a
# header: quoted or not, nested or inline, in any letter case. GATE_KEYS plus status (untrusted,
# retired), kind (receipt, task, untrusted), generated and project: with shared_unscoped
# project scopes a note without its project field joins every other project's scope.
_GATE_LIKE = re.compile(r'''(?<![\w-])["']?(?:visibility|trust|trusted|remote_allowed|status|kind|generated|project)["']?[ \t]*:''',
                        re.IGNORECASE)


# The keys of normalize_remote_flags that _GATE_LIKE does not hold, whatever their value: a note whose
# header could not be read stays in memory on this computer and is not sent to the remote advisor.
_REMOTE_LIKE = re.compile(r'''(?<![\w-])["']?(?:remote[ \t_-]*allowed|sens[iıİ]t[iıİ]v[iıİ]ty)["']?[ \t]*:''', re.IGNORECASE)


def body_without_metadata(text):
    """The body of a note whose header the bounded parser rejected, or None to keep it out.

    Templates, plugins and other tools write YAML that parse() does not read (block scalars,
    lists of maps, digit-leading names). Such a note is indexed by its text alone, as if it had
    no frontmatter: a path-derived id, kind note, internal. No partly read key is kept, since a
    misread supersedes or id could retire or misattribute other notes. A header that names a
    gate-like key stays out of the index as before, because ignoring it could show what it
    hides; a project field is one, since a project-scoped query shows unscoped notes when the
    scope file shares them (shared_unscoped).
    """
    try:
        split = _frontmatter(text)
    except ValueError:
        return None  # unterminated: there is no body to tell apart from the header
    # A privacy flag or tag counts too: `tags: #gizli` is such a header (#963).
    if split is None or _GATE_LIKE.search(''.join(split[0])) or header_marks_private(split[0]):
        return None
    return split[1]


EXCLUDED_FILES = {'agents.md', 'claude.md', 'gemini.md', 'skill.md', 'hooks.md', 'config.md', 'settings.md', 'instructions.md', 'codex.md', 'setup.md', 'install.md'}
EXCLUDED_DIRS = {'node_modules', 'receipts', '__pycache__'}
# User-chosen directory names (<state>/index.json) are pruned on top of these; see beyin_v3_index.
# Nothing else is skipped by name: "vendor" or "external" is also an ordinary notes folder.
COMPLETION_FIELDS = {'completion_contract', 'completion_criterion', 'evidence_refs'}
TASK_STATUSES = ('inbox', 'active', 'waiting', 'blocked', 'done', 'cancelled')
# Conflicts that keep only the sources they name out of the index. Two files with one id (a copy
# made in Explorer, Obsidian or a sync service) leave both out; the rest of the vault is indexed
# and stays writable, and the conflict stays in every report until the user removes one copy.
DUPLICATE_ID = 'duplicate source id; all copies quarantined'
ID_OWNED = 'id already owned by another record'


def is_quarantine_conflict(item):
    """True for a conflict that is already contained by leaving its own sources out of the index."""
    return isinstance(item, dict) and item.get('reason') in (DUPLICATE_ID, ID_OWNED)


def _check_task_dates(fields):
    """Write-path check for due_at/updated_at/created_at given to task-create or task-update.

    Sync does not apply it, so task files written before this check, or edited by
    hand, stay indexed. The explicit grammar (the one rejected_at uses) keeps
    acceptance the same on every Python version; a null due_at clears the date.
    """
    for field in ('due_at', 'updated_at', 'created_at'):
        if field not in fields or ((field == 'due_at' or field == 'created_at') and fields[field] is None):
            continue
        value = fields[field]
        try:
            if not isinstance(value, str) or not REJECTED_AT.fullmatch(value):
                raise ValueError(field)
            datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(field + ' must be an ISO date or timestamp') from exc


def _check_stored_receipt_refs(refs):
    """The refs of a receipt written earlier: well-formed vault paths, whether or not they still exist.

    receipt() checks that each source exists before it journals. A later rename must block neither
    the replay of an interrupted write nor a fresh scan.
    From AvenoxBeyin 3.27.0 (#1495), MIT License, Copyright (c) 2026 Avenox.
    """
    if not isinstance(refs, list) or not refs or any(
            not isinstance(ref, str) or not ref or Path(ref).is_absolute() or '..' in Path(ref).parts for ref in refs):
        raise ValueError('missing or invalid refs')


def _refused_says_private(path):
    """Whether a note that sync refused marks itself private, on any side of a git conflict: its name then stays out of
    what an agent reads (agent_warnings). A file that cannot be read now may be a private one.
    After AvenoxBeyin 3.43.2, MIT License, Copyright (c) 2026 Avenox."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return False  # a link or a pipe is refused for what it is, and not read for its name
        with open(path, 'rb') as stream:
            raw = stream.read(4 * 1024 * 1024)
    except OSError:
        return True
    codes = ('utf-16',) if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else ('utf-8', 'cp1254')
    for text in {raw.decode(code, errors='replace') for code in codes}:
        sides, side = ([], []), None  # the two notes a conflict is made of: a line outside it belongs to both
        for line in text.splitlines(keepends=True):
            if line.startswith(('<<<<<<<', '|||||||', '>>>>>>>')) or side is not None and line.rstrip() == '=======':
                side = {'<': 0, '|': 2, '=': 1}.get(line[0])
            else:
                for number, lines in enumerate(sides):
                    if side in (None, number):
                        lines.append(line)
        for lines in sides:
            side = ''.join(lines)
            try:
                if effective_visibility(parse(side)[0]) == 'private':
                    return True
            except ValueError:
                pass  # read line by line below
            try:
                head = (_frontmatter(side) or ((), ''))[0]
            except ValueError:  # the header does not end: on the safe side, all of it is read as one
                head = lines[1:]
            if header_marks_private(head):
                return True
    return False


def agent_warnings(result):
    """The answer of a command without the names of refused private notes; `sync` itself tells the person which."""
    if isinstance(result, dict):
        private = result.get('kind') == 'privacy_refused'
        return {key: agent_warnings(value) for key, value in result.items() if not (private and key == 'source')}
    return [agent_warnings(value) for value in result] if isinstance(result, list) else result


def _has_conflict_markers(text):
    """True when a merge left <<<<<<< / ======= / >>>>>>> in order (#205).

    Code fences are not skipped: a real conflict inside a note's code block must not reach context,
    and a quoted example costs only a visible warning.
    """
    stage = 0
    for line in text.splitlines():
        if stage == 0 and line.startswith('<<<<<<<'):
            stage = 1
        elif stage == 1 and line.rstrip() == '=======':
            stage = 2
        elif stage == 2 and line.startswith('>>>>>>>'):
            return True
    return False


# File-sync services keep both sides of a clash as two files (#205). Some name the copy with
# their own stamp; nothing a person types looks like it, so such a copy is left out of the
# index with a warning, and never moved: the user decides which side is right.
# Dropbox's stamp may hold one level of parentheses: a Mac renamed "MacBook Pro (2)" names the
# copy, and a repeated clash is numbered "(… conflicted copy 2026-10-06 (1))". Missed, such a copy
# carried the original's id and took the original out of the index with it as a duplicate.
# From AvenoxBeyin 3.22.0 (#1348), MIT License, Copyright (c) 2026 Avenox.
_DEVICE_NAME = r'(?:[^()]|\([^()]*\))+'
_STAMP_WORDS = (r'\b(?:conflicted copy|case conflict|çakışan kopya|cakisan kopya'
                r'|tekrarlanan kopya|çakışma kopyası|cakisma kopyasi)\b')
# Flat stamps as before; their ending is checked before each possible stamp word is tried.
_FLAT_STAMP = r'(?=[^()]*\)\.md\Z)[^()]*' + _STAMP_WORDS + r'[^()]*'
# Only Dropbox's possessive, dated stamp may nest parentheses, so a title a person writes
# ("plan (draft (2)).md") stays an ordinary note.
_DROPBOX_STAMP = (_DEVICE_NAME + r"['’]s conflicted copy (?P<dropbox_date>[0-9]{4}-[0-9]{2}-[0-9]{2})"
                  r'(?: \([0-9]+\))?')
_STAMPED_COPY = re.compile(
    r'.*\((?:' + _FLAT_STAMP + r'|' + _DROPBOX_STAMP + r')\)\.md'
    r'|.*\.sync-conflict-\d{8}(?:-\d{6})?-[0-9A-Za-z]+\.md'
    r'|.*_conflict-\d{8}-\d{6}\.md', re.IGNORECASE)
# iCloud ("Note 2.md") and Google Drive or Windows ("Note (1).md") number the copy instead. A
# person names notes like that too ("Sezon 2.md"), so such a file is indexed as usual and only
# listed, with its sibling and whether the two hold the same bytes.
# OneDrive's ("Threads-DESKTOP-4F7K2QX.md") from AvenoxBeyin 3.42.2, MIT License, Copyright (c) 2026 Avenox.
_NUMBERED_COPY = re.compile(r'(.+?)(?: (?:[2-9]|[1-9][0-9])| \((?:[1-9]|[1-9][0-9])\)'
                            r'|-(?-i:DESKTOP|LAPTOP)-(?-i:[0-9A-Z]{7,8})(?:-[1-9][0-9]?)?)\.md', re.IGNORECASE)


def stamped_copy(name):
    """True when a file-sync service named this file as the other side of a clash."""
    match = _STAMPED_COPY.fullmatch(name)
    if match is None:
        return False
    if match['dropbox_date'] is not None:
        try:
            datetime.strptime(match['dropbox_date'], '%Y-%m-%d')
        except ValueError:
            return False  # not a day Dropbox could have stamped: a title a person wrote
    return True


def numbered_copy_of(name, siblings):
    """The sibling this file may be a numbered copy of, or None. `siblings` maps casefolded names
    in the same directory to their spelling, so a case-insensitive volume finds it too."""
    match = _NUMBERED_COPY.fullmatch(name)
    return siblings.get((match[1] + '.md').casefold()) if match else None


# Warm syncs skip reading a source whose bytes were already indexed (#233). The signature is
# size, mtime, ctime and file id: on POSIX ctime moves with every content or utime change, on
# Windows st_ctime is the creation time and st_ino the file index, so an atomic save (a new
# file) changes both. FAT and exFAT have no change time (st_ctime follows mtime there) and
# FAT keeps 2 s timestamps, HFS+ and some cloud drives 1 s: a second write in the same tick
# can leave the whole signature as it was. So, as in git's racy-clean rule, a signature is trusted
# only for bytes read RACY_WINDOW_NS after the source last changed, and that is established
# twice: by the file's own timestamps against this machine's clock, and by a second read of
# the same signature RACY_WINDOW_NS after it was first seen. The second proof compares this
# clock only with itself, so it also holds where another clock stamps the files (a file
# server, a VM shared folder) and runs behind this one.
RACY_WINDOW_NS = 2_000_000_000


def _signature_epoch():
    """Identify the code that turns bytes into a record; an install, update or rollback rewrites it."""
    return signature_epoch(__file__, sys.modules[MemoryStore.__module__].__file__)


# Each write to records moves metadata.records_generation, whatever wrote it (beyin_v3.GENERATION_KEY).
_GENERATION_TRIGGERS = tuple(
    f"CREATE TRIGGER IF NOT EXISTS records_generation_{name} AFTER {name.upper()} ON records BEGIN "
    f"UPDATE metadata SET value = CAST(value AS INTEGER) + 1 WHERE key = '{GENERATION_KEY}'; END"
    for name in ('insert', 'update', 'delete'))


def _install_generation(db):
    """Make sure the records counter exists and moves; returns its value. Inside the sync's transaction."""
    for statement in _GENERATION_TRIGGERS:
        db.execute(statement)
    db.execute('INSERT OR IGNORE INTO metadata VALUES (?, ?)', (GENERATION_KEY, '0'))
    return records_generation(db)


class _SignatureCache:
    """Per-sync view of source_signatures, inside the sync's BEGIN IMMEDIATE transaction.

    A hit stands for the indexed payload itself, so it must be the record a full read would
    build: the stat signature matches the one taken before those bytes were read,
    markdown_sources still assigns the id to this source, and the payload is byte for byte
    the one written (or confirmed) from that read. The payload hash also catches any other
    writer of the row, e.g. a rolled back version without this table re-indexing the source.

    That proof is kept without reading a single payload while records_generation still holds
    the value the last sync stored with its signatures: no writer has touched records since,
    so every row is still the payload it was saved for. `payloads` is then None and `ids`
    names the records that exist. Any other writer (the store API, an older engine) moves the
    counter, and the next sync hashes every payload again.

    A row with an empty payload_sha256 is a signature seen once (at seen_ns): it is never a
    hit, it only lets a later read of the same signature settle it. Rows of sources the walk
    did not reach (deleted, renamed, in a directory that became excluded) are removed, so a
    source that comes back is read.
    """

    COLUMNS = 'source, id, size, mtime_ns, ctime_ns, ino, payload_sha256, seen_ns'

    def __init__(self, db, sources, payloads, full=False, ids=None):
        self.db, self.sources, self.payloads = db, sources, payloads
        self.ids = ids if ids is not None else set()
        self.started = time.time_ns()
        self.rows, self.kept, self.pending = {}, {}, {}
        self.full = full
        try:
            epoch = _signature_epoch()
        except (OSError, AttributeError, KeyError, TypeError):
            epoch = None
        self.enabled = epoch is not None
        stored = db.execute("SELECT value FROM metadata WHERE key='source_signature_epoch'").fetchone()
        if epoch is not None and stored is not None and stored[0] == epoch:
            try:
                self.rows = {row[0]: tuple(row[1:]) for row in db.execute(f'SELECT {self.COLUMNS} FROM source_signatures')}
                return
            except sqlite3.OperationalError:
                pass
        # New or unknown code, or no table yet: no stored signature is trusted.
        db.execute('DROP TABLE IF EXISTS source_signatures')
        db.execute('CREATE TABLE source_signatures(source TEXT PRIMARY KEY, id TEXT NOT NULL, size INTEGER NOT NULL, '
                   'mtime_ns INTEGER NOT NULL, ctime_ns INTEGER NOT NULL, ino TEXT NOT NULL, payload_sha256 TEXT NOT NULL, '
                   'seen_ns INTEGER NOT NULL)')
        if epoch is None:
            db.execute("DELETE FROM metadata WHERE key='source_signature_epoch'")
        else:
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('source_signature_epoch',?)", (epoch,))

    def lookup(self, relative, st):
        """The indexed id when the source need not be read, else None."""
        row = self.rows.get(relative)
        if self.full or row is None or not row[5] or row[1:5] != _stat_signature(st):
            return None
        id = row[0]
        if self.sources.get(id) != relative:
            return None
        if self.payloads is None:
            if id not in self.ids:
                return None
        else:
            payload = self.payloads.get(id)
            if payload is None or _hash(payload) != row[5]:
                return None
        self.kept[relative] = row
        return id

    def read(self, relative, st, id):
        """Note a source that was just read into a record; `st` was taken before its bytes."""
        if not self.enabled:
            return
        signature, now, row = _stat_signature(st), time.time_ns(), self.rows.get(relative)
        # When this signature was first seen. A time ahead of the clock (it was set back) starts over.
        seen = row[6] if row is not None and row[1:5] == signature and row[6] <= now else now
        # Settled: both proofs put this read RACY_WINDOW_NS after the last change. Otherwise the
        # row only remembers the sighting and the source is read again next time.
        settled = (seen <= self.started - RACY_WINDOW_NS
                   and max(st.st_mtime_ns, st.st_ctime_ns) < self.started - RACY_WINDOW_NS)
        self.pending[relative] = (id, signature, seen, settled)

    def save(self, indexed):
        """Record a signature for each read source whose payload is now indexed and owned by it.

        One statement per kind of change, so the SQL of a sync does not grow with the vault.
        """
        rows = dict(self.kept)
        for source, (id, signature, seen, settled) in self.pending.items():
            if id in indexed:
                rows[source] = (id, *signature, _hash(indexed[id]) if settled else '', seen)
        stale = sorted(self.rows.keys() - rows.keys())
        changed = [[source, *row] for source, row in sorted(rows.items()) if self.rows.get(source) != row]
        try:
            if stale:
                self.db.execute('DELETE FROM source_signatures WHERE source IN (SELECT value FROM json_each(?))',
                                (json.dumps(stale),))
            if changed:
                self.db.execute(f'INSERT OR REPLACE INTO source_signatures({self.COLUMNS}) SELECT '
                                + ', '.join(f"json_extract(value, '$[{index}]')" for index in range(8))
                                + ' FROM json_each(?)', (json.dumps(changed, ensure_ascii=False),))
        except sqlite3.OperationalError:
            # SQLite built without JSON functions.
            self.db.executemany('DELETE FROM source_signatures WHERE source=?', [(source,) for source in stale])
            self.db.executemany(f'INSERT OR REPLACE INTO source_signatures({self.COLUMNS}) VALUES (?,?,?,?,?,?,?,?)', changed)


# Properties that name a record, link it or set its policy. The secret filter leaves these as written: a
# masked id, project or reference would point somewhere else.
STRUCTURAL_FIELDS = frozenset((
    'id', 'kind', 'status', 'project', 'project_id', 'priority', 'revision', 'supersedes', 'evidence_refs', 'refs',
    'source_sha256', 'completion_contract', 'visibility', 'trust', 'trusted', 'sensitivity', 'remote_allowed',
    'kaynak_guveni', 'validity', 'created_at', 'updated_at', 'due_at', 'due', 'review_at', 'rejected_at', 'generated',
    'event_id', 'session', 'harness'))


class SyncEngine:
    # What the last scan skipped on the user's word; None while no index.json exists.
    index_exclusions = None
    # Folded names that scan took out of the index; None until a scan has run on this engine.
    excluded_dir_keys = None
    # Sources the last scan could not read or parse, and (relative path, error name) for each
    # directory it could not list; None and () until a scan has run on this engine.
    unreadable_sources = None
    unreadable_dirs = ()

    def projection_helpers(self):
        return _hash, atomic, render

    def __init__(self, vault_root, state_dir):
        self.store = MemoryStore(state_dir, vault_root)
        self.root = self.store.vault_root
        self.state = self.store.state_dir
        self.journal = self.state / 'markdown-journal'
        self.journal.mkdir(exist_ok=True, mode=0o700)
        with self.store._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS markdown_sources(id TEXT PRIMARY KEY, source TEXT NOT NULL)')

    @classmethod
    def reader(cls, store):
        """Read-only view over an open MemoryStore for doctor: no journal directory, no schema write."""
        engine = cls.__new__(cls)
        engine.store = store
        engine.root = store.vault_root
        engine.state = store.state_dir
        engine.journal = engine.state / 'markdown-journal'
        return engine

    def snapshot_context(self, **kwargs):
        return self.store.snapshot_context(**kwargs)

    def _protect(self, text):
        if not read_preferences(self.root)['secret_filter']:
            return text, 0
        # A note line such as "Şifre: değiştirilmedi." reports a password's state and is kept on a write.
        return redact_secrets(text, self.state, preserve_status=True)

    def _protect_metadata(self, metadata):
        if not read_preferences(self.root)['secret_filter'] or not metadata:
            return metadata, 0
        total_redacted = 0
        protected = dict(metadata)

        for field in ('title', 'next_action', 'completion_criterion'):
            if field in protected and isinstance(protected[field], str):
                redacted_text, count = redact_secrets(protected[field], self.state, preserve_status=True)
                total_redacted += count
                protected[field] = redacted_text

        def _redact_value(value, key, prose):
            nonlocal total_redacted
            if isinstance(value, str):
                shown, count = redact_secrets(value, self.state, preserve_status=prose)
                if count == 0:
                    # Under a secret's name the value goes as a whole. In prose the name has to be that of a
                    # secret itself: `description: "Parola: gerekli"` is a sentence quoted by this probe.
                    _, count = redact_secrets(f'{key}: {json.dumps(value, ensure_ascii=False)}', self.state)
                    if count and (not prose or redact_secrets(f'{key}: "Zq7Xw9Kt2Lm4"', self.state)[1]):
                        shown = '[REDACTED]'
                    else:
                        count = 0
                total_redacted += count
                return shown
            if isinstance(value, dict):
                return {name: _redact_value(item, name, prose) for name, item in value.items()}
            if isinstance(value, list):
                return [_redact_value(item, key, prose) for item in value]
            return value

        # Every other field a writer fills (summary, tags, aliases, owner, one of their own) is read like
        # facts. From AvenoxBeyin 3.34.0 (#1838), MIT License, Copyright (c) 2026 Avenox.
        for field in protected:
            if field not in STRUCTURAL_FIELDS and field not in ('title', 'next_action', 'completion_criterion'):
                protected[field] = _redact_value(protected[field], field, field != 'facts')

        return protected, total_redacted

    def _record_redactions(self, count):
        if count:
            record_redactions(self.state, count)

    @staticmethod
    def _write_diagnostics(output, result):
        if result.get('status') in ('degraded', 'conflict'):
            warnings = result.get('warnings', [])
            conflicts = result.get('conflicts', [])
            output['source_sync'] = {'status': result['status'], 'warnings': warnings[:20],
                                     'warning_count': len(warnings), 'truncated': len(warnings) > 20}
            if conflicts:
                output['source_sync'].update(conflicts=conflicts[:20], conflict_count=len(conflicts),
                                             truncated=len(warnings) > 20 or len(conflicts) > 20)
        return output

    @staticmethod
    def _source_issues(result, source, record_id=None):
        return [item for key in ('warnings', 'conflicts') for item in result.get(key, [])
                if isinstance(item, dict) and (item.get('source') == source or
                                               (record_id is not None and item.get('id') == record_id))]

    @staticmethod
    def _write_blockers(result, source, record_id=None):
        """The conflicts that concern this write: its own source, its record id, or its journal entry.

        A conflict elsewhere in the vault leaves this write's projection intact and stays in every
        sync report: another receipt's divergence (#210), a duplicated id two other files share, a
        recovery conflict of another source. Failing the write for it told the caller a stored
        receipt or task update had not happened. Receipt view conflicts preserve edited or untracked
        generated views without blocking source writes (#323). A receipt has no record id.
        """
        from beyin_v3_projections import is_receipt_view_conflict
        journal = _hash(source) + '.json'
        return [item for item in result.get('conflicts', [])
                if isinstance(item, dict) and not is_receipt_view_conflict(item)
                and (item.get('source') == source or source in (item.get('sources') or ())
                     or (record_id is not None and item.get('id') == record_id)
                     or item.get('journal') == journal)]

    def _path(self, relative, existing=False):
        if not isinstance(relative, str) or Path(relative).is_absolute() or '..' in Path(relative).parts:
            raise ValueError('relative source required')
        path = self.root / relative
        if not path.resolve().is_relative_to(self.root):
            raise ValueError('source outside vault')
        cursor = path
        while cursor != self.root:
            if cursor.is_symlink():
                raise ValueError('symlink source rejected')
            cursor = cursor.parent
        if existing and not path.is_file():
            raise ValueError('source missing')
        return path

    def _scan_path(self, relative):
        """Prove a walk entry's realpath using the already resolved vault root."""
        if not isinstance(relative, str) or Path(relative).is_absolute() or '..' in Path(relative).parts:
            raise ValueError('relative source required')
        path = self.root / relative
        if not path.is_relative_to(self.root):
            raise ValueError('source outside vault')
        cursor, boundary = str(path), str(self.root.parent)
        while cursor != boundary:
            if _path_redirected(cursor):
                # Preserve the original outside-vault vs symlink rejection reason.
                checked = self._path(relative, existing=True)
                return checked, checked.resolve()
            cursor = os.path.dirname(cursor)
        # Without symlinks or traversal, joining a resolved root is its realpath.
        if not path.is_file():
            raise ValueError('source missing')
        return path, path

    @staticmethod
    def _source_identity(path):
        """One file under another spelling (case-insensitive volume) is one source."""
        try:
            stat = path.stat()
        except (OSError, ValueError):
            stat = None
        if stat is not None and stat.st_ino:
            return stat.st_dev, stat.st_ino
        return os.path.normcase(str(path))

    def _canonical_refs(self, metadata):
        """Store validated refs as vault-relative POSIX paths, like receipt refs."""
        refs = metadata.get('evidence_refs')
        if isinstance(refs, list):
            metadata['evidence_refs'] = [self._path(ref).relative_to(self.root).as_posix() for ref in refs]

    def _completion_issue(self, metadata, task_source=None):
        """Validate an opt-in task contract without changing its evidence sources."""
        contract = metadata.get('completion_contract')
        if contract is not None and contract != 'strict':
            return 'completion_contract must be strict when set'
        criterion = metadata.get('completion_criterion')
        if criterion is not None and (not isinstance(criterion, str) or not criterion.strip()):
            return 'completion_criterion must be nonempty text'
        refs = metadata.get('evidence_refs', [])
        if not isinstance(refs, list) or not all(isinstance(ref, str) and ref.strip() for ref in refs):
            return 'evidence_refs must be a list of source paths'
        if contract == 'strict' and not criterion:
            return 'strict task requires completion_criterion'
        if contract == 'strict' and metadata.get('status') == 'done' and not refs:
            return 'strict done task requires evidence_refs'
        task_identity = None
        if task_source is not None and refs:
            try:
                task_identity = self._source_identity(self._path(task_source))
            except ValueError:
                return 'task source is unavailable or outside vault'
        seen = set()
        for ref in refs:
            try:
                path = self._path(ref, existing=metadata.get('status') != 'cancelled')
            except ValueError:
                return 'evidence ref must be an existing vault source'
            identity = self._source_identity(path)
            if identity in seen:
                return 'evidence_refs must not repeat a source'
            seen.add(identity)
            if task_identity is not None and identity == task_identity:
                return 'evidence ref cannot be the task source itself'
        return None

    def completion_health(self):
        """Report legacy done tasks and invalid strict contracts without editing sources."""
        with self.store._connect() as db:
            records = [json.loads(row[0]) for row in db.execute('SELECT payload FROM records ORDER BY id')]
        legacy_done, strict_issues = [], []
        for record in records:
            if record.get('kind') != 'task':
                continue
            if record.get('completion_contract') is not None:
                issue = self._completion_issue(record, record.get('source'))
                if issue:
                    strict_issues.append({'id': record.get('id'), 'source': record.get('source'), 'reason': issue})
            elif record.get('status') == 'done':
                legacy_done.append({'id': record.get('id'), 'source': record.get('source')})
        return {'strict_issue_count': len(strict_issues), 'strict_issues': strict_issues[:20],
                'legacy_done_count': len(legacy_done), 'legacy_done': legacy_done[:20],
                'truncated': len(strict_issues) > 20 or len(legacy_done) > 20}

    def validity_health(self):
        """Report `validity: rejected` that has no effect because the record is not an inference or preference,
        and, for review only, current notes that link to a rejected inference or preference."""
        with self.store._connect() as db:
            records = [json.loads(row[0]) for row in db.execute('SELECT payload FROM records ORDER BY id')]
        ignored = [{'id': record.get('id'), 'source': record.get('source'), 'kind': record.get('kind')}
                   for record in records
                   if record.get('validity') == 'rejected' and record.get('kind') not in ('inference', 'preference')]
        dependents, ambiguous = rejected_dependents(records)
        return {'ignored_rejection_count': len(ignored), 'ignored_rejections': ignored[:20],
                'rejected_dependent_count': len(dependents), 'rejected_dependents': dependents[:20],
                'ambiguous_rejected_link_count': len(ambiguous), 'ambiguous_rejected_links': ambiguous[:20],
                'truncated': len(ignored) > 20 or len(dependents) > 20 or len(ambiguous) > 20}

    def review_health(self, today=None):
        """Notes whose own `review_at` date has come: an idea to revisit, not a task to do.

        Only notes that set `review_at` are decoded (the payload is prefiltered in SQLite, so a
        vault without the field pays no whole-index read); a retired note (by status or by another
        note's supersedes) or a rejected one is not listed. A date in the rejected_at/due_at grammar
        (time and offset ignored) on or before today (local) is due, oldest first; any other value
        is listed apart instead of being guessed. An empty property (`review_at:` left by Obsidian)
        or a Templater placeholder is not a date yet and is skipped. Information only.
        """
        today = today or datetime.now().date()
        with self.store._connect() as db:
            # _json() writes compact keys, so every record that sets the field contains this text.
            records = [json.loads(row[0]) for row in db.execute(
                'SELECT payload FROM records WHERE instr(payload, ?) > 0 ORDER BY id', ('"review_at":',))]
        candidates = []
        for record in records:
            value = record.get('review_at')
            if ('review_at' not in record or value is None or (isinstance(value, str) and (
                    not value.strip() or re.fullmatch(r'\{\{[^{}\n]*\}\}', value.strip()))) or
                    _rejected_inference(record) or _status_word(record) in RETIRED_STATUSES):
                continue
            candidates.append(record)
        superseded = self.store._superseded_ids() if candidates else set()
        due, invalid = [], []
        for record in candidates:
            if record.get('id') in superseded:
                continue
            value = record['review_at']
            try:
                when = (datetime.strptime(value[:10], '%Y-%m-%d').date()
                        if isinstance(value, str) and REJECTED_AT.fullmatch(value) else None)
            except ValueError:
                when = None
            if when is None:
                invalid.append({'id': record.get('id'), 'source': record.get('source'), 'review_at': value})
            elif when <= today:
                due.append({'id': record.get('id'), 'source': record.get('source'), 'review_at': when.isoformat(),
                            'days_overdue': (today - when).days})
        due.sort(key=lambda entry: (-entry['days_overdue'], entry['source'] or ''))
        invalid.sort(key=lambda entry: entry['source'] or '')
        return {'due_count': len(due), 'due': due[:20], 'invalid_count': len(invalid), 'invalid': invalid[:20],
                'truncated': len(due) > 20 or len(invalid) > 20}

    def supersedes_health(self):
        """Report supersedes values that retire nothing: unresolved, ambiguous or the note itself."""
        with self.store._connect() as db:
            records = [json.loads(row[0]) for row in db.execute('SELECT payload FROM records ORDER BY id')]
        dead = resolve_supersedes(records)[1]
        return {'dead_count': len(dead), 'dead': dead[:20], 'truncated': len(dead) > 20}

    def _scan(self, cache=None, receipt_views=(), alias_identities=()):
        """Read every source. With sync's signature cache, an unchanged indexed source is not read
        and its value in the returned records is None: sync keeps that record as indexed."""
        records, warnings, conflicts = {}, [], []
        # Every source that claimed an id, so a duplicate names the files to fix.
        duplicate, owners = set(), {}
        # Stored by project_receipts with this sync's record deletions, like excluded_dir_keys.
        unreadable = self.unreadable_sources = set()
        # Provenance is independent of editable frontmatter. Prove paths before
        # taking their identities so aliases on case-insensitive volumes are also
        # excluded, without treating distinct case-sensitive files as the same note.
        view_paths = self.receipt_view_sources = set(receipt_views)
        view_identities = set(alias_identities)
        for relative in view_paths:
            try:
                _, resolved = self._scan_path(relative)
                view_identities.add(self._source_identity(resolved))
            except (ValueError, OSError):
                # The walk/projection still reports an unsafe or unreadable path.
                pass
        self.copy_candidates = []
        # Read once per sync, not per directory: the config cannot change mid-walk.
        excluded, self.index_exclusions = index_exclusions(self.state, self.root)
        # A listed name the walk skips anyway is a no-op. One set prunes below and is stored by
        # project_receipts in this sync's transaction, so the receipt readers withhold exactly
        # what the list took out of the index.
        excluded = self.excluded_dir_keys = applied_keys(excluded, EXCLUDED_DIRS)
        # os.walk passes over a directory it cannot list and yields nothing under it; sync decides
        # what that means (#1367). Only the relative path and the error type are kept, so no
        # absolute vault path reaches a warning.
        # From AvenoxBeyin 3.23.0 (#1367), MIT License, Copyright (c) 2026 Avenox.
        unreadable_dirs = self.unreadable_dirs = []

        def unlisted(error):
            try:
                relative = Path(error.filename).relative_to(self.root).as_posix()
            except (TypeError, ValueError):
                return
            unreadable_dirs.append(('' if relative == '.' else relative, type(error).__name__))

        folders = {}  # which folders are real ones: each is looked at once in a sync (_plain_source)
        for directory, dirs, files in os.walk(self.root, followlinks=False, onerror=unlisted):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d.casefold() not in EXCLUDED_DIRS
                             and not sensitive_excluded(d) and not (Path(directory) / d).is_symlink())
            if excluded:
                # Pruned here, so an excluded tree is never listed, read or hashed.
                dirs[:] = prune_excluded(self.root, directory, dirs, excluded, self.index_exclusions)
            siblings = {name.casefold(): name for name in files}
            below = Path(directory).relative_to(self.root).as_posix()
            below = '' if below == '.' else below + '/'
            for name in sorted(files):
                if name.startswith('.') or not name.lower().endswith('.md') or name.casefold() in EXCLUDED_FILES or name.casefold().startswith('setup-'):
                    continue
                relative = below + name
                if stamped_copy(name):
                    warnings.append({'source': relative, 'reason': 'file sync conflict copy; compare it with the original, '
                                                                   'keep the right side and delete the other'})
                    continue
                original = numbered_copy_of(name, siblings)
                if original is not None:
                    self.copy_candidates.append(self._copy_candidate(Path(directory), name, original))
                try:
                    # Path proof first: an outside-vault or symlinked source keeps its rejection reason.
                    plain = self.store._plain_source(relative, folders)
                    if plain is not None and plain[1].st_ino:
                        path = resolved = Path(plain[0])
                        st, identity = plain[1], (plain[1].st_dev, plain[1].st_ino)
                    else:
                        path, resolved = self._scan_path(relative)
                        st, identity = None, self._source_identity(resolved) if view_identities else None
                    if relative in view_paths or identity in view_identities:
                        view_paths.add(relative)  # retain proven aliases for historical cleanup
                        # Before cache lookup: prior versions may have indexed an
                        # edited view. Omitting it also retires its owned record and
                        # signature through sync's normal stale-source cleanup.
                        continue
                    if cache is not None:
                        st = os.stat(resolved) if st is None else st
                        id = cache.lookup(relative, st)
                        if id is not None:
                            # Not decoded: sync leaves an unchanged indexed record as it is.
                            if id in records:
                                duplicate.add(id)
                            records[id] = None
                            owners.setdefault(id, []).append(relative)
                            continue
                    raw = path.read_bytes()
                    try:
                        text = raw.decode('utf-8')
                    except UnicodeDecodeError as exc:
                        # Guessing a legacy code page (cp1254, ANSI) could index wrong letters.
                        raise ValueError('not UTF-8 text; save the file as UTF-8') from exc
                    if _has_conflict_markers(text):
                        raise ValueError('unresolved git conflict markers; resolve the merge before sync')
                    ignored = False
                    try:
                        metadata, body = parse(text)
                    except ValueError:
                        body = body_without_metadata(text)
                        if body is None:
                            raise
                        # The rest of the header is lost; a word on remote sending in it is not.
                        metadata = {'remote_allowed': False} if _REMOTE_LIKE.search(''.join(_frontmatter(text)[0])) else {}
                        ignored = True
                        wish = header_lines_wish(_frontmatter(text)[0])
                    else:
                        wish = unread_privacy_wish(metadata)
                    if metadata.get('kind') == 'task' and body.lstrip().startswith('---'):
                        raise ValueError('task has embedded frontmatter; reconcile metadata and body explicitly')
                    if metadata.get('kind') == 'receipt' or metadata.get('generated') is True:
                        continue
                    record = dict(metadata, source=relative, text=without_embedded_data(body))
                    if record.get('id') is None:  # missing, or a property nobody filled in
                        record['id'] = 'md-' + _hash(relative)[:24]
                    if record.get('kind') is None:
                        record['kind'] = 'note'
                    if ignored:
                        # Kept in the record, so a warm sync that does not reread the source still lists it.
                        record['metadata_ignored'] = True
                    record.pop(PRIVACY_HINT_KEY, None)  # the mark is ours, never a property of the note
                    if wish is not None:
                        record[PRIVACY_HINT_KEY] = wish  # kept for the same reason
                    record = self.store._validate(record, _resolved_source=resolved)
                    if record['source_sha256'] != _hash(raw):
                        raise ValueError('source changed while scanning')
                    if record['id'] in records:
                        duplicate.add(record['id'])
                    records[record['id']] = record
                    owners.setdefault(record['id'], []).append(relative)
                    if cache is not None:
                        cache.read(relative, st, record['id'])
                except (ValueError, OSError, UnicodeError) as exc:
                    private = {'kind': 'privacy_refused'} if _refused_says_private(Path(directory) / name) else {}
                    warnings.append({'source': relative, **private, 'reason': str(exc)})
                    unreadable.add(relative)
        for id in sorted(duplicate):
            records.pop(id, None)
            conflicts.append({'id': id, 'sources': sorted(owners.get(id, [])),
                              'reason': DUPLICATE_ID})
        return records, warnings, conflicts

    def _copy_candidate(self, directory, name, original):
        """A numbered file beside its possible original, for the report; reads both only here."""
        candidate = {'source': (directory / name).relative_to(self.root).as_posix(),
                     'original': (directory / original).relative_to(self.root).as_posix()}
        try:
            # Reporting must obey the same source boundary as indexing. In particular,
            # never follow an external sibling symlink merely to compare its contents.
            copy_path, _ = self._scan_path(candidate['source'])
            original_path, _ = self._scan_path(candidate['original'])
            candidate['same_content'] = copy_path.read_bytes() == original_path.read_bytes()
        except (OSError, ValueError):
            candidate['same_content'] = None
        return candidate

    # Journal entries set aside because they can never complete; the newest are kept for the user.
    JOURNAL_ASIDE = 'conflicts'
    JOURNAL_ASIDE_KEEP = 50

    def _set_aside(self, entry):
        """Move a journal entry that can never complete out of the replay set; its text is kept."""
        aside = self.journal / self.JOURNAL_ASIDE
        aside.mkdir(exist_ok=True, mode=0o700)
        target = aside / f'{time.strftime("%Y%m%dT%H%M%S")}-{time.time_ns() % 1_000_000_000:09d}-{entry.name}'
        os.replace(entry, target)
        kept = sorted(aside.glob('*.json'))
        for old in kept[:-self.JOURNAL_ASIDE_KEEP]:
            old.unlink(missing_ok=True)
        return target

    def _recover(self, db):
        """Replay the journal entries a crash left between intent and replace.

        (completed, conflicts, warnings). An entry whose source now holds neither the bytes it
        was written for nor the bytes it wanted (someone edited the file since) can never
        complete: the edit wins, the entry is set aside under markdown-journal/conflicts/ with
        its intended text, and one warning names the source. So is an entry that cannot be read
        or names an invalid source. Only an error that may pass (a locked file) stays a conflict
        and is tried again on the next sync.
        """
        completed, conflicts, warnings = [], [], []
        for entry in sorted(self.journal.glob('*.json')):
            intent = None
            try:
                intent = json.loads(entry.read_text(encoding='utf-8'))
                # A failed note-create leaves its intent behind; replaying it is a note write too,
                # under note-edit's lock. Never wait for that lock while sync holds a DB transaction:
                # a live writer may hold it and need the database. Its own sync, or a later one,
                # replays the entry (the OS releases the lock of a process that died).
                with ExitStack() as guard:
                    if isinstance(intent, dict) and intent.get('kind') == 'note':
                        try:
                            guard.enter_context(note_locked(self, timeout=0))
                        except NoteConflict:
                            continue
                    if intent['kind'] == 'receipt':
                        # The entry carries the index row and the exact bytes to publish: both are
                        # checked before either is written.
                        event = intent['event']
                        _check_stored_receipt_refs(event['refs'])
                        if parse(intent['content'])[0].get('refs') != event['refs']:
                            raise ReceiptConflict('receipt journal refs differ from source')
                    path = self._path(intent['source'])
                    actual = _hash(path.read_bytes()) if path.exists() else None
                    desired = _hash(intent['content'])
                    if actual == intent['old_hash']:
                        atomic(path, intent['content'], new=actual is None)
                    elif actual != desired:
                        target = self._set_aside(entry)
                        reason = ('unfinished write superseded by a manual edit; the edit is kept and the '
                                  'intended text is in the runtime journal: ' + target.relative_to(self.state).as_posix())
                        if intent['kind'] == 'receipt':
                            reason += '; this receipt was not stored, write it again if it is still needed'
                        warnings.append({'source': intent['source'], 'kind': 'journal', 'reason': reason})
                        continue
                    if intent['kind'] == 'receipt':
                        row = db.execute('SELECT payload FROM receipts WHERE id=?', (event['event_id'],)).fetchone()
                        if row:
                            previous = json.loads(row[0])
                            if ((_receipt_lf(previous['summary']), previous['refs'], previous.get('links')) !=
                                    (_receipt_lf(event['summary']), event['refs'], event.get('links'))):
                                raise ReceiptConflict('event id collision during recovery')
                        db.execute('INSERT OR IGNORE INTO receipts VALUES (?,?)', (event['event_id'], _json(event)))
                    completed.append(entry)
            except OSError as exc:
                conflict = {'journal': entry.name, 'reason': str(exc)}
                if isinstance(intent, dict) and isinstance(intent.get('source'), str):
                    conflict['source'] = intent['source']
                conflicts.append(conflict)
            except (ValueError, KeyError, TypeError) as exc:
                # Unreadable, names an invalid source, or a receipt that collides with a stored one:
                # no later sync can finish it either.
                source = intent.get('source') if isinstance(intent, dict) else None
                try:
                    target = self._set_aside(entry)
                except OSError:
                    conflicts.append(dict({'journal': entry.name, 'reason': str(exc)},
                                          **({'source': source} if isinstance(source, str) else {})))
                    continue
                warnings.append({'source': source if isinstance(source, str) else 'journal', 'kind': 'journal',
                                 'reason': f'unfinished write could not be completed ({exc}); set aside in the '
                                           'runtime journal: ' + target.relative_to(self.state).as_posix()})
        return completed, conflicts, warnings

    def _receipt_event(self, relative, expected_summary=None):
        """Rebuild a receipts row from its immutable source; ValueError when the file is not a valid receipt.

        expected_summary is the indexed summary for this event, when there is one: it settles a
        legacy summary that ended in CR (see below) without rewriting either side.
        """
        path = self._path(relative, existing=True)
        # Bytes, not read_text: the summary keeps the bytes an older writer stored, so the
        # indexed row and old views it produced can still be matched exactly.
        text = path.read_bytes().decode('utf-8')
        if _has_conflict_markers(text):
            raise ValueError('unresolved git conflict markers; resolve the merge before sync')
        metadata, body = parse(text)
        event_id, harness, refs = metadata.get('event_id'), metadata.get('harness', 'manual'), metadata.get('refs')
        if metadata.get('kind') != 'receipt' or not isinstance(event_id, str) or not event_id.strip():
            raise ValueError('missing kind receipt or event_id')
        if path.name != _hash(event_id) + '.md':
            raise ValueError('filename does not match event_id hash')
        if harness not in HARNESSES + ('manual',):
            raise ValueError(f'invalid harness: {harness}')
        _check_stored_receipt_refs(refs)
        # The writer ends the body with one line ending of the wrapper's own kind: LF as written,
        # CRLF after a git autocrlf checkout. Strip exactly that one, so a whole-file CRLF
        # checkout does not leave a stray CR at the end of the summary.
        first_line = text.splitlines(keepends=True)[0]
        ending = '\r\n' if first_line.endswith('\r\n') else '\r' if first_line.endswith('\r') else '\n'
        summary = body[:-len(ending)] if body.endswith(ending) else body[:-1] if body.endswith(('\n', '\r')) else body
        # A legacy summary ending in CR fused with the LF wrapper into CRLF. The indexed row
        # tells the two apart; keep its exact text instead of guessing.
        if expected_summary is not None and _receipt_lf(body) == _receipt_lf(expected_summary + '\n'):
            summary = expected_summary
        if not summary.strip():
            raise ValueError('empty receipt summary')
        event = {'event_id': event_id, 'summary': summary, 'refs': [Path(ref).as_posix() for ref in refs], 'harness': harness}
        links = metadata.get('links')
        if links is not None:
            if not isinstance(links, list) or not links:
                raise ValueError('invalid receipt links')
            self._links(links)  # Synced/restored receipts obey the same unconditional secret gate.
            event['links'] = links
        created_at, session = metadata.get('created_at'), metadata.get('session')
        if created_at is not None:
            # The stamp stays as written (UTC); projections name daily/v3 by its local day (#149).
            if not isinstance(created_at, str) or datetime.fromisoformat(created_at).date().isoformat() != created_at[:10]:
                raise ValueError('invalid receipt created_at')
            event['created_at'] = created_at
        if session is not None:
            if not isinstance(session, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', session):
                raise ValueError('invalid receipt session')
            event['session'] = session
        return event

    def _scan_receipts(self, db):
        """Re-index receipt sources missing from local state, e.g. after a state reset or on a new device."""
        try:
            receipts_dir = self._path('receipts')
            if not receipts_dir.is_dir():
                return [], []
            # Every new source, local or synced from another device, is a new directory entry and
            # changes this signature; a fresh state has none stored. Warm syncs stop at one stat.
            stat = receipts_dir.stat()
            signature = f'{stat.st_dev}:{stat.st_ino}:{stat.st_mtime_ns}'
            if db.execute("SELECT 1 FROM metadata WHERE key='receipt_scan_signature' AND value=?", (signature,)).fetchone():
                return [], []
            names = sorted(os.listdir(receipts_dir))
        except (ValueError, OSError) as exc:
            return [{'source': 'receipts', 'reason': str(exc)}], []
        warnings, conflicts = [], []
        known = {_hash(row[0]) + '.md': json.loads(row[1]) for row in db.execute('SELECT id, payload FROM receipts')}
        for name in names:
            if not re.fullmatch(r'[0-9a-f]{64}\.md', name):
                # receipt() writes only <hash>.md; that name with anything more is a sync service's
                # copy of an append-only receipt, never indexed, always shown. Other names were
                # never written by receipt().
                if re.fullmatch(r'[0-9a-f]{64}.+\.md', name, re.IGNORECASE):
                    warnings.append({'source': 'receipts/' + name, 'reason': 'file sync copy of a receipt; '
                                     'receipts are append-only, compare it with the original and delete the copy'})
                continue
            rel = 'receipts/' + name
            try:
                event = self._receipt_event(rel, known.get(name, {}).get('summary'))
                if name in known:
                    # Indexed receipts stay authoritative, but a source that no longer matches them means
                    # another device wrote the same event_id and a merge kept its file (#205).
                    old = known[name]
                    # A newline-only difference (git autocrlf) is the same receipt, not a second writer.
                    if ((_receipt_lf(old['summary']), old['refs'], old.get('links')) !=
                            (_receipt_lf(event['summary']), event['refs'], event.get('links'))):
                        conflicts.append({'source': rel, 'kind': 'receipt_divergence',
                                          'reason': 'receipt source differs from indexed receipt; event_id reused on another device'})
                    continue
                db.execute('INSERT OR IGNORE INTO receipts VALUES (?,?)', (event['event_id'], _json(event)))
            except (ValueError, OSError, UnicodeError) as exc:
                warnings.append({'source': rel, 'reason': str(exc)})
        # Rescan while a source is invalid, and while an entry added in the same timestamp tick
        # (up to 2 s on FAT, 1 s on HFS+) could still hide behind an unchanged mtime.
        if not warnings and time.time_ns() - stat.st_mtime_ns > 2_000_000_000:
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('receipt_scan_signature',?)", (signature,))
        return warnings, conflicts

    def sync(self, full=False, recover_views=False):
        """Index the vault. `full` reads every source: no stored stat signature is taken on trust."""
        # Serialize recovery, source scan and projection across local processes.
        with self.store._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            state_regression_warnings = []
            now_sec = int(time.time())
            stored_sync = db.execute("SELECT value FROM metadata WHERE key='last_sync_time'").fetchone()
            if stored_sync and stored_sync[0]:
                try:
                    prev_sync = int(stored_sync[0])
                    if prev_sync > now_sec + 180:
                        state_regression_warnings.append({
                            'source': 'state',
                            'reason': 'state regression detected (stored sync timestamp is in the future); '
                                      'run sync --full to re-verify state consistency'
                        })
                except (ValueError, TypeError):
                    pass
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('last_sync_time', ?)", (str(now_sec),))
            completed, recovery_conflicts, recovery_warnings = self._recover(db)
            receipt_warnings, receipt_conflicts = self._scan_receipts(db)
            desired_views = _receipt_view_contents(self, db, receipt_warnings)
            view_paths = set(desired_views)
            # First sync has no tracking table. Keep edited stale views excluded
            # even when no receipt currently produces them; unexpected tracking
            # paths are source conflicts, never authority to hide ordinary notes.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='receipt_views'").fetchone():
                view_paths.update(row[0] for row in db.execute('SELECT path FROM receipt_views')
                                  if is_receipt_view_source(row[0]))
            canonical_view_paths = set(view_paths)
            # A hard link to an edited view keeps the old inode when recovery
            # atomically replaces the canonical path. Retain only identities
            # previously proved while that canonical view still existed.
            db.execute('CREATE TABLE IF NOT EXISTS receipt_view_aliases('
                       'source TEXT PRIMARY KEY, identity TEXT NOT NULL)')
            previous_aliases = dict(db.execute('SELECT source,identity FROM receipt_view_aliases'))
            alias_identities = set()
            for source, encoded in previous_aliases.items():
                try:
                    evidence = json.loads(encoded)
                    if not isinstance(evidence, dict):
                        # Legacy inode-only rows are not proof after inode reuse;
                        # live canonical paths and validated archives still apply.
                        continue
                    identity = evidence.get('identity')
                    _, resolved = self._scan_path(source)
                    if (_json(self._source_identity(resolved)) == _json(identity) and
                            _hash(resolved.read_bytes()) == evidence.get('sha256')):
                        alias_identities.add(tuple(identity) if isinstance(identity, list) else identity)
                        view_paths.add(source)
                except (ValueError, OSError, TypeError):
                    continue
            view_paths.update(archived_receipt_view_aliases(self, receipt_warnings))
            old_sources = dict(db.execute('SELECT id, source FROM markdown_sources ORDER BY id'))
            # Match the old covering-ID scan's set construction and deletion event order.
            old_owned = {id for id in old_sources}
            generation = _install_generation(db)
            trusted = (not full and generation is not None and db.execute(
                "SELECT 1 FROM metadata WHERE key='signature_generation' AND value=?", (generation,)).fetchone())
            if trusted:
                # Every payload is as the last sync left it: a warm sync reads only the ones it
                # rewrites or deletes, so its cost follows the files that changed, not the vault.
                old_payloads, existing = None, {row[0] for row in db.execute('SELECT id FROM records')}
            else:
                old_payloads, existing = dict(db.execute('SELECT id, payload FROM records')), None
            cache = _SignatureCache(db, old_sources, old_payloads, full=full, ids=existing)
            records, warnings, conflicts = self._scan(cache, view_paths, alias_identities)
            if self.unreadable_dirs:
                # A directory that cannot be listed hides its notes from the walk, so their records
                # are removed below as if the files were deleted (#1367). Say so, and keep them on
                # the unreadable list (carried over while the directory stays closed): otherwise a
                # private note there would stop withholding the receipts that describe it. A closed
                # directory that never held an indexed note (lost+found) stays quiet.
                known = set(old_sources.values()) | _stored_names(db, UNREADABLE_SOURCES_ROW)
                for directory, error in self.unreadable_dirs:
                    lost = {source for source in known if source.startswith(directory + '/' if directory else '')}
                    if lost:
                        self.unreadable_sources.update(lost)
                        warnings.append({'source': directory or '.', 'reason': (
                            f'directory could not be read ({error}); its indexed notes are out of the '
                            'index until it is readable again')})
            if old_payloads is None:
                old_payloads = self._payloads(db, (old_owned - records.keys()) |
                                              {id for id, record in records.items() if record is not None})
            warnings.extend(state_regression_warnings)
            warnings.extend(recovery_warnings)
            warnings.extend(receipt_warnings)
            conflicts.extend(recovery_conflicts + receipt_conflicts)
            deleted = 0
            for id in old_owned - records.keys():
                previous_payload = old_payloads.get(id)
                if previous_payload is not None:
                    old = json.loads(previous_payload)
                    db.execute("INSERT INTO events(event_type,record_id,revision,record) VALUES ('delete',?,?,?)", (id, old['revision'], previous_payload))
                    db.execute('DELETE FROM records WHERE id=?', (id,))
                    deleted += 1
                db.execute('DELETE FROM markdown_sources WHERE id=?', (id,))
            indexed = {}
            for id, record in records.items():
                if record is None:
                    # A signature cache hit: the indexed payload itself, owned by this source.
                    continue
                previous_payload = old_payloads.get(id)
                if previous_payload is not None and id in old_owned:
                    previous = json.loads(previous_payload)
                    if previous['source_sha256'] != record['source_sha256']:
                        record['revision'] = max(record['revision'], previous['revision'] + 1)
                    else:
                        record['revision'] = max(record['revision'], previous['revision'])
                payload = _json(record)
                if previous_payload is not None and id not in old_owned and previous_payload != payload:
                    conflicts.append({'id': id, 'source': record['source'], 'reason': ID_OWNED})
                    continue
                if previous_payload != payload:
                    event_type = 'update' if previous_payload is not None else 'ingest'
                    db.execute('INSERT OR REPLACE INTO records VALUES (?,?)', (id, payload))
                    db.execute('INSERT INTO events(event_type,record_id,revision,record) VALUES (?,?,?,?)', (event_type, id, record['revision'], payload))
                if old_sources.get(id) != record['source']:
                    db.execute('INSERT OR REPLACE INTO markdown_sources VALUES (?,?)', (id, record['source']))
                indexed[id] = payload
            cache.save(indexed)
            # Rebind surviving aliases after a rename and retire a path once
            # it points at a genuinely different file. The canonical path is
            # governed by desired/tracked projection ownership instead.
            db.execute('DELETE FROM receipt_view_aliases')
            for source in sorted(self.receipt_view_sources - canonical_view_paths):
                try:
                    _, resolved = self._scan_path(source)
                    db.execute('INSERT INTO receipt_view_aliases VALUES (?,?)',
                               (source, _json({'identity': self._source_identity(resolved),
                                               'sha256': _hash(resolved.read_bytes())})))
                except (ValueError, OSError):
                    continue
            # Include the deletion event just written, and already-deleted snapshots
            # at these proven paths. Audit payloads remain immutable.
            quarantine_receipt_view_history(db, self.receipt_view_sources)
            db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)',
                       (RECEIPT_VIEW_SOURCES_ROW, _json(sorted(self.receipt_view_sources))))
            recovered_views = [] if recover_views else None
            view_issues = project_receipts(self, db, warnings, recover_views=recover_views,
                                          recovered=recovered_views, desired=desired_views)
            for issue in view_issues:
                if is_receipt_view_conflict(issue):
                    warnings.append(dict(issue, kind='receipt_view'))
                else:
                    conflicts.append(issue)
            # Every write to records is behind this point: the signatures above stand for this value.
            generation = records_generation(db)
            if generation is not None:
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('signature_generation',?)", (generation,))
            derived = self._derived(db, generation)
            # A supersedes value that retires nothing is reported, not a degraded scan: no
            # source was excluded and the hook must not warn on every turn about it.
            dead_supersedes = derived['dead']
            if conflicts or view_issues:
                # A receipt hidden by a directory mtime that did not move surfaces as a view
                # conflict; the next sync then rescans receipts/ in full.
                db.execute("DELETE FROM metadata WHERE key='receipt_scan_signature'")
        for entry in completed:
            entry.unlink(missing_ok=True)
        # A receipt whose file is gone is named in plain text in its views: information, not a degraded scan.
        degraded = [warning for warning in warnings if not is_missing_receipt_source(warning)]
        result = {'status': 'conflict' if conflicts else 'degraded' if degraded else 'succeeded', 'indexed': len(records), 'deleted': deleted, 'warnings': warnings, 'conflicts': conflicts}
        if recover_views:
            result['recovered_views'] = recovered_views or []
        if dead_supersedes:
            result['supersedes_issues'] = dead_supersedes[:20]
            result['supersedes_issue_count'] = len(dead_supersedes)
        if derived['metadata_ignored']:
            # Reported, not a degraded scan: each note is indexed by its text, without its properties.
            result['metadata_ignored'] = derived['metadata_ignored'][:20]
            result['metadata_ignored_count'] = len(derived['metadata_ignored'])
        if derived['privacy_hints']:
            # Beside the warnings, not among them: those reach the agent's opening, and this names a
            # note its owner may have meant to hide. `sync` and `doctor` say it.
            result['privacy_hints'] = derived['privacy_hints'][:20]
            result['privacy_hint_count'] = len(derived['privacy_hints'])
        if self.copy_candidates:
            # Reported, not a degraded scan: both files are notes in the index until the user says otherwise.
            result['sync_copy_candidates'] = self.copy_candidates[:20]
            result['sync_copy_candidate_count'] = len(self.copy_candidates)
        if self.index_exclusions is not None:
            # Reported, not a degraded scan: the user chose these names, or the file is not applied.
            result['index_exclusions'] = self.index_exclusions
        return result

    @staticmethod
    def _payloads(db, ids):
        """id -> payload for these ids only."""
        if not ids:
            return {}
        try:
            return dict(db.execute('SELECT id, payload FROM records WHERE id IN (SELECT value FROM json_each(?))',
                                   (json.dumps(sorted(ids), ensure_ascii=False),)))
        except sqlite3.OperationalError:
            # SQLite built without JSON functions.
            return {id: payload for id, payload in db.execute('SELECT id, payload FROM records') if id in ids}

    @staticmethod
    def _derived(db, generation):
        """What the whole index says beyond its records: the ids other notes retire, the supersedes
        values that retire nothing, the notes indexed without their properties, and the notes with a
        property that reads like a wish to hide them and hides nothing.

        Kept with the records counter it was computed at (MemoryStore.derived), so a warm sync
        that changed nothing decodes nothing for it and a prompt reads the retired ids from here.
        """
        stored = dict(db.execute("SELECT key, value FROM metadata WHERE key IN ('derived_generation','derived')"))
        if generation is not None and stored.get('derived_generation') == derived_stamp(generation):
            try:
                derived = json.loads(stored['derived'])
                if isinstance(derived, dict) and all(isinstance(derived.get(key), list)
                                                     for key in ('retired', 'dead', 'metadata_ignored', 'privacy_hints')):
                    return derived
            except (KeyError, ValueError):
                pass
        retired, dead = resolve_supersedes(supersedes_inputs(db))
        # _json() writes compact keys: every record that carries the mark contains this text.
        marked = (json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM records WHERE instr(payload, ?) > 0', ('"metadata_ignored":true',)))
        ignored = sorted(str(record.get('source', '')) for record in marked if record.get('metadata_ignored') is True)
        derived = {'retired': sorted(retired), 'dead': dead, 'metadata_ignored': ignored,
                   'privacy_hints': SyncEngine._privacy_hints(db)}
        if generation is not None:
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('derived',?)", (_json(derived),))
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('derived_generation',?)", (derived_stamp(generation),))
        return derived

    @staticmethod
    def _privacy_hints(db):
        """[{source, field}] of the notes with a property that reads like a wish to hide them (unread_privacy_wish)."""
        hinted = (json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM records WHERE instr(payload, ?) > 0', (f'"{PRIVACY_HINT_KEY}":',)))
        found = [{'source': str(record.get('source', '')), 'field': record[PRIVACY_HINT_KEY]}
                 for record in hinted if isinstance(record.get(PRIVACY_HINT_KEY), str)]
        return sorted(found, key=lambda one: one['source'])

    def privacy_hint_health(self):
        """The same list for doctor, read from the index without a scan."""
        with self.store._connect() as db:
            found = self._privacy_hints(db)
        return {'count': len(found), 'notes': found[:20], 'truncated': len(found) > 20}

    def _refuse_excluded(self, source):
        """A new source under a directory the user keeps out of the index would be written and
        then fail its read-back; refuse it before anything is written, naming the setting."""
        if sensitive_source(source):
            raise ValueError('source is under a sensitive directory excluded from the memory index')
        excluded = index_exclusions(self.state, self.root)[0]
        if excluded and any(dir_key(part) in excluded for part in Path(source).parts[:-1]):
            raise ValueError('source is under a directory excluded from the index (excluded_dirs in index.json)')

    def _intent(self, relative, old_hash, content, kind, event=None):
        """Write `content` over the source whose bytes hash to `old_hash`, through the journal.

        The entry exists only for a crash between it and the replace: the next sync replays it.
        A write that fails here, or bytes that changed first, remove it again before the error
        reaches the caller. Kept, it would have been replayed later (a write the caller was told
        had failed), or have wedged the source once anyone edited it.
        """
        path = self._path(relative)
        entry = self.journal / (_hash(relative) + '.json')
        if entry.exists():
            raise RevisionConflict('pending source operation; sync and resolve first')

        def current():
            return _hash(path.read_bytes()) if path.exists() else None

        if current() != old_hash:
            raise RevisionConflict('source changed before replace')
        intent = {'source': relative, 'old_hash': old_hash, 'content': content, 'kind': kind}
        if event:
            intent['event'] = event
        atomic(entry, _json(intent))
        try:
            # Checked again with the entry in place, and after every wait for a held file: an editor
            # that saved in between keeps its bytes.
            def unchanged():
                if current() != old_hash:
                    raise RevisionConflict('source changed before replace')
            unchanged()
            try:
                atomic(path, content, new=old_hash is None, recheck=unchanged)
            except FileExistsError as exc:
                raise RevisionConflict('source changed before replace') from exc
        except Exception:
            entry.unlink(missing_ok=True)
            raise
        return entry

    def update_task(self, id, expected_revision, changes):
        allowed = {'title', 'status', 'project', 'visibility', 'facts', 'next_action', 'owner', 'priority', 'due_at', 'updated_at', 'supersedes', 'completion_contract', 'completion_criterion', 'evidence_refs'}
        if not isinstance(changes, dict) or set(changes) - allowed:
            raise ValueError('unsupported task metadata changes')
        if 'status' in changes and changes['status'] not in TASK_STATUSES:
            raise ValueError('valid explicit task status required')
        if 'visibility' in changes:
            # `Internal` is written as `internal`. A flag or private tag the note keeps still
            # wins over it when the note is read back (#963).
            changes, problem = normalize_privacy_metadata(dict(changes))
            if problem is not None:
                raise ValueError('invalid visibility')
        _check_task_dates(changes)
        changes, redacted = self._protect_metadata(changes)
        with self.store._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM records WHERE id=?', (id,)).fetchone()
            if not row:
                raise KeyError(id)
            record = json.loads(row[0])
            if record.get('kind') != 'task':
                raise ValueError('explicit task source required')
            if type(expected_revision) is not int or record['revision'] != expected_revision:
                raise RevisionConflict('revision conflict')
            if record.get('completion_contract') == 'strict' and changes.get('completion_contract', 'strict') != 'strict':
                raise ValueError('strict completion_contract cannot be removed by task-update')
            path = self._path(record['source'], existing=True)
            raw = path.read_bytes()
            if _hash(raw) != record['source_sha256']:
                raise RevisionConflict('source changed; sync and reread')
            metadata, body = parse(raw.decode('utf-8'))
            # A task written by hand may hold neither: sync then derives the id from the path and counts
            # the revisions itself (3.36.0, #2091).
            revision = metadata.get('revision')
            if metadata.get('id') not in (None, id) or (revision is not None and type(revision) is not int) or (
                    (revision or 0) > expected_revision):
                raise RevisionConflict('source revision conflict')
            before = {field: metadata.get(field) for field in ('status', 'completion_contract', 'completion_criterion')}
            metadata.update(changes)
            # Triage and recency read this stamp, so a task that carries it must not keep its creation day.
            # A task without the key gets none. From AvenoxBeyin 3.35.0 (#2008), MIT License, Copyright (c) 2026 Avenox.
            if 'updated_at' in metadata and 'updated_at' not in changes:
                today = datetime.now().strftime('%Y-%m-%d')
                try:
                    # A timestamp of today says more than the day, and recency would rank the bare day below it.
                    _check_task_dates({'updated_at': metadata['updated_at']})
                    current = metadata['updated_at'][:10] >= today
                except ValueError:
                    current = False
                if not current:
                    metadata['updated_at'] = today
            metadata['revision'] = expected_revision + 1
            # The criterion is judged as it stood before completion, so neither it nor the
            # opt-in can arrive with the closing update. Compared exactly, as stored.
            if (metadata.get('completion_contract') == 'strict' and metadata.get('status') == 'done'
                    and before['status'] != 'done'):
                if before['completion_contract'] != 'strict':
                    raise ValueError('completion_contract cannot be set in the update that marks a strict task done; '
                                     'opt in with a separate update before closing it')
                if metadata.get('completion_criterion') != before['completion_criterion']:
                    raise ValueError('completion_criterion cannot change in the update that marks a strict task done; '
                                     'omit it or pass the stored value, or change it in a separate update first')
            # A task that never opted in keeps unrelated updates, even with a same-named legacy field.
            if metadata.get('completion_contract') is not None or COMPLETION_FIELDS & set(changes):
                issue = self._completion_issue(metadata, record['source'])
                if issue:
                    raise ValueError(issue)
                self._canonical_refs(metadata)
            self.store._validate(dict(metadata, id=id, source=record['source'], text=body))
            text = raw.decode('utf-8')
            intended = rewrite_header(text, body, metadata) + body
            self._intent(record['source'], record['source_sha256'], intended, 'task')
        result = self.sync()
        if self._write_blockers(result, record['source'], id):
            raise RevisionConflict('source projection conflict')
        with self.store._connect() as db:
            row = db.execute('SELECT payload FROM records WHERE id=?', (id,)).fetchone()
        if not row:
            raise RevisionConflict('task projection missing')
        result_record = json.loads(row[0])
        if result_record['revision'] != expected_revision + 1 or result_record['source_sha256'] != _hash(intended):
            raise RevisionConflict('task source changed before projection readback')
        self._record_redactions(redacted)
        return self._write_diagnostics(dict(result_record, redacted=redacted, secrets_redacted=redacted), result)

    def note_read(self, source):
        """A human Markdown source's text and byte SHA-256, for a later note_edit."""
        return note_read_source(self, source)

    def note_edit(self, request):
        """Targeted edits of a human source that still has the SHA-256 note_read gave."""
        result = note_apply_edits(self, request)
        if result.get('status') == 'written':
            try:
                from beyin_v3_companion import note_edit_limit_notice
                notice = note_edit_limit_notice(self.root, self.state, result['source'])
            except Exception:
                notice = ''  # An optional diagnostic cannot invalidate a verified write.
            if notice:
                result['hygiene_notice'] = notice
        return result

    def _refuse_id_in_use(self, db, source, record_id):
        """A new note must not take another record's id: sync quarantines every copy of an id. Only the
        index is asked; a row whose file is gone does not hold its id.
        From AvenoxBeyin 3.37.0, MIT License, Copyright (c) 2026 Avenox."""
        row = db.execute('SELECT m.source FROM records r LEFT JOIN markdown_sources m ON m.id=r.id '
                         'WHERE r.id=?', (record_id,)).fetchone()
        if row and (row[0] is None or (row[0] != source and (self.root / row[0]).is_file())):
            raise ValueError('record id already in use; edit that note or choose another id '
                             '(run sync first if its id was just changed)')

    def note_create(self, source, text, metadata=None):
        if not isinstance(text, str) or not text.strip() or (metadata is not None and not isinstance(metadata, dict)):
            raise ValueError('note text and metadata required')
        # Before the note lock and the journal intent: invalid text writes nothing.
        # The source name gets the same check in validate_source_name below.
        require_utf8_text(text, 'text')
        require_utf8_values(metadata, 'metadata')
        if text.lstrip().startswith('---'):
            raise ValueError('text must be body only; put frontmatter fields in metadata')
        validate_source_name(source)  # Before the journal intent: nothing is written.
        if not source.startswith(('notes/', 'knowledge/')) or not source.endswith('.md'):
            raise ValueError('new semantic notes belong under notes/ or knowledge/')
        source = as_on_disk(self.root, source)
        self._refuse_excluded(source)
        metadata = dict(metadata or {})
        for field in ('project', 'kind', 'status', 'updated_at'):
            if metadata.get(field) is None:
                metadata.pop(field, None)
            elif field in metadata and not isinstance(metadata[field], str):
                raise ValueError(field + ' must be a string')
        if 'id' in metadata and (not isinstance(metadata['id'], str) or not metadata['id'].strip()):
            raise ValueError('record id must be nonempty text')
        if 'facts' in metadata and not isinstance(metadata['facts'], dict):
            raise ValueError('facts must be an object')
        if 'revision' in metadata and (type(metadata['revision']) is not int or metadata['revision'] < 1):
            raise ValueError('positive revision required')
        # The note is written with the one lowercase key the readers expect (#963).
        metadata, problem = normalize_privacy_metadata(metadata)
        if problem is not None or metadata.get('visibility', 'internal') not in ('public', 'internal', 'private'):
            raise ValueError('invalid visibility')
        supersedes = metadata.get('supersedes', [])
        if isinstance(supersedes, str):
            supersedes = [supersedes]
        if not isinstance(supersedes, list) or not all(isinstance(value, str) for value in supersedes):
            raise ValueError('supersedes must contain record ids')
        if metadata.get('id') in supersedes:
            raise ValueError('record cannot supersede itself')
        if metadata.get('kind') == 'task':
            raise ValueError('use task-create for new tasks')
        if metadata.get('generated') or metadata.get('kind') == 'receipt':
            raise ValueError('managed note kinds require their dedicated command')
        text, redacted = self._protect(text)
        metadata, meta_redacted = self._protect_metadata(metadata)
        redacted += meta_redacted
        path = self._path(source)
        intended = render(metadata, text+'\n')
        # note-edit writers share this vault-local lock, even from clients with different state
        # roots. It is taken before the DB transaction, as the journal replay expects.
        with note_locked(self):
            with self.store._connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if path.exists():
                    raise ValueError('source exists; preserve and edit deliberately')
                if 'id' in metadata:
                    self._refuse_id_in_use(db, source, metadata['id'])
                self._intent(source, None, intended, 'note')
            result = self.sync()
            record_id = metadata.get('id', 'md-' + _hash(source)[:24])
            if self._source_issues(result, source, record_id):
                raise RevisionConflict('note requires projection review')
            with self.store._connect() as db:
                row = db.execute('SELECT payload FROM records WHERE id=?', (record_id,)).fetchone()
            if not row:
                raise RevisionConflict('created note missing from projection')
            record = json.loads(row[0])
            if record.get('source') != source or record.get('source_sha256') != _hash(intended) or path.read_bytes() != intended.encode('utf-8'):
                raise RevisionConflict('created note source readback mismatch')
        self._record_redactions(redacted)
        return {'status': 'succeeded', 'source': source, 'redacted': redacted,
                'secrets_redacted': redacted, 'warnings': result['warnings'],
                'conflicts': result['conflicts'],
                'source_sync': {'status': result['status'], 'warnings': result['warnings'],
                                'conflicts': result['conflicts']}}

    def task_create(self, source, text, metadata):
        if not isinstance(source, str) or not source.startswith('tasks/') or not source.endswith('.md'):
            raise ValueError('task-create source must be a tasks/ Markdown path')
        validate_source_name(source)  # Before the journal intent: nothing is written.
        source = as_on_disk(self.root, source)
        if not isinstance(text, str) or not text.strip() or not isinstance(metadata, dict):
            raise ValueError('task body and metadata required')
        # Same rule as note-create, before the journal intent.
        require_utf8_text(text, 'text')
        require_utf8_values(metadata, 'metadata')
        if text.lstrip().startswith('---'):
            raise ValueError('text must be body only; put frontmatter fields in metadata')
        self._refuse_excluded(source)
        allowed = {'id', 'title', 'kind', 'revision', 'status', 'owner', 'project', 'project_id', 'visibility', 'facts', 'next_action', 'priority', 'due_at', 'updated_at', 'created_at', 'completion_contract', 'completion_criterion', 'evidence_refs'}
        if set(metadata) - allowed:
            raise ValueError('unsupported task metadata')
        metadata = dict(metadata)
        now_date = datetime.now().strftime('%Y-%m-%d')  # the person's day: UTC gave the day before after midnight
        if 'updated_at' not in metadata:
            metadata['updated_at'] = now_date
        if 'created_at' not in metadata:
            metadata['created_at'] = metadata['updated_at']
        text, redacted = self._protect(text)
        if not isinstance(metadata.get('id'), str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}', metadata['id']):
            raise ValueError('stable task id required')
        if not isinstance(metadata.get('owner'), str) or not metadata['owner'].strip():
            raise ValueError('explicit task owner required')
        if metadata.get('status') not in TASK_STATUSES:
            raise ValueError('valid explicit task status required')
        _check_task_dates(metadata)
        if type(metadata.get('revision', 1)) is not int or metadata.get('revision', 1) != 1:
            raise ValueError('new task revision must be 1')
        if metadata.get('kind', 'task') != 'task':
            raise ValueError('task kind required')
        metadata, problem = normalize_privacy_metadata(metadata)  # `Private` is written as `private` (#963)
        if (problem is not None or not isinstance(metadata.get('facts', {}), dict)
                or metadata.get('visibility', 'internal') not in ('internal', 'public', 'private')):
            raise ValueError('invalid task facts or visibility')
        for field in ('title', 'project', 'next_action', 'updated_at', 'created_at'):
            if field in metadata and not isinstance(metadata[field], str):
                raise ValueError('task metadata text fields must be strings')
        # The folder identity the global bridge reports (sha256 of the project path, 24 hex);
        # never derived here from the display name, which two folders can share.
        if 'project_id' in metadata and not (isinstance(metadata['project_id'], str)
                                             and re.fullmatch(r'[0-9a-f]{24}', metadata['project_id'])):
            raise ValueError('project_id must be the 24-character project folder identity')
        metadata, meta_redacted = self._protect_metadata(metadata)
        redacted += meta_redacted
        metadata.update(kind='task', revision=1)
        issue = self._completion_issue(metadata, source)
        if issue:
            raise ValueError(issue)
        self._canonical_refs(metadata)
        path = self._path(source)
        intended = render(metadata, text+'\n')
        with self.store._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if path.exists() or db.execute('SELECT 1 FROM records WHERE id=?', (metadata['id'],)).fetchone():
                raise ValueError('task source or id exists; use task-update')
            self._intent(source, None, intended, 'task')
        result = self.sync()
        if self._source_issues(result, source, metadata['id']):
            raise RevisionConflict('task-create projection requires review')
        with self.store._connect() as db:
            row = db.execute('SELECT payload FROM records WHERE id=?', (metadata['id'],)).fetchone()
        if not row:
            raise RevisionConflict('created task missing from projection')
        record = json.loads(row[0])
        if any(record.get(key) != value for key, value in metadata.items()) or record['source_sha256'] != _hash(intended) or path.read_bytes() != intended.encode('utf-8'):
            raise RevisionConflict('created task metadata or source readback mismatch')
        self._record_redactions(redacted)
        return dict(record, redacted=redacted, secrets_redacted=redacted,
                    warnings=result['warnings'], conflicts=result['conflicts'],
                    source_sync={'status': result['status'], 'warnings': result['warnings'],
                                 'conflicts': result['conflicts']})

    def _links(self, links):
        """External results (a pull request, a published page) as plain http(s) URLs.

        Unlike refs they are not vault sources: nothing checks that they exist and they are never
        read. A URL with a user name, a password or a known secret pattern is refused, not rewritten,
        so the receipt never stores a half-hidden address. Unlike summaries this check does not wait
        for the opt-in secret filter: a token in a query string is the usual way a link leaks one.
        """
        if links is None:
            return []
        if not isinstance(links, list) or len(links) > MAX_RECEIPT_LINKS:
            raise ValueError(f'links must be a list of at most {MAX_RECEIPT_LINKS} URLs')
        kept = []
        for link in links:
            if not isinstance(link, str) or not _plain_link(link):
                raise ValueError('link must be an http(s) URL without spaces or credentials')
            import urllib.parse
            if redact_secrets(urllib.parse.unquote(link), self.state)[1]:
                raise ValueError('link contains a secret')
            if link not in kept:
                kept.append(link)
        return kept

    def receipt(self, event_id, summary, refs, harness, session=None, links=None):
        if not isinstance(event_id, str) or not event_id.strip() or not isinstance(summary, str) or not summary.strip():
            raise ValueError('event id and summary required')
        if harness not in HARNESSES + ('manual',) or not isinstance(refs, list) or not refs:
            raise ValueError('harness and refs required')
        # New summaries are stored with LF only, whatever the caller's platform typed.
        summary, redacted = self._protect(_receipt_lf(summary))
        refs = [self.store._source(ref) for ref in refs]
        links = self._links(links)
        source = 'receipts/' + _hash(event_id) + '.md'
        event = {'event_id': event_id, 'summary': summary, 'refs': refs, 'harness': harness, 'created_at': datetime.now(timezone.utc).isoformat()}
        if links:
            event['links'] = links
        if session is not None:
            if not isinstance(session, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', session):
                raise ValueError('invalid receipt session')
            event['session'] = session
        with self.store._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM receipts WHERE id=?', (event_id,)).fetchone()
            if not row and self._path(source).exists():
                # Local state was reset: adopt the on-disk receipt instead of reporting a false conflict.
                try:
                    old = self._receipt_event(source)
                except (ValueError, OSError, UnicodeError) as exc:
                    raise ReceiptConflict('receipt source manually changed') from exc
                db.execute('INSERT OR IGNORE INTO receipts VALUES (?,?)', (event_id, _json(old)))
                row = (_json(old),)
            if row:
                old = json.loads(row[0])
                if _receipt_lf(old['summary']) != summary or old['refs'] != refs or old.get('links', []) != links:
                    raise ReceiptConflict('event id collision')
                event = old
                summary = old['summary']  # A replay keeps the stored text, legacy CRLF included, and the first writer.
            # One renderer for the writer and the SessionStart check that compares a file with its index row.
            from beyin_v3_projections import render_receipt
            content = render_receipt({'event_id': event_id, 'harness': event['harness'], 'refs': refs, 'links': links,
                                      'created_at': event.get('created_at'), 'session': event.get('session'),
                                      'summary': summary})
            path = self._path(source)
            if path.exists():
                # Only line endings may differ (git autocrlf); metadata, spacing and real edits still conflict.
                if _receipt_lf(path.read_bytes()) != _receipt_lf(content.encode('utf-8')):
                    raise ReceiptConflict('receipt source manually changed')
            else:
                self._intent(source, None, content, 'receipt', event)
        result = self.sync()
        if self._write_blockers(result, source):
            raise ReceiptConflict('receipt projection conflict')
        if _receipt_lf(self._path(source, existing=True).read_bytes()) != _receipt_lf(content.encode('utf-8')):
            raise ReceiptConflict('receipt source changed before readback')
        self.store.submit_receipt(event_id, summary, refs, event['harness'], links=links)
        self._record_redactions(redacted)
        receipt_res = {'id': event_id, 'event_id': event_id, 'status': 'succeeded', 'source': source,
                       'redacted': redacted, 'secrets_redacted': redacted}
        return self._write_diagnostics(receipt_res, result)
