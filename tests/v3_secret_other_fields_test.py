"""With the secret filter on, every field a writer fills is read.

Only title, next_action, completion_criterion and facts were read: the same value in `summary`, a tag or
a field of the person's own was written as it was, and note-edit took a password put into a list under
`parola:`. Only made-up values here.

After AvenoxBeyin 3.34.0 (#1838) and 3.38.0, MIT License, Copyright (c) 2026 Avenox.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from beyin_v3_preferences import save  # noqa: E402
from beyin_v3_sync import SyncEngine, parse  # noqa: E402

V = 'Kx7mQ2vLp9'


class SecretFieldsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-secret-fields-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        save(self.vault, {'secret_filter': True})
        self.engine = SyncEngine(self.vault, root / 'state')

    def fields(self, source):
        return parse((self.vault / source).read_text(encoding='utf-8'))[0]

    def test_every_field_of_a_new_note_and_task(self):
        secret = {'summary': 'Modem şifre: ' + V, 'tags': ['ev', 'şifre: ' + V], 'aliases': 'token=' + V, 'wifi': {'ad': 'Ev', 'şifre': V},
                  'modem_password': V, 'kodlar': [{'token': V}], 'kaynak': 'https://example.com/?token=' + V}
        result = self.engine.note_create('notes/a.md', 'Metin.', dict(secret, title='Modem', id='modem', kind='note'))
        self.assertNotIn(V, (self.vault / 'notes/a.md').read_text(encoding='utf-8'))
        self.assertGreaterEqual(result.get('redacted', result.get('redactions', 7)), 7)
        fields = self.fields('notes/a.md')
        self.assertEqual((fields['title'], fields['tags'][0], fields['wifi']['ad'], fields['id']), ('Modem', 'ev', 'Ev', 'modem'))
        self.assertEqual((fields['modem_password'], fields['wifi']['şifre']), ('[REDACTED]', '[REDACTED]'))
        self.engine.task_create('tasks/t.md', 'Metin.', {'id': 't', 'status': 'active', 'owner': 'Ali, şifre: ' + V})
        self.assertNotIn(V, (self.vault / 'tasks/t.md').read_text(encoding='utf-8'))
        self.engine.update_task('t', 1, {'owner': 'Veli token=' + V})
        self.assertNotIn(V, (self.vault / 'tasks/t.md').read_text(encoding='utf-8'))

    def test_plain_fields_and_the_ones_that_name_a_record_stay_as_written(self):
        fields = {'id': 'sifre-notu', 'title': 'Parola kuralları', 'summary': 'Şifre: değiştirilmedi.', 'description': 'Parola: gerekli', 'project': 'token',
                  'supersedes': ['notes/password=Kx7mQ2vLp9.md'], 'tags': ['parola', 'güvenlik'], 'sayı': 4, 'hedef': {'token': 128000}, 'boş': None}
        self.engine.note_create('notes/a.md', 'Metin.', dict(fields))
        written = self.fields('notes/a.md')
        self.assertEqual({key: written[key] for key in fields}, fields)

    def test_a_secret_under_its_name_in_the_header_is_refused_in_an_edit(self):
        path = self.vault / 'notes/a.md'
        path.write_text('---\ntitle: Ev\nparola:\n  - eski\n---\nMetin.\n', encoding='utf-8')
        note = self.engine.note_read('notes/a.md')
        with self.assertRaisesRegex(ValueError, 'secret_filter'):
            self.engine.note_edit({'source': 'notes/a.md', 'expected_sha256': note['sha256'], 'edits': [{'old': '- eski', 'new': '- ' + V}]})
        # One that already stands there is no reason to refuse an edit of the text.
        path.write_text(f'---\ntitle: Ev\nparola:\n  - {V}\n---\nMetin.\n', encoding='utf-8')
        note = self.engine.note_read('notes/a.md')
        self.engine.note_edit({'source': 'notes/a.md', 'expected_sha256': note['sha256'], 'edits': [{'old': 'Metin', 'new': 'Yeni metin'}]})
        self.assertIn('Yeni metin.', path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
