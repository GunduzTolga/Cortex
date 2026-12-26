"""Four places where a file was lost, moved or not read without a word.

- companion-compact archived a file, or into an archive, with an unresolved git merge in it: settling the
  merge by one side afterwards drops the cards that were moved.
- The first line of secret-patterns.txt was not masked when Notepad saved the file with its BOM.
- A power cut inside an index write left a journal only a writable connection can roll back, so the MCP
  server, which opens the index read-only, called the vault "not installed" until the next sync.

After AvenoxBeyin 3.34.0, 3.35.0 and 3.36.0 (#2137), MIT License, Copyright (c) 2026 Avenox.
"""
from contextlib import closing
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_compact as compact  # noqa: E402
from beyin_v3 import MemoryStore  # noqa: E402
from beyin_v3_secrets import redact  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402

CARDS = '# Son oturum\n\n' + ''.join(f'## 2026-12-{day:02} 09:00\n\n{"dolgu " * 200}\n\n' for day in range(28, 8, -1))
HALF = "import os, sqlite3, sys\ndb = sqlite3.connect(sys.argv[1])\ndb.execute('PRAGMA cache_size=1')\ndb.execute('BEGIN IMMEDIATE')\n" \
       "for i in range(300):\n    db.execute('INSERT INTO metadata VALUES (?,?)', ('k%d' % i, 'x' * 4000))\nos._exit(9)\n"


class SmallGuardsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-small-guards-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.vault, self.state = self.root / 'vault', self.root / 'state'
        self.folder = self.vault / '🔮 850-Companion'
        self.folder.mkdir(parents=True)
        self.state.mkdir()

    def compact(self, text):
        (self.folder / 'Last-Session.md').write_text(text, encoding='utf-8')
        return compact.compact(self.vault, self.state)['files']['Last-Session.md']

    def test_an_open_merge_in_the_file_moves_nothing(self):
        text = CARDS.replace('## 2026-12-20', '<<<<<<< HEAD\n## 2026-12-20').replace('## 2026-12-18', '=======\nöbür taraf\n>>>>>>> diger\n## 2026-12-18')
        result = self.compact(text)
        self.assertEqual(result['status'], 'needs_attention', result)
        self.assertIn('git', result['reason'])
        self.assertEqual((self.folder / 'Last-Session.md').read_text(encoding='utf-8'), text)
        self.assertFalse((self.folder / 'Arşiv').exists())

    def test_an_open_merge_in_the_archive_moves_nothing_and_a_quoted_one_does_not_count(self):
        self.assertEqual(self.compact(CARDS)['status'], 'compacted')
        archive = next((self.folder / 'Arşiv').glob('Last-Session-*.md'))
        whole = archive.read_text(encoding='utf-8')
        head, record = whole[:whole.index('## 20')], whole[whole.index('## 20'):]
        merge = f'{head}<<<<<<< HEAD\n{record}=======\n{record}>>>>>>> diger\n'
        archive.write_text(merge, encoding='utf-8')
        result = self.compact(CARDS)
        self.assertEqual(result['status'], 'needs_attention', result)
        self.assertEqual(archive.read_text(encoding='utf-8'), merge)
        self.assertEqual((self.folder / 'Last-Session.md').read_text(encoding='utf-8'), CARDS)
        archive.write_text(whole + '\nÖrnek:\n\n<<<<<<< HEAD\nbir\n=======\niki\n>>>>>>> diger\n', encoding='utf-8')
        self.assertEqual(self.compact(CARDS)['status'], 'compacted')

    def test_the_first_own_secret_counts_in_a_file_with_a_bom(self):
        (self.state / 'secret-patterns.txt').write_text('\ufeffgizlisoz\nikincisoz\n', encoding='utf-8')
        self.assertEqual(redact('a gizlisoz b ikincisoz', self.state), ('a [REDACTED] b [REDACTED]', 2))

    def test_a_reader_recovers_an_index_write_that_was_cut(self):
        (self.vault / 'not.md').write_text('Zirkon planı.\n', encoding='utf-8')
        engine = SyncEngine(self.vault, self.state)
        engine.sync()
        subprocess.run([sys.executable, '-c', HALF, str(engine.store.database)], check=False)
        self.assertTrue(os.path.exists(str(engine.store.database) + '-journal'))
        store = MemoryStore(self.state, self.vault, read_only=True)
        self.assertEqual([record['source'] for record in store.retrieve('zirkon planı')['records']], ['not.md'])
        # Closed, not only committed: left to the garbage collector, Windows will not delete the open file.
        with closing(sqlite3.connect(engine.store.database)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM metadata WHERE key LIKE 'k%' AND LENGTH(value) = 4000").fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
