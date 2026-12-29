"""`beyin.py --version` and `--help` on a Windows code page.

A redirected Windows stream uses a legacy code page (cp1252 has no ı, ş or ğ): the Turkish help of
the voice, Telegram, sync, theme and pairing commands raised UnicodeEncodeError there instead of
printing. `--version` fell through to the command parser and failed; it now names the installed
release from `.beyin-version` alone, without opening the state folder.

From AvenoxBeyin 3.23.0 (#1372) and 3.24.0 (#1376), MIT License, Copyright (c) 2026 Avenox.
Adapted to Cortex's entry point, where the Turkish help lives in the sub-command modules.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import install, isolated_env, run_python

TURKISH_HELP = ('ses', 'telegram', 'esitle', 'tema', 'eslestir', 'gunluk', 'anlam', 'toplanti', 'yol-haritasi', 'projeler')


class EntryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-entry-version-')
        root = Path(self.tmp.name)
        self.vault, self.state = root / 'vault', root / 'state'
        self.vault.mkdir()
        self.env = isolated_env(root / 'home')
        installed = install(self.vault, self.state, self.env)
        self.assertEqual(installed.returncode, 0, installed.stderr)

    def tearDown(self):
        self.tmp.cleanup()


class HelpOnALegacyCodePageTest(EntryCase):
    def test_turkish_help_is_written_as_utf8_when_redirected(self):
        legacy = dict(self.env, PYTHONIOENCODING='cp1252')  # a piped Windows console
        # argparse also takes -h and any unambiguous prefix of --help.
        for command in TURKISH_HELP:
            for flag in ('--help', '-h', '--hel'):
                with self.subTest(command=command, flag=flag):
                    done = run_python(self.vault / 'beyin.py', [command, flag], self.vault, legacy)
                    self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
                    self.assertNotIn(b'UnicodeEncodeError', done.stderr)
                    text = done.stdout.decode('utf-8')  # UTF-8, not cp1252 bytes
                    self.assertIn('usage', text.lower())
                    self.assertTrue(any(ord(ch) > 127 for ch in text), text)

    @unittest.skipIf(os.name == 'nt', 'requires a POSIX pseudo-terminal')
    def test_help_keeps_the_encoding_of_an_interactive_terminal(self):
        # Only redirected help becomes UTF-8. A terminal on a legacy code page still gets its own
        # bytes, and a letter it cannot show is replaced instead of raising.
        import errno
        import pty

        reader, writer = pty.openpty()
        with subprocess.Popen([sys.executable, str(self.vault / 'beyin.py'), 'ses', '--help'],
                              cwd=self.vault, env=dict(self.env, PYTHONIOENCODING='cp1252'),
                              stdout=writer, stderr=subprocess.PIPE) as process:
            os.close(writer)
            chunks = []
            try:
                while chunk := os.read(reader, 65536):
                    chunks.append(chunk)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
            finally:
                os.close(reader)
            _, stderr = process.communicate(timeout=120)
        shown = b''.join(chunks)
        self.assertEqual(process.returncode, 0, stderr.decode('utf-8', 'replace'))
        self.assertIn(b'usage', shown.lower())
        self.assertNotIn('ı'.encode('utf-8'), shown)


class VersionFlagTest(EntryCase):
    def test_version_flag_prints_the_installed_version_without_opening_state(self):
        stamp = (self.vault / '.beyin-version').read_text(encoding='utf-8').strip()
        self.assertRegex(stamp, r'^\d+\.\d+\.\d+$')
        shutil.rmtree(self.state)  # nothing may be read from or created in the state folder
        plain = run_python(self.vault / 'beyin.py', ['--version'], self.vault, self.env)
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertEqual(plain.stdout.decode('utf-8').strip(), 'Beyin ' + stamp)
        machine = run_python(self.vault / 'beyin.py', ['--version', '--json'], self.vault, self.env)
        self.assertEqual(machine.returncode, 0, machine.stderr)
        self.assertEqual(json.loads(machine.stdout), {'version': stamp})
        human = run_python(self.vault / 'beyin.py', ['--human', '--version'], self.vault, self.env)
        self.assertEqual(human.stdout.decode('utf-8').strip(), 'Beyin ' + stamp)
        self.assertFalse(self.state.exists())
        (self.vault / '.beyin-version').unlink()
        missing = run_python(self.vault / 'beyin.py', ['--version'], self.vault, self.env)
        self.assertEqual(missing.returncode, 1)
        self.assertEqual(missing.stdout, b'')
        self.assertIn('bilinmiyor', missing.stderr.decode('utf-8'))
        self.assertFalse(self.state.exists())

    def test_version_flag_reports_a_damaged_stamp_as_unknown(self):
        legacy = dict(self.env, PYTHONIOENCODING='cp1252')  # a redirected Windows console
        stamps = {'bom': b'\xef\xbb\xbf1.0.68\n', 'second line': '1.0.68\nişaret\n'.encode('utf-8'),
                  'escape': b'1.0.68\x1b[31m\n', 'not a version': b'latest\n', 'prerelease': b'1.0.68-rc1\n',
                  'non-ascii digits': '١.٠.٦٨\n'.encode('utf-8'), 'not utf-8': b'\xff\xfe1\n'}
        for name, stamp in stamps.items():
            (self.vault / '.beyin-version').write_bytes(stamp)
            for args in (['--version'], ['--version', '--json']):
                with self.subTest(stamp=name, args=args):
                    done = run_python(self.vault / 'beyin.py', args, self.vault, legacy)
                    self.assertEqual(done.returncode, 1, done.stderr)
                    self.assertEqual(done.stdout, b'')
                    self.assertNotIn(b'Traceback', done.stderr)
                    self.assertIn(b'bilinmiyor', done.stderr)
                    if '--json' in args:
                        self.assertEqual(json.loads(done.stderr)['error'], 'VersionUnknown')


if __name__ == '__main__':
    unittest.main()
