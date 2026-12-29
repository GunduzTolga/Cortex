"""`context --compact-json`: the same result in fewer tokens for an agent that reads it.

The default output stays byte for byte what it was (indented ASCII JSON), so every reader
that parses it is unaffected. With the option the result is one line of UTF-8 with real
characters; characters a terminal acts on, hides or reorders stay escaped, and a stream that
cannot take UTF-8 still gets ASCII. Idea from AvenoxBeyin 3.21.1 (#1332), MIT License,
Copyright (c) 2026 Avenox.
"""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from v3_package_helpers import inherited_env

ROOT = Path(__file__).resolve().parents[1]
TRICKY = '‮​\x7f\x85 '  # bidi override, zero width space, DEL, NEL, line separator


def load_cli():
    spec = importlib.util.spec_from_file_location('beyin_cli_compact_json', ROOT / 'scripts/beyin_v3.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CompactJsonTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name) / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.state = Path(self.temp.name) / 'state'
        for n, body in enumerate(('Çalışma düzeni: kısa yaz, kaynağı göster; şirket notları öğle arasında.',
                                  'Ölçüm günlüğü: ışık, ğ ve ü harfleri kalır. Kontrol ' + TRICKY + ' sonu.')):
            (self.vault / 'notes' / f'not-{n}.md').write_text(
                '---\n{"id":"not-%d","kind":"fact","project":"demo","visibility":"internal"}\n---\n' % n + body + '\n',
                encoding='utf-8')
        self.assertEqual(self.run_cli('sync').returncode, 0)

    def run_cli(self, *args, encoding='utf-8'):
        env = inherited_env(PYTHONIOENCODING=encoding)
        return subprocess.run([sys.executable, str(ROOT / 'scripts/beyin_v3.py'), '--vault', str(self.vault),
                               '--state', str(self.state), *args], capture_output=True, env=env, timeout=120)

    def test_same_result_in_one_line_of_real_characters(self):
        query = ('context', 'çalışma ölçüm günlüğü', '--no-sync', '--limit', '5')
        plain = self.run_cli(*query)
        compact = self.run_cli(*query, '--compact-json')
        self.assertEqual((plain.returncode, compact.returncode), (0, 0), compact.stderr)
        parsed = json.loads(plain.stdout.decode('ascii'))
        self.assertGreaterEqual(len(parsed['records']), 2)
        text = compact.stdout.decode('utf-8')
        self.assertEqual(json.loads(text), parsed)
        # One line, ended as print ends it on this platform (CRLF on Windows).
        self.assertEqual(text.count('\n'), 1)
        self.assertTrue(text.endswith('}' + os.linesep), repr(text[-5:]))
        self.assertIn('Çalışma düzeni', text)
        self.assertNotIn('\\u00c7', text)
        self.assertNotIn('": ', text)
        self.assertLess(len(text), len(plain.stdout.decode('ascii')) * 0.8)
        # A character a terminal acts on, hides or reorders stays an escape.
        for ch in TRICKY:
            self.assertNotIn(ch, text)
        self.assertIn('\\u202e\\u200b\\u007f\\u0085\\u2028', text)

    def test_default_output_is_unchanged(self):
        plain = self.run_cli('context', 'çalışma', '--no-sync')
        self.assertEqual(plain.returncode, 0, plain.stderr)
        raw = plain.stdout.decode('ascii')
        # Byte for byte as before, line ends included: print writes CRLF on Windows, as it always did.
        expected = json.dumps(json.loads(raw), ensure_ascii=True, indent=2) + '\n'
        self.assertEqual(raw, expected.replace('\n', os.linesep))

    def test_a_windows_code_page_pipe_gets_utf8(self):
        # A piped Windows console writes the ANSI code page unless the output is switched to UTF-8.
        compact = self.run_cli('context', 'çalışma', '--no-sync', '--compact-json', encoding='cp1252')
        self.assertEqual(compact.returncode, 0, compact.stderr)
        self.assertIn('Çalışma düzeni', compact.stdout.decode('utf-8'))

    def test_a_stream_that_cannot_take_utf8_gets_ascii(self):
        cli = load_cli()
        out = io.StringIO()  # no encoding to switch, as a caller capturing the output has
        with redirect_stdout(out), mock.patch.dict(os.environ, {'BEYIN_V3_NO_SPAWN': '1'}):
            code = cli.main(['--vault', str(self.vault), '--state', str(self.state),
                             'context', 'çalışma', '--no-sync', '--compact-json'])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertTrue(text.isascii())
        self.assertEqual(text.count('\n'), 1)
        self.assertIn('\\u00c7al\\u0131\\u015fma', text)
        self.assertEqual(json.loads(text)['records'][0]['source'], 'notes/not-0.md')

    def test_errors_and_other_commands_keep_their_shape(self):
        empty = self.run_cli('context', ' ', '--no-sync', '--compact-json')
        self.assertEqual(empty.returncode, 1)
        self.assertEqual(json.loads(empty.stderr.decode('ascii'))['error'], 'ValueError')
        # The option belongs to context alone.
        other = self.run_cli('sync', '--compact-json')
        self.assertNotEqual(other.returncode, 0)


if __name__ == '__main__':
    unittest.main()
