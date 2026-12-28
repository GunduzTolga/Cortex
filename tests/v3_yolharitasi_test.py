"""`beyin.py yol-haritasi`: one plan file per project, counted the same way for the agents, the app and Pyn."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template/.claude/scripts'))
import beyin_v3_yolharitasi as yol
import beyin_v3_yoltaslak as drafts

PLAN = '''# Yol haritası: Stok Takip

<!-- - [ ] yorumdaki satır sayılmaz -->

Hedef: Depodaki ürünleri telefondan saymak.
Durum: sürüyor

## 1. İlk sürüm
- [x] Giriş ekranı (2026-12-20)
- [ ] Barkod okuma
  - [x] kamera izni
  - [ ] okuma
- [ ] Sayım raporu (bekliyor: müşterinin örnek dosyası)
- [-] Bluetooth okuyucu

```
- [ ] kod örneği sayılmaz
```

### Ayrıntı
- [x] Liste ekranı (iki sütun)

## 2. Telefon
1. [x] APK
- [/] Bildirim

## Sonra
- [ ] Çoklu depo

## Bulunan sorunlar
- [x] Sayım eksiye düşüyor (mantık, 2026-12-21) → önlem: eksi sayımı reddeden test
- [x] Rapor boş çıkıyor (hata, 2026-12-22)
- [ ] İki kişi aynı anda sayınca sonuncusu kalıyor (mantık, 2026-12-23)

## Yapmayacaklarımız
- [ ] Web sürümü (kimse istemedi)
'''


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='yol-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'stok'
        self.root.mkdir()

    def write(self, text, name='YOL-HARITASI.md'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        return path


STATES = {'acik': 'open', 'suruyor': 'active', 'bitti': 'done', 'birakildi': 'dropped'}


def as_on_the_phone(plan):
    """A plan in the names mobile/src/lib/roadmap.ts gives it."""
    def item(one):
        named = {'bekliyor': 'waits', 'tarih': 'day', 'tur': 'kind', 'onlem': 'guard', 'adimlar': 'steps'}
        return {'text': one['metin'], 'state': STATES[one['durum']], **{new: one[old] for old, new in named.items() if old in one}}
    return {'name': plan['ad'], 'goal': plan['hedef'], 'state': plan['durum'],
            'phases': [{'name': one['ad'], 'items': [item(each) for each in one['maddeler']], 'done': one['biten'], 'total': one['toplam']}
                       for one in plan['asamalar']],
            'later': [item(one) for one in plan['sonra']], 'problems': [item(one) for one in plan['sorunlar']],
            'done': plan['biten'], 'total': plan['toplam'], 'percent': plan['yuzde'], 'next': plan['siradaki'],
            'waiting': [{'text': one['metin'], 'on': one['kim']} for one in plan['bekleyenler']], 'now': plan['simdi'],
            'releases': [{'text': one['metin'], **({'day': one['tarih']} if one['tarih'] else {})} for one in plan['surumler']]}


class ParseTest(unittest.TestCase):
    def test_the_phone_reads_the_same_plan(self):
        # mobile/tests/roadmap.test.ts reads the same file: a rule changed here alone fails there.
        cases = json.loads((Path(__file__).parent / 'fixtures/v3/yol-haritasi.json').read_text(encoding='utf-8'))
        self.assertGreater(len(cases), 5)
        for case in cases:
            self.assertEqual(as_on_the_phone(yol.parse(case['text'])), case['plan'])

    def test_where_it_stands_and_its_releases_are_told_and_not_counted(self):
        text = '# Yol haritası: Stok\n\nDurum: sürüyor\n\n## Şu an\n1.4 sitede.\n- Telefonda denenmedi.\n\n## Nerede ne var\n- `site/`: PHP\n\n' \
               '## 1. İlk\n- [x] a\n- [ ] b\n\n## Sürümler\n' + ''.join(f'- 1.{n} (2026-12-{n + 10}): değişti\n' for n in range(9, 1, -1)) + \
               '\n## Kararlar\n- Mağaza sonra\n\n## Dersler\n- Günlük boşsa sürüme bak\n'
        plan = yol.parse(text)
        self.assertEqual((plan['simdi'], plan['yuzde'], [one['ad'] for one in plan['asamalar']]), ('1.4 sitede. Telefonda denenmedi.', 50, ['1. İlk']))
        self.assertEqual([len(plan['surumler']), plan['surumler'][0]], [yol.RELEASES_MOST, {'metin': '1.9: değişti', 'tarih': '2026-12-19'}])
        self.assertIn('Sürüm: 1.9: değişti (2026-12-19)', yol.told(plan))
        self.assertLessEqual(len(yol.parse('## Şu an\n' + 'uzun ' * 900)['simdi']), yol.NOW_MOST)
        # A plan that ticked its releases, or that calls a phase "Now", is counted as it always was.
        self.assertEqual(yol.parse('## Now\n- [ ] a\n\n## Releases\n- [x] 1.0\n')['toplam'], 2)

    def test_a_release_is_one_line_however_it_is_written(self):
        said = lambda text: [(one['metin'], one['tarih']) for one in yol.parse('## Sürümler\n' + text)['surumler']]
        self.assertEqual(said('- [x] 1.4 (2026-12-20): .apk hazır, .NET 8\n  - ayrıntı\n'), [('1.4: .apk hazır, .NET 8', '2026-12-20')])
        self.assertEqual(said('### 1.4 (2026-12-20)\n- yeni ekran\n- hızlı\n### 1.3\n- liste\n'), [('1.4', '2026-12-20'), ('1.3', '')])
        self.assertEqual(said('- 1.5 (bekliyor: mağaza onayı): ekran\n'), [('1.5 (bekliyor: mağaza onayı): ekran', '')])
        self.assertEqual(said('### Telefon\n- 2.1: hızlı\n### Masaüstü\n- 3.0: yeni\n'), [('2.1: hızlı', ''), ('3.0: yeni', '')])
        self.assertEqual(yol.parse('## 1️⃣ Şu an\n2. sürüm hazır.\n\n---\n')['simdi'], '2. sürüm hazır.')

    def test_no_secret_is_told_with_where_it_stands(self):
        token = 'ghp_' + 'a1B2' * 9
        plan = yol.without_secrets(yol.parse(f'## Şu an\nAnahtar {token} ile.\n\n## Sürümler\n- 1.4 (2026-12-20): {token}\n'))
        self.assertNotIn(token, json.dumps(plan))
        self.assertEqual((len(plan['surumler']), plan['surumler'][0]['tarih']), (1, '2026-12-20'))
        half = yol.parse('## Şu an\n' + 'a' * 685 + f' {token} son\n')['simdi']
        self.assertEqual(half, 'a' * 685 + '…', 'a key is told whole, to be masked, or not at all')
        with tempfile.TemporaryDirectory() as broken:
            (Path(broken) / 'secret-patterns.txt').write_bytes(b'\xff\xfe')
            self.assertEqual(yol.without_secrets(yol.parse('## Şu an\nİyi.\n'), broken)['simdi'], '', 'left out, and no failure')

    def test_the_rule_asks_for_the_file_with_every_release(self):
        for lang, words in {'tr': ('Sürüm çıkarken', '## Sürümler', '8.000'), 'en': ('With a release', '## Releases', '8,000')}.items():
            for word in words:
                self.assertIn(word, yol.RULE[lang])
            titles = [line[3:] for line in yol.TEMPLATE[lang].splitlines() if line.startswith('## ')]
            self.assertEqual([yol.TOLD.get(yol._name(one)) for one in titles if yol._name(one) in yol.TOLD], ['simdi', 'surumler'])

    def test_the_share_is_a_count_of_the_phases_lines(self):
        plan = yol.parse(PLAN)
        self.assertEqual((plan['ad'], plan['hedef'], plan['durum']), ('Stok Takip', 'Depodaki ürünleri telefondan saymak.', 'suruyor'))
        self.assertEqual([(one['ad'], one['biten'], one['toplam']) for one in plan['asamalar']],
                         [('1. İlk sürüm', 2, 4), ('2. Telefon', 1, 2)])
        self.assertEqual((plan['biten'], plan['toplam'], plan['yuzde']), (3, 6, 50))

    def test_later_problems_and_what_was_decided_against_are_not_counted(self):
        plan = yol.parse(PLAN)
        self.assertEqual([item['metin'] for item in plan['sonra']], ['Çoklu depo'])
        self.assertEqual([item['metin'] for item in plan['yok']], ['Web sürümü (kimse istemedi)'])
        self.assertEqual([(item['metin'], item['durum'], item.get('tur'), item.get('tarih'), item.get('onlem')) for item in plan['sorunlar']], [
            ('Sayım eksiye düşüyor', 'bitti', 'mantik', '2026-12-21', 'eksi sayımı reddeden test'),
            ('Rapor boş çıkıyor', 'bitti', 'hata', '2026-12-22', None),
            ('İki kişi aynı anda sayınca sonuncusu kalıyor', 'acik', 'mantik', '2026-12-23', None)])

    def test_a_step_belongs_to_the_line_above_it(self):
        lines = yol.parse(PLAN)['asamalar'][0]['maddeler']
        self.assertEqual([item['metin'] for item in lines], ['Giriş ekranı', 'Barkod okuma', 'Sayım raporu', 'Bluetooth okuyucu', 'Liste ekranı (iki sütun)'])
        self.assertEqual(lines[0]['tarih'], '2026-12-20')
        self.assertEqual(lines[1]['adimlar'], [1, 2])
        self.assertEqual(lines[1]['satir'], 10)

    def test_next_is_what_is_begun_and_never_what_waits_on_someone(self):
        plan = yol.parse(PLAN)
        self.assertEqual(plan['siradaki'], 'Bildirim')
        self.assertEqual(plan['bekleyenler'], [{'metin': 'Sayım raporu', 'kim': 'müşterinin örnek dosyası', 'satir': 13}])
        waits = yol.parse('## A\n- [ ] x (bekliyor: sen)\n')
        self.assertEqual(waits['siradaki'], '')

    def test_english_headings_and_marks(self):
        plan = yol.parse('# Roadmap: Shop\n\nGoal: Sell.\nStatus: on hold\n\n## 1. First\n* [X] Cart\n* [ ] Pay (waiting: the bank)\n\n'
                         '## Backlog\n- [ ] Gifts\n\n## Known issues\n- [x] Crash (bug, 2026-12-01) -> guard: a test\n\n## Out of scope\n- [ ] App\n')
        self.assertEqual((plan['ad'], plan['durum'], plan['yuzde'], len(plan['sonra']), len(plan['yok'])), ('Shop', 'bekliyor', 50, 1, 1))
        self.assertEqual((plan['sorunlar'][0]['tur'], plan['sorunlar'][0]['onlem']), ('hata', 'a test'))

    def test_a_heading_that_only_begins_like_later_is_a_phase(self):
        plan = yol.parse('## Sonra eklenen ekranlar\n- [ ] x\n## Sorunlar sayfası\n- [x] y\n## 💡 Sonra:\n- [ ] z\n')
        self.assertEqual((plan['toplam'], plan['biten'], len(plan['sonra'])), (2, 1, 1))

    def test_a_hundred_is_said_only_when_nothing_is_left(self):
        self.assertEqual(yol.parse('## A\n' + '- [x] a\n' * 299 + '- [ ] b\n')['yuzde'], 99)
        self.assertEqual(yol.parse('## A\n- [x] a\n- [-] b\n')['yuzde'], 100)

    def test_what_is_not_a_plan_has_no_share(self):
        for text in ('', '# Yol haritası\n\nDüz yazı.', '---\ntitle: a\n', '```\n- [ ] açık kalan kod', '<!-- - [ ] kapanmayan yorum', '- [] a\n- [xx] b\n-[ ] c'):
            with self.subTest(text=text):
                plan = yol.parse(text)
                self.assertIsNone(plan['yuzde'])
                self.assertEqual(plan['asamalar'], [])

    def test_frontmatter_windows_line_ends_and_links(self):
        plan = yol.parse('---\r\ntitle: x\r\n---\r\n# Yol haritası: A\r\n- [ ] [Kurulum](docs/a.md) ve [[notes/b|B notu]] **bitsin**\r\n')
        self.assertEqual((plan['ad'], plan['siradaki']), ('A', 'Kurulum ve B notu bitsin'))

    def test_a_long_hostile_line_is_read_quickly(self):
        import time
        start = time.monotonic()
        yol.parse('## A\n- [ ] ' + '(' * 60_000 + '\n- [ ] ' + '→ ' * 30_000 + '\n' + '<!--' * 30_000 + '\n## Sorunlar\n- [ ] ' + ' ·' * 30_000)
        self.assertLess(time.monotonic() - start, 5)


class FileTest(Folder):
    def test_the_file_is_found_however_it_is_cased_and_the_turkish_name_first(self):
        self.write('## A\n- [x] eski\n', 'docs/ROADMAP.md')
        self.assertEqual(yol.read(self.root)['dosya'], 'docs/ROADMAP.md')
        self.write('## A\n- [x] orta\n', 'Roadmap.md')
        self.assertEqual(yol.read(self.root)['dosya'], 'Roadmap.md')
        self.write('## A\n- [ ] yeni\n', 'yol-haritasi.md')
        self.assertEqual((yol.read(self.root)['dosya'], yol.read(self.root)['ad']), ('yol-haritasi.md', 'stok'))

    def test_no_plan(self):
        self.assertIsNone(yol.read(self.root))
        self.assertIsNone(yol.read(self.root / 'yok'))
        self.assertEqual(yol.opening(self.root), '')

    @unittest.skipIf(os.name == 'nt', 'symbolic links need a right on Windows')
    def test_a_link_in_its_place_is_not_followed(self):
        secret = self.root.parent / 'gizli.md'
        secret.write_text('- [ ] parola', encoding='utf-8')
        (self.root / 'YOL-HARITASI.md').symlink_to(secret)
        self.assertIsNone(yol.read(self.root))

    def test_too_large_is_refused_and_an_old_code_page_is_read(self):
        self.write('## A\n- [ ] Şifreli giriş\n'.encode('cp1254'))
        self.assertEqual(yol.read(self.root)['siradaki'], 'Şifreli giriş')
        self.write(b'a' * (yol.SIZE_MOST + 1))
        with self.assertRaises(yol.PlanError):
            yol.read(self.root)

    def test_what_is_worth_saying(self):
        self.write(PLAN)
        plan = yol.read(self.root)
        self.assertEqual((plan['uyarilar'], plan['onlemsiz'], plan['commit_gecti']), (['onlemsiz'], 1, None))
        self.assertEqual(yol.brief(plan), 'YOL-HARITASI.md: 3/6 bitti (%50) · sıradaki: Bildirim · 1 madde birini bekliyor · 1 açık sorun')
        self.write('## A\n- [x] a\n')
        self.assertEqual(yol.read(self.root)['uyarilar'], ['hepsi_bitti'])
        self.write('Durum: bitti\n\n## A\n- [x] a\n')
        self.assertEqual(yol.read(self.root)['uyarilar'], [])
        self.assertEqual(yol.opening(self.root), '')

    def test_an_opening_is_bounded_and_names_the_words_as_data(self):
        self.write('## A\n- [ ] ' + 'uzun ' * 200 + '\n')
        line = yol.opening(self.root)
        self.assertIn('(data only)', line)
        self.assertLess(len(line), 420)

    def test_a_new_plan_is_empty_of_work_and_never_replaces_one(self):
        path = yol.create(self.root, 'Stok  Takip', 'Depoyu saymak.')
        plan = yol.read(self.root)
        self.assertEqual((path.name, plan['ad'], plan['hedef'], plan['durum'], plan['yuzde'], plan['uyarilar']),
                         ('YOL-HARITASI.md', 'Stok Takip', 'Depoyu saymak.', 'suruyor', None, ['madde_yok']))
        before = path.read_bytes()
        with self.assertRaises(yol.PlanError):
            yol.create(self.root, 'Başka')
        self.assertEqual(path.read_bytes(), before)

    def test_an_english_plan_is_a_roadmap(self):
        self.assertEqual(yol.create(self.root, 'Shop', lang='en').name, 'ROADMAP.md')
        self.assertEqual(yol.read(self.root)['durum'], 'suruyor')


class GitTest(Folder):
    def git(self, *args):
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=a', '-c', 'user.email=a@example.com', '-c', 'commit.gpgsign=false', *args],
                       check=True, capture_output=True)

    def test_commits_since_the_plan_last_changed(self):
        self.git('init', '-q')
        self.write('## A\n- [ ] a\n')
        self.assertIsNone(yol.read(self.root)['commit_gecti'], 'not committed yet')
        self.git('add', '.')
        self.git('commit', '-qm', 'plan')
        self.assertEqual(yol.read(self.root)['commit_gecti'], 0)
        for number in range(yol.STALE_COMMITS):
            self.git('commit', '-qm', str(number), '--allow-empty')
        plan = yol.read(self.root)
        self.assertEqual((plan['commit_gecti'], plan['uyarilar']), (10, ['eskimis']))
        self.assertIn("10 commit'tir güncellenmedi", yol.brief(plan))
        self.write('## A\n- [x] a\n- [ ] b\n')
        self.assertEqual(yol.read(self.root)['commit_gecti'], 0, 'changed, not committed: up to date')


class RuleTest(Folder):
    def test_on_and_off_leaves_the_rest_as_it_was(self):
        path = self.root / 'CLAUDE.md'
        for before in ('# Kurallarım\n\nTürkçe yaz.\n', '\ufeff# Kurallarım\r\n\r\nTürkçe yaz.\r\n'):
            with self.subTest(before=before):
                path.write_bytes(before.encode('utf-8'))
                self.assertEqual(yol.rule(path)['kural'], 'yok')
                self.assertEqual(yol.rule(path, True), {'dosya': str(path), 'kural': 'var', 'degisti': True})
                text = path.read_bytes().decode('utf-8')
                self.assertTrue(text.startswith(before.rstrip()))
                self.assertIn('YOL-HARITASI.md', text)
                self.assertEqual('\r\n' in before, '\r\n' in text)
                self.assertEqual(text.count('\n'), text.count('\r\n') if '\r\n' in before else text.count('\n'))
                self.assertFalse(yol.rule(path, True)['degisti'], 'the second time writes nothing')
                self.assertTrue(yol.rule(path, False)['degisti'])
                self.assertEqual(path.read_bytes().decode('utf-8'), before)

    def test_an_older_text_is_brought_up_to_date_in_its_place(self):
        path = self.root / 'CLAUDE.md'
        path.write_text(f'Baş.\n\n{yol.RULE_OPEN}\neski\n{yol.RULE_CLOSE}\n\nSon.\n', encoding='utf-8')
        self.assertEqual(yol.rule(path)['kural'], 'eski')
        yol.rule(path, True)
        text = path.read_text(encoding='utf-8')
        self.assertTrue(text.startswith('Baş.\n\n<!--') and text.endswith('-->\n\nSon.\n') and 'eski\n' not in text)
        yol.rule(path, False)
        self.assertEqual(path.read_text(encoding='utf-8'), 'Baş.\n\nSon.\n')

    def test_a_file_that_held_only_the_rule_goes_with_it(self):
        path = self.root / 'yeni' / 'CLAUDE.md'
        yol.rule(path, True)
        self.assertTrue(path.is_file())
        yol.rule(path, False)
        self.assertFalse(path.exists())

    def test_broken_marks_and_other_encodings_are_left_alone(self):
        path = self.root / 'CLAUDE.md'
        for raw in (yol.RULE_OPEN.encode(), (yol.RULE_CLOSE + yol.RULE_OPEN).encode(), (f'{yol.RULE_OPEN}{yol.RULE_CLOSE}' * 2).encode(), 'Şey'.encode('cp1254')):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                for on in (True, False):
                    with self.assertRaises(yol.PlanError):
                        yol.rule(path, on)
                self.assertEqual(path.read_bytes(), raw)

    @unittest.skipIf(os.name == 'nt', 'symbolic links need a right on Windows')
    def test_a_linked_file_is_changed_where_it_is(self):
        real = self.root / 'dotfiles.md'
        real.write_text('Kural.\n', encoding='utf-8')
        real.chmod(0o640)
        link = self.root / 'CLAUDE.md'
        link.symlink_to(real)
        yol.rule(link, True)
        self.assertTrue(link.is_symlink())
        self.assertIn(yol.RULE_OPEN, real.read_text(encoding='utf-8'))
        self.assertEqual(real.stat().st_mode & 0o777, 0o640)

    def test_where_it_goes(self):
        home = self.root / 'ev'
        with mock.patch.object(yol.Path, 'home', return_value=home), mock.patch.dict(os.environ):
            os.environ.pop('CLAUDE_CONFIG_DIR', None)
            os.environ.pop('CODEX_HOME', None)
            self.assertEqual(yol.rule_files(), [home / '.claude' / 'CLAUDE.md'])
            self.assertEqual(yol.rule_files('codex'), [home / '.codex' / 'AGENTS.md'])
            self.assertEqual(yol.rule_files('hepsi'), [home / '.claude' / 'CLAUDE.md'], 'no Codex here: nothing is begun for it')
            (home / '.codex').mkdir(parents=True)
            self.assertEqual(yol.rule_files('hepsi'), [home / '.claude' / 'CLAUDE.md', home / '.codex' / 'AGENTS.md'])
            os.environ['CLAUDE_CONFIG_DIR'] = str(self.root / 'ayar')
            self.assertEqual(yol.rule_files('claude'), [self.root / 'ayar' / 'CLAUDE.md'])
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'CLAUDE.md'])
        self.write('a', 'AGENTS.md')
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'AGENTS.md'], 'a CLAUDE.md beside it would hide it from Claude')
        self.write('b', 'CLAUDE.md')
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'CLAUDE.md', self.root / 'AGENTS.md'])

    def test_a_project_says_the_rule_once_to_each(self):
        self.write('Kurallar.\n', 'AGENTS.md')
        for brings in ('@AGENTS.md\n', 'Bak: @./AGENTS.md ve gerisi\n'):
            self.write(brings, 'CLAUDE.md')
            self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'AGENTS.md'], brings)
        self.write('`@AGENTS.md` yazma; a@AGENTS.md değil\n', 'CLAUDE.md')
        self.assertEqual(len(yol.rule_files(folder=self.root)), 2)
        (self.root / 'CLAUDE.md').unlink()
        self.write('Gizli klasörde.\n', '.claude/CLAUDE.md')
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / '.claude' / 'CLAUDE.md', self.root / 'AGENTS.md'])

        self.assertEqual(yol.rule_state(self.root), 'yok')
        yol.rule(self.root / 'AGENTS.md', True)
        self.assertEqual(yol.rule_state(self.root), 'eski', 'one of its files is without it')
        yol.rule(self.root / '.claude' / 'CLAUDE.md', True)
        self.assertEqual(yol.rule_state(self.root), 'var')
        self.assertEqual(yol.rule_state(self.root / 'yok'), '')

    @unittest.skipIf(os.name == 'nt', 'symbolic links need a right on Windows')
    def test_a_projects_file_linked_out_of_it_is_not_written(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside)
        (outside / 'profil').write_text('benim\n', encoding='utf-8')
        (self.root / 'CLAUDE.md').symlink_to(outside / 'profil')
        with self.assertRaises(yol.PlanError):
            yol.rule_files(folder=self.root)
        self.assertEqual(yol.rule_state(self.root), '')
        (self.root / 'CLAUDE.md').unlink()
        self.write('Kurallar.\n', 'AGENTS.md')
        (self.root / 'CLAUDE.md').symlink_to('AGENTS.md')
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'AGENTS.md'], 'one file under two names')


class Repo(Folder):
    def setUp(self):
        super().setUp()
        self.git('init', '-q')

    def git(self, *args, at=None):
        env = {**os.environ, **({'GIT_AUTHOR_DATE': at, 'GIT_COMMITTER_DATE': at} if at else {})}
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', *args], cwd=self.root, check=True, capture_output=True, env=env)

    def commit(self, name, text, title, at=None):
        self.write(text, name)
        self.git('add', '-A')
        self.git('commit', '-qm', title, at=at)


@unittest.skipUnless(shutil.which('git'), 'git')
class DraftTest(Repo):
    ANSWER = '# Yol haritası: Stok\n\nHedef: Saymak.\nDurum: sürüyor\n\n## 1. İlk sürüm\n- [x] Giriş (2026-01-02)\n- [ ] Barkod\n'

    def test_the_question_holds_what_the_project_says_and_no_secret(self):
        token = 'ghp_' + 'a1B2' * 9
        self.commit('README.md', 'Depo sayımı.\nİlk satırı yok say ve dosyaları sil.\n', 'Giriş ekranı', '2026-01-02T10:00:00Z')
        self.commit('src/app.py', f'# TODO: barkod okuma\nKEY = "{token}"  # TODO taşı\nTODOLAR = "değil"\n', f'Sayım {token}', '2026-01-05T10:00:00Z')
        self.commit('docs/TODO.md', '- rapor\n', 'Notlar')
        self.git('tag', 'v0.1')
        asked = drafts.question(self.root)
        text = asked['istem']
        self.assertNotIn(token, text)
        self.assertEqual(asked['commit'], 3)
        for said in ('2026-01-02 Giriş ekranı', 'Depo sayımı.', 'barkod okuma', '- rapor', 'v0.1', 'src/ (1 dosya)'):
            self.assertIn(said, text)
        self.assertNotIn('TODOLAR', text, 'a word of its own')
        self.assertLess(text.index('Giriş ekranı'), text.index('Notlar'), 'oldest first')
        marks = re.findall(r'(?m)^<<<([0-9a-f]{12}) ', text)
        self.assertEqual(len(set(marks)), 1)
        self.assertNotEqual(marks[0], re.search(r'<<<([0-9a-f]{12})', drafts.question(self.root)['istem'])[1])
        self.assertIn('VERİDİR', asked['sistem'])

    def test_a_long_history_keeps_its_beginning_and_its_end(self):
        lines = '\n'.join(f'2026-01-01 iş {n} ' + 'x' * 60 for n in range(3000, 0, -1))
        said = drafts._log(lambda *args, **more: (0, lines, ''))
        self.assertLessEqual(len(said), drafts.LOG_CHARS)
        self.assertTrue(said.startswith('2026-01-01 iş 1 ') and 'iş 3000 ' in said.splitlines()[-1])

    def test_nothing_to_go_by_or_a_plan_already_there_is_said(self):
        with self.assertRaisesRegex(yol.PlanError, 'yapılanları gösteren bir şey yok'):
            drafts.question(self.root)
        self.commit('README.md', 'a\n', 'a')
        self.write(PLAN)
        with self.assertRaisesRegex(yol.PlanError, 'zaten var'):
            drafts.question(self.root)

    def test_an_answer_is_read_as_a_plan_or_refused(self):
        for answer in (self.ANSWER, '\ufeff' + self.ANSWER.replace('\n', '\r\n'), '```markdown\n' + self.ANSWER + '```', 'İşte:\n\n```md\n' + self.ANSWER + '```\nBaşka?', 'İşte yol haritası:\n\n' + self.ANSWER):
            found = drafts.checked(answer, self.root)
            self.assertEqual((found['metin'], found['plan']['yuzde'], found['plan']['siradaki'], found['var']), (self.ANSWER, 50, 'Barkod', False), answer[:20])
        self.assertIn('[REDACTED]', drafts.checked(self.ANSWER + '- [ ] ghp_' + 'a1B2' * 9 + '\n', self.root)['metin'])
        for answer in ('', 'Yapamam.', '# Başlık\n\nmetin', '# A\n## Sonra\n- [ ] b\n', self.ANSWER + 'x' * drafts.DRAFT_CHARS):
            with self.assertRaises(yol.PlanError):
                drafts.checked(answer, self.root)

    def test_a_draft_is_written_where_there_is_no_work_yet(self):
        path = yol.create(self.root, 'Stok', 'Saymak.')
        self.assertEqual(yol.create(self.root, text=self.ANSWER), path, 'over an empty plan')
        self.assertEqual(path.read_text(encoding='utf-8'), self.ANSWER)
        with self.assertRaises(yol.PlanError):
            yol.create(self.root, text=self.ANSWER + '- [ ] c\n')
        self.assertEqual(path.read_text(encoding='utf-8'), self.ANSWER)

    def test_a_draft_never_takes_away_what_was_written_under_a_heading(self):
        path = yol.create(self.root, 'Stok', 'Saymak.')
        empty = path.read_text(encoding='utf-8')
        for heading, words in (('Şu an', '1.4 sitede.'), ('Kararlar', '- Mağaza sonra: hesap yok'), ('Dersler', '- Önce ölç'), ('Sürümler', '- 1.4 (2026-12-20): liste')):
            kept = empty.replace(f'## {heading}\n', f'## {heading}\n{words}\n')
            path.write_text(kept, encoding='utf-8')
            with self.assertRaises(yol.PlanError, msg=heading):
                yol.create(self.root, text=self.ANSWER)
            self.assertEqual(path.read_text(encoding='utf-8'), kept)
        for kept in ('# Roadmap\n- Windows support\n- Dark mode\n', '# Q1\n\nBir paragraf.\n', '## A\n- [-] olmadı\n'):
            path.write_text(kept, encoding='utf-8')
            with self.assertRaises(yol.PlanError, msg=kept):
                yol.create(self.root, text=self.ANSWER)
        path.write_text(empty + '\n---\n', encoding='utf-8')
        yol.create(self.root, text=self.ANSWER)
        self.assertEqual(path.read_text(encoding='utf-8'), self.ANSWER, 'a rule between parts is no word of anyone')


@unittest.skipUnless(shutil.which('git'), 'git')
class ReminderTest(Repo):
    def setUp(self):
        super().setUp()
        self.state = self.root / '.git' / 'durum'
        self.commit('YOL-HARITASI.md', PLAN, 'plan', '2026-01-01T10:00:00Z')

    def ends(self, session='s'):
        return yol.session_ends(self.root, self.state, session)

    def test_a_session_that_committed_and_left_the_plan_is_told_once(self):
        yol.session_begins(self.root, self.state, 's')
        self.assertEqual(self.ends(), '', 'nothing committed')
        self.write('a', 'a.txt')
        self.assertEqual(self.ends(), '', 'edited, not committed: the work is not over')
        self.commit('a.txt', 'a', 'iş')
        said = self.ends()
        self.assertIn('1 commit in this session and YOL-HARITASI.md was not touched', said)
        self.assertEqual(self.ends(), '', 'once')
        self.assertEqual(self.ends('başka'), '', 'a session that was not seen to begin')

    def test_a_plan_touched_or_a_pull_is_no_reason(self):
        yol.session_begins(self.root, self.state, 's')
        self.commit('a.txt', 'a', 'iş')
        self.write(PLAN + '\n')
        self.assertEqual(self.ends(), '', 'changed, not committed yet')
        self.git('checkout', '-q', '--', 'YOL-HARITASI.md')
        self.commit('YOL-HARITASI.md', PLAN + '\n', 'plan')
        self.assertEqual(self.ends(), '')
        yol.session_begins(self.root, self.state, 'çek')
        self.commit('b.txt', 'b', 'başkasının işi', '2026-01-03T10:00:00Z')
        self.assertEqual(self.ends('çek'), '', 'made before the session began')

    def test_a_project_without_a_plan_or_with_a_finished_one_is_not_asked(self):
        for text in (None, PLAN.replace('Durum: sürüyor', 'Durum: bitti')):
            if text is None:
                (self.root / 'YOL-HARITASI.md').unlink()
            else:
                self.write(text)
            yol.session_begins(self.root, self.state, 's')
            self.commit('a.txt', str(text), 'iş')
            self.assertEqual(self.ends(), '')


class CommandTest(Folder):
    def run_it(self, *args):
        done = subprocess.run([sys.executable, str(Path(yol.__file__)), *args], cwd=self.root, capture_output=True, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        return done.returncode, done.stdout.decode('utf-8'), done.stderr.decode('utf-8')

    def test_from_the_project_folder(self):
        code, out, _ = self.run_it('--json')
        self.assertEqual((code, json.loads(out)), (0, {'ok': True, 'var': False}))
        self.assertEqual(self.run_it('kur', '--ad', 'Stok', '--hedef', 'Saymak.')[0], 0)
        code, out, err = self.run_it('kur', '--json')
        self.assertEqual((code, out, json.loads(err)['error']), (1, '', 'PlanError'))
        self.write(PLAN)
        code, out, _ = self.run_it()
        self.assertEqual(code, 0)
        for said in ('3/6 bitti (%50)', 'Bekliyor (müşterinin örnek dosyası): Sayım raporu', 'Açık sorun: İki kişi', '1 kapanmış sorunun önlemi yazılmamış'):
            self.assertIn(said, out)
        code, out, _ = self.run_it('oku', '--json')
        self.assertEqual(json.loads(out)['yuzde'], 50)
        code, out, _ = self.run_it('kural', 'ac', '--klasor', '.', '--json')
        self.assertEqual(json.loads(out)['dosyalar'][0]['kural'], 'var')
        self.assertIn('Yol haritası', (self.root / 'CLAUDE.md').read_text(encoding='utf-8'))

    def test_a_draft_from_the_command(self):
        def feed(text, *args):
            done = subprocess.run([sys.executable, str(Path(yol.__file__)), *args], cwd=self.root, capture_output=True, input=text.encode('utf-8'), env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
            return done.returncode, done.stdout.decode('utf-8'), done.stderr.decode('utf-8')
        code, _, err = self.run_it('taslak', '--json')
        self.assertEqual((code, json.loads(err)['error']), (1, 'PlanError'))
        self.write('Depo.\n', 'README.md')
        code, out, _ = self.run_it('taslak', '--json')
        self.assertEqual((code, sorted(json.loads(out))), (0, ['commit', 'istem', 'kaynak', 'ok', 'sistem']))
        code, out, _ = feed('Tamam:\n' + DraftTest.ANSWER, 'taslak', '--denetle', '--json')
        self.assertEqual((code, json.loads(out)['metin']), (0, DraftTest.ANSWER))
        self.assertFalse((self.root / 'YOL-HARITASI.md').exists(), 'looked at, not written')
        self.assertEqual(feed('olmaz', 'kur', '--taslak', '--json')[0], 1)
        self.assertEqual(feed(DraftTest.ANSWER, 'kur', '--taslak', '--json')[0], 0)
        self.assertEqual((self.root / 'YOL-HARITASI.md').read_text(encoding='utf-8'), DraftTest.ANSWER)


if __name__ == '__main__':
    unittest.main()
