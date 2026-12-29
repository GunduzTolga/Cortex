"""The engine's filter and the phone's (mobile/tests/secrets.test.ts) are held to the same lines."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_secrets as secrets  # noqa: E402

LINES = json.loads((ROOT / 'tests/fixtures/v3/parola-satirlari.json').read_text(encoding='utf-8'))


class SharedLinesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='v3-parola-')
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name

    def test_what_is_masked(self):
        for line, value in LINES['gizlenir']:
            with self.subTest(line=line):
                masked, count = secrets.redact(f'önce\n{line}\nsonra', self.state)
                self.assertNotIn(value, masked)
                self.assertGreater(count, 0)

    def test_what_stays(self):
        for line in LINES['kalir']:
            with self.subTest(line=line):
                self.assertEqual(secrets.redact(line, self.state), (line, 0))

    def test_what_stops_a_sync_is_said_where_it_stands(self):
        for line, value in LINES['gizlenir']:
            found = secrets.credentials(line)
            with self.subTest(line=line):
                if any(map(str.isdigit, value)):  # one plain word is masked, but is not certain enough to hold back every note
                    self.assertIn(line.count('\n', 0, line.index(value)), [line.count('\n', 0, start) for start, _ in found])
        for line in LINES['kalir']:
            with self.subTest(line=line):
                self.assertEqual(secrets.credentials(line), [])


if __name__ == '__main__':
    unittest.main()
