"""Meaning search (beyin_v3_anlam): the engine's half against the real helper process, its model alone stood in for.

The stand-in knows a few groups of words that mean the same and places a text by the groups it holds, so a question and
a note with no word in common come out near, as the real model does. The lock, the pipe, the index, the scores and the
end of the helper are the real ones. numpy is the helper's; without it those tests are skipped (CI installs it).
"""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_anlam as anlam  # noqa: E402
from beyin_v3 import MemoryStore  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402

MODEL_CLASS = '''class Model:
    GROUPS = (('araba', 'otomobil', 'servis', 'yağı', 'kemal'), ('musluk', 'lavabo', 'conta', 'damlatıyor'), ('kedi', 'pamuk', 'hayvan', 'veteriner'),
              ('ekmek', 'hamur', 'un', 'maya'), ('kira', 'konut', 'ev sahibi'))

    def __init__(self):
        global np
        import numpy
        np = numpy
        self.talk = self.embed(['task: search result | query: ' + one for one in SMALL_TALK])

    def embed(self, texts):
        out = np.zeros((len(texts), 768), np.float32)
        for at, text in enumerate(texts):
            low = text.lower()
            for group, words in enumerate(self.GROUPS):
                out[at, group] = sum(word in low for word in words)
            out[at, 700 + len(low) % 60] = 0.6  # every text a little its own
            if 'YAVAŞ' in text:
                time.sleep(3)
        return out / np.linalg.norm(out, axis=1, keepdims=True)


'''
real = anlam.WORKER_SOURCE
STAND_IN = real[:real.index('class Model:')] + MODEL_CLASS + real[real.index('class Vault:'):]
HAS_NUMPY = importlib.util.find_spec('numpy') is not None

NOTES = {
    'notes/araba.md': '# Araba bakımı\n\nYağı 12 Mart 2026 günü değişti. Usta Kemal, 48200 km.\n',
    'notes/musluk.md': '# Mutfak musluğu\n\nMusluk contadan su kaçırıyordu, 12 mm conta ile düzeldi.\n',
    'notes/kedi.md': '# Pamuk\n\nKedi aşısı Ağustosta yapıldı.\n',
    'notes/ekmek.md': '# Ekmek tarifi\n\nUn, su ve maya; hamur 12 saat bekler.\n',
    'notes/surum.md': '# Sürüm planı\n\nCRTX-4471 numaralı hata sonraki sürümde düzelecek, testler hazır.\n',
}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.vault, self.state, self.home = self.root / 'kasa', self.root / 'durum', self.root / 'anlam'
        self.vault.mkdir()
        for source, text in NOTES.items():
            self.write(source, text)
        # CI runs with BEYIN_V3_NO_SPAWN=1; these tests start the helper, and end it.
        patched = mock.patch.dict(os.environ, {anlam.FOLDER_ENV: str(self.home), 'BEYIN_V3_NO_SPAWN': ''})
        patched.start()
        self.addCleanup(patched.stop)

    def write(self, source, text):
        path = self.vault / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def sync(self):
        engine = SyncEngine(self.vault, self.state)
        engine.sync()
        return engine.store

    def turn(self, store, query, **more):
        return [(record['source'], record['text']) for record in store.context_for('claude', query, strict=True, budget_chars=8000, **more)['records']]

    def search(self, store, query, **more):
        return [record['source'] for record in store.context_for('claude', query, explicit=True, **more)['records']]


class NotSetUp(Base):
    def test_nothing_is_started_and_the_answer_is_the_words_own(self):
        store = self.sync()
        with mock.patch('subprocess.Popen', side_effect=AssertionError('started')):
            self.assertEqual(self.turn(store, 'otomobil servise ne zaman girdi'), [])
            self.assertEqual([source for source, _ in self.turn(store, 'araba yağı ne zaman değişti')], ['notes/araba.md'])
            self.assertIsNone(anlam.refresh_if_due(store))
            anlam.wake(self.state)
        self.assertFalse(self.home.exists())

    def test_an_install_cut_short_or_of_another_model_is_not_one(self):
        self.home.mkdir()
        for marker in ('{"tamam": false}', '{"tamam": true, "revizyon": "eski"}', 'bozuk', '[]'):
            (self.home / anlam.MARKER).write_text(marker, encoding='utf-8')
            self.assertFalse(anlam.installed(self.state), marker)

    def test_two_orders_join_with_meaning_counting_more(self):
        self.assertEqual(anlam.join(['a', 'b', 'c'], ['c', 'd']), ['c', 'd', 'a', 'b'])
        self.assertEqual(anlam.join(['a'], []), ['a'])
        self.assertEqual(anlam.join(['a', 'b', 'c'], ['c', 'd'], first=['b']), ['b', 'c', 'd', 'a'], 'the one that holds the code')

    def test_a_code_is_told_from_a_year_and_a_day(self):
        self.assertEqual(anlam.exact({'crtx-4471', '88213', '2026', '12', 'v60', 'ocak'}), {'crtx-4471', '88213', 'v60'})

    def test_taken_away_it_forgets_every_vault_that_used_it(self):
        base = self.root / 'taban'
        for name in ('aaaa', 'bbbb'):
            (base / name).mkdir(parents=True)
            (base / name / anlam.DATABASE).write_bytes(b'x')
            (base / name / 'memory.sqlite3').write_bytes(b'x')
        with mock.patch.dict(os.environ, {anlam.FOLDER_ENV: ''}), mock.patch.object(anlam, 'user_base', return_value=base):
            self.assertEqual(anlam.folder(base / 'aaaa'), base / 'anlam')
            (base / 'anlam').mkdir()
            self.assertEqual(anlam.uninstall(base / 'aaaa')['status'], 'kaldirildi')
        self.assertEqual(sorted(path.relative_to(base).as_posix() for path in base.rglob('*') if path.is_file()), ['aaaa/memory.sqlite3', 'bbbb/memory.sqlite3'])

    def test_a_hint_is_cut_at_a_word(self):
        self.assertEqual(anlam.excerpt('kısa'), 'kısa')
        cut = anlam.excerpt('kelime ' * 80)
        self.assertLessEqual(len(cut), anlam.HINT_CHARS + 1)
        self.assertTrue(cut.endswith('kelime…'))


@unittest.skipUnless(HAS_NUMPY, 'numpy yok')
class WithHelper(Base):
    def setUp(self):
        super().setUp()
        self.home.mkdir()
        (self.home / anlam.MARKER).write_text(json.dumps({'tamam': True, 'revizyon': anlam.MODEL['revizyon']}), encoding='utf-8')
        for patched in (mock.patch.object(anlam, 'WORKER_SOURCE', STAND_IN), mock.patch.object(anlam, 'python_of', lambda state: Path(sys.executable)),
                        # A runner under load may take longer than a person's turn allows.
                        mock.patch.object(anlam, 'HOOK_WAIT', 10.0)):
            patched.start()
            self.addCleanup(patched.stop)
        self.addCleanup(anlam.stop, self.state)

    def ready(self):
        store = self.sync()
        anlam._index_and_wait(store, lambda line: None)
        return store

    def pid(self):
        return json.loads((self.home / anlam.SERVICE).read_text(encoding='utf-8'))['pid']

    def test_a_note_with_no_word_of_the_question_is_found(self):
        store = self.ready()
        self.assertEqual([source for source, _ in self.turn(store, 'otomobil servise ne zaman girdi')], ['notes/araba.md'])
        self.assertEqual(self.search(store, 'otomobil servise ne zaman girdi')[0], 'notes/araba.md')
        found = store.candidates('lavabo damlatıyor nasıl çözmüştük', audience='internal', limit=3, meaning=True)
        self.assertEqual(found[0]['source'], 'notes/musluk.md')
        self.assertEqual(store.candidates('lavabo damlatıyor nasıl çözmüştük', audience='internal', limit=3), [], 'only a search asked for')

    def test_a_private_note_is_never_read_and_one_made_private_is_forgotten(self):
        self.write('notes/gizli.md', '---\nvisibility: private\n---\n# Kod\n\nOtomobil servisi kodu 4711.\n')
        self.write('Parolalar/kasa.md', '# Kasa\n\nOtomobil servisi parolası.\n')
        sent = []
        whole = anlam.ask
        with mock.patch.object(anlam, 'ask', lambda state, message, *more, **kw: (sent.append(json.dumps(message, ensure_ascii=False)), whole(state, message, *more, **kw))[1]):
            store = self.ready()
        self.assertTrue(any('Kemal' in one for one in sent))
        self.assertFalse(any('4711' in one or 'parolası' in one for one in sent))
        before = anlam.held(self.state)
        self.write('notes/araba.md', '---\nvisibility: private\n---\n' + NOTES['notes/araba.md'])
        store = self.sync()
        self.assertEqual(self.turn(store, 'otomobil servise ne zaman girdi'), [], 'at once, before the index is read again')
        self.assertNotIn('notes/araba.md', self.search(store, 'otomobil servise ne zaman girdi'))
        anlam.refresh_if_due(store)
        self.settle(store)
        self.assertEqual(len(before - anlam.held(self.state)), 1)

    def settle(self, store):
        until = time.monotonic() + 20
        while time.monotonic() < until and anlam.held(self.state) != set(anlam._passages(store)):
            time.sleep(0.1)

    def test_a_passage_the_words_brought_that_is_about_something_else_is_left_out(self):
        self.write('notes/test.md', '# Kedi günlüğü\n\nPamuk hayvan veteriner; testleri çalıştır dediler.\n')
        store = self.ready()
        words = lambda query: [source for source, _ in self.turn(store, query)]
        self.assertEqual(words('şimdi testleri çalıştır'), [])
        far = lambda state, query, wait, keys=(), **more: {'en': [], 'puan': {key: anlam.WORD_FLOOR - 0.03 for key in keys}}
        with mock.patch.object(anlam, 'nearest', side_effect=far) as asked:
            self.assertEqual(words('Pamuk veteriner dediler'), [])
            self.assertEqual(len(asked.call_args.kwargs['keys']), 1, 'the passage the words chose is the one judged')
        with mock.patch.object(anlam, 'installed', return_value=False):
            self.assertEqual(words('Pamuk veteriner dediler'), ['notes/test.md'], 'as it was without meaning search')
        self.assertEqual(words('CRTX-4471 hatası ne zaman düzelecek'), ['notes/surum.md'], 'a code matched is trusted to the words')
        self.assertEqual(self.search(store, 'otomobil hatası CRTX-4471')[0], 'notes/surum.md')

    def test_a_note_just_written_is_found_by_its_words_before_it_is_read(self):
        self.ready()
        self.write('notes/yeni.md', '# Bisiklet\n\nZinciri yağlandı, freni değişecek.\n')
        store = self.sync()
        self.assertEqual([source for source, _ in self.turn(store, 'bisiklet zinciri yağlandı mı')], ['notes/yeni.md'])
        anlam.refresh_if_due(store)
        self.settle(store)
        self.assertEqual(anlam.held(self.state), set(anlam._passages(store)))
        with mock.patch.object(anlam, 'refresh', side_effect=AssertionError('nothing changed')):
            self.assertEqual(anlam.refresh_if_due(store), 0)

    def test_a_note_moved_is_found_where_it_is_now_without_being_read_again(self):
        store = self.ready()
        before = anlam.held(self.state)
        (self.vault / 'arsiv').mkdir()
        (self.vault / 'notes/araba.md').rename(self.vault / 'arsiv/araba.md')
        store = self.sync()
        self.assertEqual(anlam.refresh_if_due(store), 0, 'no passage to read')
        until = time.monotonic() + 20
        while time.monotonic() < until and any(record != anlam._passages(store)[key][0] for key, record in anlam.placed(self.state).items()):
            time.sleep(0.1)
        self.assertEqual(anlam.held(self.state), before)
        self.assertEqual([source for source, _ in self.turn(store, 'otomobil servise ne zaman girdi')], ['arsiv/araba.md'])
        self.assertEqual(self.search(store, 'otomobil servise ne zaman girdi')[0], 'arsiv/araba.md')

    def test_near_but_not_sure_is_given_as_a_short_hint(self):
        self.write('notes/uzun.md', '# Kedi\n\n' + 'Pamuk uyudu. ' * 60)
        store = self.ready()
        near = {'en': [(key, one[0], 0.10) for key, one in anlam._passages(store).items()], 'puan': {}}
        with mock.patch.object(anlam, 'nearest', return_value=near):
            found = self.turn(store, 'hayvanın sağlık takvimi')
        self.assertEqual(len(found), anlam.MOST)
        self.assertTrue(all(len(text) <= anlam.HINT_CHARS + 40 for _, text in found))

    def test_a_helper_that_is_slow_or_gone_never_costs_the_turn(self):
        store = self.ready()
        with mock.patch.object(anlam, 'HOOK_WAIT', 0.5):
            begun = time.monotonic()
            self.assertEqual([source for source, _ in self.turn(store, 'YAVAŞ araba yağı değişti')], ['notes/araba.md'])
            self.assertLess(time.monotonic() - begun, 2.5)
        anlam.stop(self.state)
        with mock.patch.object(anlam, 'start') as start:
            self.assertEqual([source for source, _ in self.turn(store, 'araba yağı değişti')], ['notes/araba.md'])
            self.assertTrue(start.called, 'started for the next one')

    def test_one_helper_at_a_time_and_an_earlier_engines_gives_way(self):
        self.ready()
        first = self.pid()
        anlam.start(self.state)
        time.sleep(1)
        self.assertEqual(self.pid(), first)
        with mock.patch.object(anlam, 'WORKER_SOURCE', STAND_IN + '\n# daha yeni\n'):
            self.assertIsNotNone(anlam.ask(self.state, {'is': 'merhaba'}, 20, cold=True))
            self.assertNotEqual(self.pid(), first)
            anlam.stop(self.state)

    def test_another_key_is_not_answered(self):
        self.ready()
        path = self.home / anlam.SERVICE
        service = json.loads(path.read_text(encoding='utf-8'))
        if os.name != 'nt':
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertEqual((self.state / anlam.DATABASE).stat().st_mode & 0o077, 0)
        kept = path.read_text(encoding='utf-8')
        path.write_text(json.dumps(dict(service, anahtar='00' * 32)), encoding='utf-8')
        self.assertIsNone(anlam._call(self.state, {'is': 'merhaba'}, 3))
        path.write_text(kept, encoding='utf-8')
        self.assertIsNotNone(anlam._call(self.state, {'is': 'merhaba'}, 5), 'and it lives on')

    def test_not_started_where_nothing_may_be(self):
        with mock.patch.dict(os.environ, {'BEYIN_V3_NO_SPAWN': '1'}), mock.patch('subprocess.Popen', side_effect=AssertionError('started')):
            self.assertFalse(anlam.start(self.state))

    def test_the_command_line_says_each_step_and_the_end(self):
        import io
        out = io.StringIO()
        with mock.patch('sys.stdout', out):
            self.assertEqual(anlam.main(['dizinle', '--json'], vault=self.vault, state=self.state), 0)
            self.assertEqual(anlam.main(['--json', 'durum'], vault=self.vault, state=self.state), 0)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertTrue(any(line.get('adim', '').startswith('Notlar okunuyor… %100') for line in lines))
        self.assertEqual((lines[-2]['status'], lines[-2]['parca']), ('tamam', len(NOTES)))
        self.assertEqual((lines[-1]['kurulu'], lines[-1]['parca'], lines[-1]['bekleyen']), (True, len(NOTES), 0))
        out.truncate(0)
        with mock.patch('sys.stdout', out):
            anlam.main(['durum'], vault=self.vault, state=self.state)
        self.assertIn('%d parça okundu.' % len(NOTES), out.getvalue())

    def test_taken_away_with_its_vectors(self):
        self.ready()
        self.assertEqual(anlam.uninstall(self.state)['status'], 'kaldirildi')
        self.assertFalse(self.home.exists())
        self.assertFalse((self.state / anlam.DATABASE).exists())
        self.assertEqual(anlam.uninstall(self.state)['status'], 'zaten-yok')


@unittest.skipUnless(HAS_NUMPY, 'numpy yok')
class Install(Base):
    def run_it(self, fetched, worker=STAND_IN):
        def download(url, target, digest, say=print):
            fetched.append((url, digest))
            Path(target).write_bytes(b'x')
        done = mock.Mock(returncode=0, stdout='', stderr='')
        said = []
        with mock.patch.object(anlam, 'WORKER_SOURCE', worker), mock.patch.object(anlam, 'python_of', lambda state: Path(sys.executable)):
            self.addCleanup(anlam.stop, self.state)
            return anlam.install(self.state, said.append, run=lambda *a, **k: done, download=download, unreachable=lambda hosts: []), said

    def test_the_files_are_pinned_and_a_trial_is_made_before_it_counts(self):
        self.state.mkdir()
        fetched = []
        result, said = self.run_it(fetched)
        self.assertEqual(result['status'], 'kuruldu')
        self.assertTrue(anlam.installed(self.state))
        self.assertEqual([digest for _, digest in fetched], [one[2] for one in anlam.FILES.values()])
        self.assertTrue(all(url.startswith('https://huggingface.co/') and anlam.MODEL['revizyon'] in url for url, _ in fetched))

    def test_set_up_from_the_app_the_notes_are_read_after_it(self):
        with mock.patch.object(anlam, 'install', return_value={'status': 'kuruldu'}), mock.patch.object(anlam, 'installed', return_value=True), \
                mock.patch.object(anlam, 'refresh', return_value=7), mock.patch('builtins.print') as said:
            anlam.main(['kur', '--arkada', '--json'], vault=self.vault, state=self.state)
        self.assertEqual(json.loads(said.call_args_list[-1].args[0]), {'status': 'kuruldu', 'bekleyen': 7})

    def test_a_model_that_does_not_open_leaves_nothing_said_to_be_set_up(self):
        self.state.mkdir()
        with self.assertRaisesRegex(RuntimeError, 'açılamadı.*bozuk model'):
            self.run_it([], STAND_IN.replace('        global np\n', "        raise RuntimeError('bozuk model')\n", 1))
        self.assertFalse(anlam.installed(self.state))


if __name__ == '__main__':
    unittest.main()
