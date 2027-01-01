"""A write request that holds text under a name its command does not read is refused, not answered with "succeeded".

After AvenoxBeyin 3.44.2, MIT License, Copyright (c) 2026 Avenox. Runs the installed engine.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import inherited_env, install


class RequestFieldsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='beyin-request-fields-')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.vault, home = root / 'vault', root / 'home'
        self.vault.mkdir()
        home.mkdir()
        self.env = inherited_env(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / 'appdata'),
                                 LOCALAPPDATA=str(home / 'localappdata'), BEYIN_V3_NO_SPAWN='1', PYTHONIOENCODING='utf-8')
        installed = install(self.vault, root / 'state', self.env)
        self.assertEqual(installed.returncode, 0, installed.stderr.decode('utf-8', errors='replace'))

    def run_with(self, command, payload):
        done = subprocess.run([sys.executable, str(self.vault / 'beyin.py'), command, '--file', '-'], cwd=self.vault, env=self.env,
                              capture_output=True, timeout=120, input=json.dumps(payload).encode('utf-8'))
        return done.returncode, (done.stdout + done.stderr).decode('utf-8', errors='replace')

    def files(self):
        return {path.relative_to(self.vault).as_posix(): path.read_bytes() for path in self.vault.rglob('*.md') if path.is_file()}

    def refused(self, command, payload, name):
        before = self.files()
        code, said = self.run_with(command, payload)
        self.assertEqual(code, 1, said)
        self.assertIn(f'has unknown field: {name}', said)
        self.assertIn('nothing was written', said)
        self.assertEqual(self.files(), before)
        return said

    def test_text_under_a_wrong_name_is_refused_and_nothing_is_written(self):
        note = {'source': 'notes/a.md', 'text': 'Merhaba'}
        self.refused('note-create', {**note, 'icerik': 'KAYBOLAN METIN'}, 'icerik')
        # Most of all this one: the note would have been written as an open one.
        self.refused('note-create', {**note, 'visibility': 'private'}, 'visibility')
        self.refused('task-create', {**note, 'source': 'tasks/a.md', 'metadata': {'id': 'a'}, 'due_at': '2027-01-05'}, 'due_at')
        receipt = {'event_id': 'e1', 'summary': 'Özet', 'refs': []}
        self.refused('receipt', {**receipt, 'ogrenilen': 'KAYBOLAN DERS'}, 'ogrenilen')
        self.assertEqual(self.run_with('note-create', {**note, 'ek': '', 'baska': None})[0], 0, 'an empty field loses nothing')
        self.refused('note-edit', {'source': 'notes/a.md', 'expected_sha256': '0' * 64,
                                   'edits': [{'old': 'Merhaba', 'new': 'Selam', 'sonra': 'KAYBOLAN EK'}]}, 'sonra')
        self.refused('task-update', {'id': 'a', 'expected_revision': 1, 'changes': {'status': 'done'}, 'not': 'bitti'}, 'not')

    def test_a_value_in_the_place_of_a_name_is_not_repeated(self):
        said = self.refused('note-create', {'source': 'notes/a.md', 'text': 'x', 'uzun bir cümle, yanlış yerde': 1}, '?')
        self.assertNotIn('yanlış yerde', said)


if __name__ == '__main__':
    unittest.main()
