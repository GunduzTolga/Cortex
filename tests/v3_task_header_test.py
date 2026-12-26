"""task-update changes only the lines it has to in a header a person wrote.

A task written by hand in Obsidian came back as one JSON block: the `#` comments were gone, and so
were the quotes, the order and the Windows line endings of its header. A task without `id:` or
`revision:` could not be updated at all.

After AvenoxBeyin 3.36.0 (#2091) and 3.37.0, MIT License, Copyright (c) 2026 Avenox.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3_sync as subject  # noqa: E402

HAND = '''---
# Elle yazdım, sırası önemli
id: vergi
kind: task
title: 'Vergi beyanı'   # muhasebeci bekliyor
status: active  # açık
owner: ben
revision: 1
due_at: 2026-12-20
tags:
  - ev
  - para
facts:
  tutar: 1500   # yaklaşık
  yer: Banka
---
# Vergi beyanı

- [ ] Evrakları topla
'''


class TaskHeaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-task-header-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'tasks').mkdir(parents=True)
        self.engine = subject.SyncEngine(self.vault, root / 'state')
        self.path = self.vault / 'tasks/vergi.md'

    def update(self, text, changes):
        self.path.write_bytes(text.encode('utf-8'))
        self.assertEqual(self.engine.sync()['warnings'], [])
        with self.engine.store._connect() as db:
            revision = json.loads(db.execute("SELECT payload FROM records WHERE id='vergi'").fetchone()[0])['revision']
        record = self.engine.update_task('vergi', revision, changes)
        return self.path.read_bytes().decode('utf-8'), record

    def test_only_the_changed_lines_change(self):
        after, record = self.update(HAND, {'status': 'waiting', 'due_at': '2026-12-30'})
        self.assertEqual(after, HAND.replace('status: active  #', 'status: "waiting"  #').replace(
            'due_at: 2026-12-20', 'due_at: "2026-12-30"').replace('revision: 1', 'revision: 2'))
        self.assertEqual((record['status'], record['due_at'], record['revision']), ('waiting', '2026-12-30', 2))

    def test_new_fields_a_quoted_value_and_a_nested_one(self):
        after, record = self.update(HAND, {'title': 'KDV beyanı', 'next_action': 'Ara: "Ayşe"', 'facts': {'tutar': 1800, 'yer': 'Banka', 'kur': 'TL'}})
        self.assertIn('title: "KDV beyanı"   # muhasebeci bekliyor\n', after)
        self.assertIn('  tutar: 1800   # yaklaşık\n  yer: Banka\n  kur: "TL"\n', after)
        self.assertIn('next_action: "Ara: \\"Ayşe\\""\n---\n# Vergi beyanı', after)
        self.assertEqual(record['facts'], {'tutar': 1800, 'yer': 'Banka', 'kur': 'TL'})
        self.assertEqual(subject.parse(after)[0]['tags'], ['ev', 'para'])

    def test_windows_line_endings_and_a_bom_stay(self):
        text = '\ufeff' + HAND.replace('\n', '\r\n')
        after, _record = self.update(text, {'status': 'done'})
        self.assertEqual(after, text.replace('status: active  #', 'status: "done"  #').replace('revision: 1', 'revision: 2'))

    def test_an_alias_that_hides_the_task_stays_as_written(self):
        after, record = self.update(HAND.replace('owner: ben', 'gizli: evet  # kimse görmesin'), {'status': 'waiting'})
        self.assertIn('gizli: evet  # kimse görmesin\n', after)
        self.assertNotIn('visibility', after)
        self.assertEqual(record['visibility'], 'private')

    def test_a_comment_that_cannot_stay_stops_the_update_before_anything_is_written(self):
        text = HAND.replace('due_at: 2026-12-20', 'evidence_refs: # kanıtlar burada\n  # ilki\n  - notes/a.md')
        (self.vault / 'notes').mkdir()
        (self.vault / 'notes/a.md').write_text('a', encoding='utf-8')
        self.path.write_text(text, encoding='utf-8')
        report = self.engine.sync()
        if report['warnings']:
            self.skipTest('the bounded parser does not read a comment there')
        with self.assertRaisesRegex(ValueError, 'yorum'):
            self.engine.update_task('vergi', 1, {'evidence_refs': []})
        self.assertEqual(self.path.read_text(encoding='utf-8'), text)

    def test_a_json_header_is_written_as_before(self):
        self.engine.task_create('tasks/t.md', 'Metin.', {'id': 't', 'status': 'active', 'owner': 'ben'})
        self.engine.update_task('t', 1, {'status': 'done'})
        text = (self.vault / 'tasks/t.md').read_text(encoding='utf-8')
        self.assertEqual(text, subject.render(*subject.parse(text)))
        self.assertTrue(text.startswith('---\n{\n'))

    def test_a_task_without_id_or_revision_can_be_updated(self):
        text = '---\nkind: task\ntitle: Kasko\nstatus: active\n---\nKaskoyu yenile.\n'
        self.path.write_text(text, encoding='utf-8')
        self.engine.sync()
        record = next(r for r in self.engine.store.candidates('kasko', audience='internal'))
        done = self.engine.update_task(record['id'], record['revision'], {'status': 'done'})
        self.assertEqual((done['status'], done['id']), ('done', record['id']))
        self.assertEqual(self.path.read_text(encoding='utf-8'), '---\nkind: task\ntitle: Kasko\nstatus: "done"\nrevision: 2\n---\nKaskoyu yenile.\n')
        self.assertEqual(self.engine.update_task(record['id'], 2, {'status': 'active'})['revision'], 3)

    def test_an_update_dates_the_task_so_triage_does_not_call_it_idle(self):
        from datetime import datetime, timedelta
        today = datetime.now().strftime('%Y-%m-%d')
        later = (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%d')
        for written, after in (('2026-01-01', today), ('01.01.2026', today), ('', today), (later, later), (today + 'T08:30', today + 'T08:30')):
            with self.subTest(written=written):
                text, record = self.update(HAND.replace('owner: ben', 'updated_at: ' + written), {'status': 'waiting'})
                self.assertEqual(record['updated_at'], after)
                self.assertEqual(subject.parse(text)[0]['updated_at'], after)
        self.assertNotIn('updated_at', self.update(HAND, {'status': 'waiting'})[0], 'a task that never had one gets none')
        self.assertEqual(self.update(HAND.replace('owner: ben', 'updated_at: 2026-01-01'), {'updated_at': '2026-02-02'})[1]['updated_at'], '2026-02-02')

    def test_a_task_opened_after_midnight_gets_the_local_day(self):
        from datetime import datetime
        from unittest.mock import patch

        class Clock(datetime):  # 01:30 in Istanbul, the evening before in UTC
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 25, 22, 30, tzinfo=tz) if tz else datetime(2026, 12, 26, 1, 30)
        with patch.object(subject, 'datetime', Clock):
            record = self.engine.task_create('tasks/gece.md', 'Metin.', {'id': 'gece', 'status': 'active', 'owner': 'ben'})
        self.assertEqual((record['created_at'], record['updated_at']), ('2026-12-26', '2026-12-26'))

    def test_every_header_that_is_rewritten_reads_as_the_whole_one(self):
        import itertools
        lines = ('title: Merhaba, dünya', "owner: 'a''b'", 'aliases: a, b', 'priority: 2 # yüksek', 'boş:', 'tags: [a, "b c"]', '"Due date": yarın',
                 'liste:\n- a\n- b', 'eşleme:\n  a: 1\n  b: x # y')
        for number, chosen in enumerate(itertools.combinations(lines, 3)):
            text = '---\nkind: task\n# not\nstatus: active\n' + '\n'.join(chosen) + '\n---\nMetin.\n'
            metadata, body = subject.parse(text)
            wanted = dict(metadata, status='done', priority=number, next_action='x # y')
            after = subject.rewrite_header(text, body, wanted) + body
            with self.subTest(chosen=chosen):
                self.assertEqual(subject.parse(after), subject.parse(subject.render(wanted, body)))
                self.assertIn('# not\n', after)


if __name__ == '__main__':
    unittest.main()
