"""`remote_allowed` and `sensitivity` keep a note on this computer in every spelling.

`Remote_Allowed`, `remote-allowed`, `remoteAllowed` and `Sensitivity` were properties of their own,
so a note marked so could reach the remote advisor. Two spellings that disagree restrict.

Adapted from AvenoxBeyin 3.33.0 and 3.34.0 (#1784), MIT License, Copyright (c) 2026 Avenox.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3  # noqa: E402
import beyin_v3_jev  # noqa: E402
import beyin_v3_sync  # noqa: E402

LOCAL = (
    'remote_allowed: false', 'Remote_Allowed: false', 'REMOTE_ALLOWED: false', 'remote-allowed: false',
    'Remote-Allowed: false', 'remoteAllowed: false', 'Remote allowed: false', 'remote_allowed: no', 'remote-allowed: hayır',
    'remoteAllowed:', 'sensitivity: sensitive', 'Sensitivity: sensitive', 'SENSITIVITY: high', 'Sensitivity: kişisel',
    'SENSİTİVİTY: sensitive', 'remote_allowed: true\nRemote-Allowed: false', 'Remote-Allowed: false\nremote_allowed: true',
    'sensitivity: internal\nSensitivity: sensitive', '{"Remote-Allowed": false}', '{"remoteAllowed": false, "remote_allowed": true}',
    '{"remote_allowed": false, "remote_allowed": true}',
)
FREE = (
    'title: Zirkon', 'remote_allowed: true', 'Remote-Allowed: true', 'remoteAllowed: true\nremote_allowed: true',
    'sensitivity: internal', 'Sensitivity: normal', 'sensitivity: public', 'remote_control: false', 'sensi-tivity: high',
)


class RemoteFlagsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-remote-flags-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.engine = beyin_v3_sync.SyncEngine(self.vault, root / 'state')

    def record(self, header, name='a', status='succeeded'):
        """The indexed record of a note with this header, or None; `status` is what the sync should say."""
        (self.vault / f'notes/{name}.md').write_text(f'---\n{header}\n---\nZirkon notu.\n', encoding='utf-8')
        report = self.engine.sync()
        self.assertEqual(report['status'], status, report)
        found = self.engine.store.retrieve('Zirkon', audience='internal', limit=5)['records']
        return next((r for r in found if r['source'] == f'notes/{name}.md'), None)

    def test_every_spelling_keeps_the_note_here_and_in_memory(self):
        for header in LOCAL:
            with self.subTest(header=header):
                record = self.record(header)
                self.assertIsNotNone(record, 'a local-only note is still found on this computer')
                self.assertFalse(beyin_v3_jev.remote_allowed(record))
        for header in FREE:
            with self.subTest(header=header):
                self.assertTrue(beyin_v3_jev.remote_allowed(self.record(header)))

    def test_one_lowercase_key_is_kept_in_place(self):
        parsed = beyin_v3_sync.parse('---\ntitle: X\nRemote-Allowed: false\nSensitivity: high\nstatus: active\n---\nb\n')[0]
        self.assertEqual(list(parsed.items()), [('title', 'X'), ('remote_allowed', False), ('sensitivity', 'high'), ('status', 'active')])
        plain = {'title': 'X', 'remote_allowed': 1, 'sensitivity': 'Public'}
        self.assertIs(beyin_v3.normalize_privacy_metadata(plain)[0], plain, 'the lowercase keys read as they always did')

    def test_rows_indexed_before_the_rule_stay_here(self):
        for extra in ({'Remote-Allowed': False}, {'remoteAllowed': False}, {'Remote_Allowed': 'no'}, {'Sensitivity': 'kişisel'},
                      {'remote_allowed': True, 'Remote_Allowed': False}):
            with self.subTest(extra=extra):
                self.assertFalse(beyin_v3_jev.remote_allowed(dict({'visibility': 'internal', 'text': 'x'}, **extra)))
        self.assertTrue(beyin_v3_jev.remote_allowed({'visibility': 'internal', 'Remote-Allowed': True}))

    def test_the_mark_under_another_key_counts(self):
        # The exact `remote_allowed` below another key has kept its note out of the index since #179.
        self.assertIsNone(self.record('meta:\n  remote_allowed: false', status='degraded'))
        for header in ('title: Kalan\nmeta:\n  Remote_Allowed: false', 'title: Kalan\nmeta:\n  tür: ev\n  remote-allowed: hayır',
                       '{"title": "Kalan", "meta": {"remoteAllowed": false}}', '{"title": "Kalan", "liste": [{"Remote-Allowed": false}]}',
                       '{"title": "Kalan", "remote_allowed": true, "meta": {"remote_allowed": false}}'):
            with self.subTest(header=header):
                record = self.record(header)
                self.assertEqual(record['title'], 'Kalan')
                self.assertFalse(beyin_v3_jev.remote_allowed(record))
        for header in ('meta:\n  Remote-Allowed: true', '{"meta": {"remoteAllowed": true}}', '{"meta": {"remote": false}}'):
            with self.subTest(header=header):
                self.assertTrue(beyin_v3_jev.remote_allowed(self.record(header)))

    def test_a_header_that_could_not_be_read_keeps_its_note_here(self):
        for header in ('Sensitivity: high', 'remote-allowed: false', 'remoteAllowed: false', '"Remote allowed": false'):
            with self.subTest(header=header):
                record = self.record(header + '\nnotes: |\n  çok\n  satır')
                self.assertIs(record.get('metadata_ignored'), True)
                self.assertFalse(beyin_v3_jev.remote_allowed(record))
        self.assertTrue(beyin_v3_jev.remote_allowed(self.record('title: Zirkon\nnotes: |\n  çok')))

    def test_the_advisor_is_not_sent_such_a_note(self):
        records = [self.record(header, name=f'n{number}') for number, header in enumerate(
            ('title: Zirkon a\nRemote-Allowed: false', 'title: Zirkon b\nSensitivity: sensitive', 'title: Zirkon c'))]
        self.assertEqual([beyin_v3_jev.remote_allowed(r) for r in records], [False, False, True], json.dumps(records, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
