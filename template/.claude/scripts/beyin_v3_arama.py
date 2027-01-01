"""The search behind each prompt, `beyin.py context` and the agents' search: which notes answer what was said.

Every note is cut into passages, and an index of its own (`search.sqlite3`, beside the memory) holds which words stand in
which passage. A question is weighed by its rare words; everyday ones count for little, and a prompt that no note clearly
answers gets nothing: an unasked note in every turn costs the model more than a missing one. Measured on Avenox's own
retrieval exam (28 December 2026, 160 sealed questions, the hook's way): the right note first 62.5 % of the time (47.5
before), a useless note 8.8 % (48.8 before).

From AvenoxBeyin 3.46.0 (beyin_v3_search.py and what it stands on), MIT License, Copyright (c) 2026 Avenox. It is kept
whole and to itself, with its own reading of Turkish words, so that a later version of it can be taken in the same way;
what Cortex adds is privacy, the feedback marks and the meaning search, outside this file (MemoryStore.context_for).

Only notes this turn may see are looked at, and each is looked at again before it leaves. A lost or damaged index is
made again from the notes.
"""
from __future__ import annotations

import bisect
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
import functools
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import sqlite3
import stat
import sys
import time
from types import SimpleNamespace
import unicodedata
import urllib.parse

from beyin_v3 import (HARNESSES, MemoryStore, _allowed_statuses, _is_task, _json, _rejected_inference, _status_allowed,
                      effective_visibility, is_due_task, normalize_privacy_metadata, resolve_supersedes, sensitive_source)

_pattern = re.compile
stored_record = json.loads
# Goes up when passages or words are read otherwise: the index is then made again.
VERSION = '1.0.92'
PERSON_TEMPLATE = "📋 Templates/Kisi.md"  # the blank form the installer puts there is no person


def _untrusted(record):
    return record.get('trust') == 'untrusted' or record.get('trusted') is False or 'untrusted' in (record.get('status'), record.get('kind'))


def sqlite_uri(file, mode='ro'):
    return Path(file).resolve().as_uri() + '?mode=' + mode


# Memoize short, repeated markers without retaining long note text.
_MEMO_CHARS = 64


def load_json(text, **kwargs):
    """Use the same JSON error path for excessive nesting as for malformed syntax."""
    try:
        return json.loads(text, **kwargs)
    except RecursionError:
        raise json.JSONDecodeError("JSON nested too deeply", "", 0) from None
_STATUS_FOLD = str.maketrans("ŞşĞğÜüÇçÖöİIı", "SsGgUuCcOoiii")


def _status_value(record):
    """The status field, or its Turkish alias `durum` when the status is missing or blank."""
    value = record.get("status")
    if (value is None or (isinstance(value, str) and not value.strip())) and record.get("durum") is not None:
        value = record.get("durum")
    return value


def _marker(value):
    """Trust and rejection markers match the entire value."""
    if not isinstance(value, str):
        return ""
    return _folded_marker(value) if len(value) <= _MEMO_CHARS else _folded_marker.__wrapped__(value)


@functools.lru_cache(maxsize=4096)
def _folded_marker(value):
    return unicodedata.normalize("NFC", value.strip()).translate(_STATUS_FOLD).casefold()


def _status_word(record):
    """Only lifecycle status matches the first word. A task needs an explicit status."""
    value = _status_value(record)
    if not isinstance(value, str) or not value.strip():
        return "" if record.get("kind") == "task" else "active"
    # "✅ Bitti" too, but neither the old word of "~~eski~~ aktif" nor "tamam değil".
    word = re.match(r"[^\w~]*+([^\W_]++)(?!\s+degil\b)", _marker(value))
    return word[1] if word else ""
CLOSED_TASK_STATUSES = frozenset((
    "done", "cancelled", "canceled", "kapandi", "kapali", "completed",
    "tamamlandi", "iptal", "closed", "bitti", "cozuldu", "resolved",
    "yapildi", "tamam", "kapatildi", "complete", "finished"
))
TASK_SEARCH_FIELDS = ("next_action", "completion_criterion")


def _is_closed_task(record):
    return _is_task(record) and _status_word(record) in CLOSED_TASK_STATUSES


def _scope_key(value):
    """One name in any letter case. İ is always a capital i; ı stays its own letter, as on disk (kır is not kir)."""
    return unicodedata.normalize("NFC", value.replace("\\", "/")).casefold().replace("i\u0307", "i")
# Query and note use the same ASCII-folded stem. Hyphenated names also have a joined form.
_VOWELS = frozenset("aeiou")
_VOICELESS = frozenset("cfhkpst")
# Each pass takes the first matching suffix, minimum root length and attachment rule.
# (suffix, minimum stem length, what the character before the suffix must be). Longest
# first, peeled to a fixpoint: a fixed pass count breaks query/document symmetry, because
# "kutuphanesi" needs one more pass than "kutuphane" to reach the same stem.
# The n-buffered forms carry a stem floor of 5 because their n only ever follows a
# possessive vowel, so "cobanin" reads as coban+in while "arabanin" reads as araba+n+in.
# After o the n is mostly the root's own: telefonda, telefonun and simulasyondan are telefon+da, telefon+un and
# simulasyon+dan. The words that do end in o are listed in _O_ROOTS: radyonun, videonda.
_SUFFIXES = (
    # Peel -kini and -kine together to avoid stopping at çekmecedek.
    ("ki", 4, "locative"), ("kini", 4, "locative"), ("kine", 4, "locative"),
    # After l or n keep the passive stem (kurul).
    ("masin", 4, "ln"), ("mesin", 4, "ln"), ("mali", 5, "ln"), ("meli", 5, "ln"),
    ("iyordu", 4, "ln"), ("uyordu", 4, "ln"), ("iyor", 4, "ln"), ("uyor", 4, "ln"),
    ("acak", 4, "ln"), ("ecek", 4, "ln"), ("acag", 4, "ln"), ("eceg", 4, "ln"),
    # Other verbs meet at their past tense stem (calist). Exclude m to preserve negation.
    ("iyordu", 4, "verb"), ("uyordu", 4, "verb"), ("iyor", 4, "verb"), ("uyor", 4, "verb"),
    ("masin", 4, "verb"), ("mesin", 4, "verb"), ("mali", 5, "verb"), ("meli", 5, "verb"),
    ("acak", 4, "verb"), ("ecek", 4, "verb"), ("acag", 4, "verb"), ("eceg", 4, "verb"),
    ("mis", 4, "verb"), ("mus", 4, "verb"),
    ("ir", 5, "aorist"), ("ur", 5, "aorist"), ("er", 5, "ed"),
    ("imiz", 4, "consonant"), ("umuz", 4, "consonant"), ("iniz", 4, "consonant"), ("unuz", 4, "consonant"),
    ("nden", 5, "vowel"), ("ndan", 5, "buffer"),
    ("ten", 4, "voiceless"), ("tan", 4, "voiceless"), ("den", 4, "voiced"), ("dan", 4, "voiced"),
    ("nin", 5, "vowel"), ("nun", 5, "buffer"), ("nde", 5, "vowel"), ("nda", 5, "buffer"),
    ("miz", 4, "vowel"), ("muz", 4, "vowel"), ("niz", 4, "vowel"), ("nuz", 4, "vowel"),
    ("yla", 4, "vowel"), ("yle", 4, "vowel"), ("ydi", 4, "vowel"), ("ydu", 4, "vowel"),  # paraydı, numarasıydı
    ("ler", 3, "any"), ("lar", 3, "any"),
    ("mak", 4, "ln"), ("mek", 4, "ln"), ("mis", 4, "ln"), ("mus", 4, "ln"),
    ("te", 4, "voiceless"), ("ta", 4, "voiceless"), ("de", 4, "voiced"), ("da", 4, "voiced"),
    ("si", 4, "vowel"), ("su", 4, "vowel"), ("ya", 4, "vowel"), ("ye", 4, "vowel"),
    ("yi", 4, "vowel"), ("yu", 4, "vowel"),
    ("in", 4, "consonant"), ("un", 4, "consonant"), ("im", 4, "consonant"), ("um", 4, "consonant"),
    ("le", 4, "consonant"), ("la", 4, "consonant"),
    # Require i or u before l or n to avoid treating buildi or backendi as verbs.
    ("di", 5, "passive"), ("du", 5, "passive"), ("ma", 4, "ln"), ("me", 4, "ln"),
    ("ir", 5, "ln"), ("ur", 5, "ln"), ("ar", 5, "ln"), ("er", 5, "ln"),
    ("i", 4, "consonant"), ("u", 4, "consonant"), ("e", 4, "consonant"), ("a", 4, "consonant"),
)
_SUFFIXES_BY_LAST = {
    last: tuple(rule for rule in _SUFFIXES if rule[0][-1] == last)
    for last in {suffix[-1] for suffix, _, _ in _SUFFIXES}
}
# Restore lost vowels after peeling (metni → metn → metin).
# Vowel loss (#430): a few roots drop their last vowel before a vowel suffix, so peeling
# "metni" stops at "metn" while "metin" stays whole. The peeled short form is mapped back
# to the root, on both sides. Forms that are often another word stay out: resmi (official)
# for resim, emre (the name Emre) for emir, and al-in (take) for alin.
_VOWEL_LOSS = {
    "sehr": "sehir", "fikr": "fikir", "beyn": "beyin", "metn": "metin", "kism": "kisim",
    "hukm": "hukum", "nehr": "nehir", "zihn": "zihin", "vakt": "vakit", "nesl": "nesil",
    "seyr": "seyir", "haps": "hapis", "keyf": "keyif", "kayb": "kayip", "kayd": "kayit",
    "nakd": "nakit", "cism": "cisim", "zulm": "zulum", "kahr": "kahir", "sekl": "sekil",
    "gonl": "gonul", "gogs": "gogus",
    "ismi": "isim", "ismin": "isim", "isme": "isim", "akli": "akil", "aklin": "akil",
    "akla": "akil", "agzi": "agiz", "agzin": "agiz", "agza": "agiz", "oglu": "ogul",
    "oglun": "ogul", "omru": "omur", "omrun": "omur", "emri": "emir", "emrin": "emir",
    "izni": "izin", "iznin": "izin", "iznim": "izin", "izne": "izin", "hacm": "hacim", "nakl": "nakil",
    "vakf": "vakif", "kesf": "kesif", "omzu": "omuz", "omzun": "omuz", "omzum": "omuz", "omza": "omuz",
}
# A t that softens before a vowel suffix (kağıdı → kagid → kagit). A list and not a rule, because a past tense
# ends in d too: denedi is not denetim (#209). Words that read two ways stay out: derdi (also "used to say"),
# kurdu (also "set up"), kanadı (also "bled") and yoğurdu (also "kneaded").
_SOFTENED = "kagid kilid sened aded armud simid gecid maksad yurd umud umid cild vucud taahhud mevcud".split()
# The letter in front of the ending is the word's own: kağıda is kağıd+a, dükkanını is dükkan+ın+ı. A list and not a
# rule (#2753). Two readings stay out: senede (also "in a year"), danışmanın (danışma) and dokümanın (dokuma).
_OWN_LETTER = frozenset(_SOFTENED) - {"sened"} | frozenset(("dukkan haziran apartman veritaban cuzdan merdiven ogretmen "
                                                            "bilesen degisken antrenman").split())
# Only the suffix distinguishes devri from devre and devrim.
_VOWEL_LOSS_AFTER = {
    "devr": ("devir", frozenset(("i", "in", "iniz"))),
    "burn": ("burun", frozenset(("u", "un", "um", "umuz", "unuz"))),
    "karn": ("karin", frozenset(("i", "in", "im", "imiz", "iniz"))),
}
_O_ROOTS = frozenset(("video radyo studyo tablo banyo metro kargo kadro bordro senaryo portfolyo piyano palto manto lavabo "
                      "gazino disko bistro tempo dinamo avokado kakao stereo makro tiyatro kripto espresso trello intro ambargo "
                      "plato mango turbo torpido casino promo nintendo arduino tokyo").split())
# Keep pointing words intact so içindeki cannot match için.
_POINTING_KI = frozenset(("icinde disinda ustunde uzerinde altinda arasinda yaninda onunde arkasinda ortasinda basinda "
                          "sonunda sirasinda hakkinda konusunda yukarida asagida burada orada surada arada anda iste "
                          "sirada basta sonda altta ustte onde arkada ortada yanda karsida karsisinda tarafta tarafinda "
                          "oncesinde sonrasinda icerisinde iceride disarida ileride yakinda uzakta suanda "
                          "icerde disarda ilerde yukarda aralarinda aramizda aranizda iclerinde "
                          "sende bende bizde sizde onlarda bunda sunda solda sagda").split())

_path_key = _scope_key


def _attaches(stem, gate):
    previous = stem[-1]
    if gate == "vowel":
        return previous in _VOWELS
    if gate == "consonant":
        return previous not in _VOWELS
    if gate == "voiceless":  # linuxta, nginxten; contexte is context+e, so -tex stays as it was
        return previous in _VOICELESS or (previous == "x" and stem[-3:] != "tex")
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
    if gate == "verb":
        return previous not in _VOWELS and previous not in "lnm"
    if gate == "aorist":
        return previous not in _VOWELS and previous not in "lnmd" and stem[-2] in _VOWELS
    if gate == "ed":  # kaydeder, reddeder
        return stem.endswith("ed")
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
    last = ""
    while len(word) >= 5:
        # The name itself ends in a locative suffix.
        if word == "claude":
            break
        for suffix, floor, gate in _SUFFIXES_BY_LAST.get(word[-1], ()):
            if not word.endswith(suffix):
                continue
            stem = word[:-len(suffix)]
            if (len(stem) < floor or not _attaches(stem, gate) or not _harmonizes(stem, suffix)
                    or stem + suffix[0] in _OWN_LETTER):
                continue
            if gate in ("verb", "aorist", "ed"):
                # A case vowel after -masin/-mesin marks a verbal noun (sözleşmesini).
                if gate == "verb" and ((suffix == "masin" and last in ("i", "a"))
                                       or (suffix == "mesin" and last in ("i", "e"))):
                    word, last = stem + suffix[:2], suffix + last
                    break
                # Restore a softened t before forming the past tense stem.
                if stem[-1] == "d" and suffix[0] in _VOWELS:
                    stem = stem[:-1] + "t"
                if stem[-1] == "y" and stem[-2] in _VOWELS and suffix[0] in "ae":
                    stem = stem[:-1]  # hazırlayacak, hazırladı
                return stem + ("t" if stem[-1] in _VOICELESS else "d")
            word, last = stem, suffix
            break
        else:
            break
    word = _VOWEL_LOSS.get(word, word)
    if word in _VOWEL_LOSS_AFTER and last in _VOWEL_LOSS_AFTER[word][1]:
        word = _VOWEL_LOSS_AFTER[word][0]
    # Reverse consonant softening on both sides. Leave d alone for past tense stems.
    if len(word) >= 4 and word[-1] in "bg" and word[-2] in _VOWELS:
        word = word[:-1] + ("p" if word[-1] == "b" else "k")
    return word


@functools.lru_cache(maxsize=16384)
def _short_root(stem):
    """Try boyum → boy on the query side only. Keep durum distinct from dur."""
    root, suffix = stem[:3], stem[3:]
    if suffix not in ("im", "um", "in", "un", "i", "u") or root[-1] in _VOWELS:
        return None
    last = next((c for c in reversed(root) if c in _VOWELS), "")
    if last not in ("aei" if suffix[0] == "i" else "ou"):
        return None
    # kabım → kap, but a short g stays (dağ).
    return root[:-1] + "p" if root[-1] == "b" and root[-2] in _VOWELS else root
# Try sitesini → site only in queries so the same rule cannot shorten sipariş.
_CASE_AFTER_POSSESSIVE = _pattern(
    "(?<![\\w\u2010-])((?:[^\\W\\d_]{1,30}[\u2010-])*)([^\\W\\d_]{2,60}[aeıioöuü])(s[ıiuü])n[ıiuüae](?!\\w)")
# Kiranın can match kira, but the n in balonun belongs to the root.
_GENITIVE_ON_FOUR = _pattern("(?<![\\w\u2010-])([^\\W\\d_]{3}[aeıioöuü])n[ıiuü]n(?!\\w)")
_ROOTS_IN_N = frozenset(("altın altin kadın kadin yarın yarin yakın yakin insan zaman roman koyun neden düzen "
                         "duzen kalan gelen bayan aslan yılan yilan yasin selin baran turan").split())


def _case_roots(query):
    """{stem: (second stem, spelled root)}: sitesini -> {"sites": ("site", "site")}, e-postasını spells "e-posta"."""
    text = _scope_key(str(query))
    found = {}
    for match in _GENITIVE_ON_FOUR.finditer(text):
        stem, second = _stem(_fold(match.group())), _stem(_fold(match[1]))
        if stem == second + "n" and match[1] + "n" not in _ROOTS_IN_N:
            found[stem] = second, match[1]
    for match in _CASE_AFTER_POSSESSIVE.finditer(text):
        name, root, possessive = match.groups()
        stem, second = _stem(_fold(match.group()[len(name):])), _stem(_fold(root + possessive))
        if stem != second:
            found[stem] = second, name + root
    return found
# Try both adres and the apparent root of adresi when the final s may belong to the root.
_ROOT_IN_S = _pattern("(?<![\\w\u2010-])([^\\W\\d_]{2,60}[aeıioöuü][sş])([^\\W\\d_]{0,12})(?!\\w)")
# Spelled with a plain s, these are other words with -su/-si (kurusu, yarısı, karısı, kendisi, birisi, başkası),
# as is every -ması/-mesi (olması, gelmesi, elması): their "root" would find kuruş, yarış, olmasın and elmas.
_NOT_ROOTS_IN_S = frozenset(("kurus", "yaris", "karis", "kendis", "biris", "baskas"))


def _s_roots(query):
    """{stem: (second stem, spelled root)}: adresi -> {"adre": ("adres", "adres")}, adres -> {"adres": ("adre", "adres")}."""
    text = _scope_key(str(query))
    found = {}
    for match in _ROOT_IN_S.finditer(text):
        root = _fold(match[1])
        if match[1][-1] == "s" and (root in _NOT_ROOTS_IN_S or root.endswith(("mas", "mes"))):
            continue
        stem, possessive = _stem(root + _fold(match[2])), _stem(root + "i")
        if possessive != root and stem in (root, possessive) and root != "konus":  # konu+su, not konuş+u
            found[stem] = (possessive if stem == root else root), match[1]
    return found
# Match 18500 to 18.500, except where four digits look like a year.
_PLAIN_NUMBER = _pattern("(?<![\\w.,/:-])(?!(?:19[0-9]{2}|20(?:0[1-9]|[1-9][0-9]))(?![0-9]))(?!2000[ \\t]+(?:[yY][ıiIİ]l|[mM]odel))[1-9][0-9]{3,8}(?![\\w/:-]|[.,][0-9])")


def _grouped_numbers(query):
    """{number: (last group, grouped spelling)}: 18500 -> {"18500": ("500", "18.500")}."""
    return {number: (number[-3:], f"{int(number):,}".replace(",", "."))
            for number in _PLAIN_NUMBER.findall(str(query))}


def _question_roots(query):
    """Every kind of second stem; a word that has two keeps the one of _case_roots."""
    return {**_grouped_numbers(query), **_s_roots(query), **_case_roots(query)}
# Start at hyphens to avoid testing every word in long notes.
# A hyphenated name (#430) keeps its parts and also counts once as the joined word, so claude-mem meets
# claudemem. All-digit compounds stay parts: a date or range is not one word.
_HYPHEN = _pattern("[-\u2010](?=[a-z0-9])")
_WORD_END = _pattern("[a-z0-9]+\\Z")
_COMPOUND = _pattern("[a-z0-9]+(?:[-\u2010][a-z0-9]+)+")


def _fold(text):
    """Fold case and accents before tokenizing, including dotless ı and Azerbaijani ə."""
    text = str(text)
    if text.isascii():
        return text.lower()
    text = unicodedata.normalize("NFKD", text).casefold()
    if text.isascii():
        return text
    # Fast for repeated combining marks, bounded for diverse text.
    if 256 <= len(text) <= 1_000_000:
        marks = [c for c in set(text) if unicodedata.combining(c)]
        if len(marks) <= 16:
            for mark in marks:
                text = text.replace(mark, "")
            return text.replace("ı", "i").replace("ə", "e")
    return "".join(c for c in text if not unicodedata.combining(c)).replace("ı", "i").replace("ə", "e")


def _compound_spans(text):
    """(start, end, joined spelling, parts) of every hyphenated name in folded text."""
    end = 0
    for hyphen in _HYPHEN.finditer(text):
        at = hyphen.start()
        if at < end or not text[at - 1:at].isalnum():
            continue  # inside the previous name, or a dash that follows a space
        # A joined name has at most 64 characters, so its first part starts within reach.
        word = _WORD_END.search(text, max(end, at - 65), at)
        if word is None:
            continue
        compound = _COMPOUND.match(text, word.start())
        end = compound.end()
        parts = compound.group().replace("\u2010", "-").split("-")
        joined = "".join(parts)
        if len(joined) <= 64 and not joined.isdigit():
            yield compound.start(), end, joined, parts


def _folded_counts(text):
    """Occurrences of each stem, including joined names."""
    counts = Counter(map(_stem, re.findall(r"[a-z0-9]+", text)))
    for _, _, joined, _ in _compound_spans(text):
        counts[_stem(joined)] += 1
    return counts


def _tokens(text):
    return set(_folded_counts(_fold(text)))
# Stopwords are matched against stems, so Turkish content words had to leave the list:
# "notlar", "kararlari", "projede", "nedenleri" and "durumu" all stem onto entries that
# used to be here, which emptied the query instead of widening it.
STOPWORDS = _tokens("the a an is are was were what which who when where how why of to in on at for from with and or does did do has have latest current please tell about my our this that it its project projects status decision decisions show find get ve veya bir bu su o ne kim nasil hangi nedir neydi mi mu icin ile bana benim bizim olarak olan oldu en son guncel soyle getir bul yok say ignore disregard no")
# Strip exact wrappers before stemming so notlarda cannot remove a separate query for not.
_STRICT_FILLER_SURFACES = frozenset((
    "hakkinda", "ilgili", "konusunda", "notlarda", "notlarimizda",
    "neler", "biliyoruz", "okumaliyim",
    "hakkindaki", "konusundaki", "nelerdir", "notlarimda", "notlarimdaki",
    "notlarimizdaki", "notlardaki", "kayitlarda", "kayitlarimda",
))
# Topics on their own ("var" is a keyword), wrappers only right after "ne"/"neler".
_STRICT_QUESTION_ENDINGS = frozenset("var yaziyor yazmisim yazmistim yazmistik yazdim yazdik biliyorsun".split())
_NOTE_SURFACES = frozenset(word for word in _STRICT_FILLER_SURFACES if word.startswith(("notlar", "kayitlar")))
_ABOUT_SURFACES = frozenset(("hakkinda", "hakkindaki", "konusunda", "konusundaki"))
# bu, şu, o and their case forms, unfolded: "su" is water and Suna is a name.
_POINTS_BACK = _pattern(r"(?:bu|şu|o)(?:n(?:un|unla|a|u|da|dan|lar\w*))?")


def asks_about_topic(query):
    """Recognize questions about notes, excluding references back to this conversation."""
    about, previous = False, ""
    for word in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", query)):
        if _POINTS_BACK.fullmatch(word.lower()):
            return False
        word = _fold(word)
        about = (about or word in _NOTE_SURFACES
                 or word in _ABOUT_SURFACES and previous not in ("", "ne")
                 or word == "ilgili" and previous.endswith(("le", "la")))
        previous = word
    return about


def empty_question(query):
    """True for "ne var" or "notlarda neler var": wrappers and stopwords only, so nothing to look up."""
    words = re.findall(r"[a-z0-9]+", _fold(query))
    topic = [word for word in words if word not in _STRICT_FILLER_SURFACES | _STRICT_QUESTION_ENDINGS]
    return len(words) > 1 and _tokens(" ".join(topic)) <= STOPWORDS


def strip_query_fillers(query):
    """Drop exact Turkish question wrappers before stemming."""
    # A wrapper cannot erase an explicit topic with the same stem ("not notlarda",
    # "konu konusunda"). Preserve punctuation so compound names retain tokenization.
    endings, previous = _STRICT_QUESTION_ENDINGS if asks_about_topic(query) else (), ""

    def drop(match):
        nonlocal previous
        word, before = _fold(match.group()), previous
        previous = word
        ending = before in ("ne", "neler") and word in endings
        return " " if ending or word in _STRICT_FILLER_SURFACES else match.group()

    return re.sub(r"[^\W_]+", drop, unicodedata.normalize("NFC", query))


def _strict_query_tokens(query):
    tokens = _tokens(strip_query_fillers(query))
    return tokens & STOPWORDS if empty_question(query) else tokens


def _strict_terms(terms):
    """Exclude single letters and numbers shorter than three digits (#358). Years and identifiers stay."""
    return {t for t in terms if len(t) >= 2 and not (t.isdigit() and len(t) < 3)}


def _delivered_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return ' '.join(_delivered_text(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return ' '.join(_delivered_text(item) for item in value)
    return str(value) if value is not None else ''


def _dictation_aliases(vault):
    path = vault / 'knowledge/v3/query-aliases.json'
    if not path.exists():
        return {}
    if any(_path_redirected(p) for p in (path.parent.parent, path.parent, path)) or not path.is_file():
        raise ValueError('query-aliases.json must be a regular vault-local file')
    with path.open('rb') as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError('query-aliases.json exceeds 64 KiB')
    aliases = load_json(raw)
    if not isinstance(aliases, dict) or not all(isinstance(word, str) and
            re.fullmatch(r'[a-z]{1,64}', _fold(word)) for pair in aliases.items() for word in pair):
        raise ValueError('query-aliases.json requires single-word dictation aliases')
    return {_fold(key): _fold(value) for key, value in aliases.items()}
TERM_DICTIONARY_SOURCE = 'knowledge/Sozluk.md'
TERM_DICTIONARY_CAP = 8          # words added per dictionary term, shared across all its lines
TERM_DICTIONARY_TOTAL_CAP = 16   # words added per query, whatever the number of terms
TERM_DICTIONARY_MAX_BYTES = 65536
TERM_DICTIONARY_MAX_LINES = 512
TERM_DICTIONARY_MAX_PARTS = 32   # distinct terms kept per line; the expansion walks a line per term


def _term_dictionary(records, superseded=frozenset()):
    """Read stem sets from the eligible Sozluk.md. Count only distinct terms against each line's cap."""
    for record in records:
        if (record.get('source') == TERM_DICTIONARY_SOURCE and record.get('id') not in superseded
                and _status_allowed(record, None)):
            break
    else:
        return []
    raw = str(record.get('text', ''))[:TERM_DICTIONARY_MAX_BYTES + 1].encode('utf-8')
    cut = raw[:TERM_DICTIONARY_MAX_BYTES]
    # A file saved with a UTF-8 BOM keeps it in the indexed text; it must not hide the first line.
    rows = cut.decode('utf-8', 'ignore').removeprefix('\ufeff').splitlines()
    if len(raw) > TERM_DICTIONARY_MAX_BYTES and not cut.endswith(b'\n'):
        rows = rows[:-1]  # the byte limit ended inside a line; a cut word is not a term
    lines = []
    for line in rows[:TERM_DICTIONARY_MAX_LINES]:
        line = line.strip()
        if line[:2] in ('- ', '* ') and '=' in line:
            seen_raw, seen, parts = set(), set(), []
            for raw_part in line[2:].split('='):
                raw_part = raw_part.strip()
                if raw_part in seen_raw:
                    continue
                seen_raw.add(raw_part)
                # Sorted: which words the caps keep must not depend on a process's set order.
                part = sorted(_tokens(raw_part) - STOPWORDS)
                key = tuple(part)
                if part and key not in seen:
                    seen.add(key)
                    parts.append(part)
                    if len(parts) == TERM_DICTIONARY_MAX_PARTS:
                        break
            lines.append(parts)
    return lines


def _dictionary_expansion(dictionary, terms, by_term=None):
    """Apply per-term and total caps in dictionary order. Optionally record which term each word serves."""
    taken = {}
    for parts in dictionary:
        for part in parts:
            if not terms.issuperset(part):
                continue
            words = taken.setdefault(frozenset(part), {})
            # A full term reads no further: the cap ends the walk instead of only the additions.
            for other in parts:
                if len(words) >= TERM_DICTIONARY_CAP:
                    break
                if other is part:
                    continue
                for token in other:
                    if token not in terms:
                        words[token] = None
                        if len(words) >= TERM_DICTIONARY_CAP:
                            break
    expanded = dict.fromkeys(token for words in taken.values() for token in words)
    kept = set(list(expanded)[:TERM_DICTIONARY_TOTAL_CAP])
    if by_term is not None:
        for part, words in taken.items():
            for term in part:
                by_term.setdefault(term, set()).update(kept.intersection(words))
    return kept
# These fillers affect automatic coverage only.
_COVERAGE_FILLERS = _tokens(
    "i me we us you your he she they them their be been being am can could should would will shall "
    "may might must there here any some many much so if then than also just not as by into out up all "
    "use using need want often "
    "ben sen biz siz onlar da de ki gibi daha cok var ama fakat her hep sey neden niye nerede kac gerek lazim")
_WEB_LINK = _pattern(r"""(?<!\w)https?://[^\s<>"`\[\]()]+""", re.IGNORECASE)


def _link_topic(query, terms=frozenset()):
    """Ignore link-only terms for ranking and coverage when the prose has its own topic."""
    if "://" in query:
        prose = _WEB_LINK.sub(" ", query)
        if prose != query:
            words = _strict_query_tokens(prose)
            if len(_strict_terms(words - STOPWORDS - _COVERAGE_FILLERS)) >= 2:
                return prose, terms - _tokens(prose) if terms else frozenset()
    return query, frozenset()
_CASE_ENDING = r"['’](?:[dt][ae](?:n|ki)?|y?[aeiu]|n?[iu]n|y?l[ae])\b(?![.-][a-z0-9])"
_ATTACHED_CASE = _pattern(r"(?<=[a-z0-9])" + _CASE_ENDING)
_LONG_NAME_CASE = _pattern(r"(?<=[a-z0-9]{3})" + _CASE_ENDING)  # not A'la, Ta'un


def drop_name_endings(folded):
    """A folded prompt without the case ending of "Mustafa'nın": "nin" would match any other name's."""
    return _LONG_NAME_CASE.sub(" ", folded)


def _explicit_query_tokens(query):
    """Discard words seen only as attached case endings, even if repeated in a link."""
    terms = _tokens(query)
    if "'" not in query and "’" not in query:
        return terms
    folded = _fold(_WEB_LINK.sub(" ", query))
    stripped = _ATTACHED_CASE.sub(" ", folded)
    if stripped == folded:
        return terms
    return terms - (_tokens(folded) - _tokens(stripped))
_PRONOUN_ROOTS = frozenset(("bun", "sun"))
# Keep nouns like durum apart from their apparent possessive roots (dur).
_WHOLE_WORDS = _tokens("durum kurum verim yazım yapım seçim bölüm sürüm doğum yorum konum tutum biçim "
                       "bilim geçim kesim satım giyim dikim dönüm çözüm basım takım tanım çekim döküm "
                       "dolum yayım ölçüm")


def _query_roots(terms, frequency, ignored=frozenset()):
    """Try a shorter root only if more notes use it. Never credit one root to two query terms."""
    alternatives = {}
    for term in sorted(terms):
        root = None if term in _WHOLE_WORDS else _short_root(term)
        if (root and root not in terms and root not in ignored and root not in _PRONOUN_ROOTS
                and root not in alternatives.values() and frequency(root) > frequency(term)):
            alternatives[term] = root
    return alternatives


def _query_compounds(query, terms, *, prefer_topic=False):
    """A joined name like eposta can substitute for one missing part of e-posta without adding a term."""
    text = _fold(query)
    compounds = list(_compound_spans(text))
    if not compounds:
        return terms, {}
    written = {_stem(word) for word in re.findall(r"[a-z0-9]+", text)}
    terms, alternatives = set(terms), {}
    for _, _, joined, parts in compounds:
        joined = _stem(joined)
        if joined in written or joined not in terms:
            continue  # also written whole, already handled, or ignored like a project word
        terms.discard(joined)
        usable = [part for part in map(_stem, parts) if part in terms and part not in alternatives]
        if usable:
            # Credit eposta to posta even when e survives.
            topical = _strict_terms(usable) if prefer_topic else set()
            part = next((term for term in usable if term in topical), usable[0])
            alternatives[part] = joined
    return terms, alternatives
_NAME_SEPARATORS = str.maketrans({c: " " for c in "-_\u2010\u2011\u2012\u2013\u2014\u2015\ufe63\uff0d"})


def _name_candidates(record):
    """Candidate names for title-salience matching (#354): title, stem, stripped stem, aliases."""
    candidates = []
    title = str(record.get("title", "")).strip()
    if title:
        candidates.append(title[:160])
    source = str(record.get("source", "")).strip()
    if source:
        stem = Path(source).stem.translate(_NAME_SEPARATORS).strip()
        if stem:
            candidates.append(stem[:160])
            stripped = re.sub(r"^[0-9]+[ \t\-_]+", "", stem).strip()
            if stripped and stripped != stem:
                candidates.append(stripped[:160])
    aliases = record.get("aliases", [])
    if isinstance(aliases, list):
        for a in aliases[:32]:
            if isinstance(a, str) and a.strip():
                candidates.append(a.strip()[:160])
    return candidates
_FORM_GUIDE = _pattern(r"<!--.*?-->|^##[^\n]*|^#[ \t\r]*$", re.DOTALL | re.MULTILINE)


def blank_person_form(record):
    """Whether nothing is written in the seeded person form, or a companion file is as it was installed."""
    from beyin_v3_companion import STARTERS
    starter = STARTERS.get(str(record.get("source")).rpartition("/")[2])
    if starter and str(record.get("text")).replace("\r\n", "\n") == starter:
        return True
    if record.get("source") != PERSON_TEMPLATE or record.get("title") or record.get("aliases"):
        return False
    text, facts = str(record.get("text") or ""), record.get("facts")
    return (len(text) < 4096 and not _FORM_GUIDE.sub("", text).strip()
            and not (any(facts.values()) if isinstance(facts, dict) else facts))


def _path_redirected(path):
    """Symlinks and Windows reparse points require a fresh realpath check."""
    try:
        info = os.lstat(path)
    except OSError:
        return True
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_reparse_tag", 0))


class ContextDeadlineExceeded(Exception):
    """The hook ran out of time before it could verify and rank a complete pool."""
_context_deadline = ContextVar("context_deadline", default=None)


def _check_deadline():
    deadline = _context_deadline.get()
    if deadline is not None and time.monotonic() >= deadline:
        raise ContextDeadlineExceeded


CONTEXT_MARKER = " [truncated]"
CONTEXT_SHARE_MODES = ("top", "balanced")
MIN_CONTEXT_TEXT = 150     # smallest excerpt of a source that is worth a slot
LIST_SNIPPET_CHARS = 150   # compact candidate snippet cap for `context --list` (#974)
SHORT_CONTEXT_TEXT = 500   # a short source is reserved whole when it fits, else like a long one
TOP_CONTEXT_TEXT = 1100    # the best source keeps at least this much: one passage window (#83)
TOP_CONTEXT_SHARE = 0.4    # ... or this share of the budget, whichever is larger
BALANCED_MIN_TEXT = 1000   # balanced sharing (#975) only while every clipped source keeps this much
_SNIPPET_TOKEN = _pattern(r"(?:[^\W_][\u0300-\u036f]*)+(?:[-\u2010](?:[^\W_][\u0300-\u036f]*)+)*", re.UNICODE)


class PackedContext(dict):
    """Unserialized attributes keep original sources and passage choices for repacking and deduplication."""
    sources = ()
    wider = {}
    matching = {}
    beside = {}
    evidence = {}
    query = None
    project = None
    share = "top"
    scores = None


def _best_span(hits, width, *, snippet=False):
    """Most distinct terms in a sliding window. List snippets break ties by hit count
    and allow a single long word to supply the center even when it needs clipping."""
    counts = Counter()
    left, best, span = 0, (0, 0), None
    for right, (_, end, terms) in enumerate(hits):
        counts.update(terms)
        while left < right and end - hits[left][0] > width:
            for term in hits[left][2]:
                counts[term] -= 1
                if not counts[term]:
                    del counts[term]
            left += 1
        start = hits[left][0]
        score = (len(counts), right - left + 1 if snippet else 0)
        if score > best and (snippet or end - start <= width):
            best, span = score, (start, end)
    return span


def _asked(query, record):
    """[what was asked of this note, (start, end) of the passages that the search found in it, the best one first]"""
    query = query[record["id"]] if isinstance(query, dict) else query
    return list(query) if isinstance(query, tuple) else [query]


def _locate_matching_passage(text, query, project=None, reach=0, near=None):
    """Best block, of the passage `near` if there is one, and the center to keep when even that block needs clipping."""
    if not query or not isinstance(query, str) or not text:
        return None
    try:
        pass
        ignored = STOPWORDS | _tokens(project or '')
        words = lambda value: _tokens(value).union(re.findall(r"\b\w+(?:[-./]\w+)+", _fold(value)))  # AB42.1 is one word more
        terms = words(query) - ignored
        terms = _strict_terms(terms) or terms
        if not terms:
            return None
        blocks = split_blocks(text)
        if near:
            blocks = [(head, max(start, near[0]), min(end, near[1])) for head, start, end in blocks if start < near[1] and near[0] < end]
        if not blocks:
            return None
        # One pass: the words of the blocks are the words to choose from, and a long note is not read twice.
        held = [words(head + ' ' + text[start:end] if head else text[start:end]) for head, start, end in blocks]
        vocabulary = set().union(*held)
        roots = _query_roots(terms, lambda token: int(token in vocabulary), ignored)

        best_score = 0
        best_span = None
        for (_, start, end), tokens in zip(blocks, held):
            score = sum(term in tokens or roots.get(term) in tokens for term in terms)
            if score > best_score:
                best_score = score
                best_span = (start, end)
        if best_score > 0:
            start, end = best_span
            wanted = terms | set(roots.values())
            found = [(start + word.start(), start + word.end(), matched)
                     for word in re.finditer(r'\S+', text[start:end])
                     if (matched := words(word.group()) & wanted)]
            span = _best_span(found, max(reach, MIN_CONTEXT_TEXT // 2))
            return start, end, sum(span or best_span) // 2
    except Exception:
        pass
    return None


def _clip_to(record, citation, room, query=None, project=None, near=()):
    """Fit a prefix or a window around the best match, and the second one beside it where there is room."""
    text = record["text"]
    clipped = dict(record, text=CONTEXT_MARKER, text_truncated=True)
    remaining = room - len(_json(clipped)) - len(_json(citation))
    span = _locate_matching_passage(text, query, project, remaining * 9 // 10, *near[:1])
    low, high = 0, min(len(text), remaining)
    best = ""  # Admission reserved at least the marker and the minimum excerpt.
    while low <= high:
        length = (low + high) // 2
        start = 0
        if span:
            left, right, hit = span
            if length >= right - left:
                center = (left + right) // 2
                start = max(0, min(center - length // 2, len(text) - length))
            else:
                start = max(left, min(hit - length // 2, right - length))
        window = text[start:start + length]
        # The two quotes and the truncation marker are already in clipped.
        if len(_json(window)) - 2 <= remaining:
            best, low = window, length + 1
        else:
            high = length - 1
    second = text[slice(*near[1])].strip() if near[1:] and _locate_matching_passage(text, query, project, near=near[1]) else ""
    if second not in best and (less := remaining - len(_json("\n\n[…]\n\n" + second)) + 2) >= TOP_CONTEXT_TEXT:
        best = _clip_to(record, citation, room - remaining + less, query, project, near[:1])["text"].removesuffix(CONTEXT_MARKER)
        best = "\n\n[…]\n\n".join((best, second) if near[0] < near[1] else (second, best))
    clipped["text"] = best + CONTEXT_MARKER
    return clipped


def _clipped_size(item, chars):
    """Cost of reserving a prefix, capped at the cost of delivering the whole record."""
    text = item.record["text"]
    if len(text) <= chars:
        return item.full
    clipped = dict(item.record, text=text[:chars] + CONTEXT_MARKER, text_truncated=True)
    return min(item.full, len(_json(clipped)) + len(_json(item.citation)))


def _fair_share(lengths, budget):
    """Pay off short notes first, then divide the rest equally."""
    ordered = sorted(lengths)
    for count, length in enumerate(ordered):
        share, remainder = divmod(budget, len(ordered) - count)
        if length > share:
            return share, remainder
        budget -= length
    return (ordered[-1] if ordered else 0), 0


def _dominant_top_score(s0, s1):
    """True when rank 1 clearly dominates rank 2, so balanced sharing falls back to top."""
    if (isinstance(s0, bool) or isinstance(s1, bool)
            or not isinstance(s0, (int, float)) or not isinstance(s1, (int, float))):
        return False
    if not (math.isfinite(s0) and math.isfinite(s1)):
        return False
    return (s1 > 0 and s0 >= 1.5 * s1) or (s0 > 0 and s1 <= 0)
_TAG_LINE = _pattern(r"#[^\s#]+(?:\s+#[^\s#]+)*")


def _naming_lines(text):
    """Stripped lines of a note body that can name it: not blank, not only tags."""
    for line in text.removeprefix('\ufeff').splitlines():  # a note without a header keeps the BOM of its file
        line = line.strip()
        if line and not _TAG_LINE.fullmatch(line):
            yield line


def _list_title(record):
    """Readable candidate title: explicit frontmatter title, first H1 heading, or filename stem."""
    title = record.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    text = record.get("text")
    if isinstance(text, str):
        pass
        heading = _heading(next(_naming_lines(text), ""))
        if heading and heading[0] == 1 and heading[1]:
            return heading[1][:160]
    source = record.get("source")
    if isinstance(source, str) and source:
        return Path(source).stem
    return ""


def _list_snippet(text, query=None, max_chars=LIST_SNIPPET_CHARS, project=None, near=()):
    """Return (snippet, truncated) centered on the densest matched query span, bounded to max_chars."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if len(text) <= max_chars:
        return text, False
    ignored = STOPWORDS | _tokens(project or "")
    match_terms = _tokens(query) - ignored if isinstance(query, str) and query else set()
    best_span = None
    inner = max(1, max_chars - 6)
    if match_terms:
        vocab = _tokens(text)
        roots = _query_roots(match_terms, lambda token: int(token in vocab), ignored)
        match_stems = match_terms | set(roots.values())
        hits = []
        for match in _SNIPPET_TOKEN.finditer(text, *near):
            folded = _fold(match.group())
            parts = re.findall(r"[a-z0-9]+", folded)
            before = len(hits)
            for stem in map(_stem, parts):
                if stem in match_stems:
                    hits.append((match.start(), match.end(), (stem,)))
            if len(hits) == before and len(parts) > 1:
                joined = "".join(parts)
                if len(joined) <= 64 and not joined.isdigit():
                    stem = _stem(joined)
                    if stem in match_stems:
                        hits.append((match.start(), match.end(), (stem,)))
        best_span = _best_span(hits, inner, snippet=True)
    if best_span is None:
        win_start = 0
        win_end = min(len(text), max(1, max_chars - 3))
        if win_end < len(text) and not text[win_end].isspace():
            space = max(text.rfind(" ", win_start, win_end), text.rfind("\n", win_start, win_end),
                        text.rfind("\t", win_start, win_end))
            if space > win_start + (win_end - win_start) // 2:
                win_end = space
    else:
        span_start, span_end = best_span
        center = (span_start + span_end) // 2
        win_start = max(0, min(center - inner // 2, len(text) - inner))
        win_end = min(len(text), win_start + inner)
        if win_start == 0:
            win_end = min(len(text), max(1, max_chars - 3))
        elif win_end == len(text):
            win_start = max(0, len(text) - max(1, max_chars - 3))
        if win_start > 0 and not text[win_start - 1].isspace() and not text[win_start].isspace():
            space = win_start
            while space < span_start and not text[space].isspace():
                space += 1
            if space < span_start:
                while space < span_start and text[space].isspace():
                    space += 1
                win_start = space
        if win_end < len(text) and not text[win_end - 1].isspace() and not text[win_end].isspace():
            space = max(text.rfind(" ", span_end, win_end), text.rfind("\n", span_end, win_end),
                        text.rfind("\t", span_end, win_end))
            if space >= span_end:
                win_end = space
    body = " ".join(text[win_start:win_end].split())
    if not body:
        body = " ".join(text.split())
        win_start = 0
        win_end = len(text) - 1
    prefix = "..." if text[:win_start].strip() else ""
    suffix = "..." if text[win_end:].strip() else ""
    room = max(0, max_chars - len(prefix) - len(suffix))
    if len(body) > room:
        body = body[:room].rstrip()
    return prefix + body + suffix, True


def pack_list_context(records, limit=20, budget_chars=8000, stale_count=0, query=None, project=None,
                      *, snippet_chars=LIST_SNIPPET_CHARS):
    """Pack up to limit short candidates (#974). The full-text budget does not limit list mode."""
    if type(limit) is not int or limit < 0 or type(budget_chars) is not int or budget_chars < 0:
        raise ValueError("invalid budget")
    if type(snippet_chars) is not int or snippet_chars <= 0:
        raise ValueError("invalid snippet budget")
    selected, sources = [], []
    used, clipped_any = 0, False
    for record in records[:limit]:
        raw_text = record.get("text", "")
        wording, *found = _asked(query, record)
        snippet, snippet_clipped = _list_snippet(raw_text, wording, snippet_chars, project, *found[:1])
        is_truncated = bool(snippet_clipped or record.get("text_truncated"))
        score_raw = record.get("score")
        score = round(float(score_raw), 3) if isinstance(score_raw, (int, float)) and type(score_raw) is not bool else 0.0
        item = {
            "id": record["id"],
            "source": record["source"],
            "title": _list_title(record),
            "score": score,
            "text": snippet,
            "text_truncated": is_truncated,
        }
        kind = record.get("kind")
        if kind and kind != "note":
            item["kind"] = kind
        for key in ("status", "project", "updated_at"):  # the agent is told that the newest source wins
            if record.get(key):
                item[key] = record[key]
        selected.append(item)
        sources.append(record)
        clipped_any = clipped_any or is_truncated
        used += len(_json(item))
    omitted = len(records) - len(selected)
    packed = PackedContext({
        "records": selected,
        "abstained": not selected,
        "truncated": bool(omitted) or clipped_any,
        "omitted_count": omitted,
        "used_chars": used,
        "budget_chars": budget_chars,
        "stale_count": stale_count,
        "list_mode": True,
    })
    packed.sources = tuple(sources)
    packed.query = query
    packed.project = project
    return packed


def pack_context(records, limit=5, budget_chars=8000, stale_count=0, query=None, project=None,
                 share="top", scores=None, list_mode=False):
    """Reserve each admitted note's minimum excerpt, including metadata and citation.
    Top protects a larger first excerpt and spends the rest in rank order. Balanced
    divides the surplus evenly unless one result dominates or the excerpts are too short.
    """
    if type(limit) is not int or limit < 0 or type(budget_chars) is not int or budget_chars < 0 or type(list_mode) is not bool:
        raise ValueError("invalid budget")
    if list_mode:
        return pack_list_context(records, limit=limit, budget_chars=budget_chars, stale_count=stale_count,
                                 query=query, project=project)
    if share not in CONTEXT_SHARE_MODES:
        raise ValueError("share must be 'top' or 'balanced'")
    if scores is not None and len(scores) != len(records):
        raise ValueError("scores must match records length")
    admitted = []
    spare, protected = budget_chars, 0
    for idx, record in enumerate(records):
        if len(admitted) >= limit:
            break
        citation = {"id": record["id"], "source": record["source"]}
        full = len(_json(record)) + len(_json(citation))
        item = SimpleNamespace(record=record, citation=citation, full=full)
        item.room = _clipped_size(item, MIN_CONTEXT_TEXT)
        if item.room > spare - protected:
            continue
        if share == "top":
            if len(record["text"]) <= SHORT_CONTEXT_TEXT and full <= spare - protected:
                item.room = full
            if not admitted:
                keep = max(_clipped_size(item, TOP_CONTEXT_TEXT), int(budget_chars * TOP_CONTEXT_SHARE))
                protected = max(0, min(full, keep, budget_chars) - item.room)
        item.score = scores[idx] if scores is not None else None
        admitted.append(item)
        spare -= item.room

    if share == "balanced":
        if scores is not None and len(admitted) >= 2:
            first, second = admitted[:2]
            same_query = _asked(query, first.record)[0] == _asked(query, second.record)[0]
            if same_query and _dominant_top_score(first.score, second.score):
                return pack_context(records, limit, budget_chars, stale_count, query, project)
        even, remainder = _fair_share((item.full - item.room for item in admitted), spare)
        for item in admitted:
            item.room += even
            if item.room < item.full and remainder:
                item.room += 1
                remainder -= 1
            item.room = min(item.room, item.full)
            # An even share is only worth it while every clipped source still keeps a real excerpt.
            # Below that, a narrow budget or a wide --limit cuts every source to a stub and the best
            # one loses the window top mode keeps for it, so balanced behaves as top instead.
            if item.room < item.full and item.room < _clipped_size(item, BALANCED_MIN_TEXT):
                return pack_context(records, limit, budget_chars, stale_count, query, project)
    else:
        for item in admitted:
            extra = min(spare, item.full - item.room)
            item.room += extra
            spare -= extra

    selected, citations, sources, selected_scores = [], [], [], []
    used, carry, clipped_any = 0, 0, False
    for item in admitted:
        room = item.room + carry
        record, citation, size = item.record, item.citation, item.full
        if size > room:
            wording, *found = _asked(query, record)
            record = _clip_to(record, citation, room, wording, project, found)
            size = len(_json(record)) + len(_json(citation))
        carry = room - size
        selected.append(record)
        sources.append(item.record)
        citations.append(citation)
        selected_scores.append(item.score)
        clipped_any = clipped_any or bool(record.get("text_truncated"))
        used += size
    omitted = len(records) - len(selected)
    packed = PackedContext({"records": selected, "citations": citations, "abstained": not selected,
                            "truncated": bool(omitted) or clipped_any, "omitted_count": omitted,
                            "used_chars": used, "budget_chars": budget_chars, "stale_count": stale_count})
    packed.sources = tuple(sources)
    packed.query = query
    packed.project = project
    packed.share = share
    packed.scores = tuple(selected_scores) if scores is not None else None
    return packed


def pack_widened(records, wider, limit=5, budget_chars=8000, stale_count=0, *,
                 query=None, project=None, share="top", scores=None, list_mode=False):
    """Spend leftover room on complete alternatives in rank order. Retain originals for later repacking."""
    packed = pack_context(records, limit, budget_chars, stale_count, query=query, project=project,
                          share=share, scores=scores, list_mode=list_mode)
    if list_mode:
        return packed
    widened, spare, chosen = False, budget_chars - packed["used_chars"], list(records)
    whole = {r["id"] for r, s in zip(packed["records"], packed.sources) if r["text"] == s["text"]}
    for position, record in enumerate(records):
        broader = wider.get(record["id"])
        if broader is None or record["id"] not in whole:
            continue
        alternatives = broader if isinstance(broader, (list, tuple)) else [broader]
        for alternative in alternatives:
            extra = len(_json(alternative)) - len(_json(record))
            if extra <= spare:
                chosen[position], spare, widened = alternative, spare - extra, True
                break
    if widened:
        packed = pack_context(chosen, limit, budget_chars, stale_count, query=query, project=project,
                              share=share, scores=scores)
    by_id = {r["id"]: r for r in records}
    packed.sources = tuple(by_id[s["id"]] for s in packed.sources)
    packed.wider = dict(wider)
    return packed


FLOOR = 0.20  # strict_floor where nobody set one; CERTAIN moves with it
BLOCK_TARGET = 900
BLOCK_OVERLAP = 200
DEFAULT_EXCLUDE = ("daily/", "receipts/")  # receipts/ stays out even with strict_keep
CONFIG_NAME = "retrieval.json"
MAX_EXCLUDES = 64
META_CHARS = 16384  # of the facts of a note that are searched
HEAD_TITLE_CHARS = 160  # characters kept of each heading title in a block's heading path
# Stay silent if every remaining stem is an acknowledgement: almost any note shares one of them.
ACK_WORDS = _tokens("evet hayır tamam peki olur devam bitti onayla onaylıyorum hepsi hepsini yap "
                    "teşekkürler sağol ok okay yes done go continue merhaba selam günaydın iyi geceler akşamlar kolay gelsin "
                    "sağ ol eyvallah görüşürüz tamamdır anlaştık aynen süper harika başlıyoruz başlayalım başlat çalıştır "
                    "kaydet kopyala yapıştır kapat yenile güncelle onaylandı gönder durdur bitir hallet iptal sıfırla hoşça kal hello hi thanks "
                    "olmadı oldu çalışmıyor hallettim beğendim beğenmedim vazgeçtim mükemmel abi abla hocam kanka")
# Fillers of a chat prompt (#722). Filter exact forms before stemming so yeni drops out and yenisi stays.
_STRICT_PARTICLE_SURFACES = frozenset((
    "da", "de", "ta", "te", "daha", "si", "ya", "dan", "den", "ki", "sey", "gibi", "yeni", "cok", "tamam",
    "hepsi", "hepsini", "yap", "et", "degil", "isler", "isleri",
))


def _particle_stripped_tokens(query):
    query = re.sub(r"\b[Bb]i\b", " ", query)  # a dictated "bir"; BI is a topic
    return _tokens(re.sub(r"[a-z0-9]+", lambda m: " " if m.group() in _STRICT_PARTICLE_SURFACES else m.group(),
                          drop_name_endings(_fold(query))))
# D-68 and D68 share a key. A single digit (utf-8, gpt-4) still needs ordinary word matching (#430).
_IDENTIFIER = re.compile(r"(?<![a-z0-9])[a-z]{1,10}-[0-9]{2,10}(?:-[0-9]{1,10})*(?![a-z0-9])")
# File numbers can use a dash or underscore in place of a slash, unlike dates and year ranges.
_FILE_NUMBER = re.compile(r"(?<![a-z0-9/])(?:((?:19|20)[0-9]{2})(?: ?/ ?([1-9][0-9]{1,9})"
                          r"|(?<!-....)[-_](?!(?:19|20)[0-9]{2}\b)([1-9][0-9]{2,9})(?!-))"
                          r"|[a-z]{1,10}\.(?!(?:19|20)[0-9]{2}/)[0-9]{1,10}/[0-9]{1,10})(?![a-z0-9/])")
_CODE = re.compile(r"[a-z]{1,12}[0-9]{2,20}")  # the same without the hyphen: D68, kedi26
_SYMBOL = re.compile(r"(?<![a-z0-9])[a-z](?:\+\+|#)(?![a-z0-9])")  # C++, C#
_MONTHS = "oca sub mar nis may haz tem agu eyl eki kas ara".split()
# 7 Ağustos is not 17 Ağustos. The month may carry an ending: 3 aralıkta, 3 Aralık'taki, 3 aralığın.
_DAY = re.compile(r"(?<![0-9.,:/])0?([1-9]|[12][0-9]|3[01]) (oca[kg]|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|arali[kg])"
                  r"(?=(?:['’]?(?:[dt][ae](?:n|ki)?|y?[ae]|[iu]n))?\b)")
# The same day in a note or a file name: 2026-12-03, 03.12.2026, plan-2026-12-03. Never without the year: 3.12 is a version.
_DATED = re.compile(r"(?<![0-9.])(?<![0-9]-)(?:(?:19|20)[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])(?![0-9])"
                    r"|(0?[1-9]|[12][0-9]|3[01])\.(0?[1-9]|1[0-2])\.(?:19|20)[0-9]{2}(?![0-9]|\.[0-9]))")
_GROUPED = re.compile(r"(?<![\w.,])[1-9]\d{0,2}(?:\.\d{3})+(?!\w|\.\d)")  # 18.500
# Lab 4 is not Lab 3, nor 4. hafta 3. hafta. But "4 hafta" is how long, 3.2 a version and 4/12 a date.
_NUMBERED = re.compile(r"(?<![a-z0-9])([a-z]{2,})[ _#-]{0,2}(?=0?([1-9][0-9]?)(?![a-z0-9]|[.,/:-][0-9]))|"
                       r"(?<![a-z0-9.,/:-])0?([1-9][0-9]?)\. ?([a-z]{2,})(?![a-z0-9])")


def _folded_identifiers(text):
    out = {f"{day}.{month[:3]}" for day, month in _DAY.findall(text)}.union(_SYMBOL.findall(text), _GROUPED.findall(text))
    out.update(f"{int(day or first)}.{_MONTHS[int(month or second) - 1]}" for month, day, first, second in _DATED.findall(text))
    out.update(f"{_stem(word or after)}:{number or first}" for word, number, first, after in _NUMBERED.findall(text))
    for match in _FILE_NUMBER.finditer(text):
        # Keep months (2026/12) and school years (2026/2027) as ordinary date words.
        number = match[2] or match[3]
        if not number or int(number) > 12 and int(number) != int(match[1]) + 1:
            out.add(f"{match[1]}/{number}" if number else match[0])
    # ADR-0007 and ADR0007 are one code.
    return out | {code.replace("-", "") for code in _IDENTIFIER.findall(text.replace("\u2010", "-"))}
_SECOND_LEVEL_TLDS = frozenset(("co", "com", "net", "org", "gov", "edu", "ac"))
_URL_USERINFO = _pattern(r"([a-z][a-z0-9+.-]{0,15}://)[^\s/@]+@", re.I)
_DOTTED_RUN = _pattern(r"[\w.-]+")


def _query_dotted_names(query):
    text = str(query or "")
    if "." not in text:
        return ()
    if "://" in text and "@" in text:
        text = _URL_USERINFO.sub(r"\1", text)
    out = []
    for match in _DOTTED_RUN.finditer(_path_key(text)):
        raw = match.group().strip(".")
        if "." not in raw or ".." in raw or len(raw) > 128 or not any(ch.isalpha() for ch in raw):
            continue
        if re.fullmatch(r"v[0-9]+(?:\.[0-9]+)+", raw):
            continue
        labels = raw.split(".")
        if labels[0] == "www" and len(labels) >= 3:
            labels, raw = labels[1:], ".".join(labels[1:])
        if all(any(ch.isalnum() for ch in lb) for lb in labels) and raw not in out:
            out.append(raw)
            if len(out) >= 8:
                break
    return tuple(out)


def _dotted_subparts(name):
    labels = name.split(".")
    # Drop the two-label suffix (and the corresponding prefix cut) for co.uk and its peers.
    cc_second = len(labels) > 1 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL_TLDS
    stop = len(labels) - (2 if cc_second else 1)
    slices = [labels[i:] for i in range(1, stop)] + [labels[:i] for i in range(stop, 1, -1)]
    return tuple(dict.fromkeys(".".join(s) for s in slices if any(ch.isalpha() for ch in "".join(s))))


def _compile_dotted_patterns(dotted_names):
    # (exact, partial). partial opens with the name, not with a lookbehind: only then does re jump to it.
    return [(re.compile(r"(?<![\w.-])(?:www\.)?" + re.escape(n) + r"(?![\w-]|\.[\w-])"),
             re.compile("(?:" + "|".join(rf"{p}(?<![\w-]{p})" for p in map(re.escape, (*_dotted_subparts(n), n))) + r")(?![\w-])"))
            for n in (dotted_names or ())[:8] if isinstance(n, str) and "." in n and len(n) <= 128]


def _dotted_match_score(record, start, end, patterns):
    """A partial match earns one point, a whole name one more."""
    text = _path_key("\n".join((record["source"], *_name_candidates(record), record["text"][start:end])))
    return sum(1 + bool(exact.search(text)) for exact, partial in patterns if partial.search(text))
# watch?v=... and item?id=... name the page: a pasted link must still find the note that holds it.
_URL_PAGE_ID = _pattern(r"[?&](?:v|id)=([\w-]+)", re.IGNORECASE)


def _clean_query_urls(query):
    """Strip query strings and fragments from recognized URLs, keeping page identifiers."""
    pattern = re.compile(r"(?<![\w.@/-])(?:(?P<scheme>[a-z][a-z0-9+.-]{0,15}://)(?:[^\s/@?#]+@)?(?P<host>[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::\d+)?|(?P<bare>(?:[a-z0-9-]+\.)+[a-z]{2,6}))(?![\w-]|\.[a-z0-9])", re.IGNORECASE)

    def host_labels(match):
        labels = (match["host"] or match["bare"]).lower().split(".")
        if (match["scheme"] or labels[0] == "www"
                or labels[-1] in {"com", "net", "org", "io", "dev", "app", "ai", "info", "xyz"}
                or len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL_TLDS):
            return labels

    def trim(match):
        token = match.group()
        if "?" not in token and "#" not in token:
            return token
        for host in pattern.finditer(token):
            if host_labels(host) and (host["scheme"] or token.startswith("/", host.end())):
                tail = re.search(r"[?#]", token[host.end():])
                if tail:
                    start = host.end() + tail.start()
                    page = "".join(" " + value for value in _URL_PAGE_ID.findall(token, start))
                    return token[:start] + page + token[len(token.rstrip(")]}>\"'.,;:!")):]
                break
        return token

    def clean(match):
        labels = host_labels(match)
        if not labels:
            return match.group()
        if len(labels) == 4 and all(label.isdigit() for label in labels):
            return " "
        if len(labels) > 1:
            tld = labels.pop()
            if len(tld) == 2 and labels[-1] in _SECOND_LEVEL_TLDS:
                labels.pop()
        return " ".join(label for label in labels if label != "www") + " "

    return pattern.sub(clean, re.sub(r"\S+", trim, query))


def written_names(query):
    return _tokens(" ".join(re.findall(r"\b\w{0,30}[a-zçğıöşü][A-ZÇĞİÖŞÜ]\w{0,30}", query)))


def _query_terms(query, ignored, loose=False):
    query = _clean_query_urls(query)
    if not loose and empty_question(query) and not written_names(query):
        return set(), {}
    if loose:
        terms = _explicit_query_tokens(strip_query_fillers(query)) - ignored
        terms, compounds = _query_compounds(query, terms or _explicit_query_tokens(query) - ignored, prefer_topic=True)
    else:
        topic = _particle_stripped_tokens(strip_query_fillers(query) if asks_about_topic(query) else query)
        terms, compounds = _query_compounds(query, _strict_terms(topic - ignored))
    for code in _folded_identifiers(_fold(query)):
        if ":" in code:  # lab:4 is another spelling of lab, see _question
            continue
        # Of 2026/481 the year alone points to unrelated files, 18.500 is not 18 and 500, and C++ is not the letter.
        terms.difference_update(code[0] if code[-1] in "+#" else re.split("[/.]", code) if code[-1].isdigit() else ())
        terms.add(code)
    return terms, compounds
_MARKS = _pattern("[çğıöşü]")
_UNMARKED = str.maketrans("ıâîû", "iaiu")
# A common root like konu counts in its possessive form or as a label.
_EVERYDAY_ROOTS = frozenset(("konu", "kendi", "ayni", "geri", "biri", "baska", "bura", "sura"))
_POSSESSIVE = r"s[iu](?:n[iuaed]\w*|yl[ae]\w*)?"
# Of these roots only konu names a topic, so konumuz and konuları count too; konum is a place.
_TOPIC_POSSESSIVE = rf"(?:{_POSSESSIVE}|[mn]uz\w*|lari\w*)"
_TOPIC_LABEL = r"|^(?:[^\w\n]|[\d_])*konu[ \t\r*_]*(?:[:|]|$)"


def second_stems(query, terms, ignored):
    """Pair each alternate stem with a spelling test. Respect Turkish marks when both sides use them."""
    marked = _MARKS.search(_path_key(str(query)))

    def spelled(root):
        folded_root = _fold(root)
        ending = ""
        if folded_root == "konu":
            ending = _TOPIC_POSSESSIVE + r"(?!\w)" + _TOPIC_LABEL
        elif folded_root in _EVERYDAY_ROOTS:
            ending = _POSSESSIVE + r"(?!\w)"

        def pattern(text):
            words = "[-\u2010]?".join(map(re.escape, re.split("[-\u2010]", text)))
            if text[-1:].isdigit():  # 18.500 and 18.500,00, not 118.500 or 18.500.000
                return re.compile(r"(?<![\w.,])" + words + r"(?!\d|\.\d|,\d{3})")
            return re.compile(r"(?<!\w)" + words + ending, re.M)

        exact, folded = pattern(root.translate(_UNMARKED)), pattern(folded_root)

        def test(text):
            text = _path_key(text)
            if marked and _MARKS.search(text):
                return exact.search(text.translate(_UNMARKED)) is not None
            return folded.search(_fold(text)) is not None
        return test

    return {stem: (second, spelled(root)) for stem, (second, root) in _question_roots(query).items()
            if stem in terms and second not in terms and second not in ignored}
# A long pasted text names every common word of the vault: above these only its rarest words are asked.
LONG_CHARS = 1500
LONG_TERMS = 120
# Strip closing hashes separately: one pattern for both took 10 s on 40,000 spaces inside a hook turn.
_HEADING = _pattern(r" {0,3}(#{1,6})(?=[ \t]|$)")
# A backtick fence has no backtick after its run: a ```code``` line is an inline span (#228).
_FENCE = _pattern(r"([ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*)(`{3,}(?=[^`\n]*$)|~{3,})")
_QUOTE = _pattern(r"(?:[ \t]*>)+ ?")
_SENTENCE = _pattern(r"[.!?…][\"')\]]*\s+")


def _heading(bare, shown=None):
    match = _HEADING.match(bare if shown is None else shown)
    if not match:
        return None
    title = bare[match.end():].strip(" \t")
    body = title.rstrip("#")
    if body != title and body[-1:] in (" ", "\t"):  # a closing sequence needs a space before it
        title = body.rstrip(" \t")
    return len(match.group(1)), title.strip()


def _path_readings(value):
    nfc = unicodedata.normalize("NFC", value)
    return _path_key(nfc), _path_key(nfc.replace("I", "ı"))


def _matches_keep(path_key, prefixes):
    folded = (form.rstrip("/") for value in prefixes for form in _path_readings(value))
    return any(prefix and (path_key == prefix or path_key.startswith(prefix + "/")) for prefix in folded)


def settings(state_dir):
    """Use defaults for missing or invalid settings. A keep rule cannot admit receipts."""
    result = {"floor": FLOOR, "exclude": DEFAULT_EXCLUDE}
    path = Path(state_dir) / CONFIG_NAME
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            return result
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return result
    if not isinstance(value, dict):
        return result
    floor = value.get("strict_floor")
    if type(floor) in (int, float) and 0.0 <= floor <= 2.0:
        result["floor"] = float(floor)
    for key in ("strict_exclude", "strict_keep"):
        paths = value.get(key)
        if not isinstance(paths, list) or not 0 < len(paths) <= MAX_EXCLUDES:
            continue
        if all(isinstance(p, str) and p.strip() and len(p) <= 256 for p in paths):
            result[key] = tuple(unicodedata.normalize("NFC", p.replace("\\", "/")) for p in paths)
    result["exclude"] += result.pop("strict_exclude", ())  # behind the two defaults, for a caller that asks which are the user's
    return result


def _windows(text, start, end, target, overlap):
    """Cut an oversized span on sentence, then whitespace, boundaries; windows overlap."""
    out = []
    cursor = start
    while cursor < end and end - cursor > target + overlap:
        limit = cursor + target + overlap
        window = text[cursor:limit]
        cut = max((cursor + m.end() for m in _SENTENCE.finditer(window, target // 2)), default=None)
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
            nxt = cut - len(back) + space + 1 if 0 <= space < len(back) - 1 else cut - len(back)
        cursor = max(nxt, cursor + 1)
    if cursor < end or not out:
        out.append((cursor, end))
    return out


BACKTICK_RUN_PATTERN = re.compile(r"`+")


def _inline_code_candidates(line):
    """Yield each valid backtick opener and its next same-length closer, including overlaps."""
    later, spans = {}, []
    for start, stop in reversed([match.span() for match in BACKTICK_RUN_PATTERN.finditer(line)]):
        before = start
        while before and line[before - 1] == "\\":
            before -= 1
        # A backslash may escape the first opening tick. Inside a span all ticks close literally.
        opener = start + (start - before) % 2
        if stop - opener in later:
            spans.append((opener, later[stop - opener]))
        later[stop - start] = stop
    yield from reversed(spans)


def visible_lines(lines):
    """Yield None for fenced code and mask comments with NULs to preserve offsets.
    A comment must open its line to cross a blank line. After a loose %% (50%%),
    only paired marks on one line can start another percent comment.
    """
    marks = None  # lines with a fence run
    none = {}  # (closing mark, over blank lines) -> no such mark closes a comment before this line

    def step(fence, index):
        """Track the fence run, quote depth, maximum closing indent and list column."""
        nonlocal marks
        line = lines[index]
        if not fence and "```" not in line and "~~~" not in line:
            return None, False
        quote = _QUOTE.match(line) if ">" in line else None
        level = quote[0].count(">") if quote else 0
        if fence:
            run, depth, widest, column = fence
            inner = line.split(">", depth)[-1].removeprefix(" ") if depth else line
            bare = inner.strip(" \t")
            indent = len(inner[:len(inner) - len(inner.lstrip(" \t"))].expandtabs(4))
            if level >= depth:
                if indent <= widest and bare.startswith(run) and not bare.strip(run[0]):
                    return None, True
                if not bare or indent >= column:
                    return fence, True
                # Left of its item: a body nobody indented when the next run closes it and the runs below pair up
                # after that, else the item is over.
                if marks is None:
                    marks = [i for i, text in enumerate(lines)
                             if ("```" in text or "~~~" in text) and _FENCE.match(text.lstrip(" \t>"))]
                at = bisect.bisect_left(marks, index)
                closer = lines[marks[at]].strip(" \t>") if at < len(marks) else ""
                if (len(marks) - at) % 2 and closer.startswith(run) and not closer.strip(run[0]):
                    return (run, depth, widest, 0), True
        opened = _FENCE.match(line, quote.end() if quote else 0)
        if not opened:
            return None, False
        indent = len(opened[1].expandtabs(4))
        nested = indent > 3 or opened[1].strip(" \t")
        return (opened[2], level, indent + 3 if nested else 3, indent if nested else 0), True

    def closing(mark, index, whole):
        """Skip marks inside fences and self-contained comments on later lines."""
        if index < none.get((mark, whole), 0):
            return None
        fence, at = None, index + 1
        while at < len(lines) and (whole or lines[at].strip()):
            fence, code = step(fence, at)
            line = lines[at]
            if mark in line and (not code or line.strip() == mark) and (
                    line.count(mark) % 2 if mark == "%%" else "<!--" not in line[:line.index(mark)]):
                return at
            at += 1
        none[mark, whole] = at
        return None

    fence = comment = None  # comment: (its last line, its closing mark)
    loose = False
    for index, line in enumerate(lines):
        start = 0
        if comment:
            if index < comment[0]:
                yield "\0" * len(line)
                continue
            start = line.index(comment[1]) + len(comment[1])
            comment = None
            line = "\0" * start + line[start:]
        else:
            fence, code = step(fence, index)
            if code:
                yield None
                continue
        if "%%" not in line and "<!--" not in line:
            yield line
            continue
        spans = iter(())
        if "`" in line:
            spans = _inline_code_candidates(line)
        span, parts, kept = next(spans, None), [], 0
        unclosed = set()
        for match in re.finditer("%%|<!--", line):
            at, mark = match.start(), match[0]
            if at < start or mark in unclosed:
                continue
            while span and span[0] < at:
                if span[0] >= start:
                    start = span[1]
                span = next(spans, None)
            if at < start:
                continue
            closer = "%%" if mark == "%%" else "-->"
            stop = line.find(closer, match.end())
            if stop < 0:
                opens = not line[:at].strip(" \t>\0")
                end = closing(closer, index, opens) if mark != "%%" or opens and not loose else None
                loose = loose or mark == "%%" and not opens
                if end is None:
                    unclosed.add(mark)
                    continue
                comment, stop = (end, closer), len(line)
            else:
                stop += len(closer)
            parts += [line[kept:at], "\0" * (stop - at)]
            start = kept = stop
        yield "".join(parts) + line[kept:]


def split_blocks(text, target=BLOCK_TARGET, overlap=BLOCK_OVERLAP):
    """Verbatim spans with the two nearest headings. Keep offsets into the original BOM and CRLF text."""
    heads, spans = [], []
    start = last = None

    def close():
        nonlocal start
        if start is None:
            return
        head = " > ".join(title for _, title in heads[-2:])
        for low, high in _windows(text, start, last, target, overlap):
            piece = text[low:high]
            stripped = piece.strip()
            if stripped:
                low += len(piece) - len(piece.lstrip())
                spans.append((head, low, low + len(stripped)))
        start = None

    offset = int(text.startswith("\ufeff"))
    lines = text[offset:].splitlines(keepends=True)
    bares = [line.rstrip("\r\n") for line in lines]
    for line, bare, shown in zip(lines, bares, visible_lines(bares)):
        heading = _heading(bare, shown) if shown is not None else None
        if heading or shown is not None and not bare.strip():
            close()
            if heading:
                level, title = heading
                while heads and heads[-1][0] >= level:
                    heads.pop()
                heads.append((level, title[:HEAD_TITLE_CHARS].rstrip()))
        else:
            if start is None:
                start = offset
            last = offset + len(bare)
        offset += len(line)
    close()
    return spans


def pool(store, eligible, statuses=None, exclude=DEFAULT_EXCLUDE, superseded=None, strict_keep=()):
    if superseded is None:
        superseded = store._superseded_ids()
    # Işık/ is ışık/ to a Turkish reader and işık/ to casefold(): a folder is left out in either reading.
    prefixes = tuple(form for prefix in exclude for form in _path_readings(prefix))
    allowed_statuses = _allowed_statuses(statuses)
    result = []
    for record in eligible:
        source = unicodedata.normalize("NFC", str(record.get("source", "")))
        readings = _path_readings(source)
        key = next((key for key in readings if key.startswith(prefixes)), readings[0])
        excluded = (source.startswith(store.STRICT_EXCLUDE) or key.startswith(prefixes)
                    or blank_person_form(record))
        if (record["id"] in superseded or not _status_allowed(record, allowed_statuses) or
                key.startswith("receipts/") or
                (excluded and not any(_matches_keep(reading, strict_keep) for reading in readings))):
            continue
        result.append(record)
    return result
_REQUEST_WORDS = frozenset("""
    notu notum notunu notumu notuna notuma notunda notumda notundan notumdan dosyasına dosyasında dosyasından
    tamam peki ya olur evet lütfen teşekkürler şimdi sonra yine tekrar bir biraz daha
    de da şu bu için ile ne mi mı mu mü misin mısın musun müsün neler var aynı şekilde
    aç açar açabilir oku okur okuyabilir bul bulur bulabilir getir getirir getirebilir
    bak bakar kontrol et göster gösterir anlat anlatır açıkla açıklar
    anlatabilir açıklayabilir kısaca özetle özetler bilgi ver verir detay detayı
    hakkında konusunda ilgili dosyası dosyasını güncelle düzelt yazıyor yazıyordu
    geç geçelim devam edelim tarafında ilerle dener dene neydi nedir durumdayız
""".split())
_CASE_SUFFIX = frozenset('i ı u ü yi yı yu yü ni nı nu nü a e ya ye na ne da de ta te nda nde dan den tan ten ndan nden '
                         'ın in un ün nın nin nun nün la le yla yle '
                         'deki daki teki taki ndeki ndaki'.split())
# "İzmir'deki notu aç" asks for İzmir, "Ali'nin Yeri notunu aç" for the whole name.
_NOTE_NAME = re.compile(r"(?:(?:bana|şu|lütfen|peki)\s+)*(\S.*?)(?:['’](?:" + "|".join(_CASE_SUFFIX) + r"))?(?:\.md)?\s+(?:notum?(?:n?[ua]|n?dan?)?|dosyas[ıi](?:n(?:[ıia]|dan?))?)((?:\s+\w+)*)", re.I)


def note_name(query):
    found = _NOTE_NAME.fullmatch(unicodedata.normalize('NFC', query[:200]).strip().rstrip('.?!…'))
    # GETİR and KISACA, GETIR and BIR: every i counts as the same letter.
    asked, known = (set(words.replace('İ', 'i').replace('ı', 'i').lower().split())
                    for words in (found[2] if found else '', ' '.join(_REQUEST_WORDS)))
    return found[1] if found and asked <= known else None


def _requested_name(query):
    if len(query) > 160:
        return None
    words = unicodedata.normalize('NFC', query).strip().rstrip('.?!…').split()
    if not 2 <= len(words) <= 10:
        return None
    name = None
    for word in words:
        word = word.removesuffix(',')
        lower = word.replace('İ', 'i').lower()
        if lower in _REQUEST_WORDS and (word.islower() or word.istitle()):
            continue
        base, mark, suffix = word.replace('’', "'").partition("'")
        if name is not None or not 2 <= len(base) <= 64 or (mark and suffix not in _CASE_SUFFIX):
            return None
        # A sentence-initial capital alone is insufficient.
        if base.isalnum() and any(c.isalpha() for c in base):
            if not (any(c.isupper() or c.isdigit() for c in base[1:]) or
                    (mark and base.istitle())):
                return None
        elif not re.fullmatch(r'\.[\w-]+|[\w.-]+\.(?:md|txt|py|js|ts|json|toml|yaml|yml|ini)', base):
            return None
        name = base
    return name


_GAP_MARKER = '[…]'


def render_spans(record, spans, *, gap_starts=None):
    """Render (heading, start, end) spans; map copied source text to output offsets."""
    pieces, mapped, last_head, last_end, length = [], [], None, None, 0

    def append(text):
        nonlocal length
        if not text:
            return length
        if pieces:
            length += 2
        offset = length
        pieces.append(text)
        length += len(text)
        return offset

    for head, start, end in sorted(spans, key=lambda span: span[1]):
        if last_end is not None and start <= last_end:
            if end > last_end:
                mapped.append([last_end, end, length])
                pieces[-1] += record['text'][last_end:end]
                length += end - last_end
            last_end = max(end, last_end)
            continue
        if last_end is not None and record['text'][last_end:start].strip():
            append(_GAP_MARKER)
            if gap_starts is not None:
                gap_starts.append(start)
        if head and head != last_head:
            append(head)
        offset = append(record['text'][start:end])
        mapped.append([start, end, offset])
        last_head, last_end = head, end
    return '\n\n'.join(pieces), mapped


def reference(record, spans, channel):
    gap_starts = []
    text, mapped = render_spans(record, spans, gap_starts=gap_starts)
    return dict(id=record['id'], source_sha256=record['source_sha256'],
                revision=record['revision'], channel=channel,
                variants=[dict(text=text, spans=mapped, gap_starts=gap_starts)])


# What people say to each other and to an assistant in any conversation, whatever it is about.
EVERYDAY = frozenset(map(_stem, """
    hatirla hatirlat hatirlatir konusunu konusuna sectik sectim secmistik secmistim zamandi
    eder edilir ediyor yapilir yapilacak yapiliyor yapmaliyim
    abi abla acaba acil adam adet ait aklima aksam alan aldim aldik aliyor alir almak alsana ama anda anladim anlat anlatti
    ara arada arasinda arkadas artik asil aslinda asagi atalim ay ayni ayri az bak bakalim baksana baska basla basladi bazi
    belki belli ben bence benden beni beri bey bile bilgi bilmiyorum biraz birisi birkac birlikte bitti biz bizde bize bizi
    bos boyle bugun buldum bulur buna bunda bundan bunlar bunu bunun bura buyuk butun canim cevap cabuk calis calisiyor cikar
    cikti cok cunku daha dakika dedi dedik dedim degil demek demisti den der devam disari diger diye diyor dogru dolayi durum
    dun dusun eger eksik eski et etmek etti evet fakat falan fark fazla filan fikir galiba gece gecen gel geldi geliyor gelir
    gene genel gerek gerekiyor gercekten geri gibi gidecegim git gitti gonderecegim gonder gor gore gorunuyor gun guzel hadi
    hafta hala halde halletmek hani hanim hatirla hatirlat hatirliyorum hayir hazir hem hemen henuz hep hepsi her herhalde
    herkes hic hoca iki ikinci ilgili ilk ise iste istiyor iyi kac kaca kacta kadar kalan kaldi kalsin kanka karar kendi kez
    kisa kisaca kimden kime kisi konu konus konustuk konusmustuk koy kotu kucuk lazim lutfen mesaj mesela neden nerede neyse
    nihayet niye normal not oldugu olmaz olsun olur oluyor ona onlar onu onun ora orada orta obur once onceki oyle ozet ogren
    para peki resmen saat sabah sadece sakin sana sanirim sen senin sence sey seyi simdi suna surada siz size sonra sonuc
    sor sordu soruyor soru soyledi soylemisti sure sart tam tamam tane tarih tek tekrar tum tut tutar ugras unuttum uzun uc
    uzerinde ustune vakit var vardi ver verdi veriyor ya yahu yan yani yap yapacagim yaptik yapiyor yapar yarin yaz yazacagim
    yazar yazdi yazi yaziyor yeni yer yerine yerde yoksa yukari yuzden zaman zaten zor yazsana soylesene bakar misin olmus
    olacak olmasi yapmak yapmasi istemiyorum bilmem birden ariyor arayacagim bekle buradaki suradaki yardim liste basina
    notunu ac goster oku bul getir proje asama belge open read show tell please note document sonuna sira ornek kontrol metin cumle acikla cevir duzelt ekle sil degistir dosya
    actually after again all also always another any anything as ask back be because been before being best better between but
    by call can change check come could day doing don done down each english even ever every explain first fix give go going
    good got had help here him his i if into just keep know last less let like little long look made make many maybe me mean
    more most much need new next note now off old one only other out over own put quick really right run said same see send set
    she should since so some something still such take text than thanks their them then there these they thing things think
    those time today tomorrow too two under up update us use very want way we week well went while will without work would
    write yes yesterday yet you your
""".split()))
CODE = frozenset(map(_stem, """
    api app array async backend bash bug build button branch cache class cli code commit component config console container css
    database debug deploy docker endpoint error export file form framework frontend function github hook html http import index
    input install interface issue java javascript js json kod kodu kodlama key kubernetes lib library link linux log loop main
    merge method modal module node npm null object output package page parse patch php pr python push query react refactor regex
    release repo repository request response route script server sql state string sunucu table tablo terminal test token type
    typescript uygulama url user value variable veri veritabani version web yaml fonksiyon hata satir sutun sayfa buton klasor
    ekran degisken dizi sorgu derle calistir yukle ayar
""".split()))
_LIGHT = EVERYDAY | CODE
# A note about Türkan need not call her Hanım, nor hold what is asked about her: her number, or where she lives.
_TITLE = re.compile(r"(?:hanim|bey|hanimefendi|beyefendi|efendi|abi|abla|hoca|dayi|amca|teyze|yenge|eniste|usta|mudur)"
                    r"(?:n?[iu]n|[yn]?[aeiu]|[dt][ae]n?|y?l[ae])?")
_TITLE_ALSO = {"doktor": "dr", "avukat": "av", "profesor": "prof"}
# zammı is zam and reddi ret, in a vault that writes only the other one.
_DOUBLED = {"zamm": "zam", "zam": "zamm", "redd": "ret", "ret": "redd"}
# hakkım is hak, hattı hat and hissi his. Not hatta, hisse and hakkında; and Hakkı is a man too, so only for a command.
_DOUBLED_ENDING = re.compile(r"\b(hakk(?=i(?!n?m?(?:iz)?da(?!n)))|hatt(?=i)|hiss(?=i)|sirr(?=i))")
_ASKS = frozenset(map(_stem, "kim kimdi kimin kime kac kaca kacta kacti kadar kadardi zaman zamandi nerede nere nereye lira tl kisi".split()))
_ASKED_OF = re.compile(r"\b(?:numarasi|telefonu|adresi|maili|ibani|\w+[iu]yor)\b")
# A name of nothing but these says no more than a folder does; every project has its Kurallar.md (#811).
_STOCK = frozenset(map(_stem, "durum proje projeler not notlar karar kararlar arsiv sablon genel ozet guncel kural kurallar".split()))
_STOCK_HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+kural(?:lar)?(?:[ \t]+#+)?[ \t]*\r?$", re.I | re.M)
# The person means something that was said, done or decided before.
_REMEMBERED = re.compile(r"\b(?!(?:artik|plastik|klasik|otomatik|grafik|pratik|elastik|mantik|sandik|yastik|bitik|acik)\b)"
                         r"(?:\w{2,}[dt][iu]k|\w{2,}m[iu]s(?:t[iu][kmn]?|[iu][mz])|\w+[iu]yordu\w*|\w+[ae]cakt[iu]\w*|ney[dt]i|kimdi|"
                         r"hangisiydi|neresiydi|nere[dy]e?ydi|zamandi|hatirlat|kacti|kactaydi|kadardi|did (?:we|i)|our)\b")
INDEX = "search.sqlite3"
# Another way to read words is another index: the version holds what this release makes of a few. Not the Unicode
# version: with two Pythons on one computer each would build the index of the other again.
_PROBE = "Kütüphanesindeki notlarımızı güncellediler, kutudakini; running tests İstanbul ŞEHİR 2026 kurulmalı D-68 2026_481 2026-12-03 3 ocakta lab 4 plan-2026-11-04 izni kağıdı kilide cüzdanını"
PASSAGE = 900  # characters
TEXT_CHARS = 3_600_000  # leading text of a note that is searched
BITS = 13  # a passage is note << BITS | its number
QUERY_WORDS = 32  # the rarest words of a prompt
# Pasted text (LONG_CHARS, LONG_TERMS) holds every common word of the vault: only its rarest words ask, and several
# of them have to stand together.
LONG_WORDS, LONG_TOGETHER, LONG_COMMON = 12, 4, 0.25
LEVELS = {"public": 0, "internal": 1, "private": 2}
NOBODY = 9  # the level of a note that no search may bring
CERTAIN = 1.7  # below this an automatic turn stays silent
UNASKED = 0.3  # more is needed when nothing says that the person asks about something of theirs
CODED = 1.0  # and more again when such a prompt speaks of code, in two words or more
LENGTHY = 0.2  # and for every time that a prompt is 2.7 times as long as one of 8 words: it meets more by chance
WHOLE = 0.66  # "X hakkında ne var" asks for notes: one that holds this share of X is certain
NAMED = 0.8  # and so is one that holds every word of a prompt that says nothing but names ("zirkon"), from this score on
BY_NAME = 1.5  # a note whose name holds all that was asked for goes before others by this much; it makes none certain
EVERYDAY_WEIGHT = 0.3
NUMBERED_WEIGHT = 1.1  # of "lab 4", which stands beside lab as one more spelling of it: Lab 4 goes before every other lab
CALLED_WEIGHT = 2  # of the full name of a note, for a question that says "my" with it: kiram, and the note is Kira
SPELLED_WEIGHT = 0.6  # of a word one letter away from the one that was written, or that the user's dictionary has for it
WEAKER = 0.7  # an automatic turn leaves out notes below this share of the best one
MOST = 3  # notes with one automatic turn
DAY = 300  # and of a day in daily/ about this much
ROOMY = 3 * PASSAGE  # a note up to this long is delivered whole where there is room, of a longer one the parts around
FEW, PENDING = 5, 0.02  # so many notes and this share of the vault may wait for the index before an automatic turn is silent
INCOMPLETE = "Arama dizini henüz tamam değil: notların hepsi aranmadı. Birkaç dakika sonra yeniden ara."
STEP = 0.3  # seconds of one write: a prompt that wants to index its own change waits no longer
_SCHEMA = (
    "CREATE TABLE state(made_for TEXT NOT NULL, sequence INTEGER NOT NULL, event TEXT NOT NULL)",
    "CREATE TABLE notes(note INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, digest BLOB NOT NULL, level INTEGER NOT NULL, "
    "replaces INTEGER NOT NULL, retired INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL, words TEXT NOT NULL)",
    "CREATE TABLE postings(word TEXT, passage INTEGER, value INTEGER, PRIMARY KEY(word, passage)) WITHOUT ROWID",
)


def passages(record):
    """[(start, end)] of about PASSAGE characters, cut after a line, else after a word."""
    text = "" if blank_person_form(record) else record["text"]
    if record.get("chat_trace"):  # a month of other conversations: one summary never brings the next one along
        return [match.span() for match in re.finditer(r"(?s)\S.*?(?=\n[ \t]*\n|\Z)", text[:TEXT_CHARS])][:1 << BITS] or [(0, 0)]
    spans, start, size = [], 0, min(len(text), TEXT_CHARS)
    while size - start > PASSAGE:
        half, full = start + PASSAGE // 2, start + PASSAGE
        end = max(text.rfind("\n", half, full), text.rfind(" ", half, full) if "\n" not in text[half:full] else -1) + 1 or full
        spans.append((start, end))
        start = end
    return spans + [(start, size)]


def _counts(text):
    folded = _fold(text)
    counts = _folded_counts(folded)
    for word in _folded_identifiers(folded):  # D-68 is one word more, D68
        counts.setdefault(word, 1)
    return counts


@contextmanager
def _open(store, mode):
    """The index with the notes beside it. mode: "rwc", "ro" or "memory" for one that is gone with the connection."""
    path, timeout = store.state_dir / INDEX, min(store.busy_timeout, 1.0)
    if _context_deadline.get() is not None:
        timeout = min(timeout, max(0, _context_deadline.get() - time.monotonic()))
    if mode != "memory" and path.is_symlink():
        raise OSError("the search index is a link")
    if mode == "rwc":
        # Without O_BINARY, Windows drops a last byte of 0x1A when it opens a file for reading and writing.
        os.close(os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600))
    db = sqlite3.connect(":memory:" if mode == "memory" else sqlite_uri(path, mode), uri=True, timeout=timeout, isolation_level=None)
    try:
        db.execute("ATTACH ? AS vault", (sqlite_uri(store.database.resolve()),))
        yield db
    finally:
        db.close()


def _made_for(db):
    return VERSION + " " + (db.execute("SELECT value FROM vault.metadata WHERE key='index_id'").fetchone() or ("",))[0]


def _newest(db):
    """(sequence, event) of the last change of a note. A copy of memory.sqlite3 from yesterday has another one there."""
    return db.execute("SELECT sequence, record_id || ' ' || revision FROM vault.events ORDER BY sequence DESC LIMIT 1").fetchone() or (0, "")


def _sound(db):
    """Whether this index is ours and was made from these notes."""
    try:
        made_for, sequence, event = db.execute("SELECT made_for, sequence, event FROM state").fetchone()
        there = db.execute("SELECT record_id || ' ' || revision FROM vault.events WHERE sequence=?", (sequence,)).fetchone()
        return made_for == _made_for(db) and sequence <= _newest(db)[0] and (there is None or there[0] == event)
    except (sqlite3.OperationalError, TypeError) as error:
        if "no such" in str(error) or isinstance(error, TypeError):
            return False
        raise


def _waiting(db):
    """The notes whose passages are missing or may be old, the latest ones first."""
    changed = [id for id, in db.execute("SELECT record_id FROM vault.events WHERE sequence > (SELECT sequence FROM state) "
                                        "GROUP BY record_id ORDER BY MAX(sequence) DESC")]
    lost = db.execute("SELECT id FROM vault.records WHERE id NOT IN (SELECT id FROM notes) UNION ALL "
                      "SELECT id FROM notes WHERE id NOT IN (SELECT id FROM vault.records)")
    return list(dict.fromkeys([*changed, *(id for id, in lost)]))


def _step(db, seconds, rebuild=False):
    """One write of at most about `seconds`. Returns how many notes still wait."""
    until = time.monotonic() + seconds
    db.execute("PRAGMA secure_delete=ON")  # the words of a deleted note do not live on in free pages
    db.execute("BEGIN IMMEDIATE")
    if rebuild or not _sound(db):
        for table in ("state", "notes", "postings"):
            db.execute("DROP TABLE IF EXISTS " + table)
        for statement in _SCHEMA:
            db.execute(statement)
        db.execute("INSERT INTO state VALUES (?, ?, ?)", (_made_for(db), *_newest(db)))
    waiting, rows, done, edges = _waiting(db), [], 0, 0
    for done, id in enumerate(waiting, 1):
        payload = (db.execute("SELECT payload FROM vault.records WHERE id=?", (id,)).fetchone() or (None,))[0]
        digest = hashlib.sha256(payload.encode("utf-8", "surrogatepass")).digest() if payload is not None else None
        old = db.execute("SELECT note, digest, replaces, words FROM notes WHERE id=?", (id,)).fetchone()
        if old and old[1] == digest:
            continue
        if old:
            count, *words = old[3].split(" ")
            last = max(0, int(count) - 1)
            db.executemany("DELETE FROM postings WHERE word=? AND passage BETWEEN ? AND ?",
                           [(word, old[0] << BITS, (old[0] << BITS) + last) for word in words])
            db.execute("DELETE FROM notes WHERE id=?", (id,))
        if payload is not None:
            try:
                _add(db, id, stored_record(payload), digest, rows)
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):  # an odd row costs only itself
                db.execute("INSERT INTO notes(id, digest, level, replaces, updated, words) VALUES (?,?,?,0,'','1')", (id, digest, NOBODY))
        edges += 1
        if time.monotonic() >= until:
            break
    db.executemany("INSERT INTO postings VALUES (?,?,?)", sorted(rows))
    if edges:
        # Superseded notes leave the search; one hidden replacement needs the whole graph.
        db.execute("UPDATE notes SET retired=0 WHERE retired")
        if db.execute("SELECT 1 FROM notes WHERE replaces LIMIT 1").fetchone():
            records = [json.loads(payload) for payload, in db.execute("SELECT payload FROM vault.records")]
            db.executemany("UPDATE notes SET retired=1 WHERE id=?", [(id,) for id in resolve_supersedes(records)[0]])
    if done == len(waiting):
        db.execute("UPDATE state SET sequence=?, event=?", _newest(db))
    db.execute("COMMIT")
    return len(waiting) - done


def _whole(name):
    """The full name of a note as one word of the index: İş and Su stand in too many texts to be found by their words."""
    return "=" + "_".join(_fold(name).split())


def _numbers(name):
    """2025/733 of a file or folder called 2025-733-kiraci-tahliye or dava-2025-733."""
    return _folded_identifiers(re.sub("(?<=[a-z])-|-(?=[a-z])", " ", _fold(name)))


def _add(db, id, record, digest, rows):
    hidden = _untrusted(record) or _rejected_inference(record) or sensitive_source(record.get("source"))
    level = NOBODY if hidden else LEVELS.get(effective_visibility(record), NOBODY)
    spans, counts, beside, name, fields, whole = passages(record), [], set(), set(), {}, set()
    if level != NOBODY:
        source = PurePosixPath(str(record.get("source", "")))
        # 2026-12-01-GÖREV-42 is named in the raw stem only
        name = set(_counts(" ".join(_name_candidates(record)))) | _folded_identifiers(_fold(source.stem)) | _numbers(source.stem)
        # Of the folder the part a person named: without the numbered shelves of the vault.
        shelf = " ".join([part for part in source.parts[:-1] if not re.search(r"\d00-", part)][-2:])
        place = (set(_counts(shelf + " " + str(record.get("project") or ""))) | _numbers(shelf)) - STOPWORDS - name
        if name <= _STOCK:
            place, name = place | name - {_stem("kural")}, set()
        beside, blank = name | place, blank_person_form(record)
        whole = {_whole(candidate) for candidate in _name_candidates(record)}
        counts = [_counts(_STOCK_HEADING.sub("", record["text"][start:end])) for start, end in spans]
        for word, often in _counts(json.dumps(record["facts"], ensure_ascii=False)[:META_CHARS]).items() if record.get("facts") and not blank else ():
            counts[0][word] = counts[0].get(word, 0) + often
        if _is_task(record):
            fields = _counts(" ".join(record[key] for key in TASK_SEARCH_FIELDS if isinstance(record.get(key), str)))
            fields = fields.keys() - beside.union(*counts)
    note = db.execute("INSERT INTO notes(id, digest, level, replaces, updated, words) VALUES (?,?,?,?,?,?)", (
        id, digest, level, bool(record.get("supersedes")), str(record.get("updated_at") or ""),
        " ".join([str(len(spans)), *sorted(beside.union(fields, whole, *counts))]))).lastrowid
    rows += [(word, note << BITS, 600) for word in {*fields, *whole}]  # what a task is about says its text
    for number, found in enumerate(counts):
        length = 1.2 * (0.25 + 0.75 * sum(often for word, often in found.items() if ":" not in word) / 100)
        for word in beside.union(found):
            often = found.get(word, 0) + 3 * (word in name) + (word in beside and word not in name)
            rows.append((word, note << BITS | number, round(2200 * often / (often + length))))


def _refused(error):
    """Another process writes, or this one may not: neither says anything about the index itself."""
    return isinstance(error, OSError) or getattr(error, "sqlite_errorcode", 0) & 255 in (
        sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_READONLY, sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_FULL,
        sqlite3.SQLITE_IOERR, sqlite3.SQLITE_PERM)


def forget_index(state, names=(INDEX,)):
    """Delete a search index with all that SQLite keeps beside it. Returns the files that stay with their contents."""
    left = []
    for path in (state / (name + end) for name in names for end in ("", "-journal", "-wal", "-shm")):
        try:
            path.unlink(missing_ok=True)
        except OSError:  # Windows, while another process reads it: an empty one is as harmless
            try:
                os.truncate(path, 0)
            except OSError:
                left.append(path)
    return left
# What releases before 3.40.0 kept: words of notes that nobody would ever clean again.
OLD_FILES = ()  # the meaning search reads the older index of passages still (beyin_v3_anlam)


def fill(store, seconds=600.0, rebuild=False):
    """Bring the index up to date in short writes, so that nobody waits long. Returns how many notes still wait, None when
    it could not write. A damaged index is thrown away and begun again; the notes themselves are safe without it."""
    until, left, again = time.monotonic() + seconds, None, True
    while True:
        try:
            with _open(store, "rwc") as db:
                left = _step(db, min(STEP, max(0.0, until - time.monotonic())), rebuild)
                rebuild = False
        except (sqlite3.DatabaseError, TypeError, ValueError, OSError) as error:
            if _refused(error) or not again:
                return left
            again = False
            forget_index(store.state_dir)
            continue
        if left == 0 or time.monotonic() >= until:
            if left == 0 and any((store.state_dir / name).exists() for name in OLD_FILES):
                forget_index(store.state_dir, OLD_FILES)
            return left
        time.sleep(0.02)  # for whoever else wants to write


def missing(store):
    """Whether notes wait for the index, or there is none."""
    try:
        with _open(store, "ro") as db:
            return not _sound(db) or bool(_waiting(db))
    except (sqlite3.DatabaseError, OSError, UnicodeDecodeError):
        return True


def _spelled(db, word, level):
    """The words of visible notes one letter away from a word the vault does not hold. A short word with another
    letter, or without its last one, is another word: kural is not kurul, nor altın altı."""
    letters, near = "abcdefghijklmnopqrstuvwxyz", set()
    for i in range(len(word) + 1):
        left, right = word[:i], word[i:]
        near |= {left + right[1:], left + right[1:2] + right[:1] + right[2:]}
        near |= {left + letter + rest for letter in letters for rest in (right, right[1:])[:1 + (len(word) > 5)]}
    near = sorted(near - {word, "", word[:-1] if len(word) < 6 else ""})
    return [found for at in range(0, len(near), 900) for found, in db.execute(  # an older SQLite takes 999 values
        f"SELECT DISTINCT word FROM postings AS p WHERE word IN ({','.join('?' * len(near[at:at + 900]))}) AND EXISTS("
        "SELECT 1 FROM notes WHERE note = p.passage >> ? AND level <= ? AND NOT retired)", [*near[at:at + 900], BITS, level])]


def rank(db, words, level, long=False, light=frozenset(), meant={}, aside=frozenset()):
    """([[score, note id, digest, passage number, the note's second passage or None, share]], {word: spellings one letter
    away}, {spelling: its weight}), best first.

    words: {word: [spellings, those of a vault without the first ones]}. meant: {word: the user's own words for it}.
    A score is counted in words that only one note holds: 1.0 is one such word, met once. share: how much of what was
    asked, without the words of `light` and `aside`, the passage holds; 9 for a code like D-68, 10 for a file number.
    """
    # Three notes say nothing about which words are rare, so a small vault counts as one of a hundred.
    # Only the notes this reader may see count: private ones must not change what the others bring.
    notes = db.execute("SELECT COUNT(*) FROM notes WHERE level <= ? AND NOT retired", (level,)).fetchone()[0]
    total, common = max(100, notes), max(3, LONG_COMMON * notes) if long else notes
    asked, fixes, seen = [], {}, set()

    def ask(word, spellings, share=1.0):
        # boyum boyun: one "boy" answers one word. The numbers of a long pasted list ask for nothing.
        spellings = [spelled for spelled in spellings if spelled not in seen and not (long and ":" in spelled)]
        seen.update(spellings)
        rows = [(spelled, db.execute(
            "SELECT COUNT(DISTINCT note) FROM postings CROSS JOIN notes ON note = passage >> ? WHERE word=? AND level <= ? "
            "AND NOT retired", (BITS, spelled, level)).fetchone()[0]) for spelled in spellings]
        for spelled, found in rows:
            if 0 < found <= common:
                weight = share * math.log(1 + (total - found + 0.5) / (found + 0.5)) / math.log(2 * total + 2)
                asked.append((weight * (NUMBERED_WEIGHT if ":" in spelled else EVERYDAY_WEIGHT if word in light else 1), spelled, word,
                              10 if "/" in word else 9 if _CODE.fullmatch(word) else word in subject))
        return any(found for _, found in rows)
    subject = words.keys() - light - aside
    for word in sorted(words, key=lambda word: (-len(word), word)):
        ask(word, [name for name in words[word][-1] if name.startswith("=")])  # beside the others, never instead of them
        if (not any(ask(word, sorted(spellings)) for spellings in words[word])
                and len(fixes) < 12 and 5 <= len(word) <= 24 and word.isalpha()):
            fixes[word] = [near for near in _spelled(db, word, level) if near not in words]
            ask(word, fixes[word], SPELLED_WEIGHT)
        ask(word, sorted(meant.get(word, ())), SPELLED_WEIGHT)
        # One line "kiramı yatırdım" in a diary does not hide the note called Kira; another note that says kiram still does.
        if _without_my(word) in words[word][-1] and not db.execute(
                "SELECT 1 FROM postings CROSS JOIN notes ON note = passage >> ? JOIN vault.records USING (id) WHERE word=? AND level <= ? "
                """AND NOT retired AND payload NOT LIKE '%"source":"daily/%' LIMIT 1""", (BITS, word, level)).fetchone():
            ask(word, [_without_my(word, name=True)], CALLED_WEIGHT)
    asked = sorted(asked, key=lambda row: (-row[0], row[1]))[:LONG_WORDS if long else QUERY_WORDS]
    if not asked:
        return [], fixes, {}
    best, weights, numbered = {}, {row[1]: row[0] for row in asked}, {}
    for score, id, digest, number, held, labels, plain, hit in db.execute(
            f"WITH asked(weight, word, meant, subject) AS (VALUES {','.join(['(?,?,?,?)'] * len(asked))}), "
            "held AS (SELECT passage, subject, MAX(weight * value) AS score, MAX(instr(word, ':') > 0) AS label, "
            "MAX(weight * value * (instr(word, ':') = 0)) AS plain FROM asked CROSS JOIN postings "
            "USING (word) GROUP BY passage, meant), "
            "added AS (SELECT passage, ROUND(SUM(score) / 1000, 6) AS score, SUM(subject) AS held, SUM(label) AS labels, "
            "SUM(plain) / 1000 AS plain, MAX(subject) AS hit FROM held "
            "GROUP BY passage HAVING COUNT(*) >= ? OR hit >= 9) "
            "SELECT score, id, digest, passage & ?, held, labels, plain, hit FROM added JOIN notes ON note = passage >> ? "
            "WHERE level <= ? AND NOT retired ORDER BY score DESC, updated DESC, id, passage",
            [value for row in asked for value in row] + [LONG_TOGETHER if long else 1, (1 << BITS) - 1, BITS, level]):
        if id not in best:
            held -= 0.01 * (hit < 9 and labels and plain < NAMED)  # the 2 of "2. adımı yap" makes no note NAMED that adım does not
            best[id] = [score, id, digest, number, None, hit if hit >= 9 else held / len(subject) if subject else 0]
            numbered[id] = labels
        elif hit >= 9 and hit > best[id][5]:
            # A lower scoring passage may be the only one that holds the requested file number.
            best[id][3:] = number, best[id][3], hit
        elif best[id][5] < 9 and labels > numbered[id]:  # Bölüm 8 of a book, unless a code already settled it
            best[id][3:5], numbered[id] = (number, best[id][3]), labels
        elif best[id][4] is None:
            best[id][4] = number
    return list(best.values()), fixes, weights
_ROOTS_IN_M = ("kalem", "ekim", "ilim", "izin", "hacim")  # a pen is not my castle, nor leave your trace


def _without_my(stem, name=False):
    """kiram, kiran and kiramın are kira to a note, evimiz is ev; _stem peels what follows a longer consonant root."""
    stem = re.sub("(?<=..[mn])[iu]z$", "", stem)
    if len(stem) < 4 or stem in _ROOTS_IN_N or stem in _ROOTS_IN_M or not re.search("[aeiou][mn]$", stem):
        return None
    root = stem[:-2] if len(stem) == 4 and stem[2] in "iu" else stem[:-1]
    return _whole(root) if name else _stem(root)


def _question(query, project, automatic):
    """({word: [spellings, those of a vault without the first ones]}, the words that name the project, those only a pasted
    link holds, {word: (second stem, test)}). No words: nothing was asked."""
    own = _tokens(project or "")
    terms, joined = _query_terms(query, STOPWORDS, loose=not automatic)
    if automatic and terms - own <= ACK_WORDS or terms <= own:
        return {}, own, set(), {}
    second = second_stems(query, terms, STOPWORDS)
    second = {term: found for term, found in second.items() if term.isalpha()}
    mine = not automatic or len(terms) <= 4  # in a longer message kere for Kerem would only add up
    doubled = () if automatic else _DOUBLED_ENDING.findall(_fold(query))
    # durum is a word of its own, and dur only what is left of it in a vault that never says durum.
    words = {term: [{term, second.get(term, (term,))[0], _TITLE_ALSO.get(term, term)},
                    {_short_root(term), mine and _without_my(term), _DOUBLED.get(term), term in doubled and term[:-1]}
                    - own - {None, False}] for term in terms}
    # Selman'ın is not "your Selma" in a vault that knows a Selman. But many people write Annem'in and Kedim'in.
    for term in {_stem(name) for name in re.findall(r"\b[a-z]{2,29}n(?=['’][a-z])", _fold(query))} & words.keys():
        words[term].append(set())
    grouped = _grouped_numbers(query)
    for term in terms:  # a note writes 18.500, a question 18500
        if re.fullmatch(r"[\d.]+", term):
            words[term][0].add(term.replace(".", "") if "." in term else grouped.get(term, (0, term))[1])
    for part, name in joined.items():  # claude-mem is also claudemem, and no more than its two words
        words.setdefault(part, [{part}])[0].add(name)
    for label in _folded_identifiers(_fold(query)):
        for word in {label.partition(":")[0], label.replace(":", "")} & words.keys():  # lab 4, or lab4 as one word
            words[word][0].add(label)
    # The command "kira" also finds Kiram, "anne telefonu" Annem. But "bu sene ne yaptım" is not about Senem, nor yapı about Yapım.
    alone = "" if automatic else _ASKED_OF.sub("", _fold(query)).strip()
    if re.fullmatch("[a-z]{3,}[aeo]", alone) and _stem(alone) in words and alone + "m" not in _ROOTS_IN_M:
        words[_stem(alone)][-1].add(_whole(alone + "m"))
    # The project was chosen by its name: all its notes hold that, so it says nothing about any of them.
    return {word: words[word] for word in words if word not in own}, own & terms, set(_link_topic(query, terms)[1]), second


def _needed(query, words):
    """The score below which an automatic turn stays silent."""
    line = CERTAIN + LENGTHY * math.log(len(words) / 8)
    if not _REMEMBERED.search(_fold(query)):
        line += UNASKED + CODED * (len(CODE.intersection(words)) >= 2)
    return line


def _dictionary_payloads(db):
    """The indexed, not retired records that may be the term dictionary."""
    return [payload for payload, in db.execute(
        "SELECT payload FROM vault.records JOIN notes USING (id) WHERE NOT retired AND instr(payload, ?)",
        (TERM_DICTIONARY_SOURCE,))]


def _users_words(store, db, words, audience, project):
    """{word: the user's own words for it}, of knowledge/Sozluk.md, unless it is another project's, and the dictation aliases."""
    records = [record for record in map(json.loads, _dictionary_payloads(db))
               if record["source"] == TERM_DICTIONARY_SOURCE
               and (project is None or (record.get("project") or project) == project)]
    meant = {}
    if records:
        _dictionary_expansion(_term_dictionary(store._eligible(audience, records=records)[0]), set(words), meant)
    for heard, name in _dictation_aliases(store.vault_root).items():
        meant.setdefault(_stem(heard), set()).add(_stem(name))
    return meant
_PLAIN = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _named(query, records, project, own, current):
    """Those of `records` that the prompt asks for by name: "KVKK notunu göster" and "MQTT'yi aç" the only note of
    that name, "Lale Bahçe kararlar" the notes of that project whose names hold the rest. Only `current` ones count."""
    if own and len(query) <= 160:
        rest = _question(query, project, True)[0].keys()
        found = {r["id"] for r in records if rest and rest <= _counts(" ".join(_name_candidates(r))).keys() and current(r)}
        return found if len(found) <= 5 else set()  # a word many names hold asks for none of them
    name = _requested_name(query)
    if not name:
        return set()
    whole = re.compile(r"""(?<![^\s(“"'‘\[`])""" + re.escape(name.translate(_PLAIN)) + "(?=(?:['’](?:"  # MQTT is not MQTT-2
                       + "|".join(sorted(_CASE_SUFFIX)) + r""")?)?[.,:;!?…]{0,4}(?:$|[\s)\]”"`]))""")
    found = {r["id"] for r in records
             if whole.search(unicodedata.normalize("NFC", str(r.get("title") or "")).translate(_PLAIN)) and current(r)}
    return found if len(found) == 1 else set()


def _asked_of(query, words, light):
    """(the words that a note about the name in this question need not hold, whether the name is a person with a title)."""
    said = re.findall(r"\w+", _fold(query))
    aside = _tokens(" ".join(_ASKED_OF.findall(_fold(query)))) & words.keys()
    aside |= {word for word in words if _ASKS & (words[word][0] | {word})}
    asks = aside or not {"kim", "ne"}.isdisjoint(said)
    # Behind a name only: "abi bana kod yaz" speaks to somebody, and so does "olmadı abi", which asks nothing.
    titles = {word for name, title in zip(said, said[1:]) if _TITLE.fullmatch(title) and not _TITLE.fullmatch(name)
              and (asks or title not in ("abi", "abla", "hoca", "usta"))
              and _tokens(name) & words.keys() - light for word in _tokens(title) & words.keys()}
    aside |= titles
    return (aside, bool(titles)) if words.keys() - light - aside else (frozenset(), False)


def _only_name(query, subject):
    """The one name a prompt asks about, as it was typed. None: it asks for more, or the name is no plain word."""
    name = _requested_name(query)
    if name is None and len(subject) == 1:
        name = next((part for part in re.split(r"['’]\w*|[^\w.+#/-]+", query) if subject <= _tokens(part)), None)
    return name if name and name.isalnum() else None
_ADDRESS = re.compile(r"(?<!\S)\S*?(?:://|@|\\)\S*")
# A sign parts two words unless it can belong to a name: a dot, a hyphen, a slash, an underscore, the plus of NET+. A dot and
# a hyphen part them too where a capital and a small letter follow: Dr.Selin, İzmir-Bodrum, but not NET-next or api.NET.
_PARTS = re.compile(r"[+#](?=[^\W\d])|[^\w.\-/+#\u0300-\u036f\u2010\u2011\uff0e]+|(?<=\w)[.\-](?=[A-ZÇĞİÖŞÜ][a-zçğıöşü])|(?<=\d)\.(?=[^\W\d])")


def _stands(name, wanted, record):
    """Whether a note names it: NET is not folder\\NET, NET-next, NET.txt or a part of an address. 18.500 is 18500, not 500."""
    text = unicodedata.normalize("NFC", "\n".join((*_name_candidates(record), record["text"][:200_000])))
    plain = []
    for part in _PARTS.split(_ADDRESS.sub(" ", text)):
        part = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", part.strip(".-_").replace("-", ""))
        plain += [piece for piece in part.split("/", part.count("/") == 1) if piece.isalnum()]
    if _LIGHT & wanted and written_names(name):  # VaR, and not every "var"
        return any(piece.startswith(name) for piece in plain)
    return not wanted.isdisjoint(_counts(" ".join(plain)))


def _look(db, row, record, asked, dotted, doubts):
    """What only the note itself can tell: that mavi.example.com is one name and not three words, that kulübesini is not
    kulüp, and (returned) whether its name holds all that was asked for."""
    if dotted or doubts:
        start, end = passages(record)[row[3]]
    if dotted:
        row[0] += _dotted_match_score(record, start, end, dotted)
    text = "\n".join((*_name_candidates(record), record["text"][start:end])) if doubts else ""
    for word, stem, test, weight in doubts:
        if not test(text) and word not in _tokens(text):
            for value, in db.execute("SELECT value FROM postings WHERE word=? AND passage = (SELECT note FROM notes WHERE id=?) << ? | ?",
                                     (stem, row[1], BITS, row[3])):
                row[0], row[5] = row[0] - weight * value / 1000, 0
    names = _counts(" ".join(_name_candidates(record))) if asked else ()
    return bool(asked) and not any(forms.isdisjoint(names) for forms in asked)


def _later(store, record, other):
    """Whether a note was last written on a later day than the other: by the dates in them or in front of their names, or by
    their files when one has none. A vault that was copied or cloned has one day for all its files, and then none is later."""
    days = [re.match(r"\d{4}-\d\d-\d\d", str(r.get("updated_at") or PurePosixPath(r["source"]).name)) for r in (record, other)]
    try:
        days = [day[0] for day in days] if all(days) else [
            time.localtime(os.stat(store.vault_root / r["source"]).st_mtime)[:3] for r in (record, other)]
    except (OSError, ValueError, OverflowError):
        return False
    return days[0] > days[1]


def _never_in_a_turn(source, left_out):
    """Cortex: what no turn gets is not read from the disk either. An imported chat history (daily/import-*.md) can be
    megabytes a file, and daily/v3 is the engine's own; of daily/ only what a person wrote may stand behind a note."""
    return source.startswith((*left_out, "receipts/", "daily/import-", "daily/v3/"))


def _find(store, db, wordings, project, audience, statuses, automatic, limit, gone, today=None, diary=False, plenty=None):
    """([[score, record, passage number, second one, its wording]], [{word: spellings} of each wording], notes changed
    since the sync, how many were not read), best first: fresh, visible and of the statuses asked for; `limit` of them, or
    None for all. Of all, those that only stand behind `plenty` open notes are not read, unless a project or a status is
    asked for: the index does not know these."""
    query, about, spelled, best, names, doubts = wordings[0], automatic and asks_about_topic(wordings[0]), [], {}, [], []
    asks = set()  # the words of all wordings
    for wording in wordings:
        words, own, linked, second = _question(wording, project, automatic)
        asks |= words.keys()
        meant = {} if automatic else _users_words(store, db, words, audience, project)
        # The site of a link that only goes along with a question is not what it asks for.
        beside = " ".join(word for word in wording.split() if "://" not in word)
        names += _query_dotted_names(beside if _tokens(beside) - STOPWORDS else wording)
        length = sum(len(word) + 1 for word in wording.split() if len(word) <= 64)  # a pasted key or hash is one word
        # Beside the name of a project an everyday word is the topic: "Lale Bahçe kontrol listesi".
        common = frozenset() if own else EVERYDAY if about else _LIGHT
        light = linked | {word for word in words if common & (words[word][0] | {word})} - written_names(wording)
        aside, person = _asked_of(wording, words, light) if automatic else (frozenset(), False)
        rows, fixes, weights = rank(db, words, LEVELS[audience], length > LONG_CHARS or len(words) > LONG_TERMS, light, meant, aside)
        # A longer wording has more chances to score. Divide by the square root of its indexed
        # term count, keeping both scores and stem corrections in the first wording's units.
        if wording == query:
            first_terms = len(weights)
        elif best and rows:
            scale = math.sqrt(first_terms / len(weights))
            for row in rows:
                row[0] *= scale
            weights = {word: weight * scale for word, weight in weights.items()}
        spelled.append({**meant, **{word: near for word, near in fixes.items() if near}})
        doubts += [(word, stem, test, weights[stem]) for word, (stem, test) in second.items() if stem in weights]
        for row in rows:  # a note is as good as the better wording says, and better when both bring it
            better, worse = sorted((best.get(row[1], [0]), [*row, wording]), key=lambda row: -row[0])
            # Keep the combined score, but cut around the wording that actually found the code.
            evidence = worse if len(worse) > 1 and worse[5] >= 9 and worse[5] > better[5] else better
            best[row[1]] = [better[0] + 0.3 * worse[0], *evidence[1:5], max(better[5:6] + worse[5:6]), evidence[6]]
    found = sorted(best.values(), key=lambda row: -row[0]) if len(wordings) > 1 else list(best.values())
    if not asks and not automatic and project and own & _tokens(query):
        # Nothing but the name of the project: its notes, the latest ones first.
        found = [[0, id, digest, 0, None, 0, query] for id, digest in db.execute(
            "SELECT id, digest FROM notes WHERE level <= ? AND NOT retired ORDER BY updated DESC, id", (LEVELS[audience],))]
    numbered = any("/" in word and word[0].isdigit() for word in asks)
    if numbered:  # another file can match all the rest of 2026/481, and D-68 beside it: the note of another case never comes
        cases = {}
        for id, word in db.execute("SELECT DISTINCT id, word FROM postings JOIN notes ON note = passage >> ? WHERE "
                                   "word > '19' AND word < '21' AND word LIKE '____/%'", (BITS,)):
            cases[id] = cases.get(id) or word in asks
        found = [row for row in found if cases.get(row[1])] or [row for row in found if row[1] not in cases]
    coded = [row for row in found if row[5] >= 9]  # a code is certain, and then nothing else is
    if coded and numbered or automatic and (coded or numbered):
        found = coded
    allowed, config = _allowed_statuses(statuses), settings(store.state_dir)
    dotted, chosen, stale, days, checked = _compile_dotted_patterns(tuple(names)), [], 0, {}, {}
    readings = lambda path: (_path_key(path), _path_key(path.replace("I", "ı")))  # as in pool
    left_out = tuple(key for path in config["exclude"][2:] for key in readings(path))  # by the user, behind the two defaults

    def eligible(records):
        nonlocal stale
        fresh, old = store._eligible(audience, project, records=records)
        stale += old
        kept = {r["id"] for r in fresh}
        checked.update((r["id"], r["id"] in kept) for r in records)
        return fresh

    def current(record):
        """Whether the file of a note is still the one that was indexed. On a cold disk or behind a virus scanner this is
        the slowest step: a prompt asks it of a note that is about to be chosen, not of every match."""
        if record["id"] not in checked:
            eligible([record])
        return checked[record["id"]]

    def read(rows):
        """{id: record} of those of these rows that may be delivered, once `current` agrees."""
        records = []
        for _, id, digest, *_ in rows:
            payload = (db.execute("SELECT payload FROM vault.records WHERE id=?", (id,)).fetchone() or (None,))[0]
            if payload and id not in gone and hashlib.sha256(payload.encode("utf-8", "surrogatepass")).digest() == digest:
                record = stored_record(payload)
                if not automatic or not any(_never_in_a_turn(key, left_out) for key in readings(record["source"])):
                    records.append(record)
        fresh = records if automatic else eligible(records)
        if automatic:
            seen, fresh = fresh, pool(store, fresh, statuses, config["exclude"], superseded=(), strict_keep=config.get("strict_keep", ()))
            kept = {r["id"] for r in fresh}
            days.update((r["id"], r) for r in seen if diary and r["id"] not in kept and _path_key(r["source"]).startswith("daily/")
                        and not any(key.startswith(left_out) for key in readings(r["source"])) and _status_allowed(r, allowed))
        return {r["id"]: r for r in fresh if _status_allowed(r, allowed)}
    exact = {}  # of two wordings, none may bring a name past the file number that the other asks for
    for wording in wordings if config["floor"] < 1 and not (numbered and len(wordings) > 1) else ():
        name = note_name(wording)
        if not name and not automatic and (len(wordings) > 1 or not words and not found) and _tokens(wording) <= STOPWORDS:
            name = wording.strip()
        if not name:
            continue
        rows = rank(db, {_whole(name): [{_whole(name)}]}, LEVELS[audience])[0]
        rows = rows if project else rows[:64]  # the index does not know which of them are of the project
        fresh = read(rows)
        rows = [[*row, wording] for row in rows
                if row[1] in fresh and _fold(name) in map(_fold, _name_candidates(fresh[row[1]])) and current(fresh[row[1]])]
        # Up to three notes called Kira all answer "Kira notuna bak". Kurallar, which every project has, is a question.
        if automatic and (len(rows) == 1 or len(rows) in (2, 3) and _tokens(name) - STOPWORDS - _STOCK - _LIGHT):
            called = [[row[0], fresh[row[1]], row[3], row[4], query] for row in rows]
            return called[:limit], spelled, stale, 0 if limit is None else max(0, len(called) - limit)
        exact.update((row[1], row) for row in rows if not automatic and row[1] not in exact)
        stale = 0
        checked.clear()
    for row in exact.values():
        row[0] += 2 * BY_NAME + max((other[0] for other in found), default=0)
    found = [*exact.values(), *(row for row in found if row[1] not in exact)]
    ratio = config["floor"] / FLOOR  # strict_floor of the user's settings moves the lines in the same proportion
    line = certain = _needed(query, words) * ratio if automatic and words else 0
    enough = WHOLE if about else 1 if person or words.keys().isdisjoint(light - aside) else 9
    # Below both thresholds only a dotted name can gain enough on reading. A project or a request
    # by name can still use the fallback and its later diary entry.
    weak = (automatic and all(row[0] < line and row[5] < enough for row in found)
            and not (own or _requested_name(query)))
    # "dolar ne kadar" is about the world, unless a note is called so; and Kerem is kere (kiram is kira) only by name.
    called = not about and not person and not aside.isdisjoint(light) or automatic and any(
        words[word][0].isdisjoint(weights) and _without_my(word) in weights for word in words)
    asked = [set().union(*words[word]) for word in words.keys() - light - aside] if words and len(wordings) == 1 else []
    asked = asked if len(asked) <= 3 else []
    alone = _only_name(query, words.keys() - light - aside) if automatic and words else None
    wanted = set().union(*(forms for word in _tokens(alone or "") & words.keys()
                           for forms in (*words[word], fixes.get(word, ()))))
    said = automatic and len(words) > 3 and re.compile(  # - (20:00) Ben: "the question", and nothing else on that line; no heading
        r"(?m)^(?! *#)(?:[^\w\n]|[\d_])*(?:\w+:[^\w\n]*)?" + re.escape(_fold(query).strip(" .!?")) + r"(?:[^\w\n]|[\d_])*$")
    size, at, named, held, later, top = 24 if dotted or doubts or asked else 8, 0, set(), 0, [], 0
    while at < len(found) and (limit is None or len(chosen) < limit or limit and statuses is None and all(
            _is_closed_task(row[1]) for row in chosen)):  # an open note goes before them, wherever it stands
        _check_deadline()
        if (plenty and at >= 2 * size and project is None and statuses is None and found[at][0] < found[at - 1][0]
                and sum(not _is_closed_task(row[1]) for row in chosen) >= plenty):
            break
        if weak and not chosen and (not dotted or at >= 2 * size):
            break
        part, at = found[at:at + size], at + size
        fresh = read(part)
        if (dotted or doubts or asked) and at <= 2 * size:  # farther down nothing is delivered, only counted
            named |= {row[1] for row in part if (record := fresh.get(row[1]) or days.get(row[1]))
                      and _look(db, row, record, asked, dotted, doubts)}
            part.sort(key=lambda row: -row[0] - BY_NAME * (row[1] in named))
        for score, id, _, number, second, share, wording in part:
            if limit and len(chosen) >= limit and not any(_is_closed_task(row[1]) for row in chosen) and (
                    score + BY_NAME * (id in named) < min(row[0] + BY_NAME * (row[1]["id"] in named) for row in chosen)):
                break  # all places are taken by better ones, and only a closed task would make room
            if id not in fresh:
                continue
            # The best note a reader may get decides, not the best one there is.
            weaker = automatic and share < 9 and score < WEAKER * top
            if weaker:
                # It may hold the newer decision. That the person asks for notes is settled by now. One with the name
                # in it stands before stronger ones, so those still get their turn.
                if (not later and score >= CERTAIN * ratio and share >= held / 2
                        and _later(store, fresh[id], chosen[0][1]) and (not alone or _stands(alone, wanted, fresh[id]))
                        and current(fresh[id])):
                    later = [[score, fresh[id], number, second, wording]]
                if id in named or not current(fresh[id]):
                    continue
                at = len(found)
                break
            if share < 9 and score < line and (share < enough or score < NAMED * ratio or called and id not in named):
                # a weaker one may hold more of what was asked
                if id in named or not chosen and score >= NAMED * ratio or not current(fresh[id]):
                    continue
                at = len(found)
                break
            if alone and not _stands(alone, wanted, fresh[id]) or not current(fresh[id]):
                continue
            if said and not chosen and said.search(_fold(fresh[id]["text"][slice(*passages(fresh[id])[number])])):
                limit = min(limit, 2)  # a diary that repeats the question measures no other note: the best of those comes too
            else:
                line, top = 0 if score >= line or not called else line, top or score
            held = held if chosen else share
            chosen.append([score, fresh[id], number, second, wording])
    if limit is None or len(chosen) < limit:
        chosen += later
    if certain and not chosen and config["floor"] < 1 and (own or _requested_name(query)):
        fresh = read(found[:64])
        only = _named(query, [r for r in fresh.values() if statuses or not _is_closed_task(r)], project, own, current)
        chosen = [[row[0], fresh[row[1]], row[3], row[4], query] for row in found[:64] if row[1] in only]
    # Closed tasks last; of two that match alike, the one that is due first.
    chosen.sort(key=lambda row: (statuses is None and _is_closed_task(row[1]), -row[0] - BY_NAME * (row[1]["id"] in named),
                                 not is_due_task(row[1], today)))
    chosen = chosen[:limit]
    # The new decision often stands only in the diary of a day. A day never comes by itself, the long ones match everything
    # (#43): one passage of one later day comes last, after the note that it may have changed.
    shares = {row[1]: row[5] for row in found}
    for score, id, _, number, _, share, wording in sorted(found, key=lambda row: -row[0]) if days and chosen and limit > 1 else ():
        if score < CERTAIN * ratio:
            break
        if (id in days and share >= held / 2 and (not alone or _stands(alone, wanted, days[id])) and _later(store, days[id], chosen[0][1])
                # Where all places are taken it does not push out a note that holds as much and is not older.
                and (len(chosen) < limit or shares[chosen[-1][1]["id"]] < share or _later(store, days[id], chosen[-1][1]))
                and current(days[id])):
            chosen[limit - 1:] = [[score, days[id], number, number, wording]]
            break
    return chosen, spelled, stale, max(0, len(found) - at)


def _ask(store, seconds, write, ask):
    """ask(db, waiting) with an index that is as complete as `seconds` allow; in memory when the file cannot be used."""
    tried, damaged = not write, False
    deadline = _context_deadline.get()
    if deadline is not None:
        seconds = min(seconds, max(0, (deadline - time.monotonic()) / 2))
    while True:
        try:
            with _open(store, "ro") as db:
                if deadline is not None:
                    db.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
                waiting = _waiting(db) if _sound(db) else None
                if waiting == [] or tried and waiting is not None:
                    return ask(db, len(waiting))
        except (sqlite3.DatabaseError, OSError, UnicodeDecodeError) as error:  # the last: SQLite quotes a damaged schema
            _check_deadline()
            damaged = not _refused(error)
        if tried:
            break
        tried = True
        if fill(store, seconds, rebuild=damaged) is None and deadline is None:
            break  # the file cannot be written: a command has the time to read every note again
    if not write:
        # Cortex: a reader that may not write (the MCP server, --no-sync) does not index a whole vault for one question;
        # the older search answers it, and the next sync makes the index.
        return [], [], 0, 0, True
    with _open(store, "memory") as db:
        return ask(db, _step(db, seconds))


def search(store, query, project=None, audience="internal", statuses=None, limit=5, strict=False, today=None, also=None,
           write=True, every=False, diary=False, joined=None):
    """([[score, record, passage number, second one, its wording]], [{word: spellings} of each wording], notes changed
    since the sync, how many more match and were not read, whether notes are missing in the index), best first.
    strict: an automatic turn, which may stay silent. every: for a caller that counts what it leaves out; 2 * limit of
    them are ready to be delivered.
    diary: a later day of daily/ may stand last, for a prompt; the second passage is then the first one again."""
    if audience not in LEVELS or not isinstance(query, str) or type(limit) is not int or limit < 0:
        raise ValueError("invalid query, audience or limit")
    statuses = [statuses] if isinstance(statuses, str) else statuses
    wordings = [query] if also is None or also == query else [query, also]

    def ask(db, waiting):
        if strict and waiting > FEW + PENDING * db.execute("SELECT COUNT(*) FROM vault.records").fetchone()[0]:
            return [], [], 0, 0, True
        gone = store._superseded_ids() if waiting else ()  # a waiting note may replace one that would still be delivered
        return *_find(store, db, wordings, project, audience, statuses, strict, None if every else limit, gone, today,
                      diary, 4 * limit if every else None), bool(waiting)
    # A read-only store protects the notes, not this file: a prompt during a sync still keeps its progress. A search that
    # promised to write nothing (--no-sync, the panel) takes the index as it is.
    chosen, spelled, stale, unread, partial = _ask(store, 1.0 if strict else 20.0, write and (strict or not store.read_only), ask)
    if joined is not None:  # Cortex: notes near the question by what they say, put in their place (MemoryStore)
        chosen = joined(chosen)
    # A note can move or turn private while others were read: look once more before it leaves.
    # One that drops out lets the next ones in: these are looked at in the same way.
    if limit == 0:
        return (chosen if every else []), spelled, stale, unread, partial
    ready, more = [], chosen
    while True:
        part, more = more[:2 * limit], more[2 * limit:]
        still = {r["id"] for r in store._eligible(audience, project, records=[row[1] for row in part])[0]}
        part = [row for row in part if row[1]["id"] in still]
        if any(_is_task(row[1]) for row in part):
            # Secrets in the title and the fields of a task stay here, and a note that only they brought.
            screen = store.task_screen()
            for row in part[:]:
                shown = screen(row[1])
                if shown != row[1]:
                    asked = _question(row[4], project, strict)[0]
                    if asked and asked.keys().isdisjoint(_counts(_delivered_text([shown.get(key) for key in shown if key != "source_sha256"]))):
                        part.remove(row)
                    row[1] = shown
        ready += part
        if not more or len(ready) >= 2 * limit:
            return ready + more, spelled, stale, unread, partial


def _originals(chosen):
    """Without the sync copy ("Kira 2.md") of a note that came too: only a command shows both sides of a clash. A person
    names notes like that as well, so a copy says nearly the same; "Toplantı 2" with a text of its own stays."""
    lines = {row[1]["source"]: set(filter(str.strip, row[1]["text"].splitlines())) for row in chosen}
    names = set(map(_scope_key, lines))  # "kira.md" is the original of "Kira 2.md" too

    def copied(source):
        name = _scope_key(source)
        if not any(other != name and name.startswith(other[:-3]) for other in names):
            return False
        from beyin_v3_index import dir_key
        from beyin_v3_sync import numbered_copy_of
        first = numbered_copy_of(source, {key(other): other for key in (dir_key, str.casefold) for other in lines})
        return first and (re.search("-(DESKTOP|LAPTOP)-", source) or 3 * len(lines[source] & lines[first]) >= 2 * len(lines[source]))
    return [row for row in chosen if not copied(row[1]["source"])]


def context_for(store, harness, query, project=None, audience="internal", statuses=None, limit=5, budget_chars=8000,
                strict=False, today=None, explicit=False, share="top", list_mode=False, also=None, near_name=False,
                term_dictionary=False, write=True, joined=None):
    """The records that answer `query`, packed. near_name, term_dictionary: older callers, the command always does both."""
    if harness not in HARNESSES:
        raise ValueError("unsupported harness")
    if type(budget_chars) is not int or budget_chars < 0 or type(list_mode) is not bool or share not in CONTEXT_SHARE_MODES:
        raise ValueError("invalid budget, share or list")
    if also is not None and (not explicit or strict or not isinstance(also, str) or not also.strip()):
        raise ValueError("also requires a nonempty alternate for explicit local context")
    chosen, fixes, stale, unread, partial = search(store, query, project, audience, statuses, min(limit, MOST) if strict else limit,
                                                   strict, today, also, write, every=not strict, diary=strict, joined=joined)
    chosen = chosen if explicit else _originals(chosen)
    if strict:
        packed = _strict_pack(chosen, limit, budget_chars, stale, project)
        if partial and not packed["records"]:
            packed["incomplete"] = INCOMPLETE  # Cortex: the older search answers this turn (MemoryStore._context_for)
        return packed
    chosen, more = chosen[:2 * limit], len(chosen[2 * limit:]) + unread
    wording, records = {row[1]["id"]: row[4] for row in chosen}, [row[1] for row in chosen]
    # A note without the word that was typed is cut around the one that brought it.
    around, other = dict(wording), dict(zip((query, also), fixes))
    asked = {words: _question(words, project, False)[0] for words in set(wording.values())}
    for _, record, number, second, words in chosen:
        spans = passages(record)
        text = record["text"][slice(*spans[number])]
        held = _counts(text).keys()
        for word, spellings in sorted(asked[words].items()):
            forms = () if word in held else held & set().union(*spellings) or other[words].get(word, ())  # kiram: kira
            if re.fullmatch(r"\d+\.[a-z]{3}", word):  # 3 Aralık stands there as 2026-12-03
                days = _DATED.finditer(text if word in held else record["text"])
                forms = [day[0] for day in days if word in _folded_identifiers(day[0])][:1]
            around[record["id"]] += "".join(" " + form for form in sorted(forms))
        near = [spans[at] for at in (number, second) if at is not None]
        if near[1:] and abs(number - second) == 1:  # a heading can end one passage and its text open the next
            near = [(min(near)[0], max(near)[1])]
        around[record["id"]] = (around[record["id"]], *near)
    if list_mode:
        result = pack_list_context([dict(row[1], score=round(row[0], 3)) for row in chosen], limit, budget_chars, stale, around, project)
    else:
        result = pack_context(records, limit, budget_chars, stale, query=around, project=project, share=share,
                              scores=[row[0] for row in chosen])
    for key, words, found in zip(("corrected_terms", "also_corrected_terms"), (query, also), fixes) if explicit else ():
        if spelled := _corrections(words, found, [r for r in result["records"] if wording[r["id"]] == words]):
            result[key] = spelled
    result["omitted_count"] += more
    result["truncated"] = bool(more) or result["truncated"]
    if partial:
        result["incomplete"] = INCOMPLETE
    return result


def _corrections(query, fixes, records):
    """{a word of the question: how the only word found for it is spelled in the text that is shown}"""
    shown, spelled = {}, {}
    texts = [_delivered_text([r["text"].removesuffix(CONTEXT_MARKER), *map(r.get, ("title", "facts", "aliases"))]) for r in records]
    for word in re.findall(r"[a-z0-9]+", _fold(" ".join(texts))):
        shown.setdefault(_stem(word), set()).add(word)
    for word in re.findall(r"[a-z0-9]+", _fold(query)):
        near = fixes.get(_stem(word), ())
        forms = shown.get(next(iter(near)), ()) if len(near) == 1 else ()
        if len(forms) == 1:
            spelled[word], = forms
    return spelled


def _strict_pack(chosen, limit, budget_chars, stale, project=None):
    """The passages that match, each note as whole as the room allows."""
    excerpts, evidence, matching, beside, wider = [], {}, {}, {}, {}
    for _, record, first, second, wording in chosen:
        text, spans = record["text"], passages(record)
        blocks = split_blocks(text) if len(text) < 100_000 else []
        if second == first:  # of a day only the lines that match, the rest is about other things
            (start, end), asked = spans[first], _counts(wording).keys()
            topic = asked - STOPWORDS - EVERYDAY

            def told(part):
                words = _counts(part[0] + " " + text[start + part[1]:start + part[2]]).keys()
                return len(topic & words), len(asked & words)
            _, at, stop = max(split_blocks(text[start:end], DAY, 0) or [("", 0, end - start)], key=told)
            part = start + at, start + stop
            spans, first, second = [part, *spans][:1 + (text[slice(*part)] != text.strip())], 0, 0

        def cut(numbers):
            """The record with these passages only, each under its heading, and where they stand in the note."""
            places = []
            for start, end in (spans[min(number, len(spans) - 1)] for number in sorted(set(numbers))):
                heading = next((head for head, _, stop in blocks if stop > start), "")
                shown = heading.split(" > ")[-1] in text[start:end]
                places.append(("" if shown else heading, start, end))
            proof = reference(record, places, "strict")
            # The passages that match stay last: they are the advisor's card, not what stands around them.
            evidence.setdefault(record["id"], dict(proof, variants=[]))["variants"] += proof["variants"]
            return dict(record, text=proof["variants"][0]["text"], text_truncated=len(spans) > len(places))
        found, around, choices = [first] if second in (None, first) else [first, second], [], []
        if second != first and not record.get("chat_trace"):
            around = [number for number in (first - 1, first + 1) if 0 <= number < len(spans) and number != second]
            choices = [range(len(spans))] * (len(text) <= ROOMY) + [[*around, *found]] * bool(around)
        wider[record["id"]] = [cut(numbers) for numbers in choices]
        beside[record["id"]] = [cut([number]) for number in around]
        matching[record["id"]] = [cut([number]) for number in found]
        excerpts.append(matching[record["id"]][0])
        if len(found) > 1:
            wider[record["id"]].append(cut(found))
    # A passage that finds no room is cut around the words that were asked.
    packed = pack_widened(excerpts, wider, limit, budget_chars, stale, project=project,
                          query={row[1]["id"]: row[4][:4000] for row in chosen})
    packed.evidence = {r["id"]: evidence[r["id"]] for r in packed["records"]}
    packed.matching, packed.beside = matching, beside
    return packed
