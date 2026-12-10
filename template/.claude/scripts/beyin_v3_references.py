"""Report in-vault links in instruction and skill files that resolve to nothing.

Reads files only: no model call, no network, no write. Code (fenced blocks and inline spans) is
skipped so examples in skills never count, and a link that leaves the vault is not ours to judge.
"""
from heapq import merge
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote

# A fence closes only on a run of the same character at least as long; an unclosed one runs to the end.
FENCE_START = re.compile(r'^[ \t]*(?P<run>(?P<ch>[`~])(?P=ch){2,})[^\n]*\n', re.MULTILINE)
FENCE = re.compile(FENCE_START.pattern + r'.*?(?:^[ \t]*(?P=run)(?P=ch)*[ \t]*$|\Z)', re.MULTILINE | re.DOTALL)
BACKTICK_RUN = re.compile(r'`+')
# A masked comment can occur within a Markdown label, but must not splice a link or target.
WIKI = re.compile(r'!?\[\[([^\]\n\x00]+)\]\]')
LINK = re.compile(r'!?\[[^\]\n]*\]\((<[^>\n\x00]+>|(?:[^()\s\x00]|\([^()\s\x00]*\))+)(?:\s+(?:"[^"\n]*"|\'[^\'\n]*\'))?\)')
SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:')
PLACEHOLDER = set('<>{}*$')
LIMIT = 20
TARGET_LIMIT = 200  # a runaway match never floods the doctor output


def instruction_files(vault):
    """AGENTS.md, CLAUDE.md, the companion Kurallar.md and every Markdown file in the skill roots."""
    files = [vault / 'AGENTS.md', vault / 'CLAUDE.md']
    try:
        import beyin_v3_companion
        folder = beyin_v3_companion.directory(vault)
        if folder is not None:
            files.append(folder / 'Kurallar.md')
    except Exception:
        pass  # a missing companion never hides the other files
    for root in ('.agents/skills', '.claude/skills', '.kiro/skills'):
        if (vault / root).is_dir():
            files += sorted((vault / root).rglob('*.md'))
    unique = {}
    for path in files:
        if path.is_file() and not _mirror(vault, path):
            unique.setdefault(os.path.realpath(path), path)  # CLAUDE.md -> AGENTS.md is read once
    return list(unique.values())


def _mirror(vault, path):
    """Identical client mirrors are reported once, under .agents."""
    for root in ('.claude/skills', '.kiro/skills'):
        try:
            twin = vault / '.agents/skills' / path.relative_to(vault / root)
            return twin.is_file() and twin.read_bytes() == path.read_bytes()
        except ValueError:
            continue
        except OSError:
            return False
    return False


def _key(text):
    """Obsidian matches links case-insensitively and in NFC; macOS may store names in NFD."""
    return unicodedata.normalize('NFC', text).casefold()


def _note_index(vault):
    """Every trailing path of every file and folder outside hidden folders, with and without .md.

    Obsidian resolves [[name]], [[sub/name]] and [[root/sub/name]] by path suffix, case-insensitively,
    so one set answers bare names, partial paths and full paths on every file system alike.
    """
    keys = set()
    for directory, folders, files in os.walk(vault):
        folders[:] = [name for name in folders if not name.startswith('.')]
        parts = Path(directory).relative_to(vault).parts
        for name in folders + files:
            full = parts + (name,)
            for start in range(len(full)):
                tail = _key('/'.join(full[start:]))
                keys.add(tail)
                if tail.endswith('.md'):
                    keys.add(tail[:-3])
    return keys


# Code and comments are found in one left-to-right pass, as CommonMark reads them: an escaped or
# unmatched backtick no longer swallows a dead link up to the next backtick, a fence opener inside a
# comment is text, and a backtick inside a comment does not hide the links after it.
# From AvenoxBeyin 3.22.0 (#1296), MIT License, Copyright (c) 2026 Avenox.
def _inline_code_candidates(line):
    """Yield each valid backtick opener and its next same-length closer, including overlaps."""
    runs = [match.span() for match in BACKTICK_RUN.finditer(line)]
    closer, openers, later = [None] * len(runs), [0] * len(runs), {}
    for index in range(len(runs) - 1, -1, -1):
        start, stop = runs[index]
        before = start
        while before and line[before - 1] == '\\':
            before -= 1
        # Outside code an odd backslash escapes the first opening tick. Inside, all ticks close literally.
        opener = start + (start - before) % 2
        openers[index] = opener
        closer[index] = later.get(stop - opener)
        later[stop - start] = index
    for opener, end in zip(openers, closer):
        if end is not None:
            yield opener, runs[end][1]


def _comment_candidates(text, opener, closer):
    """Yield each complete comment candidate, keeping the closing search forward-only."""
    start, close = text.find(opener), -1
    while start != -1:
        after_opener = start + len(opener)
        if close < after_opener:
            close = text.find(closer, after_opener)
            if close == -1:
                return
        yield start, close + len(closer), True
        start = text.find(opener, after_opener)


def _blank_code(text):
    """Blank code and comments while keeping every newline, so line numbers stay true."""
    def inline_candidates():
        offset = 0
        for line in text.split('\n'):
            for start, stop in _inline_code_candidates(line):
                yield offset + start, offset + stop, False
            offset += len(line) + 1

    # A fence wins at the same opening offset as an inline span. Find its end only if selected.
    fences = ((match.start(), match.start(), True) for match in FENCE_START.finditer(text))
    candidates = merge(fences, inline_candidates(), _comment_candidates(text, '<!--', '-->'),
                       _comment_candidates(text, '%%', '%%'))
    parts, kept = [], 0
    for start, stop, is_comment in candidates:
        if start < kept:
            continue
        if start == stop:
            stop = FENCE.match(text, start).end()
            blank = '\n' * text.count('\n', start, stop)
        elif is_comment:
            # A comment on one line leaves a NUL, which WIKI and LINK never cross.
            blank = '\n' * text.count('\n', start, stop) or '\x00'
        else:
            blank = ' ' * (stop - start)
        parts.extend((text[kept:start], blank))
        kept = stop
    return ''.join(parts) + text[kept:]


def _inside(vault, path):
    try:
        path.resolve().relative_to(vault)
        return True
    except (ValueError, OSError):
        return False


def _exists(path):
    """Python 3.11 and Windows raise for over-long or invalid names instead of answering False."""
    try:
        return path.exists() or (path.suffix.lower() != '.md' and path.with_name(path.name + '.md').exists())
    except (OSError, ValueError):
        return False


def _skill_root(vault, source):
    """Skill references are written relative to the skill folder, whichever file they sit in."""
    for folder in source.parents:
        if (folder / 'SKILL.md').is_file():
            return folder
        if folder == vault:
            return None
    return None


def _live(vault, source, target, index):
    """True when the target resolves, None when it leaves the vault, False when it is dead.

    A path is tried from the file's folder, the vault root and the skill folder, then by Obsidian's
    case-insensitive path-suffix lookup, so the answer is the same on macOS, Linux and Windows.
    """
    bases = [vault] if target.startswith('/') else [source.parent, vault, _skill_root(vault, source)]
    target = target.lstrip('/')
    inside = False
    for base in [base for base in bases if base is not None]:
        path = base / target
        if not _inside(vault, path):
            continue
        inside = True
        relative = Path(os.path.relpath(os.path.normpath(path), vault)).as_posix()
        if _exists(path) or _key(relative) in index:
            return True
    return False if inside else None


def _wiki_dead(vault, source, target, index):
    target = target.split('|', 1)[0].rstrip('\\').split('#', 1)[0].split('^', 1)[0].strip()
    if not target or PLACEHOLDER & set(target):
        return None
    return target if _live(vault, source, target, index) is False else None


def _link_dead(vault, source, target, index):
    # Cut the heading and query first, then decode: %23 and %3F are a file name's own # and ?
    # (C%23.md is C#.md). From AvenoxBeyin 3.23.0 (#1364), MIT License, Copyright (c) 2026 Avenox.
    target = unquote(target.strip('<>').split('#', 1)[0].split('?', 1)[0]).strip()
    if not target or SCHEME.match(target) or target.startswith('//') or PLACEHOLDER & set(target):
        return None
    return target if _live(vault, source, target, index) is False else None


def check(vault):
    vault = Path(vault).resolve()
    files = instruction_files(vault)
    dead, index = [], None
    for source in files:
        try:
            text = _blank_code(source.read_text(encoding='utf-8-sig'))
        except (OSError, UnicodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            wikis, links = list(WIKI.finditer(line)), list(LINK.finditer(line))
            if (wikis or links) and index is None:
                index = _note_index(vault)
            found = [_wiki_dead(vault, source, match.group(1), index) for match in wikis]
            found += [_link_dead(vault, source, match.group(1), index) for match in links]
            dead += [{'file': source.relative_to(vault).as_posix(), 'line': number, 'target': target[:TARGET_LIMIT]}
                     for target in found if target]
    return {'checked_files': len(files), 'dead_count': len(dead), 'dead': dead[:LIMIT],
            'truncated': len(dead) > LIMIT}
