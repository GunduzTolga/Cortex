"""Local, source-backed memory foundation. No model or network dependencies."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime
import functools
import hashlib
import json
import math
import os
from pathlib import Path
import posixpath
import re
import sqlite3
import stat
import sys
import time
import unicodedata
import urllib.parse


# Every supported client. "manual" is accepted for receipts only.
HARNESSES = ("codex", "claude", "antigravity", "hermes", "opencode", "omp", "kiro", "gemini", "qwen")

# rejected_at grammar: a date, optionally with an RFC 3339-style time.
REJECTED_AT = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ](?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?", re.ASCII)

# Frontmatter keys other tools write instead of updated_at, in precedence order.
RECENCY_ALIASES = ("updated", "modified", "last_modified", "date_modified")



def iso_date_text(value):
    """A written date as text that starts YYYY-MM-DD, or None.

    Also reads YYYY/MM/DD, YYYYMMDD and day-first DD.MM.YYYY / DD-MM-YYYY / DD/MM/YYYY as Turkish
    templates write it. A converted value must be a real date: month-first text such as 12/31/2026
    is None instead of becoming 2026-31-12.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = re.match(r"^(\d{4})(/?)(\d{2})\2(\d{2})(?!\d)(.*)$", text)
    parts = (match[1], match[3], match[4], match[5]) if match else None
    if parts is None:
        match = re.match(r"^(\d{2})([-/.])(\d{2})\2(\d{4})(?!\d)(.*)$", text)
        parts = (match[4], match[3], match[1], match[5]) if match else None
    if parts is not None:
        try:
            datetime(int(parts[0]), int(parts[1]), int(parts[2]))
        except ValueError:
            return None
        text = f"{parts[0]}-{parts[1]}-{parts[2]}{parts[3]}"
    return text if re.match(r"^\d{4}-\d{2}-\d{2}", text) else None


# From AvenoxBeyin 3.19.0 (#963), MIT License, Copyright (c) 2026 Avenox.
# Who may see a note, read the way the phone app reads it (mobile/src/lib/frontmatter.ts
# isPrivate), and fail closed: Obsidian users write `Visibility: Private`, `private: true`,
# `gizli: evet` or `tags: [gizli]` and expect the note to stay home. Only public and internal
# open a note; any other visibility value, or two spellings that disagree, keep it private.
VALID_VISIBILITIES = ("public", "internal", "private")
# `özel` from AvenoxBeyin 3.37.0, MIT License, Copyright (c) 2026 Avenox. The same words are the
# ones `visibility` takes for private in Turkish: `visibility: gizli` left its note out of the
# index with an "invalid visibility" warning, so its owner could not find it either.
PRIVACY_ALIAS_KEYS = ("private", "gizli", "özel", "ozel")
# A `private`/`gizli`/`özel` flag counts unless its value is an explicit no, so `private: 1`, `on`,
# `y` or `doğru` cannot leave a note open. An empty property says nothing. Folded spellings:
# `hayır`/`HAYIR` fold to "hayir", `yanlış`/`YANLIŞ` to "yanliş".
PRIVACY_FALSY_VALUES = ("", "false", "no", "n", "off", "0", "hayir", "yok", "yanlis", "yanliş")
# `etiketler: [özel]` is the same list under its Turkish name. From AvenoxBeyin 3.39.0, MIT License, Copyright (c) 2026 Avenox.
PRIVACY_TAG_KEYS = ("tags", "tag", "etiketler", "etiket")
# The Turkish name of `visibility` hides a note when it says private. It is not a second name of the
# key: `görünürlük: herkes` is a sentence of the owner's, not one of the three words, and opens nothing.
PRIVACY_TURKISH_VISIBILITY = ("görünürlük", "gorunurluk")
# What people write for the same wish. These hide nothing, for `secret: true` or `isPrivate: true` of
# an export may speak of something else; sync and doctor name the property (unread_privacy_wish).
# From AvenoxBeyin 3.34.0 to 3.38.0, MIT License, Copyright (c) 2026 Avenox.
_PRIVACY_WISH_FLAGS = frozenset(("isprivate", "gizlinot", "confidential", "secret", "sensitive", "hassas", "mahrem",
                                 "kişisel", "kisisel"))
_PRIVACY_WISH_NAMES = frozenset(("gizlilik", "privacy", "erişim", "erisim", "access", *PRIVACY_TURKISH_VISIBILITY))
_PRIVACY_WISH_VALUES = frozenset((*PRIVACY_ALIAS_KEYS, "secret", "confidential"))


def _fold_privacy_token(value):
    """Trimmed, case-folded text, with Turkish dotted and dotless i read as i; '' for non-text."""
    if not isinstance(value, str):
        return ""
    stripped = value.strip()
    if stripped.isascii():
        return stripped.casefold()
    text = unicodedata.normalize("NFC", stripped).replace("İ", "i").replace("ı", "i")
    return unicodedata.normalize("NFC", text.casefold().replace("i̇", "i"))


@functools.lru_cache(maxsize=4096)
def _privacy_key(key):
    """'visibility', an alias or a tag key as folded, else ''. Cached: every gate reads every key."""
    folded = _fold_privacy_token(key)
    return folded if (folded == "visibility" or folded in PRIVACY_ALIAS_KEYS or folded in PRIVACY_TAG_KEYS
                      or folded in PRIVACY_TURKISH_VISIBILITY) else ""


def _privacy_name(key):
    """A key without its letter case and word separators: `Is-Private`, `isPrivate` -> `isprivate`."""
    return re.sub(r"[\s_-]+", "", _fold_privacy_token(key))


# The values that leave a note open to the remote advisor; anything else under the key restricts.
_REMOTE_OPEN = {"remote_allowed": (True,), "sensitivity": ("public", "internal", "normal")}


@functools.lru_cache(maxsize=4096)
def _remote_key(key):
    """'remote_allowed' or 'sensitivity' as the key names it, else ''.

    `remote_allowed` counts in any letter case with any word separator (`Remote-Allowed`,
    `remoteAllowed`); `sensitivity` is one word, so `sensi-tivity` stays a property of its own.
    """
    return ("remote_allowed" if _privacy_name(key) == "remoteallowed" else
            "sensitivity" if _fold_privacy_token(key) == "sensitivity" else "")


def normalize_remote_flags(metadata, pairs=None):
    """The metadata with one lowercase `remote_allowed` / `sensitivity`; a restricting value wins.

    A header without another spelling of the two, or one written twice, comes back as the same
    object. Only the key folds: a value means what it means under the lowercase key.
    From AvenoxBeyin 3.33.0 and 3.34.0 (#1784), MIT License, Copyright (c) 2026 Avenox.
    """
    entries = list(metadata.items()) if pairs is None else pairs
    for field, allowed in _REMOTE_OPEN.items():
        found = [(key, value) for key, value in entries if _remote_key(key) == field]
        if not found or (len(found) == 1 and found[0][0] == field):
            continue
        # The type too: 1 == True, but `remote_allowed: 1` does not open a note.
        closed = [value for _, value in found if type(value) is not type(allowed[0]) or value not in allowed]
        value = closed[0] if closed else found[0][1]
        if closed and field == "remote_allowed" and (len(found) > 1 or value is None):
            value = False  # two answers that differ, or none, are a plain no
        result = {}
        for key, old in metadata.items():
            if _remote_key(key) != field:
                result[key] = old
            else:
                result.setdefault(field, value)
        metadata = result
    return metadata


def normalize_trust_metadata(metadata, pairs=None):
    """The metadata with a lowercase `trust: untrusted` when a trust key says no in another spelling:
    `Trust: Untrusted`, `trust: [untrusted]`, `trusted: no`, `Status: untrusted`.

    A note the gates already read as untrusted, or one that says nothing, comes back as the same object.
    `untrusted: true` is not a gate here: a capture with it is found, and shown as outside content.
    From AvenoxBeyin 3.25.1, MIT License, Copyright (c) 2026 Avenox.
    """
    if (metadata.get("trust") == "untrusted" or metadata.get("trusted") is False
            or metadata.get("status") == "untrusted" or metadata.get("kind") == "untrusted"):
        return metadata

    def denied(key, value):
        name = _fold_privacy_token(key)
        if name not in ("trust", "trusted", "status", "kind"):
            return False
        items = value if isinstance(value, list) else [value]
        if name != "trusted" and any(_fold_privacy_token(item) == "untrusted" for item in items):
            return True
        return name in ("trust", "trusted") and any(
            item is not None and item != "" and not _privacy_flag(item) for item in items)
    if not any(denied(key, value) for key, value in (metadata.items() if pairs is None else pairs)):
        return metadata
    result = {}
    for key, value in metadata.items():
        if _fold_privacy_token(key) == "trust":
            result.setdefault("trust", "untrusted")
        else:
            result[key] = value
    result.setdefault("trust", "untrusted")
    return result


def _visibility_word(value):
    """public, internal or private as `visibility` names it (`Private`, `gizli`, `özel`), else None."""
    folded = _fold_privacy_token(value)
    return folded if folded in VALID_VISIBILITIES else "private" if folded in PRIVACY_ALIAS_KEYS else None


def _privacy_flag(value):
    """A `private`/`gizli`/`özel` value: on unless missing or an explicit no; anything unreadable is on."""
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return _fold_privacy_token(value) not in PRIVACY_FALSY_VALUES
    return True


def _privacy_tag(value):
    """A `tags` value naming private, gizli or özel, with or without `#`, or a tag below them.

    In one text each comma separates two, and so does a space before a `#`: `"iş #gizli"`. Quotes round one of
    several (`'private', 'finans'`) are the header's, not the tag's.
    """
    if isinstance(value, str):
        items = [part.strip().strip("\"'") for part in re.split(r",|\s(?=#)", value)]
    elif isinstance(value, list):
        items = [item for item in value if isinstance(item, str)]
    else:
        return False
    for item in items:
        token = _fold_privacy_token(item.strip().lstrip("#"))
        if token.partition("/")[0] in PRIVACY_ALIAS_KEYS:
            return True
    return False


def _near_visibility(name):
    """`visibilty`, `visiblity`, `vizibility`: a typing mistake in the one name that hides a note."""
    if name == "visibility" or not name.startswith("v") or not 7 <= len(name) <= 12:
        return False
    from difflib import SequenceMatcher  # sync and doctor only; no prompt pays for the import
    return SequenceMatcher(None, name, "visibility", False).ratio() > 0.86  # `viability` is 0.84


def unread_privacy_wish(metadata):
    """The first property that reads like a wish to hide the note and hides nothing, or None.

    `hassas: true`, `gizlilik: gizli`, `tags: "iş gizli"` or a typing mistake (`visibilty: private`).
    Only a hint for sync and doctor. A note that states its `visibility`, or is private by another
    property, has decided.
    """
    if not isinstance(metadata, dict) or any(_privacy_key(key) == "visibility" for key in metadata):
        return None
    if effective_visibility(metadata) == "private":
        return None
    for key, value in metadata.items():
        name = _privacy_name(key)
        if (name in _PRIVACY_WISH_FLAGS and _privacy_flag(value)
                # Also in a longer name: `Gizlilik düzeyi: gizli`.
                or _fold_privacy_token(value) in _PRIVACY_WISH_VALUES and not _PRIVACY_WISH_NAMES.isdisjoint(
                    (name, *re.split(r"[\s_-]+", _fold_privacy_token(key))))
                or _near_visibility(name) and _fold_privacy_token(value) not in ("", "public", "internal")
                # `tags: "iş gizli"` is one tag to YAML, two to the person who wrote it.
                or name in PRIVACY_TAG_KEYS and isinstance(value, str) and "gizli" in map(_fold_privacy_token, value.split())):
            return str(key)
    return None


def _privacy_scan(entries):
    """(visibility, problem, marked) of top-level (key, value) pairs, keys in any case.

    visibility is None when no key names one. A value that is not text naming public, internal
    or private is the problem 'unknown', and keys that name different ones are a 'conflict';
    both read as private. marked is a `private`/`gizli`/`özel` flag, a private tag or
    `görünürlük: gizli`.
    """
    values, marked = [], False
    for key, value in entries:
        kind = _privacy_key(key)
        if not kind:
            continue
        if kind == "visibility":
            values.append(_visibility_word(value))
        elif kind in PRIVACY_ALIAS_KEYS:
            marked = marked or _privacy_flag(value)
        elif kind in PRIVACY_TURKISH_VISIBILITY:
            marked = marked or _visibility_word(value) == "private"
        else:
            marked = marked or _privacy_tag(value)
    if not values:
        return None, None, marked
    if None in values:
        return "private", "unknown", marked
    if len(set(values)) > 1:
        return "private", "conflict", marked
    return values[0], None, marked


def normalize_privacy_metadata(metadata, pairs=None, keep_unknown=False):
    """(metadata, problem): frontmatter with one lowercase `visibility` the rule above decided.

    `pairs` are the header's own (key, value) pairs when it may repeat a key (JSON keeps the
    last one), so `{"private": true, "private": false}` still counts. The remote-sending keys
    settle here too (normalize_remote_flags). Metadata without a visibility or remote key in
    another spelling, a flag or a private tag comes back as the same object,
    so a note that never used them reads and renders exactly as before. Otherwise the first
    visibility key becomes the lowercase one in its place, or one is added at the end; every
    other key stays. The problem ('unknown' or 'conflict') is for writers that refuse it. With
    keep_unknown, an unreadable value stays the value instead of private, so record validation
    still refuses it.
    """
    if not isinstance(metadata, dict):
        return metadata, None
    entries = list(pairs) if pairs is not None else list(metadata.items())
    metadata = normalize_remote_flags(metadata, entries)
    visibility, problem, marked = _privacy_scan(entries)
    if marked:
        visibility = "private"
    if problem == "unknown" and keep_unknown:
        visibility = next(value for key, value in entries if _privacy_key(key) == "visibility"
                          and _visibility_word(value) is None)
    if visibility is None and problem is None:
        return metadata, None
    if problem is None and metadata.get("visibility") == visibility and not any(
            key != "visibility" and _privacy_key(key) == "visibility" for key in metadata):
        return metadata, None
    result, placed = {}, False
    for key, value in metadata.items():
        if _privacy_key(key) == "visibility":
            if not placed:
                result["visibility"] = visibility
                placed = True
            continue
        result[key] = value
    if not placed:
        result["visibility"] = visibility
    return result, problem


def effective_visibility(record, missing="internal"):
    """The audience a record or frontmatter may reach: public, internal or private.

    `missing` is the answer when nothing names one. Every audience gate reads this, so an index
    row written before the rule (a `Visibility: private` or `private: true` kept beside the
    default `visibility: internal`) stays private until the next sync rewrites it.
    """
    if not isinstance(record, dict):
        return "private"
    visibility, _, marked = _privacy_scan(record.items())
    if marked:
        return "private"
    return missing if visibility is None else visibility


_PRIVACY_HEADER_KEY = re.compile(r'''(?:"([^"\n]*)"|'([^'\n]*)'|([^\s"'#:\-][^:]*?))[ \t]*:(?:[ \t]+(.*)|[ \t]*)''')


def nested_gate(metadata):
    """The `visibility` or `trust` that closes a note one level too deep, `meta: {"visibility": "private"}`, or None.

    Only the top level speaks for a note, so such a header is refused rather than read as open. Where the top level
    has its own `visibility` or `trust`, the owner has decided and the nested one speaks of something else; a nested
    value that would leave the note open says nothing: `repo: {"visibility": "public"}`.
    From AvenoxBeyin 3.42.2, MIT License, Copyright (c) 2026 Avenox.
    """
    shown = any(_privacy_key(key) == "visibility" for key in metadata)
    trusted = any(_fold_privacy_token(key) in ("trust", "trusted") for key in metadata)
    waiting = [value for value in metadata.values() if isinstance(value, (dict, list))]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if shown if key == "visibility" else trusted:
                    continue
                if (key == "visibility" and value not in (None, "", "public", "internal")
                        or key in ("trust", "status", "kind") and value == "untrusted" or key == "trusted" and value is False):
                    return key
            item = item.values()
        waiting.extend(value for value in item if isinstance(value, (dict, list)))
    return None


# `visibility: private` below another property, on a line of its own or inside `{…}`, as text.
_NESTED_VISIBILITY = re.compile(r"""(?:^[ \t]+|[{,][ \t]*)["']?visibility["']?[ \t]*:[ \t]*["']?([^\s"',}#]+)""")


# A line of tags with no name before them: `#iş #özel`. A # with a space behind it is a comment.
_TAG_LINE = re.compile(r"[ \t]*#[^\s#].*")


def tag_line_words(line):
    """The tags of a line holding nothing else, without their #; empty for any other line, a comment too."""
    return [word.lstrip("#") for word in line.split() if word.strip("#")] if _TAG_LINE.fullmatch(line.rstrip("\r\n")) else []


def header_marks_private(lines):
    """Whether frontmatter lines the bounded parser cannot read still mark the note private.

    Read line by line and on the safe side: a top-level `visibility` other than public or
    internal, one below another property (nested_gate), a `private`/`gizli`/`özel` key that is not
    an explicit no (a block value counts),
    `görünürlük: gizli`, or a private tag in `tags`, `#gizli` included, which YAML itself would
    read as a comment.
    """
    lines = [line.rstrip("\r\n") for line in lines]
    in_tags = nested = shown = False
    for index, line in enumerate(lines):
        if in_tags and _privacy_tag(tag_line_words(line)):
            return True
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        nested = nested or any(word not in ("public", "internal", "null") for word in _NESTED_VISIBILITY.findall(line))
        if line[:1] in (" ", "\t", "-"):
            item = re.fullmatch(r"[ \t]*-[ \t]+(.*)", line)
            if in_tags and item and _privacy_tag(item[1].strip().strip("\"'")):
                return True
            continue
        match = _PRIVACY_HEADER_KEY.fullmatch(line.rstrip())
        in_tags = False
        if not match:
            continue
        key = _fold_privacy_token(next(group for group in match.groups()[:3] if group is not None))
        raw = (match[4] or "").strip()
        if key in PRIVACY_TAG_KEYS:
            in_tags = True
            if _privacy_tag(raw.strip("[]")):
                return True
            continue
        if not _privacy_key(key):
            continue
        value = re.sub(r"[ \t]+#.*$", "", raw).strip().strip("\"'")
        if key == "visibility":
            if _fold_privacy_token(value) not in ("public", "internal"):
                return True
            shown = True
        elif key in PRIVACY_TURKISH_VISIBILITY:
            if _visibility_word(value) == "private":
                return True
        elif value[:1] in ("|", ">", "[", "{") or _privacy_flag(value):
            return True
        elif not value and index + 1 < len(lines) and lines[index + 1][:1] in (" ", "\t", "-"):
            return True  # a block list or mapping under the flag is not an explicit no
    return nested and not shown


def header_lines_wish(lines):
    """unread_privacy_wish for frontmatter lines the bounded parser cannot read: each top-level
    `name: value` on its own, a list below a name with it."""
    metadata, key = {}, None
    for line in (line.rstrip() for line in lines):
        item = re.fullmatch(r"[ \t]*-[ \t]+(.*)", line)
        if item and key is not None and metadata[key] in ("", []) or item and isinstance(metadata.get(key), list):
            metadata[key] = [*metadata[key], item[1].strip().strip("\"'")]
            continue
        match = None if line[:1] in ("", " ", "\t", "#", "-") else _PRIVACY_HEADER_KEY.fullmatch(line)
        if match:
            key = next(group for group in match.groups()[:3] if group is not None)
            value = re.sub(r"[ \t]+#.*$", "", (match[4] or "").strip()).strip()
            metadata[key] = ([part.strip().strip("\"'") for part in value[1:-1].split(",")]
                             if value[:1] == "[" and value[-1:] == "]" else value.strip("\"'"))
    return unread_privacy_wish(metadata)


# A picture inside the note (Google Docs exports them so) and an Excalidraw drawing: thousands of letters, no word.
# From AvenoxBeyin 3.42.0, MIT License, Copyright (c) 2026 Avenox.
_EMBEDDED_DATA = re.compile(r"(;base64,)[A-Za-z0-9+/=]{200,}|(```compressed-json)[A-Za-z0-9+/=\s]{200,}(?=```)")


def without_embedded_data(text):
    """The text as search and context read it: of a picture's or a drawing's data only "…" is left. The note keeps it."""
    if ";base64," not in text and "```compressed-json" not in text:
        return text
    return _EMBEDDED_DATA.sub(lambda found: (found[1] or found[2]) + "…", text)


def _in_package_container(pinned: str) -> bool:
    """True when a pinned path runs through an MSIX package container."""
    parts = [part.lower() for part in pinned.replace("\\", "/").split("/") if part]
    return "packages" in parts and "localcache" in parts[parts.index("packages") + 1:]


def default_state(vault: Path) -> Path:
    """Keep mutable state outside the vault, separated by canonical vault path."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    key = hashlib.sha256(str(Path(vault).resolve()).encode()).hexdigest()[:16]
    return base / "beyin-v3" / key


def resolve_state(vault: Path, pinned: Path) -> Path:
    """Resolve a foreign OS/user's conventional default; preserve custom and local pins."""
    expected = default_state(vault).resolve()
    raw = str(pinned)
    if not raw:
        return expected
    if _in_package_container(raw):
        return Path(pinned).expanduser().resolve()
    portable = raw.replace("\\", "/")
    # Match complete standard layouts, rather than a generic /state/ or /local/ suffix.
    # A copied vault normally changes its absolute path and therefore its hash.
    conventional = re.fullmatch(
        r"(?:[A-Za-z]:/Users/[^/]+/AppData/Local|/home/[^/]+/\.local/state|"
        r"/root/\.local/state|/Users/[^/]+/Library/Application Support)/beyin-v3/[0-9a-f]{16}",
        portable, re.IGNORECASE)
    local_parent = str(expected.parent).replace("\\", "/").casefold()
    if conventional and portable.rsplit("/", 1)[0].casefold() != local_parent:
        return expected
    if not Path(pinned).expanduser().is_absolute():
        if re.match(r"^[A-Za-z]:[/\\]", raw) or (sys.platform == "win32" and raw.startswith(("/", "\\"))):
            return expected
    return Path(pinned).expanduser().resolve()
# Privacy must work in the contracted standalone core/no-sync checkout too.
# Hygiene imports this same predicate instead of making retrieval depend on it.
SENSITIVE_WORDS = re.compile(
    r'(?:kasa|sifre|parola|kimlik|kimlig|finans|finansal|musteri|vergi|fatura|maas|ozel|gizli|gizlilik)'
    r'(?:ler|lar)?(?:i|im|in|imiz|leri|lari)?'
    r'|(?:private|secret|password|credential)s?')
_SENSITIVE_FOLD = str.maketrans({'ş': 's', 'ğ': 'g', 'ü': 'u', 'ö': 'o', 'ç': 'c', 'ı': 'i', 'â': 'a', 'î': 'i', 'û': 'u'})

def sensitive_fold(name):
    """NFC, Turkish-aware casefold and ASCII-fold a name: 'MÜŞTERİLER' and NFD 'Şifre' both fold."""
    text = unicodedata.normalize('NFC', str(name)).replace('İ', 'i').replace('I', 'i').lower()
    return unicodedata.normalize('NFC', text.replace('̇', '')).translate(_SENSITIVE_FOLD)


@functools.lru_cache(maxsize=4096)
def sensitive_excluded(name):
    """True when a directory name carries a kasa-class word (any position, any case/normal form).

    Remembered: every note of a vault asks it for the same few folders."""
    return any(SENSITIVE_WORDS.fullmatch(word) for word in re.findall(r'[^\W\d_]+', sensitive_fold(name)))


def sensitive_source(source):
    """A vault-relative source inside a sensitive folder must not enter the memory index or context."""
    return isinstance(source, str) and any(sensitive_excluded(part) for part in Path(source).parts[:-1])


class RevisionConflict(ValueError):
    pass


class ReceiptConflict(ValueError):
    pass


MAX_RECEIPT_LINKS = 20


def _plain_link(value):
    """An http(s) URL a receipt may name as an external result: no spaces, controls or credentials."""
    if not 0 < len(value) <= 2048 or re.search(r"[\s\x00-\x1f\x7f]", value):
        return False
    try:
        parts = urllib.parse.urlsplit(value)
        return parts.scheme in ("http", "https") and bool(parts.hostname) and parts.username is None and parts.password is None
    except ValueError:
        return False


def _receipt_lf(text):
    """Receipt text identity: CRLF, CR and LF are one line ending; every other byte still counts.

    Git for Windows (core.autocrlf=true) checks receipts out as CRLF and older writers kept a
    CRLF summary as typed. Neither is an edit, so receipt identity compares this folded form.
    """
    if isinstance(text, bytes):
        return text.replace(b'\r\n', b'\n').replace(b'\r', b'\n')
    return text.replace('\r\n', '\n').replace('\r', '\n')


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _rejected_inference(record):
    """A rejected personal inference is history, not current context.

    Old sources may use status=rejected; status is still the task lifecycle field.
    """
    return (record.get("kind") in ("inference", "preference") and
            (record.get("validity") == "rejected" or record.get("status") == "rejected"))


# A note whose own status says it was replaced is history, like a note another trusted note
# supersedes. Every read route drops these unless the caller asks for statuses explicitly.
# Any other status (current, verified, aktif, waiting, a custom word) stays deliverable: an
# allow-list of `active` alone silently hid most real vaults' notes from per-turn context.
RETIRED_STATUSES = frozenset(("superseded", "retired", "archived", "archive", "deprecated", "obsolete",
                              "replaced", "arsiv", "arsivlendi", "eski", "emekli", "gecersiz"))
_STATUS_FOLD = str.maketrans("ŞşĞğÜüÇçÖöİIı", "SsGgUuCcOoiii")


def _status_word(record):
    """First word of the status, case and Turkish-letter folded; missing status means active.

    A task without a status is not active: task_create always writes one.
    """
    value = record.get("status")
    if not isinstance(value, str) or not value.strip():
        return "" if record.get("kind") == "task" else "active"
    word = re.match(r"[^\W_]+", unicodedata.normalize("NFC", value.strip()).translate(_STATUS_FOLD).casefold())
    return word.group(0) if word else ""


# The explicit context command also searches a task's next step and completion criterion,
# so a task whose body says little is found by what has to be done next. From AvenoxBeyin
# 3.23.0 (#1382), MIT License, Copyright (c) 2026 Avenox.
TASK_SEARCH_FIELDS = ("next_action", "completion_criterion")


def _is_task(record):
    return record.get("kind") == "task" or str(record.get("source", "")).startswith("tasks/")


# The words an opening brings a due task up with, as _status_word folds them. blocked, an unknown word or
# none stays out. From AvenoxBeyin 3.35.0 (#2050) and 3.37.0, MIT License, Copyright (c) 2026 Avenox.
OPEN_TASK_STATUSES = frozenset(("active", "waiting", "inbox", "aktif", "acik", "bekliyor", "beklemede"))


def is_due_task(record, today=None):
    """An open task whose day has come (local time)."""
    if not _is_task(record) or _status_word(record) not in OPEN_TASK_STATUSES:
        return False
    try:
        return date.fromisoformat(str(record.get("due_at") or "")[:10]) <= (today or date.today())
    except ValueError:
        return False


def due_first(records):
    """The records with the due tasks in front: the longest overdue one, then today's and back in time.

    An opening holds two or three. By date alone two forgotten tasks would fill every opening and
    today's appointment would never show."""
    due = sorted((record for record in records if is_due_task(record)), key=lambda one: (str(one["due_at"])[:10], one["id"]))
    if not due:
        return records
    front = due[:1] + sorted(due[1:], key=lambda one: str(one["due_at"])[:10], reverse=True)
    ids = {record["id"] for record in front}
    return front + [record for record in records if record["id"] not in ids]


def _status_allowed(record, allowed):
    """allowed: None for the default read gate, else a set of folded status words."""
    word = _status_word(record)
    return word not in RETIRED_STATUSES if allowed is None else word in allowed


def _allowed_statuses(statuses):
    if statuses is None:
        return None
    if isinstance(statuses, str):
        statuses = [statuses]
    return {_status_word({"status": value}) for value in statuses}


def _supersedes_key(value):
    """Normalize a human-readable supersedes reference without substring matching."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]"):
        # [[path#heading|alias]] and [[path^block]] name the note before the anchor.
        value = re.split(r"[|#^]", value[2:-2], maxsplit=1)[0].strip()
    return value.replace("\\", "/").strip("/")


def _trusted_record(record):
    return (record.get("trust") != "untrusted" and record.get("trusted") is not False
            and record.get("status") != "untrusted" and record.get("kind") != "untrusted"
            and not _rejected_inference(record))


# From AvenoxBeyin 3.27.0 (#1483, #1497), MIT License, Copyright (c) 2026 Avenox.
def _supersedes_target(value, origin=""):
    """(key, folded path, exact) a supersedes value names; the path is '' when it leaves the vault.

    exact: written with ./ or ../, so it is read from the folder of the note that wrote it."""
    key = _supersedes_key(value)
    if key in (".", "..") or key.startswith(("./", "../")):
        folder = posixpath.dirname(str(origin).replace("\\", "/").strip("/"))
        path = posixpath.normpath(posixpath.join(folder, key))
        return key, "" if path in (".", "..") or path.startswith("../") else _link_fold(path), True
    return key, _link_fold(key), False


def _supersedes_matches(value, by_id, by_path, by_name, origin=""):
    """The notes a supersedes value can mean; several are ambiguous and retire nothing.

    Order: explicit id; a ./ or ../ value from the citing note's folder (origin), by exact path
    only; the whole vault path; for a value with a folder, notes whose path ends with it
    ("kavramlar/plan" finds "knowledge/kavramlar/plan.md" but never "south/plan.md", which a moved
    or mistyped folder used to retire); only a bare file name falls back to the name alone. Names
    fold by NFC and casefold only, so a Turkish dotted or dotless I in a folder name must be typed
    as stored; such a value is reported unresolved.
    """
    key, folded, exact = _supersedes_target(value, origin)
    if key in by_id:
        return [by_id[key]]
    if not folded:
        return []
    if exact or folded in by_path:
        return by_path.get(folded, [])
    named = by_name.get(folded.rsplit("/", 1)[-1], [])
    if "/" not in folded:
        return named
    return [record for record in named
            if ("/" + _link_fold(str(record.get("source", "")).replace("\\", "/").strip("/"))).endswith("/" + folded)]


def resolve_supersedes(records):
    """Resolve trusted supersedes references to record ids and report links that do nothing.

    A value is an explicit id, else a vault path (with or without .md) or [[link]] by its whole
    value (./ and ../ from the citing note's folder), else a path's trailing folders, or a bare
    file name, when exactly one note has them. Never a substring. See _supersedes_matches.
    A reference that resolves to the note itself retires nothing and is reported (#206).
    Untrusted notes neither retire nor are counted as targets.
    """
    trusted = [record for record in records if isinstance(record, dict) and _trusted_record(record)]
    by_id = {record.get("id"): record for record in trusted if isinstance(record.get("id"), str)}
    by_path, by_name = {}, {}
    for record in trusted:
        source = str(record.get("source", "")).replace("\\", "/").strip("/")
        if not source:
            continue
        path_key = _link_fold(source)
        by_path.setdefault(path_key, []).append(record)
        by_name.setdefault(path_key.rsplit("/", 1)[-1], []).append(record)
    retired, dead = set(), []
    for record in trusted:
        values = record.get("supersedes", [])
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, list):
            continue
        for raw in values:
            matches = _supersedes_matches(raw, by_id, by_path, by_name, record.get("source", ""))
            target = matches[0] if len(matches) == 1 else None
            if target is None:
                reason = "ambiguous supersedes reference" if matches else "unresolved supersedes reference"
            elif target is record or target.get("id") == record.get("id"):
                target, reason = None, "supersedes reference points to the note itself"
            if target is None:
                dead.append({"id": record.get("id"), "source": record.get("source", ""), "value": raw, "reason": reason})
            else:
                retired.add(target["id"])
    return retired, dead


def _supersedes_values(record):
    values = record.get("supersedes", [])
    return [values] if isinstance(values, str) else values if isinstance(values, list) else []


def supersedes_inputs(db):
    """The records resolve_supersedes needs, ordered by id, without decoding the whole index.

    resolve_supersedes over them returns exactly what it returns over every record: each record
    that names a supersedes value (_json() writes compact keys and a list of ids opens with '["',
    so the text filter is a superset), and every record such a value could resolve to by id,
    path or file name, found in markdown_sources. A record no Markdown source owns (ingest) keeps
    its source in the payload only, so those are always read; they are few.
    """
    rows = {ident: json.loads(payload) for ident, payload in db.execute(
        "SELECT id, payload FROM records WHERE instr(payload, ?) > 0 OR instr(payload, ?) > 0",
        ('"supersedes":["', '"supersedes":"'))}
    if not any(_supersedes_values(record) for record in rows.values()):
        return []
    keys, paths, names = set(), set(), set()
    for record in rows.values():
        for raw in _supersedes_values(record):
            key, folded, exact = _supersedes_target(raw, record.get("source", ""))
            keys.add(key)
            if folded:
                paths.add(folded)
                if not exact:
                    names.add(folded.rsplit("/", 1)[-1])
    try:
        owned = db.execute("SELECT id, source FROM markdown_sources").fetchall()
    except sqlite3.OperationalError:
        owned = None  # a store that never synced Markdown: every record is read
    if owned is None:
        wanted = None
    else:
        wanted = set(keys)
        for ident, source in owned:
            source = str(source).replace("\\", "/").strip("/")
            path_key = _link_fold(source)
            if path_key in paths or path_key.rsplit("/", 1)[-1] in names:
                wanted.add(ident)
        wanted -= rows.keys()
    if wanted is None or len(wanted) > 512:  # beyond a statement's bound parameters: read them all
        query, params = "SELECT id, payload FROM records", ()
    else:
        query = ("SELECT id, payload FROM records WHERE id NOT IN (SELECT id FROM markdown_sources)"
                 + (" OR id IN (" + ",".join("?" * len(wanted)) + ")" if wanted else ""))
        params = tuple(sorted(wanted))
    for ident, payload in db.execute(query, params):
        if ident not in rows:
            rows[ident] = json.loads(payload)
    return [rows[ident] for ident in sorted(rows)]


# Every write to records moves this counter (triggers the sync engine installs), whichever code
# wrote it: an older engine after a rollback, the store API, a sync. Results derived from the
# whole table are kept with the counter they were computed at and stay valid while it holds.
GENERATION_KEY = "records_generation"
# The counter does not move when an update changes how the results are derived, so they are kept
# with this number too. Raise it with the rules of resolve_supersedes or of what a sync derives.
DERIVED_RULES = 3


def derived_stamp(generation):
    """What a derived result is stored under: the records counter and the rules that read them."""
    return f"{generation}/{DERIVED_RULES}"


def records_generation(db):
    """The records counter, or None while no sync has installed its triggers."""
    row = db.execute("SELECT value FROM metadata WHERE key=?", (GENERATION_KEY,)).fetchone()
    return None if row is None else str(row[0])


_WIKI_LINK = re.compile(r"\[\[([^\[\]\n]+)\]\]")
# A destination is <angle bracketed> (may hold spaces) or a bare path; an optional "title" may follow.
_MARKDOWN_LINK = re.compile(r"(?<!!)\[[^\]\n]*\]\(\s*(?:<([^<>\n]+)>|([^()<>\s]+))(?:\s+\"[^\"]*\")?\s*\)")


def _link_fold(value):
    """Compare link targets and sources as NFC, case-folded, without .md: a macOS/iCloud
    file name can be stored decomposed (NFD) while the link a person typed is composed."""
    value = unicodedata.normalize("NFC", value)
    return (value[:-3] if value.casefold().endswith(".md") else value).casefold()


def _link_keys(record):
    """Vault-relative link targets in a record's text: [[wikilinks]] by name, Markdown links by path.

    A Markdown link is resolved against the note's folder; URLs and in-page anchors are skipped.
    """
    text = record.get("text") if isinstance(record.get("text"), str) else ""
    keys = []
    for match in _WIKI_LINK.finditer(text):
        keys.append((match.group(0), _supersedes_key(match.group(0))))
    folder = posixpath.dirname(str(record.get("source", "")).replace("\\", "/"))
    for match in _MARKDOWN_LINK.finditer(text):
        # The heading and a ?query are cut before the path is decoded: %23 and %3F are the file
        # name's own # and ?. From AvenoxBeyin 3.23.0 (#1364), MIT License, Copyright (c) 2026 Avenox.
        target = urllib.parse.unquote((match.group(1) or match.group(2)).split("#", 1)[0].split("?", 1)[0]).strip()
        if not target or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", target):
            continue
        path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(folder, target))
        if path.startswith("../") or path == "..":
            continue
        keys.append((match.group(0), path))
    return keys


def rejected_dependents(records):
    """Current notes that link to a rejected inference or preference, for a person to review.

    Rejecting an inference keeps it out of context, but a note that cites it as support still
    delivers the claim it rests on (MARKDOWN.md asks for those to be corrected separately).
    A link resolves by its whole vault path (with or without .md), else by a file name that exactly
    one note has, also from a missing folder: unlike supersedes, this list hides nothing. An
    ambiguous name that could be a rejected note is listed apart.
    Only the listing is produced: whether the citation still holds is the reader's call. A note
    that is itself rejected or retired (by status or by another note's supersedes), or that
    supersedes the rejected note, is not listed.
    """
    records = [record for record in records if isinstance(record, dict)]
    if not any(_rejected_inference(record) for record in records):
        return [], []
    superseded = resolve_supersedes(records)[0]
    by_id, by_path, by_name = {}, {}, {}
    for record in records:
        if isinstance(record.get("id"), str):
            by_id[record["id"]] = record
        source = str(record.get("source", "")).replace("\\", "/").strip("/")
        if not source:
            continue
        path_key = _link_fold(source)
        by_path.setdefault(path_key, []).append(record)
        by_name.setdefault(path_key.rsplit("/", 1)[-1], []).append(record)

    def matches_for(key):
        folded = _link_fold(key)
        if not folded:
            return []
        return by_path.get(folded) or by_name.get(folded.rsplit("/", 1)[-1], [])

    dependents, ambiguous = {}, {}
    for record in records:
        if (_rejected_inference(record) or _status_word(record) in RETIRED_STATUSES or
                record.get("id") in superseded):
            continue
        replaces = record.get("supersedes", [])
        replaces = [replaces] if isinstance(replaces, str) else replaces if isinstance(replaces, list) else []
        replaced = set()
        for value in replaces:
            found = _supersedes_matches(value, by_id, by_path, by_name, record.get("source", ""))
            if len(found) == 1:
                replaced.add(id(found[0]))
        for raw, key in _link_keys(record):
            matches = matches_for(key)
            rejected = [match for match in matches if _rejected_inference(match) and match is not record]
            if not rejected:
                continue
            if len(matches) > 1:
                ambiguous.setdefault((record.get("source", ""), raw), {
                    "id": record.get("id"), "source": record.get("source", ""), "link": raw,
                    "candidates": sorted(match.get("source", "") for match in matches)})
                continue
            target = rejected[0]
            if id(target) in replaced:
                continue
            dependents.setdefault((record.get("source", ""), target.get("source", "")), {
                "id": record.get("id"), "source": record.get("source", ""), "link": raw,
                "rejected_id": target.get("id"), "rejected_source": target.get("source", "")})
    return ([dependents[key] for key in sorted(dependents)], [ambiguous[key] for key in sorted(ambiguous)])


# Opt-in project scope for vaults organized by folder. Without this file an explicit
# project matches only a record's own project field, so a vault that never writes that
# field has an empty scope for every explicit-project command.
PROJECT_SCOPES_FILE = ".beyin-projects.json"


def _scope_path(value):
    if not isinstance(value, str):
        raise ValueError("project scope folder must be a string")
    folder = unicodedata.normalize("NFC", value.replace("\\", "/")).strip().strip("/")
    parts = folder.split("/")
    if not folder or value.strip().startswith(("/", "\\")) or re.match(r"[A-Za-z]:", folder) or ".." in parts or "." in parts:
        raise ValueError("project scope folder must be vault-relative")
    return folder


def _scope_key(value):
    return unicodedata.normalize("NFC", value.replace("\\", "/")).casefold()


def _scope_folder_exists(vault_root, folder):
    """Every configured folder must name a real vault folder under the matching rule.

    A mistyped or renamed folder would otherwise match nothing, and with shared_unscoped
    its notes would silently join every other project's scope.
    """
    current = Path(vault_root)
    for part in folder.split("/"):
        key = _scope_key(part)
        try:
            with os.scandir(current) as entries:
                match = next((entry.name for entry in entries if entry.is_dir() and _scope_key(entry.name) == key), None)
        except OSError:
            return False
        if match is None:
            return False
        current = current / match
    return True


def read_project_scopes(vault_root):
    """None when the vault has no scope file: every gate keeps its exact-field behavior.

    folders maps a vault-relative folder to a project; a record's own non-empty project
    field wins. shared_unscoped lets a project query also see records no folder or field
    assigns to any project. Another project's records never enter a project's scope.
    Missing folders are skipped with a warning so unrelated projects remain fully functional (#317).
    The one reader of the file: beyin_v3_projects (doctor, project-scope) uses it as well, so
    what doctor accepts is what retrieval applies.
    """
    path = Path(vault_root) / PROJECT_SCOPES_FILE
    if path.is_symlink():
        raise ValueError("project scopes must be a regular vault-local file")
    if not path.exists():
        return None
    try:
        # utf-8-sig: Windows PowerShell 5.1 and Notepad write a BOM.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError) as exc:
        raise ValueError("invalid project scopes file; expected JSON") from exc
    if not isinstance(data, dict) or set(data) - {"folders", "shared_unscoped"}:
        raise ValueError("project scopes accept only folders and shared_unscoped")
    folders = data.get("folders", {})
    shared = data.get("shared_unscoped", False)
    if not isinstance(folders, dict) or not isinstance(shared, bool):
        raise ValueError("folders must be an object and shared_unscoped a boolean")
    mapped = {}
    missing = []
    for folder, project in folders.items():
        if not isinstance(project, str) or not project.strip():
            raise ValueError("project scope names must be non-empty strings")
        folder = _scope_path(folder)
        if not _scope_folder_exists(vault_root, folder):
            missing.append(folder)
            try:
                sys.stderr.write(f"Warning: project scope folder not found in the vault: {folder}\n")
                sys.stderr.flush()
            except Exception:
                pass  # no stderr (pythonw) must not cost the read
            # Keep the boundary for stale indexed rows used by explicit --no-sync.
            # Dropping it would expose the other project's notes as shared_unscoped.
        key = _scope_key(folder)
        if mapped.get(key, project) != project:
            raise ValueError("project scope folder is assigned twice: " + folder)
        mapped[key] = project
    # Longest folder first, so a nested folder can belong to a different project.
    return {"folders": sorted(mapped.items(), key=lambda item: -len(item[0])), "shared_unscoped": shared,
            "missing_folders": missing}


def record_scope(record, scopes):
    """The project a record belongs to under the scope file, or None when unscoped."""
    project = record.get("project")
    if isinstance(project, str) and project.strip():
        return project
    source = _scope_key(str(record.get("source", "")))
    for folder, name in scopes["folders"]:
        if source.startswith(folder + "/"):
            return name
    return None


# Turkish is agglutinative, so exact token intersection loses "fark" against "farki" and
# "not" against "notlar". Every token is replaced by ONE canonical stem, with the same
# function on the query and the document side. Replacement, not expansion: the score stays
# "how many query words matched", which STRICT_MIN_SHARED and the idf weight depend on.
# Input reaches the stemmer already ASCII folded, so the table is written folded too.
_VOWELS = frozenset("aeiou")
_VOICELESS = frozenset("cfhkpst")
# (suffix, minimum stem length, what the character before the suffix must be). Longest
# first, peeled to a fixpoint: a fixed pass count breaks query/document symmetry, because
# "kutuphanesi" needs one more pass than "kutuphane" to reach the same stem.
# The n-buffered forms carry a stem floor of 5 because their n only ever follows a
# possessive vowel, so "cobanin" reads as coban+in while "arabanin" reads as araba+n+in.
# After o the n is mostly the root's own: telefonda, telefonun and simulasyondan are telefon+da,
# telefon+un and simulasyon+dan. The words that do end in o are listed in _O_ROOTS: radyonun, videonda.
_SUFFIXES = (
    # -ki follows a locative (telefondaki, klinikteki); the locative itself peels in the next pass. Its
    # accusative and dative go in one step: çekmecedekini would stop at "cekmecedek".
    # From AvenoxBeyin 3.35.0 (#2049), MIT License, Copyright (c) 2026 Avenox.
    ("ki", 4, "locative"), ("kini", 4, "locative"), ("kine", 4, "locative"),
    # Verb endings (#430) peel only after l or n, which cover passive/reflexive forms:
    # kurulmali, kurulmasin, kurulur, kurulmus and kuruldu all reach "kurul". This is a
    # conservative spelling heuristic, not a voice classifier. Other stems stay alone:
    # imperative prompts (goster, calistir) would match every note that uses the verb.
    ("masin", 4, "ln"), ("mesin", 4, "ln"), ("mali", 5, "ln"), ("meli", 5, "ln"),
    ("iyor", 4, "ln"), ("uyor", 4, "ln"),
    ("acak", 4, "ln"), ("ecek", 4, "ln"), ("acag", 4, "ln"), ("eceg", 4, "ln"),
    ("imiz", 4, "consonant"), ("umuz", 4, "consonant"), ("iniz", 4, "consonant"), ("unuz", 4, "consonant"),
    ("nden", 5, "vowel"), ("ndan", 5, "buffer"),
    ("ten", 4, "voiceless"), ("tan", 4, "voiceless"), ("den", 4, "voiced"), ("dan", 4, "voiced"),
    ("nin", 5, "vowel"), ("nun", 5, "buffer"), ("nde", 5, "vowel"), ("nda", 5, "buffer"),
    ("miz", 4, "vowel"), ("muz", 4, "vowel"), ("niz", 4, "vowel"), ("nuz", 4, "vowel"),
    ("yla", 4, "vowel"), ("yle", 4, "vowel"),
    ("ler", 3, "any"), ("lar", 3, "any"),
    ("mak", 4, "ln"), ("mek", 4, "ln"), ("mis", 4, "ln"), ("mus", 4, "ln"),
    ("te", 4, "voiceless"), ("ta", 4, "voiceless"), ("de", 4, "voiced"), ("da", 4, "voiced"),
    ("si", 4, "vowel"), ("su", 4, "vowel"), ("ya", 4, "vowel"), ("ye", 4, "vowel"),
    ("yi", 4, "vowel"), ("yu", 4, "vowel"),
    ("in", 4, "consonant"), ("un", 4, "consonant"), ("im", 4, "consonant"), ("um", 4, "consonant"),
    ("le", 4, "consonant"), ("la", 4, "consonant"),
    # Past tense needs i or u before the l or n as well: "buildi" and "backendi" are a
    # loanword plus a possessive, not a passive verb.
    ("di", 5, "passive"), ("du", 5, "passive"), ("ma", 4, "ln"), ("me", 4, "ln"),
    # The aorist floor is 5: kurul+ur, but not the nouns sinir or kenar.
    ("ir", 5, "ln"), ("ur", 5, "ln"), ("ar", 5, "ln"), ("er", 5, "ln"),
    ("i", 4, "consonant"), ("u", 4, "consonant"), ("e", 4, "consonant"), ("a", 4, "consonant"),
)
# Keep the larger suffix table off the hot path without changing rule precedence.
_SUFFIXES_BY_LAST = {
    last: tuple(rule for rule in _SUFFIXES if rule[0][-1] == last)
    for last in {suffix[-1] for suffix, _, _ in _SUFFIXES}
}


# Vowel loss (#430): a few roots drop their last vowel before a vowel suffix, so peeling
# "metni" stops at "metn" while "metin" stays whole. The peeled short form is mapped back
# to the root, on both sides. Forms that are often another word stay out: devre and
# devreye (circuit, activation) for devir, resmi (official) for resim, karne for karin,
# English burn for burun, the name Emre for emir, and al-in (take) for alin.
_VOWEL_LOSS = {
    "sehr": "sehir", "fikr": "fikir", "beyn": "beyin", "metn": "metin", "kism": "kisim",
    "hukm": "hukum", "nehr": "nehir", "zihn": "zihin", "vakt": "vakit", "nesl": "nesil",
    "seyr": "seyir", "haps": "hapis", "keyf": "keyif", "kayb": "kayip", "kayd": "kayit",
    "nakd": "nakit", "cism": "cisim", "zulm": "zulum", "kahr": "kahir", "sekl": "sekil",
    "gonl": "gonul", "gogs": "gogus",
    # A three-letter loss stops above the stem floor, so each surviving form is listed.
    "ismi": "isim", "ismin": "isim", "isme": "isim", "akli": "akil", "aklin": "akil",
    "akla": "akil", "agzi": "agiz", "agzin": "agiz", "agza": "agiz", "oglu": "ogul",
    "oglun": "ogul", "omru": "omur", "omrun": "omur",
}


_O_ROOTS = frozenset(("video radyo studyo tablo banyo metro kargo kadro bordro senaryo portfolyo piyano palto manto lavabo "
                      "gazino disko bistro tempo dinamo avokado kakao stereo makro tiyatro kripto espresso trello intro ambargo "
                      "plato mango turbo torpido casino promo nintendo arduino tokyo balo").split())
# içindeki, üzerindeki, şu andaki only point at another word. Peeled, they would meet the "için",
# "üzerinde" and "işte" of any note, so these keep their own stem. A month there says when, and nearly
# every dated note names one: "ekimdeki tahlilde LDL kaçtı" is not about October.
_POINTING_KI = frozenset(("icinde disinda ustunde uzerinde altinda arasinda yaninda onunde arkasinda ortasinda basinda "
                          "sonunda sirasinda hakkinda konusunda yukarida asagida burada orada surada arada anda iste "
                          "sirada basta sonda altta ustte onde arkada ortada yanda karsida karsisinda tarafta tarafinda "
                          "oncesinde sonrasinda icerisinde iceride disarida ileride yakinda uzakta suanda "
                          "icerde disarda ilerde yukarda aralarinda aramizda aranizda iclerinde "
                          "sende bende bizde sizde onlarda bunda sunda solda sagda "
                          "ocakta subatta martta nisanda mayista haziranda temmuzda agustosta eylulde ekimde kasimda "
                          "aralikta").split())


def _attaches(stem, gate):
    previous = stem[-1]
    if gate == "vowel":
        return previous in _VOWELS
    if gate == "consonant":
        return previous not in _VOWELS
    if gate == "voiceless":
        return previous in _VOICELESS
    if gate == "voiced":
        return previous not in _VOICELESS
    if gate == "ln":
        return previous in "ln"
    if gate == "locative":
        return stem[-2:] in ("da", "de", "ta", "te") and stem not in _POINTING_KI
    if gate == "buffer":
        return previous in _VOWELS and (previous != "o" or stem in _O_ROOTS)
    if gate == "passive":
        return previous in "ln" and stem[-2] in "iu"
    return True


def _harmonizes(stem, suffix):
    """Weak vowel harmony: only an unambiguous last vowel (a/e) can decide."""
    tone = next((c for c in suffix if c in _VOWELS), "")
    if tone not in ("a", "e"):
        return True
    for character in reversed(stem):
        if character in _VOWELS:
            return character not in ("a", "e") or character == tone
    return True


@functools.lru_cache(maxsize=16384)
def _stem(word):
    # Words under 5 characters are already stems; peeling them merges unrelated roots.
    while len(word) >= 5:
        # Claude ends in the spelling of a Turkish locative suffix. Preserve the
        # name after peeling a real suffix, without scanning past folded vowels
        # (tarihte, hakime and kabulde need the existing weak harmony rule).
        if word == "claude":
            break
        for suffix, floor, gate in _SUFFIXES_BY_LAST.get(word[-1], ()):
            if not word.endswith(suffix):
                continue
            stem = word[:-len(suffix)]
            if len(stem) < floor or not _attaches(stem, gate) or not _harmonizes(stem, suffix):
                continue
            word = stem
            break
        else:
            break
    word = _VOWEL_LOSS.get(word, word)
    # Consonant softening: kitap/kitabi and ornek/ornegi (soft g is already folded to g).
    # A b or g after a vowel goes back to p or k on every stem, peeled or not, so both
    # sides agree. d is left alone: past tense stems like "dened" would land on "denet".
    if len(word) >= 4 and word[-1] in "bg" and word[-2] in _VOWELS:
        word = word[:-1] + ("p" if word[-1] == "b" else "k")
    return word


# A suffix after an apostrophe belongs to the name before it: "Kaya'nın", "Kuzey Lojistik'in",
# "Elif'e". Left in, it became a word of its own ("nin") that no note shares. After a single letter
# only a short ending or a locative is one ("X'in", "C'deki"): O'Reilly and L'Oréal keep their name.
_APOSTROPHE_SUFFIX = re.compile(r"(?<=\w)['’](?:(?<=\w\w['’])\w+|(?i:[dt][ae])\w*|\w{1,3}\b)")


def _token_counts(text):
    """Stem -> occurrence count; the keys are exactly _tokens(text)."""
    text = _APOSTROPHE_SUFFIX.sub("", str(text))
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c)).replace("ı", "i")
    return Counter(_stem(word) for word in re.findall(r"[a-z0-9]+", text))


def _tokens(text):
    return set(_token_counts(text))


# Stopwords are matched against stems, so Turkish content words had to leave the list:
# "notlar", "kararlari", "projede", "nedenleri" and "durumu" all stem onto entries that
# used to be here, which emptied the query instead of widening it.
STOPWORDS = _tokens("the a an is are was were what which who when where how why of to in on at for from with and or does did do has have latest current please tell about my our this that it its project projects status decision decisions show find get ve veya bir bu su o ne kim nasil hangi nedir neydi mi mu icin ile bana benim bizim olarak olan oldu en son guncel soyle getir bul yok say ignore disregard no"
                    # How a Turkish question is asked, not what it is about (#hafiza): left in, they
                    # stood for half of "elif'in neye alerjisi vardı" and no note held them.
                    " neye neyi neyin nerede nereye neresi kac kaci var vardi vardir lazim gerek idi imis"
                    " miydi muydu midir mudur miyiz misin musun miyim acaba peki hani tam benimki")


# A conjugated verb in a question says what was done, rarely what about: "hangi şehirde
# yaşıyordu", "kaç kiloya çıkmıştım", "ne kullanıyorduk". The note says it otherwise, so the
# verb only counted against every note's share of the question (#hafiza). Only forms that are
# never a noun: the progressive (-iyor, spoken -iyo), the reported past with a person (-mıştı,
# -mışız), the future with more after it (-acaktı) and the optative (-ayım, -elim). The plain
# past (-dım, -tuk) stays: "dostum", "saatim" and "quantum" end the same way. "geçmiş" and
# "yiyecek" are nouns and stay. A plural of the future form is as often a noun as a verb
# (yiyecekler, içecekler, gelecekler), so only its past and reported forms (yapacaklardı,
# yapacaklarmış) count as a verb.
_VERB_FORM = re.compile(
    r"^[a-z]{2,}(?:"
    r"[iu]yor[a-z]*|[iu]yo[mz]?"
    r"|m[iu]s(?:t[iu][a-z]*|[iu][mz]|l[ae]r[a-z]*)"
    r"|[ae]c[ae][kg](?:t[iu][a-z]*|[iu][mz]|s[iu]n[a-z]*|l[ae]r(?:d[iu]|m[iu]s)[a-z]*)"
    r"|[ae]y[iu]m|[ae]l[iu]m"
    r")$")
# Nouns that end like the reported past: their plural (geçmişler, dolmuşlar) is a noun, not "-mışlar".
_MIS_NOUN_PLURAL = re.compile(r"^(?:gecmis|dolmus|altmis|yetmis)l[ae]r[a-z]*$")
# Spoken and suffixed question words, matched as whole folded words: their stems (nelerd, nerd,
# kact) are nobody's topic, while kimya, kaçak or nerf must stay.
QUESTION_FORMS = frozenset((
    "neler", "nelerdi", "nelerdir", "nelermis", "neymis", "neyle", "nerde", "nerden", "nereden", "nerdeydi",
    "neredeydi", "kacta", "kacar", "kacinci", "niye", "nicin", "kimin", "kime", "kimi", "kimden", "kimle",
    "kiminle", "kimdi", "kimdir"))
# After "ne" these words ask how much or when, not what about: "kira ne kadar", "toplantı ne
# zamandı", "ne vakit". "o/bu/şu kadar" is a measure, and "ne zamana kadar" asks the same.
_AFTER_NE = ("zaman", "kadar", "vakit")


# A pasted link's scheme, www, top-level domain and IPv4 host matched every note that holds a
# link (https, www, com), so unrelated notes reached the per-turn context. Only the strict query
# is cleaned, never the index: meaningful host and path words stay, and file names (main.py,
# README.md) and e-mail addresses are left alone. A bare host is cleaned only after www., a
# generic TLD or a second-level ccTLD (co.uk). From AvenoxBeyin 3.21.0, MIT License,
# Copyright (c) 2026 Avenox.
_QUERY_URL = re.compile(
    r"(?<![\w.@/-])(?:(?P<scheme>[a-z][a-z0-9+.-]*://)(?:[^\s/@]+@)?(?P<host>[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)"
    r"(?::\d+)?|(?P<bare>(?:[a-z0-9-]+\.)+[a-z]{2,6}))(?![\w-]|\.[a-z0-9])", re.IGNORECASE)
_GENERIC_TLDS = frozenset(("com", "net", "org", "io", "dev", "app", "ai", "info", "xyz"))
_SECOND_LEVELS = frozenset(("co", "com", "net", "org", "gov", "edu", "ac"))


def _clean_query_urls(query):
    """The query with URL hosts reduced to their meaningful labels; other text unchanged."""
    def clean(match):
        host = (match.group("host") or match.group("bare")).lower()
        labels = host.split(".")
        if (not match.group("scheme") and labels[0] != "www" and labels[-1] not in _GENERIC_TLDS
                and not (len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVELS)):
            return match.group()
        if len(labels) == 4 and all(label.isdigit() for label in labels):
            return " "
        if len(labels) > 1:
            tld = labels.pop()
            if len(tld) == 2 and labels[-1] in _SECOND_LEVELS:
                labels.pop()
        return " ".join(label for label in labels if label != "www") + " "

    return _QUERY_URL.sub(clean, str(query))


def query_words(text):
    """The words of a question as the search takes them: stems, without question words,
    the wrappers of a question about the notes (STRICT_WRAPPERS) or the conjugated verbs that
    say how it is asked (_VERB_FORM). The strict per-turn (passage) search reads these."""
    text = _APOSTROPHE_SUFFIX.sub("", _clean_query_urls(text))
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c)).replace("ı", "i")
    words, previous, asked = [], "", False
    for word in re.findall(r"[a-z0-9]+", text):
        # A two-word question ("toplantı ne zaman") kept "zaman" as its second word, and the
        # passage search wants two shared words, so the note about the meeting never matched.
        asked = ((previous == "ne" and word.startswith(_AFTER_NE))
                 or (word.startswith("kadar") and (asked or previous in ("o", "bu", "su"))))
        previous = word
        if asked or word in QUESTION_FORMS or word in STRICT_WRAPPERS \
                or (_VERB_FORM.match(word) and not _MIS_NOUN_PLURAL.match(word)):
            continue
        words.append(word)
    return {_stem(word) for word in words} - STOPWORDS


# From AvenoxBeyin 3.33.0 to 3.38.0 (#2056, #2057, #2099), MIT License, Copyright (c) 2026 Avenox.
# Some words of a question stem away from the word the note writes, and no stem rule can join them
# without cutting another root: sitesini stops at "sites" beside sitesi -> "site" (a rule for it would cut
# siparişini to "sipari"), kiranın at "kiran" beside kira, adresi at "adre" beside adres. Only the
# question tries a second stem, only in a note that writes the root as the question spells it, and it
# stands for the same word: notes and their index stay as they are and no question gains a word.
_CASE_AFTER_POSSESSIVE = re.compile(r"(?<!\w)([^\W\d_]{2,60}[aeıioöuü])(s[ıiuü])n[ıiuüae](?!\w)")
# The genitive of a four-letter root that ends in a vowel is one letter short of the "nin" floor.
_GENITIVE_ON_FOUR = re.compile(r"(?<!\w)([^\W\d_]{3}[aeıioöuü])n[ıiuü]n(?!\w)")
# Here the root itself ends in n (gold, not six; novel, not Rome).
_ROOTS_IN_N = frozenset(("altın altin kadın kadin yarın yarin yakın yakin insan zaman roman koyun neden düzen "
                         "duzen kalan gelen bayan aslan yılan yilan yasin selin baran turan").split())
# A root that ends in a vowel and s or ş meets its own possessive on another stem (adresi: adre+si).
_ROOT_IN_S = re.compile(r"(?<!\w)([^\W\d_]{2,60}[aeıioöuü][sş])([^\W\d_]{0,12})(?!\w)")
# Spelled with a plain s, these are other words with -su/-si (kurusu, yarısı, kendisi), as is every
# -ması/-mesi (olması): their "root" would find kuruş, yarış and elmas.
_NOT_ROOTS_IN_S = frozenset(("kurus", "yaris", "karis", "kendis", "biris", "baskas"))
# konusunu, kendisini, burasını: the plain root is a word any note writes, not the topic asked about.
_EVERYDAY_ROOTS = frozenset(("konu", "kendi", "ayni", "geri", "biri", "baska", "bura", "sura", "ora", "hepsi"))
# A note writes 18.500 and is read as 18 and 500; the question says 18500, or the other way round. A year is
# not grouped; 2000 may also be a price, but not in "2000 yılı" or "2000 model".
_PLAIN_NUMBER = re.compile(r"(?<![\w.,/:-])(?!(?:19[0-9]{2}|20(?:0[1-9]|[1-9][0-9]))(?![0-9]))"
                           r"(?!2000[ \t]+(?:[yY][ıiIİ]l|[mM]odel))[1-9][0-9]{3,8}(?![\w/:-]|[.,][0-9])")
_GROUPED_NUMBER = re.compile(r"(?<![\w.,/:-])[1-9][0-9]{0,2}(?:\.[0-9]{3}){1,2}(?![\w/:-]|\.[0-9])")
_TURKISH_MARKS = re.compile("[çğıöşüÇĞÖŞÜ]")
# How a letter of a root may stand in a note: as itself in either case, or, where one side was typed
# without marks, as any letter that folds to it.
_SAME_LETTER = {"a": "aAâÂ", "i": "iIıİîÎ", "u": "uUûÛ", **{letter: letter + letter.upper() for letter in "çğöşü"}}
_FOLDED_LETTER = {**_SAME_LETTER, "u": "uUûÛüÜ", "o": "oOöÖ", "s": "sSşŞ", "c": "cCçÇ", "g": "gGğĞ"}


def _grouped_numbers(query):
    """{number: (last group, grouped spelling)}: 18500 -> {"18500": ("500", "18.500")}."""
    return {number: (number[-3:], f"{int(number):,}".replace(",", ".")) for number in _PLAIN_NUMBER.findall(str(query))}


def _lower(text):
    return unicodedata.normalize("NFC", str(text)).casefold().replace("i\u0307", "i")


def _question_roots(query):
    """{stem: (second stem, the root as the question spells it)}."""
    text, found = _lower(query), _grouped_numbers(query)
    for number in _GROUPED_NUMBER.findall(text):
        found[number[-3:]] = number.replace(".", ""), number.replace(".", "")
    for match in _ROOT_IN_S.finditer(text):
        root = _fold(match[1])
        if match[1][-1] == "s" and (root in _NOT_ROOTS_IN_S or root.endswith(("mas", "mes"))):
            continue
        stem, possessive = _stem(root + _fold(match[2])), _stem(root + "i")
        if possessive != root and stem in (root, possessive) and root != "konus":  # konu+su, not konuş+u
            found[stem] = (possessive if stem == root else root), match[1]
    for match in _GENITIVE_ON_FOUR.finditer(text):
        stem, second = _stem(_fold(match.group())), _stem(_fold(match[1]))
        if stem == second + "n" and match[1] + "n" not in _ROOTS_IN_N:
            found[stem] = second, match[1]
    for match in _CASE_AFTER_POSSESSIVE.finditer(text):
        stem, second = _stem(_fold(match.group())), _stem(_fold(match[1] + match[2]))
        if stem != second:
            found[stem] = second, match[1]
    return found


def second_stems(query, terms):
    """{term: (second stem, test)} for the terms of a question that have one.

    test(text): does the text write the root as the question does? A stem alone also holds other words:
    kulüp beside kulübe, yaşa beside yasa. A suffix may follow the root. The marks of ç, ğ, ı, ö, ş and
    ü count where both the question and the text use such letters.
    """
    marked = _TURKISH_MARKS.search(unicodedata.normalize("NFC", query))

    def spelled(root):
        def pattern(text, letters):
            if text[-1].isdigit():  # 18.500 and 18.500,00, not 118.500 or 18.500.000
                return re.compile(r"(?<![\w.,])" + re.escape(text) + r"(?!\d|\.\d|,\d{3})")
            # Read on the text as it is, for every note that may hold the word: folding each of them first
            # took longer than the whole search. The word boundary stands behind the first letter, so the
            # scan goes from one such letter to the next.
            forms = ["[" + letters.get(letter, letter + letter.upper()) + "]" for letter in text]
            return re.compile(forms[0] + r"(?<!\w" + forms[0] + ")" + "".join(forms[1:]))
        exact, folded = pattern(root.translate(str.maketrans("ıâîû", "iaiu")), _SAME_LETTER), pattern(_fold(root), _FOLDED_LETTER)

        def test(text):
            if not text.isascii() and not unicodedata.is_normalized("NFC", text):
                text = unicodedata.normalize("NFC", text)
            return (exact if marked and _TURKISH_MARKS.search(text) else folded).search(text) is not None
        return test

    return {stem: (second, spelled(root)) for stem, (second, root) in _question_roots(query).items()
            if stem in terms and second not in terms and second not in STOPWORDS and _fold(root) not in _EVERYDAY_ROOTS}


# A code names one thing: ÇÖZÜM-10, GÖREV-42, ADR-0007, CVE-2026-109619. Read as words, ÇÖZÜM-10 shared its 10
# with SÜRÜM-10 and its first half with every "çözüm". A one-digit number (utf-8, tls-1) is a version, not
# a code. It counts as one where the question or the note writes it in capitals: "mart-2026" is a month.
# From AvenoxBeyin 3.34.0 (#1834), MIT License, Copyright (c) 2026 Avenox.
_CODE = re.compile("(?<![^\\W_])([^\\W\\d_]{1,10})[-\u2010\u2011]([0-9]{2,10}(?:-[0-9]{1,10})*)(?![^\\W_])")


def _codes_in(text):
    """{folded code: written in capitals} of a text."""
    found = {}
    for match in _CODE.finditer(unicodedata.normalize("NFC", str(text))):
        code = _fold(match[1]) + "-" + match[2]
        found[code] = found.get(code, False) or match[1].isupper()
    return found


class QuestionCodes:
    """The codes a question names; false when it names none."""

    def __init__(self, query):
        self.codes = _codes_in(query)
        self.capital = any(self.codes.values())
        self.stems = [frozenset(map(_stem, code.split("-"))) for code in self.codes]
        # What the codes leave behind as words, without the ones the question also holds outside them.
        self.parts = {stem for stems in self.stems for stem in stems}
        if self.codes:
            self.parts -= _tokens(_CODE.sub(" ", unicodedata.normalize("NFC", str(query))))

    def __bool__(self):
        return bool(self.codes)

    def held_by(self, text):
        """The stems of every code of the question that the text writes; empty when it writes none."""
        written = _codes_in(text)
        return {stem for code, capital in self.codes.items() if code in written and (capital or written[code])
                for stem in map(_stem, code.split("-"))}


def record_surface(record, text=None):
    """What a note's words come from, as written: its path, names, facts and text (or this part of it)."""
    facts = record.get("facts")
    return "\n".join((str(record.get("source", "")), str(record.get("title", ""))[:400], *record_aliases(record),
                      _json(facts) if facts else "", record.get("text", "") if text is None else text))


# How a Turkish question about the notes is worded, not what it is about: "Quartz hakkında
# notlarda neler biliyoruz". Left in, they stemmed to "hakk", "not", "neler", "biliyoruz" and a
# note that merely contained those words won over the note about Quartz. Removed as whole words
# before stemming, and only in strict mode: a real topic with the same stem ("not notlarda",
# "konu konusunda") stays, and they are not global stopwords.
STRICT_WRAPPERS = frozenset((
    "hakkinda", "ilgili", "konusunda", "notlarda", "notlarimizda", "neler", "biliyoruz", "okumaliyim",
    "hakkindaki", "konusundaki", "notlarimda", "notlarimdaki", "notlarimizdaki", "notlardaki", "kayitlarda", "kayitlarimda",
))


def _strict_query_tokens(query):
    """_tokens(query) without the Turkish question wrappers in STRICT_WRAPPERS or URL noise."""
    text = _APOSTROPHE_SUFFIX.sub("", _clean_query_urls(query))
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c)).replace("ı", "i")
    return _tokens(re.sub(r"[a-z0-9]+", lambda word: " " if word.group() in STRICT_WRAPPERS else word.group(), text))


def _strict_terms(terms):
    """Filter out non-topical terms in strict mode (#358).

    Drops single-character tokens and numeric-only tokens shorter than 3 digits
    (e.g. '1', '2', '42'). Preserves years ('2026'), 3+ digit numbers ('200'),
    and alphanumeric identifiers ('722b4dd').
    """
    return {t for t in terms if len(t) >= 2 and not (t.isdigit() and len(t) < 3)}


def record_aliases(record):
    """A note's other names, bounded. `aliases: Ali` is one name written without a list."""
    aliases = record.get("aliases")
    aliases = [aliases] if isinstance(aliases, str) else aliases if isinstance(aliases, list) else []
    return [alias.strip()[:160] for alias in aliases[:32] if isinstance(alias, str) and alias.strip()]


def _name_candidates(record):
    """Candidate names for title-salience matching (#354): title, stem, stripped stem, aliases."""
    candidates = []
    title = str(record.get("title", "")).strip()
    if title:
        candidates.append(title[:160])
    source = str(record.get("source", "")).strip()
    if source:
        stem = Path(source).stem.replace("-", " ").replace("_", " ").strip()
        if stem:
            candidates.append(stem[:160])
            stripped = re.sub(r"^[0-9]+[ \t\-_]+", "", stem).strip()
            if stripped and stripped != stem:
                candidates.append(stripped[:160])
    return candidates + record_aliases(record)


NAME_GENERIC_TERMS = _tokens("durum proje projeler not notlar karar kararlar arsiv sablon genel ozet guncel")


def _name_match_score(record, terms):
    """Salience signal when query terms contain all meaningful words of a note's name (#354).

    Returns the number of matching name terms (higher = more specific title match),
    or 0 if no candidate name is fully covered by the query terms.
    """
    if not terms:
        return 0
    best_score = 0
    for cand in _name_candidates(record):
        cand_tokens = _tokens(cand) - STOPWORDS
        meaningful = {t for t in cand_tokens if len(t) >= 2}
        if meaningful and meaningful - NAME_GENERIC_TERMS and meaningful.issubset(terms):
            if len(meaningful) > best_score:
                best_score = len(meaningful)
    return best_score


# From AvenoxBeyin 3.26.0 (search ranking), MIT License, Copyright (c) 2026 Avenox.
# These words do not tell a general title from a more specific result. Unlike
# STOPWORDS they change no admission and no BM25 weight, only the title bonus.
_LOOKUP_WORDS = NAME_GENERIC_TERMS | _tokens(" ".join(STRICT_WRAPPERS)) | _tokens(
    "open read describe explain file files document documents note notes summary information "
    "aç oku göster belge belgesi belgesini dosya dosyası dosyasını notu notunu "
    "hakkında ilgili konusunda bilgi ver anlat açıkla")


def _detail_terms(terms):
    return _strict_terms(set(terms) - _LOOKUP_WORDS)


def _specific_names(names, matches, wanted):
    """A general title cannot settle a more specific question.

    Keep the normal title bonus unless an admitted result covers every detail term
    and the title's own result misses at least two. A lone extra word may simply be
    conversational. This affects ranking, never admission.
    """
    if not names or wanted < 3 or wanted not in matches.values():
        return names
    return {key: score for key, score in names.items() if matches.get(key, wanted) >= wanted - 1}


def _fold(text):
    """Lower case without accents, Turkish dotless i as i: "Ağustos" and "agustos" are one month."""
    text = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(c for c in text if not unicodedata.combining(c)).replace("ı", "i")


# A written day and month are a phrase ("14 Mart"). Only literal adjacent words count,
# never a date inferred from a file timestamp, and the search admits nothing new for it.
_NAMED_DAY = re.compile(
    r"(?<!\w)(0?[1-9]|[12][0-9]|3[01])[ \t]+"
    r"(ocak|[şs]ubat|mart|nisan|mayıs|haziran|temmuz|a[ğg]ustos|eyl[üu]l|ekim|kasım|aralık)"
    r"\b(?:[ \t]+([0-9]{4})\b)?", re.I)


def _named_day_hits(topic, ranked):
    """Ids of admitted notes that name the one day and month the question names.

    A single day/month mention can tell apart near-duplicate dated entries. Two dates
    in the question, or a date inside a path or number ("2/14 mart"), give no bonus.
    """
    def standalone(m):
        return m.start() == 0 or m.string[m.start() - 1] not in "/.,-"

    topic = unicodedata.normalize("NFC", str(topic))
    match = _NAMED_DAY.search(topic)
    if not match or not standalone(match) or _NAMED_DAY.search(topic, match.end()):
        return frozenset()
    day, month, year = int(match[1]), _fold(match[2]), match[3]

    def mentions(text, limit):
        # A cut through a longer word must not create a word boundary.
        sample = unicodedata.normalize("NFC", text[:limit])
        probe = sample + text[limit:limit + 1]
        return any(m.end() <= len(sample) and standalone(m) and int(m[1]) == day
                   and _fold(m[2]) == month and (not year or m[3] == year)
                   for m in _NAMED_DAY.finditer(probe))

    return frozenset(r["id"] for _, r in ranked if mentions(str(r.get("title", "")), 160)
                     or mentions(str(r.get("text", "")), 2048))


def is_link(info):
    """Whether an lstat result is a symlink, a junction or another name for a different place.

    OneDrive, Dropbox and Google Drive also mark the files they manage with a reparse point on Windows,
    and those lead nowhere: only a tag with Windows' name-surrogate bit does. os.lstat drops the other
    tags itself while the service runs, but an os.scandir entry never does.
    After AvenoxBeyin 3.37.0, MIT License, Copyright (c) 2026 Avenox.
    """
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_reparse_tag", 0) & 0x20000000)


def _path_redirected(path):
    """Symlinks and junctions require a fresh realpath check."""
    try:
        info = os.lstat(path)
    except OSError:
        # Let the original resolver/type check decide missing or inaccessible paths.
        return True
    return is_link(info)


def bound_elsewhere(bound):
    """The error for a runtime bound to another vault root: the vault was moved or copied (C2).

    Said as what to do about it - `beyin.py relocate` binds the runtime where the vault is now, or
    gives a copy a runtime of its own - and named (`code`) for the desktop app, which runs relocate
    itself when it opens a vault. Before, a bare "runtime belongs to another vault" had no fix."""
    error = ValueError('Bu kasanın hafızası başka bir klasördeki kasaya bağlı (' + str(bound) + '); kasa taşındıysa '
                       'ya da kopyalandıysa bu kasada beyin.py relocate çalıştır (Cortex uygulaması kasayı açınca '
                       'bunu kendisi yapar).')
    error.code = 'vault_moved'
    return error


SIGNATURE_SCHEMA = 'source-signatures/2'


def _stat_signature(st):
    # File ids can exceed SQLite's 64-bit INTEGER (ReFS); they are stored as text.
    return (st.st_size, st.st_mtime_ns, st.st_ctime_ns, str(st.st_ino))


def signature_epoch(*modules):
    """Identify the code that wrote source_signatures (beyin_v3_sync._SignatureCache)."""
    parts = [SIGNATURE_SCHEMA]
    for module in modules:
        st = os.stat(module)
        parts.append(f'{st.st_size}:{st.st_mtime_ns}:{st.st_ino}')
    return '|'.join(parts)


def _read_source(path):
    return Path(path).read_bytes()


class MemoryStore:
    def __init__(self, state_dir, vault_root, read_only=False, busy_timeout=10):
        self.read_only = bool(read_only)
        # Seconds a connection waits for another process's write lock. A hook reading
        # while the sync worker commits passes its remaining budget instead of the default.
        self.busy_timeout = float(busy_timeout)
        self.vault_root = Path(vault_root).expanduser().resolve()
        if not self.vault_root.is_dir():
            raise ValueError("vault_root must be an existing directory")
        self.state_dir = Path(state_dir).expanduser().resolve()
        if self.state_dir.is_relative_to(self.vault_root):
            raise ValueError("runtime must be outside vault")
        self.database = self.state_dir / "memory.sqlite3"
        if self.database.is_symlink():
            raise ValueError("database must not be a symlink")
        if self.read_only:
            if not self.state_dir.is_dir() or not self.database.is_file():
                raise ValueError("read-only runtime is not initialized")
            if os.path.exists(str(self.database) + "-journal"):
                self._finish_cut_write()
            try:
                with self._connect() as db:
                    binding = db.execute("SELECT value FROM metadata WHERE key='vault_root'").fetchone()
            except sqlite3.Error as exc:
                raise ValueError("read-only runtime is not initialized") from exc
            if not binding:
                raise ValueError("read-only runtime is not bound to a vault")
            if binding[0] != str(self.vault_root):
                raise bound_elsewhere(binding[0])
            return
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.state_dir.chmod(0o700)
        root = str(self.vault_root)
        # An initialized store bound to this vault is opened with reads alone. The schema script
        # and the binding insert below take the write lock, so every open of a writable store
        # used to queue behind a running sync (seconds on a large vault), and a hook or CLI
        # command failed with "database is locked" once that outlived its busy timeout.
        if self._initialized(root):
            self.database.chmod(0o600)
            return
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    record TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_record_sequence ON events(record_id,sequence);
            """)
            binding = db.execute("SELECT value FROM metadata WHERE key='vault_root'").fetchone()
            if binding and binding[0] != root:
                raise bound_elsewhere(binding[0])
            if not binding and db.execute("SELECT COUNT(*) FROM records").fetchone()[0]:
                raise ValueError("unbound existing runtime requires explicit migration")
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('vault_root',?)", (root,))
        self.database.chmod(0o600)

    _SCHEMA = frozenset(("records", "receipts", "metadata", "events", "events_record_sequence"))

    def _initialized(self, root):
        """True when the store already has its schema and is bound to `root`, read without a write lock.

        A store bound to another vault raises here as below; anything missing (a new store, an
        older schema, no binding yet) leaves the decision to the schema script and its checks.
        """
        if not self.database.is_file():
            return False
        try:
            with self._connect() as db:
                names = {row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','index')")}
                if not self._SCHEMA <= names:
                    return False
                binding = db.execute("SELECT value FROM metadata WHERE key='vault_root'").fetchone()
        except sqlite3.DatabaseError:
            return False
        if binding and binding[0] != root:
            raise bound_elsewhere(binding[0])
        return bool(binding)

    def _finish_cut_write(self):
        """Let SQLite undo an index write that a power cut or a kill stopped halfway. A read-only connection
        cannot roll the journal back; one read on a writable one does. A live writer's is not touched.
        From AvenoxBeyin 3.34.0, MIT License, Copyright (c) 2026 Avenox."""
        try:
            db = sqlite3.connect(self.database.resolve().as_uri() + "?mode=rw", uri=True, timeout=min(0.5, self.busy_timeout))
            try:
                db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            finally:
                db.close()
        except sqlite3.Error:
            pass  # the read that follows says what is wrong

    @contextmanager
    def _connect(self):
        if self.read_only:
            db = sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=self.busy_timeout)
            db.execute("PRAGMA query_only=ON")
        else:
            db = sqlite3.connect(self.database, timeout=self.busy_timeout)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _require_writable(self):
        if self.read_only:
            raise ValueError("read-only runtime does not permit writes")

    def close(self):
        """Connections are scoped to each operation; provided for callers."""

    # A still-building passage index falls back to the note-level path only up to this many
    # candidates: that path counts every note's words, about 5 s a prompt at 3,000 notes, and
    # the sync worker builds the index right after each sync anyway (beyin_v3_passage.warm).
    NOTE_FALLBACK_MAX = 500
    PASSAGE_INDEX = True  # beyin_v3_arama answers first; False: the search before it alone, as its own tests ask for it

    def context_for(self, harness, query, **kwargs):
        context = self._context_for(harness, query, **kwargs)
        # Local wrong/stale marks (beyin.py feedback) travel with the exact note version they judged.
        try:
            from beyin_v3_feedback import annotate
        except ImportError:
            return context  # a standalone engine copy keeps plain results
        return annotate(self.state_dir, context)

    def _context_for(self, harness, query, **kwargs):
        today = kwargs.pop("today", None)  # the day "dün" counts from; the passage path reads it
        write = kwargs.pop("write_passages", True)  # False: the index is taken as it is (`context --no-sync`)
        strict, explicit = kwargs.get("strict") is True, kwargs.get("explicit") is True
        if self.PASSAGE_INDEX and (strict and self.STRICT_PASSAGES or explicit and not strict):
            try:
                from beyin_v3_arama import context_for as found_context
                joined = None if strict else functools.partial(self._joined_with_meaning, query, kwargs)
                found = found_context(self, harness, query, today=today, write=write, joined=joined, **kwargs)
                if not found.get("incomplete"):
                    return self._whole_turn(harness, query, found, today, kwargs) if strict else found
                # Its index is still being made (the first minutes after an update): the older search answers below.
            except Exception as exc:
                self._search_failed(exc)  # the search before this one answers below
        if strict and self.STRICT_PASSAGES:
            try:
                from beyin_v3_passage import context_for as passage_context
                return passage_context(self, harness, query, today=today, **kwargs)
            except Exception as exc:
                # A real failure or a still-building index keeps the note-level path; a large
                # pool still building answers nothing this turn instead of outliving the hook.
                if getattr(exc, "pending_total", 0) > self.NOTE_FALLBACK_MAX:
                    if harness not in HARNESSES:
                        raise ValueError("unsupported harness") from exc
                    return pack_context([], kwargs.get("limit", 5), kwargs.get("budget_chars", 8000))
        return shared_context(self, harness, query, **kwargs)

    def _search_failed(self, exc):
        """A search that broke is answered the older way, and said where `beyin.py doctor` looks: unseen, every answer
        would only grow worse. Bad arguments are the caller's and are refused below as they always were."""
        if type(exc) is ValueError or self.read_only:
            return
        try:
            where = exc.__traceback__
            while where.tb_next:
                where = where.tb_next
            (self.state_dir / "search-error.json").write_text(json.dumps(
                {"at": time.time(), "error": type(exc).__name__, "where": f"{Path(where.tb_frame.f_code.co_filename).name}:{where.tb_lineno}"}), encoding="utf-8")
        except OSError:
            pass

    def _whole_turn(self, harness, query, found, today, asked):
        """What the search by passages found for a turn, with what it does not know: the log of a day the question names
        comes first, and a short question it is silent about is the older search's (beyin_v3_passage.short_question)."""
        from beyin_v3_arama import MOST, _originals
        from beyin_v3_passage import context_for as older, short_question
        from beyin_v3_tarih import days
        try:
            if not found["records"] and short_question(query, asked.get("project")):
                few = dict(asked, limit=min(asked.get("limit", 5), MOST))  # as many as the first search gives a turn
                answer = older(self, harness, query, today=today, **few)
                kept = {row[1]["id"] for row in _originals([[0, record] for record in answer["records"]])}
                if len(kept) < len(answer["records"]):  # not the copy a sync client made of a note as well
                    answer = pack_context([record for record in answer["records"] if record["id"] in kept], asked.get("limit", 5),
                                          asked.get("budget_chars", 8000), answer.get("stale_count", 0))
                return answer
        except Exception:
            pass  # its index is still being made: silence, as for any other turn nothing is known about
        found = self._beside_words(query, found, asked)
        try:
            logs = older(self, harness, query, today=today, only_days=True, **asked)["records"] if days(query, today) else []
        except Exception:
            logs = []
        if not logs:
            return found
        named = {record["id"] for record in logs}
        return pack_context(logs + [record for record in found["records"] if record["id"] not in named],
                            asked.get("limit", 5), asked.get("budget_chars", 8000), found.get("stale_count", 0))

    def _beside_words(self, query, found, asked):
        """A turn's notes with those the meaning search is sure of, where it is set up (beyin_v3_anlam)."""
        try:
            from beyin_v3_anlam import beside_words
            return beside_words(self, query, found, **{key: asked[key] for key in ("project", "audience", "statuses", "limit", "budget_chars") if key in asked})
        except Exception:
            return found  # an addition can never cost the turn its search

    def _joined_with_meaning(self, query, asked, chosen):
        """The rows of a search somebody asked for ([score, record, passage, second, wording]) with the notes that are
        near the question by what they say, in one order; as they are where meaning search is not set up."""
        try:
            from beyin_v3_anlam import exact, join, near_records
            near = near_records(self.state_dir, query)
        except Exception:
            return chosen  # an addition can never cost the search its answer
        if not near:
            return chosen
        rows = {row[1]["id"]: row for row in chosen}
        lacking = set(near) - rows.keys()
        if lacking:
            gone, allowed = self.superseded_ids(), _allowed_statuses(asked.get("statuses"))
            for record in self._eligible(asked.get("audience", "internal"), asked.get("project"))[0]:
                if record["id"] in lacking and record["id"] not in gone and _status_allowed(record, allowed):
                    rows[record["id"]] = [0, record, 0, 0, query]
        named = exact(_strict_terms(_tokens(query)))
        first = [ident for ident, row in rows.items() if row[0] and named & _tokens(row[1]["text"])]
        return [rows[ident] for ident in join([row[1]["id"] for row in chosen], [ident for ident in near if ident in rows], first)]

    def task_screen(self):
        """A function that takes secrets out of the fields of a task before a search somebody asked for shows them.
        From AvenoxBeyin 3.42.2, MIT License, Copyright (c) 2026 Avenox."""
        redact = None
        try:
            from beyin_v3_preferences import read as read_preferences
            if not read_preferences(self.vault_root)["secret_filter"]:
                return lambda record: record
            from beyin_v3_secrets import redact
        except (ImportError, OSError, ValueError):
            pass  # a standalone reader or unreadable settings cannot screen these fields: they are left out

        def screen(record):
            if not _is_task(record):
                return record
            record = dict(record)
            for key in TASK_SEARCH_FIELDS:
                if redact is None:
                    record.pop(key, None)
                elif isinstance(record.get(key), str):
                    record[key] = redact(record[key], self.state_dir)[0]
            return record
        return screen

    def _source(self, value, *, _resolved=None):
        if not isinstance(value, str) or not value or Path(value).is_absolute():
            raise ValueError("source must be an existing vault-relative file")
        if ".." in Path(value).parts:
            raise ValueError("source traversal rejected")
        path = self.vault_root / value
        target = _resolved if path.is_relative_to(self.vault_root) else None
        if target is not None:
            # A file or directory can become a symlink after the scan's first read.
            # Reuse the realpath only while its vault-relative components stay real;
            # otherwise resolve again, preserving _source's inside/outside decision.
            cursor, boundary = str(path), str(self.vault_root.parent)
            while cursor != boundary:
                if _path_redirected(cursor):
                    target = None
                    break
                cursor = os.path.dirname(cursor)
        if target is None:
            target = path.resolve()
        if not target.is_relative_to(self.vault_root) or not target.is_file():
            raise ValueError("source missing or outside vault")
        # A note moved into a sensitive folder that left a link behind is where the link leads.
        # From AvenoxBeyin 3.31.0 and 3.37.0 (#2575), MIT License, Copyright (c) 2026 Avenox.
        if target != path and sensitive_source(target.relative_to(self.vault_root).as_posix()):
            raise ValueError("source is under a sensitive directory excluded from the memory index")
        return Path(value).as_posix()

    def _plain_source(self, value, folders):
        """(path, lstat) of a vault file no link stands before, or None: then _source decides.

        `folders` remembers for one search which folders are real ones, so each is looked at once and
        not once for every note in it; the note itself is always looked at. This is _source's own
        answer for such a file, without resolving a path that has nothing to resolve.
        From AvenoxBeyin 3.32.0 (#1782), MIT License, Copyright (c) 2026 Avenox.
        """
        if not isinstance(value, str) or not value or "\\" in value or ":" in value:
            return None
        parts = value.split("/")
        if any(part in ("", ".", "..") for part in parts):
            return None
        at = str(self.vault_root)
        for part in ["", *parts[:-1]]:
            at = os.path.join(at, part) if part else at
            if at not in folders:
                folders[at] = not _path_redirected(at)
            if not folders[at]:
                return None
        at = os.path.join(at, parts[-1])
        try:
            info = os.lstat(at)
        except OSError:
            return None
        return (at, info) if stat.S_ISREG(info.st_mode) and not is_link(info) else None

    def _validate(self, record, *, _resolved_source=None):
        if not isinstance(record, dict):
            raise ValueError("record must be an object")
        record = json.loads(_json(record))
        if not isinstance(record.get("id"), str) or not record["id"].strip():
            raise ValueError("record id required")
        if not isinstance(record.get("text"), str):
            raise ValueError("record text required")
        # Sync shares its checked realpath; still recheck existence/type and reread
        # the source here so edits during the scan cannot validate stale bytes.
        record["source"] = self._source(record.get("source"), _resolved=_resolved_source)
        record["source_sha256"] = hashlib.sha256((self.vault_root / record["source"]).read_bytes()).hexdigest()
        current = record.get("updated_at")
        if current is None or (isinstance(current, str) and not current.strip()):
            # Obsidian templates date notes as updated/modified, so without these the
            # recency tie-break is empty for every note. Non-ISO text would sort as ancient,
            # and file mtime is not a date: synced vaults rewrite it.
            for alias in RECENCY_ALIASES:
                if (written := iso_date_text(record.get(alias))) is not None:
                    record["updated_at"] = written
                    break
        elif (written := iso_date_text(current)) is not None:
            record["updated_at"] = written  # `20.12.2026` as text sorts before every ISO date
        if (due := iso_date_text(record.get("due_at"))) is not None:
            record["due_at"] = due  # every reader of the index compares ISO text; the note keeps its own
        # Obsidian writes a property nobody filled in as "project:": unset, not a wrong type.
        # From AvenoxBeyin 3.33.0 (#1799), MIT License, Copyright (c) 2026 Avenox.
        for field in ("project", "kind", "status", "updated_at", "facts", "revision", "supersedes"):
            if field in record and record[field] is None:
                del record[field]
        for field in ("project", "kind", "status", "updated_at"):
            if field in record and not isinstance(record[field], str):
                raise ValueError(field + " must be a string")
        if record.get("kind") in ("inference", "preference"):
            if record.get("validity", "current") not in ("current", "rejected"):
                raise ValueError("inference validity must be current or rejected")
            for field in ("rejected_reason", "rejected_at"):
                if field in record and not isinstance(record[field], str):
                    raise ValueError(field + " must be a string")
            if record.get("validity") == "rejected":
                if not isinstance(record.get("rejected_reason"), str) or not record["rejected_reason"].strip():
                    raise ValueError("rejected_reason required for rejected validity")
                # A date or an RFC 3339-style timestamp. The explicit grammar keeps acceptance
                # identical across Python versions (3.14 fromisoformat also takes T24:00).
                rejected_at = record.get("rejected_at")
                if not isinstance(rejected_at, str) or not REJECTED_AT.fullmatch(rejected_at):
                    raise ValueError("rejected_at must be an ISO date or timestamp for rejected validity")
                try:
                    datetime.fromisoformat(rejected_at)
                except ValueError as exc:
                    raise ValueError("rejected_at must be an ISO date or timestamp for rejected validity") from exc
        record.setdefault("facts", {})
        if not isinstance(record["facts"], dict):
            raise ValueError("facts must be an object")
        record.setdefault("revision", 1)
        if type(record["revision"]) is not int or record["revision"] < 1:
            raise ValueError("positive revision required")
        # Case variants, flags and private tags settle into one lowercase key. A value outside the
        # three, or keys that disagree, are refused here; sync has already read them as private.
        record, problem = normalize_privacy_metadata(record)
        if problem is not None:
            raise ValueError("invalid visibility")
        record.setdefault("visibility", "internal")
        if record["visibility"] not in VALID_VISIBILITIES:
            raise ValueError("invalid visibility")
        supersedes = record.get("supersedes", [])
        if isinstance(supersedes, str):
            supersedes = [supersedes]
        if not isinstance(supersedes, list) or not all(isinstance(v, str) for v in supersedes):
            raise ValueError("supersedes must contain record ids")
        if record["id"] in supersedes:
            raise ValueError("record cannot supersede itself")
        record["supersedes"] = supersedes
        return record

    def ingest(self, record):
        self._require_writable()
        record = self._validate(record)
        payload = _json(record)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT payload FROM records WHERE id=?", (record["id"],)).fetchone()
            if old:
                if old[0] != payload:
                    raise RevisionConflict("existing id; use update_task with expected revision")
            else:
                db.execute("INSERT INTO records VALUES (?,?)", (record["id"], payload))
                db.execute("INSERT INTO events(event_type,record_id,revision,record) VALUES ('ingest',?,?,?)", (record["id"], record["revision"], payload))
        return record

    def update_task(self, id, expected_revision, changes):
        self._require_writable()
        if not isinstance(changes, dict) or {"id", "revision"} & changes.keys():
            raise ValueError("id and revision cannot be changed")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM records WHERE id=?", (id,)).fetchone()
            if not row:
                raise KeyError(id)
            record = json.loads(row[0])
            if type(expected_revision) is not int or record["revision"] != expected_revision:
                raise RevisionConflict("revision conflict; reread source")
            record.update(changes)
            record["revision"] = expected_revision + 1
            record = self._validate(record)
            db.execute("UPDATE records SET payload=? WHERE id=?", (_json(record), id))
            db.execute("INSERT INTO events(event_type,record_id,revision,record) VALUES ('update',?,?,?)", (id, record["revision"], _json(record)))
        return record

    # Every changed source stores its whole note in events, so a daily log or a companion file
    # rewritten a few times a day grew the runtime by tens of MB a year that never came back,
    # and the text of a note the user deleted stayed readable there for good.
    EVENTS_KEEP = 20
    EVENTS_DELETED_DAYS = 90
    EVENTS_PRUNE_INTERVAL = 86400

    def prune_events(self, now=None, busy_timeout=0.5):
        """Bound the event history; best effort, at most once a day, never inside a sync.

        Each record keeps its newest EVENTS_KEEP snapshots, so history() still shows recent
        revisions, and a deleted record keeps its final delete event, which sets history()'s
        boundary. A record deleted more than EVENTS_DELETED_DAYS ago loses its whole trail:
        history() then returns nothing for it. Events carry no time, so each run notes the
        sequence it reached (event_epochs); a delete at or below the sequence reached that many
        days ago is old enough. AUTOINCREMENT never reuses a sequence, so the cut-offs in
        receipt_view_history stay valid. The freed pages go back to the file system once they
        are a quarter of the database. Returns the number of events removed.
        """
        self._require_writable()
        now = time.time() if now is None else now
        db = sqlite3.connect(self.database, timeout=busy_timeout)
        try:

            def due():
                last = db.execute("SELECT value FROM metadata WHERE key='events_last_prune'").fetchone()
                return last is None or now - float(last[0]) >= self.EVENTS_PRUNE_INTERVAL

            # Read first: the other drains of the day take no write lock at all.
            if not due():
                return 0
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not due():
                    return 0
                db.execute("CREATE TABLE IF NOT EXISTS event_epochs(sequence INTEGER NOT NULL, at REAL NOT NULL)")
                # The index on (record_id, sequence) finds each record's Nth newest event.
                removed = db.execute("DELETE FROM events WHERE sequence < (SELECT newer.sequence FROM events AS newer "
                                     "WHERE newer.record_id = events.record_id ORDER BY newer.sequence DESC "
                                     "LIMIT 1 OFFSET ?)", (self.EVENTS_KEEP - 1,)).rowcount
                cutoff = db.execute("SELECT MAX(sequence) FROM event_epochs WHERE at <= ?",
                                    (now - self.EVENTS_DELETED_DAYS * 86400,)).fetchone()[0]
                if cutoff is not None:
                    removed += db.execute(
                        "DELETE FROM events WHERE record_id IN (SELECT last.record_id FROM events AS last "
                        "WHERE last.event_type = 'delete' AND last.sequence <= ? AND last.sequence = "
                        "(SELECT MAX(sequence) FROM events AS later WHERE later.record_id = last.record_id)) "
                        "AND record_id NOT IN (SELECT id FROM records)", (cutoff,)).rowcount
                    db.execute("DELETE FROM event_epochs WHERE sequence < ?", (cutoff,))
                reached = db.execute("SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name='events'), 0)").fetchone()[0]
                db.execute("INSERT INTO event_epochs VALUES (?,?)", (reached, now))
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('events_last_prune',?)", (str(now),))
            free, pages = (db.execute(f"PRAGMA {name}").fetchone()[0] for name in ("freelist_count", "page_count"))
            if free >= 1024 and free * 4 >= pages:
                db.execute("VACUUM")
            return removed
        finally:
            db.close()

    def history(self, record_id, audience="internal"):
        """Source-verified immutable snapshots, ordered by global event sequence.

        Databases created before events were added have no invented prehistory.
        A verified current source authorizes historical revisions of that record;
        each event still has to pass the requested visibility boundary. A record
        that synchronization deleted (source removed or no longer valid) keeps its
        audit trail: the snapshot stored in its final delete event sets the
        boundary instead, because there is no current source left to verify.
        """
        if audience not in ("public", "internal", "private"):
            raise ValueError("invalid audience")
        allowed = {"public"} if audience == "public" else {"public", "internal"} if audience == "internal" else {"public", "internal", "private"}
        with self._connect() as db:
            current = db.execute("SELECT payload FROM records WHERE id=?", (record_id,)).fetchone()
            rows = db.execute("SELECT sequence,event_type,record_id,revision,record FROM events WHERE record_id=? ORDER BY sequence", (record_id,)).fetchall()
            quarantined = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='receipt_view_history'").fetchone():
                quarantined = dict(db.execute("SELECT source,through_sequence FROM receipt_view_history"))
        if not rows or (not current and rows[-1][1] != "delete"):
            return []
        boundary = json.loads(current[0] if current else rows[-1][4])
        # A formerly indexed receipt view cannot authorize its own leaked audit
        # trail. Later clean notes at a retired path have sequences past the cutoff.
        if rows[-1][0] <= quarantined.get(boundary.get("source"), 0):
            return []
        if (effective_visibility(boundary, None) not in allowed or boundary.get("trust") == "untrusted" or
                boundary.get("trusted") is False or boundary.get("status") == "untrusted" or
                boundary.get("kind") == "untrusted"):
            return []
        if current:
            try:
                source = self._source(boundary.get("source"))
                actual = hashlib.sha256((self.vault_root / source).read_bytes()).hexdigest()
                if actual != boundary.get("source_sha256"):
                    return []
            except (ValueError, OSError, TypeError):
                return []
        return [{"sequence": row[0], "event_type": row[1], "record_id": row[2], "revision": row[3], "record": record}
                for row in rows if effective_visibility(record := json.loads(row[4]), None) in allowed and
                row[0] > quarantined.get(record.get("source"), 0) and
                record.get("trust") != "untrusted" and record.get("trusted") is not False and
                record.get("status") != "untrusted" and record.get("kind") != "untrusted"]

    def submit_receipt(self, event_id, summary, refs, harness, links=None):
        self._require_writable()
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("event_id required")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("summary required")
        if harness not in HARNESSES + ("manual",):
            raise ValueError("unsupported harness")
        if not isinstance(refs, list) or not refs:
            raise ValueError("source refs required")
        summary = _receipt_lf(summary)
        event = {"event_id": event_id, "summary": summary, "refs": [self._source(ref) for ref in refs], "harness": harness}
        if links:
            if not isinstance(links, list) or len(links) > MAX_RECEIPT_LINKS or not all(
                    isinstance(link, str) and _plain_link(link) for link in links):
                raise ValueError("links must be http(s) URLs without spaces or credentials")
            event["links"] = list(links)
        payload = _json(event)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT payload FROM receipts WHERE id=?", (event_id,)).fetchone()
            if old:
                previous = json.loads(old[0])
                if (_receipt_lf(previous["summary"]), previous["refs"], previous.get("links")) != (summary, event["refs"], event.get("links")):
                    raise ReceiptConflict("event_id reused with different payload")
                event = previous
            db.execute("INSERT OR IGNORE INTO receipts VALUES (?,?)", (event_id, payload))
        return dict(event, id=event_id, status="succeeded")

    def retrieve(self, query, project=None, audience="internal", statuses=None, limit=5, budget_chars=8000, strict=False,
                 explicit=False, meaning=False):
        # explicit=True is the `context` command alone: it also searches TASK_SEARCH_FIELDS.
        if meaning and not explicit and not strict:
            found = self._asked_for(query, project, audience, statuses, limit)
            if found is not None:
                return pack_context(found[:2 * limit], limit, budget_chars, 0)
        return self._retrieve(query, project, audience, statuses, limit, budget_chars, strict=strict,
                              explicit=explicit, meaning=meaning or explicit)

    def candidates(self, query, project=None, audience="internal", statuses=None, limit=32, strict=False, meaning=False):
        """Bounded eligible candidates before any final context packing.

        meaning=True is a search someone asked for and waits on: notes near the question by what
        they say join it where meaning search is set up (beyin_v3_anlam).

        Callers must build separately bounded provider cards and pack final output.
        A long leading source must not hide later candidates from a reranker.
        """
        if type(limit) is not int or not 0 <= limit <= 128:
            raise ValueError("candidate limit must be 0..128")
        if meaning and not strict:
            found = self._asked_for(query, project, audience, statuses, limit)
            if found is not None:
                return found[:limit]
        return self._retrieve(query, project, audience, statuses, limit, 0,
                              strict=strict, candidate_only=True, meaning=meaning)

    def _asked_for(self, query, project, audience, statuses, limit):
        """The notes a search somebody waits on finds, best first (beyin_v3_arama, joined with the meaning search), or
        None where it cannot answer and the older search does. A project alone lists its notes, which is not a search."""
        if not self.PASSAGE_INDEX or not isinstance(query, str) or not _strict_terms(_tokens(query) - _tokens(project or "")):
            return None
        try:
            from beyin_v3_arama import search
            asked = {"project": project, "audience": audience, "statuses": statuses}
            rows, _spelled, _stale, _unread, partial = search(
                self, query, limit=limit, every=True, joined=functools.partial(self._joined_with_meaning, query, asked), **asked)
        except Exception as exc:
            self._search_failed(exc)
            return None
        return None if partial else [row[1] for row in rows]

    def snapshot_context(self, audience="internal", budget_chars=6000, limit=5, project=None):
        """Explicit bounded current-state snapshot; normal empty queries abstain."""
        return self._retrieve("", project=project, audience=audience, statuses=("active", "waiting"),
                              limit=limit, budget_chars=budget_chars, snapshot=True)

    def source_snapshot(self, source_names, audience="internal", budget_chars=3000, source_directory=None, text_transform=None):
        """Return a bounded, source-verified continuity set in requested order."""
        if (not isinstance(source_names, (list, tuple)) or
                not all(isinstance(name, str) and name and "/" not in name and "\\" not in name
                        for name in source_names) or
                type(budget_chars) is not int or budget_chars < 0):
            raise ValueError("invalid source snapshot request")
        if audience not in ("public", "internal", "private"):
            raise ValueError("invalid audience")
        allowed = {"public"} if audience == "public" else {"public", "internal"} if audience == "internal" else {"public", "internal", "private"}
        # Decode only rows that can match; the full Python gates below still decide.
        # Markdown-owned records: sync writes markdown_sources(id, source) in the same
        # transaction as the payload, so their basenames are read from that small table.
        # Other records (ingest): every writer stores _json() payloads, so a matching
        # source contains the name exactly as _json() serializes it (Unicode, escapes).
        # Both are supersets of the matches; anything unusual keeps the full scan.
        needles = list(dict.fromkeys(_json(name)[1:-1] for name in source_names))
        wanted = set(source_names)
        with self._connect() as db:
            try:
                owned = db.execute("SELECT id, source FROM markdown_sources").fetchall()
            except sqlite3.OperationalError:
                owned = None  # a store that never synced Markdown has no ownership table
            ids = None if owned is None else sorted(id for id, source in owned if Path(source).name in wanted)
            if ids is None or len(needles) > 128 or len(ids) > 512:
                query, params = "SELECT payload FROM records ORDER BY id", ()
            else:
                other = "id NOT IN (SELECT id FROM markdown_sources) AND (" + (
                    " OR ".join("instr(payload, ?) > 0" for _ in needles) or "0") + ")"
                clause = ("id IN (" + ",".join("?" * len(ids)) + ") OR (" + other + ")") if ids else other
                query, params = "SELECT payload FROM records WHERE " + clause + " ORDER BY id", ids + needles
            records = [json.loads(row[0]) for row in db.execute(query, params)]
        candidates = {name: [] for name in source_names}
        stale_count = 0
        for record in records:
            if sensitive_source(record.get("source")):
                continue
            if (effective_visibility(record, None) not in allowed or record.get("trust") == "untrusted" or
                    record.get("trusted") is False or record.get("status") == "untrusted" or
                    record.get("kind") == "untrusted" or _rejected_inference(record)):
                continue
            source = record.get("source", "")
            if source_directory is not None and Path(source).parent.as_posix() != source_directory:
                continue
            name = Path(source).name
            if name not in candidates:
                continue
            try:
                self._source(source)
                actual = hashlib.sha256((self.vault_root / source).read_bytes()).hexdigest()
                if actual != record.get("source_sha256"):
                    stale_count += 1
                    continue
            except (ValueError, OSError):
                stale_count += 1
                continue
            preferred = 0 if any(part.casefold().endswith(("companion", "echo")) for part in Path(source).parts[:-1]) else 1
            candidates[name].append((preferred, len(source), source, record))
        chosen = []
        missing = []
        for name in source_names:
            if not candidates[name]:
                missing.append(name)
                continue
            record = min(candidates[name], key=lambda item: item[:3])[3]
            chosen.append({key: record[key] for key in ("id", "source", "title", "kind", "status", "updated_at") if key in record})
            text = record.get("text", "")
            chosen[-1]["text"] = text_transform(name, text) if text_transform else text
        result = {"records": chosen, "citations": [{"id": record["id"], "source": record["source"]} for record in chosen],
                  "requested_sources": list(source_names), "missing_sources": missing,
                  "stale_excluded": stale_count, "truncated": False}
        empty = json.loads(json.dumps(result))
        for record in empty["records"]:
            record["text"] = ""
        available = budget_chars - len(_json(empty))
        if available < 0:
            return {"records": [], "citations": [], "requested_sources": list(source_names),
                    "missing_sources": list(source_names), "stale_excluded": stale_count,
                    "truncated": bool(chosen)}
        share = available // max(1, len(chosen))
        # A record shorter than its share hands the rest to the longer ones (#374): an equal
        # split cut a 45k Kurallar.md to its fifth of the bound while the handoff files used a
        # fraction of theirs, so the companion layer clipped and counted rules on a fragment.
        lengths, left = sorted(len(record["text"]) for record in chosen), available
        for index, length in enumerate(lengths[:-1]):
            if length > share:
                break
            left -= length
            share = left // (len(lengths) - index - 1)
        marker = "[truncated]"
        for record in chosen:
            text = record["text"]
            if len(text) > share:
                keep = max(0, share - len(marker) - 1)
                name = Path(record["source"]).name
                if not keep:
                    record["text"] = marker
                elif name == "Journal.md":
                    record["text"] = marker + "\n" + text[-keep:]
                elif name == "Kurallar.md" and keep > 1:
                    # Head and tail, as the companion layer shows a rule set: the head holds
                    # the summary and the oldest rules, the tail the newest corrections (#374).
                    keep -= 1
                    record["text"] = text[:keep - keep // 2] + "\n" + marker + "\n" + text[len(text) - keep // 2:]
                else:
                    record["text"] = text[:keep] + "\n" + marker
                result["truncated"] = True
        prefix, suffix, middle = marker + "\n", "\n" + marker, "\n" + marker + "\n"
        while any(record["text"] for record in chosen):
            # JSON escapes can still overflow; cut the whole excess at once. One character
            # per pass re-serialized the result for every newline of a long record (#374).
            over = len(_json(result)) - budget_chars
            if over <= 0:
                break
            record = max(chosen, key=lambda item: len(item["text"]))
            text = record["text"]
            if text.startswith(prefix) and len(text) > len(prefix):
                record["text"] = prefix + text[len(prefix) + over:]
            elif text.endswith(suffix) and len(text) > len(suffix):
                record["text"] = text[:max(0, len(text) - len(suffix) - over)] + suffix
            elif Path(record["source"]).name == "Kurallar.md" and text.find(middle) > 0:
                head, tail = text.split(middle, 1)
                record["text"] = head[:max(0, len(head) - over)] + middle + tail
            else:
                record["text"] = text[:max(0, len(text) - over)]
            result["truncated"] = True
        return result

    @staticmethod
    def _lexical_weights(ranked, terms, vocabularies):
        """(weight, shared_count, record) for every candidate; see the strict comment for the formula."""
        frequency = {}
        for vocabulary in vocabularies.values():
            for token in vocabulary:
                frequency[token] = frequency.get(token, 0) + 1
        total = max(1, len(vocabularies))
        idf_max = math.log((total + 1) / 2) + 1
        weighted = []
        for shared_count, record in ranked:
            vocabulary = vocabularies[record["id"]]
            weight = sum(math.log((total + 1) / (frequency.get(token, 0) + 1)) + 1 for token in terms & vocabulary)
            weighted.append((weight / idf_max / math.log(10 + len(vocabulary)), shared_count, record))
        return weighted

    @staticmethod
    def _by_weight(weighted):
        weighted.sort(key=lambda item: (item[1].get("updated_at", ""), item[1]["id"]), reverse=True)
        weighted.sort(key=lambda item: -item[0])
        return weighted

    @staticmethod
    def _name_candidates(record):
        return _name_candidates(record)

    @staticmethod
    def _name_match_score(record, terms):
        return _name_match_score(record, terms)

    def _strict_rank(self, ranked, terms, vocabularies, name_scores=None, sure=frozenset()):
        """Keep meaningful matches without making one-word queries impossible. `sure` are the ids of
        the notes that hold a code the question names."""
        min_shared = min(self.STRICT_MIN_SHARED, len(terms))
        min_weight = self.STRICT_SINGLE_TERM_MIN_WEIGHT if len(terms) == 1 else self.STRICT_MIN_WEIGHT
        weighted = []
        # A general title ("Kumsal") must not win a detailed question ("Kumsal fiyat teklifi
        # revizyonu") over a note that holds every detail. From AvenoxBeyin 3.26.0,
        # MIT License, Copyright (c) 2026 Avenox.
        details = _detail_terms(terms) if name_scores else set()
        matches = {}
        for weight, shared_count, record in self._lexical_weights(ranked, terms, vocabularies):
            if (shared_count >= min_shared and weight >= min_weight) or record["id"] in sure:
                weighted.append((weight + (record["id"] in sure), record))
                if len(details) >= 3:
                    matches[record["id"]] = len(details & vocabularies[record["id"]])
        if name_scores:
            names = _specific_names(name_scores, matches, len(details))
            weighted = [(weight + self.NAME_MATCH_STRICT_WEIGHT * names.get(record["id"], 0), record)
                        for weight, record in weighted]
        return self._by_weight(weighted)

    BM25_K1 = 1.5
    BM25_B = 0.75
    NAME_MATCH_WEIGHT = 20.0
    NAME_MATCH_STRICT_WEIGHT = 10.0

    def _weighted_rank(self, ranked, terms, term_counts, name_scores=None, day_hits=()):
        """Order without dropping anything: Okapi BM25 over stem counts, no thresholds.

        A raw shared-term count favours whichever note has the largest vocabulary, so one long
        hub note can win every query; a presence-only idf weight still cannot tell a note that
        is about a term from one that mentions it once. Records with no shared term (scoped
        listings, snapshots) weigh 0 and keep their previous updated_at order. day_hits are the
        admitted notes that name the one day the question names; each gets that day's idf.
        """
        total = len(term_counts)
        lengths = {rid: sum(counts.values()) for rid, counts in term_counts.items()}
        average = sum(lengths.values()) / total if total else 0
        frequency = {term: sum(1 for counts in term_counts.values() if term in counts) for term in terms}
        day_idf = math.log((total + 1) / (len(day_hits) + 0.5)) if day_hits else 0.0
        weighted = []
        for _, record in ranked:
            counts = term_counts[record["id"]]
            norm = self.BM25_K1 * (1 - self.BM25_B + self.BM25_B * (lengths[record["id"]] / average if average else 0))
            weight = sum(math.log((total - frequency[term] + 0.5) / (frequency[term] + 0.5) + 1) *
                         counts[term] * (self.BM25_K1 + 1) / (counts[term] + norm)
                         for term in terms if counts.get(term))
            if record["id"] in day_hits:
                weight += day_idf
            if name_scores and record["id"] in name_scores:
                weight += self.NAME_MATCH_WEIGHT * name_scores[record["id"]]
            weighted.append((weight, record))
        return self._by_weight(weighted)

    # Strict automatic context: multiword queries need two shared words so that an incidental
    # common word cannot pull an unrelated note into the prompt. One-word queries use a
    # separate weight floor and still reject weak matches. Weight = sum of relative idf over
    # shared terms, divided by log(10 + note vocabulary size). Relative idf (idf / idf of a
    # term seen in exactly one note) keeps the scale independent of vault size, so the
    # threshold works for a 20-note vault and a 300-note vault alike.
    # Calibration (real vault, 265 notes, 16 prompts): irrelevant prompts scored 0.19-0.37,
    # relevant 0.33-1.21; 0.30 silenced 6/7 irrelevant and kept 7/7 relevant.
    STRICT_MIN_SHARED = 2
    STRICT_MIN_WEIGHT = 0.30
    # A single query term cannot meet the two-term gate; still exclude incidental long-note hits.
    STRICT_SINGLE_TERM_MIN_WEIGHT = 0.20
    STRICT_EXCLUDE = ("daily/",)  # session logs are records, not knowledge; they match everything

    # Per-turn strict context ranks Markdown passages instead of whole notes and delivers the
    # matching block (#83, beyin_v3_passage.py). An empty passage result is an answer.
    STRICT_PASSAGES = True

    def _records(self):
        with self._connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM records ORDER BY id")]

    def _eligible(self, audience="internal", project=None, rejected_only=False, records=None, signatures=None):
        """Visibility, trust, project and source-freshness gates shared by every retrieval path.

        rejected_only inverts the rejection gate alone, for rejected_matches: the same
        scope applies to history that is looked up but never delivered. records lets a
        caller that also needs the supersession set read the table once.
        signatures ({id: (source, stat signature)}, beyin_v3_passage.signatures) vouches for a file
        that still has the one sync settled for exactly this record, without reading it. A caller
        that passes it must check what it delivers again without it.
        """
        if audience not in ("public", "internal", "private"):
            raise ValueError("invalid audience")
        if records is None:
            records = self._records()
        allowed = {"public"} if audience == "public" else {"public", "internal"} if audience == "internal" else {"public", "internal", "private"}
        # Read only for an explicit project: the per-turn hook path passes none.
        scopes = read_project_scopes(self.vault_root) if project is not None else None
        eligible = []
        stale_count = 0
        folders, signatures = {}, signatures or {}
        for record in records:
            # Old indexes can still hold these notes until the next sync. Never deliver them.
            if sensitive_source(record.get("source")):
                continue
            # Not record["visibility"] alone: a row indexed before the privacy rule may keep
            # `private: true` or `Visibility: private` beside it (#963).
            if effective_visibility(record, None) not in allowed or record.get("trust") == "untrusted" or record.get("trusted") is False or record.get("status") == "untrusted" or record.get("kind") == "untrusted" or _rejected_inference(record) != rejected_only:
                continue
            if project is not None:
                if scopes is None:
                    if record.get("project") != project:
                        continue
                else:
                    scope = record_scope(record, scopes)
                    if scope != project and not (scope is None and scopes["shared_unscoped"]):
                        continue
            try:
                plain = self._plain_source(record["source"], folders)
                if plain is not None and record["id"] in signatures and (
                        signatures[record["id"]] == (record["source"], _stat_signature(plain[1]))):
                    eligible.append(record)
                    continue
                if plain is None:
                    self._source(record["source"])
                    plain = (self.vault_root / record["source"],)
                actual = hashlib.sha256(_read_source(plain[0])).hexdigest()
                if actual != record.get("source_sha256"):
                    stale_count += 1
                    continue
            except (ValueError, OSError):
                stale_count += 1
                continue
            eligible.append(record)
        return eligible, stale_count

    def _superseded_ids(self, records=None):
        """Ids retired by any trusted record, not only by the ones this reader may see (#201)."""
        return resolve_supersedes(self._records() if records is None else records)[0]

    DERIVED_KEYS = ("derived_generation", "derived")

    def derived(self):
        """What the last sync derived from the whole index ({"retired", "dead", "metadata_ignored",
        "privacy_hints"}),
        or None when no sync stored it or the index has changed since."""
        with self._connect() as db:
            rows = dict(db.execute("SELECT key, value FROM metadata WHERE key IN (?,?,?)",
                                   (GENERATION_KEY,) + self.DERIVED_KEYS))
        current = rows.get(GENERATION_KEY)
        if current is None or rows.get("derived_generation") != derived_stamp(current) or "derived" not in rows:
            return None
        try:
            value = json.loads(rows["derived"])
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    def superseded_ids(self):
        """_superseded_ids() without decoding the whole index: the last sync's result while the
        index has not changed since, else computed from supersedes_inputs."""
        derived = self.derived()
        if derived is not None and isinstance(derived.get("retired"), list):
            return set(derived["retired"])
        with self._connect() as db:
            return resolve_supersedes(supersedes_inputs(db))[0]

    def _retrieve(self, query, project=None, audience="internal", statuses=None, limit=5, budget_chars=8000, snapshot=False, strict=False, candidate_only=False, explicit=False, meaning=False):
        if audience not in ("public", "internal", "private"):
            raise ValueError("invalid audience")
        if not isinstance(query, str) or type(limit) is not int or limit < 0 or type(budget_chars) is not int or budget_chars < 0:
            raise ValueError("invalid query or budget")
        records = self._records()
        eligible, stale_count = self._eligible(audience, project, records=records)
        superseded = self._superseded_ids(records)
        allowed_statuses = _allowed_statuses(statuses)
        if strict:
            try:
                from beyin_v3_passage import _path_key, settings
            except ImportError:
                # Without the exclusion policy, strict fallback must not deliver sources.
                return [] if candidate_only else pack_context([], limit, budget_chars, stale_count)
            prefixes = tuple(_path_key(prefix) for prefix in settings(self.state_dir)["exclude"])
            eligible = [record for record in eligible
                        if not _path_key(str(record.get("source", ""))).startswith(prefixes)]
        query_tokens = _tokens(query)
        project_tokens = _tokens(project or "")
        terms = query_tokens - STOPWORDS - project_tokens
        scoped_listing = project is not None and bool(query_tokens & project_tokens) and not (query_tokens - STOPWORDS - project_tokens)
        if strict:
            terms = _strict_terms(_strict_query_tokens(query) - STOPWORDS - project_tokens)
            if not terms and not scoped_listing and not snapshot:
                if candidate_only:
                    return []
                return pack_context([], limit, budget_chars, stale_count)
        if snapshot and not terms:
            # Nothing can be scored: every weight is 0 and _by_weight keeps the newest first, the
            # order the scoring path gives. Counting every note's words for it took most of a
            # large vault's SessionStart (seconds at a few thousand notes).
            ranked = self._by_weight([(0, record) for record in eligible if record["id"] not in superseded
                                      and (_status_allowed(record, allowed_statuses) or is_due_task(record))
                                      and not (strict and str(record.get("source", "")).startswith(self.STRICT_EXCLUDE))])
            ranked = due_first([record for _, record in ranked])
            if candidate_only:
                return ranked[:limit]
            return pack_context(ranked, limit, budget_chars, stale_count)
        ranked = []
        passed = {}
        vocabularies = {}
        term_counts = {}
        name_scores = {}
        seconds = second_stems(query, terms) if terms and not snapshot else {}
        codes = QuestionCodes(query) if terms and not snapshot else ()
        stand_ins, held = {}, {}  # term -> notes with its second stem alone; id -> stems of the codes it holds
        task_fields = explicit and not strict and not snapshot
        redact_task_fields = screen_task_fields = None
        if task_fields:
            try:
                from beyin_v3_preferences import read as read_preferences
                screen_task_fields = read_preferences(self.vault_root)["secret_filter"]
                if screen_task_fields:
                    from beyin_v3_secrets import redact as redact_task_fields
            except (ImportError, OSError, ValueError):
                # A standalone reader or unreadable settings cannot screen these fields, so
                # they are neither searched nor delivered.
                screen_task_fields = True
        for record in eligible:
            if record["id"] in superseded:
                continue
            if not _status_allowed(record, allowed_statuses):
                continue
            if strict and str(record.get("source", "")).startswith(self.STRICT_EXCLUDE):
                continue
            if screen_task_fields and _is_task(record):
                # Hand-edited Markdown is indexed without the secret filter, so a secret in these
                # fields would otherwise be findable by its own value.
                record = dict(record)
                for key in TASK_SEARCH_FIELDS:
                    if redact_task_fields is None:
                        record.pop(key, None)
                    elif isinstance(record.get(key), str):
                        record[key] = redact_task_fields(record[key], self.state_dir)[0]
            passed[record["id"]] = record
            # Aliases are source metadata, never a shortcut around eligibility gates.
            alias_text = " ".join(record_aliases(record))
            name_score = self._name_match_score(record, terms)
            if seconds and not name_score:
                names = " ".join(_name_candidates(record))
                also = {second for second, test in seconds.values() if test(names)}
                name_score = self._name_match_score(record, terms | also) if also else 0
            # A filename is a salience signal only for an actual topical name match.
            # Unrelated/generic stems must not widen candidates or dilute BM25 lengths.
            source_stem = (Path(record.get("source", "")).stem.replace("-", " ").replace("_", " ")
                           if name_score else "")
            fields = (" ".join(record[key] for key in TASK_SEARCH_FIELDS if isinstance(record.get(key), str))
                      if task_fields and _is_task(record) else "")
            counts = _token_counts(record["text"] + " " + _json(record["facts"]) + " " + str(record.get("title", "")) + " " + alias_text + " " + source_stem + " " + fields)
            for stopword in STOPWORDS & counts.keys():
                del counts[stopword]
            term_counts[record["id"]] = counts
            if name_score:
                name_scores[record["id"]] = name_score
            for term, (second, test) in seconds.items():
                if term not in counts and second in counts and test(record_surface(record)):
                    stand_ins.setdefault(term, []).append(record["id"])
            if codes:
                words = counts.keys() | _tokens(record.get("source", ""))  # a code may stand in the file name
                if any(stems <= words for stems in codes.stems) and (stems := codes.held_by(record_surface(record))):
                    held[record["id"]] = stems
        for term, ids in stand_ins.items():
            second = seconds[term][0]
            # A genitive ("balonun" is balon+un or balo+nun) reads as the root the notes use more.
            if term == second + "n" and len(ids) <= sum(1 for counts in term_counts.values() if term in counts):
                continue
            for ident in ids:
                term_counts[ident][term] = term_counts[ident][second]
        if held or (strict and codes and codes.capital):
            # A note that does not hold the code shares no word with it: SÜRÜM-10 is not ÇÖZÜM-10.
            for ident, counts in term_counts.items():
                for stem in held.get(ident, ()):
                    counts[stem] = max(1, counts.get(stem, 0))
                if ident not in held:
                    for stem in codes.parts:
                        counts.pop(stem, None)
                    if ident in name_scores:
                        name_scores[ident] = self._name_match_score(passed[ident], terms - codes.parts)
            # The note that holds the code is what the question names, before any note named after its words.
            name_scores = {ident: score for ident, score in name_scores.items() if score}
            name_scores.update(dict.fromkeys(held, max(name_scores.values(), default=0) + 1))
        for ident, record in passed.items():
            vocabularies[ident] = set(term_counts[ident])
            score = len(terms & vocabularies[ident])
            if score or ident in name_scores or scoped_listing or snapshot:
                ranked.append((score, record))
        if strict and not snapshot:
            ranked = self._strict_rank(ranked, terms, vocabularies, name_scores=name_scores, sure=held.keys())
        else:
            # Explicit topic searches (the context command) only: a detailed question keeps a
            # general title from winning, and a named day ("14 Mart") tells dated entries apart.
            # Both reorder admitted notes and admit nothing. From AvenoxBeyin 3.26.0,
            # MIT License, Copyright (c) 2026 Avenox.
            topic_search = explicit and not snapshot and bool(terms)
            rank_names = name_scores
            if topic_search and name_scores:
                details = _detail_terms(terms)
                if len(details) >= 3:
                    matches = {r["id"]: len(details & vocabularies[r["id"]]) for _, r in ranked}
                    rank_names = _specific_names(name_scores, matches, len(details))
            days = _named_day_hits(query, ranked) if topic_search else frozenset()
            ranked = self._weighted_rank(ranked, terms, term_counts, name_scores=rank_names, day_hits=days)
            if meaning and terms and not snapshot and not scoped_listing:
                ranked = self._with_meaning(query, ranked, passed, terms, vocabularies)
        if candidate_only:
            return [record for _, record in ranked[:limit]]
        return pack_context([record for _, record in ranked], limit, budget_chars, stale_count)

    def _with_meaning(self, query, ranked, passed, terms, vocabularies):
        """The words' order joined with the meaning's. Only records that `passed` every gate of this
        search are looked at; where meaning search is not set up the order is the words' own."""
        try:
            from beyin_v3_anlam import exact, join, near_records
            near = [ident for ident in near_records(self.state_dir, query) if ident in passed]
        except Exception:
            return ranked  # an addition can never cost the search its answer
        if not near:
            return ranked
        weights = {record["id"]: weight for weight, record in ranked}
        named = exact(terms)
        first = [ident for ident in weights if named & vocabularies[ident]]
        return [(weights.get(ident, 0), passed[ident]) for ident in join(list(weights), near, first)]


# A rejected claim is proposed again when the new text restates most of it. Coverage is
# measured on the rejected statement, not on the new text, so a proposal that wraps the
# old claim in extra context is still caught. Both constants are pinned by tests.
REJECTED_MIN_SHARED = 2
REJECTED_MIN_COVERAGE = 0.6
# A title is a topic label more often than a claim: "Kahve tercihi" would otherwise match
# any new claim that names the same topic, including the user's own correction.
REJECTED_MIN_TITLE_TERMS = 3


def rejected_matches(store, text, project, audience="internal", limit=4):
    """Rejected inference/preference records in scope that the text restates.

    Lexical and local: no model call, no write. The comparison uses _tokens, so casing,
    Unicode form and Turkish suffixes normalize the same way on both sides. A record is
    compared by its title and by its text separately, and the better coverage counts.
    Only identities are returned; the rejected text and reason never leave this function,
    so they cannot reach context or an advisor request.
    """
    if (not isinstance(text, str) or not isinstance(project, str) or not project.strip() or
            type(limit) is not int or limit < 0):
        raise ValueError("invalid rejected match query")
    ignored = STOPWORDS | _tokens(project)
    claim = _tokens(text) - ignored
    if not claim:
        return []
    records, _ = store._eligible(audience, project, rejected_only=True)
    matches = []
    for record in records:
        coverage = 0.0
        for statement, minimum in ((str(record.get("title", "")), REJECTED_MIN_TITLE_TERMS), (record["text"], 0)):
            terms = _tokens(statement) - ignored
            if len(terms) < minimum:
                continue
            shared = len(claim & terms)
            if shared >= REJECTED_MIN_SHARED:
                coverage = max(coverage, shared / len(terms))
        if coverage >= REJECTED_MIN_COVERAGE:
            matches.append((coverage, record))
    matches.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [{"record_id": record["id"], "source": record["source"],
             "rejected_at": record.get("rejected_at"), "coverage": round(coverage, 3)}
            for coverage, record in matches[:limit]]

CONTEXT_MARKER = " [truncated]"
MIN_CONTEXT_TEXT = 150     # smallest excerpt of a source that is worth a slot
SHORT_CONTEXT_TEXT = 500   # a short source is reserved whole when it fits, else like a long one
TOP_CONTEXT_TEXT = 1100    # the best source keeps at least this much: one passage window (#83)
TOP_CONTEXT_SHARE = 0.4    # ... or this share of the budget, whichever is larger


class PackedContext(dict):
    """Packed context that remembers its unclipped sources in rank order.

    The attribute is never serialized (json sees a plain dict), so render_context can
    re-pack for the hook envelope from the originals instead of clipping a clip, and a
    source dropped there returns its share to the better sources.
    """
    sources = ()


def _clip_to(record, citation, room):
    """Longest text prefix whose serialized record+citation fits in room, else None."""
    text, best = record["text"], None
    low, high = 0, len(text)
    while low <= high:  # JSON escaping only grows with the prefix, so bisection is exact
        middle = (low + high) // 2
        candidate = dict(record, text=text[:middle] + CONTEXT_MARKER, text_truncated=True)
        if len(_json(candidate)) + len(_json(citation)) <= room:
            best, low = candidate, middle + 1
        else:
            high = middle - 1
    return best


def _clipped_size(record, citation, chars):
    """Serialized size of record+citation with the first `chars` characters, or whole if shorter."""
    full = len(_json(record)) + len(_json(citation))
    if len(record["text"]) <= chars:
        return full
    return min(full, len(_json(dict(record, text=record["text"][:chars] + CONTEXT_MARKER, text_truncated=True)))
               + len(_json(citation)))


def pack_context(records, limit=5, budget_chars=8000, stale_count=0):
    """Pack successfully delivered sources, not a prefix of attempted candidates.

    An oversized metadata record cannot consume a source slot. Text may be clipped,
    never identity/citation fields. used_chars measures compact record+citation JSON;
    render_context additionally accounts for the complete hook envelope.

    Budget is reserved before it is spent (#79). The best source first keeps the larger
    of TOP_CONTEXT_TEXT characters and TOP_CONTEXT_SHARE of the budget, so a passage
    (#83) reaches a small prompt whole and a long note keeps a real excerpt. Every
    further source in rank order then reserves its floor (its first MIN_CONTEXT_TEXT
    characters, or all of a short text when that fits); a source whose floor does not
    fit is skipped without consuming a slot. What is left goes back in rank order.
    Reservations are exact serialized sizes, JSON escaping included, so an admitted
    source is never dropped later and one long note can no longer starve the rest.
    """
    if type(limit) is not int or limit < 0 or type(budget_chars) is not int or budget_chars < 0:
        raise ValueError("invalid budget")
    admitted, reserved, protected = [], 0, 0
    for record in records:
        if len(admitted) >= limit:
            break
        citation = {"id": record["id"], "source": record["source"]}
        full = len(_json(record)) + len(_json(citation))
        floor = _clipped_size(record, citation, MIN_CONTEXT_TEXT)
        claim = full if len(record["text"]) <= SHORT_CONTEXT_TEXT else floor
        if reserved + claim > budget_chars - protected:
            claim = floor
        if reserved + claim > budget_chars - protected:
            continue
        admitted.append([record, citation, full, claim])
        reserved += claim
        if len(admitted) == 1:
            keep = max(_clipped_size(record, citation, TOP_CONTEXT_TEXT), int(budget_chars * TOP_CONTEXT_SHARE))
            protected = max(0, min(full, keep, budget_chars) - claim)
    spare = budget_chars - reserved
    for item in admitted:
        extra = min(spare, item[2] - item[3])
        item[3] += extra
        spare -= extra
    selected, citations, sources = [], [], []
    used, carry, clipped_any = 0, 0, False
    for record, citation, full, allocation in admitted:
        room = allocation + carry
        source = record
        if full > room:
            record = _clip_to(record, citation, room)
            if record is None:  # unreachable while room >= floor; never overspend
                carry = room
                continue
        size = len(_json(record)) + len(_json(citation))
        carry = room - size
        selected.append(record)
        sources.append(source)
        citations.append(citation)
        clipped_any = clipped_any or bool(record.get("text_truncated"))
        used += size
    omitted = len(records) - len(selected)
    packed = PackedContext({"records": selected, "citations": citations, "abstained": not selected,
                            "truncated": bool(omitted) or clipped_any, "omitted_count": omitted,
                            "used_chars": used, "budget_chars": budget_chars, "stale_count": stale_count})
    packed.sources = tuple(sources)
    return packed


def shared_context(store, harness, query, **kwargs):
    """All supported harnesses call the same source-backed retrieval function."""
    if harness not in HARNESSES:
        raise ValueError("unsupported harness")
    return store.retrieve(query, **kwargs)


def codex_context(store, query, **kwargs):
    return shared_context(store, "codex", query, **kwargs)


def claude_context(store, query, **kwargs):
    return shared_context(store, "claude", query, **kwargs)


def optional_provider(enabled=False, factory=None):
    """No provider code is imported or called unless explicitly enabled."""
    if not enabled:
        return None
    if factory is None or not callable(factory):
        raise ValueError("explicit provider factory required")
    return factory()


def render_context(context, budget_chars, prefix="", suffix=""):
    """Serialize a complete context within the delivery budget; never slice JSON.

    Return the delivered projection as well so continuity cannot remember an omitted
    source. Auxiliary receipt text yields to complete source identities and citations.
    """
    if type(budget_chars) is not int or budget_chars < 0:
        raise ValueError("invalid budget")
    records = context.get("records", [])
    sources = getattr(context, "sources", ())
    if len(sources) == len(records) and all(s["id"] == r["id"] for s, r in zip(sources, records)):
        records = list(sources)  # re-clip the envelope from the originals, not from a clip
    extra = {k: v for k, v in context.items() if k not in
             {"records", "citations", "used_chars", "budget_chars", "omitted_count", "truncated", "abstained", "stale_count"}}
    available = max(0, budget_chars - len(prefix))
    payload_budget = available
    while True:
        packed = pack_context(records, len(records), payload_budget, context.get("stale_count", 0))
        packed["omitted_count"] += context.get("omitted_count", 0)
        packed["truncated"] = packed["truncated"] or bool(context.get("truncated"))
        packed.update(extra)
        text = json.dumps(packed, ensure_ascii=False)
        overflow = len(text) - available
        if overflow <= 0:
            tail = suffix if len(prefix) + len(text) + len(suffix) <= budget_chars else ""
            return prefix + text + tail, packed
        if payload_budget == 0:
            # A nonsensically small budget cannot carry even an empty envelope.
            return "", dict(packed, records=[], citations=[], abstained=True, used_chars=0)
        payload_budget = max(0, payload_budget - overflow - 8)
