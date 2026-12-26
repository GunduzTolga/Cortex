"""A secret label written with Markdown markup, or in decomposed letters, is still a label.

The filter read `şifre: V` and `şifre: **V**` but not `**şifre:** V`, `**şifre**: V`,
`__password:__ V`, "`token`: `V`" or the table row `| api_key | V |`, so the value was written to
the note as it was and Jev's check let it through. macOS file names and some PDF and web copies
spell `ş` as `s` and a mark (NFD); such a `Şifre:` was not read either. Only made-up values here.

Adapted from AvenoxBeyin 3.31.0 (#1753) and 3.33.0 (#1790), MIT License, Copyright (c) 2026 Avenox.
"""
from pathlib import Path
import json
import sys
import tempfile
import time
import unicodedata
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from beyin_v3 import MemoryStore
from beyin_v3_jev import _safe
from beyin_v3_preferences import save
from beyin_v3_secrets import redact
from beyin_v3_sync import SyncEngine

V = 'Kx7mQ2vLp9'
MASK = '[REDACTED]'

# (text, the text after redaction); {v} is the value.
ISSUE_ROWS = (
    ('şifre: {v}', MASK),
    ('şifre: **{v}**', MASK),
    ('**şifre:** {v}', '**şifre:** ' + MASK),
    ('**şifre**: {v}', '**şifre**: ' + MASK),
    ('- **password:** `{v}`', '- **password:** ' + MASK),
    ('__password:__ {v}', '__password:__ ' + MASK),
    ('| api_key | {v} |', '| api_key | ' + MASK + ' |'),
    ('`token`: `{v}`', '`token`: ' + MASK),
)
MARKED = (
    '*şifre:* {v}', '*şifre*: {v}', '_password_: {v}', '_password:_ {v}',
    '***şifre:*** {v}', '***şifre***: {v}', '**`token`**: {v}', '**`token`:** {v}',
    '==api_key:== {v}', '==api_key==: {v}', '~~password:~~ {v}', '`password:` {v}',
    '> **parola:** {v}', '> - __API key__: {v}', '1. **Şifrem** : {v}',
    '* **ŞİFRE:** {v}', '**Wi-Fi şifre:** {v}', '**api key:** {v}',
    '**DB_PASSWORD**={v}', '**token** = {v}', '**client_secret** => {v}',
    '**şifre:**\n{v}', '**şifre:**\n  {v}', '**şifre:** {v}\n**kullanıcı:** deneme',
    '**kullanıcı:** deneme **şifre:** {v} (eski)', '**şifre:** {v}, sonra',
)
TABLES = (
    '| **şifre** | {v} |', '| `api_key` | `{v}` |', '|token|{v}|', '| password | **{v}** |',
    '| parola: | {v} |', '| **parola:** | {v} |', '| ev | Şifre | {v} | eski |',
    '| api_key | {v}', '> | access token | {v} |', '| __password__ | {v} |',
    # Markdown needs a header row, so a key and value table often puts its first pair there.
    '| api_key | {v} |\n| --- | --- |\n| ad | deneme |',
    '| ad | değer |\n| --- | --- |\n| api_key | {v} |\n| not | eski |',
)
TEXT = (
    # A field that is described, not filled.
    '**API key:** Settings sayfasından alınır', '- `password`: zorunlu alan', '**Şifre:** değiştirilmeli.',
    '`token:` etiketinden sonra gelen', '- **access_token**: Required', '**Token:** özetlemeden sonra',
    '**API key:** https://example.com/keys/a1b2c3', '**password:** ${DB_PASSWORD}', '**password:** $DB_PASSWORD',
    '**API key:** `OPENAI_API_KEY`', 'Token: `OPENAI_API_KEY` okunur', '**password:** <parolan-1>',
    '**password:** ********', '**Token:** `kisa`', '**Şifre:** kısa1',
    '**Token:**\nsonraki paragrafta 2 kelime', '**password**\n\nKx7mQ2vLp9 bir örnektir',
    # Not a credential label.
    '**şifreler:** ' + V, '**API_KEY_COUNT**: ' + V, '**kullanıcı:** ' + V,
    'password** ' + V, '**' + V + '**: password',
    # Operators.
    'if (password === confirmPassword2) {', 'if password == confirmPassword2:', 'token*=multiplier22',
    'token *= multiplier22',
    # Tables: header, separator, prose, types, names, dates, addresses, templates.
    '| token | description |', '| password | gerekli |', '| api_key | string |', '| api_key | --- |',
    '|---|---|\n| :--- | ---: |', '| Parola | Zorunlu alan |', '| password | en az 12karakter |',
    '| token | getTokenCount |', '| token | özetlemeden |', '| secret_key | varchar(255) |',
    '| token | ornek-model-5-6 |', '| token | sha256-hmac |', '| password | argon2id |',
    '| token | SHA256withRSA |', '| token | 128.000 |', '| access_token | 2026-12-23T10:00 |',
    '| token | https://example.com/v2/x9y8z7k1 |', '| token | /api/v1/x9y8z7k1 |',
    '| api_key | ${API_KEY_2} |', '| api_key | OPENAI_API_KEY |', '| api_key | <api-key-2> |',
    '| password | ******** |', '| password | Kx7m |', '| password | |', '| password |\n| ' + V + ' |',
    '| token sayısı | ' + V + ' |', '| public_key | ' + V + ' |',
    'cat liste | grep token ' + V, '\\| token | ' + V + ' |',
)


class SecretMarkdownLabelsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-markdown-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.state = root / 'state'

    def test_every_row_of_the_issue_is_masked(self):
        for text, expected in ISSUE_ROWS:
            with self.subTest(text=text):
                self.assertEqual(redact(text.format(v=V), self.state), (expected, 1))

    def test_only_the_value_goes_and_a_second_pass_changes_nothing(self):
        for text in MARKED + TABLES:
            for preserve in (False, True):
                with self.subTest(text=text, preserve=preserve):
                    shown, count = redact(text.format(v=V), self.state, preserve_status=preserve)
                    self.assertEqual((shown, count), (text.format(v=MASK), 1))
                    self.assertEqual(redact(shown, self.state, preserve_status=preserve), (shown, 0))

    def test_quotes_code_and_emphasis_around_the_value_go_with_it(self):
        for value in ('`' + V + '`', '``' + V + '``', '"' + V + '"', '**' + V + '**'):
            with self.subTest(value=value):
                self.assertEqual(redact('**şifre:** ' + value, self.state), ('**şifre:** ' + MASK, 1))

    def test_no_part_of_an_unusual_value_is_left(self):
        for text, secret in (('**password:** $ecretVal9x', '$ecretVal9x'),
                             ('**password:** qwertyuiasdfghjk', 'qwertyuiasdfghjk'),
                             ('**token**: XyzAbcDefGhi', 'XyzAbcDefGhi'),
                             ('**password:** "Hunter-Example"', 'Hunter-Example'),
                             ('| password | $ecretVal9x |', '$ecretVal9x'),
                             ('| password | Summer2026 |', 'Summer2026'),
                             ('| password | a\\|b7Kx9mQ2 |', 'b7Kx9mQ2'),
                             ('| password | qwertyuiasdfghjk |', 'qwertyuiasdfghjk'),
                             ('| token | 3f2b8c1a-9d4e-4c1b-8a7f-0e1d2c3b4a5f |', '3f2b8c1a')):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state)[1], 1)
                self.assertNotIn(secret, redact(text, self.state)[0])

    def test_provider_tokens_and_inner_fields_are_masked_once(self):
        key = 'gsk_' + 'aB3d' * 13
        for text, expected in (('**Token:** ' + key, '**Token:** ' + MASK),
                               ('| token | ' + key + ' |', '| token | ' + MASK + ' |'),
                               ('**api_key**: {"token":"' + V + '"}', '**api_key**: {' + MASK + '}')):
            with self.subTest(text=text):
                shown, _ = redact(text, self.state)
                self.assertEqual(shown, expected)
                self.assertEqual(redact(shown, self.state), (shown, 0))

    def test_a_marked_label_does_not_hide_a_known_form_behind_its_first_word(self):
        bearer = 'a1' * 12
        shown, _ = redact('**secret**: kimlik/Bearer ' + bearer, self.state)
        self.assertNotIn(bearer, shown)
        self.assertEqual(redact(shown, self.state), (shown, 0))

    def test_descriptions_templates_and_other_labels_stay_text(self):
        for text in TEXT:
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_the_note_writer_masks_and_jev_refuses(self):
        save(self.vault, {'secret_filter': True})
        engine = SyncEngine(self.vault, self.state)
        body = '\n\n'.join(text.format(v=V) for text, _ in ISSUE_ROWS) + '\n'
        engine.note_create('notes/kart.md', body)
        written = (self.vault / 'notes/kart.md').read_text(encoding='utf-8')
        self.assertNotIn(V, written)
        self.assertEqual(written.count(MASK), len(ISSUE_ROWS))
        store = MemoryStore(self.state, self.vault)
        for text in [text for text, _ in ISSUE_ROWS] + ['Kurulum\n' + TABLES[-1]]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, 'advisor_sensitive_input'):
                _safe(store, ['soru', [{'id': 'c', 'statement': text.format(v=V)}]])
        # A label that ends its line has its own, older rule in the JSON form Jev also scans.
        for text in (text for text in TEXT if not text.startswith('**Token:**\n')):
            with self.subTest(text=text):
                _safe(store, ['soru', [{'id': 'c', 'statement': 'ilk\n' + text + '\nson'}]])
        # The JSON form of a note keeps its rows apart too.
        for text in ('**şifre:** {v}', TABLES[-1]):
            with self.subTest(form='json', text=text):
                self.assertNotIn(V, redact(json.dumps('ilk\n' + text.format(v=V) + '\nson', ensure_ascii=False),
                                                self.state)[0])

    def test_hostile_runs_stay_linear(self):
        def seconds(text):
            started = time.process_time()  # other programs on a busy machine do not count
            redact(text, self.state)
            return time.process_time() - started
        size = 100000
        texts = [unit * (size // len(unit)) for unit in (
            '*', '`', '|', '_', '=', '**password', '**password: ', '**password:** ', 'password:**\n', '| ', '|password|',
            '| password | a', '|password|abcdefg1x', '\\|', '|*_', 'password** ', 'password:** `a', 'password:** "',
            '_token', 'password==', '|' + ' ' * 50, nfd('ş'), nfd('Şifre: '))]
        texts += [head + unit * (size // len(unit)) + 'x' for head, unit in (
            ('password**', ' '), ('password:**', ' '), ('password:**', '\n'), ('|password|', 'a'), ('|password|', '\\|'),
            ('|password|', '\\'), ('|password', ' '), ('|', ' '), ('**password:** ', 'a1`'), ('password', '*'),
            ('password:', '*'), ('password', '`'), (nfd('Şifre: '), nfd('ş')), ('s', '\u0327\u0301'))]
        plain = min(seconds(('hello world abc ' * (size // 16 + 1))[:size]) for _ in range(3))
        for text in texts:
            with self.subTest(text=text[:24], end=text[-3:]):
                # Relative to plain text of the same length; only a scan over the bound every time is slow.
                self.assertTrue(any(seconds(text) < max(2.0, 25 * plain) for _ in range(3)))


def nfd(text):
    return unicodedata.normalize('NFD', text)


# (text, what the filter leaves of it) in the composed (NFC) spelling.
DECOMPOSED_SECRETS = (
    ('Şifre: ' + V, MASK),
    ('ŞİFRE: ' + V, MASK),
    ('Müşteri paneli, şifrem: ' + V + ' (değiştir)', 'Müşteri paneli, ' + MASK + ' (değiştir)'),
    ('**Şifre:** ' + V + ' gün içinde', '**Şifre:** ' + MASK + ' gün içinde'),
    ('| Şifre | ' + V + ' | açıklama |', '| Şifre | ' + MASK + ' | açıklama |'),
    ('<şifre>' + V + '</şifre>', '<şifre>' + MASK + '</şifre>'),
    ('DB_ŞİFRE=' + V, MASK),
    ('{"şifre": "' + V + '", "ölçü": "ağır"}', '{' + MASK + ', "ölçü": "ağır"}'),
    # The value itself starts or ends with a decomposed letter: no half letter stays behind.
    ('Şifre: Synth3ticş', MASK),
    ('parola: üç9Synth3tiç, sonra', MASK + ', sonra'),
    ('**şifre:** çSynth3ticğ', '**şifre:** ' + MASK),
    ('Şifre: ' + V + '\nAnahtar: ghp_' + 'a1B2' * 9 + ' çıktı', MASK + '\nAnahtar: ' + MASK + ' çıktı'),
)
DECOMPOSED_PROSE = (
    'Müşteri görüşmesi öğleden sonra; ölçüm sonuçları çoğaltıldı.', 'Şifre değiştirme ekranı güncellendi.',
    'Dosya yaklaşık 5,2 bin token: özetlemeden sonra', '**Şifre:** güncellendi', '| şifre | değiştirildi |',
    'Şifreler: güncel liste aşağıda', 'Parola: değişti', 'şifre: ölçüldü',
)


class DecomposedLabelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-nfd-')
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'
        self.state.mkdir()

    def test_a_decomposed_label_is_masked_like_the_composed_one(self):
        for text, expected in DECOMPOSED_SECRETS:
            with self.subTest(text=text):
                count = expected.count(MASK)
                self.assertEqual(redact(text, self.state), (expected, count))
                self.assertEqual(redact(nfd(text), self.state), (nfd(expected), count))
                self.assertEqual(redact(nfd(expected), self.state), (nfd(expected), 0))

    def test_decomposed_prose_stays_as_written(self):
        for text in DECOMPOSED_PROSE:
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))
                self.assertEqual(redact(nfd(text), self.state), (nfd(text), 0))
        for text in ('Şifre: değiştirildi.', 'Şifrem: güncellendi.'):
            self.assertEqual(redact(nfd(text), self.state, preserve_status=True), (nfd(text), 0))

    def test_a_short_decomposed_value_stays_masked(self):
        # The text as written holds eight characters, so these were masked before; only a word is let through.
        for text in ('password: üçşğö12', 'Parola: Ağ12xYz'):
            self.assertEqual(redact(nfd(text), self.state)[1], 1, text)

    def test_custom_literals_match_in_either_form(self):
        for stored in ('gizliçözümkodu', nfd('gizliçözümkodu')):
            (self.state / 'secret-patterns.txt').write_text(stored + '\n', encoding='utf-8')
            for text in ('Şu gizliçözümkodu öğesi', nfd('Şu gizliçözümkodu öğesi')):
                with self.subTest(stored=ascii(stored), text=ascii(text)):
                    shown, count = redact(text, self.state)
                    self.assertEqual((unicodedata.normalize('NFC', shown), count), ('Şu [REDACTED] öğesi', 1))
            self.assertEqual(redact('gizlicozumkodu', self.state), ('gizlicozumkodu', 0))

    def test_a_token_before_a_combining_mark_is_still_masked(self):
        token = 'ghp_' + 'Q7xK2mN9pL4vR8tZ1wY6sB3dF5hJ0cA2eG4s'
        self.assertEqual(redact('x ' + token + '\u0327 y', self.state)[1], 1)
        self.assertNotIn(token[:-1], redact('x ' + token + '\u0327 y', self.state)[0])


if __name__ == '__main__':
    unittest.main()
