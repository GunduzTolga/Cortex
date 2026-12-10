#!/usr/bin/env python3
"""knowledge/v3/outcomes.md lists only the 50 newest receipts; synthetic fixtures only.

The index grew by one line per receipt forever, and every sync rewrote the whole file. Older
receipts stay in receipts/, in their daily/v3 view and in a dated recap. An index an earlier
release wrote with more lines is still this state's view and is replaced, not reported as an edit.

From AvenoxBeyin 3.19.0, MIT License, Copyright (c) 2026 Avenox.
"""
from datetime import date, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import beyin_v3_projections as projections  # noqa: E402
    import beyin_v3_sync as sync_module  # noqa: E402
finally:
    sys.dont_write_bytecode = _bytecode

DAY = '2026-09-28'
HEADER = '# Outcome source index\n\nThis index links semantic receipts. It is not an automatic knowledge compiler.\n\n'


class OutcomesLimitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-outcomes-limit-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / 'vault'
        (self.vault / 'notes').mkdir(parents=True)
        (self.vault / 'notes/task.md').write_text('# Task\n', encoding='utf-8')
        self.engine = sync_module.SyncEngine(self.vault, root / 'state')
        self.addCleanup(lambda: getattr(self.engine.store, 'close', lambda: None)())
        zone = patch.object(projections, '_local_zone', lambda: timezone.utc)
        zone.start()
        self.addCleanup(zone.stop)
        self.view = self.vault / 'knowledge/v3/outcomes.md'

    def receipt(self, event_id, created_at, summary=None):
        metadata = {'kind': 'receipt', 'event_id': event_id, 'harness': 'codex', 'refs': ['notes/task.md'],
                    'visibility': 'internal', 'created_at': created_at}
        receipts = self.vault / 'receipts'
        receipts.mkdir(exist_ok=True)
        source = 'receipts/' + sync_module._hash(event_id) + '.md'
        (self.vault / source).write_bytes(
            sync_module.render(metadata, (summary or 'Outcome ' + event_id + '.') + '\n').encode('utf-8'))
        return source

    def test_only_the_newest_fifty_are_listed_and_older_receipts_stay_reachable(self):
        sources = [self.receipt(f'event-{minute}', f'{DAY}T12:{minute:02d}:00+00:00') for minute in range(50)]
        self.assertEqual(self.engine.sync()['status'], 'succeeded')
        text = self.view.read_text(encoding='utf-8')
        self.assertEqual(text.count('  Source: [['), 50)
        self.assertNotIn('recap --since', text, 'nothing is left out yet')

        sources.append(self.receipt('event-50', f'{DAY}T12:50:00+00:00'))
        originals = {source: (self.vault / source).read_bytes() for source in sources}
        self.assertEqual(self.engine.sync()['status'], 'succeeded')
        text = self.view.read_text(encoding='utf-8')
        self.assertEqual(text.count('  Source: [['), 50)
        self.assertNotIn('Outcome event-0.', text)
        self.assertNotIn(sources[0], text)
        self.assertLess(text.index('Outcome event-1.'), text.index('Outcome event-50.'))
        self.assertIn('recap --since', text)
        self.assertIn('`receipts/`', text)
        # The receipts themselves, their daily view and a dated recap still have every one.
        self.assertEqual(originals, {source: (self.vault / source).read_bytes() for source in sources})
        daily = (self.vault / 'daily/v3' / (DAY + '.md')).read_text(encoding='utf-8')
        self.assertEqual(daily.count('Source: [['), 51)
        with self.engine.store._connect() as db:
            recap = projections.recent_receipts(db, limit=100, vault=self.vault,
                                                since=date(2026, 9, 27), until=date(2026, 9, 29))
        self.assertEqual({item['source'] for item in recap['items']}, set(sources))

    def test_sync_can_prove_and_replace_an_oversized_legacy_index(self):
        relative = 'knowledge/v3/outcomes.md'
        stamp = DAY + 'T12:00:00+00:00'
        sources = sorted(self.receipt(f'old-{index}', stamp) for index in range(51))
        self.assertEqual(self.engine.sync()['status'], 'succeeded')
        # Old writers kept CRLF inside a summary; an editor later saved the index with LF throughout.
        summary = 'First line.\r\nSecond line.'
        legacy = sync_module.render({'generated': True, 'kind': 'receipt-index'},
                                    HEADER + ''.join(f'- {DAY}: {summary}\n  Source: [[{s}]]\n' for s in sources))
        self.view.write_bytes(legacy.replace('\r\n', '\n').encode('utf-8'))
        with self.engine.store._connect() as db:
            for ident, payload in db.execute('SELECT id, payload FROM receipts').fetchall():
                event = json.loads(payload)
                event['summary'] = summary
                db.execute('UPDATE receipts SET payload=? WHERE id=?', (json.dumps(event), ident))
            db.execute('UPDATE receipt_views SET hash=? WHERE path=?',
                       (hashlib.sha256(legacy.encode('utf-8')).hexdigest(), relative))
            self.assertEqual(projections.project_receipts(self.engine, db), [])
        self.assertEqual(self.view.read_bytes().count(b'  Source: [['), 50)


if __name__ == '__main__':
    unittest.main()
