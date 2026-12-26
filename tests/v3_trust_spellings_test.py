"""A note marked untrusted in another spelling is untrusted, and a new note does not take a used id.

Only lowercase `trust: untrusted` and `trusted: false` counted: `Trust: Untrusted` and `trusted: no` left
outside text in the context as if the person had written it. (`untrusted: true` is another mark: such a
capture is found, and shown as outside content.) note-create with an id
another note holds wrote the file and then put both notes out of the index.

After AvenoxBeyin 3.25.1 and 3.37.0, MIT License, Copyright (c) 2026 Avenox.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_sync as subject  # noqa: E402


class TrustTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-trust-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        self.engine = subject.SyncEngine(self.vault, root / 'state')

    def given(self, header):
        (self.vault / 'notes/a.md').write_text(f'---\n{header}\n---\nZirkon planı KANARYA.\n', encoding='utf-8')
        self.assertEqual(self.engine.sync()['warnings'], [])
        found = [record['source'] for record in self.engine.store.retrieve('zirkon planı')['records']]
        self.assertEqual('KANARYA' in str(self.engine.store.context_for('claude', 'zirkon planı', strict=True)), bool(found))
        return found

    def test_every_spelling_that_says_no_keeps_the_note_out_of_the_context(self):
        for header in ('trust: untrusted', 'Trust: untrusted', 'trust: Untrusted', 'TRUST: UNTRUSTED', 'trust: [untrusted]', 'trust: no', 'trust: hayır',
                       'trust: false', 'trusted: false', 'Trusted: false', 'trusted: no', 'trusted: hayır', 'trusted: 0',
                       'Status: untrusted', 'status: Untrusted', 'kind: Untrusted', '{"Trust": "untrusted"}', '{"trust": "untrusted", "trust": "trusted"}'):
            with self.subTest(header=header):
                self.assertEqual(self.given(header), [])
        self.assertEqual(self.given('trust: trusted\nuntrusted: false\ntrusted: evet\nstatus: aktif'), ['notes/a.md'])
        self.assertEqual(self.given('trust:\ntrusted:'), ['notes/a.md'])
        self.assertEqual(self.given('untrusted: true'), ['notes/a.md'])

    def test_the_note_keeps_its_own_words(self):
        self.assertEqual(subject.parse('---\nTrust: Untrusted\ntitle: a\n---\nx')[0], {'trust': 'untrusted', 'title': 'a'})
        self.assertEqual(subject.parse('---\ntrust: untrusted\nuntrusted: true\n---\nx')[0], {'trust': 'untrusted', 'untrusted': True})
        self.assertEqual(subject.parse('---\ntrusted: false\n---\nx')[0], {'trusted': False})

    def test_a_used_id_is_refused_before_anything_is_written(self):
        self.engine.note_create('notes/bir.md', 'Zirkon planı bir.', {'id': 'plan'})
        for write in (lambda: self.engine.note_create('notes/iki.md', 'Zirkon planı iki.', {'id': 'plan'}),
                      lambda: self.engine.note_edit({'source': 'notes/iki.md', 'expected_sha256': None, 'content': '---\nid: plan\n---\nZirkon planı iki.\n'})):
            with self.assertRaisesRegex(ValueError, 'id'):
                write()
            self.assertFalse((self.vault / 'notes/iki.md').exists())
            self.assertEqual(self.engine.sync()['conflicts'], [])
        self.assertEqual([record['source'] for record in self.engine.store.retrieve('zirkon planı')['records']], ['notes/bir.md'])
        (self.vault / 'notes/bir.md').unlink()  # its id is free once the file is gone, also before the next sync
        self.engine.note_create('notes/iki.md', 'Zirkon planı iki.', {'id': 'plan'})


if __name__ == '__main__':
    unittest.main()
