"""Secret names and name=value forms caught up with AvenoxBeyin 3.19-3.21; synthetic values only.

Ported from AvenoxBeyin 3.19.0 (#1019, #1171), 3.20.0 (#1023, #1024, #1025) and 3.21.0 (#1227),
MIT License, Copyright (c) 2026 Avenox. Where Cortex reads a value differently (a variable or a
special-token name is judged by its value here), the expected result is Cortex's and says why.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3 as runtime
import beyin_v3_jev as advisor
from beyin_v3_preferences import save
from beyin_v3_secrets import redact
from beyin_v3_sync import SyncEngine

VALUE = 'Synth3ticValue99'
LONG = 'Synth3ticValue99xyz'

# Intent tables (#1019): what a note means by a password label. A row in MASK_MISSES or KEEP_MISSES is a
# known miss of the filter, pinned so that a change in either direction shows up. A short value (abc) is
# under the eight characters a value needs; a quoted phrase with spaces is prose.
MUST_MASK = (
    'apiKey: abc', 'API_KEY=abc', 'clientSecret = "abc"', 'accessToken: abc', 'parola: abc', 'Parola: abc',
    'PAROLA=abc', 'şifre: abc', 'Şifre: abc', 'ŞİFRE: abc', 'sifre: abc', 'SIFRE=abc', 'şifrem: abc',
    'parolası: abc', 'apiKey: `Synth3ticValue99`', 'parola: "synthetic pass phrase 98"',
    'setx API_KEY Synth3ticValue99', '"privateKey": "abc"', 'apiKey: Synth3ticValue99',
    'API_KEY=Synth3ticValue99', 'clientSecret = "Synth3ticValue99"', 'accessToken: Synth3ticValue99',
    'parola: Synth3ticValue99', 'Parola: Synth3ticValue99', 'PAROLA=Synth3ticValue99',
    'şifre: Synth3ticValue99', 'Şifre: Synth3ticValue99', 'ŞİFRE: Synth3ticValue99', 'sifre: Synth3ticValue99',
    'SIFRE=Synth3ticValue99', 'şifrem: Synth3ticValue99', 'parolası: Synth3ticValue99',
    '"privateKey": "Synth3ticValue99"', 'ENCRYPTION_KEY=Synth3ticValue99', 'APP_SIGNING_KEY="Synth3ticValue99"',
    'masterKey = Synth3ticValue99', 'DB_SIFRE=Synth3ticValue99', 'Authorization: apikey Synth3ticValue99',
    'Authorization: Api-Key Synth3ticValue99', 'setx CLIENT_SECRET "Synth3ticValue99"', 'setx API_KEY abc',
    'appClientSecret: Synth3ticValue99', 'Şifre: değiştirilmedi.', 'Parola: yenilenecek.',
    'Şifre: sentetikdeneme.', 'Şifre=değiştirilmedi.', 'Şifre: "değiştirilmedi."', 'Parola: `yenilenecek.`',
    '"Şifre": "değiştirilmedi."', 'DB_SIFRE: yenilenecek.', 'SIFRE:yenilenecek.', 'Şifre: Yenilenecek.',
    'Şifre: yenilenecek9.', 'Şifre: yenilenecek!', 'password: yenilenecek.', 'Şifre: yenilenecek',
    'Şifre: değiştirilmedi.9', 'Şifre: yenilenecek.123', 'parola: zorbalikxq.', 'şifre: zorbalikxq.',
    'Parola: değişkenparola.',
)
# Short values, a quoted phrase, the two status sentences, and setx with a three-letter value.
MASK_MISSES = {*range(1, 15), 16, 18, 41, 43, 44}
MUST_KEEP = (
    'Şifre değiştirme ekranı yenilendi.', 'parola politikası toplantısı yarın', 'token sayısı 4000 oldu',
    'keyboard: türkçe q', 'monkey: 3', 'passwordless giriş açıldı', 'anahtar teslim proje',
    'Şifre sıfırlama bağlantısı e-postayla gönderildi.', 'Sifre belirleme adımını kullanıcı tamamladı.',
    'Parola ekranında iki yeni seçenek var.', 'Yeni API anahtarı yalnızca test ortamında kullanılacak.',
    'Yerel ayarları açmak için kısayolu kullan.', 'Giriş yöntemi: parola veya güvenlik anahtarı.',
    'şifre: "her ay değiştirilmeli"', 'ENCRYPTION_KEY_PATH=/etc/keys/app.pem', 'clientKeyword: description',
    'The keyboard layout is Turkish Q.', 'Rotate the password every month.', 'The token count reached 4000.',
    'Set up passwordless sign-in for the demo.', 'The client key is stored in the keychain.',
    'The master key can be rotated in settings.', 'API key: `OPENAI_API_KEY` kullanılır.',
    'setx API_KEY komutunu kullan.', 'Şifre: değiştirilmedi.',
    'Parola: yenilenecek.', 'Authorization: API-Key credentials are required.',
    'The configuration field clientSecret must be present.', 'ŞİFRE: yenilenecek.', 'SIFRE: değiştirilmedi.',
    'sifre: yenilenecek.', 'şifrem: değiştirilmedi.', 'parolası: yenilenecek.', 'PAROLA: değiştirilmedi.',
    'Şifre: değiştirilmiştir.', 'Şifre: değiştirilmedi', 'Parola: yenilenecek mi?', 'Password: unchanged.',
    'The token expires in November.', 'The signing key rotates monthly.',
    'Update the encryption key after the meeting.', 'Parola değişikliği ertelendi.',
    'Şifreyi değiştirmek için ayarları aç.', 'Bir sonraki toplantıda parola konuşulacak.',
    'Şifre: sıfırlanacak.', 'Parola: güncellendi.', 'sifre: doğrulandı.', 'Parola: unchanged.',
)
# A status sentence without the final period, a question, or an English label reads as an assignment.
KEEP_MISSES = {36: '[REDACTED]', 37: '[REDACTED] mi?', 38: '[REDACTED]'}


class SecretNamesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-names-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.state = root / 'state'
        self.engine = SyncEngine(self.vault, self.state)
        self.store = runtime.MemoryStore(self.state, self.vault)

    def masked(self, text, secret):
        filtered, count = redact(text, self.state)
        self.assertGreaterEqual(count, 1, filtered)
        self.assertNotIn(secret, filtered)
        return filtered

    def kept(self, text):
        self.assertEqual(redact(text, self.state), (text, 0))

    def test_turkish_camel_case_and_key_family_names_are_redacted(self):
        for text in ('clientSecret: %s', 'ENCRYPTION_KEY=%s', 'APP_SIGNING_KEY="%s"', 'masterKey = %s',
                     'şifre: %s', 'Parola=%s', 'DB_SIFRE=%s', 'Authorization: apikey %s',
                     'Authorization: Api-Key %s', 'SIGNING_SECRET=%s', 'client_secret: %s'):
            with self.subTest(text=text):
                self.masked(text % VALUE, VALUE)
        for text in ('şifre: "her ay değiştirilmeli"', 'ENCRYPTION_KEY_PATH=/etc/keys/app.pem',
                     'Parola sıfırlama ekranı düzeltildi.', 'clientKeyword: description',
                     'masterKeyId: Synth3ticValue99'):
            with self.subTest(text=text):
                self.kept(text)

    def test_turkish_password_spellings_and_possessives(self):
        for name in ('ŞİFRE', 'Şifre', 'şifre', 'SIFRE', 'sifre', 'şifrem', 'parolası', 'PAROLA'):
            with self.subTest(name=name):
                self.assertEqual(redact(f'{name}: {VALUE}', self.state), ('[REDACTED]', 1))
        # A word that only starts with the name is not the name.
        # The possessives mask the value alone: tests/v3_secret_turkish_labels_test.py.
        for text in (f'şifreler: {VALUE}', f'parolalar: {VALUE}', f'Şifresiz: {VALUE}'):
            with self.subTest(text=text):
                self.kept(text)

    def test_prefixed_camel_case_names_are_redacted(self):
        for text in ('"refreshToken": "%s"', 'authToken: %s', 'githubToken=%s', 'botToken=%s',
                     'dbPassword: %s', '"adminPassword": "%s"', 'appSecret = "%s"', 'jwtSecret: %s',
                     'stripeSecretKey: %s', 'openaiApiKey: %s', 'appClientSecret: %s',
                     'https://example.com/?refreshToken=%s&x=1', 'os.environ["authToken"] = "%s"'):
            with self.subTest(text=text):
                self.masked(text % LONG, LONG)
        for text in ('maxTokens: 4096', 'passwordHash: sha256', 'showPassword: false',
                     'publicKey: Synth3ticValue99xyz', 'tokenizer.padToken = tokenizer.eosToken',
                     'Tokenizer: Synth3ticValue99xyz', 'NOTOKENS: Synth3ticValue99xyz',
                     'MYSECRET: Synth3ticValue99xyz'):
            with self.subTest(text=text):
                self.kept(text)
        # Cortex judges the value, not the name: a bare identifier after padToken reads as a value, as
        # pad_token = eos_token does. AvenoxBeyin keeps it by the name.
        self.assertEqual(redact('padToken = eosToken', self.state), ('[REDACTED]', 1))

    def test_api_key_authorization_preserves_prose(self):
        self.kept('Authorization: API-Key credentials are required.')
        self.assertEqual(redact(f'curl -H "Authorization: Api-Key {VALUE}"', self.state),
                         ('curl -H "[REDACTED]"', 1))
        self.assertEqual(redact(f'Authorization: apikey {VALUE}\nsonra', self.state), ('[REDACTED]\nsonra', 1))

    def test_write_filter_intent_tables(self):
        save(self.vault, {'secret_filter': True})
        for row, text in enumerate(MUST_MASK, 1):
            with self.subTest(table='must mask', row=row, text=text):
                filtered, count = self.engine._protect(text)
                if row in MASK_MISSES:
                    self.assertEqual((filtered, count), (text, 0))
                else:
                    self.assertGreaterEqual(count, 1)
                    value = text.split(maxsplit=2)[-1] if text.startswith(('setx', 'Authorization')) else \
                        text.replace('=', ':').split(':', 1)[1].strip(' "`')
                    self.assertNotIn(value, filtered)
        for row, text in enumerate(MUST_KEEP, 1):
            with self.subTest(table='must keep', row=row, text=text):
                expected = (KEEP_MISSES[row], 1) if row in KEEP_MISSES else (text, 0)
                self.assertEqual(self.engine._protect(text), expected)

    def test_status_line_in_note_and_literal_override(self):
        save(self.vault, {'secret_filter': True})
        status = 'Şifre: değiştirilmedi.'
        body = status + '\r\nŞİFRE: Synth3ticValue99\nSon satır.'
        result = self.engine.note_create('notes/status.md', body)
        self.assertEqual(result['secrets_redacted'], 1)
        content = (self.vault / result['source']).read_text(encoding='utf-8')
        self.assertIn(status + '\n[REDACTED]\nSon satır.', content)
        self.assertNotIn(VALUE, content)
        # Only a write keeps the status sentence; every other reader masks it.
        self.assertEqual(redact(status, self.state), ('[REDACTED]', 1))
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / 'secret-patterns.txt').write_text('değiştirilmedi.\n', encoding='utf-8')
        self.assertEqual(self.engine._protect(status), ('Şifre: [REDACTED]', 1))

    def test_status_exception_in_free_text_metadata_only(self):
        save(self.vault, {'secret_filter': True})
        result = self.engine.task_create('tasks/status.md', 'Body.', {
            'id': 'status-example', 'status': 'active', 'owner': 'Synthetic',
            'title': 'Şifre: değiştirilmedi.', 'facts': {'Şifre': 'değiştirilmedi.'},
        })
        content = (self.vault / result['source']).read_text(encoding='utf-8')
        self.assertIn('Şifre: değiştirilmedi.', content)
        self.assertIn('[REDACTED]', content)
        self.assertEqual(result['secrets_redacted'], 1)

    def test_long_cli_flags_with_a_space_are_redacted(self):
        # Only the value is masked: the flag name stays, as after setx.
        for text, expected in (
                ('mysql --password %s -u root', 'mysql --password [REDACTED] -u root'),
                ('docker login --password "%s"', 'docker login --password [REDACTED]'),
                ('cli --token %s', 'cli --token [REDACTED]'),
                ('cli --api-key %s', 'cli --api-key [REDACTED]'),
                ('cli --client-secret %s', 'cli --client-secret [REDACTED]'),
                ('cli --db-password %s', 'cli --db-password [REDACTED]'),
                ('gh auth login --with-token %s', 'gh auth login --with-token [REDACTED]'),
                ('cli --secret-key `%s`', 'cli --secret-key [REDACTED]'),
                ('cli --TOKEN %s', 'cli --TOKEN [REDACTED]'),
                ('`mysql --password %s`', '`mysql --password [REDACTED]`'),
                ('cli --şifre %s sonra', 'cli --şifre [REDACTED] sonra')):
            with self.subTest(text=text):
                self.assertEqual(redact(text % LONG, self.state), (expected, 1))
                with self.assertRaises(ValueError):
                    advisor._safe(self.store, {'statement': text % LONG})
        for text in ('cli --password-file /run/Synth3ticValue99xyz', 'cli --token-file Synth3ticValue99xyz',
                     'cli --no-password Synth3ticValue99xyz', 'docker login --password-stdin Synth3ticValue99xyz',
                     'cli --password --user Synth3ticValue99xyz', 'cli --token $GITHUB_TOKEN',
                     'the --password flag is deprecated', 'cli --max-tokens 4096',
                     'cli --tokenizer Synth3ticValue99xyz', 'cli --passwords Synth3ticValue99xyz',
                     'a--token Synth3ticValue99xyz', 'cli --password "short"',
                     # Cortex: a variable or an expression is where the secret comes from, not the
                     # secret, digit or not (AvenoxBeyin masks $GITHUB_TOKEN2).
                     'cli --token $GITHUB_TOKEN2', 'cli --token %GH_TOKEN_2%', 'cli --token (Get-Content key1.txt)'):
            with self.subTest(text=text):
                self.kept(text)
                advisor._safe(self.store, {'statement': text})

    def test_azure_connection_string_keys_and_sas_signature_are_redacted(self):
        key = 'Zm9vYmFyU3ludGgz' + 'dGljS2V5OTl4eXpBQkNERUY='
        for text in ('DefaultEndpointsProtocol=https;AccountName=acct;AccountKey=%s;EndpointSuffix=core.windows.net',
                     '"AzureWebJobsStorage": "DefaultEndpointsProtocol=https;AccountName=acct;AccountKey=%s"',
                     'Endpoint=sb://ns.servicebus.windows.net/;SharedAccessKeyName=Root;SharedAccessKey=%s',
                     'HostName=hub.azure-devices.net;DeviceId=d1;SharedAccessKey=%s', 'storage_account_key: %s',
                     'ACCOUNT_KEY=%s', 'https://acct.blob.core.windows.net/c/b?sv=2022-11-02&ss=b&sig=%s&se=2026'):
            with self.subTest(text=text):
                filtered = self.masked(text % key, key)
                self.assertNotIn(key[:12], filtered)
        # The rest of the connection string stays readable.
        self.assertEqual(
            redact(f'DefaultEndpointsProtocol=https;AccountName=acct;AccountKey={key};EndpointSuffix=core.windows.net',
                   self.state),
            ('DefaultEndpointsProtocol=https;AccountName=acct;[REDACTED];EndpointSuffix=core.windows.net', 1))
        url = 'https://acct.blob.core.windows.net/c/b?'
        signature = key.replace('=', '%3D')
        for suffix in ('#section', ')', '"', '&se=2026', "'", '>', ''):
            with self.subTest(suffix=suffix):
                self.assertEqual(redact(url + 'sig=' + signature + suffix, self.state),
                                 (url + '[REDACTED]' + suffix, 1))
        for text in ('DefaultEndpointsProtocol=https;AccountName=acct;AccountKey=;',
                     'SharedAccessKeyName=RootManageSharedAccessKey;',
                     'AccountName=acct;EndpointSuffix=core.windows.net', 'https://example.com/p?sig=short&x=1',
                     'design=Synth3ticValue99abcdefg'):
            with self.subTest(text=text):
                self.kept(text)

    def test_walrus_and_hash_rocket_assignments_are_redacted(self):
        """#1227: Go := and Ruby/PHP/Perl => assignments follow the same rules as : and =."""
        for text, expected in (
                ('password := "Xy7kL9amQ2"', '[REDACTED]'), ('apiKey := "Xy7kL9amQ2pR"', '[REDACTED]'),
                ('DB_PASSWORD := "Xy7kL9amQ2"', '[REDACTED]'), ('password := `Xy7kL9amQ2`', '[REDACTED]'),
                ('api_key => "Xy7kL9amQ2pR"', '[REDACTED]'), ("'password' => 'Xy7kL9amQ2'", '[REDACTED]'),
                ('"api_key" => "Xy7kL9amQ2pR"', '[REDACTED]'), (':api_key => "Xy7kL9amQ2pR"', ':[REDACTED]'),
                ('clientSecret => Xy7kL9amQ2pR', '[REDACTED]'),
                ('{ "token" => "Xy7kL9amQ2pR", "user" => "ali" }', '{ [REDACTED], "user" => "ali" }'),
                # Cortex: a special-token name is judged by its value (AvenoxBeyin keeps it by the name).
                ('pad_token := "Xy7kL9amQ2pR"', '[REDACTED]')):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))
                self.assertEqual(redact(expected, self.state), (expected, 0))
                with self.assertRaisesRegex(ValueError, '^advisor_sensitive_input$'):
                    advisor._safe(self.store, {'statement': text})
        for text in ('password := ""', 'password := short', 'password := "short"',
                     'password := "must be rotated monthly"', 'password: "Xy7 kL9 amQ2"', 'password="Xy7 kL9 amQ2"',
                     'api_key => short', 'api_key => "short"', 'PUBLIC_KEY := "Xy7kL9amQ2pR"',
                     'auth_token: >-\n  Lm3Np4Qr5St6Uv7W', 'token := os.getenv("TOKEN")',
                     'pad_token := "<|endoftext|>"'):
            with self.subTest(kept=text):
                self.kept(text)


if __name__ == '__main__':
    unittest.main()
