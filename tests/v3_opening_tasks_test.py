"""The opening says which task is due: overdue and today's tasks first, each with its name, date and next step.

It listed the newest five active records by their text alone, so a task three weeks overdue could stay
out behind plain notes and one that was there did not say when it was due.

Adapted from AvenoxBeyin 3.35.0 (#2050, #2058) and 3.37.0, MIT License, Copyright (c) 2026 Avenox.
"""
from datetime import date, timedelta
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3  # noqa: E402
import beyin_v3_companion as companion  # noqa: E402
from beyin_v3_preferences import save  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402


def day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


class OpeningTasksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-opening-tasks-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        self.vault.mkdir()
        self.engine = SyncEngine(self.vault, self.state)
        for number in range(8):
            self.write(f'notes/n{number}.md', f'status: active\nupdated_at: {day(-number)}', f'Sıradan not {number}.')

    def write(self, source, header, body):
        path = self.vault / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'---\n{header}\n---\n{body}\n', encoding='utf-8')

    def task(self, name, due, status='active', extra='', body='Yapılacaklar listesi.'):
        self.write(f'tasks/{name}.md', f'id: {name}\nkind: task\ntitle: Görev {name}\nstatus: {status}\n'
                                       f'due_at: {due or ""}\nupdated_at: 2026-01-01\n{extra}', body)

    def opening(self):
        self.engine.sync()
        text = companion.bootstrap(self.engine.store, 'claude', '', 5000) if hasattr(companion, 'bootstrap') else self.hook()
        return text, re.findall(r'\[Related source: ([^\]]+)\]', text)

    def hook(self):
        import json
        import os
        import subprocess
        env = {key: value for key, value in os.environ.items() if not key.startswith('BEYIN')}
        run = subprocess.run([sys.executable, str(ROOT / 'template/.claude/scripts/beyin_v3_hook.py'), '--vault', str(self.vault),
                              '--state', str(self.state), '--harness', 'claude'], capture_output=True, text=True, encoding='utf-8',
                             input=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's1', 'source': 'startup'}),
                             env=dict(env, BEYIN_V3_NO_SPAWN='1', BEYIN_UPDATES_OFF='1', PYTHONIOENCODING='utf-8'), timeout=120)
        return json.loads(run.stdout)['hookSpecificOutput']['additionalContext']

    def test_the_longest_overdue_task_comes_first_then_today_and_back_in_time(self):
        for name, due in (('dun', day(-1)), ('bugun', day(0)), ('eski', day(-40)), ('gelecek', day(9)), ('gunsuz', None)):
            self.task(name, due)
        text, sources = self.opening()
        self.assertEqual(sources[:3], ['tasks/eski.md', 'tasks/bugun.md', 'tasks/dun.md'])
        self.assertIn(f'Task: Görev eski · due {day(-40)}\n', text)

    def test_the_line_holds_the_name_the_date_and_the_next_step(self):
        self.task('vergi', day(0), extra='next_action: "Muhasebeciyi\\nara"')
        self.assertIn(f'Task: Görev vergi · due {day(0)} · next: Muhasebeciyi ara\nYapılacaklar listesi.', self.opening()[0])

    def test_a_date_written_day_first_and_a_turkish_status_count(self):
        due = date.today() - timedelta(days=2)
        self.task('gunce', due.strftime('%d.%m.%Y'), status='bekliyor')
        self.task('acik', day(-1), status='açık')
        text, sources = self.opening()
        self.assertEqual(sources[:2], ['tasks/gunce.md', 'tasks/acik.md'])
        self.assertIn(f'due {due.isoformat()}', text)

    def test_a_finished_a_private_and_a_retired_task_stay_out(self):
        self.task('bitti', day(-3), status='done')
        self.task('kapandi', day(-3), status='kapandı')
        self.task('ozel', day(-3), extra='özel: true')
        self.task('engelli', day(-3), status='blocked')
        self.task('eskisi', day(-3))
        self.task('yenisi', day(-2), extra='supersedes: eskisi')
        _text, sources = self.opening()
        self.assertEqual([one for one in sources if one.startswith('tasks/')], ['tasks/yenisi.md'])

    def test_plain_notes_read_as_before(self):
        text, sources = self.opening()
        self.assertEqual(sources[:2], ['notes/n0.md', 'notes/n1.md'])
        self.assertNotIn('Task:', text)

    def test_a_title_the_body_opens_with_is_not_said_twice_and_a_secret_is_masked(self):
        save(self.vault, {'secret_filter': True})
        self.task('fatura', day(0), extra='next_action: "Portal şifre: Kx7mQ2vLp9 ile gir"', body='# Görev fatura\n\nÖde.')
        text = self.opening()[0]
        self.assertIn(f'Task: due {day(0)} · next: Portal [REDACTED] ile gir\n# Görev fatura', text)
        self.assertNotIn('Kx7mQ2vLp9', text)


class DueOrderTest(unittest.TestCase):
    def test_only_an_open_task_with_a_day_that_has_come_is_due(self):
        for record, due in (({'kind': 'task', 'status': 'active', 'due_at': '2026-12-25'}, True), ({'kind': 'task', 'status': 'active', 'due_at': '2026-12-26T09:00'}, True),
                            ({'kind': 'task', 'status': 'active', 'due_at': '2026-12-27'}, False), ({'kind': 'task', 'status': 'done', 'due_at': '2026-12-25'}, False),
                            ({'kind': 'note', 'status': 'active', 'due_at': '2026-12-25'}, False), ({'kind': 'task', 'status': 'active', 'due_at': 'yarın'}, False),
                            ({'kind': 'task', 'status': 'active', 'due_at': None}, False), ({'kind': 'task', 'status': 'inbox', 'due_at': '2026-12-01'}, True)):
            self.assertIs(beyin_v3.is_due_task(record, date(2026, 12, 26)), due, record)


if __name__ == '__main__':
    unittest.main()
