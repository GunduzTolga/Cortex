"""Which note a `supersedes` value retires: the named one, never a namesake in another folder.

From AvenoxBeyin 3.27.0 (#1483, #1497), MIT License, Copyright (c) 2026 Avenox. A path whose folder no
longer held the note fell back to its file name, so `north/plan` retired south/plan.md; a name typed
composed did not match the decomposed (NFD) file name macOS and iCloud store; ./ and ../ were not read
from the note that wrote them.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3 as runtime
from beyin_v3_sync import SyncEngine

NFD = 'O\u0308lçüm'  # Ölçüm as macOS stores it
UNRESOLVED, AMBIGUOUS = ['unresolved supersedes reference'], ['ambiguous supersedes reference']


class ResolutionOrderTest(unittest.TestCase):
    """The order MARKDOWN.md documents, on the resolver and on the few rows a prompt reads for it."""

    def resolve(self, value, source, *targets):
        records = [{'id': ident, 'source': path, 'text': 'x'} for ident, path in targets]
        records.append({'id': 'new', 'source': source, 'text': 'x', 'supersedes': [value]})
        records += [{'id': f'other-{i}', 'source': f'other/other-{i}.md', 'text': 'x'} for i in range(3)]
        result = runtime.resolve_supersedes(sorted(records, key=lambda record: record['id']))
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE records(id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE markdown_sources(id TEXT PRIMARY KEY, source TEXT NOT NULL)')
            for record in records:
                db.execute('INSERT INTO records VALUES (?,?)', (record['id'], runtime._json(record)))
                db.execute('INSERT INTO markdown_sources VALUES (?,?)', (record['id'], record['source']))
            # The prefilter must keep every note the value could mean, or a prompt would disagree with doctor.
            self.assertEqual(runtime.resolve_supersedes(runtime.supersedes_inputs(db)), result)
        return result[0], [issue['reason'] for issue in result[1]]

    def test_a_missing_folder_never_retires_a_namesake_elsewhere(self):
        for value in ('north/plan', '[[north/plan.md#Kapsam]]', r'north\plan.md'):
            with self.subTest(value=value):
                self.assertEqual(self.resolve(value, 'north/new.md', ('t', 'south/plan.md')), (set(), UNRESOLVED))
                self.assertEqual(self.resolve(value, 'x/new.md', ('t', 'north/plan.md'), ('o', 'south/plan.md')),
                                 ({'t'}, []))

    def test_a_composed_name_finds_the_decomposed_file(self):
        self.assertEqual(self.resolve('[[north/Ölçüm.md#Plan]]', 'north/new.md',
                                      ('t', f'north/{NFD}.md'), ('o', 'south/Ölçüm.md')), ({'t'}, []))
        self.assertEqual(self.resolve('Ölçüm', 'x/new.md', ('t', f'north/{NFD}.md')), ({'t'}, []))
        self.assertEqual(self.resolve(NFD, 'x/new.md', ('t', 'north/Ölçüm.md'), ('o', f'south/{NFD}.md')),
                         (set(), AMBIGUOUS))

    def test_relative_references_resolve_from_the_citing_note_by_exact_path(self):
        plan, twin = ('t', 'a/Plan.md'), ('c', 'c/Plan.md')
        for value, source in (('./Plan', 'a/new.md'), ('[[./Plan#Kapsam]]', 'a/new.md'),
                              ('../a/Plan.md', 'a/new.md'), ('../a/Plan.md', 'b/new.md'),
                              (r'.\Plan.md', 'a/new.md'), ('./a/Plan', 'new.md'), ('./b/../Plan/.', 'a/new.md')):
            with self.subTest(value=value, source=source):
                # Exact from the note's folder: another Plan.md elsewhere is not ambiguity.
                self.assertEqual(self.resolve(value, source, plan, twin), ({'t'}, []))
        for value, source in (('./Plan', 'b/new.md'), ('../../Plan', 'a/new.md'), ('../Plan', 'new.md'),
                              ('./', 'a/new.md'), ('..', 'a/new.md')):
            with self.subTest(value=value, source=source):
                # No name fallback and nothing above the vault: reported, nothing retired.
                self.assertEqual(self.resolve(value, source, plan), (set(), UNRESOLVED))

    def test_trailing_folders_match_only_notes_ending_that_way(self):
        kept, other = ('t', 'knowledge/kavramlar/Plan.md'), ('o', 'south/Plan.md')
        for value in ('kavramlar/Plan', '/KAVRAMLAR/plan.MD', '[[Kavramlar/PLAN]]'):
            with self.subTest(value=value):
                self.assertEqual(self.resolve(value, 'b/new.md', kept, other), ({'t'}, []))
                self.assertEqual(self.resolve(value, 'b/new.md', kept, other, ('k', 'arsiv/Kavramlar/plan.md')),
                                 (set(), AMBIGUOUS))
        self.assertEqual(self.resolve('lar/Plan', 'b/new.md', kept), (set(), UNRESOLVED))

    def test_turkish_dotted_and_dotless_i_in_a_folder_are_reported_not_folded(self):
        for value, stored in (('iş/Plan', 'a/İş/Plan.md'), ('ısı/Plan', 'a/ISI/Plan.md'), ('İş/Plan', 'a/iş/Plan.md')):
            with self.subTest(value=value):
                self.assertEqual(self.resolve(value, 'b/new.md', ('t', stored)), (set(), UNRESOLVED))
        self.assertEqual(self.resolve('İş/Plan', 'b/new.md', ('t', 'a/İş/Plan.md')), ({'t'}, []))

    def test_an_id_and_a_bare_name_resolve_as_before(self):
        self.assertEqual(self.resolve('t', 'b/new.md', ('t', 'a/Plan.md'), ('o', 'c/Plan.md')), ({'t'}, []))
        self.assertEqual(self.resolve('Plan', 'b/new.md', ('t', 'a/Plan.md')), ({'t'}, []))
        self.assertEqual(self.resolve('Plan', 'b/new.md', ('t', 'a/Plan.md'), ('o', 'c/Plan.md')), (set(), AMBIGUOUS))
        # A bare name that is the whole path of a note at the vault root means that note.
        self.assertEqual(self.resolve('Ö', 'b/new.md', ('t', 'O\u0308.md'), ('o', 'other/Ö.md')), ({'t'}, []))

    def test_a_missing_path_does_not_excuse_a_citation_of_a_rejected_namesake(self):
        rejected = {'id': 'old', 'source': f'south/{NFD}.md', 'kind': 'inference', 'validity': 'rejected'}
        note = {'id': 'new', 'source': 'north/new.md', 'text': '[[south/Ölçüm]]', 'supersedes': ['north/Ölçüm.md']}
        dependents, _ = runtime.rejected_dependents([rejected, note])
        self.assertEqual([item['rejected_id'] for item in dependents], ['old'])
        note['supersedes'] = ['../south/Ölçüm.md']
        self.assertEqual(runtime.rejected_dependents([rejected, note]), ([], []))


class StoredResultTest(unittest.TestCase):
    def test_a_result_an_older_engine_stored_is_not_trusted(self):
        # The sync keeps the retired ids with the records counter. An update changes the rules and no
        # record, so the old answer would have stayed until some note changed.
        with tempfile.TemporaryDirectory(prefix='v3-supersedes-paths-') as temp:
            vault, state = Path(temp) / 'vault', Path(temp) / 'state'
            for name, front in (('south/plan.md', {'id': 'other'}), ('north/new.md', {'id': 'new', 'supersedes': ['north/plan']})):
                (vault / name).parent.mkdir(parents=True, exist_ok=True)
                (vault / name).write_text('---\n' + json.dumps(front) + '\n---\nSentetik plan.\n', encoding='utf-8')
            engine = SyncEngine(vault, state)
            result = engine.sync()
            self.assertEqual([issue['value'] for issue in result['supersedes_issues']], ['north/plan'])
            with engine.store._connect() as db:
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('derived',?)",
                           (runtime._json({'retired': ['other'], 'dead': [], 'metadata_ignored': []}),))
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('derived_generation',?)",
                           (runtime.records_generation(db),))
            self.assertEqual(engine.store.superseded_ids(), set())
            self.assertEqual([issue['value'] for issue in engine.sync()['supersedes_issues']], ['north/plan'])
            self.assertEqual(engine.store.derived()['retired'], [])


if __name__ == '__main__':
    unittest.main()
