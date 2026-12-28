"""The labels people really write before a password in Turkish are read as labels.

`şifre: V` was masked and `Wi-Fi şifresi: V`, `şifreniz: V`, `API anahtarı: V`, `Şifre (misafir): V`,
an Obsidian Dataview field `şifre:: V` and `Kullanıcı adı / şifre: ahmet / V` were not, so with the
filter on the value was still written as it was. A count of tokens (`token: 12.500.000`) was masked.
Only made-up values here.

A password on the line below a `## Şifre` heading, `DbPassword: V`, `wifi_sifresi: V` and `**Şifre:**`V`` were not
either (28 December).

After AvenoxBeyin 3.19.0, 3.37.0, 3.38.0 and 3.42.0, MIT License, Copyright (c) 2026 Avenox.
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
from beyin_v3_secrets import redact  # noqa: E402

V = 'Kx7mQ2vLp9'
MASKED = (
    'şifresi: {v}', 'Modem şifresi: {v}', 'Wi-Fi şifresi: {v}', 'sifresi: {v}', 'ŞİFRESİ: {v}', 'Şifremiz: {v}', 'şifreniz: {v}', 'şifren: {v}',
    'parolanız: {v}', 'Parolamız = {v}', 'API anahtarı: {v}', 'api anahtarım: {v}', 'Erişim anahtarı: {v}', 'gizli anahtar: {v}', 'özel anahtarı: {v}',
    'passphrase: {v}', "token'ı: {v}", 'tokenı: {v}', '**Modem şifresi:** {v}', '- **Şifresi**: `{v}`', '| Wi-Fi şifresi | {v} |', '| Üst kat modem şifresi | {v} |', '| API anahtarı | `{v}` |',
    'Şifre (misafir): {v}', '**Şifre (misafir):** {v}', '**Şifre** (misafir): {v}', 'Wi-Fi şifresi (üst kat): {v}', 'Şifre 2: {v}', 'şifre #2: {v}', 'password [admin]: {v}',
    'şifre:: {v}', 'password:: {v}', '- şifresi:: {v}', '**şifre**:: {v}', '(şifre:: {v})', 'şifresi:\n{v}', 'şifresi:\n  {v}',
    'Kullanıcı adı / şifre: ahmet / {v}', 'kullanıcı ve şifre: ahmet {v}', 'username and password: ahmet {v}', '**Kullanıcı adı/şifre:** ahmet, {v}', 'e-posta / parola: a@example.com {v}',
    '## Şifre\n\n{v}', '# Modem\n\n## Wi-Fi şifresi\n{v}', '### Parola ###\n\n`{v}`', '## API anahtarı\n\n- {v}', '**Şifre**\n\n{v}', '**Wi-Fi şifresi**\n{v}',
    '## Şifre\n\n24681357', 'DbPassword: {v}', 'WifiPassword = {v}', 'JwtSecret="{v}"', 'wifi_sifresi: {v}', 'wifi_şifresi: 24681357', 'modemSifresi: {v}',
    '**Şifre:**`{v}`', '__password:__`{v}`',
    'kullanıcı adı - şifresi: ahmet - {v}', 'Wi-Fi şifresi: 24681357', 'Şifre (misafir): 24681357',
)
TEXT = (
    'şifresi: yönetici belirler', 'Modem şifresi: değiştirilecek', 'Şifresini unuttu: ' + V[:4], 'şifresiz: ' + V, 'şifreler: ' + V, 'parolalar: ' + V, 'anahtar: ' + V, 'anahtarlık: ' + V,
    'API anahtarı: https://example.com/keys', 'API anahtarı: `OPENAI_API_KEY`', 'Şifre (en az 8 karakter): kullanıcı/yönetici belirler', 'Şifre (son değişiklik): 20.12.2026',
    'Şifre (son değişiklik): 2026-12-20', 'Token (toplam): 12.500.000', 'şifresi:: değişecek', 'password(admin1): string1',
    'Toplam token: 12.500.000', 'token: 128.000', 'Token: 1.250.000.', 'Kullanıcı adı / şifre: ikisi de Bitwarden içinde', 'kullanıcı ve şifre: ahmet, yakında',
    '## Şifre\n\nParolayı Ali verecek.', '## Şifre\n\nHer 90 günde yenilenir.', '## Şifre\n\nadmin2026 eski hesaptı', '## Şifre\n\n- eski\n- yeni',
    '## Şifre\n\n## Kullanıcı2026', '## Şifre\n\n2026-12-28', '## Şifre\n\n[[Kasa2026notu]]', '## Şifre\n\nhttps://example.com/a2026', '## Şifre\n\nnotlar/kasa2026.md',
    '## Şifre\n\n$DB_PASS2026', '## Şifreler\n\n' + V, '## Şifre politikası\n\nSurum2026x', 'MYSECRET: ' + V, 'RenderPass: abcdef123456', 'PasswordHash: abcdef123456',
    '**Şifre:**`değiştirilmedi`', 'wifi_sifresi: sorulacak',
    'şifresi: ${WIFI_PASS}', 'şifresi: ********', '| Bu ay harcanan token | 128.000 |', '| Wi-Fi şifresi | değişecek |',
)


class TurkishLabelTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-turkish-labels-')
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)

    def test_the_value_is_masked_and_nothing_else(self):
        for row in MASKED:
            text = row.replace('{v}', V)
            secret = V if '{v}' in row else '24681357'
            for shown in (text, 'Önce.\n' + text + '\nSonra.', unicodedata.normalize('NFD', text)):
                with self.subTest(text=shown):
                    masked, count = redact(shown, self.state)
                    self.assertNotIn(secret, masked)
                    self.assertGreater(count, 0)
                    self.assertEqual(redact(masked, self.state), (masked, 0))
            self.assertIn('Sonra.', redact(text + '\nSonra.', self.state)[0])

    def test_the_scan_of_a_note_as_json_finds_it_too(self):
        for row in MASKED:
            with self.subTest(row=row):
                self.assertNotIn(V, redact(json.dumps({'text': row.replace('{v}', V) + '\nSonra.'}, ensure_ascii=False), self.state)[0])

    def test_a_label_that_describes_its_field_stays_text(self):
        for text in TEXT:
            for shown in (text, 'Önce.\n' + text + '\nSonra.'):
                with self.subTest(text=shown):
                    self.assertEqual(redact(shown, self.state), (shown, 0))

    def test_a_long_note_stays_fast(self):
        for piece in ('şifresi ', 'şifre (', 'şifre:: ', 'kullanıcı adı / şifre: a ', 'API anahtarı ', 'Şifre (misafir) 2 ', 'şifre' + ' ' * 40):
            text = piece * (240_000 // len(piece))
            started = time.perf_counter()
            redact(text, self.state)
            self.assertLess(time.perf_counter() - started, 6, piece)


if __name__ == '__main__':
    unittest.main()
