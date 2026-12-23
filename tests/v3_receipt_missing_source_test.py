#!/usr/bin/env python3
"""A receipt whose file is gone is named as plain text in daily/v3 and outcomes.md; synthetic fixtures only.

The index keeps a receipt after its file is deleted (recap counts it as missing), and the views
still linked to it: Obsidian showed a broken link, and a click on it made an empty file under
receipts/. The views now name such a receipt as plain text, and the link comes back with the file.

From AvenoxBeyin 3.18.0 (#900), MIT License, Copyright (c) 2026 Avenox.
"""
from datetime import timezone
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import beyin_v3_projections as projections  # noqa: E402
    import beyin_v3_sync as sync_module  # noqa: E402
finally:
    sys.dont_write_bytecode = _bytecode

WIKILINK = re.compile(r'\[\[([^\]|]+)')


class MissingReceiptSourceViewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-missing-receipt-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        (self.vault / 'notes/task.md').write_text('# Task\n', encoding='utf-8')
        self.engine = sync_module.SyncEngine(self.vault, root / 'state')
        self.addCleanup(lambda: getattr(self.engine.store, 'close', lambda: None)())
        zone = patch.object(projections, '_local_zone', lambda: timezone.utc)
        zone.start()
        self.addCleanup(zone.stop)

    def receipt(self, event_id, summary):
        metadata = {'kind': 'receipt', 'event_id': event_id, 'harness': 'codex', 'refs': ['notes/task.md'],
                    'visibility': 'internal', 'created_at': '2026-09-28T12:00:00+00:00'}
        (self.vault / 'receipts').mkdir(exist_ok=True)
        source = 'receipts/' + sync_module._hash(event_id) + '.md'
        (self.vault / source).write_bytes(sync_module.render(metadata, summary + '\n').encode('utf-8'))
        return source

    def views(self):
        files = [self.vault / 'daily/v3/2026-09-28.md', self.vault / 'knowledge/v3/outcomes.md']
        return ''.join(path.read_text(encoding='utf-8') for path in files)

    def broken_links(self):
        return [target for target in WIKILINK.findall(self.views()) if not (self.vault / target).is_file()]

    def missing_warnings(self, report):
        return [w for w in report['warnings'] if w.get('kind') == 'missing_receipt_source']

    def test_missing_receipt_file_is_plain_text_and_its_link_comes_back_with_the_file(self):
        kept = self.receipt('synthetic-kept', 'Kept outcome.')
        gone = self.receipt('synthetic-gone', 'Gone outcome.')
        self.assertEqual(self.engine.sync()['status'], 'succeeded')
        self.assertIn(f'[[{gone}]]', self.views())
        saved = (self.vault / gone).read_bytes()

        (self.vault / gone).unlink()
        report = self.engine.sync()
        self.assertEqual(report['status'], 'succeeded', 'a missing receipt file is information, not a degraded scan')
        self.assertEqual([w['source'] for w in self.missing_warnings(report)], [gone])
        views = self.views()
        self.assertNotIn(f'[[{gone}', views)
        self.assertIn(f'`{gone}` (file missing on disk)', views)
        self.assertIn('Gone outcome.', views)
        self.assertIn(f'[[{kept}]]', views)
        self.assertEqual(self.broken_links(), [])
        # Another sync with the file still missing leaves the views byte for byte.
        self.assertEqual(self.engine.sync()['conflicts'], [])
        self.assertEqual(self.views(), views)

        (self.vault / gone).write_bytes(saved)
        report = self.engine.sync()
        self.assertEqual(report['status'], 'succeeded')
        self.assertEqual(self.missing_warnings(report), [])
        self.assertIn(f'[[{gone}]]', self.views())
        self.assertNotIn('file missing on disk', self.views())

    def test_a_path_placeholder_is_plain_text_in_both_views_only(self):
        # From AvenoxBeyin 3.29.0 (#1585), MIT License, Copyright (c) 2026 Avenox: Obsidian reads the
        # <proje> of projects/<proje>/ as an open HTML tag, and the view's layout breaks after it.
        summary = ('projects/<proje>/ and `projects/<proje>/` plus <br> and [[notes/task]], projects/<proje adı>/'
                   ' then `unmatched projects/<other>/')
        source = self.receipt('synthetic-placeholder', summary)
        original = (self.vault / source).read_bytes()
        expected = (summary.replace('<proje>', '&lt;proje&gt;', 1).replace('<proje adı>', '&lt;proje adı&gt;')
                    .replace('<other>', '&lt;other&gt;'))
        for _ in range(2):
            self.assertEqual(self.engine.sync()['status'], 'succeeded')
            self.assertEqual(self.views().count(expected), 2, self.views())
            self.assertEqual((self.vault / source).read_bytes(), original)

    def test_a_receipts_listing_error_keeps_the_links(self):
        # A listing that fails for a moment must not rewrite every view as missing and back.
        source = self.receipt('synthetic-listing', 'Listing outcome.')
        self.engine.sync()
        real_listdir = projections.os.listdir

        def failing_listdir(path='.'):
            if Path(path).name == 'receipts':
                raise PermissionError('synthetic listing failure')
            return real_listdir(path)

        warnings = []
        with self.engine.store._connect() as db, patch.object(projections.os, 'listdir', failing_listdir):
            desired = projections._receipt_view_contents(self.engine, db, warnings)
        self.assertIn(f'[[{source}]]', desired['knowledge/v3/outcomes.md'])
        self.assertNotIn('file missing on disk', desired['knowledge/v3/outcomes.md'])
        self.assertEqual([w for w in warnings if w.get('kind') == 'missing_receipt_source'], [])


if __name__ == '__main__':
    unittest.main()
