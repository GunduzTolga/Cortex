"""A word that Python's JSON reader takes for a non-finite number stays text.

From AvenoxBeyin 3.30.0 (#1687), MIT License, Copyright (c) 2026 Avenox. json.loads accepts NaN,
Infinity and 1e999; a note titled Infinity was indexed with a number as its title, and context
--json printed a bare Infinity, which no other JSON reader accepts.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template/.claude/scripts'))
from beyin_v3_sync import SyncEngine, parse


def strict(text):
    def refuse(word):
        raise ValueError('not JSON: ' + word)
    return json.loads(text, parse_constant=refuse)


class NonFiniteFrontmatterTest(unittest.TestCase):
    def test_nan_and_infinity_words_stay_text(self):
        for value in ('Infinity', '-Infinity', 'NaN', '1e999', '-1e999', 'Infinity # albüm adı'):
            with self.subTest(value=value):
                metadata, _ = parse(f'---\ntitle: {value}\n---\nGövde.\n')
                self.assertEqual(metadata['title'], value.split(' #')[0])
                json.dumps(metadata, allow_nan=False)

    def test_words_inside_values_and_json_frontmatter_stay_text(self):
        # A task update rewrites the header as JSON, so an older version may have stored a bare
        # Infinity there; a nested value must not take the whole note out of the index either.
        for header, expected in (
                ('{"title": Infinity, "score": 1e999, "x": [-Infinity]}',
                 {'title': 'Infinity', 'score': '1e999', 'x': ['-Infinity']}),
                ('x: {"a": NaN, "b": 2}', {'x': {'a': 'NaN', 'b': 2}}),
                ('x: [NaN, 1]', {'x': ['NaN', 1]}),
                ('x:\n  a: Infinity\n  b: 1', {'x': {'a': 'Infinity', 'b': 1}})):
            with self.subTest(header=header):
                metadata, _ = parse(f'---\n{header}\n---\nGövde.\n')
                self.assertEqual(metadata, expected)
                json.dumps(metadata, allow_nan=False)

    def test_finite_numbers_keep_their_type(self):
        metadata, _ = parse('---\npriority: 2 # yüksek\nscore: 1.5e3\n---\nGövde.\n')
        self.assertEqual((metadata['priority'], metadata['score']), (2, 1500.0))
        self.assertIs(type(metadata['priority']), int)

    def test_the_index_holds_strict_json(self):
        with tempfile.TemporaryDirectory(prefix='v3-nonfinite-') as temp:
            vault, state = Path(temp) / 'vault', Path(temp) / 'state'
            (vault / 'notes').mkdir(parents=True)
            (vault / 'notes/album.md').write_text('---\ntitle: Infinity\n---\nSentetik albüm notu.\n', encoding='utf-8')
            engine = SyncEngine(vault, state)
            self.assertEqual(engine.sync()['status'], 'succeeded')
            context = engine.store.context_for('claude', 'sentetik albüm notu')
            self.assertEqual([item['title'] for item in context['records']], ['Infinity'])
            strict(json.dumps(context))
            with engine.store._connect() as db:
                for (payload,) in db.execute('SELECT payload FROM records'):
                    strict(payload)


if __name__ == '__main__':
    unittest.main()
