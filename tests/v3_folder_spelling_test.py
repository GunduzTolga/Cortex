"""A new note under a folder the vault spells its own way (beyin_v3_sync.as_on_disk): `notes/` where the vault has
`Notes/`, on a disk that takes them for one (Windows, macOS). Until 23 December the note was written and the write failed."""
from pathlib import Path
import sys
import tempfile
import unicodedata
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template' / '.claude' / 'scripts'))
from beyin_v3_sync import SyncEngine, as_on_disk  # noqa: E402

DISK = {'': ['Notes', 'tasks'], 'Notes': ['Toplantı'], 'Notes/Toplantı': []}


def spelled(source, one_for_all=True):
    """as_on_disk against a disk of its own: `one_for_all`, it does not tell upper case from lower."""
    def key(path):
        text = unicodedata.normalize('NFC', path.relative_to('/kasa').as_posix()).replace('.', '')
        return text.casefold() if one_for_all else text

    def names(at):
        found = next((there for folder, there in DISK.items() if (folder.casefold() if one_for_all else folder) == key(at)), None)
        if found is None:
            raise FileNotFoundError(at)
        return found
    return as_on_disk('/kasa', source, names=names, same=lambda a, b: key(a) == key(b))


class SpellingTest(unittest.TestCase):
    def test_a_folder_there_under_another_spelling_is_the_one_written_in(self):
        self.assertEqual(spelled('notes/a.md'), 'Notes/a.md')
        self.assertEqual(spelled('tasks/a.md'), 'tasks/a.md', 'as asked, it stays')
        self.assertEqual(spelled('notes/' + unicodedata.normalize('NFD', 'toplantı') + '/a.md'), 'Notes/Toplantı/a.md')
        self.assertEqual(spelled('notes/yeni/daha/a.md'), 'Notes/yeni/daha/a.md', 'what is not there is made as asked')
        self.assertEqual(spelled('knowledge/a.md'), 'knowledge/a.md')

    def test_a_disk_that_tells_them_apart_keeps_two_folders(self):
        self.assertEqual(spelled('notes/a.md', one_for_all=False), 'notes/a.md')


class WrittenTest(unittest.TestCase):
    def test_a_note_and_a_task_are_written_and_read_back_whatever_the_vault_calls_the_folder(self):
        # On a disk that tells them apart (Linux) the folders are made beside; elsewhere the vault's own are used.
        with tempfile.TemporaryDirectory(prefix='v3-klasor-adi-') as folder:
            vault = (Path(folder) / 'kasa').resolve()
            for name in ('Notes', 'Tasks'):
                (vault / name).mkdir(parents=True)
                (vault / name / 'Var olan.md').write_text('# Var olan\n', encoding='utf-8')
            one = (vault / 'notes').exists()
            engine = SyncEngine(vault, Path(folder) / 'durum')
            made = [engine.note_create('notes/toplantilar/%s.md' % name, '# ' + name, {'kind': 'meeting', 'title': name}) for name in ('bir', 'iki')]
            self.assertEqual([row['source'] for row in made], [('Notes' if one else 'notes') + '/toplantilar/%s.md' % name for name in ('bir', 'iki')])
            task = engine.task_create('tasks/ara.md', '# Ara', {'id': 'ara-1', 'title': 'Ara', 'status': 'active', 'owner': 'Deniz'})
            self.assertEqual(task['source'], ('Tasks' if one else 'tasks') + '/ara.md')
            self.assertEqual({row['source'] for row in engine.store.candidates('iki')}, {made[1]['source']})


if __name__ == '__main__':
    unittest.main()
