"""A receipt cut off by a crash is completed even when the note it names has moved since.

From AvenoxBeyin 3.27.0 (#1495), MIT License, Copyright (c) 2026 Avenox. The replay asked again
whether each referenced note exists. After a rename the sync wrote the receipt and in the same breath
reported it as a write that could not be completed; its journal entry went to the conflicts folder.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_sync as sync


class Crash(BaseException):
    """The process ends here: no handler of the writer runs a cleanup for it."""


class ReceiptRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-receipt-recovery-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        (self.vault / 'notes/ref.md').write_text('Sentetik kaynak.\n', encoding='utf-8')
        self.engine = sync.SyncEngine(self.vault, root / 'state')
        self.engine.sync()

    def interrupted(self, published):
        """A journal entry a crash left behind, before or after the receipt file was written."""
        original = sync.atomic

        def write(path, text, **options):
            if Path(path).parent.name == 'receipts' and not published:
                raise Crash
            return original(path, text, **options)
        crash = patch.object(self.engine, 'sync', side_effect=Crash)
        with patch.object(sync, 'atomic', write), crash, self.assertRaises(Crash):
            self.engine.receipt('sentetik', 'Özet yazıldı.', ['notes/ref.md'], 'claude')
        entry, = self.engine.journal.glob('*.json')
        return entry, self.vault / 'receipts' / (sync._hash('sentetik') + '.md')

    def indexed(self):
        with self.engine.store._connect() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT payload FROM receipts')]

    def test_a_moved_source_does_not_keep_the_receipt_from_being_completed(self):
        for published in (True, False):
            with self.subTest(published=published):
                self.setUp()
                entry, receipt = self.interrupted(published)
                self.assertEqual(receipt.exists(), published)
                (self.vault / 'notes/ref.md').rename(self.vault / 'notes/yeni-ad.md')
                report = self.engine.sync()
                self.assertEqual((report['status'], report['warnings'], report['conflicts']), ('succeeded', [], []))
                self.assertEqual([(item['summary'], item['refs']) for item in self.indexed()],
                                 [('Özet yazıldı.', ['notes/ref.md'])])
                self.assertIn('Özet yazıldı.', receipt.read_text(encoding='utf-8'))
                self.assertEqual(list(self.engine.journal.rglob('*.json')), [])

    def test_a_damaged_entry_is_set_aside_before_anything_is_written(self):
        for event_refs, header_refs in ((['../disarida.md'], ['../disarida.md']), ([], []), ('notes/ref.md',) * 2,
                                        (['notes/ref.md'], ['notes/baska.md'])):
            with self.subTest(event=event_refs, header=header_refs):
                self.setUp()
                entry, receipt = self.interrupted(published=False)
                intent = json.loads(entry.read_text(encoding='utf-8'))
                intent['event']['refs'] = event_refs
                metadata, body = sync.parse(intent['content'])
                intent['content'] = sync.render(dict(metadata, refs=header_refs), body)
                entry.write_text(json.dumps(intent), encoding='utf-8')
                report = self.engine.sync()
                self.assertEqual([item.get('kind') for item in report['warnings']], ['journal'], report)
                self.assertFalse(receipt.exists())
                self.assertEqual(self.indexed(), [])
                self.assertEqual(self.engine.sync()['warnings'], [])

    def test_a_new_receipt_still_needs_an_existing_source(self):
        with self.assertRaisesRegex(ValueError, 'source missing'):
            self.engine.receipt('yeni', 'Özet.', ['notes/yok.md'], 'claude')


if __name__ == '__main__':
    unittest.main()
