"""Triage and digestion routines: inbox scanning, stale tasks, and weekly knowledge digest."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time

# Required: a fallback here once turned a failed import into an empty, healthy-looking inbox
# report. The import error now reaches the caller. From AvenoxBeyin 3.22.0 (#1292),
# MIT License, Copyright (c) 2026 Avenox.
from beyin_v3_hygiene import (
    fold,
    sensitive_excluded,
    companion_names,
    INBOX_WORDS,
    EXTENDED_TERMINAL_STATUSES,
    _inbox_folder,
    CODE_DIRS,
    inbox_report,
    read_head,
    read_inbox_settings,
)

DATE_PATTERN = re.compile(r'(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?')
FENCE_OPEN = re.compile(r' {0,3}(`{3,}|~{3,})')
ERROR_CODES = frozenset(('PermissionError', 'FileNotFoundError', 'NotADirectoryError', 'IsADirectoryError',
                         'OSError', 'UnicodeDecodeError', 'ValueError', 'TypeError', 'RuntimeError',
                         'ImportError', 'RecursionError', 'not_found'))


def _live_lines(lines):
    """Lines outside fenced code blocks: a fenced example (`status: done`, `### Topic`) is not live.

    A fence opens with three or more backticks or tildes indented at most three spaces (a backtick
    opener has no backtick in its info string) and closes only on a run of the same character at
    least as long, followed by nothing but whitespace. An unclosed fence runs to the end.
    """
    fence = None
    for line in lines:
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}[ \t]*\r?', line):
                fence = None
            continue
        opened = FENCE_OPEN.match(line)
        if opened and not (opened[1][0] == '`' and '`' in line[opened.end():]):
            fence = opened[1]
            continue
        yield line


def _heading_title(lines, level=6):
    """Text of the first heading down to `level` in body lines, '' without one.

    #etiket is an Obsidian tag, not a heading: a heading has a space after its #s. A comment in a
    code block (fenced, or indented by four spaces or a tab) is not one either, and closing #s are
    not part of the title. From AvenoxBeyin 3.30.0 (#1691), MIT License, Copyright (c) 2026 Avenox.
    """
    from beyin_v3_passage import _heading
    for line in _live_lines(lines):
        heading = _heading(line)
        if heading and heading[0] <= level and heading[1]:
            return heading[1]
    return ''


def _body_lines(text):
    """The lines under the frontmatter; all of them without one, or when it does not end."""
    lines = text.splitlines()
    if lines and lines[0].strip() == '---':
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
        if end is not None:
            return lines[end + 1:]
    return lines


def _flat_value(value):
    """A one-line YAML value as text, read as sync reads it; None when sync would reject it.

    `title: C# notları` keeps its # (a comment needs a space before it), and a quoted value may
    hold the other quote or a #. From AvenoxBeyin 3.21.0, MIT License, Copyright (c) 2026 Avenox.
    """
    from beyin_v3_sync import _parse_yaml_value
    if not value.strip():
        return ''
    try:
        parsed = _parse_yaml_value(value)
    except (ValueError, RecursionError):
        return None
    if isinstance(parsed, str):
        return parsed
    if parsed is None or isinstance(parsed, (list, dict)):
        return None
    # Numbers and booleans keep their written text: `trusted: false` stays 'false'.
    return re.split(r'(?:^|\s)#', value, maxsplit=1)[0].strip()


def _error_code(value):
    """Only a diagnostic code leaves a scan, never exception text or a source path."""
    return value if value in ERROR_CODES else 'scan_error'


def _is_safe_file(path: Path) -> bool:
    name = path.name
    if name.startswith('.') or name.endswith('~') or name == '.gitkeep':
        return False
    return path.is_file() and not path.is_symlink()


def _front_values(text: str, keys: tuple[str, ...], fold_values: bool = True) -> dict[str, str]:
    """Frontmatter values for given keys from JSON or flat YAML."""
    text = text.lstrip('\ufeff')  # Notepad's UTF-8 BOM; sync's parser strips it before the --- line too
    if not text.startswith('---'):
        return {}
    lines = text.splitlines()
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
    if end is None:
        return {}
    header = '\n'.join(lines[1:end]).strip()
    if header.startswith('{'):
        try:
            data = json.loads(header)
            if isinstance(data, dict):
                return {k: (fold(str(data[k])).strip() if fold_values else str(data[k]).strip())
                        for k in keys if k in data and data[k] is not None}
        except Exception:
            return {}
    found = {}
    for line in lines[1:end]:
        m = re.fullmatch(r'([^\W\d][\w-]*):[ \t]*(.*)', line.rstrip())
        if m and m[1] in keys and m[1] not in found:
            value = _flat_value(m[2])
            if value is not None:
                found[m[1]] = fold(value).strip() if fold_values else value.strip()
    return found


def _parse_timestamp(val: str) -> float | None:
    """Parse a date or timestamp.

    Date-only strings (e.g. 2026-10-12) evaluate against the local calendar day,
    matching recap (#229). Timestamps with time use UTC unless offset specified.
    Also accepts Turkish calendar formats (DD.MM.YYYY, DD/MM/YYYY, DD-MM-YYYY).
    """
    if not val or not isinstance(val, str):
        return None
    val_str = val.strip()
    # +0300 (`date +%FT%T%z`, Templater's ZZ) is an offset as much as +03:00. An invalid one
    # (+0360, +03:60) leaves the task undated here, before the legacy day-month-year search can
    # read a fragment such as "17.09-1260" as a date. From AvenoxBeyin 3.22.0 (#1287),
    # MIT License, Copyright (c) 2026 Avenox.
    iso_match = re.fullmatch(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?'
                             r'(?:Z|([+-]\d{2}:?\d{2}))?', val_str)
    if iso_match:
        offset = iso_match[1]
        if offset is not None and not re.fullmatch(r'[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9]', offset):
            return None
        try:
            dt = datetime.fromisoformat(val_str.replace('Z', '+00:00'))
            return dt.replace(tzinfo=timezone.utc).timestamp() if dt.tzinfo is None else dt.timestamp()
        except ValueError:
            return None
    match = DATE_PATTERN.fullmatch(val_str)
    if not match:
        m_tr = re.search(r'(\d{2})[-/. ](\d{2})[-/. ](\d{4})', val_str)
        if m_tr:
            d, m, y = int(m_tr[1]), int(m_tr[2]), int(m_tr[3])
            try:
                return datetime(y, m, d).timestamp()
            except (ValueError, OverflowError, OSError):
                return None
        m_slash = re.search(r'(\d{4})/(\d{2})/(\d{2})', val_str)
        if m_slash:
            y, m, d = int(m_slash[1]), int(m_slash[2]), int(m_slash[3])
            try:
                return datetime(y, m, d).timestamp()
            except (ValueError, OverflowError, OSError):
                return None
        return None

    year, month, day = int(match[1]), int(match[2]), int(match[3])
    has_time = bool(match[4])
    hour = int(match[4]) if match[4] else 0
    minute = int(match[5]) if match[5] else 0
    second = int(match[6]) if match[6] else 0
    try:
        if has_time:
            dt = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
            return dt.timestamp()
        else:
            # Naive datetime evaluates to start of local calendar day (#229 compatibility)
            dt = datetime(year, month, day)
            return dt.timestamp()
    except (ValueError, OverflowError, OSError):
        # Windows has no local timestamp before 1970 (1900-01-01): an undated task, not a failed
        # scan. From AvenoxBeyin 3.23.0 (#1378), MIT License, Copyright (c) 2026 Avenox.
        return None


def _note_frontmatter_timestamp(path: Path, front_keys: tuple[str, ...], onerror=None) -> float | None:
    """Timestamp from frontmatter keys, prioritizing explicit metadata for sync immunity."""
    try:
        with path.open(encoding='utf-8', errors='replace') as handle:
            head = read_head(handle) or ''
        values = _front_values(head, front_keys, fold_values=False)
        for k in front_keys:
            raw = values.get(k)
            if raw:
                ts = _parse_timestamp(raw)
                if ts is not None:
                    return ts
    except OSError as exc:
        if onerror is not None:
            onerror(exc)
    except Exception:
        pass
    return None


def _note_age_days(path: Path, now: float, front_keys: tuple[str, ...]) -> float:
    """Age of a note in days, prioritized by frontmatter date keys for sync immunity,

    falling back to file mtime if no valid frontmatter date is present (used for knowledge notes/outcomes).
    """
    ts = _note_frontmatter_timestamp(path, front_keys)
    if ts is not None:
        return max(0.0, (now - ts) / 86400.0)

    try:
        mtime = path.stat().st_mtime
    except OSError:
        return 0.0

    return max(0.0, (now - mtime) / 86400.0)


def _path_key(path: Path) -> tuple:
    """Canonical identifier for a filesystem path across case-insensitive and symlinked systems."""
    try:
        resolved = Path(path).resolve()
        st = resolved.stat()
        return (st.st_dev, st.st_ino, str(resolved).lower())
    except OSError:
        try:
            return (str(Path(path).resolve()).lower(),)
        except OSError:
            return (str(path).lower(),)


def _find_top_matching_dirs(vault: Path, matcher, extra_exact: tuple[str, ...] = (), onerror=None) -> list[Path]:
    vault = Path(vault).resolve()
    matched = []
    seen = set()
    try:
        entries = sorted(vault.iterdir())
    except OSError as exc:
        if onerror is not None:
            onerror(exc)
        return []

    for entry in entries:
        if not entry.is_dir() or entry.is_symlink():
            continue
        name = entry.name
        if name.startswith('.') or sensitive_excluded(name) or name in CODE_DIRS:
            continue
        folded = fold(name)
        if matcher(name, folded) or folded in extra_exact:
            try:
                resolved = entry.resolve()
                key = _path_key(resolved)
                if key not in seen:
                    seen.add(key)
                    matched.append(resolved)
            except OSError:
                pass
    return matched


def _inbox_unavailable(reason, error=None):
    report = {'count': 0, 'oldest_days': None, 'attention': True, 'folders': [],
              'status': 'unavailable', 'reason': reason}
    if error is not None:
        report['error'] = _error_code(error)
    return report


def scan_inbox(vault: Path, now: float, state: Path | None = None) -> dict:
    """Scan inbox items using the unified hygiene inbox report (#253).

    Respects user-configured --inbox-folder / inbox-report.json settings and
    index-excluded lists (#275). Only counts Markdown capture notes, ignoring
    configuration or asset files (such as web clipper JSONs).
    """
    vault = Path(vault).resolve()
    folders = None
    if state is not None:
        try:
            cfg, valid = read_inbox_settings(state)
        except Exception as exc:
            return _inbox_unavailable('inbox_settings_unreadable', type(exc).__name__)
        if not valid:  # a damaged list must not silently become auto-discovery
            return _inbox_unavailable('inbox_settings_invalid')
        if cfg.get('folders'):
            folders = cfg['folders']

    try:
        rep = inbox_report(vault, state=state, now=now, folders=folders)
        folder_rows = rep.get('folders', [])
        total_notes = sum(f.get('notes', 0) for f in folder_rows)
        oldest_days = None
        for f in folder_rows:
            od = f.get('oldest_days')
            if od is not None:
                if oldest_days is None or od > oldest_days:
                    oldest_days = od

        result = {
            'count': total_notes,
            'oldest_days': oldest_days,
            'attention': rep.get('attention', False),
            'folders': folder_rows,
        }
        if rep.get('error') or any('error' in row for row in folder_rows):
            result.update(status='partial' if folder_rows else 'unavailable',
                          reason='inbox_scan_failed', attention=True)
            if rep.get('error'):
                result['error'] = _error_code(rep['error'])
            result['folders'] = [dict(row, error=_error_code(row['error'])) if 'error' in row else row
                                 for row in folder_rows]
        return result
    except Exception as exc:
        return _inbox_unavailable('inbox_scan_failed', type(exc).__name__)


def _scan_keys(vault, state):
    if state is None:
        return frozenset()
    from beyin_v3_index import exclusions
    return exclusions(state, vault)[0]


def _head_private(head):
    """Whether a note's opening frontmatter keeps it private, by the rule sync applies (#963).

    `Visibility: Private`, `private: true`, `gizli: evet`, `özel: true` and `tags: [gizli]` count,
    and a visibility other than public or internal does too. Read without the sync engine.
    """
    try:
        from beyin_v3 import header_marks_private, nested_gate, normalize_privacy_metadata
    except ImportError:
        return True  # without the rule nothing is shown
    if not head.startswith('---'):
        return False
    lines = head.splitlines()
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
    if end is None:
        return False  # no frontmatter: read_head reads on to its end where there is one
    header = '\n'.join(lines[1:end]).strip()
    if header.startswith('{'):
        pairs = []  # the outermost object closes last: its keys as written, one written twice kept twice

        def keep(found):
            pairs[:] = found
            return dict(found)
        try:
            data = json.loads(header, object_pairs_hook=keep)
        except ValueError:
            return True  # who may see it is not known, as on the phone
        return (not isinstance(data, dict) or nested_gate(data) is not None or
                normalize_privacy_metadata(data, pairs)[0].get('visibility', 'internal') not in ('public', 'internal'))
    return header_marks_private(lines[1:end])


def _scan_allowed(path, vault, excluded, onerror=None):
    from beyin_v3_index import dir_key
    try:
        parts = path.relative_to(vault).parts[:-1]
        if any(sensitive_excluded(part) or dir_key(part) in excluded for part in parts):
            return False
        if not _is_safe_file(path):
            return False
        # utf-8-sig: a BOM (Notepad) before `---` hid `visibility: private`, and the note was listed.
        with path.open(encoding='utf-8-sig', errors='replace') as handle:
            head = read_head(handle)
        if head is None:
            return False
        values = _front_values(head, ('trust', 'trusted'))
        return (not _head_private(head) and values.get('trust') != 'untrusted' and values.get('trusted') != 'false')
    except OSError as exc:
        if onerror is not None:
            onerror(exc)
        return False
    except ValueError:
        return False


def scan_stale_tasks(vault: Path, now: float, stale_days: int = 14, state: Path | None = None) -> dict:
    """Scan open tasks for inactivity.

    Follows core sync invariant (beyin_v3.py:637-639: 'file mtime is not a date:
    synced vaults rewrite it'). Tasks without frontmatter date are listed as
    undated (age_days: None) rather than inventing an age from file mtime.
    Open tasks include active, waiting, and blocked tasks.
    """
    vault = Path(vault).resolve()
    excluded = _scan_keys(vault, state)
    open_tasks = []
    stale_tasks = []
    undated_tasks = []
    seen_dirs = set()
    task_folders = []
    seen_files = set()
    # Only exception class names leave this scan: a source name or a raw filesystem
    # message may carry private information.
    errors = []

    def scan_error(exc):
        errors.append(type(exc).__name__)

    def is_task_dir(name: str, folded: str) -> bool:
        return 'task' in folded or 'gorev' in folded

    for folder in _find_top_matching_dirs(vault, is_task_dir, extra_exact=('tasks', '500-tasks', 'gorevler'),
                                          onerror=scan_error):
        try:
            res = folder.resolve()
            key = _path_key(res)
            if key not in seen_dirs:
                seen_dirs.add(key)
                task_folders.append(res)
        except OSError:
            pass

    for starter in ('tasks', '500-Tasks', 'Görevler', '✅ 500-Tasks'):
        f = vault / starter
        if f.is_dir() and not f.is_symlink():
            try:
                res = f.resolve()
                key = _path_key(res)
                if key not in seen_dirs:
                    seen_dirs.add(key)
                    task_folders.append(res)
            except OSError:
                pass

    for folder in task_folders:
        for root, dirs, files in os.walk(folder, onerror=scan_error):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in CODE_DIRS
                       and not sensitive_excluded(d) and not (Path(root) / d).is_symlink()]
            for f in files:
                file_path = Path(root) / f
                if file_path.suffix.lower() != '.md' or not _scan_allowed(file_path, vault, excluded,
                                                                          onerror=scan_error):
                    continue

                f_key = _path_key(file_path)
                if f_key in seen_files:
                    continue
                seen_files.add(f_key)

                try:
                    text = file_path.read_text(encoding='utf-8-sig', errors='replace')
                except OSError as exc:
                    scan_error(exc)
                    continue
                # A fenced example (`status: done`, `# Heading`) is not the task's own status or title,
                # nor is a line indented by four spaces or a tab: an indented code example, also under a
                # list item or a paragraph line, where Markdown would not call it code but reading it
                # would let an example close a live task. Frontmatter (a `# yaml comment`) is not body.
                # From AvenoxBeyin 3.22.1 (#1369), MIT License, Copyright (c) 2026 Avenox.
                lines = _body_lines(text)
                live_lines = [line.strip() for line in _live_lines(lines)
                              if not re.match(r'^(?: {4}| {0,3}\t)', line)]

                status_val = _front_values(text, ('status', 'durum'), fold_values=True)
                status = status_val.get('status') or status_val.get('durum') or 'open'
                if not status:
                    status = 'open'

                # Check markdown content for status / checkboxes if not terminal from frontmatter
                if status not in EXTENDED_TERMINAL_STATUSES:
                    for line in live_lines:
                        m = re.match(r'(?i)^status:\s*([a-zA-Z_-]+)', line)
                        if m:
                            st = m.group(1).lower()
                            if st in EXTENDED_TERMINAL_STATUSES:
                                status = st
                                break

                if status in EXTENDED_TERMINAL_STATUSES:
                    continue

                # Title
                raw_title_val = _front_values(text, ('title', 'baslik'), fold_values=False)
                title = raw_title_val.get('title') or raw_title_val.get('baslik') or ''
                if not title:
                    title = _heading_title(lines)
                if not title:
                    title = Path(f).stem

                # Date priority: frontmatter ONLY (sync immunity).
                # Follow core invariant (beyin_v3.py:639): "file mtime is not a date: synced vaults rewrite it".
                errors_before = len(errors)
                ts = _note_frontmatter_timestamp(
                    file_path,
                    ('updated_at', 'updated', 'modified', 'last_modified', 'date_modified', 'created_at', 'created', 'date', 'tarih'),
                    onerror=scan_error,
                )
                if len(errors) != errors_before:
                    continue

                try:
                    rel = file_path.relative_to(vault).as_posix()
                except ValueError:
                    rel = str(file_path)

                if ts is None:
                    # Date unknown; do not invent age from mtime
                    task_info = {
                        'path': rel,
                        'title': title,
                        'status': status,
                        'age_days': None,
                    }
                    undated_tasks.append(task_info)
                    open_tasks.append(task_info)
                else:
                    age = max(0.0, (now - ts) / 86400.0)
                    task_info = {
                        'path': rel,
                        'title': title,
                        'status': status,
                        'age_days': round(age, 1),
                    }
                    open_tasks.append(task_info)
                    if age >= stale_days:
                        stale_tasks.append(task_info)

    stale_tasks.sort(key=lambda x: x['age_days'], reverse=True)
    report = {
        'open_count': len(open_tasks),
        'stale_count': len(stale_tasks),
        'undated_count': len(undated_tasks),
        'stale_days_threshold': stale_days,
        'stale_tasks': stale_tasks,
        'undated_tasks': undated_tasks,
    }
    if errors:
        report.update(status='partial', reason='task_scan_incomplete', errors=sorted(set(errors)))
    return report


def scan_knowledge_digest(vault: Path, now: float, digest_days: int = 7, state: Path | None = None) -> dict:
    vault = Path(vault).resolve()
    excluded = _scan_keys(vault, state)
    recent_items = []
    seen_dirs = set()
    knowledge_folders = []
    seen_files = set()

    def is_knowledge_dir(name: str, folded: str) -> bool:
        return 'knowledge' in folded or 'bilgi' in folded or 'decision' in folded or 'karar' in folded

    for folder in _find_top_matching_dirs(
        vault, is_knowledge_dir,
        extra_exact=('knowledge', '500-knowledge', 'decisions', 'bilgiler', 'kararlar')
    ):
        try:
            res = folder.resolve()
            key = _path_key(res)
            if key not in seen_dirs:
                seen_dirs.add(key)
                knowledge_folders.append(res)
        except OSError:
            pass

    for starter in ('knowledge', '🧠 500-Knowledge', '500-Knowledge', 'decisions'):
        f = vault / starter
        if f.is_dir() and not f.is_symlink():
            try:
                res = f.resolve()
                key = _path_key(res)
                if key not in seen_dirs:
                    seen_dirs.add(key)
                    knowledge_folders.append(res)
            except OSError:
                pass

    for folder in knowledge_folders:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in CODE_DIRS
                       and not sensitive_excluded(d) and not (Path(root) / d).is_symlink()]
            for f in files:
                file_path = Path(root) / f
                if not _scan_allowed(file_path, vault, excluded) or file_path.suffix.lower() != '.md':
                    continue

                f_key = _path_key(file_path)
                if f_key in seen_files:
                    continue
                seen_files.add(f_key)

                age = _note_age_days(
                    file_path, now,
                    ('updated_at', 'updated', 'modified', 'created_at', 'created', 'date', 'tarih')
                )
                if age <= digest_days:
                    try:
                        rel = file_path.relative_to(vault).as_posix()
                    except ValueError:
                        rel = str(file_path)

                    title = ''
                    try:
                        with file_path.open(encoding='utf-8-sig', errors='replace') as handle:
                            head = read_head(handle) or ''
                        val = _front_values(head, ('title', 'baslik'), fold_values=False)
                        title = val.get('title') or val.get('baslik') or ''
                        if not title:
                            title = _heading_title(_body_lines(head))
                    except OSError:
                        pass

                    if not title:
                        title = Path(f).stem

                    recent_items.append({
                        'path': rel,
                        'title': title,
                        'age_days': round(age, 1),
                    })

    outcomes_file = vault / 'outcomes.md'
    if _scan_allowed(outcomes_file, vault, excluded):
        age = _note_age_days(outcomes_file, now, ('updated_at', 'date'))
        if age <= digest_days:
            recent_items.append({
                'path': 'outcomes.md',
                'title': 'Kazanimlar ve Sonuclar',
                'age_days': round(age, 1),
            })

    recent_items.sort(key=lambda x: x['age_days'])
    return {
        'digest_days': digest_days,
        'count': len(recent_items),
        'items': recent_items,
    }


def scan_companion(vault: Path, state: Path | None = None, now: float | None = None) -> dict:
    """Scan companion folder: rule count, active threads, and latest session stamp.

    Active threads are counted from '### ' headings under ## Active Threads section,
    matching both the template structure and companion-compact conventions.
    """
    vault = Path(vault).resolve()
    info = {'rules_count': 0, 'active_threads': 0, 'last_session': None, 'active_presence': 0}
    comp_dir = None
    companions = companion_names(vault, state)

    for name in companions:
        c = vault / name
        if c.is_dir() and not c.is_symlink():
            comp_dir = c
            break

    if not comp_dir:
        for d in ('🔮 850-Companion', 'Companion', '850-Companion', 'companion'):
            c = vault / d
            if c.is_dir() and not c.is_symlink():
                comp_dir = c
                break

    if comp_dir:
        rules_file = comp_dir / 'Kurallar.md'
        if _is_safe_file(rules_file):
            try:
                # utf-8-sig, here and below: Notepad's BOM hid the first rule or heading.
                # From AvenoxBeyin 3.28.2 (#1569), MIT License, Copyright (c) 2026 Avenox.
                text = rules_file.read_text(encoding='utf-8-sig', errors='replace')
                info['rules_count'] = sum(1 for line in text.splitlines() if re.match(r'^(?:[-*+]|\d+[.)])[ \t]', line.strip()))
            except OSError:
                pass

        threads_file = comp_dir / 'Threads.md'
        if _is_safe_file(threads_file):
            try:
                text = threads_file.read_text(encoding='utf-8-sig', errors='replace')
                # Fenced examples (a sample `### Topic` or `## Closed`) are not live threads or sections.
                lines = list(_live_lines(text.splitlines()))
                text = '\n'.join(lines)
                in_active = False
                has_active_section = False
                active_lines = []
                for line in lines:
                    sline = line.strip()
                    if re.match(r'(?i)^##\s+(?:active|aktif|acik|açık)', sline):
                        in_active = True
                        has_active_section = True
                        continue
                    elif in_active and re.match(r'(?i)^##\s+(?:closed|kapan|onceki|önceki|arsiv|arşiv)', sline):
                        in_active = False
                        break
                    elif in_active:
                        active_lines.append(line)

                if not has_active_section:
                    for line in lines:
                        sline = line.strip()
                        if re.match(r'(?i)^##\s+(?:closed|kapan|onceki|önceki|arsiv|arşiv)', sline):
                            break
                        active_lines.append(line)

                active_text = '\n'.join(active_lines)
                headers = re.findall(r'(?m)^###\s+', active_text)
                if headers:
                    info['active_threads'] = len(headers)
                else:
                    info['active_threads'] = len(re.findall(
                        r'(?i)\*\*(?:status|durum):\*\*[ \t]*(?:[^\w\n]*)[ \t]*(?:active|aktif)',
                        active_text or text
                    ))
            except OSError:
                pass

        session_file = comp_dir / 'Last-Session.md'
        if _is_safe_file(session_file):
            try:
                text = session_file.read_text(encoding='utf-8-sig', errors='replace')
                m = re.search(r'##\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})', '\n'.join(_live_lines(text.splitlines())))
                if m:
                    info['last_session'] = m.group(1)
            except OSError:
                pass

    # Presence check for active sessions across devices
    presence_dir = vault / '.presence'
    if presence_dir.is_dir() and not presence_dir.is_symlink():
        active = 0
        now_ts = time.time() if now is None else now
        try:
            for p_file in presence_dir.glob('*.json'):
                if not _is_safe_file(p_file):
                    continue
                try:
                    data = json.loads(p_file.read_text(encoding='utf-8'))
                    heartbeat = data.get('heartbeat') or p_file.stat().st_mtime
                    if now_ts - heartbeat < 2700:  # < 45 minutes
                        active += 1
                except Exception:
                    pass
        except OSError:
            pass
        info['active_presence'] = active

    return info


def generate_recommendations(inbox: dict, tasks: dict, digest: dict, companion: dict) -> list[str]:
    recs = []
    if inbox.get('status') in ('partial', 'unavailable'):
        recs.append('Gelen kutusu taramasi eksik; sayi yalniz okunabilen klasorleri kapsiyor. Klasor erisimini ve inbox-report.json ayarini kontrol edin.')
    if tasks.get('status') == 'partial':
        recs.append('Gorev taramasi eksik; sayilar yalniz okunabilen kaynaklari kapsiyor. Dosya/klasor erisimini kontrol edip triage komutunu yeniden calistirin.')
    if inbox.get('count', 0) > 0:
        recs.append(
            f"Gelen kutusunda bekleyen {inbox['count']} kaynak var. Kalici bilgi notlarina donusturmek icin 'beyin-yakala' kullanin."
        )
    if tasks.get('stale_count', 0) > 0:
        recs.append(
            f"{tasks['stale_count']} gorev {tasks['stale_days_threshold']} gunden uzun suredir hareketsiz (waiting/blocked dahil). Bu gorevleri tamamlayin, takibini yapin veya guncelleyin."
        )
    if tasks.get('undated_count', 0) > 0:
        recs.append(
            f"{tasks['undated_count']} gorevde frontmatter tarih bilgisi (updated_at/created_at) eksik. Senkron guvenligi icin tarih ekleyin."
        )
    if companion.get('active_threads', 0) > 4:
        recs.append(
            f"Threads.md icinde {companion['active_threads']} aktif konu var. Tamamlananlari 'beyin.py companion-compact' ile arsivleyin."
        )
    if companion.get('rules_count', 0) > 35:
        recs.append(
            f"Kurallar.md dosyasinda {companion['rules_count']} kural birikmis. Ajanin dikkat penceresini rahatlatmak icin eski veya genel kurallari sadelestirin."
        )
    if digest.get('count', 0) == 0:
        recs.append(
            f"Son {digest['digest_days']} gunde yeni bilgi/karar notu uretilmedi. Ogrenilenleri knowledge/ altina damitin."
        )
    else:
        recs.append(
            f"Son {digest['digest_days']} gunde {digest['count']} bilgi notu uretildi/guncellendi; ritim saglikli."
        )
    return recs


def triage(
    vault: Path,
    state: Path | None = None,
    stale_days: int = 14,
    digest_days: int = 7,
    now: float | None = None,
) -> dict:
    now_ts = time.time() if now is None else now
    vault = Path(vault).resolve()
    inbox_report_res = scan_inbox(vault, now_ts, state=state)
    tasks_report = scan_stale_tasks(vault, now_ts, stale_days=stale_days, state=state)
    digest_report = scan_knowledge_digest(vault, now_ts, digest_days=digest_days, state=state)
    companion_report = scan_companion(vault, state, now=now_ts)
    recs = generate_recommendations(inbox_report_res, tasks_report, digest_report, companion_report)

    return {
        'schema': 1,
        'vault': str(vault),
        'generated_at': datetime.fromtimestamp(now_ts, timezone.utc).isoformat(),
        'inbox': inbox_report_res,
        'tasks': tasks_report,
        'digest': digest_report,
        'companion': companion_report,
        'recommendations': recs,
    }


def _strip_terminal_controls(text: str) -> str:
    return re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', '', text)


def format_human(report: dict) -> str:
    lines = ['=== Ikinci Beyin Sindirim ve Durum Raporu (Triage) ===\n']
    inbox = report.get('inbox', {})
    lines.append('[Gelen Kutusu / Yakalananlar]')
    if inbox.get('status') == 'unavailable':
        reason = str(inbox.get('reason', 'inbox_scan_failed'))
        detail = 'inbox-report.json: ' if reason.startswith('inbox_settings_') else ''
        lines.append('  Taranamadi: ' + detail + _strip_terminal_controls(reason))
        if inbox.get('error'):
            lines.append('  Hata: ' + _error_code(inbox['error']))
    elif inbox.get('status') == 'partial':
        lines.append(f"  Taranabilen bekleyen kaynak: {inbox.get('count', 0)} (eksik tarama)")
        if inbox.get('error'):
            lines.append('  Hata: ' + _error_code(inbox['error']))
    else:
        lines.append(f"  Bekleyen kaynak: {inbox.get('count', 0)}")
    folders = inbox.get('folders', [])
    if folders:
        for f in folders:
            fn = _strip_terminal_controls(str(f.get('folder', '')))
            cnt = f.get('notes', 0)
            od = f.get('oldest_days')
            if 'error' in f:
                detail = f'{cnt} not sayilabildi; tarama eksik' if cnt else 'Taranamadi'
                lines.append(f"  - {fn}: {detail} ({_error_code(f['error'])})")
            elif od is not None:
                lines.append(f"  - {fn}: {cnt} not (en eski: {od} gun once)")
            else:
                lines.append(f"  - {fn}: {cnt} not")
    elif inbox.get('oldest_days') is not None:
        lines.append(f"  En eski: {inbox.get('oldest_days')} gun once")
    lines.append('')

    tasks = report.get('tasks', {})
    stale_count = tasks.get('stale_count', 0)
    undated_count = tasks.get('undated_count', 0)
    stale_thresh = tasks.get('stale_days_threshold', 14)
    lines.append(f"[Hareketsiz Gorevler] (>{stale_thresh} gun)")
    if tasks.get('status') == 'partial':
        lines.append('  Gorev taramasi eksik; sayilar yalniz okunabilen kaynaklari kapsiyor.')
        summary_parts = [f"Taranabilen acik gorev: {tasks.get('open_count', 0)}", f"Hareketsiz: {stale_count}"]
    else:
        summary_parts = [f"Acik gorev: {tasks.get('open_count', 0)}", f"Hareketsiz: {stale_count}"]
    if undated_count > 0:
        summary_parts.append(f"Tarihsiz: {undated_count}")
    lines.append('  ' + ', '.join(summary_parts))

    for t in tasks.get('stale_tasks', [])[:5]:
        title = _strip_terminal_controls(t.get('title', ''))
        st = t.get('status', 'open')
        st_label = f" [{st}]" if st not in ('open', 'active') else ""
        lines.append(f"  - {t.get('path')}: {title}{st_label} ({t.get('age_days', 0)} gun once)")
    if stale_count > 5:
        lines.append(f"  ... ve {stale_count - 5} gorev daha")
    if undated_count > 0:
        lines.append(f"  (Not: {undated_count} gorevde frontmatter tarih alani yok; mtime yerine tarihsiz sayildi)")
    lines.append('')

    digest = report.get('digest', {})
    digest_days = digest.get('digest_days', 7)
    digest_count = digest.get('count', 0)
    lines.append(f"[Bilgi ve Karar Ozeti] (son {digest_days} gun)")
    lines.append(f"  Uretilen/guncellenen not: {digest_count}")
    for k in digest.get('items', [])[:5]:
        title = _strip_terminal_controls(k.get('title', ''))
        lines.append(f"  - {k.get('path')}: {title}")
    if digest_count > 5:
        lines.append(f"  ... ve {digest_count - 5} not daha")
    lines.append('')

    comp = report.get('companion', {})
    lines.append('[Eslikci ve Akis]')
    lines.append(f"  Kurallar: {comp.get('rules_count', 0)} kural")
    lines.append(f"  Acik is parcaciklari: {comp.get('active_threads', 0)} thread")
    if comp.get('last_session'):
        lines.append(f"  Son oturum: {comp.get('last_session')}")
    if comp.get('active_presence', 0) > 0:
        lines.append(f"  Aktif diger cihaz oturumlari: {comp.get('active_presence')}")
    lines.append('')

    recs = report.get('recommendations', [])
    if recs:
        lines.append('[Sindirim Onerileri]')
        for i, r in enumerate(recs, 1):
            lines.append(f"  {i}. {r}")

    return '\n'.join(lines)
