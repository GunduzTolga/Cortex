"""A bare "token" label in a sentence names a word, not a credential.

Ported from AvenoxBeyin 3.29.0 (#1535, issue #1530), MIT License, Copyright (c) 2026 Avenox.
The secret filter read the word after "token:" as its value, so a note that counts its tokens ("5,2 bin
token: özetlemeden sonra") or quotes an error message ("is not a single token: {token_ids}") could not
be edited: every note-edit of it was refused. Cortex exempts less than Avenox: the word must stand
bare, so a quoted value, a quoted label ("token": "...") and an upper-case TOKEN: keep masking.
"""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from beyin_v3_preferences import save
from beyin_v3_secrets import redact
from beyin_v3_sync import SyncEngine

PROSE = (
    'Not: dosya yaklaşık 5,2 bin token: özetlemeden sonra sonu kesilir.',
    'Kod: raise ValueError(f"{label!r} is not a single token: {token_ids}")',
    'Not: the file holds about 5,2k token: summary after trimming.',
    'Not: dosya yaklaşık 5,2 bin token sonra sonu kesilir.',
    'Token: özetlemeden sonra', 'token: özetlemeden.', 'token: summarization, sonra', '(token: özetlemeden)',
    'token: {yer_tutucu} yazılır', 'bin token: özetlemeden\nsonraki satır', 'token: MÜŞTERİLERE göre',
)
CREDENTIALS = (
    ('token=abcdefgh,mode=fast', 'abcdefgh'),
    ('token=ozetlemeden', 'ozetlemeden'),
    ('token := özetlemeden', 'özetlemeden'),
    ('token => ozetlemeden', 'ozetlemeden'),
    ('token: Xy7kL9amN2pQ4zR8', 'Xy7kL9amN2pQ4zR8'),
    ('token: ghp_' + 'a' * 36, 'ghp_' + 'a' * 36),
    ('GITHUB_TOKEN=Xy7kL9amN2pQ4zR18', 'Xy7kL9amN2pQ4zR18'),
    ('GITHUB_TOKEN: ozetlemeden', 'ozetlemeden'),
    ('TOKEN: ozetlemeden', 'ozetlemeden'),
    ('access_token: Xy7kL9amN2pQ4zR18', 'Xy7kL9amN2pQ4zR18'),
    ('access_token: abcdefghijklmn', 'abcdefghijklmn'),
    ('access token: abcdefghijklmn', 'abcdefghijklmn'),
    ('{"token": "synthetic_token_val_123"}', 'synthetic_token_val_123'),
    ('{"token": "ozetlemeden"}', 'ozetlemeden'),
    ('token: "ozetlemeden"', 'ozetlemeden'),
    ('token: `ozetlemeden`', 'ozetlemeden'),
    ('token := Xy7kL9amN2pQ4zR18', 'Xy7kL9amN2pQ4zR18'),
    # A long lower-case run (a 16-letter app password, a hex digest without a digit), a digit or a
    # mixed-case word may each be generated: every one of them keeps the masking on its own.
    ('token: qwertyuiasdfghjk', 'qwertyuiasdfghjk'),
    ('token: deadbeefcafebabedeadbeefcafebabe', 'deadbeefcafebabe'),
    ('token: abc123def456', 'abc123def456'),
    ('token: deadbeef0123', 'deadbeef0123'),
    ('token: XyzAbcDefGhi', 'XyzAbcDefGhi'),
    ('Token: aBcDeFgHiJ', 'aBcDeFgHiJ'),
    # The word must end where the value does, and a placeholder holds a name, not a key.
    ('token: ozetleme-Xy7kL9am', 'Xy7kL9am'),
    ('token: {ad}Xy7kL9amN2pQ', 'Xy7kL9amN2pQ'),
    ('token: {Xy7kL9amN2pQ}', 'Xy7kL9amN2pQ'),
    ('token: ozetlemeden,mode=fast', 'ozetlemeden'),
)


class SecretTokenLabelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-token-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.state = root / 'state'

    def test_a_bare_token_label_that_names_a_word_stays_text(self):
        for text in PROSE:
            nested = json.dumps(text, ensure_ascii=False)
            # Jev reads a note as JSON, and a card as JSON inside JSON: refused there, every
            # question that finds the note would fail.
            for form in (text, nested, json.dumps(nested, ensure_ascii=False)):
                with self.subTest(text=form):
                    self.assertEqual(redact(form, self.state), (form, 0))

    def test_a_credential_shaped_value_and_an_assignment_keep_masking(self):
        for text, secret in CREDENTIALS:
            with self.subTest(text=text):
                filtered, count = redact(text, self.state)
                self.assertGreaterEqual(count, 1, filtered)
                self.assertNotIn(secret, filtered)

    def test_the_word_hides_no_secret_that_follows_it(self):
        value = 'Xy7kL9amN2pQ4zR18'
        for text in (f'token: ozetleme\nAPI_KEY={value}', f'token: ozetleme token: {value}',
                     f'token: token: {value}', f'bin token: özetlemeden\npassword={value}',
                     json.dumps(f'token: ozetleme\nAPI_KEY={value}')):
            with self.subTest(text=text):
                filtered, count = redact(text, self.state)
                self.assertGreaterEqual(count, 1)
                self.assertNotIn(value, filtered)

    def test_a_metadata_field_named_token_keeps_masking_its_word(self):
        save(self.vault, {'secret_filter': True})
        engine = SyncEngine(self.vault, self.state)
        engine.note_create('notes/facts.md', 'Sentetik not.', {'facts': {'token': 'ozetlemeden'}})
        self.assertNotIn('ozetlemeden', (self.vault / 'notes/facts.md').read_text(encoding='utf-8'))

    def test_a_note_with_a_word_is_editable_and_a_note_with_a_key_is_not(self):
        save(self.vault, {'secret_filter': True})
        engine = SyncEngine(self.vault, self.state)
        prose = 'notes/prose.md'
        engine.note_create(prose, 'Not: dosya yaklaşık 5,2 bin token: özetlemeden sonra\nilk\n')
        result = engine.note_edit({'source': prose, 'expected_sha256': engine.note_read(prose)['sha256'],
                                   'edits': [{'old': 'ilk', 'new': 'son'}]})
        self.assertEqual(result['status'], 'written')
        self.assertIn('token: özetlemeden sonra\nson', (self.vault / prose).read_text(encoding='utf-8'))
        keyed = self.vault / 'notes/keyed.md'
        keyed.write_text('Not: token: ghp_' + 'a' * 36 + '\nilk\n', encoding='utf-8')
        before = keyed.read_bytes()
        with self.assertRaisesRegex(ValueError, 'secret_filter rejected'):
            engine.note_edit({'source': 'notes/keyed.md',
                              'expected_sha256': engine.note_read('notes/keyed.md')['sha256'],
                              'edits': [{'old': 'ilk', 'new': 'son'}]})
        self.assertEqual(keyed.read_bytes(), before)

    def test_a_long_run_of_labels_is_read_in_linear_time(self):
        def seconds(text):
            started = time.perf_counter()
            redact(text, self.state)
            return time.perf_counter() - started
        plain = min(seconds('kelime ' * 15000) for _ in range(3))
        for text in ('token: ' * 20000, 'token: ozetleme ' * 8000, 'token:ozetleme\\n' * 8000,
                     'token:' + ' ' * 100000, 'token: {' + 'a' * 100000, 'token: ' + 'ö' * 100000):
            with self.subTest(text=text[:16], length=len(text)):
                self.assertLess(min(seconds(text) for _ in range(2)), 150 * plain + 1)


if __name__ == '__main__':
    unittest.main()
