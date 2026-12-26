"""Cooperative, byte-preserving writes of human Markdown sources (stdlib only).

The persistent OS lock is vault-local: an MSIX AppData redirect can split even a
pinned state path between clients. Uncooperative editors do not take this lock.

From AvenoxBeyin 3.12.0 (#412), MIT License, Copyright (c) 2026 Avenox.
"""
from contextlib import contextmanager
import base64
import errno
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import uuid

LOCAL_DIRECTORY = '.beyin-note-write'
_HELD_LOCKS = threading.local()


class NoteConflict(Exception):
    pass


class NotePartialWrite(NoteConflict):
    """Replacement completed; the caller must not assume the source is unchanged."""
    def __init__(self, details, cause):
        super().__init__('source written but verification failed after replace (' +
                         type(cause).__name__ + '); reread source and run sync before retrying')
        self.write_occurred = True
        self.details = dict(details, write_occurred=True, cause=type(cause).__name__)


class Utf8InputError(UnicodeError):
    """Note or task input that is not standard UTF-8; raised before anything is written.

    A lone surrogate or a CESU-8 pair is refused, never repaired or replaced: a silent
    U+FFFD would change the user's text, and a surrogate in a path reaches the disk as
    a file name other clients cannot read. A UnicodeError (so also a ValueError): every
    handler that caught the bare codec error before still catches this one.
    """


_SURROGATE = re.compile('[\ud800-\udfff]')
_UTF8_ADVICE = '; nothing was written, send standard UTF-8 (lone surrogates and CESU-8 are refused)'


def _encoded_surrogate(raw, at, first, last):
    """The surrogate a three-byte ED.. sequence carries (CESU-8, WTF-8); 0 when there is none."""
    if (len(raw) >= at + 3 and raw[at] == 0xED and first <= raw[at + 1] <= last
            and 0x80 <= raw[at + 2] <= 0xBF):
        return 0xD000 | ((raw[at + 1] & 0x3F) << 6) | (raw[at + 2] & 0x3F)
    return 0


def _pair(high, low):
    return 0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00)


def _byte_problem(raw, start, where):
    high = _encoded_surrogate(raw, start, 0xA0, 0xAF)
    low = _encoded_surrogate(raw, start + 3, 0xB0, 0xBF) if high else 0
    if low:
        return 'CESU-8 encoded U+%X (surrogate pair U+%04X U+%04X) at %s' % (
            _pair(high, low), high, low, where)
    single = _encoded_surrogate(raw, start, 0xA0, 0xBF)
    if single:
        return 'encoded lone surrogate U+%04X at %s' % (single, where)
    return 'invalid UTF-8 sequence starting with byte 0x%02X at %s' % (raw[start], where)


def utf8_problem(raw, start):
    """Name the invalid UTF-8 at raw[start] (UnicodeDecodeError.start) for an error message."""
    return _byte_problem(raw, start, 'byte %d' % start)


def decode_utf8(raw, what='source'):
    """Strict UTF-8 decode of a stored note; the error names CESU-8 and lone surrogates."""
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise Utf8InputError(what + ' is not valid UTF-8: ' + utf8_problem(raw, exc.start) +
                             '; it was left unchanged, save it again as standard UTF-8') from exc


def require_utf8_text(value, what, *, allow_nul=False):
    """Refuse a str that holds surrogate code points or (unless allow_nul) a NUL; other types
    are the caller's business.

    A decoded str keeps a surrogate only where no character could be formed: JSON joins
    a valid \\ud83d\\ude00 escape pair into one character. A high/low pair left as two
    code points came from CESU-8 or UTF-16 units decoded one by one; POSIX argv and
    streams carry undecodable bytes as U+DC80..U+DCFF (surrogateescape).

    NUL (U+0000) is valid UTF-8 but no note text: an agent that writes "\\x003" for "03"
    leaves a character editors do not show, and git then takes the note for a binary file.
    Only an edit's old anchor may hold one, so a note that already has it can be repaired.
    From AvenoxBeyin 3.22.0 (#1306), MIT License, Copyright (c) 2026 Avenox.
    """
    if not isinstance(value, str):
        return value
    match = _SURROGATE.search(value)
    if match is None:
        nul = -1 if allow_nul else value.find('\x00')
        if nul != -1:
            raise ValueError(what + ' cannot contain NUL byte (U+0000 at character %d); nothing was written' % nul)
        return value
    at = match.start()
    where = 'character %d' % at
    first = ord(value[at])
    second = ord(value[at + 1]) if at + 1 < len(value) else 0
    if 0xD800 <= first <= 0xDBFF and 0xDC00 <= second <= 0xDFFF:
        problem = 'CESU-8/UTF-16 surrogate pair U+%04X U+%04X instead of U+%X at %s' % (
            first, second, _pair(first, second), where)
    else:
        problem = 'unpaired surrogate U+%04X at %s' % (first, where)
        if 0xDC80 <= first <= 0xDCFF:
            end = at
            while end < len(value) and 0xDC80 <= ord(value[end]) <= 0xDCFF:
                end += 1
            escaped = bytes(ord(char) - 0xDC00 for char in value[at:end])
            if _encoded_surrogate(escaped, 0, 0xA0, 0xBF):
                problem = _byte_problem(escaped, 0, where) + ' (undecodable input bytes)'
            else:
                problem += ' (undecodable input byte 0x%02X)' % escaped[0]
    raise Utf8InputError(what + ' is not valid UTF-8: ' + problem + _UTF8_ADVICE)


def require_utf8_values(value, what):
    """require_utf8_text over JSON-like data: dict keys and values, list items."""
    if isinstance(value, dict):
        for key, item in value.items():
            require_utf8_text(key, what + ' key')
            require_utf8_values(item, what + '.' + key if isinstance(key, str) else what)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            require_utf8_values(item, '%s[%d]' % (what, index))
    else:
        require_utf8_text(value, what)
    return value


def _require_request_text(request):
    require_utf8_text(request.get('content'), 'content')
    edits = request.get('edits')
    if isinstance(edits, list):
        for index, edit in enumerate(edits):
            if isinstance(edit, dict):
                for key in ('old', 'new'):
                    require_utf8_text(edit.get(key), 'edits[%d].%s' % (index, key), allow_nul=(key == 'old'))


def _unlinked(path):
    """Also reject junctions on Python 3.11, which has no Path.is_junction()."""
    from beyin_v3 import is_link
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    if is_link(info):
        raise ValueError('symlink or junction path rejected')


# Superscript digits count too: Windows opens COM\u00b9 and LPT\u00b2 as ports.
_DEVICE_DIGITS = '1-9\u00b9\u00b2\u00b3'
_DEVICE_NAME = re.compile(r'(?i)(?:con|prn|aux|nul|conin\$|conout\$|com[%s]|lpt[%s])(?:\..*)?'
                          % (_DEVICE_DIGITS, _DEVICE_DIGITS))
_LEGACY_DEVICE_NAME = re.compile(r'(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?')


def _windows_device(part):
    # Windows drops trailing dots and spaces before the extension: "con .md" is CON.
    stem, dot, rest = part.partition('.')
    return _DEVICE_NAME.fullmatch(stem.rstrip(' .') + dot + rest) is not None


def _source_name(source, *, creating):
    """The name rules every note path shares; creating adds the stricter portable set.

    A new note or task must open on every client of a synced vault (Windows, macOS,
    Linux). Reading and editing an existing note keeps the looser set, so a file
    already named knowledge/Neden?.md on macOS or Linux stays readable and editable.
    """
    if (not isinstance(source, str) or not source or '\\' in source or ':' in source or
            (creating and any(ord(char) < 32 or ord(char) == 127 or char in '<>"|?*'
                              for char in source))):
        raise ValueError('use a vault-relative Markdown path with / separators')
    # A surrogate reaches the filesystem as a raw CESU-8 byte name (POSIX) or an
    # unpaired UTF-16 name (Windows): a file no other client can read back.
    require_utf8_text(source, 'source')
    parts = source.split('/')
    if any(not part or part in ('.', '..') or part.startswith('.') or
           part.endswith((' ', '.')) for part in parts):
        raise ValueError('only visible vault-relative sources are supported')
    # Windows trims trailing dots/spaces and treats these names as device paths.
    device = _windows_device if creating else _LEGACY_DEVICE_NAME.fullmatch
    if any(device(part) for part in parts):
        raise ValueError('device paths are not sources')
    return parts


def validate_source_name(source):
    """Refuse a name Windows cannot hold before note-create or task-create journals it.

    On Linux CON.md or a.md:akis.md is an ordinary file; written there, it is synced
    to a Windows client where it cannot be checked out or opens a device instead.
    """
    _source_name(source, creating=True)


def _checked_source(engine, source):
    from beyin_v3_sync import EXCLUDED_DIRS, EXCLUDED_FILES
    parts = _source_name(source, creating=False)
    folded = [part.casefold() for part in parts]
    if Path(source).suffix.lower() != '.md':
        raise ValueError('only Markdown sources are supported')
    if (folded[0] in ('tasks', 'receipts') or
            folded[:2] in (['daily', 'v3'], ['knowledge', 'v3'])):
        raise ValueError('managed source; use the dedicated V3 command')
    if (folded[-1] in EXCLUDED_FILES or folded[-1].startswith('setup-') or
            any(part in EXCLUDED_DIRS for part in folded[:-1])):
        raise ValueError('configuration or excluded source rejected')
    engine._refuse_excluded(source)
    path = engine._path(source)
    # Sync follows a junction that stays inside the vault; a cooperative writer is stricter
    # and never writes through any link or junction between the vault and the note.
    cursor = path
    while cursor != engine.root and cursor != cursor.parent:
        _unlinked(cursor)
        cursor = cursor.parent
    return path


def source_path(engine, source):
    """Use the directory entry spelling, including case and Windows short aliases.

    A casefolded SQL lookup would conflate distinct files on a case-sensitive
    volume. Match actual filesystem identity, preferring an exact entry name,
    and recheck the stored path so an 8.3 alias cannot bypass source exclusions.
    """
    path = _checked_source(engine, source)
    cursor = engine.root
    for part in path.relative_to(engine.root).parts:
        candidate = cursor / part
        _unlinked(candidate)
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            cursor = candidate
            continue
        with os.scandir(cursor) as entries:
            children = list(entries)
        exact = next((entry for entry in children if entry.name == part), None)
        if exact is not None:
            cursor = cursor / exact.name
            continue
        # DirEntry.stat reports zero st_ino/st_dev on Windows; use lstat for
        # both identities instead of its cached FindFirstFile attributes.
        matches = [entry.name for entry in children
                   if os.path.samestat(info, (cursor / entry.name).lstat())]
        if len(matches) != 1:
            raise ValueError('ambiguous source alias; use the stored path spelling')
        cursor = cursor / matches[0]
    return _checked_source(engine, cursor.relative_to(engine.root).as_posix())


def _fsync_parent(path):
    # Windows does not expose directory fsync through this API. On POSIX, a
    # failed fsync must report a committed but unverified write, not success.
    if os.name != 'nt':
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def _human(text):
    from beyin_v3_sync import parse
    metadata, _ = parse(text)
    if (str(metadata.get('kind', '')).casefold() in ('task', 'receipt', 'receipt-index')
            or metadata.get('generated')):
        raise ValueError('managed source; use the dedicated V3 command')


def _refuse_tracked_view(engine, source):
    # A generated flat daily can lose its frontmatter during an external edit.
    # Current ownership rows still make it a managed view. Use the canonical
    # source, not a filename pattern or historical provenance of a retired view.
    with engine.store._connect() as db:
        # #411 keeps flat ownership outside the table understood by older engines.
        # Check both schemas so either PR can be installed independently.
        for table in ('receipt_views', 'receipt_flat_views'):
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if exists and db.execute(f'SELECT 1 FROM {table} WHERE path=?', (source,)).fetchone():
                raise ValueError('managed source; use the dedicated V3 command')


def _bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


@contextmanager
def locked(engine, timeout=15):
    # Recovery can run inside note-create/note-edit's sync. Reuse only this
    # thread's lock; a forked child and other threads still need their own OS lock.
    held = getattr(_HELD_LOCKS, 'held', None)
    if held is None:
        held = _HELD_LOCKS.held = {}
    key = (os.getpid(), os.path.normcase(str(engine.root)))
    if key in held:
        yield held[key]
        return
    folder = engine.root / LOCAL_DIRECTORY
    _unlinked(folder)
    folder.mkdir(exist_ok=True, mode=0o700)
    # Also protects existing installs whose top-level .gitignore is user-owned.
    ignore = folder / '.gitignore'
    _unlinked(ignore)
    try:
        with ignore.open('x', encoding='utf-8') as out:
            out.write('*\n')
    except FileExistsError:
        pass
    lock = folder / 'writer.lock'
    _unlinked(lock)
    with lock.open('a+b') as handle:
        # Windows can lock byte zero beyond EOF. Do not write a sentinel before
        # acquisition: another handle may already own that byte of an empty file.
        deadline = time.monotonic() + timeout
        while True:
            try:
                handle.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise NoteConflict('writer busy; reread the source and retry') from exc
                time.sleep(0.05)
        try:
            held[key] = folder
            try:
                yield folder
            finally:
                held.pop(key, None)
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read(engine, source):
    from beyin_v3_sync import _hash
    source_path(engine, source)
    with locked(engine):
        path = source_path(engine, source)
        source = path.relative_to(engine.root).as_posix()
        _refuse_tracked_view(engine, source)
        raw = _bytes(path)
        text = decode_utf8(raw) if raw is not None else None
        if text is not None:
            _human(text)
    return {'source': source, 'sha256': _hash(raw) if raw is not None else None,
            'content': text}


def apply(engine, request):
    committed = {}
    try:
        return _apply(engine, request, committed)
    except Exception as exc:
        # Includes cleanup, path checks, directory fsync, sync, DB readback,
        # diagnostics and lock release. Every exception after replace is explicit.
        if committed:
            raise NotePartialWrite(committed, exc) from exc
        raise


# A line break in an edit anchor: a whole CRLF pair or a bare LF, never the LF half of a pair.
# From AvenoxBeyin 3.19.0 (#951, #978), MIT License, Copyright (c) 2026 Avenox.
_ANCHOR_LINE_BREAK = r'(?:\r\n|(?<!\r)\n)'


def _anchor_matches(text, old, crlf):
    """(start, end) of every occurrence of old in text, overlapping ones included.

    crlf says whether the note had CRLF endings before the request, read once per request, so
    an edit that brings a CRLF into an LF note cannot change how later edits match. A note
    without CRLF keeps the exact byte search. In a note with CRLF endings (Windows editors) a
    line break in old matches either ending, so an agent's LF anchor finds CRLF and mixed lines,
    and every spelling counts towards 'exactly once' instead of the first one found winning.
    """
    if old == text:
        # The whole note occurs once at 0 in either mode; the lookahead scan below would
        # grow with the square of a long repetitive note.
        return [(0, len(text))]
    if not crlf or '\n' not in old:
        found, start = [], text.find(old)
        while start >= 0:
            found.append((start, start + len(old)))
            start = text.find(old, start + 1)
        return found
    pattern = _ANCHOR_LINE_BREAK.join(re.escape(piece) for piece in re.split(r'\r?\n', old))
    return [(match.start(), match.start() + len(match.group(1)))
            for match in re.finditer('(?=(%s))' % pattern, text)]


def _header_secret(engine, before, text):
    """Whether an edit writes a secret that only its property's name tells, such as a list under `parola:`;
    the text scan cannot see it. One the header held before is no reason to refuse.
    After AvenoxBeyin 3.38.0, MIT License, Copyright (c) 2026 Avenox."""
    from beyin_v3_sync import parse

    def leaves(value):
        items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else None
        return [value] if items is None else [leaf for item in items for leaf in leaves(item)]

    def named(content):
        try:
            fields = parse(content)[0]
        except ValueError:
            return set()  # sync names the unreadable header
        return {word for value, shown in zip(leaves(fields), leaves(engine._protect_metadata(fields)[0])) if value != shown
                for word in set(value.split()) - set(shown.split())}
    after = named(text)
    return bool(after and after - named(before))


def _apply(engine, request, committed):
    from beyin_v3_sync import _hash, _safe_replace, publish_new
    if not isinstance(request, dict):
        raise ValueError('note-edit request must be an object')
    source = request.get('source')
    source_path(engine, source)
    if 'expected_sha256' not in request:
        raise ValueError('expected_sha256 is required; use note-read first')
    expected = request['expected_sha256']
    if expected is not None and (not isinstance(expected, str) or
                                 not re.fullmatch('[0-9a-f]{64}', expected)):
        raise ValueError('expected_sha256 must be a SHA-256 hex digest or null')
    _require_request_text(request)  # Before the lock: invalid text touches nothing at all.
    with locked(engine) as folder:
        path = source_path(engine, source)  # Revalidate after waiting for the lock.
        source = path.relative_to(engine.root).as_posix()
        _refuse_tracked_view(engine, source)
        raw = _bytes(path)
        actual = _hash(raw) if raw is not None else None
        if actual != expected:
            raise NoteConflict('source changed; note-read again and rebuild the targeted edits')
        if raw is None:
            # A missing note is created here: the same portable name rule as note-create.
            validate_source_name(source)
            if 'edits' in request or not isinstance(request.get('content'), str):
                raise ValueError('new source requires content and expected_sha256:null')
            text = request['content']
        else:
            if 'content' in request or not isinstance(request.get('edits'), list) or not request['edits']:
                raise ValueError('existing source requires nonempty targeted edits, not content')
            text = decode_utf8(raw)
            _human(text)
            # Any CRLF makes new edit text CRLF, so a note mixed by an older LF edit heals instead
            # of mixing further; a note without CRLF keeps exact bytes. The endings are read once,
            # from the note before this request: how anchors match and how new text is written
            # both follow that one reading.
            crlf = '\r\n' in text
            for edit in request['edits']:
                if not isinstance(edit, dict):
                    raise ValueError('each edit must be an object')
                old, new = edit.get('old'), edit.get('new')
                if not isinstance(old, str) or not old or not isinstance(new, str):
                    raise ValueError('each edit requires nonempty old and string new')
                matches = _anchor_matches(text, old, crlf)
                if not matches:
                    raise NoteConflict('edit anchor not found; must occur exactly once')
                if len(matches) > 1:
                    raise NoteConflict(f'edit anchor occurs {len(matches)} times; must occur exactly once')
                if new != old:  # An exact no-op leaves the matched bytes, line endings included.
                    start, end = matches[0]
                    # A replacement of the whole note states its exact bytes; only a partial
                    # edit takes the note's line endings.
                    if crlf and (start, end) != (0, len(text)):
                        new = new.replace('\r\n', '\n').replace('\n', '\r\n')
                    text = text[:start] + new + text[end:]
        _human(text)  # Do not create a managed source or convert a human note into one.
        updated = text.encode('utf-8')  # Keeps BOM and untouched CRLF bytes exactly.
        if updated == raw:
            return {'status': 'unchanged', 'source': source, 'sha256': actual}
        # Preserve the exact requested bytes. With the opt-in filter enabled,
        # reject a secret-bearing result instead of silently rewriting its anchors.
        if engine._protect(text)[1] or _header_secret(engine, decode_utf8(raw or b''), text):
            raise ValueError('secret_filter rejected note-edit content; remove secrets before retrying')
        if raw is None:
            from beyin_v3_sync import parse
            try:
                record_id = parse(text)[0].get('id')
            except ValueError:
                record_id = None  # sync names the unreadable header
            if isinstance(record_id, str):
                with engine.store._connect() as db:
                    engine._refuse_id_in_use(db, source, record_id)
        backup = None
        if raw is not None:
            backups = folder / 'backups'
            _unlinked(backups)
            backups.mkdir(exist_ok=True, mode=0o700)
            backup = backups / (uuid.uuid4().hex + '.json')
            with backup.open('x', encoding='utf-8', newline='') as out:
                json.dump({'source': source, 'sha256': actual,
                           'bytes_base64': base64.b64encode(raw).decode('ascii')}, out)
                out.flush()
                os.fsync(out.fileno())
        path.parent.mkdir(parents=True, exist_ok=True)
        path = source_path(engine, source)
        fd, temporary = tempfile.mkstemp(prefix='.beyin-note-', suffix='.tmp', dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as out:
                out.write(updated)
                out.flush()
                os.fsync(out.fileno())
            path = source_path(engine, source)
            _refuse_tracked_view(engine, path.relative_to(engine.root).as_posix())
            def unchanged():
                if _bytes(path) != raw:
                    raise NoteConflict('external edit detected before replace; source preserved')
            unchanged()
            details = {'source': source, 'written_sha256': _hash(updated),
                       'backup': backup.relative_to(engine.root).as_posix() if backup else None}
            if raw is None:
                try:
                    publish_new(temporary, path)
                except FileExistsError as exc:
                    raise NoteConflict('external edit detected before replace; source preserved') from exc
            else:
                _safe_replace(temporary, path, unchanged)  # looks again after a wait for a held file
            committed.update(details)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        _fsync_parent(path)
        if _bytes(source_path(engine, source)) != updated:
            raise NoteConflict('external edit detected after replace; reread source')
        # Keep the lock through indexing so another participating writer cannot
        # change this source between the write and projection readback.
        result = engine.sync()
        with engine.store._connect() as db:
            row = db.execute('SELECT r.payload FROM records r JOIN markdown_sources m ON r.id=m.id '
                             'WHERE m.source=?', (source,)).fetchone()
        if (engine._source_issues(result, source) or not row or
                json.loads(row[0]).get('source_sha256') != _hash(updated) or
                _bytes(source_path(engine, source)) != updated):
            raise NoteConflict('source written but index readback failed; reread and run sync')
    return engine._write_diagnostics(
        {'status': 'written', 'source': source, 'sha256': _hash(updated),
         'backup': backup.relative_to(engine.root).as_posix() if backup else None}, result)
