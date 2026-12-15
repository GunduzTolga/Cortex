# -*- coding: utf-8 -*-
"""Sessions where the user possibly corrected the agent or stated a preference, and no rule file changed.

A correction said only in chat is lost when the agent writes nothing. On a human UserPromptSubmit
with a correction or preference cue ("yanlış anladın", "bundan sonra", "tercih ediyorum") this module
writes `correction-cues/<harness>-<session>.json` under the runtime state: the time of the cue and a
digest of the companion rule files' stat values (path, size, mtime_ns). Never the prompt text. At
SessionStart a session counts while that digest still equals the current one: Kurallar.md and Core.md
were not changed since its last cue, by anyone. The opening then asks the agent to save what still holds.
`[kaydetme]` in a prompt ends it for that session. Cue files older than CUE_WINDOW_DAYS are removed
the next time a cue is written.

Adapted from AvenoxBeyin 3.26.0 (beyin_v3_corrections.py), MIT License, Copyright (c) 2026 Avenox.
Cortex watches the companion rule files only and has no chat-trace backfill.
"""
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import time

from beyin_v3 import sensitive_fold

FOLDER = 'correction-cues'
CUE_WINDOW_DAYS = 7
RULE_FILES = ('Kurallar.md', 'Core.md')
MAX_CUE_BYTES = 65536
MAX_PROMPT_CHARS = 500
OPT_OUT = '[kaydetme]'
_FILE = re.compile(r'([a-z]+)-([0-9a-f]{24})\.json')
# Matched on sensitive_fold text (Turkish letters folded to ASCII, lower case). Narrow on purpose:
# on one real user's typed messages, broad words (artik, asla, always, never) raised 142 of 702
# sessions; this list raised 25, about three in four of them a real correction or preference.
# A correction is a short typed line. The apostrophe may be typographic (U+2019).
CUES = re.compile(
    r"^\W*hayir\b|\byanlis (anladin|yaptin|oldu|olmus|yazdin|soyledin)|\boyle degil\b|\bbundan sonra\b"
    r"|\bher zaman\b|\btercih ediyorum\b|\btercihim\b|\bistemiyorum\b|\bdemistim\b|\bsoylemistim\b"
    r"|^\W*no[,.!]|\bthat['’]?s wrong\b|\byou got it wrong\b|\bfrom now on\b|\bi prefer\b|\bi told you\b")


def session_hash(raw):
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]


def has_cue(prompt):
    return (isinstance(prompt, str) and len(prompt) <= MAX_PROMPT_CHARS
            and CUES.search(sensitive_fold(prompt)) is not None)


def rule_signature(vault):
    """sha256 of the sorted [path, size, mtime_ns] of the companion rule files; stat only, never a read.

    None when the companion folder cannot be read: an incomplete scan must never compare equal.
    """
    from beyin_v3 import _path_redirected
    from beyin_v3_companion import directory
    root = Path(vault).resolve()
    try:
        companion = directory(root)
    except (OSError, ValueError):
        return None
    if companion is None or _path_redirected(companion):
        return None
    signature = []
    for name in RULE_FILES:
        path = companion / name
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            continue
        except OSError:
            return None
        if stat.S_ISREG(info.st_mode) and not getattr(info, 'st_reparse_tag', 0):
            signature.append((path.relative_to(root).as_posix(), info.st_size, info.st_mtime_ns))
    return hashlib.sha256(json.dumps(sorted(signature)).encode()).hexdigest()


def _safe_folder(state):
    from beyin_v3_notes import _unlinked
    folder = Path(state) / FOLDER
    _unlinked(folder)  # never write or delete through a link or junction
    return folder


def _prune(folder, now):
    try:
        with os.scandir(folder) as listing:
            for entry in listing:
                if _FILE.fullmatch(entry.name) or entry.name.endswith('.optout'):
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode) and now - info.st_mtime > CUE_WINDOW_DAYS * 86400:
                        os.unlink(entry.path)
    except OSError:
        pass


def record_prompt(vault, state, harness, payload):
    """Note one human prompt with a cue; `[kaydetme]` keeps a marker that ends it for the session."""
    from beyin_v3_hook import atomic, is_synthetic_prompt, prompt_text
    raw = payload.get('session_id') if isinstance(payload, dict) else None
    if not isinstance(raw, str) or raw in ('', 'unknown') or not re.fullmatch(r'[a-z]+', harness):
        return
    if is_synthetic_prompt(payload):
        return  # a subagent, peer or notification turn is not the person's words
    prompt = prompt_text(payload)
    opt_out = OPT_OUT in prompt
    if not opt_out and not has_cue(prompt):
        return
    folder = _safe_folder(state)
    name = f'{harness}-{session_hash(raw)}'
    cue, marker = folder / (name + '.json'), folder / (name + '.optout')
    from beyin_v3_notes import _unlinked
    for path in (cue, marker):
        _unlinked(path)
    if opt_out:
        atomic(marker, {})
        cue.unlink(missing_ok=True)
        return
    if marker.exists():
        return
    rules = rule_signature(vault)
    if rules is not None:
        atomic(cue, {'last': time.time(), 'rules': rules})
        _prune(folder, time.time())


def _read(path):
    with open(path, encoding='utf-8') as handle:
        raw = handle.read(MAX_CUE_BYTES + 1)
    return json.loads(raw) if len(raw) <= MAX_CUE_BYTES else None


def unsaved_sessions(vault, state, current=None, now=None):
    """[(last time, harness, session)] of other recent cue sessions whose rule files are unchanged."""
    try:
        folder = _safe_folder(state)
        if not folder.is_dir():
            return []
        with os.scandir(folder) as listing:
            entries = list(listing)
    except (OSError, ValueError):
        return []
    now = time.time() if now is None else now
    names = {entry.name for entry in entries}
    rules = None
    found = []
    for entry in entries:
        match = _FILE.fullmatch(entry.name)
        if not match or match.groups() == current or entry.name[:-5] + '.optout' in names:
            continue
        try:
            info = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_reparse_tag', 0):
                continue
            value = _read(entry.path)
            last = value.get('last') if isinstance(value, dict) else None
            if (type(last) not in (int, float) or not math.isfinite(last) or not isinstance(value.get('rules'), str)
                    or not 0 <= now - last <= CUE_WINDOW_DAYS * 86400):
                continue
        except (OSError, ValueError, OverflowError, RecursionError):
            continue  # one damaged file hides only itself
        if rules is None:
            rules = rule_signature(vault)
            if rules is None:
                return []  # whether a rule file changed is unknown, so nothing is claimed
        if value['rules'] == rules:
            found.append((last, *match.groups()))
    return sorted(found)


def session_notice(vault, state, current=None):
    """current is the opening session's (harness, 24-hex session) pair, left out of the count."""
    found = unsaved_sessions(vault, state, current)
    if not found:
        return ''
    last = found[-1][0]
    return (f'Onceki oturumlarda kullanicinin olasi bir duzeltmesi ya da tercihi var ve Kurallar.md / Core.md o '
            f'zamandan beri degismedi: {len(found)} oturum (son {datetime.fromtimestamp(last).date().isoformat()}). '
            'Kullaniciya hangi kuralin hala gecerli oldugunu sor; onaylarsa Kurallar.md\'ye kaydet.\n')
