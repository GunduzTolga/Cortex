#!/usr/bin/env python3
"""A private note the sync cannot read keeps its receipts out of the opening; synthetic local fixtures only.

The receipt gate decides from the indexed record. A sync that cannot read or parse a source
drops its record, so without a stored trace the gate read "no record" as "not private" and the
receipt's summary reached the SessionStart opening and the global bridge. Real install, real
database rows.

From AvenoxBeyin 3.13.0, MIT License, Copyright (c) 2026 Avenox.
"""
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import inherited_env, install

# Reads the real database the way the SessionStart hook does: read-only, without a sync first.
RECEIPT_READER = '''import json, sqlite3, sys
from pathlib import Path
vault, state = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(vault / '.claude/scripts'))
from beyin_v3_projections import latest_receipts, recent_receipts
db = sqlite3.connect((state / 'memory.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)
try:
    latest = next((event['summary'] for _, event in latest_receipts(db, vault)), None)
    recap = {item['source']: [item['refs'], item.get('refs_withheld')] for item in recent_receipts(db, vault=vault)['items']}
finally:
    db.close()
print(json.dumps({'latest': latest, 'recap': recap}))
'''

PRIVATE_NOTE = '---\nvisibility: private\n---\nGizli not.\n'
# visibility stays in place; only an unrelated field is malformed.
BROKEN_NOTE = '---\nvisibility: private\ninvalid: [\n---\nGizli not.\n'
PRIVATE_RECEIPT = 'receipts/' + hashlib.sha256(b'synthetic-private').hexdigest() + '.md'


class ReceiptGateFixture(unittest.TestCase):
    GENERAL, PRIVATE = 'Zirkongenel karar kaydi.', 'Zirkongizli ayrinti kaydi.'
    SOURCE = 'notlar/gizli.md'
    GENERAL_SOURCE = 'notlar/genel.md'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='beyin-unreadable-refs-')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.vault, self.state, home = root / 'vault', root / 'state', root / 'home'
        self.vault.mkdir()
        home.mkdir()
        self.env = inherited_env(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / 'appdata'),
                                 LOCALAPPDATA=str(home / 'localappdata'), BEYIN_V3_NO_SPAWN='1',
                                 PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        for relative, text in ((self.GENERAL_SOURCE, 'Genel not.\n'), (self.SOURCE, PRIVATE_NOTE)):
            path = self.vault / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode('utf-8'))
        installed = install(self.vault, self.state, self.env)
        self.assertEqual(installed.returncode, 0, installed.stderr)

    def beyin(self, *arguments):
        done = subprocess.run([sys.executable, str(self.vault / 'beyin.py'), *arguments, '--json'], cwd=self.vault,
                              env=self.env, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', errors='replace'))
        return json.loads(done.stdout.decode('utf-8'))

    def rows(self, query):
        db = sqlite3.connect(str(self.state / 'memory.sqlite3'))
        try:
            return [row[0] for row in db.execute(query)]
        finally:
            db.close()

    def unsynced(self):
        done = subprocess.run([sys.executable, '-c', RECEIPT_READER, str(self.vault), str(self.state)],
                              cwd=self.vault, env=self.env, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', errors='replace'))
        return json.loads(done.stdout.decode('utf-8'))

    def session_start(self):
        done = subprocess.run([sys.executable, str(self.vault / '.claude/scripts/beyin_v3_hook.py'), '--vault', str(self.vault),
                               '--state', str(self.state), '--harness', 'claude'], cwd=self.vault, env=self.env,
                              input=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 'synthetic-unreadable',
                                                'prompt': 'Zirkon kayitlari'}).encode('utf-8'),
                              capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', errors='replace'))
        return done.stdout.decode('utf-8')

    def write_receipts(self):
        # The private receipt is the newest one, so only the gate keeps it out of a session.
        self.beyin('receipt', '--event-id', 'synthetic-general', '--summary', self.GENERAL, '--ref', self.GENERAL_SOURCE)
        self.beyin('receipt', '--event-id', 'synthetic-private', '--summary', self.PRIVATE, '--ref', self.SOURCE)

    def assert_withheld(self, reason, opening=True):
        reader = self.unsynced()
        self.assertEqual(reader['latest'], self.GENERAL, reason)
        self.assertEqual(reader['recap'][PRIVATE_RECEIPT], [[], {'private': 1, 'missing': 0}], reason)
        if opening:
            text = self.session_start()
            self.assertNotIn(self.PRIVATE, text, reason)
            self.assertNotIn('gizli.md', text, reason)

    def unreadable_row(self):
        return self.rows("SELECT value FROM metadata WHERE key='index_unreadable_sources'")


class UnreadablePrivateRefTest(ReceiptGateFixture):
    def test_a_private_note_with_broken_metadata_keeps_its_receipt_withheld(self):
        self.beyin('sync')
        self.write_receipts()
        self.assertEqual(self.rows(f"SELECT source FROM markdown_sources WHERE source='{self.SOURCE}'"), [self.SOURCE])
        self.assert_withheld('the indexed private record withholds its receipt')

        # Broken metadata: sync drops the record but stores the source in the same transaction.
        (self.vault / self.SOURCE).write_bytes(BROKEN_NOTE.encode('utf-8'))
        sync = self.beyin('sync')
        self.assertEqual(sync['status'], 'degraded')
        self.assertIn(self.SOURCE, [warning['source'] for warning in sync['warnings']])
        self.assertEqual(self.rows(f"SELECT source FROM markdown_sources WHERE source='{self.SOURCE}'"), [])
        self.assert_withheld('a source the sync could not parse has unknown visibility: withheld')
        self.assertEqual(self.unreadable_row(), [json.dumps([self.SOURCE])])

        # Repaired: the record is back and decides for itself; the stored list is cleared.
        (self.vault / self.SOURCE).write_bytes(PRIVATE_NOTE.encode('utf-8'))
        self.assertEqual(self.beyin('sync')['status'], 'succeeded')
        self.assertEqual(self.rows(f"SELECT source FROM markdown_sources WHERE source='{self.SOURCE}'"), [self.SOURCE])
        self.assertEqual(self.unreadable_row(), [])
        self.assert_withheld('the repaired private record withholds its receipt again')


if __name__ == '__main__':
    unittest.main()
