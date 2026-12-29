"""A file a person edits on Windows may start with a UTF-8 byte-order mark: Notepad and Windows
PowerShell 5.1 (`Set-Content -Encoding UTF8`, `Out-File -Encoding utf8`) write one. Every reader
of such a file takes it as written; a strict `utf-8` decode left the BOM in the text, so JSON did
not parse, a frontmatter `---` or a `## Active Threads` heading on the first line was not seen.

From AvenoxBeyin 3.12.0 (#431), 3.21.0 (#1196), 3.22.0 (#1282, #1316, #1321, #1327) and 3.24.0
(#1412, #1418, #1419), MIT License, Copyright (c) 2026 Avenox. Adapted to Cortex's readers.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from v3_package_helpers import inherited_env, install, isolated_env, run_python

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
INSTALLER = ROOT / 'scripts/install_v3.py'
CLI_PATH = ROOT / 'scripts/beyin_v3.py'
BOM = b'\xef\xbb\xbf'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def with_bom(path):
    path.write_bytes(BOM + path.read_bytes())


class ThreadsOpeningTest(unittest.TestCase):
    """#1412/#1419: the active heading on a BOM's line is the active section, closed threads stay out."""

    def setUp(self):
        import beyin_v3_companion
        self.companion = beyin_v3_companion

    def test_active_heading_after_a_bom_bounds_the_opening(self):
        for newline in ('\n', '\r\n'):
            with self.subTest(newline=newline):
                text = newline.join(('﻿## Active Threads', '### Açık iş', '- adım', '',
                                     '## Closed Threads', '### Eski iş', '- bitti', ''))
                closed = text.index('## Closed Threads')
                excerpt = self.companion.excerpt('Threads.md', text)
                self.assertEqual(excerpt, text[1:closed])
                self.assertNotIn('Eski iş', excerpt)

    def test_turkish_headings_and_fenced_examples_after_a_bom(self):
        text = ('﻿## Açık konular\n### Şimdiki\n```md\n## Kapanan\n```\n- devam\n'
                '## Kapanan konular\n### ESKI\n')
        excerpt = self.companion.excerpt('Threads.md', text)
        self.assertTrue(excerpt.startswith('## Açık konular'), excerpt)
        self.assertIn('- devam', excerpt)
        self.assertNotIn('ESKI', excerpt)

    def test_a_bom_is_no_heading_prefix_elsewhere(self):
        # Only the file's first character is a byte-order mark; one further down is text.
        text = '# Threads\n﻿## Active Threads\n### A\n## Closed Threads\n### B\n'
        self.assertEqual(self.companion.excerpt('Threads.md', text), text)


class HookFilesTest(unittest.TestCase):
    """#1418 and 3.21: hook and client settings files with a BOM are read, merged and kept."""

    def test_v2_renderers_merge_a_bom_file_and_write_it_without_one(self):
        codex = load('bom_render_codex', SCRIPTS / 'render_codex_hooks.py')
        antigravity = load('bom_render_antigravity', SCRIPTS / 'render_antigravity_hooks.py')
        with tempfile.TemporaryDirectory(prefix='v3-bom-render-') as temporary:
            vault = Path(temporary)
            adapter = vault / '.claude/scripts/antigravity_hooks.py'
            adapter.parent.mkdir(parents=True)
            adapter.touch()
            for module, folder in ((antigravity, '.agents'), (codex, '.codex')):
                with self.subTest(folder=folder):
                    destination = vault / folder / 'hooks.json'
                    destination.parent.mkdir()
                    destination.write_bytes(BOM + json.dumps({'user-key': {'keep': True}}).encode('utf-8'))
                    module.write(vault, 'posix')
                    raw = destination.read_bytes()
                    self.assertFalse(raw.startswith(BOM))
                    self.assertEqual(json.loads(raw.decode('utf-8'))['user-key'], {'keep': True})

    def test_reinstall_reads_every_client_settings_file_with_a_bom(self):
        with tempfile.TemporaryDirectory(prefix='v3-bom-install-') as temporary:
            root = Path(temporary)
            vault, state = root / 'vault', root / 'state'
            vault.mkdir()
            env = isolated_env(root / 'home')
            first = install(vault, state, env)
            self.assertEqual(first.returncode, 0, first.stderr)
            json_files = ('.claude/settings.local.json', '.claude/settings.json', '.codex/hooks.json',
                          '.agents/hooks.json', '.gemini/settings.json', '.qwen/settings.json')
            (vault / '.claude/settings.json').write_text('{"permissions": {"allow": []}}\n', encoding='utf-8')
            for name in json_files:
                path = vault / name
                data = json.loads(path.read_text(encoding='utf-8'))
                data['person-key'] = name
                path.write_bytes(BOM + json.dumps(data, indent=2).encode('utf-8'))
            config = vault / '.codex/config.toml'
            with_bom(config)
            again = install(vault, state, env)
            self.assertEqual(again.returncode, 0, again.stderr)
            for name in json_files:
                with self.subTest(name=name):
                    self.assertEqual(json.loads((vault / name).read_bytes())['person-key'], name)
            # The [features] table on the BOM's line is found, not written a second time.
            self.assertEqual(config.read_text(encoding='utf-8-sig').count('[features]'), 1)


class InstalledSettingsTest(unittest.TestCase):
    """3.21: the runtime pin and the hook files of an installed vault are read with a BOM."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='v3-bom-installed-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vault, self.state = self.root / 'vault', self.root / 'state'
        self.vault.mkdir()
        self.env = isolated_env(self.root / 'home')
        installed = install(self.vault, self.state, self.env)
        self.assertEqual(installed.returncode, 0, installed.stderr)

    def doctor(self, vault=None):
        vault = vault or self.vault
        done = run_python(vault / 'beyin.py', ['doctor'], vault, self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_runtime_pin_with_a_bom_is_read_by_every_command(self):
        with_bom(self.vault / '.beyin-runtime.json')
        report = self.doctor()
        self.assertEqual(report['state_location']['pin_status'], 'present')
        self.assertEqual(report['state_location']['pinned_state'], str(self.state.resolve()))

    def test_moved_vault_with_a_bom_hook_file_is_reported_stale_and_reconciled(self):
        moved = self.root / 'Moved Bom Vault'
        shutil.move(str(self.vault), str(moved))
        settings = moved / '.claude/settings.local.json'
        with_bom(settings)
        with_bom(moved / '.beyin-runtime.json')
        before = self.doctor(moved)['hook_paths']
        self.assertEqual(before['status'], 'stale')
        self.assertFalse(any(item.get('reason') == 'unreadable' for item in before.get('stale', [])), before)
        # Without --state the installer takes the state from the pin, BOM and all.
        done = subprocess.run([sys.executable, str(INSTALLER), '--vault', str(moved), '--reconcile-hooks'],
                              env=self.env, capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result['status'], 'reconciled')
        self.assertIn('.claude/settings.local.json', [entry['file'] for entry in result['files']])
        after = self.doctor(moved)['hook_paths']
        self.assertFalse(any(item.get('file') == '.claude/settings.local.json' for item in after.get('stale', [])),
                         after)

    def test_claude_md_import_after_a_bom_stays_an_import(self):
        # #1316: `@AGENTS.md` on a BOM's line still loads AGENTS.md; no second block is added.
        claude = self.vault / 'CLAUDE.md'
        claude.write_bytes(BOM + b'@AGENTS.md\r\n')
        again = install(self.vault, self.state, self.env)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn('<!-- beyin-v3:start -->', claude.read_text(encoding='utf-8'))


class SettingsFilesTest(unittest.TestCase):
    """#1321, #1327 and the machine-local settings beside the runtime state."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='v3-bom-settings-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vault, self.state = self.root / 'vault', self.root / 'state'
        self.vault.mkdir()
        self.state.mkdir()

    def test_exclusions_file_with_a_bom(self):
        import beyin_v3_exclusions as exclusions
        path = self.vault / '.beyin-exclusions.json'
        path.write_bytes(BOM + b'{"excluded_components": ["skills"]}')
        self.assertEqual(exclusions.read_exclusions(self.vault), ['skills'])
        # A cut-off BOM is no BOM: the file is still refused, and left as it is.
        for payload in (b'\xef', b'\xef\xbb'):
            with self.subTest(payload=payload):
                path.write_bytes(payload)
                with self.assertRaises(ValueError):
                    exclusions.read_exclusions(self.vault)
                self.assertEqual(path.read_bytes(), payload)

    def test_state_settings_files_with_a_bom(self):
        import beyin_v3_companion as companion
        import beyin_v3_dedupe as dedupe
        import beyin_v3_hygiene as hygiene
        import beyin_v3_parallel as parallel
        cases = (
            ('companion-limits.json', {'schema': 1, 'Last-Session.md': 4000},
             lambda: companion.read_limits(self.state), lambda read: read[0]['Last-Session.md'] == 4000),
            (companion.CONTEXT_FILE, {'schema': 1, 'context_chars': 9000},
             lambda: companion.read_context(self.state), lambda read: read[0] == {'context_chars': 9000}),
            (dedupe.SETTINGS_FILE, {'schema': 1, 'enabled': True},
             lambda: dedupe.read_settings(self.state), lambda read: read[0] is True),
            (hygiene.SETTINGS_FILE, dict(hygiene.SETTINGS_DEFAULTS, schema=1),
             lambda: hygiene.read_settings(self.state), lambda read: True),
            (hygiene.INBOX_SETTINGS_FILE, dict(hygiene.INBOX_DEFAULTS, schema=1),
             lambda: hygiene.read_inbox_settings(self.state), lambda read: True),
            (parallel.SETTINGS_FILE, {'schema': 1, 'enabled': True},
             lambda: parallel.read_settings(self.state), lambda read: read[0] is True),
        )
        for name, value, read, expected in cases:
            with self.subTest(name=name):
                (self.state / name).write_bytes(BOM + json.dumps(value).encode('utf-8'))
                result = read()
                self.assertTrue(result[1], result)
                self.assertTrue(expected(result), result)
                (self.state / name).write_bytes(BOM + b'{broken')
                self.assertFalse(read()[1])

    def test_dedupe_session_ledger_with_a_bom(self):
        import beyin_v3_dedupe as dedupe
        dedupe.save_settings(self.state, True)
        record = {'id': 'bom-note', 'source_sha256': 'a' * 64, 'text': 'x' * 40, 'source': 'knowledge/bom-note.md'}
        receipt = '\nLatest receipt (receipts/bom.md):\nbody'
        dedupe.record_delivered(self.state, 'claude', 'bom-session', [record], receipt=receipt)
        ledger = dedupe._session_file(self.state, 'claude', 'bom-session')
        with_bom(ledger)
        self.assertEqual(dedupe.filter_novel(self.state, 'claude', 'bom-session', [record]), ([], [record]))
        self.assertTrue(dedupe.receipt_delivered(self.state, 'claude', 'bom-session', receipt))


class NoteFrontmatterTest(unittest.TestCase):
    """#1282 (hygiene), 3.21 (triage, knowledge freshness): frontmatter after a BOM is frontmatter."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='v3-bom-notes-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vault, self.state = self.root / 'vault', self.root / 'state'
        self.vault.mkdir()
        self.state.mkdir()
        import beyin_v3_hygiene
        self.hygiene = beyin_v3_hygiene

    def test_word_cap_skips_the_frontmatter_after_a_bom(self):
        hygiene = self.hygiene
        folder = self.vault / 'Makaleler'
        folder.mkdir()
        under = folder / 'under-bom.md'
        under.write_text('---\r\ntitle: Bom Not\r\nstatus: active\r\n---\r\n' + 'kelime ' * 498,
                         encoding='utf-8-sig', newline='')
        over = folder / 'over-bom.md'
        over.write_text('---\ntitle: Bom Uzun\nstatus: active\n---\n' + 'kelime ' * 505, encoding='utf-8-sig',
                        newline='')
        self.assertEqual(hygiene.file_over_cap(self.vault, under, cap=500), (498, False))
        self.assertEqual(hygiene.file_over_cap(self.vault, over, cap=500), (505, True))
        self.assertEqual(hygiene.cap_scan(self.vault, cap=500)['over'], [{'file': 'Makaleler/over-bom.md', 'words': 505}])
        self.assertEqual(hygiene._words('﻿---\nstatus: active\n---\nbir iki'), 2)
        self.assertEqual(hygiene._words('﻿'), 0)
        self.assertEqual(hygiene._front_values('﻿---\ncreated: 2020-01-01\n---\nbody', ('created',)),
                         {'created': '2020-01-01'})

    def test_deeply_nested_json_frontmatter_is_ignored(self):
        # Read through a BOM, such a header reaches the JSON parser: one note must not end the report.
        header = '{"durum": ' + '[' * 20000 + ']' * 20000 + '}'
        for prefix in ('', '﻿'):
            with self.subTest(bom=bool(prefix)):
                text = f'{prefix}---\n{header}\n---\ngövde\n'
                self.assertEqual(self.hygiene._front_values(text, ('durum', 'status')), {})

    def test_closed_tasks_and_inbox_read_the_frontmatter_after_a_bom(self):
        hygiene = self.hygiene
        now = time.time()
        tasks = self.vault / 'tasks'
        tasks.mkdir()
        done = tasks / 'done.md'
        done.write_text('---\r\nstatus: done\r\n---\r\nBitti.\r\n', encoding='utf-8-sig', newline='')
        os.utime(done, (now - 40 * 86400, now - 40 * 86400))
        self.assertEqual([row['source'] for row in hygiene.closed_tasks(self.vault, now=now)['closed']],
                         ['tasks/done.md'])
        inbox = self.vault / 'Inbox'
        inbox.mkdir()
        created = time.strftime('%Y-%m-%d', time.localtime(now - 20 * 86400))
        (inbox / 'islendi.md').write_text('---\r\ntur: yakala\r\ndurum: islendi\r\ncreated: ' + created +
                                          '\r\n---\r\n# islendi\r\n', encoding='utf-8-sig', newline='')
        (inbox / 'bekleyen.md').write_text('---\r\ncreated: ' + created + '\r\n---\r\n# bekleyen\r\n',
                                           encoding='utf-8-sig', newline='')
        rows = {row['folder']: row for row in hygiene.inbox_report(self.vault, now=now)['folders']}
        self.assertEqual((rows['Inbox']['notes'], rows['Inbox']['oldest_days']), (1, 20))

    def test_triage_reads_task_frontmatter_after_a_bom(self):
        import beyin_v3_triage as triage
        tasks = self.vault / 'tasks'
        tasks.mkdir()
        (tasks / 'done.md').write_text('﻿---\n{"id": "done", "kind": "task", "status": "done"}\n---\nBitti.\n',
                                       encoding='utf-8')
        (tasks / 'old.md').write_text('﻿---\ntitle: Eski BOM Gorevi\nstatus: open\nupdated_at: 2026-09-17\n'
                                      '---\nIs.\n', encoding='utf-8')
        now = time.mktime((2026, 10, 15, 12, 0, 0, 0, 0, -1))
        report = triage.scan_stale_tasks(self.vault, now, stale_days=14)
        self.assertEqual((report['open_count'], report['undated_count']), (1, 0))
        self.assertEqual([task['title'] for task in report['stale_tasks']], ['Eski BOM Gorevi'])

    def test_knowledge_freshness_reads_the_frontmatter_after_a_bom(self):
        from datetime import datetime, timezone
        from beyin_v3_projections import knowledge_freshness
        from beyin_v3_sync import SyncEngine
        engine = SyncEngine(self.vault, self.state)
        now = datetime(2026, 9, 25, 12, tzinfo=timezone.utc).timestamp()
        concepts = self.vault / 'knowledge/concepts'
        concepts.mkdir(parents=True)
        (concepts / 'wal.md').write_text('﻿---\nupdated: 2026-06-01\n---\nx\n', encoding='utf-8')
        (concepts / 'view.md').write_text('﻿---\n{"generated": true}\n---\n# Görünüm\n', encoding='utf-8')
        for note in concepts.iterdir():
            os.utime(note, (now, now))  # a fresh checkout
        with engine.store._connect() as db:
            freshness = knowledge_freshness(self.vault, db, now=now)
        self.assertEqual(freshness['latest_source'], 'knowledge/concepts/wal.md')
        self.assertGreaterEqual(freshness['days_ago'], 115)


if __name__ == '__main__':
    unittest.main()
