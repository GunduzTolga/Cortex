"""A bridge project root as wide as home, a disk or the vault is refused when the config is made.

From AvenoxBeyin 3.19.0, MIT License, Copyright (c) 2026 Avenox.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from v3_package_helpers import inherited_env

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
import beyin_v3_bridge as bridge  # noqa: E402


class BridgeRootRefusalTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self.home_parent = self.tmp / 'u'
        self.home = self.home_parent / 'home'
        self.home.mkdir(parents=True)
        self.vault_parent = self.tmp / 'v'
        self.vault = self.vault_parent / 'Brain Space'
        self.vault.mkdir(parents=True)
        self.project = self.tmp / 'p' / 'Örnek Proje'
        self.project.mkdir(parents=True)
        self.state = self.tmp / 's' / 'state'
        self.env = inherited_env(HOME=str(self.home), USERPROFILE=str(self.home),
                                 BEYIN_V3_NO_SPAWN='1', PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')

    def bridge(self, root, *extra, payload=None):
        command = [sys.executable, str(SCRIPTS / 'beyin_v3_bridge.py'), '--vault', str(self.vault),
                   '--state', str(self.state), '--harness', 'claude', '--project-root', str(root), *extra]
        return subprocess.run(command, input=json.dumps(payload or {}), text=True, encoding='utf-8',
                              capture_output=True, env=self.env, cwd=self.project, timeout=120)

    def test_helper_reasons(self):
        self.assertIsNone(bridge.refused_root(self.project, self.vault, home=self.home))
        self.assertEqual(bridge.refused_root(self.home, self.vault, home=self.home),
                         'home directory or one of its parents')
        self.assertEqual(bridge.refused_root(self.home_parent, self.vault, home=self.home),
                         'home directory or one of its parents')
        self.assertEqual(bridge.refused_root(self.vault, self.vault, home=self.home), 'contains the vault')
        self.assertEqual(bridge.refused_root(self.vault_parent, self.vault, home=self.home), 'contains the vault')
        self.assertEqual(bridge.refused_root(Path(self.tmp.anchor), self.vault, home=self.home),
                         'filesystem root or mount point')

    def test_spelling_variant_of_vault_parent_is_refused(self):
        # Compared by directory identity: DOCS and docs are one folder on a case-insensitive volume.
        vault_parent = self.vault_parent.with_name('V')
        if not os.path.exists(vault_parent):
            self.skipTest('case-sensitive filesystem')
        self.assertEqual(bridge.refused_root(vault_parent, self.vault, home=self.home), 'contains the vault')
        home_parent = self.home_parent.with_name('U')
        self.assertEqual(bridge.refused_root(home_parent, self.vault, home=self.home),
                         'home directory or one of its parents')

    def test_mount_point_is_refused(self):
        with patch.object(bridge.os.path, 'ismount', return_value=True):
            self.assertEqual(bridge.refused_root(self.project, self.vault, home=self.home),
                             'filesystem root or mount point')

    def test_print_config_refuses_a_broad_root_and_says_why(self):
        for root in (self.home, self.home_parent, self.vault, self.vault_parent):
            with self.subTest(root=root):
                result = self.bridge(root, '--print-config')
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout, '')
                self.assertIn('Project root is too broad', result.stderr)
        # One broad root among good ones refuses the whole config.
        result = self.bridge(self.project, '--project-root', str(self.home), '--print-config')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('too broad (home directory or one of its parents)', result.stderr)

    def test_print_config_accepts_a_project_folder(self):
        result = self.bridge(self.project, '--print-config')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('SessionStart', json.loads(result.stdout)['hooks'])

    def test_a_hook_already_configured_with_a_broad_root_keeps_answering(self):
        # Refused only where the config is made: a client that already runs such a hook is not
        # broken by an update, and the hook stays quiet rather than failing the host.
        payload = dict(hook_event_name='SessionStart', session_id='one-session', event_id='start',
                       cwd=str(self.project), prompt='TRANSCRIPT_CANARY')
        result = self.bridge(self.tmp, payload=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('too broad', result.stdout + result.stderr)
        json.loads(result.stdout)


if __name__ == '__main__':
    unittest.main()
