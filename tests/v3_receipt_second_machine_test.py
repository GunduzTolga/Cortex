"""Receipts another computer wrote, read by one that starts with an empty state folder.

From AvenoxBeyin 3.38.0, MIT License, Copyright (c) 2026 Avenox.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_migrate as migrate  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402


class SecondMachineReceiptTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-ikinci-makine-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.vault = self.root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        (self.vault / 'notes/kirpi.md').write_text('# Kirpi\n', encoding='utf-8')
        first = SyncEngine(self.vault, self.root / 'first')
        first.sync()
        first.receipt('is-1', 'Kirpi notu yazıldı', ['notes/kirpi.md'], 'codex')

    def install(self):
        """The cutover record every first install writes, with the receipts that are already there."""
        state = self.root / 'second'
        state.mkdir()
        with migrate.migration_guard(self.vault, state) as plan:
            migrate.finalize_migration(self.vault, state, plan)
        return SyncEngine(self.vault, state)

    def daily(self):
        return ''.join(path.read_text(encoding='utf-8') for path in sorted((self.vault / 'daily/v3').glob('*.md')))

    def test_the_day_page_keeps_growing_on_the_second_computer(self):
        (self.vault / 'receipts/eski-not.md').write_text('V2 kaydı\n', encoding='utf-8')
        second = self.install()
        result = second.sync()
        self.assertEqual(result['status'], 'succeeded', result)
        second.receipt('is-2', 'İkinci bilgisayarda çalışıldı', ['notes/kirpi.md'], 'codex')
        self.assertEqual(second.sync()['status'], 'succeeded')
        for text in ('Kirpi notu yazıldı', 'İkinci bilgisayarda çalışıldı'):
            self.assertIn(text, self.daily())

    def test_receipts_checked_out_with_crlf_are_shown_too(self):
        for path in (self.vault / 'receipts').glob('*.md'):
            path.write_bytes(path.read_bytes().replace(b'\n', b'\r\n'))
        for path in (self.vault / 'daily/v3').glob('*.md'):
            path.unlink()  # a repository that shares receipts/ only
        self.install().sync()
        self.assertIn('Kirpi notu yazıldı', self.daily())


if __name__ == '__main__':
    unittest.main()
