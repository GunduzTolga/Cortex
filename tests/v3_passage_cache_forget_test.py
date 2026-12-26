"""The words of a note that was deleted or made private leave the search cache after the next turn.

passages.json keeps other pools' entries within a bound, so such a note's words could stay on the
disk until the cache held twice the vault. Nothing found them, but they were there.

After AvenoxBeyin 3.33.0 (#1534), MIT License, Copyright (c) 2026 Avenox.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_passage as passage  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402


class ForgetTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-passage-forget-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        (self.vault / 'notes').mkdir(parents=True)
        for number in range(6):
            self.write(f'n{number}', f'Sıradan not {number}, bahçe ve sulama.')
        self.write('sil', 'Silinecek sözcük: turkuazkomp.')
        self.write('gizle', 'Gizlenecek sözcük: eflatunkomp.')
        self.engine = SyncEngine(self.vault, self.state)
        self.turn()

    def write(self, name, text, header=''):
        (self.vault / f'notes/{name}.md').write_text((f'---\n{header}\n---\n' if header else '') + text + '\n', encoding='utf-8')

    def turn(self):
        """What the worker at the end of an agent turn does."""
        self.engine.sync()
        passage.warm(self.engine.store)

    def cache(self):
        return (self.state / passage.CACHE_NAME).read_text(encoding='utf-8')

    def test_the_words_of_a_deleted_and_of_a_hidden_note_go(self):
        self.assertIn('turkuazkomp', self.cache())
        self.assertIn('eflatunkomp', self.cache())
        (self.vault / 'notes/sil.md').unlink()
        self.write('gizle', 'Gizlenecek sözcük: eflatunkomp.', 'özel: true')
        self.write('n0', 'Sıradan not 0, artık yalnız kavun.')
        self.turn()
        for word in ('turkuazkomp', 'eflatunkomp'):
            self.assertNotIn(word, self.cache())
        self.assertIn('kavun', self.cache())
        self.assertEqual(len(json.loads(self.cache())['records']), 6)

    def test_a_prompt_of_another_scope_keeps_the_rest(self):
        store = self.engine.store
        store.context_for('claude', 'bahçe sulama', strict=True, audience='public')
        self.assertIn('turkuazkomp', self.cache())


if __name__ == '__main__':
    unittest.main()
