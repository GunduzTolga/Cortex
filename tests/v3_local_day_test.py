"""Names and months follow the person's clock: after midnight in Turkey UTC is still on the day before.

After AvenoxBeyin 3.36.0 (#2069, #2071), MIT License, Copyright (c) 2026 Avenox.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_compact as compact  # noqa: E402
import beyin_v3_ingest_server as ingest  # noqa: E402

ISTANBUL = timezone(timedelta(hours=3))


class Clock(datetime):
    """01:30 on 1 January in Istanbul, 22:30 on 31 December in UTC."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 31, 22, 30, tzinfo=tz) if tz else cls(2027, 1, 1, 1, 30)

    def astimezone(self, tz=None):
        moved = super().astimezone(tz or ISTANBUL)
        return type(self)(*moved.timetuple()[:6], tzinfo=moved.tzinfo)


class LocalDayTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-local-day-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_the_archive_month_is_the_local_one(self):
        folder = self.root / 'vault' / '🔮 850-Companion'
        folder.mkdir(parents=True)
        (self.root / 'state').mkdir()
        cards = ''.join(f'## 2026-12-{day:02} 09:00\n\n{"dolgu " * 200}\n\n' for day in range(28, 8, -1))
        (folder / 'Last-Session.md').write_text('# Son oturum\n\n' + cards, encoding='utf-8')
        with patch.object(compact, 'datetime', Clock):
            result = compact.compact(self.root / 'vault', self.root / 'state')
        self.assertEqual(result['files']['Last-Session.md']['status'], 'compacted', result)
        self.assertEqual([path.name for path in (folder / 'Arşiv').glob('*.md')], ['Last-Session-2027-01.md'])

    def test_a_capture_from_the_phone_is_named_after_the_local_time(self):
        (self.root / 'vault').mkdir()
        with patch.object(ingest, 'datetime', Clock):
            path = ingest.save_capture(self.root / 'vault', 'Gece notu')[0]
        self.assertTrue(path.name.startswith('20270101-013000'), path.name)
        self.assertIn('created_at: 2027-01-01T01:30:00+03:00', path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
