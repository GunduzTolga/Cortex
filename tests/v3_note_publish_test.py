"""A new note never replaces a file another program published in the meantime.

From AvenoxBeyin 3.30.0, MIT License, Copyright (c) 2026 Avenox. Obsidian, Yakala and sync clients
write into the vault without the note writer's lock. note-edit (creating), note-create, task-create,
receipt and the journal replay checked that the name was free and then renamed over it, so a file
that appeared in between was lost without a backup.
"""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_notes as notes
import beyin_v3_sync as sync
from beyin_v3 import RevisionConflict

OTHER = b'published by another program\n'


@contextlib.contextmanager
def without_hard_links():
    """exFAT and some network folders refuse a hard link."""
    with patch.object(os, 'link', side_effect=OSError(95, 'not supported'), create=True):
        yield


VOLUMES = (contextlib.nullcontext, without_hard_links)


class NewNotePublishTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='v3-note-publish-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        self.vault.mkdir()
        (self.vault / 'ref.md').write_text('Sentetik kaynak.\n', encoding='utf-8')
        self.engine = sync.SyncEngine(self.vault, self.state)

    def leftovers(self):
        return [path for path in self.vault.rglob('.beyin-*') if path.name != notes.LOCAL_DIRECTORY]

    def after_the_last_look(self, path):
        """note-edit looks at the name twice before it writes; the other program is just behind."""
        original, looks = notes._bytes, []

        def look(target):
            found = original(target)
            looks.append(target)
            if len(looks) == 2:
                self.assertIsNone(found)
                path.write_bytes(OTHER)
            return found
        return patch.object(notes, '_bytes', look)

    def before_the_write_of(self, folder):
        """The other program publishes when the journaled writer has made its last check."""
        original = sync.atomic

        def write(path, text, **options):
            if Path(path).parent == self.vault / folder:
                Path(path).parent.mkdir(exist_ok=True)
                Path(path).write_bytes(OTHER)
            return original(path, text, **options)
        return patch.object(sync, 'atomic', write)

    def test_a_creating_note_edit_leaves_the_other_file(self):
        for index, volume in enumerate(VOLUMES):
            source = f'notes/edit-{index}.md'
            with self.subTest(volume=volume.__name__), volume():
                (self.vault / 'notes').mkdir(exist_ok=True)
                with self.after_the_last_look(self.vault / source):
                    with self.assertRaises(notes.NoteConflict) as caught:
                        self.engine.note_edit({'source': source, 'expected_sha256': None, 'content': 'mine\n'})
                self.assertNotIsInstance(caught.exception, notes.NotePartialWrite)
                self.assertEqual((self.vault / source).read_bytes(), OTHER)
                self.assertEqual(self.leftovers(), [])

    def test_note_create_task_create_and_receipt_leave_the_other_file(self):
        writes = (
            ('notes', lambda i: self.engine.note_create(f'notes/new-{i}.md', 'mine')),
            ('tasks', lambda i: self.engine.task_create(f'tasks/new-{i}.md', 'mine', {
                'id': f'new-{i}', 'owner': 'Sentetik', 'status': 'active', 'title': 'Yeni'})),
            ('receipts', lambda i: self.engine.receipt(f'new-{i}', 'Sentetik sonuç.', ['ref.md'], 'claude')),
        )
        for index, volume in enumerate(VOLUMES):
            for folder, write in writes:
                with self.subTest(volume=volume.__name__, folder=folder), volume():
                    before = set((self.vault / folder).glob('*.md'))
                    with self.before_the_write_of(folder), self.assertRaises(RevisionConflict):
                        write(index)
                    made, = set((self.vault / folder).glob('*.md')) - before
                    self.assertEqual(made.read_bytes(), OTHER)
                    self.assertEqual(self.leftovers(), [])
                    # A write the caller was told had failed is not replayed later.
                    self.assertEqual(list(self.engine.journal.glob('*.json')), [])
                    made.unlink()

    def test_the_replay_of_an_interrupted_creation_leaves_the_other_file(self):
        entry = self.engine.journal / (sync._hash('notes/late.md') + '.json')
        entry.write_text(json.dumps({'source': 'notes/late.md', 'old_hash': None, 'content': 'mine\n',
                                     'kind': 'note'}), encoding='utf-8')
        with self.before_the_write_of('notes'):
            self.engine.sync()
        self.assertEqual((self.vault / 'notes/late.md').read_bytes(), OTHER)
        # The next sync sees another text under the name: that text wins and the entry is set aside.
        report = self.engine.sync()
        self.assertEqual((self.vault / 'notes/late.md').read_bytes(), OTHER)
        self.assertTrue(any(item.get('kind') == 'journal' for item in report['warnings']), report)
        self.assertEqual(list(self.engine.journal.glob('*.json')), [])

    def test_a_new_note_is_one_complete_ordinary_file(self):
        for index, volume in enumerate(VOLUMES):
            with self.subTest(volume=volume.__name__), volume():
                for source, result in (
                        (f'notes/a-{index}.md', lambda s: self.engine.note_edit(
                            {'source': s, 'expected_sha256': None, 'content': 'içerik\n'})['status']),
                        (f'notes/b-{index}.md', lambda s: self.engine.note_create(s, 'içerik')['status'])):
                    self.assertIn(result(source), ('written', 'succeeded'))
                    self.assertIn('içerik\n', (self.vault / source).read_text(encoding='utf-8'))
                    self.assertEqual((self.vault / source).stat().st_nlink, 1)
        self.assertEqual(self.leftovers(), [])

    def test_a_failed_publication_leaves_no_empty_note(self):
        original = os.replace

        def refuse(source, target):
            if Path(target).suffix == '.md':
                raise OSError(5, 'I/O error')
            return original(source, target)
        with without_hard_links(), patch.object(os, 'replace', refuse), patch.object(os, 'rename', refuse):
            with self.assertRaises(OSError):
                self.engine.note_edit({'source': 'notes/x.md', 'expected_sha256': None, 'content': 'x\n'})
        self.assertFalse((self.vault / 'notes/x.md').exists())
        self.assertEqual(self.leftovers(), [])


if __name__ == '__main__':
    unittest.main()
