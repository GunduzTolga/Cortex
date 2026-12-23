"""companion-compact leaves room for the next cards in Last-Session.md.

From AvenoxBeyin 3.29.0 (#1609), MIT License, Copyright (c) 2026 Avenox. The file was cut back to
exactly its limit, so the next session's card put it over again: the opening warned, and one card
was archived at a time, session after session. Over the limit it is now cut back to 70% of it.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_compact as compact

NOW = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)


class HeadroomTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-headroom-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        self.target = self.vault / '🔮 850-Companion'
        self.target.mkdir(parents=True)
        self.state.mkdir()

    def limits(self, session, threads=8000):
        (self.state / 'companion-limits.json').write_text(
            json.dumps({'schema': 1, 'Last-Session.md': session, 'Threads.md': threads}), encoding='utf-8')

    def write(self, name, text):
        path = self.target / name
        path.write_bytes(text.encode('utf-8'))
        return path

    def run_compact(self, **options):
        return compact.compact(self.vault, self.state, now=NOW, **options)

    def test_nothing_moves_up_to_the_limit_and_one_character_more_makes_room(self):
        cards = [f'## 2026-10-{day:02} 08:00 · Test · abcdef{day:02}\n' + 'a' * 250 + '\n' for day in range(14, 0, -1)]
        text = '# Last Session\n' + ''.join(cards)
        self.limits(5000)
        for size in (4700, 5000):
            live = self.write('Last-Session.md', text.ljust(size, 'x'))
            self.assertEqual(self.run_compact()['status'], 'within_limit')
            self.assertEqual(len(live.read_bytes().decode('utf-8')), size)
        live = self.write('Last-Session.md', text.ljust(5001, 'x'))
        planned = self.run_compact(dry_run=True)['files']['Last-Session.md']
        report = self.run_compact()
        self.assertEqual(report['status'], 'compacted')
        kept = live.read_bytes().decode('utf-8')
        self.assertTrue(3100 < len(kept) <= 3500, len(kept))
        self.assertEqual(planned['chars_after'], len(kept))
        self.assertEqual(report['files']['Last-Session.md']['limit'], 5000)
        archive = (self.target / 'Arşiv/Last-Session-2026-10.md').read_text(encoding='utf-8')
        for card in cards:
            self.assertEqual((kept + archive).count(card), 1)
        self.assertIn(cards[0], kept)
        self.assertNotIn('backup', report['files']['Last-Session.md'])
        # The next cards fit without another archive run.
        live.write_bytes((kept + '## 2026-10-31 08:00 · Test\n' + 'b' * 1000 + '\n').encode('utf-8'))
        self.assertEqual(self.run_compact()['status'], 'within_limit')

    def test_the_newest_card_stays_whole_above_the_soft_target(self):
        self.limits(2000)
        latest = '## 2026-10-04 10:00\n' + 'x' * 1500 + '\n'
        live = self.write('Last-Session.md', '# Last Session\n' + latest + '## 2026-10-03 10:00\n' + 'y' * 600 + '\n')
        report = self.run_compact()
        # Over 70% but within the limit: compacted, no rewrite asked for and no backup taken.
        self.assertEqual(report['status'], 'compacted')
        self.assertNotIn('backup', report['files']['Last-Session.md'])
        self.assertIn(latest, live.read_text(encoding='utf-8'))
        self.assertEqual(self.run_compact()['status'], 'within_limit')

    def test_threads_still_stops_at_its_own_limit(self):
        self.limits(5000, threads=5000)
        updates = ''.join(f'#### 2026-10-{day:02} 08:00\nUPDATE_{day:02} ' + 'b' * 340 + '\n' for day in range(1, 21))
        live = self.write('Threads.md', '# Threads\n## Active Threads\n### Thread: A\n' + updates)
        self.assertEqual(self.run_compact()['status'], 'compacted')
        self.assertTrue(3500 < len(live.read_text(encoding='utf-8')) <= 5000)


if __name__ == '__main__':
    unittest.main()
