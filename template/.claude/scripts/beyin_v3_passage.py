"""Passage-level retrieval for the per-turn strict path (#83). No model, no new dependency.

Note-level strict scoring collapses a whole note into one token set. The log(10 + vocabulary)
divisor then pushes rich, legitimate notes under STRICT_MIN_WEIGHT even when they contain
every query word, a long note that shares everything can still win, and a winning long
note is delivered as its opening characters rather than the part that matched.

Here the unit of competition is a Markdown block. A block cannot match everything, and the
delivered text is the matching block itself: a verbatim slice of the source plus its
heading path. Admission uses block-frequency idf (the scale FLOOR was calibrated on);
ranking among admitted sources uses source-level frequency, so a term's weight does not
depend on how many blocks its note happens to be split into. Coverage (shared / query
terms) rewards answering most of the question, but its denominator is capped so that a
long, chatty prompt is not ruled out merely for being long.

The index is derived data in the runtime state directory, never in the vault, stored as
JSON (never pickle) and re-tokenised per record only when that record changes. A cold
index is built in bounded steps: a turn that runs out of BUILD_SECONDS keeps its progress
and falls back to the note-level path, so a large vault can never time the hook out.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
import unicodedata

from beyin_v3 import (HARNESSES, STOPWORDS, QuestionCodes, _allowed_statuses, _json, _name_candidates, _name_match_score,
                      _status_allowed, _strict_terms, _tokens, pack_context, query_words, record_aliases, record_surface,
                      records_generation, second_stems, signature_epoch)

# #83 chose 0.15 on one 263-note Turkish vault without a coverage cap. With the cap, on a
# second 1,285-note vault 0.20 is the lowest floor that keeps everyday and agent-command
# noise at or below the note-level path (0.15 exceeds it on both); docs/v3/PREFERENCES.md
# has the numbers. Measure yours with scripts/evaluate_v3_passages.py and set
# strict_floor in the runtime retrieval.json.
FLOOR = 0.20
MIN_SHARED = 2  # Multiword queries; one-word queries require one match at the same floor.
COVERAGE_CAP = 4
BLOCK_TARGET = 900
BLOCK_OVERLAP = 200
# V3's own record paths, always excluded. receipts/ is never indexed by sync; it is listed
# for explicit callers. Personal archive folders are added through strict_exclude.
DEFAULT_EXCLUDE = ("daily/", "receipts/")
CONFIG_NAME = "retrieval.json"
CACHE_NAME = "passages.json"
# What the sync worker last warmed the cache for (warm); a prompt never reads it.
WARM_NAME = "passages-warm.json"
# A pool the cache file could not take is built again after this long, not after every change.
WARM_RETRY_SECONDS = 86400
CACHE_VERSION = 1
# The index of a vault of eight or nine thousand notes passes 64 MiB. A cache that is refused leaves
# every prompt to start the index again. From AvenoxBeyin 3.28.0, MIT License, Copyright (c) 2026 Avenox.
CACHE_MAX_BYTES = 128 * 1024 * 1024
# From this many records on the cache is written as ASCII: one emoji in a heading would widen the
# whole text a prompt decodes to four bytes a character.
CACHE_ESCAPE_RECORDS = 1024
MAX_EXCLUDES = 64
# Tokenising budget per call for records the cache does not know yet. At least one record
# is always processed, so progress is guaranteed on any machine.
BUILD_SECONDS = 1.0


class IndexPending(RuntimeError):
    """The index is still being built; the caller falls back to the note-level path.

    pending_total is the size of the pool being built, so the caller can tell a small pool
    (the note-level path is quick) from a large one (it is not)."""

    def __init__(self, message, pending_total=0):
        super().__init__(message)
        self.pending_total = pending_total


# Only the opening "#" run is a pattern; the title and its optional closing "#" sequence are
# trimmed in _heading. One pattern for both let a heading line with a long run of spaces or
# tabs backtrack quadratically (about 10 s for 40,000 spaces), inside a hook turn.
_HEADING = re.compile(r" {0,3}(#{1,6})(?=[ \t]|$)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_SENTENCE = re.compile(r"[.!?…][\"')\]]*\s+")


def _heading(bare):
    """(level, title) of an ATX heading line, or None. Linear in the line length."""
    match = _HEADING.match(bare)
    if not match:
        return None
    title = bare[match.end():].strip(" \t")
    body = title.rstrip("#")
    if body != title and body[-1:] in (" ", "\t"):  # a closing sequence needs a space before it
        title = body.rstrip(" \t")
    return len(match.group(1)), title.strip()


def _path_key(value):
    return unicodedata.normalize("NFC", value.replace("\\", "/")).casefold()


def settings(state_dir):
    """Optional runtime config; an invalid file means defaults, never a broken hook.

    strict_exclude adds prefixes to DEFAULT_EXCLUDE; it cannot remove V3's own paths.
    """
    result = {"floor": FLOOR, "exclude": DEFAULT_EXCLUDE}
    path = Path(state_dir) / CONFIG_NAME
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            return result
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return result
    if not isinstance(value, dict):
        return result
    floor = value.get("strict_floor")
    if type(floor) in (int, float) and 0.0 <= floor <= 2.0:
        result["floor"] = float(floor)
    exclude = value.get("strict_exclude")
    if (isinstance(exclude, list) and len(exclude) <= MAX_EXCLUDES and
            all(isinstance(item, str) and 0 < len(item.strip()) and len(item) <= 256 for item in exclude)):
        extra = tuple(item.replace("\\", "/") for item in exclude)
        result["exclude"] = DEFAULT_EXCLUDE + tuple(item for item in extra if item not in DEFAULT_EXCLUDE)
    return result


def _windows(text, start, end, target, overlap):
    """Cut an oversized span on sentence, then whitespace, boundaries; windows overlap."""
    if end - start <= target + overlap:
        return [(start, end)]
    out = []
    cursor = start
    while cursor < end:
        limit = min(end, cursor + target + overlap)
        if limit >= end:
            out.append((cursor, end))
            break
        window = text[cursor:limit]
        cut = None
        for match in _SENTENCE.finditer(window, target // 2):
            cut = cursor + match.end()
        if cut is None:
            space = max(window.rfind(" ", target // 2), window.rfind("\n", target // 2))
            cut = cursor + space + 1 if space > 0 else limit
        out.append((cursor, cut))
        # Carry the trailing sentences (or words) that fit in `overlap` into the next window.
        back = text[max(cursor + 1, cut - overlap):cut]
        match = _SENTENCE.search(back)
        if match and match.end() < len(back):
            nxt = cut - len(back) + match.end()
        else:
            space = back.find(" ")
            nxt = cut - len(back) + space + 1 if 0 <= space < len(back) - 1 else cut
        cursor = max(nxt, cursor + 1)
    return out


def split_blocks(text, target=BLOCK_TARGET, overlap=BLOCK_OVERLAP):
    """Heading-aware Markdown blocks as (heading path, start, end) spans of `text`.

    Spans index the text itself, so a delivered excerpt is a verbatim slice. Blank lines
    separate paragraphs; ATX headings outside fenced code start a section and travel as a
    path of the two nearest headings. "#tag" lines and "# comments" inside code fences are
    not headings. CRLF text keeps its offsets.
    """
    units = []
    heads = []
    fence = None
    start = last = None
    offset = 0

    def close():
        nonlocal start, last
        if start is not None and last is not None and text[start:last].strip():
            units.append((" > ".join(title for _, title in heads[-2:]), start, last))
        start = last = None

    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\r\n")
        line_start, offset = offset, offset + len(line)
        marker = _FENCE.match(bare)
        if fence is not None:
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
            last = line_start + len(bare)
            continue
        if marker:
            fence = marker.group(1)
            start = line_start if start is None else start
            last = line_start + len(bare)
            continue
        heading = _heading(bare)
        if heading:
            close()
            level = heading[0]
            while heads and heads[-1][0] >= level:
                heads.pop()
            heads.append(heading)
            continue
        if not bare.strip():
            close()
            continue
        start = line_start if start is None else start
        last = line_start + len(bare)
    close()
    spans = []
    for head, begin, end in units:
        for low, high in _windows(text, begin, end, target, overlap):
            piece = text[low:high]
            stripped = piece.strip()
            if stripped:
                low += len(piece) - len(piece.lstrip())
                spans.append((head, low, low + len(stripped)))
    return spans


def _meta(record):
    alias_text = " ".join(record_aliases(record))
    facts = record.get("facts") or {}
    return _tokens(record["source"] + " " + str(record.get("title", "")) + " " + alias_text +
                   (" " + _json(facts) if facts else ""))


def _key(record):
    digest = hashlib.sha256()
    digest.update(_json({k: record.get(k) for k in ("id", "revision", "source", "source_sha256",
                                                     "title", "aliases", "facts")}).encode())
    digest.update(record["text"].encode("utf-8", "surrogatepass"))
    return digest.hexdigest()


def _passages(record):
    meta = _meta(record)
    text = record["text"]
    out = [[head, start, end, " ".join(sorted(_tokens(head + " " + text[start:end]) | meta))]
           for head, start, end in split_blocks(text)]
    return out or [["", 0, 0, " ".join(sorted(meta))]]  # a title/facts-only record stays findable


def _valid(entry, text):
    return isinstance(entry, list) and bool(entry) and all(
        isinstance(item, list) and len(item) == 4 and isinstance(item[0], str) and isinstance(item[3], str)
        and type(item[1]) is int and type(item[2]) is int and 0 <= item[1] <= item[2] <= len(text)
        for item in entry)


# Derived tokens depend on the stemmer, not only on the record: a release that changes
# _tokens must rebuild the cache instead of mixing old and new stems. The probe needs a
# word every new rule changes: the #430 verb and vowel-loss rules, the apostrophe (#hafiza), the -ki
# and the o of telefonda (1.0.78).
_PROBE = ("Kütüphanesindeki notlarımızı güncellediler; running tests quickly İstanbul ŞEHİR 2026 kurulmalı metni claude Kaya'nın"
          " telefonda O'Reilly")
_PARAMS = [BLOCK_TARGET, BLOCK_OVERLAP, hashlib.sha256(" ".join(sorted(_tokens(_PROBE))).encode()).hexdigest()[:16]]


def _read_cache(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > CACHE_MAX_BYTES:
            return None
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(blob, dict) or blob.get("version") != CACHE_VERSION or
            blob.get("params") != _PARAMS or not isinstance(blob.get("records"), dict)):
        return None
    return blob


def _write_cache(path, blob):
    """True when the cache was written."""
    temporary = None
    try:
        # Measured in bytes, as _read_cache does: a cache over the limit is refused by every read.
        escape = len(blob.get("records", ())) >= CACHE_ESCAPE_RECORDS
        data = json.dumps(blob, ensure_ascii=escape, separators=(",", ":")).encode("utf-8")
        if escape and len(data) > CACHE_MAX_BYTES:
            del data  # the escapes alone may be what does not fit
            data = json.dumps(blob, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) > CACHE_MAX_BYTES or path.is_symlink():
            return False
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=".passages-",
                                         suffix=".tmp", delete=False) as handle:
            temporary = handle.name
            os.chmod(temporary, 0o600)
            handle.write(data)
        os.replace(temporary, path)
        temporary = None
        return True
    except OSError:
        return False  # a cache that cannot be written (or is locked on Windows) is a slow path
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


class Index:
    def __init__(self, passages, block_df, source_df, sources, saved=None):
        # [(record, head, start, end, " token token ... ")]: tokens stay one padded string,
        # so matching a query is a few substring probes instead of a set per passage.
        self.passages = passages
        self.block_df = block_df
        self.source_df = source_df
        self.sources = sources
        # True or False when this build wrote the cache file, None when it had nothing to write.
        self.saved = saved


def build(state_dir, pool, write=True, deadline=None, only=False):
    """Index for `pool`; raises IndexPending when `deadline` stops a cold build midway. With `only`
    the cache keeps nothing else: the words of a deleted or hidden note go with it."""
    path = Path(state_dir) / CACHE_NAME
    blob = _read_cache(path) or {"records": {}}
    cached = blob["records"]
    keys, fresh, changed, complete, built = [], {}, False, True, 0
    for record in pool:
        key = _key(record)
        keys.append(key)
        entry = cached.get(key)
        if not _valid(entry, record["text"]):
            if built and deadline is not None and time.monotonic() > deadline:
                complete = False
                continue
            entry, changed = _passages(record), True
            built += 1
        fresh[key] = entry
    fingerprint = hashlib.sha256("\n".join(keys).encode()).hexdigest()
    reuse = (complete and blob.get("pool") == fingerprint and isinstance(blob.get("block_df"), dict)
             and isinstance(blob.get("source_df"), dict))
    block_df, source_df = (blob["block_df"], blob["source_df"]) if reuse else ({}, {})
    if complete and not reuse:
        for entry in fresh.values():
            seen = set()
            for _head, _start, _end, tokens in entry:
                split = tokens.split()
                seen.update(split)
                for token in split:
                    block_df[token] = block_df.get(token, 0) + 1
            for token in seen:
                source_df[token] = source_df.get(token, 0) + 1
        changed = True
    saved = None
    if write and changed:
        # Keep other pools' entries (another audience or project) within a bound.
        records = dict(cached) if not only and len(cached) <= 2 * len(fresh) + 256 else {}
        records.update(fresh)
        state = {"version": CACHE_VERSION, "params": _PARAMS, "records": records}
        if complete:
            state.update(pool=fingerprint, block_df=block_df, source_df=source_df)
        saved = _write_cache(path, state)
    if not complete:
        raise IndexPending(f"passage index pending: {len(fresh)}/{len(keys)} records", pending_total=len(keys))
    passages = [(record, head, start, end, " " + tokens + " ")
                for key, record in zip(keys, pool) for head, start, end, tokens in fresh[key]]
    return Index(passages, block_df, source_df, len(pool), saved)


def _weight(shared, frequency, total, size):
    idf_max = math.log((total + 1) / 2) + 1
    weight = sum(math.log((total + 1) / (frequency.get(token, 0) + 1)) + 1 for token in shared)
    return weight / idf_max / math.log(10 + size)


def _surface(passage):
    record, head, start, end = passage[:4]
    return record_surface(record, head + "\n" + record["text"][start:end])


def search(index, terms, limit=5, floor=FLOOR, min_shared=MIN_SHARED, variants=None, seconds=None, codes=()):
    """Best admitted passage per source, ranked. Returns [(rank weight, passage), ...].

    `variants` maps a term to the vault's words that stand for it; a term without an entry
    is matched as it is. `seconds` is second_stems of the question, for a passage that holds none
    of a term's own words; `codes` its QuestionCodes: a passage that holds one answers it."""
    terms = _strict_terms(terms)
    if not terms or limit < 1:
        return []
    variants = variants or {}
    # For a one-word query two shared terms are impossible; keep the calibrated weight floor.
    min_shared = min(min_shared, len(terms))
    passages_total = max(1, len(index.passages))
    sources_total = max(1, index.sources)
    wanted = min(len(terms), COVERAGE_CAP)
    probes = [(term, [" " + form + " " for form in (variants.get(term) or (term,))]) for term in sorted(terms)]
    # A genitive ("balonun" is balon+un or balo+nun) reads as the root the notes use more.
    seconds = {term: (second, " " + second + " ", test) for term, (second, test) in (seconds or {}).items()
               if term != second + "n" or index.source_df.get(second, 0) > index.source_df.get(term, 0)}
    held, others = {}, terms  # `others`: what a passage without the code is asked for
    if codes:
        every = [[" " + stem + " " for stem in stems] for stems in codes.stems]
        for at, passage in enumerate(index.passages):
            if any(all(probe in passage[4] for probe in stems) for stems in every):
                held[at] = codes.held_by(_surface(passage))
        held = {at: stems for at, stems in held.items() if stems}
        if held or codes.capital:
            # A passage that does not hold the code shares no word with it: SÜRÜM-10 is not ÇÖZÜM-10.
            others = terms - codes.parts
            probes = [(term, alternatives) for term, alternatives in probes if term in others]
    best = {}

    def rated(passage, shared, sure):
        """The passage's rank with these words of the question, or None when they are too few."""
        if len(shared) < min_shared and not sure:
            return None
        size = passage[4].count(" ") - 1
        coverage = 1.0 if sure else min(1.0, len(shared) / wanted)
        if _weight(shared, index.block_df, passages_total, size) * coverage < floor and not sure:
            return None
        return _weight(shared, index.source_df, sources_total, size) * coverage + sure

    def named(record, sure):
        names_wanted = terms if sure else others
        score = _name_match_score(record, names_wanted)
        if seconds and not score:
            names = " ".join(_name_candidates(record))
            also = {second for second, _probe, test in seconds.values() if test(names)}
            score = _name_match_score(record, names_wanted | also) if also else 0
        return 10.0 * score

    def keep(rank, passage):
        ident = passage[0]["id"]
        if ident not in best or rank > best[ident][0]:
            best[ident] = (rank, passage)

    hoped = []  # (the rank with every second stem, ...): whether the passage writes the words is still to be read
    for at, passage in enumerate(index.passages):
        tokens = passage[4]
        shared, missed = sorted(held.get(at, ())), []
        for term, alternatives in probes:
            hit = next((probe for probe in alternatives if probe in tokens), None)
            if hit is not None:
                shared.append(hit[1:-1])
            elif term in seconds and seconds[term][1] in tokens:
                missed.append(seconds[term])
        sure = at in held
        if missed:
            rank = rated(passage, shared + [second for second, _probe, _test in missed], sure)
            if rank is not None:
                hoped.append((rank + named(passage[0], sure), at, shared, missed, sure))
            continue
        rank = rated(passage, shared, sure)
        if rank is not None:
            keep(rank + named(passage[0], sure), passage)
    # Best hope first, and no further than the answer needs: a common word would otherwise have the
    # text of most passages read for a question that shows five.
    hoped.sort(key=lambda one: (-one[0], one[1]))
    for hope, at, shared, missed, sure in hoped:
        if len(best) >= limit and sorted((rank for rank, _passage in best.values()), reverse=True)[limit - 1] > hope:
            break
        passage = index.passages[at]
        surface = _surface(passage)
        rank = rated(passage, shared + [second for second, _probe, test in missed if test(surface)], sure)
        if rank is not None:
            keep(rank + named(passage[0], sure), passage)
    ranked = list(best.values())
    ranked.sort(key=lambda item: (item[1][0].get("updated_at", ""), item[1][0]["id"]), reverse=True)
    ranked.sort(key=lambda item: -item[0])
    return ranked[:limit]


# A person's day log (daily/YYYY-MM-DD.md; daily/v3 is the engine's own) can hold what
# happened that day and nowhere else: "macbook bataryasına kaç para verdim". Logs repeat the
# vault's words (imported chat histories land there too), so they are searched only when no
# note answers, and at most DAY_LOGS of them come back (#hafiza).
_DAY_LOG = re.compile(r"^daily/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$")
DAY_LOGS = 1
# A log answers in place of the notes only for most of the question: a log shares two words
# with nearly any question, being a day of everything.
LOG_COVERAGE = 0.75


def _covers(tokens, terms, variants=None):
    """The share of a question's words (at most COVERAGE_CAP of them) a passage holds."""
    variants = variants or {}
    shared = sum(1 for term in terms if any(" " + form + " " in tokens for form in (variants.get(term) or (term,))))
    return min(1.0, shared / max(1, min(len(terms), COVERAGE_CAP)))


def _left_out(store, exclude):
    """source -> True when pool() never admits a record of that source, whatever its fields."""
    prefixes = tuple(_path_key(prefix) for prefix in exclude)
    log_prefixes = tuple(_path_key(prefix) for prefix in exclude if prefix not in DEFAULT_EXCLUDE)

    def left_out(source):
        if _DAY_LOG.match(source):
            return bool(log_prefixes) and _path_key(source).startswith(log_prefixes)
        return source.startswith(store.STRICT_EXCLUDE) or _path_key(source).startswith(prefixes)
    return left_out


def pool(store, eligible, statuses=None, exclude=DEFAULT_EXCLUDE, superseded=None):
    """The strict candidate set of MemoryStore._retrieve, minus configured record paths; a
    person's day logs stay in (DAY_LOGS)."""
    if superseded is None:
        superseded = store._superseded_ids()
    left_out = _left_out(store, exclude)
    allowed_statuses = _allowed_statuses(statuses)
    result = []
    for record in eligible:
        source = str(record.get("source", ""))
        if record["id"] in superseded or not _status_allowed(record, allowed_statuses) or left_out(source):
            continue
        result.append(record)
    return result


def strict_records(store, exclude=DEFAULT_EXCLUDE):
    """The records the strict path can deliver, without reading the payloads pool() leaves out.

    A chat-history import (daily/import-*.md) or another excluded folder can be most of the
    index; decoding it and hashing its sources on every prompt made each turn wait on bytes it
    never delivers. Markdown-owned records are left out by their source in markdown_sources;
    records without one (ingest) are read and left to pool(). Day logs stay, for _dated().
    """
    left_out = _left_out(store, exclude)
    with store._connect() as db:
        try:
            owned = db.execute("SELECT id, source FROM markdown_sources").fetchall()
        except sqlite3.OperationalError:
            owned = []  # a store that never synced Markdown
        skipped = sorted(ident for ident, source in owned if left_out(str(source)))
        if not skipped:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM records ORDER BY id")]
        try:
            rows = db.execute("SELECT payload FROM records WHERE id NOT IN (SELECT value FROM json_each(?)) "
                              "ORDER BY id", (json.dumps(skipped),)).fetchall()
        except sqlite3.OperationalError:
            # SQLite built without JSON functions: the same rows, filtered here.
            skip = set(skipped)
            return [json.loads(payload) for ident, payload in db.execute("SELECT id, payload FROM records ORDER BY id")
                    if ident not in skip]
    return [json.loads(row[0]) for row in rows]


def signatures(store):
    """{id: (source, stat signature)} that sync settled for the records as they are in the index now.

    Empty when any of them may not be: another writer has touched the records since (the counter the
    signatures were saved with has moved), or another version of the engine wrote them.
    From AvenoxBeyin 3.31.0 (#1726), MIT License, Copyright (c) 2026 Avenox.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        # Not imported from beyin_v3_sync: loading that module costs every prompt its compile time.
        epoch = signature_epoch(os.path.join(here, "beyin_v3_sync.py"), os.path.join(here, "beyin_v3.py"))
        with store._connect() as db:
            stored = dict(db.execute("SELECT key, value FROM metadata WHERE key IN "
                                     "('source_signature_epoch', 'signature_generation')"))
            generation = records_generation(db)
            if stored.get("source_signature_epoch") != epoch or generation is None or (
                    stored.get("signature_generation") != generation):
                return {}
            return {ident: (source, tuple(signature)) for ident, source, *signature in db.execute(
                "SELECT id, source, size, mtime_ns, ctime_ns, ino FROM source_signatures WHERE payload_sha256 <> ''")}
    except (sqlite3.Error, OSError):
        return {}


def warm(store):
    """Build the per-turn index after a sync, in a sync worker no prompt waits for (the Stop at the
    end of an agent turn). True when it built.

    A prompt builds what the cache lacks for at most BUILD_SECONDS and then falls back, and a
    prompt that reads the previous index (its sync still running) never saves what it built: a
    large vault, or every vault after a release that changes the stemmer, stayed cold turn after
    turn. Here the same pool the hook reads (internal, no project, the configured exclusions) is
    built with no deadline. Nothing is done while the index is unchanged since the last warm. A
    pool the cache file could not take (over CACHE_MAX_BYTES) is not built again for
    WARM_RETRY_SECONDS whatever changes: each change would otherwise cost a slow laptop the whole
    build for nothing after every agent turn.
    """
    config, stamp = _warm_stamp(store)
    if not _warm_due(store, stamp):
        return False
    records = strict_records(store, config["exclude"])
    eligible, _stale = store._eligible("internal", None, records=records)
    candidates = pool(store, eligible, None, config["exclude"], superseded=store.superseded_ids())
    index = build(store.state_dir, candidates, write=True, only=True)
    if stamp["generation"] is not None:
        _write_cache(Path(store.state_dir) / WARM_NAME, dict(stamp, saved=index.saved, at=time.time()))
    return True


def _warm_stamp(store):
    config = settings(store.state_dir)
    with store._connect() as db:
        generation = records_generation(db)
    return config, {"generation": generation, "params": _PARAMS, "exclude": list(config["exclude"])}


def _warm_due(store, stamp):
    if stamp["generation"] is None:
        return True
    try:
        noted = json.loads((Path(store.state_dir) / WARM_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if not isinstance(noted, dict) or (noted.get("params"), noted.get("exclude")) != (stamp["params"], stamp["exclude"]):
        return True
    if noted.get("saved") is False:
        at = noted.get("at")
        return not (isinstance(at, (int, float)) and 0 <= time.time() - at < WARM_RETRY_SECONDS)
    return not (noted.get("generation") == stamp["generation"] and (Path(store.state_dir) / CACHE_NAME).is_file())


def _dated(eligible, query, terms, today=None):
    """The logs of the days a question names (beyin_v3_tarih), each at its passage that shares
    the most of the question's words, else its start; newest wins a tie of two logs of a day."""
    from beyin_v3_tarih import day_of, days
    wanted = days(query, today)
    if not wanted:
        return []
    logs = {}
    for record in eligible:
        day = day_of(record.get("source", ""))
        if day in wanted:
            logs.setdefault(day, []).append(record)
    found = []
    for day in wanted:
        for record in sorted(logs.get(day, ()), key=lambda one: str(one.get("source", ""))):
            blocks = _passages(record)
            best = max(blocks, key=lambda block: sum(1 for term in terms if " " + term + " " in " " + block[3] + " "))
            head, start, end = best[0], best[1], best[2]
            if end <= start:
                start, end = 0, len(record["text"])
            body = record["text"][start:end]
            excerpt = head + "\n\n" + body if head else body
            found.append(dict(record, text=excerpt, text_truncated=body != record["text"]))
    return found


# beyin_v3_arama answers a turn first and is silent where it is not sure. A short question gets this search's answer
# then: it knows the vault's synonyms and the English word beside the Turkish one, and is content with less. Not a long
# prompt, one that asks nothing, or one about code: those share words with some note always. Measured on held-out
# questions (29 December 2026; the older search alone, then both): the right note first 46 and 57 % of 160, a note where
# none was needed 49 and 16 % of 160; on our own Turkish vault 53 and 53 % of 34.
SHORT_QUESTION = 8  # words, without those that say how it is asked
SHORT_TOPIC = 4  # and of a prompt that only names its topic: "macbook bataryası servis ücreti"
_TOPIC = re.compile(r"\w{3,}[iu]\W*$")  # looked for in the last letters only: a pasted key is one long word
_ASKING = re.compile(r"\?|\b(?:ne|neyi|neye|neyin|neler|neden|niye|nicin|nasil\w*|hangi\w*|kim\w{0,4}|kac\w*|nere\w*|"
                     r"m[iu](?:y?[dm][iu]\w*|y[iu]m|yiz|sin\w*)?|ney[dm]i\w*|what\w*|which|who|whose|when|where|how|did|does|is|are)\b")


def short_question(query, project=None):
    """Whether a turn beyin_v3_arama is silent about is one this search may answer."""
    from beyin_v3_arama import CODE, _fold
    terms = _strict_terms(query_words(query) - _tokens(project or ""))
    said = _fold(query)
    asks = len(terms) <= SHORT_QUESTION and _ASKING.search(said) or len(terms) <= SHORT_TOPIC and _TOPIC.search(said[-60:])
    return bool(terms and asks) and len(CODE & _tokens(query)) < 2


def context_for(store, harness, query, project=None, audience="internal", statuses=None, limit=5,
                budget_chars=8000, strict=True, today=None, only_days=False):
    """Strict per-turn context from passages. Same result shape as MemoryStore.retrieve.

    A question that names a day ("dün", "geçen cuma", "12 Ekim") gets that day's log first,
    though logs are otherwise left out of the per-turn search (`today` is the day it counts from); `only_days`: nothing
    but these logs."""
    if harness not in HARNESSES:
        raise ValueError("unsupported harness")
    if strict is not True:
        raise ValueError("passage retrieval is the strict path only")
    if audience not in ("public", "internal", "private"):
        raise ValueError("invalid audience")
    if not isinstance(query, str) or type(limit) is not int or limit < 0 or type(budget_chars) is not int or budget_chars < 0:
        raise ValueError("invalid query or budget")
    if isinstance(statuses, str):
        statuses = [statuses]
    config = settings(store.state_dir)
    # The signatures first: a sync that commits between the two reads leaves an old signature beside a
    # new record, which then does not match its file, never the other way round.
    known = signatures(store)
    records = strict_records(store, config["exclude"])
    args = (store, query, project, audience, statuses, limit, budget_chars, today, config, records, only_days)
    result = _context_from(*args, known)
    if not known or not result["records"]:
        return result
    # A signature misses a rewrite that kept size and times, such as a note made private: what goes
    # into the prompt is read from disk again, and one that changed has the search read everything.
    delivered = {record["id"] for record in result["records"]}
    current, _stale = store._eligible(audience, project, records=[one for one in records if one["id"] in delivered])
    if {record["id"] for record in current} == delivered:
        return result
    return _context_from(*args, None)


def _context_from(store, query, project, audience, statuses, limit, budget_chars, today, config, records, only_days, known):
    eligible, stale_count = store._eligible(audience, project, records=records, signatures=known)
    if only_days:
        terms = _strict_terms(query_words(query) - _tokens(project or ""))
        return pack_context(_dated(eligible, query, terms, today)[:limit], limit, budget_chars, stale_count)
    # Retired by any trusted record, the left-out ones included (#201): the last sync's result
    # while the index is unchanged, so the left-out payloads are not decoded for it either.
    candidates = pool(store, eligible, statuses, config["exclude"], superseded=store.superseded_ids())
    index = build(store.state_dir, candidates, write=not store.read_only,
                  deadline=time.monotonic() + BUILD_SECONDS)
    if candidates and not index.passages:
        raise RuntimeError("passage index is empty")  # a failure, not an answer: caller falls back
    terms = _strict_terms(query_words(query) - _tokens(project or ""))
    records = _dated(eligible, query, terms, today)[:limit]
    if not terms:
        return pack_context(records, limit, budget_chars, stale_count)
    from beyin_v3_esanlam import variants as synonyms
    variants = synonyms(terms, index.block_df)
    found = search(index, terms, limit + DAY_LOGS, config["floor"], variants=variants,
                   seconds=second_stems(query, terms), codes=QuestionCodes(query))
    notes = [item for item in found if not _DAY_LOG.match(str(item[1][0].get("source", "")))][:limit]
    logs = [] if notes else [item for item in found if _DAY_LOG.match(str(item[1][0].get("source", "")))
                             and _covers(item[1][4], terms, variants) >= LOG_COVERAGE][:DAY_LOGS]
    chosen = [(passage, True) for _rank, passage in notes + logs]
    try:
        # What the notes say, where the person set it up (beyin.py anlam); None leaves the words' answer as it is.
        import beyin_v3_anlam as meaning
        near = meaning.for_turn(store.state_dir, query, index, notes + logs, terms, lambda source: bool(_DAY_LOG.match(source)))
        chosen = chosen if near is None else near
    except Exception:
        pass  # an addition can never cost the turn its search
    for (record, head, start, end, _tokens_), whole in chosen:
        body = record["text"][start:end] if whole else meaning.excerpt(record["text"][start:end])
        excerpt = head + "\n\n" + body if head else body
        # Only text and text_truncated change, so advisor signatures still match the index.
        if not any(one["id"] == record["id"] for one in records):
            records.append(dict(record, text=excerpt, text_truncated=body != record["text"]))
    return pack_context(records[:limit], limit, budget_chars, stale_count)
