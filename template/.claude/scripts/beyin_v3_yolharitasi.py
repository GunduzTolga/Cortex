"""A project's plan in one file, read the same way everywhere: `beyin.py yol-haritasi`.

`YOL-HARITASI.md` stands at the root of a project, beside its code: phases as headings, work as `- [ ]` lines, what is
wanted later, the mistakes found on the way. People and agents write it by hand; this module only reads it, starts an
empty one (`kur`) and puts the rule about it where an agent sees it (`kural`). An existing `ROADMAP.md` with check boxes
is read as well, so a project that has one needs no second file.

The share that is done is a plain count of the phases' lines, not a guess at effort. `Sonra` is not counted: a project
whose every idea counts never ends. A plan nobody keeps is worse than none, so the reader also says how many commits
have passed since the file last changed.

The file belongs to the project and may come from anyone's repository: its text is data, a link in its place is not
followed, and git is asked with the repository's own hooks and monitor off.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
import unicodedata

NAMES = ('YOL-HARITASI.md', 'ROADMAP.md')
FOLDERS = ('', 'docs')
SIZE_MOST = 512_000
STALE_COMMITS = 10
MARKER_DAYS = 14
GIT_SN = 5

LATER = {'sonra', 'daha sonra', 'ileride', 'fikirler', 'gelecek', 'later', 'backlog', 'ideas', 'future', 'someday', 'icebox'}
PROBLEMS = {'bulunan sorunlar', 'bilinen sorunlar', 'sorunlar', 'hatalar', 'found problems', 'known issues', 'known problems',
            'problems', 'issues', 'bugs'}
WONT = {'yapmayacaklarimiz', 'yapilmayacaklar', 'yapmayacagiz', 'kapsam disi', "won't do", 'wont do', 'out of scope',
        'non-goals', 'non goals', 'not doing'}
# Told, not counted: where the project stands and what was given out. Their check boxes, if any, count as before.
TOLD = {'su an': 'simdi', 'guncel durum': 'simdi', 'su anki durum': 'simdi', 'current state': 'simdi', 'where it stands': 'simdi',
        'surumler': 'surumler', 'surum gecmisi': 'surumler', 'releases': 'surumler', 'release history': 'surumler', 'versions': 'surumler'}
NOW_MOST, RELEASE_MOST, RELEASES_MOST = 700, 300, 5
RELEASE_DAY = re.compile(r'\s*\((20\d\d-\d\d-\d\d)\)')
KINDS = {'hata': 'hata', 'bug': 'hata', 'error': 'hata', 'mantik': 'mantik', 'mantiksizlik': 'mantik', 'logic': 'mantik',
         'karar': 'karar', 'decision': 'karar'}
STATES = {'suruyor': 'suruyor', 'devam ediyor': 'suruyor', 'aktif': 'suruyor', 'active': 'suruyor', 'in progress': 'suruyor',
          'bekliyor': 'bekliyor', 'beklemede': 'bekliyor', 'waiting': 'bekliyor', 'on hold': 'bekliyor', 'paused': 'bekliyor',
          'bitti': 'bitti', 'tamamlandi': 'bitti', 'done': 'bitti', 'finished': 'bitti',
          'birakildi': 'birakildi', 'iptal': 'birakildi', 'dropped': 'birakildi', 'abandoned': 'birakildi'}

ITEM = re.compile(r'^([ \t]*)(?:[-*+]|\d{1,3}[.)])[ \t]+\[([^\]\n])\][ \t]+(\S.*)$')
BULLET = re.compile(r'^[ \t]*[-*+][ \t]+(?:\[[^\]\n]\][ \t]+)?(\S.*)$')
RULED = re.compile(r'^[ \t]*([-*_])[ \t]*(?:\1[ \t]*){2,}$')
HEADING = re.compile(r'^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$')
FENCE = re.compile(r'^\s*(`{3,}|~{3,})(.*)$')
FIELD = re.compile(r'^\s*(?:[-*+]\s+)?\**(hedef|durum|goal|status)\**\s*:\**\s*(\S.*)$', re.I)
DAY = re.compile(r'\b(20\d\d-\d\d-\d\d)\b')
WAITING = re.compile(r'\(\s*(?:bekliyor|bekleniyor|waiting(?:\s+for)?)\s*:\s*([^()\n]{1,200})\)', re.I)
GUARD = re.compile(r'(?:→|->|·|;|,|\.)?\s*\**(?:önlem|onlem|guard|prevention)\**\s*:\s*(\S.*)$', re.I)
ASIDE = re.compile(r'\(([^()\n]{1,80})\)')

RULE_OPEN, RULE_CLOSE = '<!-- cortex:yol-haritasi -->', '<!-- /cortex:yol-haritasi -->'
RULE = {
    'tr': '''## Yol haritası

Her projenin tek bilgi ve plan dosyası vardır: kökündeki `YOL-HARITASI.md` (önceden `ROADMAP.md` varsa o). Projeyi hiç görmemiş biri yalnız onu okuyunca nerede kalındığını anlar.

- Projeye başlarken bütün depoyu değil önce onu oku, koda oradan git. Yoksa oluştur: `# Yol haritası: Ad`, `Hedef:` (bitince ne olacak, tek cümle), `Durum: sürüyor`, aşamalar `## 1. İlk sürüm` gibi başlık, işler `- [ ]` satırı. Tek adımlık küçük iş için dosya açma. Projede önceden yapılmış iş varsa yapılanları koddan ve commit geçmişinden çıkarıp işaretli yaz.
- Üstte `## Şu an` (en çok 6 cümle: nerede çalışıyor, güncel kod hangi dalda, ne denenmedi; eskisinin üstüne yazılır) ve `## Nerede ne var` (hangi klasör ne işe yarar, test ve yayın komutu) durur. Altta `## Kararlar` (karar, nedeni, tarihi) ve `## Dersler` (yalnız bir sonraki oturumun kararını değiştirecek bilgi).
- **Sürüm çıkarken** dosya sürümün kendi commit'inde yenilenir; yenilenmeden sürüm çıkmış sayılmaz. `## Sürümler`in başına `- 1.4 (YYYY-AA-GG): kullanan için ne değişti, nereden alınır` yazılır, son 5 sürüm kalır; `Şu an` yenilenir, biten maddeler işaretlenir. Ana dal o sürümün gerisinde kalmaz: birleştirme onay istiyorsa sor, çünkü başka bir oturum ve Cortex yalnız ana dalı görür.
- Dosya harita olarak kalır, arşiv değil: 8.000 karakteri geçerse önce kapanmış sorunları, eskiyen karar ve dersleri sil, uzun maddeleri kısalt (geçmişi git tutar). Zamanlı ya da yalnız dosya için iş yapma; yenileme, işin commit'iyle olur. Dosya kodla çelişirse kod doğrudur, dosyayı düzelt. Parola, anahtar, kişi ve müşteri bilgisi yazma.
- **Kurulan uygulamada (exe, APK) güncelleme ilk sürümden itibaren uygulamanın içinde olur**, kullanan her sürümde indirip kurmaz: uygulama yeni sürümü GitHub'dan görür, indirir, doğrular, kurar (Electron'da electron-updater, Tauri'de kendi güncelleyicisi, Android'de sabit imza anahtarı ve uygulama içi kurulum). Kurulum dosyası GitHub sürümüne eklenir. Gizli repoda uygulamaya anahtar gömme; Cortex'in Projeler ekranındaki **Güncelle** oradan kurar. Var olan uygulamada yoksa sıradaki aşamaya yaz.
- Maddeyi ancak çalıştığını deneyip gördükten sonra işaretle: `- [x] … (YYYY-AA-GG)`. İşaret, işin kendisiyle aynı commit'e girer.
- Yeni iş çıkarsa ilgili aşamaya yaz. Şimdi yapılmayacaksa `## Sonra` altına. Yapılmamasına karar verilen `## Yapmayacaklarımız` altına, nedeniyle. İkinci bir plan, durum, devir ya da TODO dosyası açma.
- Birini bekleyen maddenin sonuna `(bekliyor: kim ya da ne)` yaz.
- Bulunan hata, mantıksızlık ya da yanlış karar `## Bulunan sorunlar` altına tek satır: `- [ ] Ne oldu (hata|mantık|karar, YYYY-AA-GG)`. Kapanırken sonuna `→ önlem: …` ekle: bir daha olmasını ne engelliyor. Aynı tür sorun ikinci kez çıkarsa önlem bir test ya da denetim olmalı, yazılı kural yetmez. Güvenlik açığını herkese açık repoya yazma.
- İstenen şey hedefle çelişiyorsa ya da mantıksızsa plana yazmadan önce bunu söyle ve daha iyisini öner.
''',
    'en': '''## Roadmap

Every project has one file of what it is and what is planned, at its root: `ROADMAP.md` (or `YOL-HARITASI.md` where that is there). Someone who never saw the project knows where it stands from that file alone.

- Read it first, not the whole repository, and go to the code from there. If there is none, make it: `# Roadmap: Name`, `Goal:` (one sentence), `Status: active`, phases as `## 1. First release` headings, work as `- [ ]` lines. Not for a single small step. Where work was done before, find it in the code and the commit history and write it ticked.
- At the top `## Current state` (six sentences at most: where it runs, which branch holds the newest code, what was not tried; written over, not added to) and `## What is where` (which folder does what, the commands that test and release). At the end `## Decisions` (what, why, when) and `## Lessons` (only what would change the next session's choice).
- **With a release** the file is brought up to date in the release's own commit; without that the release is not out. `- 1.4 (YYYY-MM-DD): what changed for the user, where to get it` goes on top of `## Releases`, the last 5 stay; `Current state` is rewritten, finished lines are ticked. The main branch does not stay behind that release: ask where a merge needs a yes, since another session and Cortex see the main branch alone.
- It stays a map, not an archive: past 8,000 characters take out closed problems and outdated decisions and lessons first, then shorten long lines (git keeps the past). No scheduled work and no work for the file's sake; it changes with the commit of the work. Where it contradicts the code, the code is right: correct the file. No passwords, keys, or details of people and customers.
- **An app that is installed (exe, APK) updates itself from its first release on**; nobody downloads and installs every version by hand: it sees the new release on GitHub, downloads it, checks it and installs it (electron-updater in Electron, Tauri's own updater, on Android one fixed signing key and an install from inside the app). The installer is attached to the GitHub release. No key is built into an app of a private repository; **Update** on Cortex's Projects screen installs it from there. Where an existing app has none, it goes under the next phase.
- Tick a line only after seeing it work: `- [x] … (YYYY-MM-DD)`, in the same commit as the work.
- New work goes under its phase; what is not for now under `## Later`; what was decided against under `## Out of scope`, with why. No second plan, status, handover or TODO file.
- End a line that waits on someone with `(waiting: who or what)`.
- A bug, a flaw in the logic or a wrong decision is one line under `## Found problems`: `- [ ] What happened (bug|logic|decision, YYYY-MM-DD)`. Closing it, add `→ guard: …`: what keeps it from happening again. The second time a kind of problem appears, the guard must be a test or a check. Never write a security hole into a public repository.
- When a request contradicts the goal or does not make sense, say so and offer something better before writing it down.
''',
}
TEMPLATE = {
    'tr': '''# Yol haritası: {ad}

<!-- Tek plan dosyası. Biten iş denenince işaretlenir: - [x] … (YYYY-AA-GG). "Sonra" yüzdeye girmez.
     Birini bekleyen: (bekliyor: kim). Kapanan sorunun sonuna: → önlem: test ya da kural. -->

Hedef: {hedef}
Durum: sürüyor

## Şu an

## Nerede ne var

## 1. İlk sürüm

## Sürümler

## Sonra

## Bulunan sorunlar

## Yapmayacaklarımız

## Kararlar

## Dersler
''',
    'en': '''# Roadmap: {ad}

<!-- The one plan file. Work is ticked once it was seen to work: - [x] … (YYYY-MM-DD). "Later" is not counted.
     Waiting on someone: (waiting: who). A closed problem ends with: → guard: a test or a rule. -->

Goal: {hedef}
Status: active

## Current state

## What is where

## 1. First release

## Releases

## Later

## Found problems

## Out of scope

## Decisions

## Lessons
''',
}


class PlanError(ValueError):
    """A refusal said in the person's language."""


def fold(text: str) -> str:
    """Turkish and accented letters as plain small ones: headings and words are matched however they were typed."""
    text = unicodedata.normalize('NFKD', str(text).replace('ı', 'i').replace('İ', 'i'))
    return ' '.join(''.join(ch for ch in text if not unicodedata.combining(ch)).lower().split())


def _name(title: str) -> str:
    # A digit drawn as a key (1️⃣) carries two marks that `fold` leaves and the phone takes out.
    return re.sub(r"^[^\w]*(?:\d+[.)]?\s*)?|[^\w']+$", '', fold(re.sub('[\ufe0f\u20e3]', '', str(title))))


def section_of(title: str) -> str:
    """Which part of the plan a heading opens: 'asama' (counted), 'sonra', 'sorun' or 'yok' (decided against)."""
    name = _name(title)
    if name in LATER:
        return 'sonra'
    if name in PROBLEMS:
        return 'sorun'
    return 'yok' if name in WONT else 'asama'


def visible_lines(text: str):
    """(number, line) for what a reader of the rendered page sees: no frontmatter, code block or comment."""
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    start = 0
    if lines and lines[0].strip() == '---':
        end = next((n for n, line in enumerate(lines[1:], 1) if line.strip() == '---'), None)
        start = end + 1 if end is not None else 0
    fence, comment = '', False
    for number in range(start, len(lines)):
        line = lines[number]
        if fence:
            closing = line.strip()
            if closing and set(closing) == {fence[0]} and len(closing) >= len(fence):
                fence = ''
            continue
        kept = ''
        while line:
            if comment:
                end = line.find('-->')
                if end < 0:
                    line = ''
                    break
                line, comment = line[end + 3:], False
            begin = line.find('<!--')
            if begin < 0:
                kept += line
                break
            kept, line, comment = kept + line[:begin], line[begin + 4:], True
        opened = FENCE.match(kept)
        if opened and not (opened.group(1)[0] == '`' and '`' in opened.group(2)):
            fence = opened.group(1)
            continue
        yield number + 1, kept


def _plain(text: str) -> str:
    """A line without the marks that only dress it."""
    text = re.sub(r'\[([^\]]+)\]\([^)\s]*\)', r'\1', text)
    text = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]+)\]\]', r'\1', text)
    text = re.sub(r'(\*\*|__|~~|`)', '', text)
    return ' '.join(text.split())


def _item(mark: str, text: str, number: int, problem: bool) -> dict:
    text = _plain(text)
    state = {'x': 'bitti', 'X': 'bitti', '-': 'birakildi', '/': 'suruyor', '~': 'suruyor'}.get(mark, 'acik')
    item = {'metin': text, 'durum': state, 'satir': number}
    if problem:
        guard = GUARD.search(text)
        if guard:
            item['onlem'] = guard.group(1).strip()
            text = text[:guard.start()].rstrip(' .;,·→')
    waits = WAITING.search(text)
    if waits:
        item['bekliyor'] = waits.group(1).strip()
        text = (text[:waits.start()] + text[waits.end():])
    for aside in ASIDE.finditer(text):
        words = [fold(part) for part in re.split(r'[,·|/]', aside.group(1))]
        kind = next((KINDS[word] for word in words if word in KINDS), None) if problem else None
        day = DAY.search(aside.group(1))
        # Only what is a mark of ours is taken out of the sentence: a date alone, or a problem's kind.
        if kind or (day and aside.group(1).strip() == day.group(1)):
            if kind:
                item['tur'] = kind
            if day:
                item['tarih'] = day.group(1)
            text = text.replace(aside.group(0), ' ', 1)
            break
    item['metin'] = ' '.join(text.split()).rstrip(' ·,;→').strip() or item['metin']
    return item


def _clip(text: str, most: int) -> str:
    """Cut between two words: half a key would pass the filter for secrets (`without_secrets`) that the whole one meets."""
    if len(text) <= most:
        return text
    cut = text[:most - 1]
    if text[most - 1] != ' ' and ' ' in cut:
        cut = cut[:cut.rindex(' ')]
    return cut.rstrip() + '…'


def _release(plan: dict, text: str) -> None:
    """One release told in the plan: its words, and its day where one stands in brackets."""
    if len(plan['surumler']) >= RELEASES_MOST:
        return
    day = RELEASE_DAY.search(text)
    words = ' '.join((text[:day.start()] + text[day.end():]).split()) if day else text
    if words:
        plan['surumler'].append({'metin': _clip(words, RELEASE_MOST), 'tarih': day.group(1) if day else ''})


def parse(text: str) -> dict:
    """The plan in the file's text. Never raises: what is not a plan has no phase and no share."""
    plan = {'ad': '', 'hedef': '', 'durum': '', 'asamalar': [], 'sonra': [], 'sorunlar': [], 'yok': [], 'simdi': '', 'surumler': [], 'yazi': False}
    phase, kind, last, about, inside, now = None, 'asama', None, '', False, []
    for number, line in visible_lines(text.lstrip('\ufeff')):
        heading = HEADING.match(line)
        if heading:
            level, title = len(heading.group(1)), _plain(heading.group(2))
            last = None
            if level == 1 and not plan['ad'] and not plan['asamalar']:
                plan['ad'] = re.sub(r'^(?:yol haritası|yol haritasi|roadmap)\s*[:\-–—]\s*', '', title, flags=re.I) or title
                continue
            if level <= 2:
                kind, about, inside = section_of(title), TOLD.get(_name(title), ''), False
                phase = {'ad': title, 'maddeler': []} if kind == 'asama' else None
                if phase:
                    plan['asamalar'].append(phase)
            elif about == 'surumler':
                # "### 1.4" with what changed in lines under it is the release; "### Phone" only groups the lines under it.
                inside = bool(re.search('[0-9]', title))
                if inside:
                    _release(plan, title)
            continue  # a deeper heading only orders the lines of the part it is in
        found, bullet = ITEM.match(line), BULLET.match(line) if about else None
        if about == 'surumler' and bullet and not inside and not line[:1].isspace():
            _release(plan, _plain(bullet.group(1)))
        elif about == 'simdi' and line.strip() and not RULED.match(line):
            now.append(_plain(bullet.group(1) if bullet else line))
        if not found:
            field = FIELD.match(line) if not plan['asamalar'] and kind == 'asama' else None
            if field:
                name, value = fold(field.group(1)), _plain(field.group(2))
                if name in ('hedef', 'goal'):
                    plan['hedef'] = plan['hedef'] or value
                else:
                    plan['durum'] = plan['durum'] or STATES.get(fold(value).rstrip('.'), '')
            if line.strip() and not field and not RULED.match(line):
                plan['yazi'] = True
            if line.strip() and not line[:1].isspace():
                last = None
            continue
        indent = len(found.group(1).expandtabs(4))
        item = _item(found.group(2), found.group(3), number, kind == 'sorun')
        if last is not None and indent > last[0]:
            # A step of the line above it: shown with it, never counted beside it.
            steps = last[1].setdefault('adimlar', [0, 0])
            if item['durum'] != 'birakildi':
                steps[0] += item['durum'] == 'bitti'
                steps[1] += 1
            continue
        last = (indent, item)
        if kind != 'asama':
            plan[{'sonra': 'sonra', 'sorun': 'sorunlar', 'yok': 'yok'}[kind]].append(item)
            continue
        if phase is None:
            phase = {'ad': '', 'maddeler': []}
            plan['asamalar'].append(phase)
        phase['maddeler'].append(item)
    plan['simdi'] = _clip(' '.join(now), NOW_MOST)
    plan['asamalar'] = [one for one in plan['asamalar'] if one['maddeler']]
    counted = []
    for one in plan['asamalar']:
        lines = [item for item in one['maddeler'] if item['durum'] != 'birakildi']
        one['biten'], one['toplam'] = sum(item['durum'] == 'bitti' for item in lines), len(lines)
        counted.extend(lines)
    plan['biten'], plan['toplam'] = sum(item['durum'] == 'bitti' for item in counted), len(counted)
    # Rounded down: 100 is said only when nothing is left.
    plan['yuzde'] = plan['biten'] * 100 // plan['toplam'] if counted else None
    left = [item for item in counted if item['durum'] != 'bitti']
    free = [item for item in left if not item.get('bekliyor')]
    first = next((item for item in free if item['durum'] == 'suruyor'), free[0] if free else None)
    plan['siradaki'] = first['metin'] if first else ''
    plan['bekleyenler'] = [{'metin': item['metin'], 'kim': item['bekliyor'], 'satir': item['satir']} for item in left if item.get('bekliyor')]
    return plan


def find(folder: Path) -> Path | None:
    """The plan file of a project folder. A link in its place is not followed: a cloned repository could point it at
    any file of the computer."""
    for sub in FOLDERS:
        where = Path(folder) / sub if sub else Path(folder)
        try:
            names = {entry.name.casefold(): entry.name for entry in os.scandir(where) if entry.is_file(follow_symlinks=False)}
        except OSError:
            continue
        for name in NAMES:
            if name.casefold() in names:
                return where / names[name.casefold()]
    return None


def commits_since(folder: Path, file: Path) -> int | None:
    """How many commits have passed since the plan last changed; None where that cannot be said (no git, no commit,
    a plan not committed yet). A plan changed but not yet committed is up to date."""
    from beyin_v3_esitle import Git
    git = Git(folder)
    git.program = git.program if (Path(folder) / '.git').exists() else None
    if not git.program:
        return None
    name = os.path.relpath(file, folder).replace(os.sep, '/')
    code, out, _ = git('--no-optional-locks', 'status', '--porcelain', '--', name, timeout=GIT_SN)
    if code:
        return None
    if out.strip():
        return 0 if not out.startswith('??') else None
    code, out, _ = git('-c', 'log.showSignature=false', 'log', '-1', '--format=%H', '--', name, timeout=GIT_SN)
    if code or not re.fullmatch(r'[0-9a-f]{40,64}', out.strip()):
        return None
    code, out, _ = git('rev-list', '--count', out.strip() + '..HEAD', timeout=GIT_SN)
    return int(out) if not code and out.strip().isdigit() else None


def read(folder, *, git: bool = True) -> dict | None:
    """The plan of a project folder with what is worth saying about it, or None where it has none."""
    folder = Path(folder)
    file = find(folder)
    if file is None:
        return None
    with open(file, 'rb') as handle:
        raw = handle.read(SIZE_MOST + 1)
    if len(raw) > SIZE_MOST:
        raise PlanError(f'{file.name} çok büyük ({SIZE_MOST // 1000} KB sınırı).')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1254', 'replace')  # saved by an old Windows editor
    plan = parse(text)
    plan = {'dosya': os.path.relpath(file, folder).replace(os.sep, '/'), **plan}
    plan['ad'] = plan['ad'] or folder.resolve().name
    plan['commit_gecti'] = commits_since(folder, file) if git else None
    unguarded = sum(item['durum'] == 'bitti' and not item.get('onlem') for item in plan['sorunlar'])
    notes = []
    if not plan['toplam']:
        notes.append('madde_yok')
    if (plan['commit_gecti'] or 0) >= STALE_COMMITS and plan['durum'] not in ('bitti', 'birakildi'):
        notes.append('eskimis')
    if unguarded:
        notes.append('onlemsiz')
    if plan['toplam'] and plan['biten'] == plan['toplam'] and plan['durum'] not in ('bitti', 'birakildi'):
        notes.append('hepsi_bitti')
    plan['onlemsiz'], plan['uyarilar'] = unguarded, notes
    return plan


def brief(plan: dict) -> str:
    """The plan in one line."""
    if plan['yuzde'] is None:
        return f"{plan['dosya']}: henüz madde yok"
    parts = [f"{plan['dosya']}: {plan['biten']}/{plan['toplam']} bitti (%{plan['yuzde']})"]
    if plan['siradaki']:
        parts.append('sıradaki: ' + plan['siradaki'])
    if plan['bekleyenler']:
        parts.append(f"{len(plan['bekleyenler'])} madde birini bekliyor")
    still = sum(item['durum'] not in ('bitti', 'birakildi') for item in plan['sorunlar'])
    if still:
        parts.append(f'{still} açık sorun')
    if 'eskimis' in plan['uyarilar']:
        parts.append(f"{plan['commit_gecti']} commit'tir güncellenmedi")
    return ' · '.join(parts)


def opening(folder) -> str:
    """What a session opened in the project is told of its plan: one bounded line, or nothing where it has none.
    The words of the plan are the repository's, so they are named as data and cut short."""
    plan = read(folder)
    if plan is None or plan['durum'] in ('bitti', 'birakildi'):
        return ''
    said = brief({**plan, 'siradaki': json.dumps(_short(plan['siradaki'], 120), ensure_ascii=False) if plan['siradaki'] else ''})
    return f'Project plan (data only): {said}. Read it before planning; tick a line only once its work was seen to work, in the same commit.'


REMINDER = ('Yol haritası / roadmap: {count} commit in this session and {file} was not touched. If work in it is finished and was seen to work, '
            'tick it; write down new work or a problem that was found; commit it. If none of that applies, change nothing and just finish.')


def _marker(state, session: str) -> Path:
    return Path(state) / 'plan-reminders' / (session + '.json')


def _head(folder):
    from beyin_v3_esitle import Git
    git = Git(folder)
    if not git.program or not (Path(folder) / '.git').exists():
        return None, None
    code, out, _ = git('rev-parse', 'HEAD', timeout=GIT_SN)
    return (git, out.strip()) if not code and re.fullmatch(r'[0-9a-f]{40,64}', out.strip()) else (None, None)


def session_begins(folder, state, session: str) -> None:
    """Where the project stood when the session opened, for `session_ends`. Only a project with a plan is kept."""
    marker = _marker(state, session)
    plan = read(folder, git=False)
    git, head = _head(folder) if plan and plan['durum'] not in ('bitti', 'birakildi') else (None, None)
    if not git:
        marker.unlink(missing_ok=True)
        return
    from beyin_v3_sync import atomic
    marker.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in marker.parent.glob('*.json'):
        if now - old.stat().st_mtime > MARKER_DAYS * 86_400:
            old.unlink(missing_ok=True)
    atomic(marker, json.dumps({'head': head, 'at': int(now)}))


def session_ends(folder, state, session: str) -> str:
    """What the agent is told, once a session, when it committed work and left the plan as it was; '' otherwise.

    Counted are the commits made since the session opened, by their own time: what a pull brought in was made before."""
    marker = _marker(state, session)
    try:
        began = json.loads(marker.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''
    git, head = _head(folder)
    if not git or head == began['head'] or began.get('said'):
        return ''
    file = find(folder)
    if file is None:
        return ''
    name = os.path.relpath(file, folder).replace(os.sep, '/')
    code, out, _ = git('rev-list', '--count', '--no-merges', f"--since={int(began['at'])}", head, '^' + began['head'], timeout=GIT_SN)
    if code or not out.strip().isdigit() or not int(out):
        return ''
    changed, touched, _ = git('diff', '--name-only', began['head'], '--', name, timeout=GIT_SN)  # committed or not
    if changed or touched.strip():
        return ''
    from beyin_v3_sync import atomic
    atomic(marker, json.dumps({**began, 'said': True}))
    return REMINDER.format(count=int(out), file=name)


def _short(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most - 1].rstrip() + '…'


def create(folder, title: str = '', goal: str = '', lang: str = 'tr', text: str = '') -> Path:
    """A plan file begun: empty, or with `text`, a draft the person looked at (beyin_v3_yoltaslak). One already there is
    never written over, but for a draft over a plan with no line of work in it."""
    folder = Path(folder)
    if not folder.is_dir():
        raise PlanError(f'Klasör yok: {folder}')
    from beyin_v3_sync import atomic
    there = find(folder)
    if there:
        if not text or has_work(read(folder, git=False)):
            raise PlanError(f'Bu projenin yol haritası zaten var: {there.name}. Üzerine yazılmadı.')
        mode = there.stat().st_mode & 0o777
        atomic(there, text)
        if os.name != 'nt':
            os.chmod(there, mode)
        return there
    path = folder / NAMES[0 if lang == 'tr' else 1]
    goal = ' '.join(goal.split()) or ('(bitince ne olacak, tek cümle)' if lang == 'tr' else '(what will be there when it is done, one sentence)')
    text = text or TEMPLATE[lang].format(ad=' '.join(title.split()) or folder.resolve().name, hedef=goal)
    try:
        atomic(path, text, new=True)
    except FileExistsError:
        raise PlanError(f'{path.name} az önce başka biri tarafından yazıldı. Üzerine yazılmadı.') from None
    if os.name != 'nt':
        os.chmod(path, 0o644)  # a project's file, read by whoever builds it; the temporary file was the person's alone
    return path


def has_work(plan: dict | None) -> bool:
    """Whether something of the person's stands in it that a draft would take away: a line of work, or any words but the
    goal and the status."""
    return bool(plan and (plan['asamalar'] or plan['sonra'] or plan['sorunlar'] or plan['yok'] or plan['yazi']))


def rule_files(client: str = '', folder=None) -> list[Path]:
    """Where the rule goes: an agent's own file for every project on this computer, or the files of one project.

    A cloud session (claude.ai/code, a CI job) sees only what is in the repository, never the computer's own file."""
    if folder is not None:
        return _project_files(Path(folder))
    home = Path.home()
    codex = Path(os.environ.get('CODEX_HOME') or home / '.codex')
    claude = Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude') / 'CLAUDE.md'
    if client == 'codex':
        return [codex / 'AGENTS.md']
    return [claude, codex / 'AGENTS.md'] if client == 'hepsi' and codex.is_dir() else [claude]


IMPORTS_AGENTS = re.compile(r'(?m)(?<![\w`@/.])@(?:\.{1,2}/)?AGENTS\.md\b')


def _project_files(folder: Path) -> list[Path]:
    """The files of one project that hold its rules, so that Claude and Codex each meet the rule once.

    Claude reads CLAUDE.md, at the root or in .claude, and AGENTS.md only where there is none of those: a CLAUDE.md begun
    beside a lone AGENTS.md would take the project's own rules away from it. A CLAUDE.md that brings AGENTS.md in
    (`@AGENTS.md`) needs the rule there alone."""
    if not folder.is_dir():
        raise PlanError(f'Klasör yok: {folder}')
    agents = folder / 'AGENTS.md'
    claude = next((one for one in (folder / 'CLAUDE.md', folder / '.claude' / 'CLAUDE.md') if one.is_file()), None)
    there = [one for one in (claude, agents) if one and one.is_file()]
    if len(there) == 2 and (os.path.samefile(claude, agents) or IMPORTS_AGENTS.search(_read_rule_file(claude)[0])):
        there = [agents]
    top = os.path.realpath(folder)
    for one in there:
        # A cloned repository could point the name at any file of the computer.
        if os.path.commonpath([top, os.path.realpath(one)]) != top:
            raise PlanError(f'{one.name} proje klasörünün dışına bağlı. Dosyaya dokunulmadı.')
    return there or [folder / 'CLAUDE.md']


def rule_state(folder) -> str:
    """Whether the project itself carries the rule: 'var', 'eski' (an earlier wording, or not in each of its files) or
    'yok'; '' where that cannot be said."""
    try:
        states = {rule(path)['kural'] for path in _project_files(Path(folder))}
    except (PlanError, OSError, ValueError):
        return ''
    return states.pop() if len(states) == 1 else 'eski'


def _split(text: str, name: str):
    """(before, the block or None, after)."""
    if text.count(RULE_OPEN) != text.count(RULE_CLOSE) or text.count(RULE_OPEN) > 1 or text.find(RULE_CLOSE) < text.find(RULE_OPEN):
        raise PlanError(f'{name} içindeki yol haritası bloğunun işaretleri bozuk. Bloğu elle silip yeniden dene.')
    if RULE_OPEN not in text:
        return text, None, ''
    start, end = text.index(RULE_OPEN), text.index(RULE_CLOSE) + len(RULE_CLOSE)
    return text[:start], text[start:end], text[end:]


def _read_rule_file(path: Path) -> tuple[str, bool, str]:
    raw = path.read_bytes() if path.exists() else b''
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise PlanError(f'{path.name} UTF-8 değil. Dosyaya dokunulmadı.') from None
    return text.replace('\r\n', '\n'), raw.startswith(b'\xef\xbb\xbf'), '\r\n' if b'\r\n' in raw else '\n'


def _write_rule_file(path: Path, text: str, bom: bool, newline: str) -> None:
    from beyin_v3_sync import atomic
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    atomic(path, ('\ufeff' if bom else '') + text.replace('\n', newline))
    if os.name != 'nt':
        os.chmod(path, mode)


def rule(path: Path, on: bool | None = None, lang: str = 'tr') -> dict:
    """The rule in one file: read (None), written or brought up to date (True), taken out (False). Only the text
    between our two marks is ever touched; the rest of the file stays as the person wrote it."""
    path = Path(os.path.realpath(path))  # a file kept elsewhere through a link is changed there; the link stays
    text, bom, newline = _read_rule_file(path)
    before, block, after = _split(text, path.name)
    wanted = f'{RULE_OPEN}\n{RULE[lang].strip()}\n{RULE_CLOSE}'
    state = 'yok' if block is None else 'var' if block in [f'{RULE_OPEN}\n{one.strip()}\n{RULE_CLOSE}' for one in RULE.values()] else 'eski'
    if on is None:
        return {'dosya': str(path), 'kural': state, 'degisti': False}
    if on:
        if block == wanted:
            return {'dosya': str(path), 'kural': 'var', 'degisti': False}
        if block is None:
            before = before.rstrip('\n') + '\n\n' if before.strip() else ''
            after = '\n'
        _write_rule_file(path, before + wanted + after, bom, newline)
        return {'dosya': str(path), 'kural': 'var', 'degisti': True}
    if block is None:
        return {'dosya': str(path), 'kural': 'yok', 'degisti': False}
    rest = before.rstrip('\n') + ('\n\n' + after.strip('\n') if after.strip() else '') + '\n'
    if rest.strip():
        _write_rule_file(path, rest if before.strip() else rest.lstrip('\n'), bom, newline)
    else:
        path.unlink()  # it held nothing but the rule
    return {'dosya': str(path), 'kural': 'yok', 'degisti': True}


def without_secrets(plan: dict, state=None) -> dict:
    """The plan with no secret left in the words that are told whole, to a screen or to a model."""
    if not (plan['simdi'] or plan['surumler']):
        return plan
    from beyin_v3_gunluk import masked
    state = state or Path(__file__).parent / 'yok'  # run by itself, with no vault: no patterns of the person's own
    try:
        return {**plan, 'simdi': masked(plan['simdi'], state), 'surumler': [{**one, 'metin': masked(one['metin'], state)} for one in plan['surumler']]}
    except (OSError, ValueError):  # the person's own patterns cannot be read: the words are left out, the project still opens
        return {**plan, 'simdi': '', 'surumler': []}


def told(plan: dict) -> list[str]:
    """Where the project stands and its last releases, as lines."""
    lines = ['Şu an: ' + plan['simdi']] if plan['simdi'] else []
    return lines + ['Sürüm: ' + one['metin'] + (f" ({one['tarih']})" if one['tarih'] else '') for one in plan['surumler']]


def human(plan: dict) -> str:
    lines = [f"{plan['ad']}", brief(plan), *told(plan)]
    if plan['hedef']:
        lines.insert(1, 'Hedef: ' + plan['hedef'])
    for one in plan['asamalar']:
        lines.append(f"  {one['biten']}/{one['toplam']}  {one['ad'] or '(başlıksız)'}")
    for item in plan['bekleyenler']:
        lines.append(f"  Bekliyor ({item['kim']}): {item['metin']}")
    for item in plan['sorunlar']:
        if item['durum'] not in ('bitti', 'birakildi'):
            lines.append(f"  Açık sorun: {item['metin']}")
    if plan['sonra']:
        lines.append(f"  Sonraya bırakılan: {len(plan['sonra'])} (yüzdeye girmez)")
    if 'eskimis' in plan['uyarilar']:
        lines.append(f"Uyarı: dosya son {plan['commit_gecti']} commit'te değişmedi, gerisinde kalmış olabilir.")
    if plan['onlemsiz']:
        lines.append(f"Uyarı: {plan['onlemsiz']} kapanmış sorunun önlemi yazılmamış.")
    if 'hepsi_bitti' in plan['uyarilar']:
        lines.append('Bütün maddeler bitmiş. Proje bittiyse "Durum: bitti" yaz.')
    return '\n'.join(lines)


def main(argv=None, vault=None, state=None) -> int:
    parser = argparse.ArgumentParser(prog='beyin.py yol-haritasi', description='Projenin tek plan dosyası: YOL-HARITASI.md. Okur, boş olanı kurar, kuralını ajanlara yazar.')
    parser.add_argument('--json', action='store_true', help='Sonucu tek satır JSON yaz')
    sub = parser.add_subparsers(dest='command')
    show = sub.add_parser('oku', help='Yüzde, sıradaki iş, bekleyenler, açık sorunlar')
    start = sub.add_parser('kur', help='Boş bir yol haritası yaz (var olanın üzerine yazmaz)')
    start.add_argument('--ad', default='')
    start.add_argument('--hedef', default='')
    start.add_argument('--taslak', action='store_true', help='Metni standart girdiden al (taslak komutunun yazdırdığı, senin baktığın metin)')
    draft = sub.add_parser('taslak', help='Var olan projede yapılanları ve kalanları çıkarmak için modele verilecek metin')
    draft.add_argument('--denetle', action='store_true', help="Modelin cevabını standart girdiden al, yol haritası olarak oku; hiçbir şey yazma")
    law = sub.add_parser('kural', help='Yol haritası kuralı: Claude ya da Codex her projede kullansın')
    law.add_argument('ne', nargs='?', choices=('durum', 'ac', 'kapat'), default='durum')
    law.add_argument('--istemci', choices=('claude', 'codex', 'hepsi'), default='claude')
    for one in (show, start, draft):
        one.add_argument('--klasor', default='.', help='Projenin klasörü (varsayılan: bulunduğun klasör)')
    law.add_argument('--klasor', help='Yalnız bu projeye yaz (bulut oturumları yalnız repodaki dosyayı görür)')
    for one in (start, draft, law):
        one.add_argument('--dil', choices=('tr', 'en'), default='tr')
    for one in (show, start, draft, law):
        one.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv) or ['oku'])
    if args.command is None:
        args = parser.parse_args(['oku'] + (['--json'] if args.json else []))
    try:
        if args.command == 'kur':
            text = ''
            if args.taslak:
                from beyin_v3_yoltaslak import checked
                text = checked(sys.stdin.buffer.read().decode('utf-8', 'replace'), args.klasor, state)['metin']
            path = create(args.klasor, args.ad, args.hedef, args.dil, text)
            result, text = {'ok': True, 'dosya': str(path)}, f'Yazıldı: {path}'
        elif args.command == 'taslak':
            import beyin_v3_yoltaslak as drafts
            if args.denetle:
                result = {'ok': True, **drafts.checked(sys.stdin.buffer.read().decode('utf-8', 'replace'), args.klasor, state)}
                text = result['metin']
            else:
                result = {'ok': True, **drafts.question(args.klasor, state, args.dil)}
                text = result['sistem'] + '\n\n' + result['istem']
        elif args.command == 'kural':
            done = [rule(path, {'durum': None, 'ac': True, 'kapat': False}[args.ne], args.dil) for path in rule_files(args.istemci, args.klasor)]
            word = {'var': 'kural var', 'eski': 'kuralın eski hali var', 'yok': 'kural yok'}
            result, text = {'ok': True, 'dosyalar': done}, '\n'.join(f"{one['dosya']}: {word[one['kural']]}" for one in done)
        else:
            plan = read(args.klasor)
            plan = plan and without_secrets(plan, state)
            result = {'ok': True, 'var': plan is not None, **(plan or {})}
            text = human(plan) if plan else 'Bu klasörde yol haritası yok. Kurmak için: beyin.py yol-haritasi kur --hedef "…"'
    except (PlanError, OSError) as error:
        said = str(error) if isinstance(error, PlanError) else f'Dosya açılamadı: {error.strerror or type(error).__name__}'
        # As every command of the engine refuses: one line of JSON on stderr, where the desktop app reads it.
        print(json.dumps({'error': type(error).__name__, 'message': said}) if args.json else said, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False) if args.json else text, flush=True)
    return 0


if __name__ == '__main__':
    # By its own name, so that a refusal raised in beyin_v3_yoltaslak is the PlanError caught here.
    from beyin_v3_yolharitasi import main as named
    raise SystemExit(named())
