"""Privacy frontmatter: any key case, `private`/`gizli` flags and private tags keep a note private.

The rule is fail closed and the same one the phone app applies (mobile/src/lib/frontmatter.ts
`isPrivate`): `visibility` in any key or value case, where only public and internal open a note;
a `private`/`gizli` flag whose value is not an explicit no; a `private`/`gizli` tag, `#` or not,
or one below them (`private/finans`). Two visibility keys that disagree make the note private. An
unknown value (a word other than the three, empty, not text) keeps the note out of the index with
the "invalid visibility" warning, as Cortex did before; every gate reads it as private.

Adapted from AvenoxBeyin 3.19.0 (#963), MIT License, Copyright (c) 2026 Avenox. Unlike the
predecessor, sync names no note for these spellings: its warnings reach the agent's opening.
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
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3  # noqa: E402
import beyin_v3_bridge  # noqa: E402
import beyin_v3_jev  # noqa: E402
import beyin_v3_mcp  # noqa: E402
import beyin_v3_projections  # noqa: E402
import beyin_v3_sync  # noqa: E402
import beyin_v3_triage  # noqa: E402
from v3_package_helpers import inherited_env  # noqa: E402


class PrivacyFrontmatterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-privacy-frontmatter-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        self.state = root / 'state'
        self.vault.mkdir()
        self.engine = beyin_v3_sync.SyncEngine(self.vault, self.state)

    def write_note(self, relative, content):
        path = self.vault / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8', newline='\n')
        return path

    def records(self, audience='internal', query='Zirkon'):
        return self.engine.store.retrieve(query, audience=audience, limit=50)['records']

    def sources(self, audience='internal'):
        return {r['source'] for r in self.records(audience)}

    def snapshot_sources(self, audience='internal'):
        return {r['source'] for r in self.engine.store.snapshot_context(audience=audience, limit=50)['records']}

    def sync(self):
        report = self.engine.sync()
        self.assertEqual(report['status'], 'succeeded', report)
        return report

    def test_visibility_key_and_value_casing_never_leak_or_drop(self):
        cases = [
            ('notes/cap-key.md', '---\nVisibility: private\n---\nZirkon CAP_KEY_CANARY.\n', 'private'),
            ('notes/upper-key.md', '---\nVISIBILITY: private\n---\nZirkon UPPER_KEY_CANARY.\n', 'private'),
            ('notes/cap-val.md', '---\nvisibility: Private\n---\nZirkon CAP_VAL_CANARY.\n', 'private'),
            ('notes/upper-val.md', '---\nvisibility: PRIVATE\n---\nZirkon UPPER_VAL_CANARY.\n', 'private'),
            ('notes/trimmed-val.md', '---\nvisibility: "  Private  "\n---\nZirkon TRIMMED_CANARY.\n', 'private'),
            ('notes/turkish-case.md', '---\nVİSİBİLİTY: PRİVATE\n---\nZirkon TURKISH_CANARY.\n', 'private'),
            ('notes/json-case.md', '---\n{"Visibility": "Private"}\n---\nZirkon JSON_CASE_CANARY.\n', 'private'),
            # The Turkish words for private are the word itself (it stayed out of the index until 1.0.78).
            ('notes/gizli-val.md', '---\nvisibility: gizli\n---\nZirkon GIZLI_VAL_CANARY.\n', 'private'),
            ('notes/internal-case.md', '---\nVisibility: Internal\n---\nZirkon INTERNAL_CASE_CONTROL.\n', 'internal'),
            ('notes/public-case.md', '---\nvisibility: PUBLIC\n---\nZirkon PUBLIC_CASE_CONTROL.\n', 'public'),
        ]
        for rel, content, _ in cases:
            self.write_note(rel, content)
        report = self.sync()
        self.assertEqual(report['indexed'], len(cases))
        # Silent: a sync warning names its source, and warnings reach the agent's opening.
        self.assertEqual(report['warnings'], [])
        self.assertEqual(self.sources('internal'), {'notes/internal-case.md', 'notes/public-case.md'})
        self.assertEqual(self.snapshot_sources('internal'), {'notes/internal-case.md', 'notes/public-case.md'})
        self.assertEqual(self.sources('public'), {'notes/public-case.md'})
        private = {r['source']: r for r in self.records('private')}
        self.assertEqual(set(private), {rel for rel, _, _ in cases})
        for rel, _, expected in cases:
            self.assertEqual(private[rel]['visibility'], expected, rel)
            self.assertFalse([key for key in private[rel] if key != 'visibility' and key.casefold() == 'visibility'
                              or key == 'VİSİBİLİTY'], rel)

    def test_private_and_gizli_flags_fail_closed(self):
        cases = [
            ('notes/priv-bool.md', '---\nprivate: true\n---\nZirkon PRIV_BOOL_CANARY.\n'),
            ('notes/priv-cap-key.md', '---\nPrivate: true\n---\nZirkon PRIV_CAP_KEY_CANARY.\n'),
            ('notes/priv-str-true.md', '---\nprivate: "true"\n---\nZirkon PRIV_STR_CANARY.\n'),
            ('notes/priv-yes.md', '---\nprivate: Yes\n---\nZirkon PRIV_YES_CANARY.\n'),
            ('notes/priv-one.md', '---\nprivate: 1\n---\nZirkon PRIV_ONE_CANARY.\n'),
            ('notes/priv-on.md', '---\nprivate: on\n---\nZirkon PRIV_ON_CANARY.\n'),
            ('notes/gizli-evet.md', '---\ngizli: evet\n---\nZirkon GIZLI_EVET_CANARY.\n'),
            ('notes/gizli-dogru.md', '---\ngizli: doğru\n---\nZirkon GIZLI_DOGRU_CANARY.\n'),
            ('notes/gizli-turkish.md', '---\nGİZLİ: EVET\n---\nZirkon GIZLI_TR_CANARY.\n'),
            ('notes/priv-overrides-internal.md', '---\nvisibility: internal\nprivate: true\n---\nZirkon OVERRIDE_CANARY.\n'),
            ('notes/priv-overrides-public.md', '---\nvisibility: public\ngizli: evet\n---\nZirkon OVERRIDE_PUB_CANARY.\n'),
            ('notes/json-dup-private.md', '---\n{"private": true, "private": false}\n---\nZirkon JSON_DUP_CANARY.\n'),
        ]
        controls = [
            ('notes/priv-false.md', '---\nprivate: false\n---\nZirkon PRIV_FALSE_CONTROL.\n'),
            ('notes/priv-zero.md', '---\nprivate: 0\n---\nZirkon PRIV_ZERO_CONTROL.\n'),
            ('notes/priv-off.md', '---\nPrivate: off\n---\nZirkon PRIV_OFF_CONTROL.\n'),
            ('notes/priv-empty.md', '---\nprivate:\n---\nZirkon PRIV_EMPTY_CONTROL.\n'),
            ('notes/gizli-no.md', '---\ngizli: "no"\n---\nZirkon GIZLI_NO_CONTROL.\n'),
            ('notes/gizli-hayir.md', '---\ngizli: HAYIR\n---\nZirkon GIZLI_HAYIR_CONTROL.\n'),
            ('notes/gizli-yok.md', '---\nGizli: yok\n---\nZirkon GIZLI_YOK_CONTROL.\n'),
            ('notes/gizli-yanlis.md', '---\ngizli: yanlış\n---\nZirkon GIZLI_YANLIS_CONTROL.\n'),
        ]
        for rel, content in cases + controls:
            self.write_note(rel, content)
        report = self.sync()
        self.assertEqual(report['indexed'], len(cases) + len(controls))
        self.assertEqual(self.sources('internal'), {rel for rel, _ in controls})
        self.assertEqual(self.sources('public'), set())
        self.assertEqual(self.sources('private'), {rel for rel, _ in cases + controls})
        for record in self.records('private'):
            expected = 'internal' if record['source'] in dict(controls) else 'private'
            self.assertEqual(record['visibility'], expected, record['source'])
        # A warm sync keeps them private; fixing the note keeps it private too.
        self.sync()
        self.write_note('notes/priv-bool.md', '---\nvisibility: private\nprivate: true\n---\nZirkon PRIV_BOOL_CANARY.\n')
        self.sync()
        self.assertEqual(self.sources('internal'), {rel for rel, _ in controls})

    def test_private_tags_fail_closed_without_false_positives(self):
        cases = [
            ('notes/tag-flow.md', '---\ntags: [private]\n---\nZirkon TAG_FLOW_CANARY.\n'),
            ('notes/tag-mixed.md', '---\ntags: [work, Private]\n---\nZirkon TAG_MIXED_CANARY.\n'),
            ('notes/tag-gizli.md', '---\ntags: [GİZLİ]\n---\nZirkon TAG_GIZLI_CANARY.\n'),
            ('notes/tag-hash.md', '---\ntags: ["#private"]\n---\nZirkon TAG_HASH_CANARY.\n'),
            ('notes/tag-nested.md', '---\ntags: [private/banka]\n---\nZirkon TAG_NESTED_CANARY.\n'),
            ('notes/tag-nested-gizli.md', '---\ntag: "#gizli/finans"\n---\nZirkon TAG_NESTED_GIZLI_CANARY.\n'),
            ('notes/tag-scalar.md', '---\ntags: private\n---\nZirkon TAG_SCALAR_CANARY.\n'),
            ('notes/tag-cap-comma.md', '---\nTags: work, gizli\n---\nZirkon TAG_CAP_CANARY.\n'),
            ('notes/tag-block.md', '---\ntags:\n  - work\n  - private\n---\nZirkon TAG_BLOCK_CANARY.\n'),
            ('notes/tag-overrides-internal.md', '---\nvisibility: internal\ntags: [private]\n---\nZirkon TAG_OVR_CANARY.\n'),
            ('notes/tag-json.md', '---\n{"tags": ["#gizli"]}\n---\nZirkon TAG_JSON_CANARY.\n'),
        ]
        controls = [
            ('notes/tag-equity.md', '---\ntags: [private-equity, privacy, notes/private]\n---\nZirkon TAG_EQUITY_CONTROL.\n'),
            ('notes/tag-gizlilik.md', '---\ntags: [gizlilik, gizli-degil-ama]\n---\nZirkon TAG_GIZLILIK_CONTROL.\n'),
        ]
        for rel, content in cases + controls:
            self.write_note(rel, content)
        report = self.sync()
        self.assertEqual(report['indexed'], len(cases) + len(controls))
        self.assertEqual(self.sources('internal'), {rel for rel, _ in controls})
        self.assertEqual(self.sources('private'), {rel for rel, _ in cases + controls})

    def test_unreadable_header_with_a_privacy_key_or_tag_stays_out(self):
        # A header with an anchor cannot be read; it is otherwise indexed by its text alone as
        # internal, so a privacy key or tag in it keeps the whole note out.
        cases = [
            ('notes/hash-scalar.md', '---\ntags: #gizli\nx: *a\n---\nZirkon HASH_SCALAR_CANARY.\n'),
            ('notes/hash-flow.md', '---\ntags: [iş, #private]\nx: *a\n---\nZirkon HASH_FLOW_CANARY.\n'),
            ('notes/hash-block.md', '---\ntags:\n  - #gizli/finans\nx: *a\n---\nZirkon HASH_BLOCK_CANARY.\n'),
            ('notes/alias-block.md', '---\nGizli: evet\nnotes: *multi\n---\nZirkon ALIAS_BLOCK_CANARY.\n'),
            ('notes/private-block.md', '---\nPRIVATE: true\nsummary: *folded\n---\nZirkon PRIVATE_BLOCK_CANARY.\n'),
        ]
        control = ('notes/plain-block.md', '---\ntitle: Gizlilik politikası\nnotes: *multi\n---\nZirkon BLOCK_CONTROL.\n')
        for rel, content in cases + [control]:
            self.write_note(rel, content)
        report = self.engine.sync()
        self.assertEqual({w['source'] for w in report['warnings']}, {rel for rel, _ in cases})
        self.assertEqual(self.sources('internal'), {control[0]})
        self.assertEqual(self.sources('private'), {control[0]})
        for rel, content in cases:  # without the anchor the same headers are read, and private
            self.write_note(rel, content.replace('\nx: *a', '').replace('*multi', '|\n  multi').replace('*folded', '>\n  folded'))
        self.assertEqual(self.engine.sync()['warnings'], [])
        self.assertEqual(self.sources('internal'), {control[0]})
        self.assertEqual(self.sources('private'), {rel for rel, _ in cases + [control]})

    def test_conflicting_visibility_keys_are_private(self):
        cases = [
            ('notes/conflict-yaml.md', '---\nvisibility: internal\nVisibility: private\n---\nZirkon CONFLICT_YAML_CANARY.\n'),
            ('notes/conflict-pub-int.md', '---\nvisibility: public\nVISIBILITY: internal\n---\nZirkon CONFLICT_PI_CANARY.\n'),
            ('notes/conflict-json-case.md', '---\n{"visibility": "internal", "Visibility": "private"}\n---\nZirkon CONFLICT_JC_CANARY.\n'),
            ('notes/conflict-json-dup.md', '---\n{"visibility": "private", "visibility": "internal"}\n---\nZirkon CONFLICT_JD_CANARY.\n'),
        ]
        for rel, content in cases:
            self.write_note(rel, content)
        report = self.sync()
        self.assertEqual(report['indexed'], len(cases))
        self.assertEqual(self.sources('internal'), set())
        self.assertEqual(self.sources('public'), set())
        private = {r['source']: r for r in self.records('private')}
        self.assertEqual(set(private), {rel for rel, _ in cases})
        for record in private.values():
            self.assertEqual(record['visibility'], 'private')

    def test_unknown_visibility_values_stay_out_with_a_warning(self):
        # Only public and internal open a note. Anything but the three stays out of the index, so
        # the user hears about the typo instead of losing the note to private silently.
        cases = [
            ('notes/secret.md', '---\nvisibility: secret\n---\nZirkon SECRET_VAL_CANARY.\n'),
            ('notes/cap-secret.md', '---\nVisibility: secret\n---\nZirkon CAP_SECRET_CANARY.\n'),
            ('notes/empty.md', '---\nvisibility:\n---\nZirkon EMPTY_VAL_CANARY.\n'),
            ('notes/number.md', '---\nvisibility: 5\n---\nZirkon NUMBER_VAL_CANARY.\n'),
            ('notes/list.md', '---\nvisibility: [internal]\n---\nZirkon LIST_VAL_CANARY.\n'),
            ('notes/alias-and-bad.md', '---\nVisibility: secret\nprivate: true\n---\nZirkon ALIAS_BAD_CANARY.\n'),
            ('notes/conflict-invalid.md', '---\nvisibility: internal\nVisibility: secret\n---\nZirkon CONFLICT_INV_CANARY.\n'),
            # JSON keeps the last of two equal keys; the first one still counts.
            ('notes/json-dup-bad.md', '---\n{"visibility": "secret", "visibility": "internal"}\n---\nZirkon JSON_BAD_CANARY.\n'),
        ]
        control = ('notes/open.md', 'Zirkon OPEN_CONTROL.\n')
        for rel, content in cases + [control]:
            self.write_note(rel, content)
        report = self.engine.sync()
        self.assertEqual(report['status'], 'degraded', report)
        self.assertEqual(report['indexed'], 1)
        self.assertEqual({w['source'] for w in report['warnings']}, {rel for rel, _ in cases})
        for warning in report['warnings']:
            self.assertIn('invalid visibility', warning['reason'])
            self.assertNotIn('CANARY', json.dumps(warning))
        self.assertEqual(self.sources('public'), set())
        for audience in ('internal', 'private'):
            self.assertEqual(self.sources(audience), {control[0]})

    def test_nested_mapping_keys_are_not_note_flags(self):
        # `private: true` under `github:` describes the repository, not the note, as on the phone.
        for header in ('title: Proje Repo\ngithub:\n  repo: acme/site\n  private: true',
                       'metadata:\n  Visibility: private', 'metadata:\n  gizli: evet', 'meta:\n  tags: private'):
            with self.subTest(header=header):
                self.write_note('notes/nested.md', f'---\n{header}\n---\nZirkon NESTEDKANARYA deploy.\n')
                self.sync()
                self.assertEqual(self.sources('internal'), {'notes/nested.md'})
        # The exact gate keys of #179 still keep a nested source out, as before.
        self.write_note('notes/nested.md', '---\nmetadata:\n  visibility: private\n---\nZirkon NESTEDKANARYA deploy.\n')
        report = self.engine.sync()
        self.assertEqual(report['indexed'], 0)
        self.assertEqual(self.sources('private'), set())

    def test_note_and_task_create_write_the_canonical_key(self):
        for name, metadata in (('created-cap', {'Visibility': 'Private'}), ('created-alias', {'private': True}),
                               ('created-tag', {'tags': ['gizli']}), ('created-value', {'visibility': 'PRIVATE'})):
            with self.subTest(metadata=metadata):
                result = self.engine.note_create(f'notes/{name}.md', 'Zirkon CREATED_CANARY.', metadata)
                self.assertEqual(result['status'], 'succeeded')
                written, _ = beyin_v3_sync.parse((self.vault / f'notes/{name}.md').read_text(encoding='utf-8'))
                self.assertEqual(written['visibility'], 'private')
                self.assertEqual([key for key in written if key.casefold() == 'visibility'], ['visibility'])
        self.assertEqual(self.sources('internal'), set())
        self.assertEqual(len(self.sources('private')), 4)
        for bad in ({'visibility': 'secret'}, {'Visibility': 'secret'}, {'visibility': None},
                    {'visibility': ['private']}, {'visibility': 'internal', 'Visibility': 'private'}):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, 'invalid visibility'):
                    self.engine.note_create('notes/rejected.md', 'Body.', bad)
                self.assertFalse((self.vault / 'notes/rejected.md').exists())
        # task-create takes only its own keys; the value is read in any case and written lowercase.
        task = self.engine.task_create('tasks/zirkon.md', 'Zirkon task body.',
                                       {'id': 'zirkon-task', 'status': 'active', 'owner': 'me', 'visibility': 'Private'})
        self.assertEqual(task['visibility'], 'private', task)
        self.assertIn('"visibility": "private"', (self.vault / 'tasks/zirkon.md').read_text(encoding='utf-8'))
        self.assertNotIn('tasks/zirkon.md', self.sources('internal'))
        for bad in ({'visibility': 'secret'}, {'visibility': ['private']}, {'Visibility': 'private'}):
            with self.subTest(task=bad):
                with self.assertRaises(ValueError):
                    self.engine.task_create('tasks/other.md', 'Body.', dict({'id': 'other', 'status': 'active',
                                                                             'owner': 'me'}, **bad))
                self.assertFalse((self.vault / 'tasks/other.md').exists())

    def test_task_update_keeps_an_alias_private_task_private(self):
        self.write_note('tasks/t.md', '---\nid: zirkon-t\nkind: task\nrevision: 1\nstatus: active\nowner: me\ntags: [gizli]\n---\nZirkon task.\n')
        self.sync()
        self.assertEqual(self.sources('internal'), set())
        self.engine.update_task('zirkon-t', 1, {'status': 'waiting'})
        self.assertEqual(self.sources('internal'), set())
        updated = self.engine.update_task('zirkon-t', 2, {'visibility': 'Internal', 'status': 'active'})
        # An explicit visibility does not override the tag that still says private.
        self.assertEqual(updated['visibility'], 'private')
        self.assertEqual(self.sources('internal'), set())

    def test_note_edit_on_alias_private_note_stays_private(self):
        self.write_note('notes/personal.md', '---\nprivate: true\n---\nZirkon original body.\n')
        self.sync()
        sha = self.engine.note_read('notes/personal.md')['sha256']
        result = self.engine.note_edit({'source': 'notes/personal.md', 'expected_sha256': sha,
                                        'edits': [{'old': 'original body', 'new': 'updated body'}]})
        self.assertEqual(result['status'], 'written')
        self.assertEqual(self.sources('internal'), set())
        self.assertIn('updated body', self.records('private')[0]['text'])

    def test_every_gate_withholds_alias_private_notes_and_stale_rows(self):
        self.write_note('notes/open.md', 'Zirkon open control.\n')
        self.write_note('notes/cap.md', '---\nVisibility: private\n---\nZirkon CAP_CROSS_CANARY.\n')
        self.write_note('notes/alias.md', '---\nprivate: true\n---\nZirkon ALIAS_CROSS_CANARY.\n')
        self.write_note('notes/tag.md', '---\ntags: [gizli]\n---\nZirkon TAG_CROSS_CANARY.\n')
        self.sync()
        hidden_notes = ('notes/cap.md', 'notes/alias.md', 'notes/tag.md')
        with closing(sqlite3.connect(self.state / 'memory.sqlite3')) as db:
            hidden = beyin_v3_projections._hidden_ref_sources(db, ['notes/open.md', *hidden_notes])
        self.assertEqual(hidden, set(hidden_notes))
        # Triage reads Markdown without the index and withholds the same notes, and one whose
        # visibility it cannot read.
        self.write_note('notes/bad.md', '---\nVisibility: secret\n---\nZirkon BAD_CROSS_CANARY.\n')
        for rel in ('notes/open.md',) + hidden_notes + ('notes/bad.md',):
            with self.subTest(reader='triage', rel=rel):
                self.assertEqual(beyin_v3_triage._scan_allowed(self.vault / rel, self.vault, frozenset()),
                                 rel == 'notes/open.md')
        # An index row written before this release kept these keys beside an open visibility.
        # Every gate narrows it until the next sync rewrites the row.
        stale_rows = [
            {'id': 'stale-cap', 'source': 'notes/open.md', 'text': 'Zirkon STALE', 'Visibility': 'private', 'visibility': 'internal'},
            {'id': 'stale-alias', 'source': 'notes/open.md', 'text': 'Zirkon STALE', 'private': True, 'visibility': 'internal'},
            {'id': 'stale-gizli', 'source': 'notes/open.md', 'text': 'Zirkon STALE', 'GİZLİ': 'evet', 'visibility': 'public'},
            {'id': 'stale-tag', 'source': 'notes/open.md', 'text': 'Zirkon STALE', 'tags': ['private'], 'visibility': 'internal'},
            {'id': 'stale-odd', 'source': 'notes/open.md', 'text': 'Zirkon STALE', 'visibility': 'secret'},
        ]
        for row in stale_rows:
            with self.subTest(stale=row['id']):
                self.assertEqual(beyin_v3.effective_visibility(row), 'private')
                self.assertFalse(beyin_v3_bridge._visible(row))
                self.assertFalse(beyin_v3_jev.remote_allowed(row))
                self.assertFalse(beyin_v3_mcp.deliverable(row))
        open_row = {'id': 'open', 'source': 'notes/open.md', 'text': 'Zirkon', 'visibility': 'internal',
                    'tags': ['private-equity'], 'private': False}
        self.assertTrue(beyin_v3_bridge._visible(open_row))
        self.assertTrue(beyin_v3_jev.remote_allowed(open_row))
        self.assertTrue(beyin_v3_mcp.deliverable(open_row))
        # The same stale row in the index: retrieval, snapshots and history all withhold it.
        open_sha = beyin_v3_sync._hash((self.vault / 'notes/open.md').read_bytes())
        stale = {'id': 'stale-db-row', 'kind': 'note', 'source': 'notes/open.md', 'source_sha256': open_sha,
                 'revision': 1, 'text': 'Zirkon STALE_DB_CANARY', 'Visibility': 'private', 'visibility': 'internal',
                 'facts': {}, 'supersedes': [], 'status': 'active'}
        with closing(sqlite3.connect(self.state / 'memory.sqlite3')) as db:
            db.execute('INSERT OR REPLACE INTO records VALUES (?, ?)', ('stale-db-row', json.dumps(stale)))
            db.execute("INSERT INTO events(event_type,record_id,revision,record) VALUES ('ingest',?,?,?)",
                       ('stale-db-row', 1, json.dumps(stale)))
            db.execute("INSERT OR REPLACE INTO markdown_sources VALUES ('stale-db-row', 'notes/stale-ref.md')")
            db.commit()
            self.assertIn('notes/stale-ref.md', beyin_v3_projections._hidden_ref_sources(db, ['notes/stale-ref.md']))
        store = self.engine.store
        self.assertNotIn('stale-db-row', {r['id'] for r in self.records('internal')})
        self.assertNotIn('stale-db-row', {r['id'] for r in store.snapshot_context(audience='internal', limit=50)['records']})
        self.assertEqual(store.history('stale-db-row', audience='internal'), [])
        self.assertNotIn('STALE_DB_CANARY', json.dumps(store.source_snapshot(['open.md'], audience='internal')))
        self.assertIn('stale-db-row', {r['id'] for r in self.records('private')})

    def test_cli_sync_and_context(self):
        self.write_note('notes/a.md', '---\nVisibility: private\n---\nZirkon ISSUE_A_CANARY.\n')
        self.write_note('notes/b.md', '---\nvisibility: Private\n---\nZirkon ISSUE_B_CANARY.\n')
        self.write_note('notes/c.md', '---\nprivate: true\n---\nZirkon ISSUE_C_CANARY.\n')
        self.write_note('notes/d.md', '---\ngizli: evet\n---\nZirkon ISSUE_D_CANARY.\n')
        self.write_note('notes/e.md', '---\ntags: [private]\n---\nZirkon ISSUE_E_CANARY.\n')
        self.write_note('notes/f.md', '---\ntags: [gizli/finans]\n---\nZirkon ISSUE_F_CANARY.\n')
        self.write_note('notes/open.md', 'Zirkon ISSUE_OPEN_CONTROL.\n')
        cli = [sys.executable, str(ROOT / 'scripts/beyin_v3.py'), '--vault', str(self.vault), '--state', str(self.state)]
        synced = subprocess.run(cli + ['sync'], capture_output=True, text=True, encoding='utf-8', timeout=120,
                                env=inherited_env())
        self.assertEqual(synced.returncode, 0, synced.stderr)
        self.assertEqual(json.loads(synced.stdout)['indexed'], 7)
        context = subprocess.run(cli + ['context', 'Zirkon'], capture_output=True, text=True, encoding='utf-8',
                                 timeout=120, env=inherited_env())
        self.assertEqual(context.returncode, 0, context.stderr)
        self.assertEqual([r['source'] for r in json.loads(context.stdout)['records']], ['notes/open.md'])
        self.assertNotIn('CANARY', context.stdout)


class PrivacyRuleInvariantTest(unittest.TestCase):
    """The rule as a class of inputs rather than one example per spelling."""

    NEUTRAL = (
        ('title', 'Toplanti'), ('status', 'active'), ('project', 'Acme, Inc'),
        ('tags', ['work', 'private-notes', 'privacy', 'notes/private']), ('tags', 'private-equity'),
        ('private', False), ('private', 'false'), ('private', 'no'), ('private', 0), ('private', None),
        ('gizli', 'hayır'), ('gizli', 'HAYIR'), ('Gizli', 'yok'), ('gizli', 'off'), ('gizli', ''),
        ('gizli', 'yanlış'), ('GİZLİ', 'YANLIŞ'), ('private', 'n'),
        ('visibility', 'public'), ('visibility', 'internal'), ('visibility', 'private'),
    )
    ALIAS_KEYS = ('private', 'Private', 'PRIVATE', 'gizli', 'Gizli', 'GİZLİ', 'gızlı', 'PRİVATE')
    ALIAS_ON = (True, 'true', 'TRUE', 'yes', 'Yes', 'evet', 'EVET', 1, 'on', 'y', 'doğru', 'var', [], 'x')
    PRIVATE_TAGS = (['private'], ['work', 'Gizli'], 'private', 'work, gizli', ['#private'], ['private/banka'],
                    ['GİZLİ'], ['gızlı/kişisel'], '#gizli')

    def neutral_grid(self):
        for size in (1, 2, 3):
            for start in range(len(self.NEUTRAL)):
                picked, keys = [], set()
                for key, value in self.NEUTRAL[start:] + self.NEUTRAL[:start]:
                    folded = beyin_v3._fold_privacy_token(key)
                    if folded not in keys:
                        picked.append((key, value))
                        keys.add(folded)
                    if len(picked) == size:
                        break
                for order in (picked, picked[::-1]):
                    yield dict(order)

    def test_metadata_without_a_privacy_signal_is_returned_unchanged(self):
        # No case variant, alias or private tag: the same dict, key order included (task-update
        # renders it back), so a note that never used these keys reads exactly as before.
        count = 0
        for metadata in self.neutral_grid():
            with self.subTest(metadata=metadata):
                snapshot = list(metadata.items())
                normalized, problem = beyin_v3.normalize_privacy_metadata(metadata)
                self.assertIs(normalized, metadata)
                self.assertEqual(list(normalized.items()), snapshot)
                self.assertIsNone(problem)
                self.assertEqual(beyin_v3.effective_visibility(metadata), metadata.get('visibility', 'internal'))
                count += 1
        self.assertGreater(count, 80)

    def test_canonical_frontmatter_round_trips_byte_for_byte(self):
        for visibility in ('public', 'internal', 'private'):
            text = ('---\n{\n  "id": "t1",\n  "kind": "task",\n  "visibility": "' + visibility +
                    '",\n  "title": "X",\n  "revision": 1\n}\n---\nbody\n')
            metadata, body = beyin_v3_sync.parse(text)
            self.assertEqual(beyin_v3_sync.render(metadata, body), text)
        metadata, _ = beyin_v3_sync.parse('---\ntitle: X\nVisibility: Private\nstatus: active\n---\nb\n')
        self.assertEqual(list(metadata.items()), [('title', 'X'), ('visibility', 'private'), ('status', 'active')])
        metadata, _ = beyin_v3_sync.parse('---\ntitle: X\nprivate: true\n---\nb\n')
        self.assertEqual(list(metadata.items()), [('title', 'X'), ('private', True), ('visibility', 'private')])

    def test_any_privacy_signal_makes_the_note_private(self):
        count = 0
        for neutral in self.neutral_grid():
            if any(beyin_v3._fold_privacy_token(key) in ('private', 'gizli', 'tags', 'tag') for key in neutral):
                continue
            signals = [{key: value} for key in self.ALIAS_KEYS for value in self.ALIAS_ON]
            signals += [{key: tags} for key in ('tags', 'Tags', 'tag') for tags in self.PRIVATE_TAGS]
            signals += [{'Visibility': 'private'}, {'VİSİBİLİTY': 'PRİVATE'}, {'Visibility': 'secret'}]
            if 'visibility' not in neutral:
                signals += [{'visibility': 'Private'}, {'visibility': ' PRIVATE '}, {'visibility': 'gizli'},
                            {'visibility': None}, {'visibility': ['public']}]
            for signal in signals:
                metadata = dict(neutral, **signal)
                with self.subTest(metadata=metadata):
                    normalized, _ = beyin_v3.normalize_privacy_metadata(metadata)
                    self.assertEqual(normalized['visibility'], 'private')
                    self.assertEqual([k for k in normalized if beyin_v3._fold_privacy_token(k) == 'visibility'],
                                     ['visibility'])
                    self.assertEqual(beyin_v3.effective_visibility(metadata), 'private')
                    if 'visibility' not in signal:
                        # An index row written before this release kept the signal beside an open visibility.
                        self.assertEqual(beyin_v3.effective_visibility(dict(metadata, visibility=neutral.get(
                            'visibility', 'internal'))), 'private')
                    count += 1
        self.assertGreater(count, 1000)

    def test_explicit_no_values_keep_a_flag_open(self):
        for key in self.ALIAS_KEYS:
            for value in (False, 'false', 'FALSE', 'no', 'No', 'n', 'off', 0, '0', None, '', 'hayir', 'hayır',
                          'HAYIR', 'yok', 'YOK', 'yanlis', 'yanlış', 'YANLIŞ'):
                with self.subTest(key=key, value=value):
                    self.assertEqual(beyin_v3.effective_visibility({key: value}), 'internal')
                    self.assertEqual(beyin_v3.normalize_privacy_metadata({key: value})[0], {key: value})


if __name__ == '__main__':
    unittest.main()
