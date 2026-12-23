"""Fenced Markdown examples in companion notes are examples, not live headings or rules.

A sample `## Closed Threads` inside a code block cut the live open threads short; a suffixed
run (```not-a-close) inside a fence was taken as its closer, so the real closer opened a new
fence and the rules after it disappeared from the opening.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(ROOT / 'template/.claude/scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import beyin_v3_companion as companion

CASES = (('```markdown', '```not-a-close', '```'), ('~~~markdown', '~~~ not-a-close', '~~~'),
         ('````markdown', '```', '`````'), ('```markdown', '~~~', '```'),
         ('   ```markdown', '   ``` not-a-close', '   ``` \t'))


class ThreadsExcerptFenceTest(unittest.TestCase):
    def test_fenced_closed_heading_does_not_cut_open_threads(self):
        for newline in ('\n', '\r\n'):
            for opener, false_close, closer in CASES:
                with self.subTest(newline=newline, opener=opener, false_close=false_close):
                    text = newline.join(('# Threads', '## Active Threads', '### Current', opener, false_close,
                                         '## Closed Threads', '### Example', closer, '### LIVE_LATER',
                                         '## Closed Threads', '### OLD_CLOSED', ''))
                    excerpt = companion.excerpt('Threads.md', text)
                    self.assertTrue(excerpt.startswith('## Active Threads'), excerpt)
                    self.assertIn('### LIVE_LATER', excerpt)
                    self.assertNotIn('OLD_CLOSED', excerpt)

    def test_fenced_active_heading_is_not_the_live_section(self):
        text = '# Threads\n```md\n## Active Threads\n### EXAMPLE_ONLY\n```\n## Active Threads\n### Real\n'
        excerpt = companion.excerpt('Threads.md', text)
        self.assertEqual(excerpt, '## Active Threads\n### Real\n')

    def test_unclosed_example_keeps_the_rest_of_the_section(self):
        text = '## Active Threads\n### Current\n```md\n## Closed Threads\n### STILL_EXAMPLE\n'
        self.assertEqual(companion.excerpt('Threads.md', text), text)

    def test_unfenced_closed_heading_still_ends_the_section(self):
        text = '## Active Threads\n### Open\n```inline```\n## Closed Threads\n### OLD_CLOSED\n'
        self.assertEqual(companion.excerpt('Threads.md', text), '## Active Threads\n### Open\n```inline```\n')


class RuleStartsFenceTest(unittest.TestCase):
    def test_a_suffixed_run_does_not_close_the_fence(self):
        for opener, false_close, closer in CASES:
            with self.subTest(opener=opener, false_close=false_close):
                text = '\n'.join(('- one', opener, false_close, '- example', closer, '- two', ''))
                starts = companion.rule_starts(text)
                self.assertEqual([text[start:].split('\n', 1)[0] for start in starts], ['- one', '- two'])

    def test_an_inline_backtick_run_does_not_open_a_fence(self):
        text = '- one\n```inline```\n- two\n'
        self.assertEqual(len(companion.rule_starts(text)), 2)


class JournalAndHandoffFenceTest(unittest.TestCase):
    """From AvenoxBeyin 3.27.0, MIT License, Copyright (c) 2026 Avenox: a date heading in an example took
    the place of the newest Journal entry, and a sample `## Previous sessions` cut the last card short."""

    def test_journal_examples_neither_win_the_date_nor_split_the_entry(self):
        for opener, false_close, closer in CASES:
            with self.subTest(opener=opener, false_close=false_close):
                example = f'{opener}\n{false_close}\n## 2099-01-01\nExample.\n{closer}\n'
                current = '## 2026-11-10\nCurrent.\n' + example + 'Still current.\n'
                older = '## 2026-11-09\nOlder.\n' + example
                for entries in (current + older, older + current):
                    self.assertEqual(companion.excerpt('Journal.md', '\ufeff' + entries), current)

    def test_handoff_keeps_its_tail_and_only_the_real_archive_pointer(self):
        for title in ('## Previous sessions', '## Önceki oturumlar'):
            with self.subTest(title=title):
                example = f'```markdown\n{title}\nArchive: sample.md\n```\n'
                current = '## 2026-11-10\nCurrent.\n' + example + 'Next: review.\n'
                history = title + '\n' + example + 'Archive: real.md\n## 2026-11-09\nOlder.\n'
                self.assertEqual(companion.excerpt('Last-Session.md', '\ufeff' + current + history),
                                 current + title + '\nArchive: real.md\n')

    def test_a_line_break_inside_a_line_neither_opens_a_fence_nor_an_entry(self):
        for separator in ('\u2028', '\x0c', '\r'):
            with self.subTest(separator=separator):
                current = f'## 2026-11-10\nNote{separator}## 2099-01-01\nCurrent.\n'
                self.assertEqual(companion.excerpt('Journal.md', current), current)
                card = f'## 2026-11-10\nNote{separator}## Previous\nNext: review.\n'
                self.assertEqual(companion.excerpt('Last-Session.md', card), card)
                old = '## 2026-11-09\nExample' + separator + '```md\n'
                new = '## 2026-11-10\nCurrent.\n'
                self.assertEqual(companion.excerpt('Journal.md', old + new), new)
                history = '## Previous sessions\n## 2026-11-08\nOld.\n'
                self.assertEqual(companion.excerpt('Last-Session.md', old + history), old)


class HeadinglessJournalTest(unittest.TestCase):
    def test_a_fenced_date_does_not_make_the_opening_show_the_oldest_end(self):
        from beyin_v3_sync import SyncEngine
        with tempfile.TemporaryDirectory(prefix='v3-journal-fence-') as temp:
            vault, state = Path(temp).resolve() / 'vault', Path(temp).resolve() / 'state'
            folder = vault / '🔮 850-Companion'
            folder.mkdir(parents=True)
            (folder / 'Journal.md').write_text(
                '# Journal\n~~~md\n## 2099-01-01\nEXAMPLE_ENTRY\n~~~\n' + 'history\n' * 1100 + 'LIVE_ENTRY\n',
                encoding='utf-8')
            engine = SyncEngine(vault, state)
            engine.sync()
            text = companion.context(engine.store, 5000, '0' * 24, 'claude')
            self.assertIn('LIVE_ENTRY', text)
            self.assertNotIn('EXAMPLE_ENTRY', text)


class TriageLastSessionFenceTest(unittest.TestCase):
    def test_triage_reads_the_date_of_a_real_card(self):
        import beyin_v3_triage as triage
        with tempfile.TemporaryDirectory(prefix='v3-triage-fence-') as temp:
            vault = Path(temp).resolve()
            folder = vault / '🔮 850-Companion'
            folder.mkdir()
            (folder / 'Last-Session.md').write_text(
                '# Son oturum\n```md\n## 2099-01-01 10:00 · örnek\n```\n## 2026-12-20 10:00 · Ofis\nmetin\n',
                encoding='utf-8')
            self.assertEqual(triage.scan_companion(vault)['last_session'], '2026-12-20 10:00')


if __name__ == '__main__':
    unittest.main()
