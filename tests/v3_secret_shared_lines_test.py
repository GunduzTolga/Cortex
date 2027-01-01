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
SHAPES = json.loads((ROOT / 'tests/fixtures/v3/anahtar-bicimleri.json').read_text(encoding='utf-8'))


def built(parts):
    """The key of one shape: [text, n] stands for the text repeated up to n characters."""
    return ''.join(part if isinstance(part, str) else (part[0] * part[1])[:part[1]] for part in parts)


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

    def test_a_key_of_a_known_shape_is_masked_wherever_it_stands(self):
        for name, parts in SHAPES.items():
            if name == '_':
                continue
            with self.subTest(name=name):
                key = built(parts)
                self.assertEqual(secrets.redact(f'Bunu {key} ile dene.', self.state), ('Bunu [REDACTED] ile dene.', 1))
                self.assertEqual(secrets.credentials('Bunu ' + key), [(5, 'key')])
                self.assertEqual(secrets.redact('x' + key, self.state)[1], 0, 'the middle of a longer word is no key')

    def test_the_longer_of_two_own_words_goes_first(self):
        Path(self.state, 'secret-patterns.txt').write_text('Ayşe\nAyşe Demir\n', encoding='utf-8')
        self.assertEqual(secrets.redact('Ayşe Demir aradı, Ayşe geldi.', self.state), ('[REDACTED] aradı, [REDACTED] geldi.', 2))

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
