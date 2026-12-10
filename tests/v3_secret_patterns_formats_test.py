"""Fixed-shape secret formats, XML elements and curl credentials caught up with AvenoxBeyin 3.20-3.22.

Ported from AvenoxBeyin 3.20.0 (#1027), 3.21.0 (#1041, #1159, #1184, #1227) and 3.22.0 (#1277, #1294),
MIT License, Copyright (c) 2026 Avenox. Every token is built at run time from repeated synthetic
characters: none is a real credential, and none appears whole in this file.
"""
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3 as runtime
import beyin_v3_jev as advisor
from beyin_v3_secrets import redact


class SecretFormatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-formats-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.state = root / 'state'
        self.store = runtime.MemoryStore(self.state, self.vault)

    def kept(self, text):
        self.assertEqual(redact(text, self.state), (text, 0))

    def family(self, values, kept):
        """Each value is masked alone, in a sentence, quoted and as a query value; each kept text stays."""
        for value in values:
            for text in (value, f'Anahtar: {value} (sentetik).', f'"{value}"', f'key={value}&x=1'):
                with self.subTest(text=text[:40]):
                    filtered, count = redact(text, self.state)
                    self.assertGreaterEqual(count, 1)
                    self.assertNotIn(value, filtered)
                    self.assertNotIn(value[8:], filtered)
        for text in kept:
            with self.subTest(kept=text[:40]):
                self.kept(text)

    def test_webhook_urls_and_more_provider_formats_are_redacted(self):
        self.family([
            'hooks.slack.com/services/T' + 'A' * 10 + '/B' + 'B' * 10 + '/' + 'c' * 24,
            'https://discord.com/api/webhooks/' + '1' * 18 + '/' + 'd' * 68,
            'https://canary.discord.com/api/v10/webhooks/' + '4' * 19 + '/' + 'k' * 68,
            '2' * 10 + ':AA' + 'e' * 33, 'shpat_' + 'f' * 32, 'shpss_' + '0' * 32, 'dop_v1_' + 'a' * 64,
            'dor_v1_' + 'b' * 64, 'pypi-AgEIcHlwaS5vcmc' + 'g' * 60, 'lin_api_' + 'h' * 40, 'dp.pt.' + 'i' * 43,
            'ntn_' + '3' * 11 + 'j' * 35,
        ], ['Webhook adresi hooks.slack.com/services/ altında oluşturulur.',
            'https://hooks.slack.com/services/T000/B000/XXXX', 'https://discord.com/api/webhooks/123/abc',
            'shpat_' + 'f' * 31, 'lin_api_ anahtarı', 'dop_v1_' + 'g' * 64, 'saat 12:30:AA', 'build 1234567:Abc',
            'ntn_' + '3' * 5])

    def test_infrastructure_and_platform_token_formats_are_redacted(self):
        self.family([
            'pplx-' + 'a' * 48, 'hvs.' + 'b' * 95, 'hvb.' + 'c' * 140, 'd' * 14 + '.atlasv1.' + 'e' * 65,
            'glrt-' + 'f' * 20, 'gldt-' + 'g' * 20, 'glptt-' + 'a' * 40, 'glft-' + 'h' * 20, 'gloas-' + 'i' * 64,
            'glc_' + 'j' * 40, 'glsa_' + 'k' * 32 + '_' + 'b' * 8, 'AGE-SECRET-KEY-1' + 'Q' * 58,
            'sntryu_' + 'c' * 64, 'pscale_tkn_' + 'l' * 43, 'pscale_pw_' + 'm' * 43,
            'PMAK-' + 'd' * 24 + '-' + 'e' * 34, 'pul-' + 'f' * 40, 'HRKU-AA' + 'n' * 58, 'dapi' + 'a' * 32,
            'ops_eyJ' + 'o' * 260, 'pnu_' + 'p' * 36, 'ico-' + 'q' * 32, 'rdme_' + 'r' * 70, 'AKCp' + 's' * 69,
            'dt0c01.' + 'T' * 24 + '.' + 'U' * 64, 'tk-us-' + 'v' * 48, 'sk_prod_' + '4' * 24,
        ], ['pplx-' + 'a' * 47, 'hvs.' + 'b' * 20, 'pul-' + 'g' * 40, 'dapi' + 'g' * 32,
            'AGE-SECRET-KEY-1' + 'B' * 58, 'rdme_' + 'R' * 70, 'ico-' + 'q' * 31, 'tk-us-' + 'v' * 10,
            'glrt- anahtarı runner kaydında kullanılır', 'pscale_tkn_ ile başlayan anahtar',
            'sk_production_helper_function', 'dapi_client_helper and pnu_ prefix'])

    def test_planetscale_sentence_punctuation(self):
        for size in (32, 43, 64):
            token = 'pscale_pw_' + 'x.y' + 'a' * (size - 3)
            for punctuation in ('.', '...', '!,', ''):
                with self.subTest(size=size, punctuation=punctuation):
                    self.assertEqual(redact('Use ' + token + punctuation, self.state),
                                     ('Use [REDACTED]' + punctuation, 1))

    def test_cloud_and_commerce_token_formats_are_redacted(self):
        self.family([
            'abc8Q~' + 'Ab1_~.-x' * 4, 'SK' + '0123456789abcdef' * 2, 'ATATT3' + 'xA9_-=' * 31,
            'xkeysib-' + 'a1' * 32 + '-' + 'Zx9' * 5 + 'q', 'rubygems_' + 'ab12' * 12, 'LTAI' + 'aB3' * 6 + 'xy',
            'fo1_' + 'aB3_-' * 8 + 'aBc', 'fm2_' + 'aB3+/' * 21, 'fm1r_' + 'aB3+/' * 21, 'CLOJARS_' + 'ab12' * 15,
            'api_org_' + 'abcdefghij' * 3 + 'abcd', 'sha256~' + 'aB3_-' * 8 + 'aBc', 'EZAK' + 'ab3' * 18,
            'duffel_test_' + 'aB3_-' * 8 + 'aBc', 'shippo_live_' + 'ab12' * 10, 'fio-u-' + 'aB3_' * 16,
            'EAAA' + 'aB3_-' * 12, 'sq0atp-' + 'aB3_-' * 5, 'p8e-' + 'aB3d' * 8,
        ], ['SK' + 'g' * 32, 'SK' + 'a' * 31, 'xSK' + 'a' * 32, 'LTAI' + 'a' * 19, 'rubygems_' + 'g' * 48,
            'sha256~' + 'a' * 20, 'shippo_live_' + 'g' * 40, 'EAAA' + 'a' * 21, 'abcdQ~' + 'a' * 32,
            'ATATT3' + 'a' * 20, 'sha256~ özeti dosya adında', 'api_org_ önekli kuruluş anahtarı',
            'EAAA ile başlayan Square anahtarı', 'fo1_ ve fm2_ Fly.io önekleri'])

    def test_oauth_client_and_webhook_signing_secrets_are_redacted(self):
        self.family([
            'GOCSPX-' + 'a1B2c3D4' * 3 + 'e5F6', 'whsec_' + 'g7H8i9J0' * 4,
            'whsec_' + 'K1l2M3n4' * 5 + 'o5+/p6Q7r8S9t0=', 'sb_secret_' + 'u1V2w3X4' * 3 + 'y5Z6_-a',
        ], ['GOCSPX- önekli istemci sırrı', 'whsec_ ile başlayan imza sırrı', 'sb_secret_ anahtarı',
            'GOCSPX-short', 'whsec_short1', 'sb_secret_short'])

    def test_ai_provider_and_registry_tokens_are_redacted(self):
        """#1294: Groq, xAI, Replicate, NVIDIA, Docker Hub, Supabase and Google OAuth access tokens."""
        self.family([
            'gsk_' + 'a1B2c3D4' * 6 + 'e5F6', 'xai-' + 'g7H8i9J0' * 9 + 'k1L2_m3N', 'r8_' + 'o4P5q6R7' * 4 + 's8T-_',
            'nvapi-' + 'u9V0w1X2' * 7 + 'y3Z4_-a5', 'dckr_pat_' + 'b6C7d8E9' * 3 + 'f0-', 'sbp_' + 'c0ffee12' * 5,
            'ya29.' + 'a0AfH6SM' * 12 + '_-x9',
        ], ['gsk_ önekli Groq anahtarı', 'xai- ile başlayan anahtar', 'r8_ Replicate jetonu', 'nvapi- anahtarı',
            'dckr_pat_ erişim jetonu', 'sbp_ jetonu', 'ya29. erişim jetonu', 'gsk_short1', 'xai-short1',
            'r8_short1', 'nvapi-short1', 'dckr_pat_short1', 'sbp_short1', 'ya29.short',
            'Model xai-grok-4 ve xai-grok-3-mini-fast-beta denendi; xai-org/grok-1 deposu açık.',
            'pip install xai-sdk sonra xai-sdk-python örneği', 'ya29.example adresi bir jeton değil'])

    def test_overlapping_provider_tokens_are_redacted_as_one_span(self):
        nvidia = 'nvapi-' + 'm7Z2' * 10 + '-sk-' + 'r4' * 10
        replicate = 'r8_' + 'm7Z2' * 9 + 'Q'
        for form, value in (('existing pattern inside new token', nvidia),
                            ('new pattern inside existing token', 'sk-d9-' + replicate),
                            ('new pattern inside new token', 'nvapi-' + 'q2' * 11 + 'q-' + replicate),
                            ('same pattern twice', 'ya29.' + 'h7m3' * 4 + '-ya29.' + 'n4Z2' * 5)):
            with self.subTest(form=form):
                self.assertEqual(redact(f'Before ({value}), after.', self.state), ('Before ([REDACTED]), after.', 1))

    def test_provider_tokens_next_to_assignments_and_literals(self):
        token = 'gsk_' + 'a1B2c3D4' * 6 + 'e5F6'
        # An assignment that already holds the token is masked once, as before.
        self.assertEqual(redact(f'GROQ_API_KEY={token}', self.state), ('[REDACTED]', 1))
        self.assertEqual(redact(f'export GROQ_API_KEY="{token}" ve {token}', self.state),
                         ('export [REDACTED] ve [REDACTED]', 2))
        # The vault's own secret list still applies next to a provider token.
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / 'secret-patterns.txt').write_text('KisiselDeger42\n', encoding='utf-8')
        self.assertEqual(redact(f'{token} ve KisiselDeger42', self.state), ('[REDACTED] ve [REDACTED]', 2))

    def test_provider_patterns_leave_ordinary_text_and_identifiers_alone(self):
        png = ('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk'
               'YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==')
        for text in ('Bugün Şifre ekranını düzelttik; Müşteri Arşiv klasörü yerinde kaldı.',
                     'commit 1f0e9d3c2b4a5968778695a4b3c2d1e0f9a8b7c6 fixed the updater', png,
                     'id 123e4567-e89b-12d3-a456-426614174000 and 00000000-0000-0000-0000-000000000000',
                     '[Kurulum rehberi](https://github.com/example/repo/blob/main/docs/INSTALL.md#windows-kurulumu)',
                     'task_live_rotation_helper_function and desk_test_fixture_loader_value',
                     'xoxb- tokens are Slack bot tokens; AIza keys belong to Google; SG. keys to SendGrid.',
                     'sha256 özeti: ' + 'ab12' * 16, 'Twilio SK ile başlar, Telegram 12:30 toplantısı.'):
            with self.subTest(text=text[:30]):
                self.kept(text)

    def test_xml_secret_elements_are_redacted(self):
        """#1227: XML secret elements redact values while ignoring placeholders and non-secret tags."""
        for text, expected in (
                ('<password>Xy7kL9amQ2</password>', '<password>[REDACTED]</password>'),
                ('<PASSWORD>Xy7kL9amQ2</PASSWORD>', '<PASSWORD>[REDACTED]</PASSWORD>'),
                ('<Password>Xy7kL9amQ2</password>', '<Password>[REDACTED]</password>'),
                ('<password encrypted="false">Xy7kL9amQ2</password>',
                 '<password encrypted="false">[REDACTED]</password>'),
                ('<api_key>Xy7kL9amQ2pR</api_key>', '<api_key>[REDACTED]</api_key>'),
                ('<api-key>Xy7kL9amQ2pR</api-key>', '<api-key>[REDACTED]</api-key>'),
                ('<apiKey>Xy7kL9amQ2pR</apiKey>', '<apiKey>[REDACTED]</apiKey>'),
                ('<secret>Xy7kL9amQ2pR</secret>', '<secret>[REDACTED]</secret>'),
                ('<token>Xy7kL9amQ2pR</token>', '<token>[REDACTED]</token>'),
                ('<passphrase>Xy7kL9amQ2pR</passphrase>', '<passphrase>[REDACTED]</passphrase>'),
                ('<db-password>Xy7kL9amQ2</db-password>', '<db-password>[REDACTED]</db-password>'),
                ('<dbPassword>Xy7kL9amQ2</dbPassword>', '<dbPassword>[REDACTED]</dbPassword>'),
                ('<sec:password>Xy7kL9amQ2</sec:password>', '<sec:password>[REDACTED]</sec:password>'),
                ('<password>  Xy7kL9amQ2  </password>', '<password>  [REDACTED]  </password>'),
                ('<db_pass>Xy7kL9amQ2</db_pass>', '<db_pass>[REDACTED]</db_pass>'),
                ('<şifre>Xy7kL9amQ2</şifre>', '<şifre>[REDACTED]</şifre>'),
                ('<add key="x"/><clientSecret>Xy7kL9amQ2</clientSecret>',
                 '<add key="x"/><clientSecret>[REDACTED]</clientSecret>')):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))
                self.assertEqual(redact(expected, self.state), (expected, 0))
                with self.assertRaisesRegex(ValueError, '^advisor_sensitive_input$'):
                    advisor._safe(self.store, {'statement': text})
        maven = ('<server>\n  <id>nexus</id>\n  <username>deploy</username>\n'
                 '  <password>Xy7kL9amQ2</password>\n  <passphrase>Ab12Cd34Ef</passphrase>\n</server>')
        filtered, count = redact(maven, self.state)
        self.assertEqual(count, 2)
        self.assertIn('<username>deploy</username>', filtered)
        self.assertIn('<password>[REDACTED]</password>', filtered)
        self.assertIn('<passphrase>[REDACTED]</passphrase>', filtered)
        for text in ('<password></password>', '<password>   </password>', '<password/>', '<password>short</password>',
                     '<password>1234567</password>', '<password>***</password>', '<password>********</password>',
                     '<password>xxxxxxxx</password>', '<password>changeme</password>', '<password>CHANGEME</password>',
                     '<password>placeholder</password>', '<password>${DB_PASS}</password>',
                     '<password>${env.DB_PASSWORD}</password>', '<password>$DB_PASSWORD</password>',
                     '<password>{{DB_PASS}}</password>', '<password>%DB_PASSWORD%</password>',
                     '<password>#{db.pass}</password>', '<password>[REDACTED]</password>',
                     '<password>must be rotated monthly</password>', '<title>SomeVeryLongTitle123</title>',
                     '<div>SomeVeryLongContent123</div>', '<username>administrator123</username>',
                     '<password_file>/etc/secrets/pass</password_file>',
                     '<password-policy>minimum-8-chars</password-policy>',
                     '<public_key>MIIBIjANBgkqhkiG9w0B</public_key>', '<password>Xy7kL9amQ2</username>',
                     # Cortex's value rule: a reference to where the secret is kept is not the secret.
                     '<password>settings.DB_PASSWORD</password>'):
            with self.subTest(kept=text):
                self.kept(text)
                advisor._safe(self.store, {'statement': text})

    def test_curl_user_credentials_are_redacted(self):
        """#1227: curl -u/--user credentials redact while keeping non-curl commands and placeholders."""
        for text, expected, count in (
                ('curl -u admin:Xy7kL9amQ2 https://api.example.com', 'curl -u [REDACTED] https://api.example.com', 1),
                ('curl --user admin:Xy7kL9amQ2 https://api.example.com',
                 'curl --user [REDACTED] https://api.example.com', 1),
                ('curl --user=admin:Xy7kL9amQ2 https://api.example.com',
                 'curl --user=[REDACTED] https://api.example.com', 1),
                ('curl -u "admin:Xy7kL9amQ2" https://api.example.com', 'curl -u [REDACTED] https://api.example.com', 1),
                ("curl -u 'admin:Xy7kL9amQ2' https://api.example.com", 'curl -u [REDACTED] https://api.example.com', 1),
                ('curl --user="admin:Xy7kL9amQ2" https://api.example.com',
                 'curl --user=[REDACTED] https://api.example.com', 1),
                ('curl -sS -X POST -u admin:Xy7kL9amQ2 https://api.example.com',
                 'curl -sS -X POST -u [REDACTED] https://api.example.com', 1),
                ('curl -sS -X POST -H "Accept: application/json" --user admin:Xy7kL9amQ2 https://api.example.com',
                 'curl -sS -X POST -H "Accept: application/json" --user [REDACTED] https://api.example.com', 1),
                ('curl -u :Xy7kL9amQ2 https://api.example.com', 'curl -u [REDACTED] https://api.example.com', 1),
                ('curl.exe -u admin:Xy7kL9amQ2 https://api.example.com',
                 'curl.exe -u [REDACTED] https://api.example.com', 1),
                ('curl -H "Authorization: Bearer aBcDeFgHiJkLmNoPqRsTuV12" -u admin:Xy7kL9amQ2 https://api.example.com',
                 'curl -H "Authorization: [REDACTED]" -u [REDACTED] https://api.example.com', 2),
                ('curl https://a.example.com && curl -u admin:Xy7kL9amQ2 https://b.example.com',
                 'curl https://a.example.com && curl -u [REDACTED] https://b.example.com', 1)):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, count))
                self.assertEqual(redact(expected, self.state), (expected, 0))
                with self.assertRaisesRegex(ValueError, '^advisor_sensitive_input$'):
                    advisor._safe(self.store, {'statement': text})
        for text in ('git push -u origin main', 'git push -u origin:main', 'python -u script.py', 'python -u a:b',
                     'ls -u', 'curl -u admin https://api.example.com', 'curl -u admin: https://api.example.com',
                     'curl -u "admin:" https://api.example.com', 'curl --user admin https://api.example.com',
                     'curl --user=admin: https://api.example.com', 'curl -u user:pass https://api.example.com',
                     'curl -u user:password https://api.example.com', 'curl -u admin:changeme https://api.example.com',
                     'curl -u admin:$PASS https://api.example.com', 'curl -u admin:${DB_PASS} https://api.example.com',
                     'curl -u "admin:$PASS" https://api.example.com', 'curl -u admin:[REDACTED] https://api.example.com',
                     'curl -u admin:******** https://api.example.com', 'curl -u <user>:<password> https://api.example.com',
                     'curl https://api.example.com && git push -u origin:main',
                     'curl https://api.example.com; python -u foo:bar', 'curl -sS https://api.example.com\ngit push -u origin:main',
                     'curl -u user:pass\nnext line', 'curl -u admin:%PASSWORD% https://api.example.com'):
            with self.subTest(kept=text):
                self.kept(text)
                advisor._safe(self.store, {'statement': text})

    def test_curl_user_after_earlier_quoted_secret_is_still_redacted(self):
        """#1277: an earlier quoted header, URL query or JSON body secret must not break curl -u redaction."""
        first, second = 'Synth3ticVal11aa', 'Synth3ticVal22bb'
        credential = 'admin:' + second
        for text, expected_count in (
                (f'curl -H "X-Api-Key: {first}" -u {credential} https://api.example.com', 2),
                (f'curl -H "X-Api-Key: {first}" --user "{credential}" https://api.example.com', 2),
                (f'curl "https://api.example.com/?api_key={first}" -u {credential}', 2),
                (f'curl -d \'{{"api_key":"{first}"}}\' -u {credential} https://api.example.com', 2),
                (f'curl -u admin:password={second} https://api.example.com', 1)):
            with self.subTest(text=text):
                filtered, count = redact(text, self.state)
                self.assertEqual(count, expected_count, filtered)
                for fragment in (first, second, 'admin:'):
                    self.assertNotIn(fragment, filtered)
                self.assertEqual(redact(filtered, self.state), (filtered, 0))
        # A placeholder -u value still stays text even when an earlier quoted header is masked.
        filtered, count = redact(f'curl -H "X-Api-Key: {first}" -u user:pass https://api.example.com', self.state)
        self.assertEqual(count, 1)
        self.assertNotIn(first, filtered)
        self.assertIn('-u user:pass', filtered)

    def test_curl_user_keeps_overlapping_masks_whole(self):
        url = 'https://api.example.com'
        filtered, count = redact(f'curl -u ops:?api_key=SampleKey42,SampleTail27 {url}', self.state)
        self.assertEqual(filtered, f'curl -u [REDACTED] {url}')
        self.assertGreaterEqual(count, 1)
        token = 'gsk_' + 'FakeToken1234' * 4
        self.assertEqual(redact(f'curl -H "X-Api-Key: FakeHeader42" -u ops:FakePassword63 {token}', self.state),
                         ('curl -H "X-[REDACTED] -u [REDACTED] [REDACTED]', 3))
        query = 'SampleKey42' * 50
        self.assertEqual(redact(f'curl "{url}/?api_key={query}&format=json" -u ops:SamplePassword63', self.state),
                         (f'curl "{url}/?[REDACTED]&format=json" -u [REDACTED]', 2))
        self.state.mkdir(parents=True, exist_ok=True)
        for tail in ('ExampleTail27', 'ExampleTail27[REDACTED]'):
            with self.subTest(tail=tail):
                credential = 'ops:ExamplePass19,' + tail
                (self.state / 'secret-patterns.txt').write_text(credential + '\n', encoding='utf-8', newline='\n')
                self.assertEqual(redact(f'curl -H "X-Api-Key: SampleKey42" -u {credential} {url}', self.state),
                                 (f'curl -H "X-[REDACTED] -u [REDACTED] {url}', 2))

    def test_new_patterns_stay_linear(self):
        for text in ('password' + ' ' * 100000 + ':= "' + 'A' * 7, 'password ' + ':= ' * 20000,
                     '<password>' + 'a' * 100000, '<password ' + 'a' * 100000 + '>Xy7kL9amQ2</password>',
                     '<a.b.' * 20000 + '>', '<password>' * 20000, 'curl ' * 20000,
                     'curl ' + '-H "x" ' * 5000 + 'https://example.com', 'curl ' + 'a ' * 20000,
                     'curl -u ' + 'a' * 100000, 'curl -u "' + 'a' * 100000, 'curl -u a:' * 10000,
                     '--password ' * 10000, '--a-b-c-' * 12000, 'aB' * 50000, 'aBtoken' * 15000,
                     '&sig=' * 20000, 'ya29.' * 20000, 'nvapi-' * 16000, 'ya29.' + 'a-ya29.' * 14000,
                     'pscale_pw_' + '.' * 100000, 'abc1Q~' * 16000, '12345:A' * 14000,
                     'Şifre: değiştirilmedi.\n' * 4000, 'şifre: ' * 14000):
            with self.subTest(text=text[:12], length=len(text)):
                started = time.monotonic()
                redact(text, self.state)
                self.assertLess(time.monotonic() - started, 2.0)


if __name__ == '__main__':
    unittest.main()
