"""Correction cues: a session where the user corrected the agent and no rule file changed is named
at the next opening. Only a time and a stat digest are kept, never the prompt.

Adapted from AvenoxBeyin 3.26.0 (corrections), MIT License, Copyright (c) 2026 Avenox.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_duzeltme as duzeltme


class CorrectionCueTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name) / 'vault'
        self.companion = self.vault / '🔮 850-Companion'
        self.companion.mkdir(parents=True)
        (self.companion / 'Core.md').write_text('# Core\n', encoding='utf-8')
        (self.companion / 'Kurallar.md').write_text('# Kurallar\n', encoding='utf-8')
        self.state = Path(self.temp.name) / 'state'
        self.state.mkdir()

    def prompt(self, text, session='s1'):
        duzeltme.record_prompt(self.vault, self.state, 'claude', {'session_id': session, 'prompt': text})

    def test_cues(self):
        for text in ('Hayır, öyle değil', 'Yanlış anladın', 'bundan sonra Türkçe yaz', 'I prefer tabs',
                     'tercih ediyorum kısa cevap'):
            with self.subTest(text=text):
                self.assertTrue(duzeltme.has_cue(text))
        for text in ('Raporu hazırla', 'hayirli olsun', 'x' * 600 + ' yanlış anladın'):
            with self.subTest(text=text[:20]):
                self.assertFalse(duzeltme.has_cue(text))

    def test_unsaved_until_a_rule_file_changes(self):
        self.prompt('Yanlış anladın, bundan sonra kısa yaz')
        cue = next((self.state / duzeltme.FOLDER).iterdir())
        self.assertNotIn('kısa', cue.read_text(encoding='utf-8'))  # never the prompt
        notice = duzeltme.session_notice(self.vault, self.state)
        self.assertIn('1 oturum', notice)
        # The opening session itself is not counted.
        self.assertEqual(duzeltme.session_notice(self.vault, self.state, ('claude', duzeltme.session_hash('s1'))), '')
        later = time.time() + 5
        os.utime(self.companion / 'Kurallar.md', (later, later))
        self.assertEqual(duzeltme.session_notice(self.vault, self.state), '')

    def test_plain_prompts_synthetic_turns_and_opt_out_write_nothing(self):
        self.prompt('Raporu hazırla')
        self.prompt('<task-notification> yanlış anladın')
        duzeltme.record_prompt(self.vault, self.state, 'claude', {'session_id': 's2', 'prompt': 'Hayır öyle değil',
                                                                  'origin': {'kind': 'peer'}})
        self.assertEqual(duzeltme.session_notice(self.vault, self.state), '')
        self.prompt('Hayır, öyle değil', session='s3')
        self.prompt('[kaydetme] devam', session='s3')
        self.assertEqual(duzeltme.session_notice(self.vault, self.state), '')

    def test_old_cues_expire(self):
        self.prompt('Hayır, öyle değil')
        cue = next((self.state / duzeltme.FOLDER).glob('*.json'))
        old = time.time() - (duzeltme.CUE_WINDOW_DAYS + 1) * 86400
        data = json.loads(cue.read_text(encoding='utf-8'))
        data['last'] = old
        cue.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(duzeltme.session_notice(self.vault, self.state), '')


if __name__ == '__main__':
    unittest.main()
