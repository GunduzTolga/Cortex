"""The per-turn search reads only the notes it delivers, while sync's own signature of the rest holds.

A signature may only save a read: every delivered note is read from disk again before it goes into
the prompt. An undelivered rewrite that keeps size and times can still affect the ranking.

Adapted from AvenoxBeyin 3.31.0 (#1726, #1534) and 3.37.0 (#2575), MIT License, Copyright (c) 2026 Avenox.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
import beyin_v3 as runtime  # noqa: E402
import beyin_v3_passage as passage  # noqa: E402
import beyin_v3_sync as sync  # noqa: E402

_time_ns = time.time_ns
QUERY = 'nebula kalibrasyon planı'


def weak_signature(st):
    """A filesystem whose stat cannot see a rewrite that restores size and mtime."""
    return (st.st_size, st.st_mtime_ns, 0, '0')


class PromptSignatureTest(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix='beyin-prompt-signature-')
        self.addCleanup(sandbox.cleanup)
        root = Path(sandbox.name).resolve()
        self.vault = root / 'vault'
        self.vault.mkdir()
        for module in (runtime, sync):
            patcher = patch.object(module, '_stat_signature', weak_signature)
            patcher.start()
            self.addCleanup(patcher.stop)
        for number in range(12):
            self.write(f'other-{number}', f'Bahçe sulama notu {number}: domates ve biber sırası.')
        self.note = self.write('target', 'Nebula kalibrasyon planı: önce mercek, sonra ayna ölçülür.')
        self.second = self.write('second', 'Nebula kalibrasyon planı için yedek ayna listesi hazır.')
        self.engine = sync.SyncEngine(self.vault, root / 'state')
        self.store = self.engine.store
        self.store.PASSAGE_INDEX = False  # these signatures are the older search's
        self.minutes = 0
        self.sync()
        self.sync()

    def write(self, name, text, visibility='internal'):
        path = self.vault / f'{name}.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f'---\nid: {name}\nkind: note\nvisibility: {visibility}\n---\n{text}\n'.encode())
        return path

    def sync(self):
        """Each sync runs a minute after the previous one, past the racy window."""
        self.minutes += 1
        offset = self.minutes * 60_000_000_000
        with patch.object(sync.time, 'time_ns', side_effect=lambda: _time_ns() + offset):
            self.engine.sync()

    def rewrite(self, path, old, new):
        """Replace bytes in place, keeping size and mtime."""
        st, before = path.stat(), path.read_bytes()
        after = before.replace(old.encode(), new.encode())
        self.assertNotEqual(after, before)
        self.assertEqual(len(after), len(before))
        path.write_bytes(after)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(weak_signature(path.stat()), weak_signature(st))

    def search(self):
        """The prompt context and the notes that were read for it."""
        read, original = [], runtime._read_source

        def counted(path):
            read.append(Path(path).stem)
            return original(path)
        with patch.object(runtime, '_read_source', counted):
            result = self.store.context_for('claude', QUERY, strict=True)
        return result, read

    def full(self):
        """The same search when no signature is trusted."""
        with patch.object(passage, 'signatures', lambda *_args: {}):
            return self.store.context_for('claude', QUERY, strict=True)

    def same_as_full(self, result):
        self.assertEqual(json.dumps(result, sort_keys=True), json.dumps(self.full(), sort_keys=True))

    def ids(self, result):
        return {record['id'] for record in result['records']}

    def test_an_unchanged_vault_reads_only_what_it_delivers(self):
        result, read = self.search()
        self.assertEqual(self.ids(result), {'target', 'second'})
        self.assertEqual(sorted(read), ['second', 'target'])
        self.same_as_full(result)

    def test_a_note_edited_since_the_sync_is_read(self):
        self.note.write_text(self.note.read_text(encoding='utf-8') + 'Yeni satır.\n', encoding='utf-8')
        result, read = self.search()
        self.assertEqual((self.ids(result), result['stale_count']), ({'second'}, 1))
        self.assertIn('target', read)

    def test_a_rewrite_with_the_same_size_and_times_is_not_delivered(self):
        self.rewrite(self.note, 'mercek', 'filtre')
        result, _read = self.search()
        self.assertEqual((self.ids(result), result['stale_count']), ({'second'}, 1))
        self.same_as_full(result)

    def test_a_note_made_private_is_not_delivered(self):
        # "internal" and "private " have the same length, so size and mtime stay as they were.
        self.rewrite(self.note, 'visibility: internal', 'visibility: private ')
        result, _read = self.search()
        self.assertEqual(self.ids(result), {'second'})
        self.same_as_full(result)
        self.rewrite(self.second, 'visibility: internal', 'visibility: private ')
        self.assertEqual(self.search()[0]['records'], [])

    def test_a_deleted_note_is_not_delivered(self):
        self.note.unlink()
        result, read = self.search()
        self.assertEqual((self.ids(result), result['stale_count'], read), ({'second'}, 1, ['second']))
        self.same_as_full(result)

    def test_the_search_before_it_sees_the_same_changes(self):
        self.store.PASSAGE_INDEX = True
        found = lambda: self.ids(self.store.context_for('claude', QUERY, strict=True))
        self.assertEqual(found(), {'target', 'second'})
        # Size and times as they were: only the bytes say that the note is private now, or says something else.
        self.rewrite(self.note, 'visibility: internal', 'visibility: private ')
        self.assertEqual(found(), {'second'})
        self.second.unlink()
        self.assertEqual(found(), set())

    def test_a_note_deleted_during_the_search_is_not_delivered(self):
        original = passage.build

        def build(*args, **kwargs):
            if self.note.exists():
                self.note.unlink()
            return original(*args, **kwargs)
        with patch.object(passage, 'build', build):
            result = self.store.context_for('claude', QUERY, strict=True)
        self.assertEqual(self.ids(result), {'second'})

    def test_no_signature_is_trusted_after_another_writer_or_an_update(self):
        for change in ("UPDATE metadata SET value = CAST(value AS INTEGER) + 1 WHERE key = 'records_generation'",
                       "UPDATE metadata SET value = 'x' WHERE key = 'source_signature_epoch'", 'DROP TABLE source_signatures'):
            with self.subTest(change=change):
                self.engine.sync(full=True)
                self.sync()
                with self.store._connect() as db:
                    db.execute(change)
                result, read = self.search()
                self.assertEqual(self.ids(result), {'target', 'second'})
                self.assertGreaterEqual(len(read), 14)

    def link(self, path, target):
        try:
            path.symlink_to(target, target_is_directory=target.is_dir())
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'no symlinks here: {exc}')

    def test_a_link_into_a_sensitive_folder_is_not_delivered(self):
        moved = self.vault / 'Özel' / 'target.md'
        moved.parent.mkdir()
        os.replace(self.note, moved)
        self.link(self.note, moved)
        self.assertEqual(self.ids(self.search()[0]), {'second'})
        self.assertEqual({r['source'] for r in self.store.candidates(QUERY, audience='internal')}, {'second.md'})

    def test_a_linked_folder_is_followed_to_where_it_ends(self):
        self.write('konu/alt/deep', 'Nebula kalibrasyon planı derin ayna notu.')
        self.sync()
        self.sync()
        for folder, delivered in (('Gizli', False), ('arsiv', True)):
            with self.subTest(folder):
                moved = self.vault / folder
                os.replace(self.vault / 'konu', moved)
                self.link(self.vault / 'konu', moved)
                self.assertIs('konu/alt/deep' in self.ids(self.search()[0]), delivered)
                (self.vault / 'konu').unlink()
                os.replace(moved, self.vault / 'konu')

    def test_a_link_out_of_the_vault_is_not_delivered(self):
        outside = self.vault.parent / 'target.md'
        os.replace(self.note, outside)
        self.link(self.note, outside)
        result, _read = self.search()
        self.assertEqual((self.ids(result), result['stale_count']), ({'second'}, 1))


if __name__ == '__main__':
    unittest.main()
