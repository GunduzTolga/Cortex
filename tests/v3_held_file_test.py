"""A file another program holds for a moment on Windows: every writer of a vault file waits for it.

Only notes and the updater waited, 225 ms in all; a settings file or a captured card failed at once
while OneDrive or a virus scanner had it open. What somebody saves during the wait is kept.

After AvenoxBeyin 3.35.0 to 3.37.0 (#1931, #2211), MIT License, Copyright (c) 2026 Avenox. Windows'
refusal is imitated here (WinError 32).
"""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_exclusions as exclusions  # noqa: E402
import beyin_v3_preferences as preferences  # noqa: E402
import beyin_v3_projects as projects  # noqa: E402
import beyin_v3_sync as sync  # noqa: E402
import beyin_v3_yakala as yakala  # noqa: E402
from beyin_v3 import RevisionConflict  # noqa: E402
from beyin_v3_notes import NoteConflict  # noqa: E402


class HeldFileTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-held-file-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.engine = sync.SyncEngine(self.vault, root / 'state')

    def held(self, name, times=3, during=None):
        """os.replace onto `name` is refused `times` times, as while another program reads it."""
        real, seen = os.replace, []

        def replace(source, destination, **kwargs):
            if Path(destination).name == name and len(seen) < times:
                seen.append(1)
                if during and len(seen) == 1:
                    during()
                error = PermissionError(13, 'The process cannot access the file', str(destination))
                error.winerror = 32
                raise error
            return real(source, destination, **kwargs)
        waits = patch.object(sync, 'WAITS', (0.0,) * 6)
        for one in (patch.object(os, 'replace', replace), patch.object(sync, '_can_be_held', lambda: True), waits):
            one.start()
            self.addCleanup(one.stop)
        return seen

    def test_settings_and_cards_wait_too(self):
        for name, write in (('.beyin-preferences.json', lambda: preferences.save(self.vault, {'secret_filter': True})),
                            ('.beyin-projects.json', lambda: projects._save_project_scopes(self.vault, {'folders': {}})),
                            ('.beyin-exclusions.json', lambda: exclusions.save_exclusions(self.vault, [])),
                            ('kart.md', lambda: yakala._atomic_text(self.vault / 'notes/kart.md', 'metin'))):
            with self.subTest(name=name):
                seen = self.held(name)
                write()
                self.assertEqual(len(seen), 3)
                self.assertEqual([path.name for path in self.vault.rglob('.beyin-*-*')], [])

    def test_what_somebody_saves_during_the_wait_stays(self):
        path = self.vault / 'notes/a.md'
        path.write_text('Eski satır.\n', encoding='utf-8')
        note = self.engine.note_read('notes/a.md')
        self.held('a.md', during=lambda: path.write_text('Kişinin satırı.\n', encoding='utf-8'))
        with self.assertRaises(NoteConflict):
            self.engine.note_edit({'source': 'notes/a.md', 'expected_sha256': note['sha256'], 'edits': [{'old': 'Eski', 'new': 'Yeni'}]})
        self.assertEqual(path.read_text(encoding='utf-8'), 'Kişinin satırı.\n')

    def test_a_task_saved_during_the_wait_stays(self):
        self.engine.task_create('tasks/t.md', 'Metin.', {'id': 't', 'status': 'active', 'owner': 'ben'})
        path = self.vault / 'tasks/t.md'
        mine = path.read_text(encoding='utf-8') + 'Kişinin satırı.\n'
        self.held('t.md', during=lambda: path.write_text(mine, encoding='utf-8'))
        with self.assertRaises(RevisionConflict):
            self.engine.update_task('t', 1, {'status': 'done'})
        self.assertEqual(path.read_text(encoding='utf-8'), mine)
        self.assertEqual(list(self.engine.journal.glob('*.json')), [])

    def test_a_held_note_is_written_when_it_is_free_again(self):
        path = self.vault / 'notes/a.md'
        path.write_text('Eski satır.\n', encoding='utf-8')
        note = self.engine.note_read('notes/a.md')
        self.held('a.md')
        self.engine.note_edit({'source': 'notes/a.md', 'expected_sha256': note['sha256'], 'edits': [{'old': 'Eski', 'new': 'Yeni'}]})
        self.assertEqual(path.read_text(encoding='utf-8'), 'Yeni satır.\n')


if __name__ == '__main__':
    unittest.main()
