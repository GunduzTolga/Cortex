#!/usr/bin/env python3
"""A Markdown link's `?query` is not part of the file it names; `%23` and `%3F` are.

The validity report (rejected_dependents) reads Markdown links by path. It cut the heading
before decoding but kept a `?query`, so `[x](Plan.md?v=2)` named no note. From AvenoxBeyin
3.23.0 (#1364), MIT License, Copyright (c) 2026 Avenox.
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_passage_test import runtime  # noqa: E402


def rejected(source, rid):
    return {'id': rid, 'source': source, 'kind': 'inference', 'validity': 'rejected', 'text': 'eski çıkarım'}


class LinkKeysQueryTest(unittest.TestCase):
    def dependents(self, body):
        records = [
            rejected('notes/Plan.md', 'plan'),
            rejected('notes/C#.md', 'csharp'),
            {'id': 'n', 'source': 'notes/Not.md', 'kind': 'note', 'text': body},
        ]
        found, _ = runtime.rejected_dependents(records)
        return sorted(row['rejected_source'] for row in found)

    def test_query_is_cut_before_the_path_is_read(self):
        self.assertEqual(self.dependents('[p](Plan.md?v=2#Hedef)'), ['notes/Plan.md'])

    def test_percent_encoded_hash_is_the_file_name_own(self):
        self.assertEqual(self.dependents('[c](C%23.md?raw=1)'), ['notes/C#.md'])


if __name__ == '__main__':
    unittest.main()
