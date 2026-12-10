"""Backticks in a secret value: masked whole or left as written, never a mask with a tail.

Ported from AvenoxBeyin 3.18.0 (#907) and 3.19.0 (#919), MIT License, Copyright (c) 2026 Avenox.
Cortex keeps its own setx rules (the value must end the command and only the value is masked), so the
setx rows here are Cortex's; the class checks hold for every prefix. Synthetic values only.
"""
import itertools
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3 as runtime
import beyin_v3_jev as advisor
from beyin_v3_secrets import redact

VALUE = 'abcd1234efgh5678ijkl'
AFTERS = ('', ' ve devam', '.', ', sonra', "'yi kullan", 'değerini', '\nsonraki satır', '\r\nsonraki satır',
          ' `kod` sonra', '\nsonra', '\r\nsonra', '” dedi', "'lerindekilerden geç", '…')


class SecretBacktickTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-secret-backtick-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.state = root / 'state'
        self.store = runtime.MemoryStore(self.state, self.vault)

    def accepted(self, text):
        try:
            advisor._safe(self.store, {'statement': text})
            return True
        except ValueError:
            return False

    def whole_or_written(self, text, value):
        """None when text is kept as written (and Jev reads it) or masked with no 6-character piece of value
        left (and Jev refuses it); otherwise what went wrong."""
        result, count = redact(text, self.state)
        accepted = self.accepted(text)
        if result == text:
            return None if count == 0 and accepted else (text, result, count, accepted)
        pieces = {value[i:i + 6] for i in range(len(value) - 5)}
        if count >= 1 and '[REDACTED]' in result and not accepted and not any(p in result for p in pieces):
            return None
        return (text, result, count, accepted)

    def test_backtick_quoted_values_are_masked_whole_and_keep_markdown(self):
        for text, expected in (
                (f"export API_KEY=`{VALUE}`", "export [REDACTED]"),
                (f"```bash\nexport OPENAI_API_KEY=`{VALUE}`\n```", "```bash\nexport [REDACTED]\n```"),
                (f"API_KEY=`{VALUE}`.", "[REDACTED]."), (f"PASSWORD: `{VALUE}`; next", "[REDACTED]; next"),
                (f"secret=`{VALUE}`)", "[REDACTED])"), (f"API_KEY=`\"{VALUE}\"`", "[REDACTED]"),
                (f"API_KEY=``{VALUE}``", "[REDACTED]"), (f"- `OPENAI_API_KEY=`{VALUE}``", "- `[REDACTED]`"),
                (f"`API_KEY={VALUE}`", "`[REDACTED]`"), (f"API_KEY=`{VALUE}", "[REDACTED]"),
                (f"API_KEY=`{VALUE}\r\nsonra`", "[REDACTED]\r\nsonra`"),
                (f"API_KEY=`{VALUE}` ve TOKEN=`{VALUE}x`", "[REDACTED] ve [REDACTED]")):
            with self.subTest(text=text):
                result, count = redact(text, self.state)
                self.assertEqual(result, expected)
                self.assertGreaterEqual(count, 1)
        # Variable names, short or spaced inline code and non-secret names stay text.
        for text in ("Use `SECRET_KEY` or `API_KEY=` in the example.", "`SECRET_KEY=`\n`NEXT_SETTING_NAME`",
                     "Set `API_KEY=`, `TOKEN=` ve `SECRET=` adlari.", "TOKEN: `npm run build`",
                     "password: `correct horse battery staple`", "TOKEN=`config.secrets.token --flag`",
                     "`KEY=${VAR}`", f"KEY=`{VALUE}`", "TOKEN=```\nnot_a_secret_here\n```",
                     "token: `kisa`", "secret = `abc def ghi jkl`"):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_value_holding_backticks_is_masked_whole(self):
        # The quoted branch closed on the first inner backtick, reported a mask and left the tail of the
        # value in the note, in memory.sqlite3 and in what Jev and the MCP server send.
        for text, expected in (
                ("DB_PASSWORD=``Xy7#kL9a`mN2$pQ4!``", "[REDACTED]"),
                ("API_KEY=``abcdefgh`ijklmnop``", "[REDACTED]"),
                ("export DB_PASSWORD=``Xy7#kL9a`mN2$pQ4!`` ve devam", "export [REDACTED] ve devam"),
                ("password: ``Xy7#kL9a`mN2$pQ4!``.", "[REDACTED]."),
                ("- `OPENAI_API_KEY=``Xy7#kL9a`mN2$pQ4!```", "- `[REDACTED]`"),
                ("API_KEY=``Xy7#kL9a`mN2$pQ4!", "[REDACTED]"), ("API_KEY=``Xy7#kL9a`mN2$pQ4!`", "[REDACTED]"),
                ("API_KEY=```Xy7#kL9a`mN2$pQ4!```", "[REDACTED]"),
                ("API_KEY=```Xy7#kL9a``mN2$pQ4!``` ve", "[REDACTED] ve"),
                ("API_KEY=````Xy7#kL9a```mN2$pQ4!````", "[REDACTED]"),
                ("API key: ```Xy7#kL9a`mN2$pQ4!``` kullan", "[REDACTED] kullan"),
                ("API_KEY=`Xy7#kL9a`mN2$pQ4!` sonra", "[REDACTED] sonra"),
                ("API_KEY=`Xy7#kL9a`mN2$pQ4! sonra", "[REDACTED] sonra"),
                ("API_KEY=``Xy7#kL9a``mN2$pQ4!``", "[REDACTED]"),
                ("password: `Xy7#kL9amN2$pQ4!`'yi sakla", "[REDACTED] sakla"),
                ("DB_PASSWORD=Xy7#kL9a`mN2$pQ4!", "[REDACTED]"),
                ("export DB_PASSWORD=Xy7#kL9a``mN2$pQ4! ve devam", "export [REDACTED] ve devam"),
                ("- `OPENAI_API_KEY=Xy7#kL9a`mN2$pQ4!`", "- `[REDACTED]`"),
                ("API_KEY: Xy7#kL9a`'mN2$pQ4! sonra", "[REDACTED] sonra"),
                ("DB_PASSWORD=`Xy7#kL9a,mN2$pQ4!`", "[REDACTED]")):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))
                with self.assertRaises(ValueError):
                    advisor._safe(self.store, {'statement': text})
        # A backtick that a space follows ends a spaced span, which stays prose rather than losing only
        # its first word; variable names stay text.
        for text in ("API_KEY=``abcdefgh` ijk``", "API_KEY=`` Xy7#kL9a`mN2 ``", "Token: ``GITHUB_TOKEN``",
                     "API_KEY=```abcdefgh` ijk```", "API_KEY=````abcdefgh``` ijk````", "Token: ```GITHUB_TOKEN```"):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))
                advisor._safe(self.store, {'statement': text})

    def test_closing_backtick_and_marks_after_inline_code_stay_outside(self):
        for text, expected in (
                (f"- `OPENAI_API_KEY={VALUE}`", "- `[REDACTED]`"),
                (f"`API_KEY={VALUE}`, `TOKEN=x`", "`[REDACTED]`, `TOKEN=x`"),
                ("`API_KEY=abcdefghij`'yi ayarla", "`[REDACTED]`'yi ayarla"),
                ("`API_KEY=abcdefghij`’nin değeri", "`[REDACTED]`’nin değeri"),
                ("`API_KEY=Xy7kL9amN2pQ`'larındaki satır", "`[REDACTED]`'larındaki satır"),
                ("- `SECRET_KEY=Xy7kL9amN2pQ`'ındakileri sil", "- `[REDACTED]`'ındakileri sil"),
                ("`API_KEY=abcdefghij`'lerinizdekilerden geç", "`[REDACTED]`'lerinizdekilerden geç"),
                ('“`API_KEY=abcdefghij`” dedi', '“`[REDACTED]`” dedi'), ('`API_KEY=Xy7kL9amN2pQ`’', '`[REDACTED]`’'),
                ("`API_KEY=Xy7kL9amN2pQ`'yi…", "`[REDACTED]`'yi…"), ('`API_KEY=Xy7kL9amN2pQ`» dedi', '`[REDACTED]`» dedi'),
                ('`API_KEY=Xy7kL9amN2pQ`… sonra', '`[REDACTED]`… sonra'), ('‘`TOKEN=Xy7kL9amN2pQ`’ yaz', '‘`[REDACTED]`’ yaz'),
                ('API_KEY=`Xy7kL9amN2pQ`” dedi', '[REDACTED]” dedi')):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))

    def test_fenced_blocks_and_short_spans_stay_text_and_pass_jev(self):
        for text in ("## API key:\n```javascript\nconst x = 1\n```",
                     "Access token:\n```typescript\nconst t = process.env.TOKEN\n```\nSonraki paragraf",
                     "Password:\n```sh-session\n$ ls\n```", "Token: ```javascript",
                     "Secret key:\r\n````markdown\r\n```js\r\nx\r\n```\r\n````",
                     'token: `kisa`\ndevam', 'Password: `abc`\nok', 'API key: `.env`\nbitti',
                     'Not: secret: `yok`\n#etiket', 'token: `kisa`\r\n`kod`', 'Token: `abc`\n`Xy7kL9amN2`',
                     'API key: ```js\nconst x=1\n```', 'API key: ``ab`c``\nsonra'):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))
                advisor._safe(self.store, {'statement': text})
        for text, expected in ((f"API_KEY=```{VALUE}```", "[REDACTED]"),
                               ('token: `Xy7kL9amN2`\ndevam', '[REDACTED]\ndevam'),
                               ('token: `Xy7kL9amN2\ndevam', '[REDACTED]\ndevam')):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))
                with self.assertRaises(ValueError):
                    advisor._safe(self.store, {'statement': text})

    def test_variable_names_after_a_secret_label_stay_text(self):
        # Docs name the variable that holds a credential ("Token: `GITHUB_TOKEN`", "`OPENAI_API_KEY=`
        # gerekli"); masking the name hid nothing and made Jev skip every query that found the note.
        secret = 'Xy7kL9amN2pQ4zR8'
        for label, name, (opening, closing), after in itertools.product(
                ('Token: ', 'API key: ', 'password: ', '- Secret: ', 'OPENAI_API_KEY='),
                ('OPENAI_API_KEY', 'GITHUB_TOKEN', 'DB_PASSWORD'), (('`', '`'), ('``', '``')),
                ('', ' gerekli', '.', ', sonra', "'yi ayarla", ' ve `ANTHROPIC_API_KEY=` gerekli', '\nsonra')):
            for form in (name, name + '=', name + '=""', name + "=''"):
                text = label + opening + form + closing + after
                with self.subTest(text=text):
                    self.assertEqual(redact(text, self.state), (text, 0))
            for form in (name + '=' + secret, secret, name + '=`' + secret):
                text = label + opening + form + closing + after
                with self.subTest(text=text):
                    result, count = redact(text, self.state)
                    self.assertGreaterEqual(count, 1)
                    self.assertNotIn('Xy7kL9', result)
                    self.assertNotIn('N2pQ4zR8', result)
                    with self.assertRaises(ValueError):
                        advisor._safe(self.store, {'statement': text})
        # Mixed case, lower case, no underscore or an unclosed span is still a value.
        for text in (f"API_KEY=`{VALUE.upper()}`", "API_KEY=`Abcd1234_EFGH5678`", "API_KEY=`abcd1234_efgh5678`",
                     "TOKEN=`GITHUB_TOKEN_VALUE"):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), ('[REDACTED]', 1))

    def test_empty_assignment_kept_as_text_passes_jev_card_scan(self):
        # Jev's cards hold a note as a JSON string inside JSON: a line break after the closing backtick is
        # \\n there and the end of the note adds \", to the marks. Text kept as written must pass Jev.
        secret = 'Xy7kL9amN2pQ4zR8'

        def card(text):
            statement = json.dumps(dict(text=text, excerpt_truncated=False, project='p'), ensure_ascii=False)
            return ['kurulum nasil', [dict(id='n1', title='Kurulum', statement=statement,
                                           scope='project:p', domains=['note'])]]

        for label, after in itertools.product(
                ('Token: ', 'API key: ', '- Secret: ', 'OPENAI_API_KEY='),
                ('', '\nsonra', '.', '.\nsonra', '...', '!?', ',\n- sonraki', "'yi\nayarla", '’nin.', '”\nsonra', '"',
                 ' gerekli', "'yi ayarla")):
            for form in ('`GITHUB_TOKEN=`', '``DB_PASSWORD=``', '`OPENAI_API_KEY=`'):
                text = label + form + after
                with self.subTest(text=text):
                    self.assertEqual(redact(text, self.state), (text, 0))
                    advisor._safe(self.store, {'statement': text})
                    advisor._safe(self.store, card(text))
            for form in (f'`GITHUB_TOKEN={secret}`', f'`GITHUB_TOKEN=`{secret}', f'`GITHUB_TOKEN=`.{secret}',
                         f'`GITHUB_TOKEN=`"{secret}'):
                text = label + form + after
                with self.subTest(text=text):
                    result, count = redact(text, self.state)
                    self.assertGreaterEqual(count, 1)
                    self.assertNotIn('Xy7kL9', result)
                    self.assertNotIn('N2pQ4zR8', result)
                    with self.assertRaises(ValueError):
                        advisor._safe(self.store, card(text))

    def test_comma_semicolon_and_closing_quote_end_a_value(self):
        # A comma or a semicolon ends an unquoted value and a closing quote ends a quoted one, so the next
        # setting in compact JSON, a connection string or a key=value list stays readable. A value holding
        # one of these characters has to be quoted or put in backticks (known limit).
        for text, expected in (
                ('{"password":"abcdefghij","host":"db.example.com","port":5432}', '{[REDACTED]:5432}'),
                ("Server=x;Password=abcdefgh;Database=foo;", "Server=x;[REDACTED];Database=foo;"),
                ("token=abcdefgh,mode=fast", "[REDACTED],mode=fast"),
                ("DB_PASSWORD=Xy7#kL9a,mN2$pQ4!", "[REDACTED],mN2$pQ4!"),
                ("API_KEY: Xy7#kL9a;mN2$pQ4!.", "[REDACTED];mN2$pQ4!."),
                ("setx API_KEY Xy7kL9am;N2pQ4zR8, sonra", "setx API_KEY [REDACTED];N2pQ4zR8, sonra"),
                ('password="Xy7#kL9a"mN2$pQ4!', "[REDACTED]mN2$pQ4!"),
                ("setx API_KEY 'Xy7kL9am'N2pQ4zR8", "setx API_KEY '[REDACTED]'N2pQ4zR8"),
                ('DB_PASSWORD="Xy7#kL9a,mN2$pQ4!"', "[REDACTED]")):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))

    def test_backtick_spans_are_masked_whole_or_left_as_written(self):
        # Class check over a fixed grid: every opening run of 1-6 backticks, a value holding 0-3 backticks
        # in a row, a closing run of 0-6 and the text after it.
        values = (('Xy7#kL9a', 'mN2$pQ4!'), ('Xy7#k', 'L9amN2$pQ4!'), ('Xy7#kL9amN2', '$pQ4!z'),
                  ('Xy7#​kL9a', 'mN2$pQ4!'), ('kisa', ''))
        failures, outcomes = [], {'masked': 0, 'kept': 0}
        for prefix, opening, inner, (head, tail), closing, after in itertools.product(
                ('API_KEY=', 'password: ', '- `OPENAI_API_KEY='), range(1, 7), range(4), values, range(7), AFTERS):
            value = head + '`' * inner + tail
            text = prefix + '`' * opening + value + '`' * closing + after
            problem = self.whole_or_written(text, value)
            outcomes['kept' if redact(text, self.state)[0] == text else 'masked'] += 1
            if problem:
                failures.append(problem)
        self.assertEqual(failures[:10], [])
        self.assertGreater(outcomes['masked'], 0)
        self.assertGreater(outcomes['kept'], 0)

    def test_unquoted_spans_are_masked_whole_or_left_as_written(self):
        # Same class check for values no backtick opens, with backticks, commas or semicolons inside. A
        # comma or a semicolon ends an unquoted assignment value: there the head is masked on its own and
        # the rest stays as written. A setx value must end the command: a semicolon does, a comma does
        # not (the value is then left as written).
        values = (('Xy7#kL9a', 'mN2$pQ4!'), ('Xy7#k', 'L9amN2$pQ4!'), ('Xy7#kL9amN2', '$pQ4!z'),
                  ('Xy7#​kL9a', 'mN2$pQ4!'))
        wrappers = (('', ''), ('', '`'), ('', '``'), ('', '```'), ('`', '`'), ('`', ''), ('"', '"'), ("'", "'"))
        inners = [''.join(run) for size in range(4) for run in itertools.product('`,;', repeat=size)]
        failures, outcomes = [], {'masked': 0, 'kept': 0, 'split': 0}
        for prefix, (opening, closing), inner, (head, tail), after in itertools.product(
                ('DB_PASSWORD=', 'export DB_PASSWORD=', 'API_KEY: ', '- `OPENAI_API_KEY=', 'setx API_KEY ',
                 'set -x API_KEY '), wrappers, inners, values, AFTERS):
            value = head + inner + tail
            text = prefix + opening + value + closing + after
            result, count = redact(text, self.state)
            cut = min((value.index(mark) for mark in ',;' if mark in value), default=None)
            if not opening and cut is not None and (not prefix.startswith('set') or result != text):
                outcomes['split'] += 1
                start = prefix + value[:cut]
                expected = redact(start, self.state)
                if (result, count) != (expected[0] + text[len(start):], expected[1]):
                    failures.append((text, result, count))
                continue
            outcomes['kept' if result == text else 'masked'] += 1
            problem = self.whole_or_written(text, value)
            if problem:
                failures.append(problem)
        self.assertEqual(failures[:10], [])
        self.assertGreater(outcomes['masked'], 0)
        self.assertGreater(outcomes['kept'], 0)
        self.assertGreater(outcomes['split'], 0)

    def test_setx_values_with_backticks_are_masked_whole(self):
        # A setx value in inline code, or one holding a PowerShell escape (`$, `"), was left as written, and
        # a value cut by a backtick or a parenthesis inside it was masked up to there with the rest showing.
        for text, expected in (
                ('setx API_KEY `Xy7kL9amN2pQ4zR8`', 'setx API_KEY `[REDACTED]`'),
                ('setx API_KEY `Xy7kL9amN2pQ4zR8` /M', 'setx API_KEY `[REDACTED]` /M'),
                ('set -x API_KEY `Xy7kL9amN2pQ4zR8`', 'set -x API_KEY `[REDACTED]`'),
                ('setx API_KEY `Xy7kL9am,N2pQ4zR8`', 'setx API_KEY `[REDACTED]`'),
                ('setx API_KEY `Xy7kL9am,N2pQ4zR8`, sonra', 'setx API_KEY `[REDACTED]`, sonra'),
                ('setx API_KEY Xy7kL9am`N2pQ4zR8', 'setx API_KEY [REDACTED]'),
                ('setx API_KEY Xy7kL9am)N2pQ4zR8', 'setx API_KEY [REDACTED]'),
                ('setx DB_PASSWORD `$Xy7kL9am2 /M', 'setx DB_PASSWORD [REDACTED] /M'),
                ('setx API_KEY `$Xy7kL9am2 && echo ok', 'setx API_KEY [REDACTED] && echo ok'),
                ('setx API_KEY `$ab`$Xy7kL9am2', 'setx API_KEY [REDACTED]'),
                ('setx API_KEY Xy7kL9amN2pQ4zR8`$Ab12 /M', 'setx API_KEY [REDACTED] /M'),
                ('PS> setx DB_PASSWORD `0Xy7kL9amN2pQ4zR8 2>$null', 'PS> setx DB_PASSWORD [REDACTED] 2>$null'),
                ('`setx API_KEY Xy7kL9amN2pQ4zR8`', '`setx API_KEY [REDACTED]`'),
                ("`setx API_KEY Xy7kL9amN2pQ4zR8`'yi çalıştır", "`setx API_KEY [REDACTED]`'yi çalıştır"),
                ('`set -x API_KEY Xy7kL9amN2pQ4zR8`.', '`set -x API_KEY [REDACTED]`.')):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (expected, 1))
                with self.assertRaises(ValueError):
                    advisor._safe(self.store, {'statement': text})
        # Prose after an unclosed span, or a value glued to more text, is not the end of a command.
        for text in ('setx API_KEY `Xy7kL9amN2pQ4zR8 devam', 'setx API_KEY Xy7kL9am`N2pQ4zR8 devam',
                     'setx API_KEY $GITHUB_TOKEN2', 'setx API_KEY `kisa`', 'setx API_KEY `komutunu` kullan'):
            with self.subTest(text=text):
                self.assertEqual(redact(text, self.state), (text, 0))

    def test_setx_spans_are_masked_whole_or_left_as_written(self):
        values = (('Xy7kL9am', 'N2pQ4zR8'), ('$Xy7k', 'L9amN2pQ'), ('kisa', 'mN2pQ4zR8'), ('Xy7kL9a', ''),
                  ('"Xy7kL9am', '"'), ('Xy7#kL9', 'a,mN2$pQ4!'), ('Ab1cde', ''))
        afters = ('', ' /M', ' && echo ok', ', sonra', "'yi kullan", '"', '\nsonra', '” dedi', ' devam')
        failures, masked = [], 0
        for prefix, opening, inner, (head, tail), closing, after in itertools.product(
                ('setx API_KEY ', 'setx /m DB_PASSWORD ', 'set -x API_KEY ', '`setx API_KEY '),
                range(5), range(4), values, range(5), afters):
            value = head + '`' * inner + tail
            text = prefix + '`' * opening + value + '`' * closing + after
            result, count = redact(text, self.state)
            if result == text:
                continue
            masked += 1
            if count < 1 or any(piece in result for piece in re.findall(r'[A-Za-z0-9]{6,}', value)):
                failures.append((text, result, count))
        self.assertEqual(failures[:10], [])
        self.assertGreater(masked, 1000)

    def test_backtick_runs_stay_linear(self):
        for text in ('password=' + '`' * 100000, 'password=`' + 'a' * 100000 + ' x', 'password=`' * 20000,
                     'password=' + '`a' * 50000, 'password=`' + 'A_' * 100000 + 'A`', 'password=' + '`' * 100000 + 'A_B',
                     'password:\n```javascript\n' * 20000, 'password=``' + 'a`' * 50000 + ' x',
                     'API_KEY: ``' + 'ab`' * 50000 + '`', 'password=``' * 20000, 'password=```' + 'a``' * 70000 + ' x',
                     'password=```abcdefgh' * 15000 + ' x',
                     ''.join('password=' + '`' * n + 'abcdefgh' for n in range(600, 0, -1)) + ' x',
                     'password: ' + '```abcdefgh`` ' * 30000, 'API_KEY=`abcdefgh' + '`' * 200000 + 'x y',
                     'password=abcdefgh' + '`' * 200000 + 'a', 'password=abcdefgh' + ',;`' * 100000 + ' x',
                     'password=abcdefgh`' * 30000, 'setx API_KEY abcd1234,' + '`' * 200000 + 'b',
                     'setx API_KEY `' + 'a1' * 100000 + ' x', 'setx API_KEY ' + '`' * 200000 + '1',
                     'setx API_KEY `1' + '.' * 200000 + 'x', 'setx API_KEY `$' + 'a`$' * 70000 + '1 /M',
                     'setx API_KEY `1abcdefg ' * 20000, 'set -x API_KEY ' + '`a1' * 70000 + '``` x',
                     'setx API_KEY a1' + ')a' * 100000 + ' x', 'setx API_KEY a1' + '`)' * 100000,
                     'Token: `A_B=` ' * 20000, 'password=`A_B=``' * 20000,
                     ('Token: `A_B=`' + '\\' * 9 + 'n ') * 20000, ("Token: `A_B=`'" + 'a' * 20 + '\\' * 9 + 'n ') * 10000):
            with self.subTest(text=text[:12], length=len(text)):
                started = time.monotonic()
                redact(text, self.state)
                self.assertLess(time.monotonic() - started, 2.0)


if __name__ == '__main__':
    unittest.main()
