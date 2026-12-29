# -*- coding: utf-8 -*-
"""Meaning search: notes found by what they say, not only by the words they share with the question.

Optional. The engine's own search matches words; asked "otomobil servise ne zaman girdi" it does not find the note
"Araba bakımı". Set up (`beyin.py anlam kur`), a small embedding model on this computer places every passage and every
question in one space, and near ones are found. Not set up, nothing here runs and nothing changes.

This half is the engine's: standard library only. It installs, starts and asks the helper, and hands it the passages
to index. The helper (WORKER_SOURCE, written out as anlam.py) runs apart, in an environment of its own that has
onnxruntime, numpy and tokenizers, holds the model in memory while it is used and ends after a quarter of an hour
without a question. They talk over a local pipe or socket with a key of the run's own, in JSON; no port is opened and
nothing leaves the computer after the install.

Only what automatic context may deliver is ever embedded: a private note, one from a source that is not trusted, one
in a sensitive folder never is. What the helper answers is passage keys and record ids; the store's own gates are
passed again by whoever delivers the text. Design: docs/superpowers/specs/2026-12-23-anlam-aramasi-design.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

FOLDER = 'anlam'
FOLDER_ENV = 'BEYIN_ANLAM_DIR'  # another folder (the tests')
MARKER = 'kurulum.json'
SERVICE = 'hizmet.json'
WORKER = 'anlam.py'
DATABASE = 'anlam.sqlite3'  # a vault's vectors, in its own state

MODEL = {'ad': 'EmbeddingGemma 2', 'depo': 'onnx-community/embeddinggemma-2-ONNX',
         'revizyon': 'daa72c51243991dfcaf9f9137d2c573d8f7790c0', 'lisans': 'Apache-2.0'}
MODEL_URL = 'https://huggingface.co/%s/resolve/%s/%s'
FILES = {  # name in the folder: (path in the repository, bytes, sha256)
    'model_q4.onnx': ('onnx/model_q4.onnx', 490742, 'f9eeba97acddf139b8ee2ddf04bc30dceafa88de93fadf74d7644e0d61a477a9'),
    'model_q4.onnx_data': ('onnx/model_q4.onnx_data', 174028800, 'c3975f2d1ab7a1878ae31a7d7a9b7804a827aff3800b60dfceafce21cac3df49'),
    'tokenizer.json': ('tokenizer.json', 32170510, '4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4'),
}
# Without their dependencies: onnxruntime names protobuf and others its Python side does not load, tokenizers a whole
# download client. tokenizers 1.0 has another interface.
PACKAGES = ('onnxruntime>=1.20,<2', 'numpy>=1.26,<3', 'tokenizers>=0.21,<0.23')
DISK_NEEDED = 900 * 1024 * 1024

# Chosen on one question set, then measured on another (the design document has both). The score is a similarity with
# the passage's usual nearness to small talk taken off, so it means the same in a vault of ten notes and of a thousand.
FULL = 0.12  # delivered whole
HINT = 0.09  # delivered as a line or two: the assistant reading it judges
WORD_FLOOR = 0.08  # a passage that shares words with the question and is further than this from it is left out
SEARCH_FLOOR = 0.05  # an explicit search shows more
MOST = 3
HINT_CHARS = 240

HOOK_WAIT = 1.2  # seconds a turn may wait for an answer in all
SEARCH_WAIT = 8.0  # and an explicit search, which may be the one that starts the helper

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


# ------------------------------------------------------------------------------------------ where it lives

def user_base():
    """The person's folder every vault's state sits in (beyin_v3.default_state's parent)."""
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local')))
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library/Application Support'
    else:
        base = Path(os.environ.get('XDG_STATE_HOME', str(Path.home() / '.local/state')))
    return base / 'beyin-v3'


def folder(state):
    """One for the person, beside every vault's state; a state kept somewhere of its own keeps its own."""
    chosen = os.environ.get(FOLDER_ENV)
    if chosen:
        return Path(os.path.abspath(chosen))
    same = lambda path: os.path.normcase(os.path.abspath(str(path)))
    base = user_base()
    return base / FOLDER if same(Path(state).parent) == same(base) else Path(state) / FOLDER


def python_of(state):
    return folder(state) / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def _read(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def installed(state):
    """Whether it is set up here; one small file read, so a turn where it is not costs nothing."""
    marker = _read(folder(state) / MARKER)
    return bool(marker and marker.get('tamam') is True and marker.get('revizyon') == MODEL['revizyon'])


def worker_version():
    return hashlib.sha256(WORKER_SOURCE.encode('utf-8')).hexdigest()[:16]


# ------------------------------------------------------------------------------------------ asking the helper

def _call(state, message, wait):
    """One question to the helper that is up, and its answer; None when there is none, or none in time."""
    service = _read(folder(state) / SERVICE)
    if not service or service.get('surum') != worker_version():
        return None
    answer = []

    def talk():
        from multiprocessing.connection import Client
        try:
            with Client(service['adres'], authkey=bytes.fromhex(service['anahtar'])) as line:
                line.send_bytes(json.dumps(message, ensure_ascii=False).encode('utf-8'))
                if line.poll(wait):
                    answer.append(json.loads(line.recv_bytes().decode('utf-8')))
        except Exception:
            pass  # gone, or going: as if it were not up
    # In a thread of its own: connecting to a helper that hangs has no timeout.
    thread = threading.Thread(target=talk, daemon=True)
    thread.start()
    thread.join(wait)
    return answer[0] if answer and isinstance(answer[0], dict) else None


def start(state):
    """The helper started in the background, if it is set up; never waited for. A second one ends by itself."""
    if os.environ.get('BEYIN_V3_NO_SPAWN') == '1' or not installed(state):
        return False
    home, python = folder(state), python_of(state)
    if not python.is_file():
        return False
    up = _read(home / SERVICE)
    if up and up.get('surum') != worker_version():
        _close(up, 0.5)  # an earlier engine's: it holds the place until it ends
    script = home / WORKER
    try:
        if not script.is_file() or script.read_text(encoding='utf-8') != WORKER_SOURCE:
            part = home / (WORKER + '.' + secrets.token_hex(4))
            part.write_text(WORKER_SOURCE, encoding='utf-8')
            os.replace(part, script)
        options = {'creationflags': NO_WINDOW | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)} if os.name == 'nt' else {'start_new_session': True}
        subprocess.Popen([str(python), '-I', str(script), str(home), worker_version()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True, cwd=str(home), **options)
    except OSError:
        return False
    return True


def ask(state, message, wait, cold=False):
    """The helper's answer within `wait` seconds, or None. One that is not up is started; it is waited for only when
    `cold` says so: a turn goes on without it, and the next one has it."""
    if not installed(state):
        return None
    until = time.monotonic() + wait
    answer = _call(state, message, wait)
    if answer is not None or time.monotonic() >= until - 0.05:
        return answer
    started = start(state)
    while started and cold and time.monotonic() < until:
        time.sleep(0.15)
        answer = _call(state, message, max(0.1, until - time.monotonic()))
        if answer is not None:
            return answer
    return None


def wake(state):
    """Called when a session opens: the first question then finds the helper ready."""
    if installed(state) and _call(state, {'is': 'merhaba'}, 0.3) is None:
        start(state)


# ------------------------------------------------------------------------------------------ scoring

def _title(record):
    title = record.get('title')
    if not (isinstance(title, str) and title.strip()):
        title = Path(str(record.get('source') or '')).stem
    return ' '.join(title.split())[:160]


def key_of(record, head, body):
    """A passage by what it says: a note moved or renamed with its words unchanged is not read again."""
    return hashlib.sha256('\0'.join((_title(record), head or '', body)).encode('utf-8', 'replace')).hexdigest()[:32]


def nearest(state, query, wait, cold=False, limit=24, keys=()):
    """{'en': [(key, record id, score)] best first, 'puan': {key: score}} for a question, or None."""
    answer = ask(state, {'is': 'sor', 'durum': str(Path(state).resolve()), 'soru': str(query)[:2000], 'en': limit,
                         'anahtarlar': list(keys), 'bekle': wait}, wait, cold)
    if not answer or answer.get('durum') != 'tamam':
        return None
    try:
        return {'en': [(str(key), str(record), float(score)) for key, record, score in answer['en']],
                'puan': {str(key): float(score) for key, score in answer['puan'].items()}}
    except (KeyError, TypeError, ValueError):
        return None


def for_turn(state, query, index, found, terms, day_log, near=None):
    """A turn's passages by words and by meaning together: [(passage, whole or a hint)] best first, or None where the
    helper has nothing to say and the words' own answer stands. `index` holds only what this turn may deliver, so a
    key that is not in it is passed over. `day_log` says whether a source is a person's day log: one answers only
    when no note does, as in the search by words. `near`: what `nearest` said, where it was asked before."""
    if len(terms) < 2 or not index.passages or not installed(state):
        return None
    passages = {key_of(one[0], one[1], one[0]['text'][one[2]:one[3]]): one for one in index.passages}
    keys = {id(one): key for key, one in passages.items()}
    by_words = [(keys.get(id(passage)) or key_of(passage[0], passage[1], passage[0]['text'][passage[2]:passage[3]]), passage)
                for _rank, passage in found]
    near = near or nearest(state, query, HOOK_WAIT, limit=64, keys=[key for key, _passage in by_words])
    if near is None:
        return None
    named = exact(terms)
    best = {}  # record id: (score, whole, passage)
    for key, passage in by_words:
        score = near['puan'].get(key)
        if score is not None and score < WORD_FLOOR and not any(' ' + term + ' ' in passage[4] for term in named):
            continue
        # Not read yet (a note just written): the words' word is taken.
        best[passage[0]['id']] = (FULL if score is None else score, True, passage)
    hints = 0
    for key, _record, score in near['en'][:64]:
        passage = passages.get(key)
        if score < HINT or passage is None:
            continue
        ident = passage[0]['id']
        there = best.get(ident)
        if there is not None:
            if score > there[0] and there[1]:
                best[ident] = (score, True, passage)  # the same note, at the part that says it
        elif score >= FULL and sum(1 for one in best.values() if one[1]) < len(found) + MOST:
            best[ident] = (score, True, passage)
        elif hints < MOST:
            hints += 1
            best[ident] = (score, False, passage)
    order = sorted(best.values(), key=lambda one: (not one[1], -one[0], str(one[2][0].get('id'))))
    notes = [one for one in order if not day_log(str(one[2][0].get('source', '')))]
    return [(passage, whole) for _score, whole, passage in (notes or [one for one in order if one[1]][:1])]


def beside_words(store, query, packed, project=None, audience='internal', statuses=None, limit=5, budget_chars=8000):
    """What the search by words answered a turn with (`packed`), joined by the notes that say it in other words. As it
    is where nothing is set up or the helper has nothing to say. Only the notes either of them named are read, each
    through every gate a turn has."""
    import beyin_v3_passage as passage
    from beyin_v3 import _strict_terms, _tokens, pack_context
    state = store.state_dir
    if not installed(state):
        return packed
    terms = _strict_terms(passage.query_words(query) - _tokens(project or ''))
    if len(terms) < 2:
        return packed
    exclude = passage.settings(state)['exclude']
    seen = {}

    def cut(idents):
        """The passages of these notes, as the vectors were made from them."""
        lacking = sorted(set(idents) - seen.keys())
        if lacking:
            seen.update(dict.fromkeys(lacking))
            with store._connect() as db:
                marks = ','.join('?' * len(lacking))
                rows = [json.loads(row[0]) for row in db.execute(f'SELECT payload FROM records WHERE id IN ({marks})', lacking)]
            eligible, _stale = store._eligible(audience, project, records=rows)
            seen.update((record['id'], record) for record in passage.pool(store, eligible, statuses, exclude, superseded=store.superseded_ids()))
        return passage.build(state, [record for record in seen.values() if record], write=False)

    by_words = {record['id']: record for record in packed['records']}
    index, found = cut(by_words), []
    for ident, record in by_words.items():
        own = [one for one in index.passages if one[0]['id'] == ident]
        if own:  # the passage the words chose: the one that shares most with what they deliver
            said = set(record['text'].split())
            found.append((1.0, max(own, key=lambda one: len(said & set(one[0]['text'][one[2]:one[3]].split())))))
    near = nearest(state, query, HOOK_WAIT, limit=64, keys=[key_of(one[0], one[1], one[0]['text'][one[2]:one[3]]) for _rank, one in found])
    if near is None:
        return packed
    index = cut({record for _key, record, score in near['en'] if score >= HINT})
    # The same passages again, now of both: found by where they stand.
    where = {(one[0]['id'], one[2], one[3]): one for one in index.passages}
    found = [(rank, where.get((one[0]['id'], one[2], one[3]), one)) for rank, one in found]
    chosen = for_turn(state, query, index, found, terms, lambda source: bool(passage._DAY_LOG.match(source)), near=near)
    if chosen is None:
        return packed
    records = []
    for (record, head, begin, end, _tokens_), whole in chosen:
        if whole and record['id'] in by_words:
            records.append(by_words[record['id']])  # cut by the search by words, around what was asked
            continue
        body = record['text'][begin:end] if whole else excerpt(record['text'][begin:end])
        records.append(dict(record, text=head + '\n\n' + body if head else body, text_truncated=body != record['text']))
    # A day log answers only where no note does, for the words as well; what the words were sure of and the helper could not judge stays.
    kept = {record['id'] for record in records}
    judged = {one[0]['id'] for _rank, one in found}
    records += [record for ident, record in by_words.items() if ident not in kept and ident not in judged]
    return pack_context(records[:limit], limit, budget_chars, packed.get('stale_count', 0))


def excerpt(text, limit=HINT_CHARS):
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(' ', 1)[0] + '…'


def exact(terms):
    """The words of a question that name one thing and mean nothing: a code, a version, a sum ("CRTX-4471", "88213").
    The words' search is trusted with them; the model does not tell them apart. A year or a day is not one."""
    return {term for term in terms if len(term) >= 3 and any(one.isdigit() for one in term) and not re.fullmatch('(19|20)[0-9]{2}', term)}


def join(ranked, near, first=()):
    """An explicit search's order from both: record ids by words and by meaning, each best first (reciprocal rank
    fusion). Meaning counts more: on the questions it was chosen on it put the right note first more often than any
    even mix. `first` are records that hold a word named above; they stay in front, in the words' order."""
    points = {}
    for weight, order in ((1, ranked), (4, near)):
        for place, ident in enumerate(order):
            points[ident] = points.get(ident, 0) + weight / (3 + place)
    first = [ident for ident in ranked if ident in set(first)]
    return first + sorted((ident for ident in points if ident not in set(first)), key=lambda ident: -points[ident])


def near_records(state, query, wait=SEARCH_WAIT):
    """Record ids near a question, best first, each once: for an explicit search."""
    found = nearest(state, query, wait, cold=True, limit=48)
    if found is None:
        return []
    return list(dict.fromkeys(record for _key, record, score in found['en'] if score >= SEARCH_FLOOR))


# ------------------------------------------------------------------------------------------ the index

def _passages(store):
    """Every passage automatic context may deliver, as (key, record id, title, text): the per-turn index's own."""
    import beyin_v3_passage as passage
    config = passage.settings(store.state_dir)
    records = passage.strict_records(store, config['exclude'])
    eligible, _stale = store._eligible('internal', None, records=records)
    candidates = passage.pool(store, eligible, None, config['exclude'], superseded=store.superseded_ids())
    index = passage.build(store.state_dir, candidates, write=not store.read_only)
    out = {}
    for record, head, begin, end, _tokens in index.passages:
        body = record['text'][begin:end]
        if body.strip():
            out.setdefault(key_of(record, head, body), (record['id'], _title(record), (head + '\n' + body) if head else body))
    return out


def held(state):
    """The keys whose vectors are there."""
    return set(placed(state))


def placed(state):
    """{key: the record it was read from} of the vectors that are there."""
    path = Path(state) / DATABASE
    if not path.is_file():
        return {}
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        try:
            return dict(db.execute('SELECT anahtar, kayit FROM parca'))
        finally:
            db.close()
    except sqlite3.Error:
        return {}


NOTED = 'anlam.json'  # the vault's generation last handed over, and how many passages it had


def refresh_if_due(store):
    """After a sync, in its worker: nothing where the vault has not changed since and every passage is read."""
    if not installed(store.state_dir):
        return None
    from beyin_v3 import records_generation
    with store._connect() as db:
        generation = records_generation(db)
    noted = _read(Path(store.state_dir) / NOTED) or {}
    if generation is not None and noted.get('nesil') == generation and noted.get('parca') == len(held(store.state_dir)):
        return 0
    return refresh(store)


def refresh(store, wait=60.0):
    """The helper given what it lacks and told what is gone; it reads them in the background. How many are waiting,
    or None where it is not set up or did not answer. Nothing is sent when the vectors are what the vault has."""
    state = store.state_dir
    if not installed(state):
        return None
    from beyin_v3 import records_generation
    with store._connect() as db:
        generation = records_generation(db)
    wanted, there = _passages(store), placed(state)
    try:
        (Path(state) / NOTED).write_text(json.dumps({'nesil': generation, 'parca': len(wanted)}), encoding='utf-8')
    except OSError:
        pass  # looked at again after the next sync
    missing, gone = [key for key in wanted if key not in there], sorted(there.keys() - wanted.keys())
    # A note moved or renamed with its words unchanged is not read again, but it is another record now.
    moved = [[key, wanted[key][0]] for key in wanted if key in there and there[key] != wanted[key][0]]
    if not missing and not gone and not moved:
        return 0
    answer = ask(state, {'is': 'dizin', 'durum': str(Path(state).resolve()), 'sil': gone, 'tasinan': moved,
                         'ekle': [[key, *wanted[key]] for key in missing]}, wait, cold=True)
    return len(missing) if answer and answer.get('durum') == 'tamam' else None


# ------------------------------------------------------------------------------------------ installing

def install(state, say=print, run=subprocess.run, download=None, unreachable=None):
    """`anlam kur`: its own environment, three packages, the model's files checked by their digests, a trial."""
    import beyin_v3_ses as ses
    download = download or ses._download_checked
    home = folder(state)
    home.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(home).free < DISK_NEEDED:
        raise RuntimeError('Diskte yer yok: anlam araması için yaklaşık %d MB gerekiyor.' % (DISK_NEEDED // 1024 // 1024))
    stop(state)
    wanted = [name for name, (_path, _size, digest) in FILES.items() if not ses._whole(home / name, digest)]
    say('İnternet bağlantısı denetleniyor…')
    away = (unreachable or ses.unreachable_hosts)(['huggingface.co']) if wanted else []
    if away:
        raise ses.Unreachable(away)
    python = python_of(state)
    if not python.is_file() or run([str(python), '-m', 'pip', '--version'], capture_output=True, creationflags=NO_WINDOW).returncode:
        say('Sanal ortam kuruluyor…')
        done = run([sys.executable, '-m', 'venv', '--clear', str(home / 'venv')], capture_output=True, text=True, encoding='utf-8',
                   errors='replace', timeout=600, creationflags=NO_WINDOW)
        if done.returncode:
            raise RuntimeError('Sanal ortam kurulamadı: ' + (done.stderr or done.stdout or '').strip()[-2000:])
    say('Paketler yükleniyor (yaklaşık 40 MB)…')
    done = run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', '--progress-bar', 'off', '--no-deps', *PACKAGES],
               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=1800, creationflags=NO_WINDOW)
    if done.returncode:
        raise RuntimeError('Paketler yüklenemedi: ' + (done.stderr or done.stdout or '').strip()[-2000:])
    if wanted:
        say('Model indiriliyor: %s (yaklaşık %d MB)…' % (MODEL['ad'], round(sum(FILES[name][1] for name in wanted) / 1e6)))
    for name in wanted:
        download(MODEL_URL % (MODEL['depo'], MODEL['revizyon'], FILES[name][0]), home / name, FILES[name][2], say=say)
    (home / 'hata.txt').unlink(missing_ok=True)
    say('Model deneniyor…')
    (home / MARKER).write_text(json.dumps({'tamam': True, 'revizyon': MODEL['revizyon'], 'model': MODEL['ad']}) + '\n', encoding='utf-8')
    answer = ask(state, {'is': 'dene'}, 120, cold=True)
    if not answer or answer.get('durum') != 'tamam':
        (home / MARKER).unlink(missing_ok=True)
        stop(state)
        raise RuntimeError('Anlam araması açılamadı: ' + _last_words(home))
    return {'status': 'kuruldu', 'klasor': str(home), 'model': MODEL['ad']}


def _last_words(home):
    try:
        lines = (Path(home) / 'hata.txt').read_text(encoding='utf-8', errors='replace').strip().splitlines()
    except OSError:
        lines = []
    return lines[-1][:500] if lines else 'yardımcı başlamadı.'


def _close(service, wait):
    """A helper asked to end, whatever its version."""
    def talk():
        from multiprocessing.connection import Client
        try:
            with Client(service['adres'], authkey=bytes.fromhex(service['anahtar'])) as line:
                line.send_bytes(b'{"is": "kapan"}')
                line.poll(wait)
        except Exception:
            pass
    thread = threading.Thread(target=talk, daemon=True)
    thread.start()
    thread.join(wait)


def stop(state):
    """The helper that is up ended and waited for: its files are free after."""
    service = folder(state) / SERVICE
    known = _read(service)
    if known:
        _close(known, 2)
    until = time.monotonic() + 5
    while service.exists() and known and time.monotonic() < until:
        time.sleep(0.1)


def uninstall(state):
    """`anlam kaldir`: the environment, the model, and what was kept of every vault that used them."""
    home = folder(state)
    states = {Path(state)}
    if home.parent == user_base():
        states.update(path.parent for path in home.parent.glob('*/' + DATABASE))
    existed = home.exists()
    (home / MARKER).unlink(missing_ok=True)
    stop(state)
    for _attempt in range(20):  # Windows gives the helper's files back a moment after it ends
        shutil.rmtree(home, ignore_errors=True)
        if not home.exists():
            break
        time.sleep(0.25)
    for one in states:
        for name in (DATABASE, DATABASE + '-journal', NOTED):
            (one / name).unlink(missing_ok=True)
    return {'status': ('yarim' if home.exists() else 'kaldirildi') if existed else 'zaten-yok', 'klasor': str(home)}


def status(state):
    here = installed(state)
    result = {'status': 'tamam', 'kurulu': here, 'model': MODEL['ad'], 'indirme_mb': 250, 'parca': len(held(state)) if here else 0, 'bekleyen': 0,
              'acik': False}
    answer = _call(state, {'is': 'merhaba', 'durum': str(Path(state).resolve())}, 1.0) if here else None
    if answer:
        result.update(acik=True, bekleyen=int(answer.get('bekleyen') or 0))
    return result


def _index_and_wait(store, say):
    waiting = refresh(store)
    if waiting is None:
        raise RuntimeError('Notlar okunamadı: ' + _last_words(folder(store.state_dir)))
    said, total = -1, waiting
    while total:
        answer = _call(store.state_dir, {'is': 'merhaba', 'durum': str(Path(store.state_dir).resolve())}, 5.0)
        left = int(answer.get('bekleyen') or 0) if answer else 0
        percent = 100 * (total - left) // total
        if percent // 5 != said // 5:
            said = percent
            say('Notlar okunuyor… %%%d (%d/%d)' % (percent, total - left, total))
        if not left:
            break
        time.sleep(0.5)
    return len(held(store.state_dir))


def main(argv, vault, state):
    parser = argparse.ArgumentParser(prog='beyin.py anlam', description='Anlam araması: notlar aynı kelimeler geçmese de bulunur. '
                                     'İsteğe bağlı; model bu bilgisayarda çalışır.')
    parser.add_argument('--json', action='store_true')
    actions = parser.add_subparsers(dest='action', required=True)
    for name, text in (('kur', 'Modeli indir ve kasayı dizinle'), ('kaldir', 'Modeli ve vektörleri sil'), ('durum', 'Kurulu mu, kaç parça okundu'),
                       ('dizinle', 'Eksik notları oku ve bitmesini bekle'), ('uyandir', 'Yardımcıyı arkada aç')):
        action = actions.add_parser(name, help=text)
        action.add_argument('--json', action='store_true', default=argparse.SUPPRESS)
        if name == 'kur':
            action.add_argument('--arkada', action='store_true', help='Notların okunmasını bekleme: arkada sürer')
    args = parser.parse_args(argv)
    # For the desktop app each step is its own line ({"adim": ...}) and the result the last, as `ses kur` says them.
    # What fails is raised, and said by beyin.py.
    say = (lambda line: print(json.dumps({'adim': line.strip()}, ensure_ascii=False), flush=True)) if args.json else (lambda line: print(line, flush=True))
    if args.action == 'durum':
        result = status(state)
    elif args.action == 'uyandir':
        wake(state)
        result = {'status': 'tamam'}
    elif args.action == 'kaldir':
        result = uninstall(state)
    else:
        from beyin_v3_sync import SyncEngine
        result = install(state, say) if args.action == 'kur' else {'status': 'tamam'}
        if not installed(state):
            raise RuntimeError('Anlam araması kurulu değil: beyin.py anlam kur')
        engine = SyncEngine(vault, state)
        engine.sync()
        if getattr(args, 'arkada', False):
            say('Notların okunması başlatılıyor…')
            result['bekleyen'] = refresh(engine.store) or 0
        else:
            result['parca'] = _index_and_wait(engine.store, say)
    print(json.dumps(result, ensure_ascii=False) if args.json else _said(args.action, result))
    return 0


def _said(action, result):
    if action == 'durum':
        if not result['kurulu']:
            return 'Kurulu değil. Kurmak için: beyin.py anlam kur (yaklaşık %d MB iner)' % result['indirme_mb']
        return '%s kurulu, %d parça okundu%s.' % (result['model'], result['parca'], ', %d sırada' % result['bekleyen'] if result['bekleyen'] else '')
    if action == 'kaldir':
        return 'Kaldırıldı.' if result['status'] == 'kaldirildi' else 'Kurulu değildi.' if result['status'] == 'zaten-yok' else 'Bir kısmı silinemedi: ' + result['klasor']
    return 'Hazır. %d parça okundu.' % result['parca'] if 'parca' in result else 'Tamam.'


# ------------------------------------------------------------------------------------------ the helper

WORKER_SOURCE = r'''# Cortex'in anlam araması yardımcısı. Kaynağı: beyin_v3_anlam.py (WORKER_SOURCE); elle değiştirme.
import json, os, queue, secrets, sqlite3, sys, tempfile, threading, time, traceback
from pathlib import Path

HOME, VERSION = Path(sys.argv[1]), sys.argv[2]
IDLE = 15 * 60
SIZE = 768
# Messages that have nothing to do with any note: how near a passage is to these is taken off its score.
SMALL_TALK = """merhaba
selam nasıl gidiyor
teşekkür ederim
tamam devam edelim
güzel olmuş
beğenmedim başka bir şey dene
bunu daha kısa anlat
daha detaylı açıkla
bu metni İngilizceye çevir
bu metni düzelt ve akıcı hale getir
maddeler halinde yaz
bana bir hikâye yaz
bir şiir yaz
bugün hava nasıl
bana bir şaka yap
Türkiye'nin nüfusu kaç
Einstein kimdir
su kaç derecede kaynar
dünyanın en yüksek dağı hangisi
Roma imparatorluğu ne zaman yıkıldı
kuantum bilgisayar nasıl çalışır
bu kodu açıkla
bu hatayı düzelt
testleri çalıştır
bu fonksiyonu yeniden yaz
yeni bir bileşen ekle
değişiklikleri commit et ve gönder
projeyi derle
bu sayfanın tasarımını iyileştir
düğmenin rengini değiştir
Python'da sözlük nasıl kullanılır
JavaScript'te promise nedir
SQL sorgusunu hızlandır
bir API uç noktası yaz
bu dosyayı oku ve özetle
bu listeyi tabloya dök
Excel formülü yaz
matematik sorusu: 15 çarpı 23
bir e-posta taslağı hazırla
bana fikir ver
ne düşünüyorsun
hello how are you
fix this bug
run the tests and show me the output
write a function that sorts a list
translate this to Turkish
summarize this article
what is the capital of Japan
explain how photosynthesis works
refactor this component""".split('\n')

last = [time.monotonic()]
ready = threading.Event()
failed = []
np = None


class Model:
    """The text model alone: the picture, video and sound inputs it also has are given empty."""

    def __init__(self):
        global np
        import numpy
        import onnxruntime as ort
        from tokenizers import Tokenizer
        np = numpy
        if hasattr(ort, 'disable_telemetry_events'):
            ort.disable_telemetry_events()
        self.words = Tokenizer.from_file(str(HOME / 'tokenizer.json'))
        self.words.no_padding()
        self.words.enable_truncation(1024)
        options = ort.SessionOptions()
        # The time a passage takes falls in step with the cores; the process itself is below normal priority.
        options.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 2) * 3 // 4))
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')  # idle threads sleep, not spin
        options.enable_cpu_mem_arena = False  # about 470 MB held instead of 770
        options.log_severity_level = 3
        self.session = ort.InferenceSession(str(HOME / 'model_q4.onnx'), options, providers=['CPUExecutionProvider'])
        self.empty = {one.name: np.zeros([0, one.shape[1]], np.float32) for one in self.session.get_inputs() if one.name.endswith('_features')}
        self.talk = self.embed(['task: search result | query: ' + one for one in SMALL_TALK])

    def embed(self, texts):
        found = []  # one at a time: together they are no faster, and a question asked meanwhile waits less
        for text in texts:
            row = np.array([self.words.encode(text).ids], np.int64)
            found.append(self.session.run(['sentence_embedding'], {'input_ids': row, 'attention_mask': np.ones_like(row), **self.empty})[0][0])
        found = np.array(found, np.float32)
        return found / (np.linalg.norm(found, axis=1, keepdims=True) + 1e-9)


class Vault:
    """A vault's vectors, in memory; read again when another write changed them."""

    def __init__(self, state):
        self.path, self.lock, self.waiting = Path(state) / 'anlam.sqlite3', threading.Lock(), 0
        self.keys, self.records, self.vectors, self.usual, self.stale = [], [], None, None, True

    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.execute('CREATE TABLE IF NOT EXISTS parca(anahtar TEXT PRIMARY KEY, kayit TEXT NOT NULL, vektor BLOB NOT NULL)')
        if os.name != 'nt':
            os.chmod(self.path, 0o600)
        return db

    def write(self, rows=(), gone=(), moved=()):
        db = self.db()
        with db:
            db.executemany('DELETE FROM parca WHERE anahtar=?', [(one,) for one in gone])
            db.executemany('UPDATE parca SET kayit=? WHERE anahtar=?', [(record, key) for key, record in moved])
            db.executemany('INSERT OR REPLACE INTO parca VALUES(?,?,?)', rows)
        db.close()
        self.stale = True

    def load(self):
        with self.lock:
            if self.stale:
                self.stale = False
                rows = []
                if self.path.is_file():
                    db = self.db()
                    rows = [row for row in db.execute('SELECT anahtar, kayit, vektor FROM parca') if len(row[2]) == SIZE]
                    db.close()
                self.keys, self.records = [row[0] for row in rows], [row[1] for row in rows]
                vectors = np.frombuffer(b''.join(row[2] for row in rows), np.int8).reshape(-1, SIZE).astype(np.float32)
                self.vectors = vectors / (np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-9)
                self.usual = (model.talk @ self.vectors.T).mean(0) if rows else None
            return self.keys, self.records, self.vectors, self.usual


vaults, jobs, model = {}, queue.Queue(), None


def vault_of(state):
    return vaults.setdefault(str(state), Vault(state))


def answer(asked):
    what = asked.get('is')
    if what == 'merhaba':
        return {'durum': 'tamam', 'hazir': ready.is_set(), 'bekleyen': vault_of(asked['durum']).waiting if asked.get('durum') else 0}
    if what == 'dizin':
        vault = vault_of(asked['durum'])
        vault.waiting += len(asked['ekle'])
        jobs.put((vault, asked['ekle'], asked['sil'], asked.get('tasinan') or ()))
        return {'durum': 'tamam'}
    ready.wait(float(asked.get('bekle') or 120))
    if not ready.is_set():
        return {'durum': 'hazir-degil'}
    if failed:
        return {'durum': 'hata', 'neden': failed[0]}
    if what == 'dene':
        near = model.embed(['task: search result | query: otomobil servise ne zaman girdi', 'title: Araba | text: Arabanın yağı martta değişti.',
                            'title: Tarif | text: Hamur on dakika yoğrulur.'])
        return {'durum': 'tamam' if near[0] @ near[1] > near[0] @ near[2] else 'hata'}
    if what == 'sor':
        keys, records, vectors, usual = vault_of(asked['durum']).load()
        if not keys:
            return {'durum': 'tamam', 'en': [], 'puan': {}}
        score = vectors @ model.embed(['task: search result | query: ' + asked['soru']])[0] - usual
        score = score - score.mean()
        best = np.argsort(-score)[:int(asked.get('en') or 24)]
        place = {key: at for at, key in enumerate(keys)} if asked.get('anahtarlar') else {}
        return {'durum': 'tamam', 'en': [[keys[at], records[at], round(float(score[at]), 4)] for at in best],
                'puan': {key: round(float(score[place[key]]), 4) for key in asked.get('anahtarlar') or () if key in place}}
    return {'durum': 'hata', 'neden': 'bilinmeyen istek'}


def index():
    while True:
        vault, add, gone, moved = jobs.get()
        try:
            ready.wait()
            if gone or moved:
                vault.write(gone=gone, moved=moved)
            for at in range(0, len(add), 4):
                part = add[at:at + 4]
                if not failed:
                    vectors = np.clip(np.rint(model.embed(['title: %s | text: %s' % (title or 'none', text) for _key, _record, title, text in part]) * 127), -127, 127).astype(np.int8)
                    vault.write([(one[0], one[1], vector.tobytes()) for one, vector in zip(part, vectors)])
                vault.waiting -= len(part)
                last[0] = time.monotonic()
        except Exception:
            vault.waiting = 0
            (HOME / 'hata.txt').write_text(traceback.format_exc(), encoding='utf-8')
        finally:
            jobs.task_done()


def load():
    global model
    try:
        model = Model()
    except Exception as exc:
        failed.append(str(exc)[:500])
        (HOME / 'hata.txt').write_text(traceback.format_exc(), encoding='utf-8')
    ready.set()


def alone():
    """The lock one helper holds while it lives; None when another has it."""
    held = open(HOME / 'hizmet.kilit', 'a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            held.seek(0)
            msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return held


def low_priority():
    try:
        if os.name == 'nt':
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # below normal
        else:
            os.nice(5)
    except Exception:
        pass


def main():
    from multiprocessing.connection import Listener
    held = alone()
    if held is None:
        return
    low_priority()
    service, key, room = HOME / 'hizmet.json', secrets.token_bytes(32), None
    if os.name == 'nt':
        listener = Listener(None, 'AF_PIPE', authkey=key)
    else:
        room = tempfile.mkdtemp(prefix='cortex-anlam-')  # a short path of the person's own: a socket's name is limited
        listener = Listener(os.path.join(room, 's'), 'AF_UNIX', authkey=key)

    def leave():
        try:
            service.unlink()
        except OSError:
            pass
        if room:
            try:
                os.unlink(os.path.join(room, 's'))
                os.rmdir(room)
            except OSError:
                pass
        os._exit(0)

    def watch():
        while True:
            time.sleep(5)
            if time.monotonic() - last[0] > IDLE and jobs.unfinished_tasks == 0:
                leave()

    def serve(line):
        with line:
            try:
                asked = json.loads(line.recv_bytes().decode('utf-8'))
                last[0] = time.monotonic()
                if asked.get('is') == 'kapan':
                    line.send_bytes(b'{"durum": "tamam"}')
                    leave()
                said = answer(asked)
            except (EOFError, OSError):
                return
            except Exception as exc:
                said = {'durum': 'hata', 'neden': str(exc)[:300]}
            try:
                line.send_bytes(json.dumps(said).encode('utf-8'))
            except OSError:
                pass  # the asker did not wait

    for work in (load, index, watch):
        threading.Thread(target=work, daemon=True).start()
    part = HOME / ('hizmet.' + secrets.token_hex(4))
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as out:
        json.dump({'adres': listener.address, 'anahtar': key.hex(), 'surum': VERSION, 'pid': os.getpid()}, out)
    os.replace(part, service)
    while True:
        try:
            line = listener.accept()
        except Exception:
            continue  # a wrong key, or an asker gone before it was let in
        threading.Thread(target=serve, args=(line,), daemon=True).start()


main()
'''
