"""Provider tokens and passwords given in short command-line flags; synthetic values only.

Ported from AvenoxBeyin 3.30.0 (#1685, #1686, #1690, #1694), MIT License, Copyright (c) 2026 Avenox.
A Sentry organization token, every Doppler token type, Rails' SECRET_KEY_BASE and the password after
sshpass -p, mysql -p, docker login -p and redis-cli -a were written into the note as they were.
"""
import base64
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from beyin_v3_secrets import redact

VALUE = 'Synth3ticValue99'


class SecretToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-tools-')
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'

    def test_sentry_organization_token_is_redacted(self):
        # Sentry organization auth tokens (SENTRY_AUTH_TOKEN in CI): sntrys_, a base64 JSON
        # claim that opens with eyJ, an underscore and a 43-character secret.
        claim = base64.b64encode(json.dumps({'iat': 1766000000.0, 'url': 'https://sentry.io',
                                             'region_url': 'https://us.sentry.io', 'org': 'acme'}).encode()).decode()
        value = 'sntrys_' + claim + '_' + 'k' * 43
        for text in (value, f'Anahtar: {value} (sentetik).', f'"{value}"', f'key={value}&x=1'):
            with self.subTest(text=text[:12]):
                filtered, count = redact(text, self.state)
                self.assertGreaterEqual(count, 1)
                self.assertNotIn(claim, filtered)
                self.assertNotIn('k' * 43, filtered)
        for text in ('sntrys_ önekiyle başlar', 'sntrys_' + claim, 'sntrys_eyJ_' + 'k' * 43):
            with self.subTest(text=text[:24]):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_sentry_organization_token_ends_where_its_secret_does(self):
        # The claim keeps its base64 padding, so the org name decides whether = precedes the secret.
        paddings = set()
        for org in ('acme', 'acme1', 'acme12'):
            claim = base64.b64encode(json.dumps({'iat': 1766000000.0, 'url': 'https://sentry.io',
                                                 'org': org}).encode()).decode()
            paddings.add(claim.count('='))
            value = 'sntrys_' + claim + '_' + 'k' * 43
            with self.subTest(org=org):
                self.assertEqual(redact(value + '.', self.state), ('[REDACTED].', 1))
                for text in (value + 'k', value + '_x', 'sntrys_' + claim.replace('eyJ', 'abc', 1) + '_' + 'k' * 43):
                    self.assertEqual(redact(text, self.state), (text, 0))
        self.assertEqual(paddings, {0, 1, 2})

    def test_every_doppler_token_type_is_redacted(self):
        # Doppler writes the token type after dp.: personal (pt), service (st), service account
        # (sa), CLI (ct), SCIM and audit tokens; a CI pipeline usually holds a service token.
        for kind in ('pt', 'st', 'sa', 'ct', 'scim', 'audit'):
            value = f'dp.{kind}.' + 'Ab3' * 14 + 'x'
            for text in (value, f'DOPPLER_TOKEN: {value} (sentetik).', f'"{value}"'):
                with self.subTest(text=text[:16]):
                    filtered, count = redact(text, self.state)
                    self.assertGreaterEqual(count, 1)
                    self.assertNotIn(value[6:], filtered)
        for text in ('dp.st. önekli servis anahtarı', 'dp.xx.' + 'Ab3' * 14 + 'x', 'dp.st.' + 'Ab3' * 10):
            with self.subTest(text=text[:16]):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_doppler_service_token_with_its_config_name_is_redacted(self):
        # The documented formats (docs.doppler.com/reference/auth-token-formats): a service token
        # names its config after st., a service account identity token is said., and the key is
        # 40 to 44 characters long.
        key = 'Ab3' * 14 + 'xY'
        for value in (f'dp.st.prd.{key[:43]}', f'dp.st.dev_personal-2.{key[:40]}', f'dp.said.{key}',
                      f'dp.ct.{key[:40]}', f'dp.pt.{key}'):
            with self.subTest(text=value[:16]):
                self.assertEqual(redact(f'Anahtar {value}.', self.state), ('Anahtar [REDACTED].', 1))
        for text in (f'dp.st.{key[:39]}', f'dp.st.prd.{key}z', f'dp.ct.prd.{key}', f'dp.st.Üretim.{key}',
                     f'dp.st.{"a" * 36}.{key}', 'dp.st.prd.log dosyası'):
            with self.subTest(text=text[:24]):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_tool_short_password_flags_are_redacted(self):
        value = 'Synth3ticValue99xyz'
        for text, kept in (('sshpass -p %s ssh deploy@host', 'ssh deploy@host'),
                           ("sshpass -p '%s' scp a b", 'scp a b'), ('sshpass -p%s ssh h', 'ssh h'),
                           ('mysql -u root -p%s app', 'mysql -u root'), ('mariadb-dump -p"%s" db', 'db'),
                           ('mysqldump -uroot -p%s --all-databases', '--all-databases'),
                           ('docker login -u ci -p %s registry.example.com', 'registry.example.com'),
                           ('redis-cli -h cache -a %s ping', 'redis-cli -h cache')):
            with self.subTest(text=text):
                filtered, count = redact(text % value, self.state)
                self.assertEqual(count, 1)
                self.assertNotIn(value, filtered)
                self.assertIn(kept, filtered)
        # A bare -p prompts for the password; -P is a port; a variable holds no value.
        for text in ('mysql -u root -p app', 'mysql -P 3306 -p app', 'mysql -P3306 app', 'sshpass -f pw.txt ssh h',
                     'sshpass -p "$SSHPASS" ssh h', 'docker login -p', 'redis-cli -a $REDIS_PASS ping',
                     'pip install -p 3.11 paket', 'cat -p dosya', 'ssh -p 2222 host'):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))

    def assert_flag_value_masked(self, text, value):
        """The value is gone in the note, in its JSON form and in a card's JSON inside JSON, and a
        masked text is clean, or every later edit and Jev query of the note would be refused."""
        nested = json.dumps(text, ensure_ascii=False)
        for form in (text, nested, json.dumps(nested, ensure_ascii=False)):
            with self.subTest(text=form):
                filtered, count = redact(form, self.state)
                self.assertEqual(count, 1)
                self.assertNotIn(value, filtered)
                self.assertEqual(redact(filtered, self.state), (filtered, 0))

    def assert_flag_text_kept(self, text):
        nested = json.dumps(text, ensure_ascii=False)
        for form in (text, nested, json.dumps(nested, ensure_ascii=False)):
            with self.subTest(text=form):
                self.assertEqual(redact(form, self.state), (form, 0))

    def test_short_password_flag_is_found_among_its_tools_own_arguments(self):
        value = 'Synth3ticValue99xyz'
        for text in ('sshpass -v -P word -p %s ssh h', 'sshpass -Pword: -p %s ssh h',
                     'sshpass -p %s rsync -e "ssh -p 2222" a b', 'mysql app -uroot -p%s',
                     'mysqldump app users -u root -p%s > x.sql', 'mysqldump -u root app -p%s > x.sql',
                     'mysql -h "db host" -P 3307 --protocol tcp -e \'select 1;\' -p%s app',
                     'docker exec mysql mysqldump -uroot -p%s app', 'bash -c "mysql -uroot -p%s"',
                     'mysql.exe -uroot -p%s', 'mysqlcheck -p%s app', 'mariadb-import -p%s app',
                     'mysql_upgrade -p%s', 'mysql -u root \\\n  -p%s app', 'mysql -u root \\\r\n  -p%s app',
                     'mysql -u root\\\n  -p%s app',
                     'docker --config x login ghcr.io -u ci -p %s', 'docker login -u ci -p%s',
                     'docker login -u ci -p=%s', 'docker login \\\n  -u ci \\\n  -p %s ghcr.io',
                     'podman login -u ci -p %s quay.io', 'redis-cli --tls -h h -p 6380 -n 1 -a %s info',
                     'valkey-cli -a %s ping'):
            if '\r' not in text:
                self.assert_flag_value_masked(text % value, value)
            else:
                self.assertEqual(redact(text % value, self.state), (text % '[REDACTED]', 1))
                self.assertEqual(redact(json.dumps(text % value), self.state)[1], 1)

    def test_short_password_flag_value_is_masked_whole(self):
        value = 'Synth3ticValue99xyz'
        for text in ("mysql -p'ab c;%s' db", 'mysql -p"ab c&%s" db', 'mysql -pab\\;%s db', 'mysql -pab\\&%s db',
                     'sshpass -p ab\\ %s ssh h', "mysql -pab'%s' db", 'mysql -pab"%s"cd db', "mysql -p'$x%s' db",
                     'mysql -p#%s db', 'mysql -p,%s db', 'mysql -p",%s" db', 'mysql -p%s<x.sql', "mysql -p'%s'>x.sql", '(mysql -p%s)',
                     'mysql -p%s, sonra', "mysql -p%s'yi dene", '`mysql -p%s`', 'docker login -u ci -p "%s"',
                     "docker login -u ci -p '%s'", 'docker login -u ci -p %s.'):
            self.assert_flag_value_masked(text % value, value)
        # A weak value attached to the flag or in quotes is still a password.
        for text, weak in (('mysql -uroot -proot db', '-proot'), ('mysql -uroot -p1234 db', '1234'),
                           ("sshpass -p 'gizlim' ssh h", 'gizlim'), ('sshpass -pgizlim ssh h', 'gizlim'),
                           ('redis-cli -a foobared9 ping', 'foobared9'), ('sshpass -p MyPass ssh h', 'MyPass'),
                           ('sshpass -p kedi!kopek ssh h', 'kopek'),
                           ('docker login -u a -p abcdefghijklmnop r', 'abcdefghijklmnop')):
            self.assert_flag_value_masked(text, weak)

    def test_short_flag_of_another_command_or_in_prose_stays_text(self):
        for text in (
                # The flag belongs to another command on the same line or on the next one.
                'sshpass -e ssh -p 2222 deploy@host', 'sshpass -f pw.txt scp -p dosya9 h:',
                'sshpass -p "$SSHPASS" ssh -p 2222 h', 'sshpass kur, sonra ssh -p 2222 h',
                'docker run -d --name mysql -p3306:3306 mysql:8', 'docker run --name mysql -p127.0.0.1:3306:3306 x',
                'docker run --name mariadb -p3300-3306:3300-3306/tcp x', 'mysql için mkdir -pv /var/lib/x',
                'mysql verisi cp -pr a b', 'mysql ve psql -p5432', 'mysql -h x yerine ssh -p2222 h',
                'mysql -u root -p ardından mkdir -pv /x', 'mysql -u root -p app; ssh -p2222 h',
                'mysql -u root; ssh -p2222 h', 'mysql -u root | nc -p2222 h',
                'mysql -u root\nssh -p2222 h', 'docker login then docker run -p 8080:80 nginx',
                'docker login sonrası -p 8080:80 ile', 'docker login\ndocker run -p 80801 x', 'docker ps -p x99yz',
                'redis-cli get x -a dosya99', 'redis-cli yoksa apt list -a redis7', 'redis-cli -h h -p 6379 ping',
                'my-mysql -p99x', 'mysqld -p99x', 'tar -xpf a9.tar', 'mkdir -p a9/b', 'cp -p a9 b', 'psql -p 5432',
                # The flag is named in a sentence.
                'mysql -u root -p, sonra parola', 'mysql -u root -p.', '(mysql -u root -p)', '**mysql -u root -p**',
                'mysql -u root -p<dump9.sql', "mysql -p'yi kullan", "mysql -p'yi kullan, Docker'da çalışır",
                'mysql -p\u2019yi kullan', "'mysql -p' ile 'mysql -P' farklı", 'mysql -p/--password bayrağı',
                'mysql -password', 'mysql -port 3306', 'sshpass -p kullanma, parola geçmişte kalır',
                'sshpass -p kullanmamalısınız', 'Use sshpass -p only in tests', 'docker login -p yerine başka yol',
                'docker login -p 80 kez', 'docker login -password-stdin', 'redis-cli -a parolayı açık yazar'):
            self.assert_flag_text_kept(text)

    def test_short_flag_placeholders_and_code_stay_text(self):
        for text in (
                'mysql -uroot -p<parola> db', 'mysql -uroot -p[parola9] db', 'mysql -uroot -pPASSWORD db',
                'mysql -uroot -pparola db', 'mysql -uroot -pŞİFRE, sonra', 'mysql -uroot -pSifre db',
                'mysql -uroot -pPASSWORD\nshow tables9', 'sshpass -p "$(cat pw9 x)" ssh h', 'docker login -p=$HUB9 r',
                'mysql -uroot -pDB_PASSWORD db', 'mysql -uroot -p***** db', 'mysql -uroot -p%MYSQL_PWD% db',
                'mysql -uroot -p{{ db_pass9 }} db',
                'sshpass -p "<parolanız 9>" ssh h', 'docker login -u ci -p "{{ hub_pass9 }}"',
                'docker login -u ci -p ${{ secrets.HUB9 }}', 'docker login -u ci -p "${HUB9}"',
                "mysql -uroot -p'$PASS9' db", "mysql -uroot -p'$pass' db", 'mysql -uroot -p$PASS9 db',
                'f"sshpass -p {pw9} ssh {host}"', '"mysql -u%s -p%s %s" % x', '"mysql -p%(pw9)s" % x',
                '"docker login -p " + token9 + " r"', "'mysql -p'.$pass9.' db'", "'mysql -p'+pass9+' db'",
                '{"command":"mysql -u root -p","x9":true,"y":1}', '["sshpass -p","x9","y"]',
                'mysql -uroot -p[REDACTED]>x.sql', 'sshpass -p "[REDACTED]" ssh h'):
            self.assert_flag_text_kept(text)

    def test_rails_secret_key_base_redacts(self):
        # Rails signs and encrypts sessions and credentials with secret_key_base (SECRET_KEY_BASE in
        # the environment); unlike SECRET_KEY_ID it is the secret itself.
        for text in (f'SECRET_KEY_BASE={VALUE}', f'export SECRET_KEY_BASE="{VALUE}"',
                     f'  secret_key_base: {VALUE}', f'"secretKeyBase": "{VALUE}"'):
            with self.subTest(text=text):
                filtered, count = redact(text, self.state)
                self.assertEqual(count, 1)
                self.assertNotIn(VALUE, filtered)
        for text in (f'SECRET_KEY_ID={VALUE}', f'SECRET_KEY_BASENAME={VALUE}', 'SECRET_KEY_BASE=short'):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_a_long_line_of_tool_names_and_options_is_read_in_linear_time(self):
        def seconds(text):
            started = time.perf_counter()
            redact(text, self.state)
            return time.perf_counter() - started
        plain = min(seconds('kelime ' * 15000) for _ in range(3))
        for text in ('mysql ' * 20000, 'mysql -a ' * 15000, 'mysql -a b c ' * 10000, 'mysql -a"' * 15000,
                     'mysql -a "' * 12000, 'mysql -p"a ' * 12000, 'mysql \\\n' * 15000, 'mysql -' + 'a' * 100000,
                     'mysql -p' + '\\a' * 50000, 'mysql -p' + "a'b" * 40000, 'mysql' + ' ' * 100000 + 'x',
                     'docker login ' * 10000, 'docker -a login -a ' * 6000, 'sshpass -P a -v ' * 8000,
                     'redis-cli -h a ' * 8000):
            with self.subTest(text=text[:12], length=len(text)):
                # Relative to plain text on the same machine: a quadratic scan is thousands of times slower.
                self.assertLess(min(seconds(text) for _ in range(2)), 150 * plain + 1)


if __name__ == '__main__':
    unittest.main()
