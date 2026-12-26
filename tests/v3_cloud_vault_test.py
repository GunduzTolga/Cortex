"""A vault in OneDrive, Dropbox or Google Drive on Windows: a managed file is not a link.

Those services mark every file and folder with a reparse point whose tag names no other path
(IO_REPARSE_TAG_CLOUD_*). An os.scandir entry always carries that tag, os.lstat carries it while the
service is not running, and Google Drive's disk reports no link count or file number. A check for
"any reparse point" took such a note for a junction and refused to write it. Only a tag with
Windows' own name-surrogate bit (symlink, junction) can lead somewhere else.

After AvenoxBeyin 3.37.0 (26e9d0c6, 2ccc90a8), MIT License, Copyright (c) 2026 Avenox. The services
are imitated here; nothing in this file has run on a real cloud folder.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3  # noqa: E402
import beyin_v3_duzeltme as duzeltme  # noqa: E402
import beyin_v3_update as update  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402

CLOUD, ONEDRIVE_OLD, SYMLINK, JUNCTION, WSL_LINK = 0x9000601A, 0x80000021, 0xA000000C, 0xA0000003, 0xA000001D


class Info:
    """An os.stat_result with some fields as Windows reports them."""

    def __init__(self, info, **fields):
        self.__dict__.update(fields, _info=info)

    def __getattr__(self, name):
        return getattr(self._info, name)

    def __getitem__(self, index):
        return self._info[index]


class Entry:
    def __init__(self, entry, report):
        self._entry, self._report = entry, report
        self.name, self.path = entry.name, entry.path

    def __getattr__(self, name):
        return getattr(self._entry, name)

    def __fspath__(self):
        return self.path

    def stat(self, *, follow_symlinks=True):
        return self._report(self.path, self._entry.stat(follow_symlinks=follow_symlinks), listed=True)


class Listing:
    def __init__(self, entries, report):
        self._entries, self._report = entries, report

    def __iter__(self):
        return self

    def __next__(self):
        return Entry(next(self._entries), self._report)

    def close(self):
        self._entries.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._entries.close()


@contextmanager
def cloud(folder, tag=CLOUD, stopped=False, numbers=True):
    """Everything in `folder` as a cloud service leaves it. `stopped`: os.lstat reports the tag too."""
    real_stat, real_lstat, real_scandir, top = os.stat, os.lstat, os.scandir, str(folder)

    def report(path, info, listed=False):
        path = os.path.abspath(os.fsdecode(path)) if not isinstance(path, int) else ''
        if path != top and not path.startswith(top + os.sep):
            return info
        fields = {} if numbers else {'st_ino': 0, 'st_nlink': 0}
        return Info(info, st_file_attributes=0x400, st_reparse_tag=tag if listed or stopped else 0, **fields)

    def lstat(path, **kwargs):
        return report(path, real_lstat(path, **kwargs))

    def cloud_stat(path, **kwargs):
        return report(path, real_stat(path, **kwargs))

    def scandir(path='.'):
        return real_scandir(path) if isinstance(path, int) else Listing(real_scandir(path), report)

    with patch.object(os, 'lstat', lstat), patch.object(os, 'stat', cloud_stat), patch.object(os, 'scandir', scandir):
        yield


@unittest.skipIf(os.name == 'nt', 'Windows reports the real attributes of its files')
class CloudVaultTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-cloud-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.vault, self.state = self.root / 'vault', self.root / 'state'
        (self.vault / 'notes').mkdir(parents=True)
        (self.vault / 'notes/a.md').write_text('Eski satır.\n', encoding='utf-8')
        self.engine = SyncEngine(self.vault, self.state)
        self.engine.sync()

    def modes(self):
        return (dict(), dict(stopped=True), dict(tag=ONEDRIVE_OLD, stopped=True), dict(numbers=False), dict(numbers=False, stopped=True))

    def test_notes_are_read_edited_and_created(self):
        for number, mode in enumerate(self.modes()):
            with self.subTest(mode=mode), cloud(self.vault, **mode):
                note = self.engine.note_read('notes/a.md')
                old = note['content'].splitlines()[0]
                done = self.engine.note_edit({'source': 'notes/a.md', 'expected_sha256': note['sha256'],
                                              'edits': [{'old': old, 'new': f'Yeni satır {number}.'}]})
                self.assertEqual(done['status'], 'written')
                self.assertEqual(self.engine.note_create(f'notes/yeni{number}.md', 'Metin.')['status'], 'succeeded')
                task = self.engine.task_create(f'tasks/t{number}.md', 'İş.', {'id': f't{number}', 'status': 'active', 'owner': 'ben'})
                self.assertEqual(self.engine.update_task(f't{number}', task['revision'], {'status': 'waiting'})['status'], 'waiting')
        self.assertEqual(self.engine.sync()['status'], 'succeeded')

    def test_the_correction_cues_see_the_rule_files(self):
        companion = self.vault / '🔮 850-Companion'
        companion.mkdir()
        for name in ('Core.md', 'Threads.md', 'Kurallar.md', 'Last Session.md', 'Soul.md'):
            (companion / name).write_text('# ' + name + '\n', encoding='utf-8')
        real = duzeltme.rule_signature(self.vault)
        self.assertIsNotNone(real)
        for mode in self.modes():
            with self.subTest(mode=mode), cloud(self.root, **mode):
                self.assertEqual(duzeltme.rule_signature(self.vault), real)
                duzeltme.record_prompt(self.vault, self.state, 'claude', {'session_id': 's1', 'prompt': 'yanlış yaptın, öyle değil'})
                self.assertEqual([row[1] for row in duzeltme.unsaved_sessions(self.vault, self.state)], ['claude'])

    def test_a_managed_folder_is_not_a_link_and_a_real_link_still_is(self):
        info = os.lstat(self.vault)
        for tag, link in ((0, False), (CLOUD, False), (ONEDRIVE_OLD, False), (0x9000001A, False), (SYMLINK, True),
                          (JUNCTION, True), (WSL_LINK, True)):
            with self.subTest(tag=hex(tag)):
                shown = Info(info, st_reparse_tag=tag, st_file_attributes=0x400 if tag else 0)
                self.assertIs(beyin_v3.is_link(shown), link)
                with patch.object(os, 'lstat', return_value=shown):
                    self.assertIs(beyin_v3._path_redirected('x'), link)
                    self.assertIs(update._is_link('x'), link)

    def test_a_junction_in_the_vault_is_still_refused(self):
        real = os.lstat

        def lstat(path, **kwargs):
            info = real(path, **kwargs)
            return Info(info, st_reparse_tag=JUNCTION, st_file_attributes=0x400) if str(path).endswith('notes') else info
        with patch.object(os, 'lstat', lstat), self.assertRaisesRegex(ValueError, 'junction'):
            self.engine.note_read('notes/a.md')


if __name__ == '__main__':
    unittest.main()
