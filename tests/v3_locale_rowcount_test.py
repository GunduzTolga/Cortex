"""Ignored inserts under a Turkish locale: Python 3.12's sqlite3 reports rowcount -1 for "INSERT" there.

The statement check folds "I" with the process locale, so under tr_TR "INSERT" is not taken as
DML and rowcount stays -1, which reads as true: the release notice came back on every session.
Cortex ships Python 3.12 on Windows. The locale test runs where tr_TR.UTF-8 is installed (on
Linux, a compiled copy can be pointed at with LOCPATH); the second test gives the same -1 on
any Python and any locale.

From AvenoxBeyin 3.21.0 (#1224), MIT License, Copyright (c) 2026 Avenox.
"""
from contextlib import contextmanager
import locale
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_releases as releases  # noqa: E402
from v3_package_helpers import clean_environ  # noqa: E402
from v3_releases_test import fixture  # noqa: E402


class _MinusOneCursor:
    """A cursor as Python 3.12's sqlite3 returns it for INSERT under tr_TR: rowcount -1."""

    def __init__(self, cursor):
        self._cursor = cursor

    rowcount = -1

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class _MinusOneConnection:
    def __init__(self, db):
        self._db = db

    def execute(self, *args, **kwargs):
        return _MinusOneCursor(self._db.execute(*args, **kwargs))

    def __getattr__(self, name):
        return getattr(self._db, name)


class ReleaseNoticeOnceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.vault = self.root / 'vault'
        self.vault.mkdir()
        (self.vault / '.beyin-version').write_text('3.0.2')
        self.state = self.root / 'state'
        env = clean_environ(BEYIN_V3_NO_SPAWN='1')
        env.start()
        self.addCleanup(env.stop)
        with patch.object(releases, 'fetch_metadata',
                          return_value=(releases.release_metadata(fixture('3.1.0')), '"synthetic-etag"')):
            releases.refresh(self.state, now=1000)

    def assert_announced_once(self):
        self.assertIn('3.1.0', releases.notification(self.vault, self.state, now=1001))
        self.assertEqual(releases.notification(self.vault, self.state, now=1001), '')

    def test_a_release_is_announced_once_under_a_turkish_locale(self):
        previous = locale.setlocale(locale.LC_CTYPE)
        try:
            locale.setlocale(locale.LC_CTYPE, 'tr_TR.UTF-8')
        except locale.Error:
            self.skipTest('tr_TR.UTF-8 locale is not installed')
        self.addCleanup(locale.setlocale, locale.LC_CTYPE, previous)
        self.assert_announced_once()

    def test_a_release_is_announced_once_when_insert_reports_rowcount_minus_one(self):
        real = releases.coordination

        @contextmanager
        def coordination(state):
            with real(state) as db:
                yield _MinusOneConnection(db)

        with patch.object(releases, 'coordination', coordination):
            self.assert_announced_once()


if __name__ == '__main__':
    unittest.main()
