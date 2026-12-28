"""More spellings of "this note is private", read alike by every reader.

`özel: true`, a `özel` tag and `görünürlük: gizli` hide a note, `visibility: gizli` is read as
`visibility: private`, and a word that hides nothing (`visibilty: private`, `hassas: true`) is
named by sync and doctor so the person can correct it.

Adapted from AvenoxBeyin 3.37.0 to 3.42.2, MIT License, Copyright (c) 2026 Avenox. Unlike the
predecessor, `visibility: gizli` and `görünürlük: gizli` hide the note here instead of only warning,
and a `#özel` line below `tags:` is read as the tag it is instead of refusing the note.
"""
from contextlib import closing
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'template/.claude/scripts'), str(ROOT / 'scripts')]

import beyin_entry  # noqa: E402
import beyin_v3  # noqa: E402
import beyin_v3_bridge  # noqa: E402
import beyin_v3_gunluk  # noqa: E402
import beyin_v3_hook  # noqa: E402
import beyin_v3_jev  # noqa: E402
import beyin_v3_mcp  # noqa: E402
import beyin_v3_projections  # noqa: E402
import beyin_v3_sync  # noqa: E402
import beyin_v3_triage  # noqa: E402
import beyin_v3_yakala  # noqa: E402
from v3_package_helpers import inherited_env  # noqa: E402

HIDING = (
    'özel: true', 'Özel: evet', 'ÖZEL: 1', 'ozel: true', 'özel: çok gizli',
    'tags: [özel]', 'tags: [iş, Özel]', 'tags: "#özel"', 'tag: özel/aile', 'tags:\n  - ozel', 'tags: özel',
    'görünürlük: gizli', 'Görünürlük: Özel', 'gorunurluk: private', 'GÖRÜNÜRLÜK: GİZLİ',
    'visibility: gizli', 'visibility: özel', 'Visibility: "Gizli"', 'visibility: ozel',
    'visibility: internal\ngörünürlük: gizli', 'visibility: public\nözel: true',
    # Tags under their Turkish name, side by side in quotes, as words of one text, and on lines of their own.
    'etiketler: [özel]', 'Etiketler: [iş, Gizli]', 'etiket: gizli', 'etiketler:\n  - özel/aile', 'etiketler: #iş #özel',
    '{"etiketler": ["özel"]}', "tags: 'private', 'finans'", 'tags: "finans", "gizli"', 'tags: "iş #gizli"',
    'tags:\n#iş #özel', 'tags:\n  #iş #özel', 'tags:\n#iş\n#özel', 'tags:\n  - iş\n#özel', 'tags:\n\n  #gizli',
    'title: Zirkon\netiketler:\n#özel\nproje: x',
    '{"özel": true}', '{"visibility": "gizli"}', '{"tags": ["#özel"]}', '{"görünürlük": "gizli"}',
)
OPEN = (
    'özel: false', 'özel: hayır', 'özel:', 'özel gün: 2027-05-01', 'tags: [özellik, özel-gün]',
    'görünürlük: herkes', 'görünürlük: internal', 'title: Özel teklif', 'tür: özel',
    'etiketler: [iş, özellik]', 'tags:\n# özel olanlar aşağıda\n  - iş', 'tags:\n#iş #ev', 'etiketler:', "tags: 'iş', 'ev'",
    'visibility: internal\nrepo: {"visibility": "private"}', '{"visibility": "internal", "sources": [{"visibility": "private"}]}',
    'repo: {"name": "x", "private": true}', 'repo: {"name": "x", "visibility": "public"}',
)
# The property named and what it says; none of these hides the note.
HINTS = (
    ('visibilty: private', 'visibilty'), ('visiblity: gizli', 'visiblity'), ('vizibility: private', 'vizibility'),
    ('Visibilty: secret', 'Visibilty'), ('hassas: true', 'hassas'), ('mahrem: evet', 'mahrem'),
    ('kişisel: true', 'kişisel'), ('Kişisel: evet', 'Kişisel'), ('secret: true', 'secret'),
    ('sensitive: true', 'sensitive'), ('isPrivate: true', 'isPrivate'), ('gizlilik: gizli', 'gizlilik'),
    ('erişim: özel', 'erişim'), ('tags: "iş gizli"', 'tags'), ('etiketler: "iş gizli"', 'etiketler'),
)
QUIET = (
    'hassas: false', 'secret: hayır', 'kişisel:', 'visibilty: public', 'visibility: internal\nhassas: true',
    'gizlilik: herkese açık', 'title: visibilty private', 'etiketler: [iş]', 'visibility: private\nsecret: true',
    'versatility: private', 'tags: "gizlilik politikası"',
)


class Vault(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-privacy-spellings-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        self.vault.mkdir()
        self.engine = beyin_v3_sync.SyncEngine(self.vault, self.state)

    def write(self, relative, header, body='Zirkon notu.\n'):
        path = self.vault / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'---\n{header}\n---\n{body}', encoding='utf-8', newline='\n')
        return path

    def sources(self, audience='internal'):
        return {r['source'] for r in self.engine.store.retrieve('Zirkon', audience=audience, limit=100, budget_chars=200_000)['records']}


class HidingSpellingsTest(Vault):
    def test_every_spelling_hides_the_note_and_an_explicit_no_does_not(self):
        hidden = {f'notes/h{number}.md': header for number, header in enumerate(HIDING)}
        shown = {f'notes/o{number}.md': header for number, header in enumerate(OPEN)}
        for relative, header in {**hidden, **shown}.items():
            self.write(relative, header)
        report = self.engine.sync()
        self.assertEqual((report['status'], report['warnings']), ('succeeded', []), report)
        self.assertEqual({hidden[one] for one in self.sources('internal') & hidden.keys()}, set())
        self.assertEqual({shown[one] for one in shown.keys() - self.sources('internal')}, set())
        self.assertEqual(self.sources('public'), set())
        self.assertEqual(self.sources('private'), hidden.keys() | shown.keys())
        with closing(sqlite3.connect(self.state / 'memory.sqlite3')) as db:
            self.assertEqual(beyin_v3_projections._hidden_ref_sources(db, [*hidden, *shown]), set(hidden))
        for relative, header in {**hidden, **shown}.items():
            with self.subTest(reader='triage', header=header):
                self.assertEqual(beyin_v3_triage._scan_allowed(self.vault / relative, self.vault, frozenset()),
                                 relative in shown)
        opening = self.engine.store.snapshot_context(audience='internal', limit=100, budget_chars=200_000)['records']
        self.assertEqual({r['source'] for r in opening} & hidden.keys(), set())

    def test_rows_indexed_before_the_rule_are_withheld_until_the_next_sync(self):
        for extra in ({'özel': True}, {'Özel': 'evet'}, {'tags': ['özel']}, {'tags': '#özel/aile'}, {'görünürlük': 'gizli'}):
            row = dict({'id': 'x', 'source': 'notes/x.md', 'text': 'Zirkon', 'visibility': 'internal'}, **extra)
            with self.subTest(extra=extra):
                self.assertEqual(beyin_v3.effective_visibility(row), 'private')
                self.assertFalse(beyin_v3_bridge._visible(row))
                self.assertFalse(beyin_v3_jev.remote_allowed(row))
                self.assertFalse(beyin_v3_mcp.deliverable(row))

    def test_an_unreadable_header_that_says_it_stays_out_of_the_index(self):
        cases = ('özel: true\nnotes: *çok', 'görünürlük: gizli\nnotes: *çok', 'tags: [iş, #özel]\nnotes: *çok', 'tags:\n  - #ozel/aile\nnotes: *çok')
        for number, header in enumerate(cases):
            self.write(f'notes/u{number}.md', header)
        self.write('notes/acik.md', 'görünürlük: herkes\nnotes: *çok')
        report = self.engine.sync()
        self.assertEqual({w['source'] for w in report['warnings']}, {f'notes/u{number}.md' for number in range(len(cases))})
        self.assertEqual(self.sources('private'), {'notes/acik.md'})

    def test_a_wish_inside_another_property_keeps_the_note_out_and_says_where_to_write_it(self):
        # Of the whole note only its top level speaks; YAML's indented form was refused already (#179).
        cases = ('meta: {"visibility": "private"}', 'meta: {"a": {"visibility": "gizli"}}', '{"meta": {"visibility": "private"}}',
                 'meta: {"trust": "untrusted"}', '{"meta": [{"trusted": false}]}', 'meta:\n  visibility: private')
        for number, header in enumerate(cases):
            self.write(f'notes/n{number}.md', header)
        report = self.engine.sync()
        self.assertEqual(self.sources('private'), set())
        self.assertEqual({w['source'] for w in report['warnings']}, {f'notes/n{number}.md' for number in range(len(cases))})
        for warning in report['warnings']:
            self.assertRegex(warning['reason'], r'nested (visibility|trust|trusted) is not applied; move it to top-level')
        for number, header in enumerate(cases):
            with self.subTest(reader='triage', header=header):
                self.assertEqual(beyin_v3_triage._scan_allowed(self.vault / f'notes/n{number}.md', self.vault, frozenset()),
                                 'visibility' not in header and not header.startswith('{'))

    def test_a_captured_card_marked_by_hand_is_left_aside_by_the_daily_sorting(self):
        inbox = beyin_v3_yakala.inbox(self.vault)
        for name, header in (('acik', 'visibility: internal'), ('bayrak', 'özel: true'), ('etiket', 'tags: [iş, özel]'),
                             ('liste', 'tags:\n  - özel'), ('deger', 'visibility: gizli'), ('turkce', 'görünürlük: gizli'),
                             ('eski', 'tags:\n  - gizli')):
            self.write((inbox / f'{name}.md').relative_to(self.vault).as_posix(),
                       f'tur: yakala\ndurum: bekliyor\nkaynak: metin\n{header}')
        ready, aside = beyin_v3_gunluk._sorted_out(self.vault, {'denemeler': {}}, private=False, now=0)
        self.assertEqual([card['id'] for card in ready], ['acik'])
        self.assertEqual(aside['ozel'], 6)

    def test_note_and_task_writes_store_the_canonical_word(self):
        for number, metadata in enumerate(({'visibility': 'gizli'}, {'özel': True}, {'görünürlük': 'özel'}, {'tags': ['özel']})):
            source = f'notes/yeni{number}.md'
            self.engine.note_create(source, 'Zirkon.', metadata)
            written = beyin_v3_sync.parse((self.vault / source).read_text(encoding='utf-8'))[0]
            self.assertEqual(written['visibility'], 'private', metadata)
        self.engine.task_create('tasks/z.md', 'Zirkon.', {'id': 'z', 'status': 'active', 'owner': 'ben', 'visibility': 'gizli'})
        self.assertIn('"visibility": "private"', (self.vault / 'tasks/z.md').read_text(encoding='utf-8'))
        self.assertEqual(self.sources('internal'), set())

    def test_the_prompt_hook_brings_no_such_note(self):
        self.write('notes/acik.md', 'title: Zirkon planı', 'Zirkon planı salıda ACIKKANARYA.\n')
        self.write('notes/ozel.md', 'title: Zirkon planı\nözel: true', 'Zirkon planı cumada OZELKANARYA.\n')
        self.write('notes/deger.md', 'title: Zirkon planı\nvisibility: gizli', 'Zirkon planı pazarda DEGERKANARYA.\n')
        self.engine.sync()
        run = subprocess.run([sys.executable, str(ROOT / 'template/.claude/scripts/beyin_v3_hook.py'), '--vault', str(self.vault),
                              '--state', str(self.state), '--harness', 'claude'], capture_output=True, text=True, encoding='utf-8',
                             input=json.dumps({'hook_event_name': 'UserPromptSubmit', 'session_id': 's1', 'prompt': 'Zirkon planı ne zaman'}),
                             timeout=120, env=inherited_env(BEYIN_V3_NO_SPAWN='1'))
        self.assertIn('ACIKKANARYA', run.stdout, run.stderr)
        self.assertNotIn('OZELKANARYA', run.stdout)
        self.assertNotIn('DEGERKANARYA', run.stdout)


class TriageReadsTheWholeHeaderTest(Vault):
    """A header longer than the 4096 characters triage read said nothing, so a private note was listed."""

    def allowed(self, header):
        return beyin_v3_triage._scan_allowed(self.write('notes/uzun.md', header), self.vault, frozenset())

    def test_a_long_header_still_hides_its_note(self):
        filler = 'özet: ' + 'a' * 5000
        self.assertFalse(self.allowed(filler + '\nvisibility: private'))
        self.assertFalse(self.allowed(filler + '\ntrust: untrusted'))
        self.assertTrue(self.allowed(filler + '\nvisibility: internal'))

    def test_json_keys_that_disagree_and_json_that_cannot_be_read(self):
        self.assertFalse(self.allowed('{"visibility": "private", "visibility": "internal"}'))
        self.assertFalse(self.allowed('{"visibility": "private", }'))


class UnreadWishTest(Vault):
    def test_a_word_that_hides_nothing_is_named(self):
        for header, field in HINTS:
            with self.subTest(header=header):
                self.write('notes/n.md', header)
                report = self.engine.sync()
                self.assertEqual(self.sources('internal'), {'notes/n.md'})
                # Reported beside the warnings: the scan is not degraded and no prompt hears about it.
                self.assertEqual((report['status'], report['warnings']), ('succeeded', []))
                self.assertEqual(report.get('privacy_hints'), [{'source': 'notes/n.md', 'field': field}])
                self.assertEqual(report['privacy_hint_count'], 1)
                self.assertEqual(self.engine.sync().get('privacy_hint_count'), 1, 'a warm sync reads nothing and still says so')

    def test_nothing_is_said_where_there_is_nothing_to_say(self):
        for header in QUIET + OPEN:
            with self.subTest(header=header):
                self.write('notes/n.md', header)
                self.assertNotIn('privacy_hints', self.engine.sync())

    def test_a_header_that_could_not_be_read_whole_is_named_too(self):
        self.write('notes/n.md', 'hassas: true\nnotes: |\n  çok\n  satır')
        report = self.engine.sync()
        self.assertEqual(report.get('metadata_ignored'), ['notes/n.md'])
        self.assertEqual(report.get('privacy_hints'), [{'source': 'notes/n.md', 'field': 'hassas'}])

    def test_sync_and_doctor_say_it_in_words(self):
        self.write('notes/n.md', 'visibilty: private')
        cli = [sys.executable, str(ROOT / 'scripts/beyin_v3.py'), '--vault', str(self.vault), '--state', str(self.state)]
        for command in ('sync', 'doctor'):
            run = subprocess.run(cli + [command], capture_output=True, text=True, encoding='utf-8', timeout=120, env=inherited_env())
            result = json.loads(run.stdout)
            human = beyin_entry.human_result(result, command)
            with self.subTest(command=command):
                self.assertIn('notes/n.md', human)
                self.assertIn('visibilty', human)
                self.assertIn('visibility: private', human)
        self.engine.sync()
        self.assertNotIn('notes/n.md', json.dumps(beyin_v3_hook.attention({'warnings': [], 'conflicts': [], 'privacy_hints': [
            {'source': 'notes/n.md', 'field': 'visibilty'}]})))


if __name__ == '__main__':
    unittest.main()
