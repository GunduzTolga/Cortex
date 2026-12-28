"""`beyin.py yol-haritasi`: one plan file per project, counted the same way for the agents, the app and Pyn."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template/.claude/scripts'))
import beyin_v3_yolharitasi as yol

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
            'waiting': [{'text': one['metin'], 'on': one['kim']} for one in plan['bekleyenler']]}


class ParseTest(unittest.TestCase):
    def test_the_phone_reads_the_same_plan(self):
        # mobile/tests/roadmap.test.ts reads the same file: a rule changed here alone fails there.
        cases = json.loads((Path(__file__).parent / 'fixtures/v3/yol-haritasi.json').read_text(encoding='utf-8'))
        self.assertGreater(len(cases), 5)
        for case in cases:
            self.assertEqual(as_on_the_phone(yol.parse(case['text'])), case['plan'])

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
            os.environ['CLAUDE_CONFIG_DIR'] = str(self.root / 'ayar')
            self.assertEqual(yol.rule_files('claude'), [self.root / 'ayar' / 'CLAUDE.md'])
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'CLAUDE.md'])
        self.write('a', 'AGENTS.md')
        self.assertEqual(yol.rule_files(folder=self.root), [self.root / 'AGENTS.md'])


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


if __name__ == '__main__':
    unittest.main()
