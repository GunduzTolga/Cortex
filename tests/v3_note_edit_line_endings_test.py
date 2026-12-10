"""note-edit in a note saved with CRLF line endings (Windows): an anchor typed with LF finds its
lines, the edit keeps the note's endings, and an anchor that occurs twice in any spelling is a
conflict, never a silent choice.

From AvenoxBeyin 3.19.0 (#951, #978), MIT License, Copyright (c) 2026 Avenox.
"""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
from beyin_v3_sync import SyncEngine
from beyin_v3_notes import LOCAL_DIRECTORY, NoteConflict


def literal(text, old):
    """Start of every occurrence of old in text, overlapping ones included: the plain search."""
    found, start = [], text.find(old)
    while start >= 0:
        found.append(start)
        start = text.find(old, start + 1)
    return found


def as_before(text, edits):
    """The edit loop before CRLF-aware anchors: literal search, overlapping occurrences, first replaced."""
    for old, new in edits:
        position = text.find(old)
        if position < 0 or text.find(old, position + 1) >= 0:
            return None
        text = text.replace(old, new, 1)
    return text


class NoteEditLineEndingsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name) / 'vault'
        self.vault.mkdir()
        self.engine = SyncEngine(self.vault, Path(self.temp.name) / 'state')
        self.addCleanup(self.engine.store.close)

    def write(self, source='Threads.md', raw=b'alpha\nbeta\n'):
        path = self.vault / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def request(self, old, new, source='Threads.md'):
        return {'source': source, 'expected_sha256': self.engine.note_read(source)['sha256'],
                'edits': [{'old': old, 'new': new}]}

    def test_lf_anchor_and_new_text_keep_a_crlf_note_crlf_with_its_bom(self):
        path = self.write(raw=b'\xef\xbb\xbf# List\r\n- bread\r\n')
        # A one-line anchor with LF new lines: the added lines take CRLF too, no bare LF.
        self.assertEqual(self.engine.note_edit(self.request('- bread', '- bread\n- butter\n- milk'))['status'],
                         'written')
        self.assertEqual(path.read_bytes(), b'\xef\xbb\xbf# List\r\n- bread\r\n- butter\r\n- milk\r\n')
        # An anchor typed with LF over lines saved with CRLF.
        self.assertEqual(self.engine.note_edit(self.request('- bread\n- butter', '- sourdough\n- salted butter'))
                         ['status'], 'written')
        self.assertEqual(path.read_bytes(), b'\xef\xbb\xbf# List\r\n- sourdough\r\n- salted butter\r\n- milk\r\n')
        # A leading LF matches the whole CRLF pair, never its LF half (no CR CR LF).
        self.assertEqual(self.engine.note_edit(self.request('\n- milk', '\n- oat milk'))['status'], 'written')
        written = path.read_bytes()
        self.assertEqual(written, b'\xef\xbb\xbf# List\r\n- sourdough\r\n- salted butter\r\n- oat milk\r\n')
        self.assertNotIn(b'\r\r\n', written)
        self.assertNotIn(b'\n', written.replace(b'\r\n', b''))
        # The same text in LF is no change: no write, no backup.
        backups = sorted((self.vault / LOCAL_DIRECTORY / 'backups').glob('*.json'))
        noop = self.engine.note_edit(self.request('- sourdough\n- salted butter', '- sourdough\n- salted butter'))
        self.assertEqual(noop['status'], 'unchanged')
        self.assertEqual(path.read_bytes(), written)
        self.assertEqual(sorted((self.vault / LOCAL_DIRECTORY / 'backups').glob('*.json')), backups)

    def test_a_batch_and_a_note_with_mixed_endings(self):
        # The second edit matches lines the first one added; the note stays pure CRLF.
        path = self.write(raw=b'# List\r\n- bread\r\n')
        request = {'source': 'Threads.md', 'expected_sha256': self.engine.note_read('Threads.md')['sha256'],
                   'edits': [{'old': '- bread', 'new': '- bread\n- butter'},
                             {'old': '- bread\n- butter', 'new': '- bread\n- butter\n- milk'}]}
        self.assertEqual(self.engine.note_edit(request)['status'], 'written')
        self.assertEqual(path.read_bytes(), b'# List\r\n- bread\r\n- butter\r\n- milk\r\n')
        # A note already mixed: an exact no-op leaves its bytes; a real edit writes CRLF in its span.
        mixed = b'# Header\r\n- bread\n- butter\r\n- keep\n'
        path = self.write(source='Mixed.md', raw=mixed)
        self.assertEqual(self.engine.note_edit(self.request('- bread\n- butter', '- bread\n- butter',
                                                            source='Mixed.md'))['status'], 'unchanged')
        self.assertEqual(path.read_bytes(), mixed)
        self.assertEqual(self.engine.note_edit(self.request('- bread\n- butter', '- bread\n- jam',
                                                            source='Mixed.md'))['status'], 'written')
        self.assertEqual(path.read_bytes(), b'# Header\r\n- bread\r\n- jam\r\n- keep\n')

    def test_a_note_without_crlf_keeps_its_exact_bytes(self):
        path = self.write(raw=b'# List\n- bread\n- butter\n')
        self.assertEqual(self.engine.note_edit(self.request('- bread', '- bread\n- milk'))['status'], 'written')
        self.assertEqual(path.read_bytes(), b'# List\n- bread\n- milk\n- butter\n')
        self.assertEqual(self.engine.note_edit(self.request('- bread\n- milk', '- sourdough\n- oat milk'))['status'],
                         'written')
        self.assertEqual(path.read_bytes(), b'# List\n- sourdough\n- oat milk\n- butter\n')

    def test_a_conflict_says_missing_or_how_many_times(self):
        for source, raw in (('LF.md', b'alpha\nbeta\n'), ('CRLF.md', b'alpha\r\nbeta\r\n')):
            with self.subTest(source=source):
                path = self.write(source=source, raw=raw)
                with self.assertRaisesRegex(NoteConflict, r'edit anchor not found; must occur exactly once'):
                    self.engine.note_edit(self.request('alpha\ngamma', 'x', source=source))
                self.assertEqual(path.read_bytes(), raw)
        cases = (('Dup2.md', b'alpha\r\nbeta\r\nalpha\r\nbeta\r\n', 'alpha\nbeta', 2),
                 ('Dup3.md', b'- item\n- item\n- item\n', '- item', 3),
                 ('Overlap.md', b'aaa', 'aa', 2),
                 ('OverlapCRLF.md', b'x\r\nx\r\nx\r\n', 'x\nx', 2))
        for source, raw, old, count in cases:
            with self.subTest(source=source):
                path = self.write(source=source, raw=raw)
                with self.assertRaisesRegex(NoteConflict, f'edit anchor occurs {count} times; must occur exactly once'):
                    self.engine.note_edit(self.request(old, 'x', source=source))
                self.assertEqual(path.read_bytes(), raw)
        self.assertFalse((self.vault / LOCAL_DIRECTORY / 'backups').exists())

    def test_every_line_ending_spelling_counts_towards_exactly_once(self):
        # In a CRLF note an LF anchor means "these lines": a bare-LF copy and a CRLF copy are
        # both occurrences, so neither wins silently.
        cases = (('Ambiguous.md', b'# A\r\n- x\n- y\r\n# B\r\n- x\r\n- y\r\n', '- x\n- y', 2),
                 ('Lead.md', b'a\r\nb\nb\r\n', '\nb', 2),
                 ('Spelled.md', b'p\r\nq\r\np\nq\n', 'p\r\nq', 2))
        for source, raw, old, count in cases:
            with self.subTest(source=source):
                path = self.write(source=source, raw=raw)
                with self.assertRaisesRegex(NoteConflict, f'edit anchor occurs {count} times'):
                    self.engine.note_edit(self.request(old, 'z', source=source))
                self.assertEqual(path.read_bytes(), raw)
        # An anchor over a CRLF and a bare-LF ending still matches, and the span heals to CRLF.
        path = self.write(source='Span.md', raw=b'- apples\r\n- bread\n- butter\r\n- tea\r\n')
        result = self.engine.note_edit(self.request('- apples\n- bread\n- butter', '- fruit\n- dairy', source='Span.md'))
        self.assertEqual(result['status'], 'written')
        self.assertEqual(path.read_bytes(), b'- fruit\r\n- dairy\r\n- tea\r\n')

    def test_a_whole_note_replacement_is_written_as_sent(self):
        # An anchor that is the whole note states the exact bytes wanted; only a partial edit
        # takes the note's line endings.
        path = self.write(source='Whole.md', raw=b'# Title\r\n\r\nbefore\r\n')
        content = self.engine.note_read('Whole.md')['content']
        replacement = '# Title\n\nafter\nsecond\n'
        self.assertEqual(self.engine.note_edit(self.request(content, replacement, source='Whole.md'))['status'],
                         'written')
        self.assertEqual(path.read_bytes(), replacement.encode('utf-8'))

    def test_a_whole_note_anchor_skips_the_line_ending_scan(self):
        # The lookahead scan grows with the square of a long repetitive CRLF note (20,000 equal
        # lines took seconds); the whole note occurs once at 0 in either mode.
        import beyin_v3_notes
        for text in ('same line\r\n' * 20000, '\r\n' * 20000, 'a\r\nb\nc\r', '\r\n'):
            with self.subTest(size=len(text)):
                with patch.object(beyin_v3_notes.re, 'finditer', side_effect=AssertionError('scanned')):
                    self.assertEqual(beyin_v3_notes._anchor_matches(text, text, True), [(0, len(text))])
                    self.assertEqual(beyin_v3_notes._anchor_matches(text, text, False), [(0, len(text))])
        raw = ('- item\r\n' * 20000).encode('utf-8')
        path = self.write(source='Long.md', raw=raw)
        self.assertEqual(self.engine.note_edit(self.request(raw.decode('utf-8'), '# Done\n', source='Long.md'))
                         ['status'], 'written')
        self.assertEqual(path.read_bytes(), b'# Done\n')

    def test_the_matcher_keeps_lf_semantics_over_a_grid(self):
        # 1. A note without CRLF is searched exactly as before (literal, overlapping).
        # 2. A pure CRLF note behaves as its LF form edited with LF old/new, written as CRLF.
        from beyin_v3_notes import _anchor_matches
        lines = ('a', 'b', 'a b', '')
        texts = set()
        for first in lines:
            for second in lines:
                for third in lines:
                    texts.add('\n'.join((first, second, third)) + '\n')
                    texts.add('\n'.join((first, second, third)))
        olds = ('a', 'b', '\n', 'a\n', '\na', 'a\nb', 'b\na', '\n\n', 'a\n\n', 'a b\na', 'b\n', ' b\n')
        checked = 0
        for lf_text in sorted(texts):
            crlf_text = lf_text.replace('\n', '\r\n')
            for old in olds:
                self.assertEqual([start for start, _ in _anchor_matches(lf_text, old, False)], literal(lf_text, old))
                self.assertEqual(_anchor_matches(lf_text, old.replace('\n', '\r\n'), False),
                                 [(start, start + len(old) + old.count('\n'))
                                  for start in literal(lf_text, old.replace('\n', '\r\n'))])
                self.assertEqual(len(_anchor_matches(crlf_text, old, '\r\n' in crlf_text)), len(literal(lf_text, old)))
                checked += 1
        self.assertGreater(checked, 500)
        samples = [('a\nb\na b\n', 'a\nb', 'x\ny'), ('a\nb\na b\n', 'b', 'b\nc'), ('a\na\n', 'a\n', 'z'),
                   ('a b\n\nb\n', '\nb', '\nc'), ('a\n\nb', '\n\n', '\n'), ('a\nb\n', 'a\nb', 'a\nb')]
        for index, (lf_text, old, new) in enumerate(samples):
            occurrences = len(literal(lf_text, old))
            expected = lf_text.replace(old, new, 1) if occurrences == 1 else None
            for crlf in (False, True):
                with self.subTest(text=lf_text, old=old, crlf=crlf):
                    source = 'Grid%d%s.md' % (index, 'C' if crlf else 'L')
                    raw = (lf_text.replace('\n', '\r\n') if crlf else lf_text).encode('utf-8')
                    path = self.write(source=source, raw=raw)
                    if expected is None:
                        with self.assertRaisesRegex(NoteConflict, 'occurs %d times' % occurrences):
                            self.engine.note_edit(self.request(old, new, source=source))
                        self.assertEqual(path.read_bytes(), raw)
                        continue
                    self.engine.note_edit(self.request(old, new, source=source))
                    written = expected.replace('\n', '\r\n') if crlf else expected
                    self.assertEqual(path.read_bytes(), written.encode('utf-8'))

    def test_line_endings_are_read_once_per_request(self):
        # An earlier edit that puts a CRLF pair into an LF note (CRLF in new, or a lone CR joined
        # to an LF) must not switch later edits of the same request to the CRLF matcher.
        # 1. A note without CRLF gives the exact bytes or conflict of the old loop, edit after edit.
        # 2. A pure CRLF note edited with LF old/new behaves as its LF form, written as CRLF.
        backups = self.vault / LOCAL_DIRECTORY / 'backups'

        def check(raw_text, edits, expected):
            source = 'Batch.md'  # One note rewritten per case: each write syncs the vault.
            raw = raw_text.encode('utf-8')
            path = self.write(source=source, raw=raw)
            request = {'source': source, 'expected_sha256': hashlib.sha256(raw).hexdigest(),
                       'edits': [{'old': old, 'new': new} for old, new in edits]}
            with self.subTest(text=raw_text, edits=edits):
                if expected is None:
                    before = sorted(backups.glob('*.json')) if backups.exists() else []
                    with self.assertRaises(NoteConflict):
                        self.engine.note_edit(request)
                    self.assertEqual(path.read_bytes(), raw)
                    self.assertEqual(sorted(backups.glob('*.json')) if backups.exists() else [], before)
                    return
                result = self.engine.note_edit(request)
                self.assertEqual(result['status'], 'unchanged' if expected == raw_text else 'written')
                self.assertEqual(path.read_bytes(), expected.encode('utf-8'))

        def anchors(text):
            # Every 1-3 character piece holding a line break or a CR: unique and repeated ones.
            return sorted({text[i:i + size] for size in (1, 2, 3) for i in range(len(text) - size + 1)
                           if '\n' in text[i:i + size] or '\r' in text[i:i + size]})

        lf_notes = ('a\nb\nc\n', 'x\ry\nz\n', 'a\rb\nc', 'p\nq\r', 'a b\nc\n\nd', 'm\n\rn\no\n', 'k\nk\rk\n')
        firsts = (('c', 'a\r\nb'), ('y', ''), ('b\n', 'b\r\n'), ('q', 'q\r\nr'), ('a', 'A'),
                  ('\r', '\r\n'), ('c', 'c\r\nd'), ('\nz', '\r\nb\nz'))
        cases = writes = conflicts = triggered = 0
        for text in lf_notes:
            self.assertNotIn('\r\n', text)
            for first in firsts:
                after = as_before(text, (first,))
                if after is None:
                    continue
                for old in anchors(after):
                    edits = (first, (old, ('Q', 'R\r\nS')[cases % 2]))
                    expected = as_before(text, edits)
                    cases += 1
                    writes += expected not in (None, text)
                    conflicts += expected is None
                    triggered += '\r\n' in after and '\n' in old
                    check(text, edits, expected)
        # Not vacuous: both outcomes, and many second edits run after a CRLF entered the text.
        self.assertGreater(writes, 150)
        self.assertGreater(conflicts, 20)
        self.assertGreater(triggered, 100)
        check('a\nb\nc\n', (('c', 'a\r\nb'), ('a\nb', 'A')), 'A\na\r\nb\n')
        check('x\ry\nz\n', (('y', ''), ('\nz', 'Q')), 'x\rQ\n')
        lf_forms = ('a\nb\nc\n', 'a\n\nb', 'a b\nb\n', '- x\n- y\n- x\n')
        lf_firsts = (('b', 'b\nc'), ('a\nb', 'z'), ('\n\n', '\n'), ('- y', '- y\n- w'), ('c\n', ''))
        cases = 0
        for text in lf_forms:
            for first in lf_firsts:
                after = as_before(text, (first,))
                if after is None or first[0] == text:
                    continue
                for old in anchors(after):
                    if old == after:
                        continue
                    edits = (first, (old, ('Q', 'R\nS')[cases % 2]))
                    expected = as_before(text, edits)
                    cases += 1
                    check(text.replace('\n', '\r\n'), edits, None if expected is None else expected.replace('\n', '\r\n'))
        self.assertGreater(cases, 40)


if __name__ == '__main__':
    unittest.main()
