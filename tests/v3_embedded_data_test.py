"""A picture's data inside a note is not text: search and the chat get the note's words, the note keeps its picture.

After AvenoxBeyin 3.42.0, MIT License, Copyright (c) 2026 Avenox.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from beyin_v3 import without_embedded_data  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402

PICTURE = '![balkon](data:image/png;base64,' + 'iVBORw0KGgoAAAANSUhEUgAA' * 300 + '==)'
DRAWING = '```compressed-json\n' + ('N4KAkARALgngDgUwgLgAQQQDwMYEMA2AlgCYBOuA7hAD\n' * 40) + '```'


class EmbeddedDataTest(unittest.TestCase):
    def test_the_words_stay_and_the_data_goes(self):
        for data, left in ((PICTURE, '![balkon](data:image/png;base64,…)'), (DRAWING, '```compressed-json…```')):
            self.assertEqual(without_embedded_data(f'Ölçü 320 cm.\n\n{data}\n\nMalzeme: iroko.'), f'Ölçü 320 cm.\n\n{left}\n\nMalzeme: iroko.')
        for text in ('data:image/png;base64,iVBORw0KGgo=', 'a' * 5000, '```json\n{}\n```', ''):
            self.assertEqual(without_embedded_data(text), text)

    def test_a_note_with_a_picture_gives_its_words_to_search_and_keeps_its_file(self):
        with tempfile.TemporaryDirectory(prefix='beyin-resim-') as temp:
            vault, state = Path(temp).resolve() / 'vault', Path(temp).resolve() / 'state'
            (vault / 'notes').mkdir(parents=True)
            note = vault / 'notes/balkon.md'
            note.write_text(f'---\ntitle: Balkon çizimi\n---\n{PICTURE}\n\nBalkon malzemesi iroko.\n', encoding='utf-8', newline='\n')
            before = note.read_bytes()
            engine = SyncEngine(vault, state)
            engine.sync()
            [record] = engine.store.retrieve('balkon malzemesi', limit=5, budget_chars=8000)['records']
            self.assertIn('iroko', record['text'])
            self.assertNotIn('iVBORw0KGgo', record['text'])
            self.assertLess(len(record['text']), 200)
            self.assertEqual(note.read_bytes(), before)
            self.assertEqual(engine.sync().get('indexed'), 1, 'a second sync leaves it as it is')


if __name__ == '__main__':
    unittest.main()
