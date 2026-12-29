"""The person's projects in one place: `beyin.py projeler`.

A project is known from what is already there, and nobody fills in a form for it: the vault's notes and tasks that name
it, its folder on this computer (`projeler klasor ekle`) with its plan (beyin_v3_yolharitasi) and its built files, and
its GitHub repository's releases and builds. The same project spelled two ways ("SoleLuna-Cloud", "soleluna cloud") is
one. The one thing asked of the person is what no file says: whether a silent project is done, waiting or dropped.

`projeler` lists them; `projeler AD` answers "where is the last exe": the release people have, the newer build waiting
behind it, the file on this computer. GitHub is asked only for one named project and only with `--github`; the answer is
kept for ten minutes, because sixty questions an hour is all a computer without a token is given. The desktop app gives
the person's own sign-in in the environment (CORTEX_GIT_TOKEN, as for the sync): their private repositories are read
with it where the Cortex app may see them. It goes to api.github.com alone and is written nowhere.

What a repository says is data: names and links are cut short and checked, never run, and a build made from a
stranger's fork is never offered as the project's own.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from beyin_v3_yolharitasi import PlanError, brief, find as find_plan, fold, read as read_plan, rule_state, told as plan_told, without_secrets

CHOICES = {'suruyor': 'sürüyor', 'bekliyor': 'bekliyor', 'bitti': 'bitti', 'birakildi': 'bırakıldı'}
CHOICE_FILE = '.beyin-projeler.json'  # in the vault: every computer of the person knows a project is done
ROOTS_FILE, CACHE_FILE = 'projeler.json', 'projeler-github.json'  # this computer's alone
SILENT_DAYS, GONE_DAYS = 30, 90
ROOTS_MOST, FOLDERS_MOST, NOTES_ENOUGH = 20, 400, 3
GIT_SN, BUILD_SN, BUILD_ENTRIES = 5, 4.0, 30_000
CACHE_SN, HTTP_SN, HTTP_MOST = 600, 8, 3_000_000

REPO = re.compile(r'(?:https?://|git@|ssh://git@)(?:www\.)?github\.com[/:]([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})')
SKIP = {'node_modules', 'venv', '.venv', '__pycache__', '.git', 'vendor', 'third_party', 'packages', 'pods', 'site-packages',
        'win-unpacked', 'linux-unpacked', 'mac', 'obj', 'intermediates', 'debug', 'x64-debug', 'temp', 'tmp', '.gradle', '.dart_tool',
        '.next', '.cache', 'coverage', 'test', 'tests', 'testdata', 'fixtures', 'tools', 'assets', 'src', 'docs'}
OUT = {'dist', 'build', 'release', 'releases', 'out', 'output', 'bin', 'publish', 'target', 'artifacts', 'installer', 'setup', 'cikti', 'app',
       'outputs', 'apk', 'bundle', 'flutter-apk'}
KIND = {'.exe': 'exe', '.msi': 'exe', '.msix': 'exe', '.apk': 'apk', '.aab': 'aab', '.dmg': 'mac', '.pkg': 'mac',
        '.appimage': 'linux', '.deb': 'linux', '.rpm': 'linux'}
KIND_NAME = {'exe': 'Windows', 'apk': 'Android APK', 'aab': 'Google Play paketi', 'mac': 'Mac', 'linux': 'Linux'}
# What builders leave beside a program that is not the program.
HELPERS = re.compile(r'(?i)^(unins\d*|uninstall.*|elevate|update|squirrel.*|createdump|.*\.vshost|apphost|singlefilehost|.*crash.*|esbuild|electron|'
                     r'rg|python[\dw.]*|pip[\d.]*|gdbserver|.*-unsigned|.*-unaligned)$')
VERSION = re.compile(r'(?<![\d.])v?(\d{1,4}\.\d{1,4}(?:\.\d{1,5}){0,2})(?![\d.]*\d)')
ARTIFACT_KIND = (('apk', r'\bapk\b|android|telefon'), ('aab', r'\baab\b'), ('exe', r'\bexe\b|\bmsi\b|windows|\bwin(?:32|64)?\b|setup'),
                 ('mac', r'\bdmg\b|macos|darwin'), ('linux', r'linux|appimage|\bdeb\b'))
BUILD_LEAST = 500_000  # a build's own report is a few kilobytes; a program is not


class ProjectError(ValueError):
    """A refusal said in the person's language."""


def key_of(name: str) -> str:
    """One project however it is spelled: letters and digits alone."""
    return re.sub(r'[^0-9a-z]+', '', fold(name)) or fold(name)


def _day(value) -> str | None:
    try:
        return date.fromisoformat(str(value or '')[:10]).isoformat()
    except ValueError:
        return None


def _read_json(path: Path) -> dict:
    try:
        if path.is_symlink():
            return {}
        with open(path, 'rb') as handle:
            data = json.loads(handle.read(2_000_000).decode('utf-8-sig'))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict) -> None:
    from beyin_v3_sync import atomic
    atomic(path, json.dumps(data, ensure_ascii=False, indent=1) + '\n')


# --- what the vault says ------------------------------------------------------------------------------------------

def from_vault(vault: Path, state: Path) -> dict[str, dict]:
    """The projects the notes and tasks name. Read from the index as every reader of the vault does: private notes and
    folders that hold secrets are not in the answer, for an agent may be the one asking."""
    from beyin_v3 import effective_visibility
    from beyin_v3_hygiene import sensitive_source
    database = Path(state) / 'memory.sqlite3'
    found: dict[str, dict] = {}
    if database.is_symlink() or not database.is_file():
        return found
    today = date.today().isoformat()
    db = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
    try:
        rows = db.execute('SELECT payload FROM records').fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        db.close()
    for (payload,) in rows:
        try:
            record = json.loads(payload)
        except ValueError:
            continue
        name = record.get('project') if isinstance(record, dict) else None
        if not isinstance(name, str) or not name.strip() or not key_of(name):
            continue
        source = str(record.get('source') or '')
        if effective_visibility(record) == 'private' or sensitive_source(source) or record.get('trust') == 'untrusted':
            continue
        name = ' '.join(name.split())[:80]
        one = found.setdefault(key_of(name), {'adlar': {}, 'notlar': [], 'acik': [], 'biten': 0, 'geciken': 0, 'son': None, 'repo': None, 'ev': False})
        one['adlar'][name] = one['adlar'].get(name, 0) + 1
        day = _day(record.get('updated_at')) or _day(record.get('created_at'))
        if day and day <= today and day > (one['son'] or ''):
            one['son'] = day
        parts = source.split('/')
        # Its own place among the vault's projects: projects/Stok/…, 🏰 300-Projects/Stok/….
        home = len(parts) > 2 and any(re.search(r'(projects|projeler)$', fold(part)) for part in parts[:-2])
        one['ev'] = one['ev'] or home
        text = str(record.get('text') or '')
        for owner, repo in REPO.findall(text[:20_000]):
            repo = re.sub(r'\.git$|\.+$', '', repo)
            if not one['repo'] and key_of(repo) == key_of(name):
                one['repo'] = f'{owner}/{repo}'
        title = ' '.join(str(record.get('title') or Path(source).stem).split())[:200]
        if record.get('kind') == 'task':
            status = record.get('status')
            if status in ('active', 'waiting', 'open', None):
                due = _day(record.get('due_at'))
                one['acik'].append({'baslik': title, 'bekliyor': status == 'waiting', 'tarih': due, 'kaynak': source,
                                    'sonraki': ' '.join(str(record.get('next_action') or '').split())[:200]})
                one['geciken'] += bool(due and due < today)
            elif status == 'done':
                one['biten'] += 1
        else:
            one['notlar'].append({'baslik': title, 'kaynak': source, 'ev': home})
    return found


# --- what this computer has ---------------------------------------------------------------------------------------

def roots(state: Path) -> list[str]:
    said = _read_json(Path(state) / ROOTS_FILE).get('klasorler')
    return [one for one in said if isinstance(one, str) and one][:ROOTS_MOST] if isinstance(said, list) else []


def set_root(state: Path, folder, on: bool) -> list[str]:
    path = Path(folder).expanduser()
    path = Path(os.path.abspath(path))
    known = roots(state)
    same = [one for one in known if os.path.normcase(one) == os.path.normcase(str(path))]
    if on:
        if not path.is_dir():
            raise ProjectError(f'Klasör yok: {path}')
        if not same:
            if len(known) >= ROOTS_MOST:
                raise ProjectError(f'En çok {ROOTS_MOST} klasör eklenebilir.')
            known.append(str(path))
    elif not same:
        raise ProjectError(f'Bu klasör listede yok: {path}')
    else:
        known = [one for one in known if one not in same]
    _write_json(Path(state) / ROOTS_FILE, {'schema': 1, 'klasorler': known})
    return known


def _is_project(folder: Path) -> bool:
    # A `.git` that is a file is a second working copy or a submodule of a project met elsewhere.
    return (folder / '.git').is_dir() or (not (folder / '.git').exists() and any((folder / name).is_file() for name in ('YOL-HARITASI.md', 'ROADMAP.md')))


def folders(vault: Path, chosen: list[str]) -> list[Path]:
    """The projects in the chosen folders: the folder itself, what is in it, and one level more."""
    vault, found = Path(vault).resolve(), []

    def inside(folder: Path) -> list[Path]:
        try:
            with os.scandir(folder) as entries:
                names = sorted(entry.name for entry in entries if entry.is_dir(follow_symlinks=False) and not entry.name.startswith(('.', '$'))
                               and entry.name.casefold() not in SKIP - {'packages', 'tools', 'src', 'docs', 'test', 'tests', 'mac', 'temp', 'tmp', 'assets'})
        except OSError:
            return []
        return [folder / name for name in names[:FOLDERS_MOST]]

    def take(folder: Path) -> bool:
        try:
            if folder.resolve() == vault or not _is_project(folder):
                return False
        except OSError:
            return False
        if folder not in found:
            found.append(folder)
        return True

    for root in chosen:
        root = Path(root)
        if take(root):
            continue
        for child in inside(root):
            if not take(child) and child.resolve() != vault:
                for grandchild in inside(child):
                    take(grandchild)
    return found[:FOLDERS_MOST]


def remote_of(folder: Path) -> str | None:
    """The GitHub repository a folder was cloned from, from its own config file; git is not run for it."""
    try:
        with open(folder / '.git' / 'config', encoding='utf-8', errors='replace') as handle:
            text = handle.read(200_000)
    except OSError:
        return None
    section, seen = '', {}
    for line in text.splitlines():
        head = re.match(r'\s*\[remote "([^"]+)"\]', line)
        if head or line.lstrip().startswith('['):
            section = head.group(1) if head else ''
            continue
        url = re.match(r'\s*url\s*=\s*(\S+)', line)
        where = REPO.search(re.sub(r'//[^/@]*@', '//', url.group(1))) if section and url else None
        if where:
            seen.setdefault(section, f"{where.group(1)}/{re.sub(r'[.]git$', '', where.group(2))}")
    return seen.get('origin') or next(iter(seen.values()), None)


def last_commit(folder: Path) -> str | None:
    if not (folder / '.git').is_dir():
        # A folder without git has no commits; when its plan was last written is what is known of it.
        file = find_plan(folder)
        try:
            return date.fromtimestamp(file.stat().st_mtime).isoformat() if file else None
        except (OSError, ValueError, OverflowError):
            return None
    from beyin_v3_esitle import Git
    code, out, _ = Git(folder)('-c', 'log.showSignature=false', 'log', '-1', '--format=%cI', timeout=GIT_SN)
    try:
        return datetime.fromisoformat(out.strip().replace('Z', '+00:00')).astimezone().date().isoformat() if not code and out.strip() else None
    except ValueError:
        return None


def version_in(text: str) -> str | None:
    found = VERSION.search(text)
    return found.group(1) if found else None


def built(folder: Path) -> list[dict]:
    """The newest program of each kind built in the project's folder. Only folders that builders write to are looked in,
    within a bounded time: a project's folder can hold a hundred thousand files."""
    until, seen = time.monotonic() + BUILD_SN, 0
    best: dict[str, tuple] = {}
    stack = [(Path(folder), 0, False)]
    while stack and seen < BUILD_ENTRIES and time.monotonic() < until:
        where, depth, inside = stack.pop()
        try:
            entries = list(os.scandir(where))
        except OSError:
            continue
        seen += len(entries)
        for entry in entries:
            low = entry.name.casefold()
            try:
                if entry.is_dir(follow_symlinks=False):
                    out = low in OUT
                    # Outside a builder's folder only the way to one is walked: desktop/dist, android/app/build.
                    if low not in SKIP and not low.startswith('.') and depth < (9 if inside or out else 4):
                        stack.append((Path(entry.path), depth + 1, inside or out))
                    continue
                stem, suffix = os.path.splitext(entry.name)
                kind = KIND.get(suffix.casefold())
                if not kind or not (inside or depth == 0) or HELPERS.match(stem) or not entry.is_file(follow_symlinks=False):
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if info.st_size < 10_000:
                continue
            # Of files of one day an installer is what is handed on; then the newer one.
            when = datetime.fromtimestamp(info.st_mtime)
            rank = (when.date(), bool(re.search(r'(?i)setup|install|kurulum', stem) or suffix.casefold() == '.msi'), info.st_mtime)
            if kind not in best or rank > best[kind][0]:
                best[kind] = (rank, {'tur': kind, 'yer': 'bilgisayar', 'ad': entry.name[:200], 'surum': version_in(stem), 'tarih': when.date().isoformat(),
                                     'boyut': info.st_size, 'yol': entry.path})
    return [one for _, one in best.values()]


# --- what GitHub says ---------------------------------------------------------------------------------------------

class _GithubOnly(urllib.request.HTTPRedirectHandler):
    max_redirections = 2

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith('https://api.github.com/'):
            raise urllib.error.HTTPError(newurl, 502, 'redirected away', headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _token() -> str:
    token = os.environ.get('CORTEX_GIT_TOKEN', '').strip()
    return token if re.fullmatch(r'[\x21-\x7e]{1,500}', token) else ''


def _get(path: str):
    """GitHub's answer, or an error word: 'yok' (private, or not there), 'sinir' (asked too often), 'ag'."""
    token = _token()
    answer = _ask(path, token) if token else 'yok'
    # What the sign-in may not see (the app is not on that repository, or lacks that permission) anybody may, if it is public.
    return _ask(path, '') if answer == 'yok' else answer


def _ask(path: str, token: str):
    request = urllib.request.Request('https://api.github.com/' + path, headers={
        'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'cortex-projeler',
        **({'Authorization': 'Bearer ' + token} if token else {})})
    try:
        with urllib.request.build_opener(_GithubOnly()).open(request, timeout=HTTP_SN) as response:
            raw = response.read(HTTP_MOST + 1)
        return json.loads(raw) if len(raw) <= HTTP_MOST else 'ag'
    except urllib.error.HTTPError as error:
        with error:
            # 403 is GitHub's word both for "not yours to see" and for "asked too often"; its counter tells them apart.
            spent = str(error.headers.get('X-RateLimit-Remaining') or '') == '0' or error.headers.get('Retry-After')
            return 'sinir' if error.code == 429 or (error.code == 403 and spent) else 'yok' if error.code in (401, 403, 404, 451) else 'ag'
    except (OSError, ValueError, RecursionError):
        return 'ag'


def _local_day(stamp) -> str | None:
    try:
        return datetime.fromisoformat(str(stamp).replace('Z', '+00:00')).astimezone().date().isoformat()
    except ValueError:
        return None


def _entries(answer, field=None) -> list[dict]:
    if field:
        answer = answer.get(field) if isinstance(answer, dict) else None
    return [one for one in answer if isinstance(one, dict)] if isinstance(answer, list) else []


def releases_of(repo: str, answer) -> tuple[dict | None, list[dict]]:
    """(the release people have, its files by kind). A draft is nobody's yet; one marked as a trial is said so."""
    ready = [one for one in _entries(answer) if one.get('draft') is False and isinstance(one.get('tag_name'), str)]
    ready.sort(key=lambda one: str(one.get('published_at') or ''), reverse=True)
    pick = next((one for one in ready if not one.get('prerelease')), ready[0] if ready else None)
    if not pick:
        return None, []
    tag = pick['tag_name'][:80]
    files, page = {}, f'https://github.com/{repo}/releases/'
    for asset in _entries(pick, 'assets'):
        name, link = str(asset.get('name') or ''), str(asset.get('browser_download_url') or '')
        stem, suffix = os.path.splitext(name)
        kind = KIND.get(suffix.casefold())
        if not kind or HELPERS.match(stem) or not link.startswith(page + 'download/') or asset.get('state') not in (None, 'uploaded'):
            continue
        one = {'tur': kind, 'yer': 'yayin', 'ad': name[:200], 'surum': version_in(tag) or version_in(stem), 'tarih': _local_day(pick.get('published_at')),
               'boyut': asset.get('size') if type(asset.get('size')) is int else None, 'link': link}
        # What the file has to be, for an app that installs it: GitHub's own digest, and its number for a private repository.
        digest = re.fullmatch(r'sha256:([0-9a-f]{64})', str(asset.get('digest') or ''))
        if digest and type(asset.get('id')) is int:
            one.update(ozet=digest[1], kimlik=asset['id'])
        # Of several files of a kind the installer comes first, and the phone's common one.
        better = bool(re.search(r'(?i)setup|install|universal|arm64|x64', stem))
        if kind not in files or (better and not files[kind][0]):
            files[kind] = (better, one)
    release = {'surum': tag, 'tarih': _local_day(pick.get('published_at')), 'deneme': bool(pick.get('prerelease')), 'link': page}
    return release, [one for _, one in files.values()]


def builds_of(repo: str, answer, branch: str) -> list[dict]:
    """The newest build of each kind that GitHub still keeps: the main branch's, or another branch's when it is newer."""
    best: dict[tuple, dict] = {}
    for one in _entries(answer, 'artifacts'):
        run = one.get('workflow_run') if isinstance(one.get('workflow_run'), dict) else {}
        # A stranger's pull request builds in the project's name too: a program of theirs is not the person's.
        if one.get('expired') is not False or run.get('head_repository_id') is None or run.get('head_repository_id') != run.get('repository_id'):
            continue
        size, name = one.get('size_in_bytes'), str(one.get('name') or '')
        words = re.sub(r'[_.\-]+', ' ', name.casefold())
        kind = next((kind for kind, pattern in ARTIFACT_KIND if re.search(pattern, words)), None)
        if not kind or type(size) is not int or size < BUILD_LEAST or type(one.get('id')) is not int or type(run.get('id')) is not int:
            continue
        side = str(run.get('head_branch') or '')[:120]
        entry = {'tur': kind, 'yer': 'derleme', 'ad': name[:200], 'surum': version_in(name), 'tarih': _local_day(one.get('created_at')), 'boyut': size,
                 'link': f"https://github.com/{repo}/actions/runs/{run['id']}/artifacts/{one['id']}", 'biter': _local_day(one.get('expires_at')),
                 'dal': None if side == branch else side, '_an': str(one.get('created_at') or '')}
        place = (kind, side == branch)
        if place not in best or entry['_an'] > best[place]['_an']:
            best[place] = entry
    kept = []
    for kind in KIND_NAME:
        main, other = best.get((kind, True)), best.get((kind, False))
        kept += [one for one in (main, other if other and (not main or other['_an'] > main['_an']) else None) if one]
    for one in kept:
        del one['_an']
    return kept


def checks_of(repo: str, answer) -> dict | None:
    """How the main branch's newest commit did. A job that was stopped, or never got a machine, says nothing of the
    code: GitHub calls the whole run failed for it, and a project is not broken because no Mac was free."""
    runs = _entries(answer, 'check_runs')
    if not runs:
        return None
    ends = [one.get('conclusion') for one in runs]
    how = ('kirik' if any(end in ('failure', 'timed_out', 'startup_failure') for end in ends) else
           'suruyor' if any(one.get('status') != 'completed' for one in runs) else 'gecti' if 'success' in ends else 'yarim')
    broken = [' '.join(str(one.get('name') or '').split())[:80] for one in runs if one.get('conclusion') in ('failure', 'timed_out', 'startup_failure')]
    return {'durum': how, 'kirik': broken[:5], 'tarih': max((day for day in (_local_day(one.get('completed_at')) for one in runs) if day), default=None),
            'link': f'https://github.com/{repo}/actions'}


def ask_github(state: Path, repo: str, now: float | None = None) -> dict:
    """What a repository has to give: its release, its builds, its checks and open pull requests."""
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}', repo or ''):
        raise ProjectError('GitHub reposunun adı "sahip/repo" biçiminde olmalı.')
    now = time.time() if now is None else now
    path = Path(state) / CACHE_FILE
    cache = _read_json(path)
    held = cache.get(repo.casefold()) if isinstance(cache.get(repo.casefold()), dict) else None
    signed = bool(_token())
    # "Private" said before the person signed in is asked again with the sign-in.
    if held and 0 <= now - (held.get('an') if type(held.get('an')) in (int, float) else 0) < CACHE_SN and not (
            signed and held.get('durum') == 'yok' and not held.get('girisli')):
        return held
    about = _get('repos/' + repo)
    if isinstance(about, str):
        if about != 'yok' and held:
            return {**held, 'eski': True}  # not reached now: what it said last, and that it is not today's
        result = {'an': now, 'durum': about, **({'girisli': True} if signed else {})}
    else:
        branch = str(about.get('default_branch') or 'main')
        with ThreadPoolExecutor(4) as pool:
            released, artifacts, checks, pulls = pool.map(_get, (
                f'repos/{repo}/releases?per_page=10', f'repos/{repo}/actions/artifacts?per_page=100',
                f'repos/{repo}/commits/{urllib.parse.quote(branch, safe="")}/check-runs?per_page=100', f'repos/{repo}/pulls?state=open&per_page=100'))
        release, files = releases_of(repo, released)
        waiting = _entries(pulls)
        result = {'an': now, 'durum': 'tamam', 'repo': repo, 'gizli': about.get('private') is True, 'son': _local_day(about.get('pushed_at')), 'arsiv': about.get('archived') is True,
                  'yayin': release, 'ciktilar': files + builds_of(repo, artifacts, branch),
                  'testler': checks_of(repo, checks),
                  'pr': {'acik': len(waiting), 'bot': sum(isinstance(one.get('user'), dict) and one['user'].get('type') == 'Bot' for one in waiting),
                         'link': f'https://github.com/{repo}/pulls'} if isinstance(pulls, list) else None,
                  'eksik': sorted({one for one in (released, artifacts, checks, pulls) if isinstance(one, str)})}
    # A part the sign-in may not see is no reason to ask everything again.
    if result['durum'] in ('tamam', 'yok') and not set(result.get('eksik') or ()) - {'yok'}:
        kept = {name: one for name, one in cache.items() if isinstance(one, dict) and 0 <= now - (one.get('an') or 0) < 30 * 86_400}
        try:
            _write_json(path, {**kept, repo.casefold(): result})
        except OSError:
            pass  # asked again next time
    return result


# --- put together -------------------------------------------------------------------------------------------------

def choices(vault: Path) -> dict[str, dict]:
    said = _read_json(Path(vault) / CHOICE_FILE).get('projeler')
    return {key: one for key, one in said.items() if isinstance(one, dict) and one.get('durum') in CHOICES} if isinstance(said, dict) else {}


def choose(vault: Path, name: str, status: str) -> None:
    path = Path(vault) / CHOICE_FILE
    if path.exists() and not _read_json(path):
        raise ProjectError(f'{CHOICE_FILE} okunamıyor. Üzerine yazılmadı; dosyayı düzelt ya da sil.')
    data = _read_json(path)
    said = data.get('projeler') if isinstance(data.get('projeler'), dict) else {}
    if status == 'kendi':
        said.pop(key_of(name), None)
    else:
        said[key_of(name)] = {'ad': name, 'durum': status, 'tarih': date.today().isoformat()}
    _write_json(path, {**data, 'schema': 1, 'projeler': dict(sorted(said.items()))})


def _age(day: str | None, today: date) -> int | None:
    return (today - date.fromisoformat(day)).days if day else None


def gather(vault: Path, state: Path, today: date | None = None) -> list[dict]:
    """Every project with what this computer knows of it, the liveliest first. GitHub is not asked."""
    vault, state, today = Path(vault).resolve(), Path(state), today or date.today()
    noted, said = from_vault(vault, state), choices(vault)
    places = folders(vault, roots(state))
    with ThreadPoolExecutor(8) as pool:
        days = list(pool.map(last_commit, places))
        plans = list(pool.map(_plan_or_none, places))
        rules = list(pool.map(rule_state, places))
    local: dict[str, dict] = {}
    for folder, day, plan, rule in zip(places, days, plans, rules):
        repo = remote_of(folder)
        name = repo.split('/')[1] if repo else folder.name
        if key_of(name) not in noted and key_of(folder.name) in noted:
            name = folder.name  # the vault calls it by its folder's name, not its repository's
        one = {'klasor': str(folder), 'son': day, 'plan': plan, 'kural': rule, 'repo': repo, 'ad': name}
        same = local.get(key_of(name))
        if not same or (day or '') > (same['son'] or ''):  # the same project cloned twice: the one worked on last
            local[key_of(name)] = one
    mine = own_accounts([(one['repo'], key in noted) for key, one in local.items() if one['repo']]
                        + [(one['repo'], one['ev']) for key, one in noted.items() if one['repo'] and key not in local])
    found = []
    for key in {*noted, *local}:
        note, place = noted.get(key), local.get(key)
        # One stray note does not make a project; a folder of its own, a task or a few notes do.
        if not place and not (note['ev'] or note['acik'] or note['biten'] or len(note['notlar']) >= NOTES_ENOUGH):
            continue
        name = max(note['adlar'], key=lambda one: (note['adlar'][one], one)) if note else place['ad']
        repo = (place and place['repo']) or (note and note['repo']) or None
        others = bool(repo) and repo.split('/')[0].casefold() not in mine
        plan = place['plan'] if place else None
        day = max(filter(None, (note and note['son'], place and place['son'])), default=None)
        age, open_tasks = _age(day, today), len(note['acik']) if note else 0
        if plan and plan.get('durum'):
            status, source = plan['durum'], 'plan'
        elif key in said:
            status, source = said[key]['durum'], 'secim'
        elif others and not open_tasks:
            status, source = 'eski', 'baskasi'
        elif age is not None and age <= SILENT_DAYS:
            status, source = 'suruyor', 'tahmin'
        else:
            status, source = 'sessiz' if age is not None and age <= GONE_DAYS or open_tasks else 'eski', 'tahmin'
        late, why = note['geciken'] if note else 0, []
        if status == 'suruyor':
            if plan and 'eskimis' in plan['uyarilar']:
                why.append('plan_eskimis')
            if plan and any(item['durum'] not in ('bitti', 'birakildi') for item in plan['sorunlar']):
                why.append('acik_sorun')
            if late:
                why.append('geciken')
        found.append({'ad': name, 'anahtar': key, 'repo': repo, 'klasor': place['klasor'] if place else None, 'kural': place['kural'] if place else '',
                      'yabanci': others, 'durum': status, 'durum_kaynak': source, 'son': day, 'gun': age, 'dikkat': why,
                      'plan': plan and {part: plan[part] for part in ('dosya', 'hedef', 'biten', 'toplam', 'yuzde', 'siradaki', 'bekleyenler', 'commit_gecti', 'uyarilar')},
                      'gorev': {'acik': open_tasks, 'bekleyen': sum(one['bekliyor'] for one in note['acik']) if note else 0, 'geciken': late,
                                'biten': note['biten'] if note else 0}, 'not': len(note['notlar']) if note else 0})
    order = {'suruyor': 0, 'bekliyor': 1, 'sessiz': 2, 'eski': 3, 'bitti': 4, 'birakildi': 5}
    found.sort(key=lambda one: (order[one['durum']], one['gun'] if one['gun'] is not None else 99_999, one['ad'].casefold()))
    return found


def own_accounts(projects: list[tuple[str, bool]]) -> set[str]:
    """The GitHub accounts that are the person's, out of (repository, named in the vault): the one most of the repositories
    are under, and any other with several. Someone who clones a library to read it did not start a project."""
    count: dict[str, int] = {}
    for repo, noted in projects:
        owner = repo.split('/')[0].casefold()
        count[owner] = count.get(owner, 0) + (2 if noted else 1)
    most = max(count.values(), default=0)
    return {owner for owner, times in count.items() if times == most or times >= 4}


def _plan_or_none(folder: Path) -> dict | None:
    try:
        return read_plan(folder)
    except (PlanError, OSError):
        return None


def pick(projects: list[dict], name: str) -> dict:
    """The project a person means: its name however spelled, or the one name that holds what was typed."""
    key = key_of(name.split('/')[-1])
    same = [one for one in projects if one['anahtar'] == key]
    near = same or [one for one in projects if key and one['anahtar'].startswith(key)] or [one for one in projects if len(key) > 2 and key in one['anahtar']]
    if len(near) == 1:
        return near[0]
    if near:
        raise ProjectError(f'"{name}" birden çok projeye uyuyor: ' + ', '.join(one['ad'] for one in near[:8]))
    raise ProjectError(f'"{name}" adında bir proje bulunamadı.')


def detail(vault: Path, state: Path, name: str, github: bool = False) -> dict:
    """One project whole: its plan, tasks and notes, and every built file it has, the newest of each kind first."""
    one = pick(gather(vault, state), name)
    note = from_vault(Path(vault).resolve(), state).get(one['anahtar'])
    files = built(Path(one['klasor'])) if one['klasor'] else []
    said = ask_github(state, one['repo']) if github and one['repo'] else None
    files += (said or {}).get('ciktilar') or []
    rank = {'yayin': 0, 'derleme': 1, 'bilgisayar': 2}
    files.sort(key=lambda file: (list(KIND_NAME).index(file['tur']), rank[file['yer']]))
    notes = sorted(note['notlar'], key=lambda found: (not found['ev'], found['baslik'].casefold())) if note else []
    plan = _plan_or_none(Path(one['klasor'])) if one['klasor'] else None
    plan = plan and without_secrets(plan, state)
    if said:
        said = {part: value for part, value in said.items() if part not in ('ciktilar', 'an')}
    return {**one, 'plan': plan, 'gorevler': note['acik'] if note else [], 'notlar': [{'baslik': n['baslik'], 'kaynak': n['kaynak']} for n in notes[:60]],
            'ciktilar': files, 'github': said}


# --- said to a person ---------------------------------------------------------------------------------------------

STATUS = {**CHOICES, 'sessiz': 'sessiz', 'eski': 'eski'}


def _size(size) -> str:
    return f'{size / 1_000_000:.0f} MB' if size and size >= 1_000_000 else ''


def human_list(projects: list[dict], everything: bool) -> str:
    shown = projects if everything else [one for one in projects if one['durum'] in ('suruyor', 'bekliyor', 'sessiz')]
    lines = []
    for one in shown:
        parts = [one['ad'], STATUS[one['durum']]]
        if one['plan'] and one['plan']['yuzde'] is not None:
            parts.append(f"{one['plan']['biten']}/{one['plan']['toplam']} (%{one['plan']['yuzde']})")
        if one['gorev']['acik']:
            parts.append(f"{one['gorev']['acik']} açık görev")
        if one['gun'] is not None:
            parts.append('bugün' if one['gun'] <= 0 else f"{one['gun']} gün önce")
        lines.append(' · '.join(parts))
    hidden = len(projects) - len(shown)
    if hidden:
        lines.append(f'(+{hidden} eski ya da bitmiş proje; hepsi için --hepsi)')
    return '\n'.join(lines) or 'Henüz proje yok. Projelerinin durduğu klasörü ekle: beyin.py projeler klasor ekle "KLASÖR"'


def human_one(one: dict) -> str:
    lines = [f"{one['ad']} · {STATUS[one['durum']]}" + (f" · son hareket {one['son']}" if one['son'] else '')]
    if one['plan']:
        lines.append(brief(one['plan']))
        lines.extend(plan_told(one['plan']))
    places = {'yayin': 'yayında', 'derleme': 'son derleme', 'bilgisayar': 'bu bilgisayarda'}
    for file in one['ciktilar']:
        parts = [places[file['yer']], file.get('surum') or '', file.get('tarih') or '', _size(file.get('boyut'))]
        if file.get('dal'):
            parts.append(f"{file['dal']} dalından")
        lines.append(f"{KIND_NAME[file['tur']]}: " + ' · '.join(part for part in parts if part) + f"\n  {file.get('link') or file['yol']}"
                     + ('  (GitHub girişi ister)' if file['yer'] == 'derleme' else ''))
    said = one['github']
    if not one['ciktilar']:
        lines.append('Kurulum dosyası bulunamadı.')
    if said and said['durum'] == 'yok':
        lines.append('GitHub: repo özel ya da yok, yayınları okunamadı.')
    elif said and said['durum'] != 'tamam':
        lines.append('GitHub: ' + ('saatlik soru sınırı doldu, biraz sonra dene.' if said['durum'] == 'sinir' else 'ulaşılamadı.'))
    elif said and said.get('testler'):
        how = {'gecti': 'geçti', 'kirik': 'KIRIK (' + ', '.join(said['testler']['kirik']) + ')', 'suruyor': 'koşuyor', 'yarim': 'yarım kaldı'}
        lines.append('GitHub: testler ' + how[said['testler']['durum']] + (f", {said['pr']['acik']} açık PR" if said.get('pr') else ''))
    for task in one['gorevler'][:8]:
        lines.append(f"Görev: {task['baslik']}" + (f" ({task['tarih']})" if task['tarih'] else ''))
    return '\n'.join(lines)


COMMANDS = ('liste', 'goster', 'klasor', 'durum')


def main(argv=None, vault=None, state=None) -> int:
    parser = argparse.ArgumentParser(prog='beyin.py projeler', description='Projelerin tek yerde: ilerleme, son exe ve APK, bekleyen işler. Bir projeyi görmek için adını yaz.')
    parser.add_argument('--json', action='store_true', help='Sonucu tek satır JSON yaz')
    sub = parser.add_subparsers(dest='command', required=True)
    every = sub.add_parser('liste', help='Süren, bekleyen ve sessiz projeler')
    every.add_argument('--hepsi', action='store_true', help='Biten ve eski projeler de')
    show = sub.add_parser('goster', help='Tek proje: planı, son exe/APK, görevleri')
    show.add_argument('ad')
    show.add_argument('--github', action='store_true', help='Yayınları ve son derlemeyi GitHub\'a sor (herkese açık repolar)')
    place = sub.add_parser('klasor', help='Projelerinin durduğu klasörler (bu bilgisayarda)')
    place.add_argument('ne', nargs='?', choices=('liste', 'ekle', 'cikar'), default='liste')
    place.add_argument('yol', nargs='?')
    state_of = sub.add_parser('durum', help='Projenin durumunu söyle: sürüyor, bekliyor, bitti, bırakıldı')
    state_of.add_argument('ad')
    state_of.add_argument('deger', choices=(*CHOICES, 'kendi'), help='kendi: seçimi kaldır, Cortex kendisi anlasın')
    for one in (every, show, place, state_of):
        one.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    words = list(sys.argv[1:] if argv is None else argv)
    first = next((word for word in words if not word.startswith('-')), None)
    if first not in COMMANDS and not {'-h', '--help'} & set(words) and not any('--help'.startswith(word) and len(word) > 2 for word in words):
        words = (['goster'] if first else ['liste']) + words
    args = parser.parse_args(words)
    if vault is None or state is None:
        raise SystemExit('Kasa bilinmiyor; beyin.py projeler ile çalıştırın.')
    vault, state = Path(vault).resolve(), Path(state)
    try:
        if args.command == 'liste':
            projects = gather(vault, state)
            result, text = {'ok': True, 'projeler': projects, 'klasorler': roots(state)}, human_list(projects, args.hepsi)
        elif args.command == 'goster':
            one = detail(vault, state, args.ad, args.github)
            result, text = {'ok': True, 'proje': one}, human_one(one)
        elif args.command == 'klasor':
            if args.ne != 'liste' and not args.yol:
                raise ProjectError('Klasörün yolunu yaz.')
            known = roots(state) if args.ne == 'liste' else set_root(state, args.yol, args.ne == 'ekle')
            result, text = {'ok': True, 'klasorler': known}, '\n'.join(known) or 'Henüz klasör eklenmedi.'
        else:
            one = pick(gather(vault, state), args.ad)
            if one['durum_kaynak'] == 'plan':
                raise ProjectError(f"{one['ad']} projesinin durumunu {one['plan']['dosya']} söylüyor. \"Durum:\" satırını orada değiştir.")
            choose(vault, one['ad'], args.deger)
            result, text = {'ok': True, 'ad': one['ad'], 'durum': args.deger}, f"{one['ad']}: {CHOICES.get(args.deger, 'kendisi anlayacak')}"
    except (ProjectError, OSError) as error:
        said = str(error) if isinstance(error, ProjectError) else f'Dosya açılamadı: {error.strerror or type(error).__name__}'
        # As every command of the engine refuses: one line of JSON on stderr, where the desktop app reads it.
        print(json.dumps({'error': type(error).__name__, 'message': said}) if args.json else said, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False) if args.json else text, flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
