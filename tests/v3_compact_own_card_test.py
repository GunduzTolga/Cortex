#!/usr/bin/env python3
"""After a compaction the session gets its own handoff card back, not only the newest one.

The opening shows Last-Session.md from its top; in a vault with parallel sessions the top card is
often another session's, while this session's open step sits further down and is cut. A
SessionStart after compaction adds this session's card, read through the opening's own gated
snapshot, unless the opening already shows it whole; then the copy costs the opening nothing.

From AvenoxBeyin 3.18.0 (#906) and 3.24.0 (#1409, #1420), MIT License, Copyright (c) 2026 Avenox.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import PINNED_CLOCK, isolated_env

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
HOOK = SCRIPTS / 'beyin_v3_hook.py'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

SESSION = 'own-card-session'
SHORT = hashlib.sha256(SESSION.encode()).hexdigest()[:8]
MARKER = 'Sonraki adım: 25. çekimi kol kadrajın dışında kalacak biçimde yeniden işle (işaret otter-own).'
HEADER = "This session's own handoff card"
UNIT = 'Çalışma ölçümü ığdır. '
ROOMY_MARKER = 'Sonraki adım: işaret otter-roomy.'


def last_session(own_first=False, filler=220):
    other = ('## 2026-11-27 01:30 · diğer · Paralel bir oturum bu kartı en son yazdı · aaaaaaaa\n'
             '- Ne: paralel iş. ' + 'Yeni kart için dolgu cümlesi. ' * filler + '\n')
    own = (f'## 2026-11-27 01:05 · video · İkinci bölüm işlendi · {SHORT}\n'
           f'- Ne: video işlendi ve gönderildi.\n- {MARKER}\n')
    cards = own + '\n' + other if own_first else other + '\n' + own
    return '# Son oturum\n\n' + cards + '\n## Önceki oturumlar\n- eski\n'


def roomy_last_session():
    """Own card second, two older cards below it: a roomier budget can share the card away."""
    return ('# Son oturum\n\n'
            '## 2026-11-27 01:30 · diğer · Paralel · aaaaaaaa\n- Ne: ' + UNIT * 20 + '\n\n'
            f'## 2026-11-27 01:05 · video · Kendi · {SHORT}\n- Ne: \n- {ROOMY_MARKER}\n\n'
            '## 2026-11-20 00:00 · eski · Eski 0 · cccccc00\n- ' + UNIT * 40 + '\n\n'
            '## 2026-11-21 01:00 · eski · Eski 1 · cccccc11\n- ' + UNIT * 40 + '\n\n'
            '## Önceki oturumlar\n- eski\n')


def own_handoff_card(*args, **kwargs):
    from beyin_v3_companion import own_handoff_card as find
    return find(*args, **kwargs)


class OwnHandoffCardTest(unittest.TestCase):
    def test_finds_the_session_card_below_the_top(self):
        card = own_handoff_card(last_session(), SHORT)
        self.assertIsNotNone(card)
        self.assertIn(MARKER, card)
        self.assertNotIn('Paralel bir oturum', card)
        self.assertNotIn('Önceki oturumlar', card)

    def test_top_card_is_already_in_the_opening(self):
        self.assertIsNone(own_handoff_card(last_session(own_first=True), SHORT))

    def test_unknown_or_short_session_finds_nothing(self):
        self.assertIsNone(own_handoff_card(last_session(), 'bbbbbbbb'))
        self.assertIsNone(own_handoff_card(last_session(), SHORT[:4]))
        self.assertIsNone(own_handoff_card(last_session(), None))

    def test_a_long_card_is_bounded(self):
        text = last_session().replace(MARKER, MARKER + ' ' + 'x' * 5000)
        card = own_handoff_card(text, SHORT, limit=600)
        self.assertLessEqual(len(card), 700)
        self.assertIn('[truncated: read source]', card)

    def test_a_crlf_note_and_an_undated_or_fenced_heading(self):
        # Windows editors save CRLF; the card is found the same way and keeps its own endings.
        card = own_handoff_card(last_session().replace('\n', '\r\n'), SHORT)
        self.assertIn(MARKER, card)
        self.assertNotIn('Önceki', card)
        # A heading that only ends with the digest but has no date is not a card, and an
        # example card inside a fenced block is no heading at all.
        undated = last_session().replace('## 2026-11-27 01:05 · video', '## video')
        self.assertIsNone(own_handoff_card(undated, SHORT))
        fenced = last_session().replace(f'## 2026-11-27 01:05 · video · İkinci bölüm işlendi · {SHORT}\n',
                                        f'```\n## 2026-11-27 01:05 · örnek · {SHORT}\n```\n')
        self.assertIsNone(own_handoff_card(fenced, SHORT))


class CompactHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-compact-card-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        self.state = root / 'state'
        self.companion = self.vault / '🔮 850-Companion'
        self.companion.mkdir(parents=True)
        self.env = isolated_env(root / 'home')
        # Two openings compared whole carry the `now=` stamp: pinned, or one either side of a minute differs.
        self.env['BEYIN_FAKE_NOW'] = PINNED_CLOCK
        self.write(last_session())

    def write(self, text, newline='\n'):
        (self.companion / 'Last-Session.md').write_text(text, encoding='utf-8', newline=newline)
        from beyin_v3_sync import SyncEngine
        engine = SyncEngine(self.vault, self.state)
        try:
            engine.sync()
        finally:
            engine.store.close()

    def budget(self, chars):
        (self.state / 'companion-context.json').write_text(json.dumps({'schema': 1, 'context_chars': chars}),
                                                          encoding='utf-8', newline='\n')

    def opening(self, source, session=SESSION):
        payload = {'hook_event_name': 'SessionStart', 'session_id': session, 'source': source,
                   'cwd': str(self.vault)}
        result = subprocess.run([sys.executable, str(HOOK), '--vault', str(self.vault), '--state', str(self.state),
                                 '--harness', 'claude'], input=json.dumps(payload), capture_output=True,
                                text=True, encoding='utf-8', env=self.env, check=True, timeout=120)
        return json.loads(result.stdout).get('hookSpecificOutput', {}).get('additionalContext', '')

    def test_compaction_brings_back_the_session_card(self):
        startup = self.opening('startup')
        self.assertNotIn(MARKER, startup)  # the parallel session's long card pushes it out
        text = self.opening('compact')
        self.assertIn(HEADER, text)
        self.assertIn(MARKER, text)
        self.assertEqual(text.count(MARKER), 1)
        self.assertLessEqual(len(text.encode('utf-16-le')) // 2, 10000)

    def test_a_crlf_last_session_brings_back_the_card_too(self):
        self.write(last_session(), newline='\r\n')
        text = self.opening('compact')
        self.assertIn(HEADER, text)
        self.assertIn(MARKER, text)

    def test_a_fresh_start_or_another_session_is_unchanged(self):
        self.assertNotIn(HEADER, self.opening('startup'))
        self.assertNotIn(HEADER, self.opening('resume'))
        self.assertNotIn(HEADER, self.opening('compact', session='another-session'))

    def test_a_private_or_changed_last_session_stays_out(self):
        # The opening never shows a private or changed-since-sync Last-Session.md; the card must not either.
        self.write('---\nvisibility: private\n---\n' + last_session())
        text = self.opening('compact')
        self.assertNotIn(HEADER, text)
        self.assertNotIn(MARKER, text)
        self.write(last_session())
        (self.companion / 'Last-Session.md').write_text(last_session() + '- sonradan eklendi\n',
                                                        encoding='utf-8', newline='\n')
        text = self.opening('compact')
        self.assertNotIn(HEADER, text)
        self.assertNotIn(MARKER, text)

    def test_a_card_the_opening_already_shows_is_not_repeated(self):
        self.write(last_session(filler=2))
        text = self.opening('compact')
        self.assertEqual(text.count(MARKER), 1)
        self.assertNotIn(HEADER, text)

    def test_a_card_the_opening_already_shows_costs_no_opening_room(self):
        # #1409: room held for the copy must come back when the opening shows the card whole,
        # or a later card is cut shorter than in a fresh start.
        third = ('## 2026-11-26 12:00 · eski · Daha eski bir kart · cccccccc\n- '
                 + 'Üçüncü kart cümlesi. ' * 400 + '\n')
        self.write(last_session(filler=2).replace('\n## Önceki oturumlar', '\n' + third + '\n## Önceki oturumlar'))
        startup, compact = self.opening('startup'), self.opening('compact')
        self.assertEqual(compact.count(MARKER), 1)
        self.assertNotIn(HEADER, compact)
        self.assertEqual(compact, startup)

    def test_a_roomier_opening_over_the_client_measure_keeps_the_copy(self):
        # #1420: a roomier opening over Claude Code's UTF-16 measure is drawn again smaller,
        # which can cut the card; the copy then stays, or the session loses its open step.
        self.budget(9500)
        own = f'## 2026-11-27 01:05 · video · İkinci bölüm işlendi · {SHORT}\n- {MARKER}\n'
        for filler in (380, 430, 480):
            with self.subTest(filler=filler):
                other = ('## 2026-11-27 01:30 · diğer · Paralel bir oturum bu kartı en son yazdı · aaaaaaaa\n'
                         '- Ne: paralel iş. ' + ('Dolgu ' + '\U0001F3AC' * 8 + '. ') * filler + '\n')
                self.write('# Son oturum\n\n' + other + '\n' + own + '\n## Önceki oturumlar\n- eski\n')
                text = self.opening('compact')
                self.assertEqual(text.count(MARKER), 1)
                self.assertLessEqual(len(text.encode('utf-16-le')) // 2, 10000)

    def test_the_card_shows_once_at_every_opening_size(self):
        # #1420: with long rules sharing the room, the card shows exactly once at every size: as
        # the copy while the opening cuts it, in the opening once it fits, never both or neither.
        (self.companion / 'Kurallar.md').write_text(
            '# Kurallar\n\n' + ''.join(f'- Kural {k}: {UNIT.strip()}\n' for k in range(120)),
            encoding='utf-8', newline='\n')
        self.write(roomy_last_session())
        for chars in range(2000, 6001, 97):
            with self.subTest(chars=chars):
                self.budget(chars)
                text = self.opening('compact')
                self.assertEqual(text.count(ROOMY_MARKER), 1, re.sub(r'\s+', ' ', text)[:300])

    def test_a_notice_that_cuts_the_opening_tail_keeps_the_copy(self):
        # Session notices come before the opening, and the opening limit cuts the joined text's
        # tail. The copy is dropped only when the card survives that cut too; in a small opening
        # the card is its last part and a scheduled-check notice is longer than the room left.
        notice = {'text': 'Beyin zamanlanmis denetim: ' + 'kontrol gerekiyor ' * 14}
        for filler, chars in ((12, 1300), (18, 1500), (24, 1650), (30, 1850)):
            with self.subTest(filler=filler, chars=chars):
                self.budget(chars)
                self.write(last_session(filler=filler))
                (self.state / 'scheduled-notice.json').write_text(json.dumps(notice), encoding='utf-8')
                text = self.opening('compact')
                self.assertIn('Zamanlanmis denetim', text)
                self.assertEqual(text.count(MARKER), 1)


if __name__ == '__main__':
    unittest.main()
