"""Local wrong/stale marks follow the exact note version (beyin.py feedback).

Adapted from AvenoxBeyin 3.26.0 (version feedback), MIT License, Copyright (c) 2026 Avenox.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from v3_package_helpers import inherited_env
import beyin_v3_feedback as feedback


class FeedbackCliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name) / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.state = Path(self.temp.name) / 'state'
        self.note = self.vault / 'notes/fiyat.md'
        self.write('Kumsal paketi aylik 4000 TL.')
        (self.vault / 'notes/ozel.md').write_text(
            '---\n{"id":"ozel","visibility":"private"}\n---\nKumsal ozel not.\n', encoding='utf-8')
        self.assertEqual(self.run_cli('sync').returncode, 0)

    def write(self, body):
        self.note.write_text('---\n{"id":"fiyat","visibility":"internal"}\n---\n' + body + '\n', encoding='utf-8')

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / 'scripts/beyin_v3.py'), '--vault', str(self.vault),
                               '--state', str(self.state), *args],
                              capture_output=True, text=True, encoding='utf-8', env=inherited_env())

    def context(self):
        result = self.run_cli('context', 'kumsal paketi')
        self.assertEqual(result.returncode, 0, result.stderr)
        return {r['id']: r.get('local_feedback') for r in json.loads(result.stdout)['records']}

    def test_mark_shows_in_context_until_ok(self):
        self.assertEqual(self.context(), {'fiyat': None})
        result = self.run_cli('feedback', 'notes/fiyat.md', 'stale')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['target'], 'fiyat')
        self.assertEqual(self.context(), {'fiyat': 'stale'})
        listed = json.loads(self.run_cli('feedback', '--list').stdout)['flagged']
        self.assertEqual([(r['id'], r['verdict'], r['current']) for r in listed], [('fiyat', 'stale', True)])
        self.assertEqual(self.run_cli('feedback', 'fiyat', 'ok').returncode, 0)
        self.assertEqual(self.context(), {'fiyat': None})

    def test_edit_clears_the_mark(self):
        self.assertEqual(self.run_cli('feedback', 'fiyat', 'wrong').returncode, 0)
        self.assertEqual(self.context(), {'fiyat': 'wrong'})
        self.write('Kumsal paketi aylik 4500 TL.')
        self.assertEqual(self.context(), {'fiyat': None})
        listed = json.loads(self.run_cli('feedback', '--list').stdout)['flagged']
        self.assertEqual([r['current'] for r in listed], [False])

    def test_private_or_unknown_targets_are_refused(self):
        for target in ('ozel', 'notes/yok.md', ''):
            with self.subTest(target=target):
                result = self.run_cli('feedback', target, 'wrong')
                self.assertEqual(result.returncode, 1)
        self.assertEqual(self.run_cli('feedback', 'fiyat').returncode, 1)  # no verdict
        self.assertEqual(self.run_cli('feedback', 'fiyat', 'yanlis').returncode, 2)  # argparse choice


class FeedbackAnnotateTest(unittest.TestCase):
    def test_a_note_cannot_supply_the_field_and_marks_need_the_exact_version(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp)
            record = {'id': 'a', 'source': 'a.md', 'source_sha256': '0' * 64, 'text': 'x'}
            feedback.record_feedback(state, [record], 'a', 'wrong')
            other = dict(record, id='b', source='b.md', local_feedback='wrong')
            changed = dict(record, source_sha256='1' * 64)
            context = feedback.annotate(state, {'records': [record, other, changed]})
            self.assertEqual([r.get('local_feedback') for r in context['records']], ['wrong', None, None])


if __name__ == '__main__':
    unittest.main()
