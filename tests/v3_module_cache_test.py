"""The hook keeps its compiled modules in the state folder instead of compiling them on every message.

Each hook is a new process and no bytecode goes into the vault, so every message compiled the same
modules again: about a third of the hook's time in a small vault. Cached code runs, so a file counts
only while it matches the source and its own hash, in a folder of this user outside the vault.

After AvenoxBeyin 3.33.0 (#1534), MIT License, Copyright (c) 2026 Avenox.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'template/.claude/scripts'), str(ROOT / 'tests')]
from beyin_v3_sync import SyncEngine  # noqa: E402
from v3_package_helpers import inherited_env  # noqa: E402


class ModuleCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-module-cache-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.vault, self.state = self.root / 'kasa', self.root / 'durum'
        (self.vault / 'notes').mkdir(parents=True)
        (self.vault / 'notes/a.md').write_text('Zirkon planı salıda ACIKKANARYA.\n', encoding='utf-8')
        self.scripts = self.vault / '.claude/scripts'
        shutil.copytree(ROOT / 'template/.claude/scripts', self.scripts, ignore=shutil.ignore_patterns('__pycache__'))
        SyncEngine(self.vault, self.state).sync()
        self.cache = self.state / 'module-cache'

    def prompt(self, state=None, args=(), **env):
        full = inherited_env(BEYIN_V3_NO_SPAWN='1', **env)
        if 'PYTHONDONTWRITEBYTECODE' not in env:
            full.pop('PYTHONDONTWRITEBYTECODE', None)
        run = subprocess.run([sys.executable, *args, str(self.scripts / 'beyin_v3_hook.py'), '--vault', str(self.vault), '--state',
                              str(state or self.state), '--harness', 'claude'], capture_output=True, text=True, encoding='utf-8',
                             input=json.dumps({'hook_event_name': 'UserPromptSubmit', 'session_id': 's1', 'prompt': 'Zirkon planı ne zaman'}),
                             timeout=120, env=full)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def kept(self):
        return {path.name.split('.')[0]: path for path in self.cache.glob('*.bin')}

    def test_the_modules_are_kept_outside_the_vault_and_used_again(self):
        self.assertIn('ACIKKANARYA', self.prompt())
        kept = self.kept()
        self.assertLessEqual({'beyin_v3', 'beyin_v3_passage', 'beyin_v3_preferences'}, set(kept))
        self.assertEqual(list(self.vault.rglob('__pycache__')), [])
        stamps = {path: path.stat().st_mtime_ns for path in kept.values()}
        self.assertIn('ACIKKANARYA', self.prompt())
        self.assertEqual({path: path.stat().st_mtime_ns for path in self.kept().values()}, stamps, 'a hit writes nothing')

    def test_a_changed_module_is_compiled_again(self):
        self.prompt()
        module = self.scripts / 'beyin_v3_arama.py'
        # Bytes: written as text, Windows ends each line with one more character, and the size is not the same.
        info, text = module.stat(), module.read_bytes()
        changed = text.replace(b'if shown else heading, start, end))', b'if shown else heading, end,   end))')  # an empty excerpt
        self.assertNotEqual(changed, text)
        # The same size and times: a sync client can bring a file that way.
        module.write_bytes(changed)
        os.utime(module, ns=(info.st_atime_ns, info.st_mtime_ns))
        self.assertEqual(module.stat().st_size, info.st_size)
        self.assertNotIn('ACIKKANARYA', self.prompt())
        module.write_bytes(text)
        self.assertIn('ACIKKANARYA', self.prompt())

    def test_a_damaged_or_foreign_file_is_replaced_not_run(self):
        self.prompt()
        good = {name: path.read_bytes() for name, path in self.kept().items()}
        for number, damage in enumerate((lambda data: data[:len(data) // 2], lambda data: b'', lambda data: data[:-1] + b'\x00',
                                         lambda data: data[:32] + b'\x00' * (len(data) - 32))):
            with self.subTest(damage=number):
                for path in self.kept().values():
                    path.write_bytes(damage(path.read_bytes()))
                self.assertIn('ACIKKANARYA', self.prompt())
                self.assertEqual(self.kept()['beyin_v3'].read_bytes(), good['beyin_v3'])
        self.assertEqual([path.name for path in self.cache.iterdir() if not path.name.endswith('.bin')], [])

    def test_no_cache_when_bytecode_is_turned_off_or_the_folder_is_not_ours(self):
        self.assertIn('ACIKKANARYA', self.prompt(PYTHONDONTWRITEBYTECODE='1'))
        self.assertIn('ACIKKANARYA', self.prompt(args=('-B',)))
        self.assertFalse(self.cache.exists())
        # Claude's desktop app sets the variable for every hook: nobody asked for it there (AvenoxBeyin 3.43.3, #3661).
        self.assertIn('ACIKKANARYA', self.prompt(args=('-B',), CLAUDE_CODE_ENTRYPOINT='claude-desktop'))
        self.assertFalse(self.cache.exists())
        self.assertIn('ACIKKANARYA', self.prompt(PYTHONDONTWRITEBYTECODE='1', CLAUDE_CODE_ENTRYPOINT='claude-desktop'))
        self.assertTrue(self.kept())
        shutil.rmtree(self.cache)
        if os.name == 'posix':
            self.state.chmod(0o777)  # another account could put code there
            self.assertIn('ACIKKANARYA', self.prompt())
            self.assertFalse(self.cache.exists())
            self.state.chmod(0o700)
            elsewhere = self.root / 'baska'
            elsewhere.mkdir()
            self.cache.symlink_to(elsewhere, target_is_directory=True)
            self.assertIn('ACIKKANARYA', self.prompt())
            self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_state_folder_that_cannot_be_written_costs_only_the_cache(self):
        self.cache.write_text('klasör değil', encoding='utf-8')
        self.assertIn('ACIKKANARYA', self.prompt())
        self.assertEqual(self.cache.read_text(encoding='utf-8'), 'klasör değil')


if __name__ == '__main__':
    unittest.main()
