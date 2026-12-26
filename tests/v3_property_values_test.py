"""Properties as Obsidian writes them: left empty, a number, a one-item list, a day-first date.

A template adds `project:` and `status:` to every note and most stay empty. Such a note was not in
the index at all ("project must be a string"), so nothing in it was ever found.

Adapted from AvenoxBeyin 3.33.0 (#1799), 3.37.0 and 3.38.0, MIT License, Copyright (c) 2026 Avenox.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3_sync  # noqa: E402


class PropertyValuesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-property-values-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.engine = beyin_v3_sync.SyncEngine(self.vault, root / 'state')

    def write(self, name, header, body='Zeytinlik sulama vanası.'):
        (self.vault / f'notes/{name}.md').write_text(f'---\n{header}\n---\n{body}\n', encoding='utf-8')

    def record(self, header):
        self.write('a', header)
        report = self.engine.sync()
        self.assertEqual((report['status'], report['warnings']), ('succeeded', []))
        found = self.engine.store.retrieve('zeytinlik', audience='internal')['records']
        self.assertEqual([r['source'] for r in found], ['notes/a.md'])
        return found[0]

    def test_a_property_left_empty_is_not_there(self):
        for field in ('project', 'kind', 'status', 'updated_at', 'created_at', 'due_at', 'date', 'tarih', 'title', 'tags',
                      'aliases', 'facts', 'revision', 'supersedes', 'id', 'owner', 'review_at', 'trust', 'remote_allowed'):
            for value in ('', ' ', ' null'):
                with self.subTest(field=field, value=value):
                    record = self.record(f'title: Vana\n{field}:{value}' if field != 'title' else f'{field}:{value}')
                    self.assertEqual(record['kind'], 'note')
                    self.assertTrue(record['id'].startswith('md-'))
        record = self.record('project:\nkind:\nstatus:\nupdated_at:\nupdated: 2026-12-20\nid:\nfacts:\nrevision:\nsupersedes:')
        self.assertNotIn('project', record)
        self.assertEqual((record['updated_at'], record['revision'] >= 1, record['facts'], record['supersedes']), ('2026-12-20', True, {}, []))

    def test_an_empty_visibility_still_keeps_the_note_out(self):
        self.write('a', 'visibility:')
        self.assertEqual(self.engine.sync()['indexed'], 0)

    def test_a_number_and_a_one_item_list_are_the_text_they_stand_for(self):
        record = self.record('id: 202300005\nproject: 2026\nstatus: [aktif]\nkind:\n  - note')
        self.assertEqual([record[key] for key in ('id', 'project', 'status', 'kind')], ['202300005', '2026', 'aktif', 'note'])
        self.assertNotIn('project', self.record('project: []'))
        self.write('b', 'supersedes: 202300005', 'Zeytinlik yeni vana.')
        self.write('a', 'id: 202300005')
        self.engine.sync()
        self.assertEqual([r['source'] for r in self.engine.store.candidates('zeytinlik', audience='internal')], ['notes/b.md'])

    def test_what_is_no_text_at_all_is_still_refused_by_name(self):
        for header, reason in (('project: [a, b]', 'project must be a string'), ('status: true', 'status must be a string'),
                               ('id: true', 'record id required'), ('facts: 3', 'facts must be an object')):
            with self.subTest(header=header):
                self.write('a', header)
                self.assertIn(reason, self.engine.sync()['warnings'][0]['reason'])

    def test_a_task_with_a_numeric_id_can_be_updated(self):
        self.write('a', 'id: 42\nkind: task\nrevision: 1\nstatus: active\nowner:\ndue_at:', 'Vanayı değiştir.')
        self.engine.sync()
        self.assertEqual(self.engine.update_task('42', 1, {'status': 'waiting'})['status'], 'waiting')

    def test_a_day_first_date_sorts_as_the_day_it_is(self):
        for written, read in (('20.12.2026', '2026-12-20'), ('20/12/2026', '2026-12-20'), ('20-12-2026', '2026-12-20'),
                              ('2026/12/20', '2026-12-20'), ('20.12.2026 14:30', '2026-12-20 14:30'), ('2026-12-20', '2026-12-20'),
                              # Not a day that exists, or not a date: kept as the note says it.
                              ('31.02.2026', '31.02.2026'), ('12/31/2026', '12/31/2026'), ('geçen hafta', 'geçen hafta')):
            with self.subTest(written=written):
                self.assertEqual(self.record('updated_at: ' + written)['updated_at'], read)
                self.assertEqual(self.record('due_at: ' + written)['due_at'], read)
        self.write('a', 'title: Bütçe eski\nupdated_at: 01.03.2024', 'Bütçe kırk bin.')
        self.write('b', 'title: Bütçe yeni\nupdated_at: 20.12.2026', 'Bütçe elli bin.')
        self.write('c', 'title: Bütçe orta\nupdated_at: 2026-02-01', 'Bütçe otuz bin.')
        self.engine.sync()
        self.assertEqual([r['source'] for r in self.engine.store.candidates('bütçe', audience='internal')],
                         ['notes/b.md', 'notes/c.md', 'notes/a.md'])
        self.assertIn('20.12.2026', (self.vault / 'notes/b.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
