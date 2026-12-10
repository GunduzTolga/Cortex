#!/usr/bin/env python3
"""A directory the scan cannot list must not pass for deleted notes (#1367); synthetic fixtures only.

os.walk passes over a directory it cannot open. Sync then removed every record under it with
status "succeeded" and no warning, and a private note there stopped withholding the receipts
that describe it. Real install, real database rows. The directory is closed with its mode bits
where the process honours them, and through os.walk's own onerror call everywhere else
(Windows, root).

From AvenoxBeyin 3.23.0 (#1367), MIT License, Copyright (c) 2026 Avenox.
"""
import errno
import json
import os
from pathlib import Path
import unittest
from unittest import mock

from v3_receipt_unreadable_source_test import ReceiptGateFixture
from v3_sync_test import load_module


class UnreadableDirectoryTest(ReceiptGateFixture):
    FOLDER, SOURCE = 'notlar', 'notlar/gizli.md'
    GENERAL_SOURCE = 'genel/genel.md'

    def walk_refusing(self, folder):
        """os.walk as it behaves when `folder` cannot be listed: onerror is told, nothing under it is yielded."""
        real_walk, closed = os.walk, self.vault / folder

        def walk(top, **kwargs):
            for directory, dirs, files in real_walk(top, **kwargs):
                yield directory, dirs, files
                if Path(directory) == closed.parent and closed.name in dirs:
                    dirs.remove(closed.name)
                    if kwargs.get('onerror') is not None:
                        kwargs['onerror'](PermissionError(errno.EACCES, 'Permission denied', str(closed)))
        return walk

    def sync_in_process(self, folder):
        module = load_module()
        engine = module.SyncEngine(self.vault, self.state)
        try:
            with mock.patch.object(module.os, 'walk', self.walk_refusing(folder)):
                return engine.sync()
        finally:
            getattr(engine.store, 'close', lambda: None)()

    def check_closed_directory(self, sync_closed):
        self.beyin('sync')
        self.write_receipts()
        self.assert_withheld('the indexed private record withholds its receipt')

        for attempt in ('first', 'second'):
            # The second sync finds no record left to remember the path by: the list is carried over.
            sync = sync_closed()
            self.assertEqual(sync['status'], 'degraded', attempt)
            warning, = [item for item in sync['warnings'] if item.get('source') == self.FOLDER]
            self.assertIn('directory could not be read (PermissionError)', warning['reason'], attempt)
            self.assertNotIn(str(self.vault), json.dumps(sync['warnings']), attempt)
            self.assertEqual(self.rows(f"SELECT source FROM markdown_sources WHERE source='{self.SOURCE}'"), [], attempt)
            self.assertEqual(self.unreadable_row(), [json.dumps([self.SOURCE])], attempt)
            # The SessionStart opening is checked once the folder is open again (below).
            self.assert_withheld(f'{attempt} sync of a closed directory: visibility unknown, withheld', opening=False)

    def check_reopened(self):
        self.assertEqual(self.beyin('sync')['status'], 'succeeded')
        self.assertEqual(self.rows(f"SELECT source FROM markdown_sources WHERE source='{self.SOURCE}'"), [self.SOURCE])
        self.assertEqual(self.unreadable_row(), [])
        self.assert_withheld('the private record is back and withholds its receipt itself')

    def test_a_directory_the_walk_cannot_list_is_reported_and_keeps_its_receipts_withheld(self):
        self.check_closed_directory(lambda: self.sync_in_process(self.FOLDER))
        # The SessionStart hook reads receipts without a sync first, so it sees the closed state.
        text = self.session_start()
        self.assertNotIn(self.PRIVATE, text)
        self.assertNotIn('gizli.md', text)
        self.check_reopened()

    def test_a_directory_closed_by_its_mode_bits(self):
        folder = self.vault / self.FOLDER
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        try:
            os.listdir(folder)
        except PermissionError:
            pass
        else:
            self.skipTest('mode bits do not close a directory to this process (Windows, root)')
        finally:
            folder.chmod(0o700)

        def sync_closed():
            folder.chmod(0)
            try:
                return self.beyin('sync')
            finally:
                folder.chmod(0o700)

        self.check_closed_directory(sync_closed)
        self.check_reopened()

    def test_a_closed_directory_that_never_held_an_indexed_note_stays_quiet(self):
        # A volume's own lost+found or "System Volume Information" must not degrade every sync.
        (self.vault / 'bos').mkdir()
        self.beyin('sync')
        sync = self.sync_in_process('bos')
        self.assertEqual([sync['status'], sync['warnings'], sync['deleted']], ['succeeded', [], 0])
        self.assertEqual(self.unreadable_row(), [])


if __name__ == '__main__':
    unittest.main()
