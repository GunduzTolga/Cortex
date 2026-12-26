"""Header lines people write in Obsidian that kept the whole note out of memory.

`up: [[Not]]`, `tags: #proje`, a text block (`özet: |`) or an emoji in a property's name could not be
read; with `status:` or `project:` beside it the note was not in the index at all, without them it
lost its title and aliases. Such a line now has its plain meaning. An update must not open a note by it:
where the header also speaks of privacy in words that hide nothing, the note stays as it was.

After AvenoxBeyin 3.32.0 (#1782) and 3.37.0, MIT License, Copyright (c) 2026 Avenox.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_sync as subject  # noqa: E402


class ObsidianHeaderTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-obsidian-header-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.engine = subject.SyncEngine(self.vault, root / 'state')

    def sync(self, header):
        (self.vault / 'notes/a.md').write_text(f'---\ntitle: Kombi\nstatus: aktif\n{header}\n---\nZirkon.\n', encoding='utf-8')
        report = self.engine.sync()
        return report, self.engine.store.candidates('zirkon', audience='internal')

    def test_the_line_has_its_plain_meaning_and_the_note_is_there(self):
        for header, key, value in (
                ('up: [[Proje]]', 'up', '[[Proje]]'), ('up: "[[Proje]]"', 'up', '[[Proje]]'), ('up: [[Proje|Ad]] # üst', 'up', '[[Proje|Ad]]'),
                ('ilgili: [[A]], [[B b]]', 'ilgili', '[[A]], [[B b]]'), ('ilgili:\n  - [[A]]\n  - [[B]]', 'ilgili', ['[[A]]', '[[B]]']),
                ('tags: #proje', 'tags', ['proje']), ('tags: #proje #ev/oda', 'tags', ['proje', 'ev/oda']), ('tags: #a, #b', 'tags', ['a', 'b']),
                ('tags:\n- #a\n- b', 'tags', ['a', 'b']), ('tags: [#a, b]', 'tags', ['a', 'b']), ('ilgili: [[[A]], b, #c]', 'ilgili', ['[[A]]', 'b', '#c']), ('özet: |\n  çok\n  satır\ntür: x', 'özet', 'çok\nsatır'),
                ('özet: >-\n  çok\n  satır\n\n  yeni', 'özet', 'çok satır\nyeni'), ('özet: |', 'özet', None), ('kaynak: # linki yaz', 'kaynak', None),
                ('📅 tarih: 2026-12-20', '📅 tarih', '2026-12-20'), ('Fiyat (TL): 5', 'Fiyat (TL)', 5), ('km/saat: 90', 'km/saat', 90)):
            with self.subTest(header=header):
                report, found = self.sync(header)
                self.assertEqual((report['status'], report['warnings']), ('succeeded', []))
                self.assertEqual([(r['title'], r['status'], r[key]) for r in found], [('Kombi', 'aktif', value)])
                self.assertNotIn('metadata_ignored', report)

    def test_a_private_word_in_the_new_forms_still_hides(self):
        for header in ('tags: #özel', 'tags: #iş #gizli', 'tags:\n- #private/banka', 'özel: |\n  evet', 'visibility: private\nup: [[Proje]]',
                       'gizli: evet\nözet: |\n  a', 'visibility: |\n  private', 'tags: iş #gizli', 'görünürlük: gizli\nup: [[A]]'):
            with self.subTest(header=header):
                self.assertEqual(self.sync(header)[1], [])

    def test_a_header_that_may_ask_for_privacy_stays_as_it_was(self):
        # Before, these notes were not in the index; an update must not be what opens them.
        for header in ('hassas: true\nup: [[A]]', 'visibilty: private\nözet: |\n  a', '🔒 gizli: evet', 'Gizli mi (evet/hayır): evet',
                       'visibility: # kimse', 'özel: # evet', 'gizlilik: gizli\ntags: #ev', 'trust: # yok'):
            with self.subTest(header=header):
                report, found = self.sync(header)
                self.assertEqual(found, [])
                self.assertEqual([w['source'] for w in report['warnings']], ['notes/a.md'])

    def test_a_spaced_name_that_speaks_of_privacy_is_hinted(self):
        for header, field in (('Gizlilik düzeyi: gizli', 'Gizlilik düzeyi'), ('erişim izni: private', 'erişim izni')):
            with self.subTest(header=header):
                self.assertEqual(self.sync(header)[0]['privacy_hints'], [{'source': 'notes/a.md', 'field': field}])
        self.assertNotIn('privacy_hints', self.sync('Gizlilik politikası: güncellendi')[0])

    def test_what_still_cannot_be_read_names_its_line(self):
        for header, words in (('alan: {a: b}', ('line 4',)), ('özet: |\n  a\nalan: *b', ('line 6',)), ('liste:\n  - {a: b}', ('line 5',)),
                              ('status: pasif', ('line 4', 'line 3')), ('Status: a\nStatus: b', ('line 5', 'line 4'))):
            with self.subTest(header=header):
                report, found = self.sync(header)
                self.assertEqual(found, [])
                for word in words:
                    self.assertIn(word, report['warnings'][0]['reason'])

    def test_a_comment_after_a_quoted_value_that_ends_in_a_quote(self):
        # `trust: 'untrusted' # the owner's 'x'` was read whole, so the note counted as trusted.
        for header, value in (("trust: 'untrusted' # sahibin 'x'", 'untrusted'), ("trust: 'untrusted'  ", 'untrusted'), ("trust: 'it''s'", "it's")):
            self.assertEqual(subject.parse(f'---\n{header}\n---\nx')[0], {'trust': value})
        with self.assertRaises(ValueError):
            subject.parse("---\ntrust: 'untrusted' x 'y'\n---\nx")

    def test_the_task_writer_reads_back_what_it_writes(self):
        text = '---\nid: t\nkind: task\nrevision: 1\nup: [[Proje]]\ntags: #ev\nözet: |\n  çok\n  satır\nstatus: active\n---\nMetin.\n'
        (self.vault / 'tasks').mkdir()
        (self.vault / 'tasks/t.md').write_text(text, encoding='utf-8')
        self.engine.sync()
        self.engine.update_task('t', 1, {'status': 'done'})
        self.assertEqual((self.vault / 'tasks/t.md').read_text(encoding='utf-8'),
                         text.replace('status: active', 'status: "done"').replace('revision: 1', 'revision: 2'))


if __name__ == '__main__':
    unittest.main()
