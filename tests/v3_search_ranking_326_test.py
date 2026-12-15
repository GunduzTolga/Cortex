#!/usr/bin/env python3
"""Explicit search ranking from AvenoxBeyin 3.26.0: a named day tells dated entries apart, and a
general title does not win a detailed question. Both reorder admitted notes and admit nothing.

From AvenoxBeyin 3.26.0, MIT License, Copyright (c) 2026 Avenox.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "template/.claude/scripts"))
import beyin_v3  # noqa: E402


class RankingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="v3-rank-326-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vault = root / "vault"
        self.vault.mkdir()
        self.state = root / "state"
        self.state.mkdir()
        self.store = beyin_v3.MemoryStore(self.state, self.vault)
        self.addCleanup(self.store.close)

    def ingest(self, ident, text, title, updated="2026-10-14T10:00:00Z"):
        source = f"notes/{ident}.md"
        path = self.vault / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.store.ingest({"id": ident, "kind": "note", "status": "active", "visibility": "internal",
                           "text": text, "facts": {}, "source": source, "title": title, "aliases": [],
                           "updated_at": updated})

    def ids(self, query, explicit=True, strict=False):
        return [r["id"] for r in self.store.retrieve(query, explicit=explicit, strict=strict)["records"]]

    def test_named_day_lifts_the_matching_entry(self):
        # The 14 March entry is longer, so plain BM25 would put the newer, shorter one first.
        self.ingest("t14", "Haftalik toplanti notu: butce konusuldu. 14 Mart. " + "Gundem maddeleri okundu. " * 15,
                    "Toplanti", "2026-03-14T10:00:00Z")
        self.ingest("t21", "Haftalik toplanti notu: butce konusuldu, 14 madde. 21 Mart.", "Toplanti",
                    "2026-03-21T10:00:00Z")
        self.assertEqual(self.ids("14 Mart haftalik toplanti"), ["t14", "t21"])
        self.assertEqual(self.ids("21 mart haftalik toplanti"), ["t21", "t14"])
        # Two dates name no single day, so the newer entry keeps its place.
        self.assertEqual(self.ids("14 Mart 21 Mart haftalik toplanti")[0], "t21")
        # The day and the month must stand together: "14 kisi" in March is not 14 Mart.
        self.ingest("k14", "Haftalik toplanti notu: butce konusuldu. Mart ayinda 14 kisi geldi.", "Toplanti",
                    "2026-03-30T10:00:00Z")
        self.assertEqual(self.ids("14 Mart haftalik toplanti")[0], "t14")

    def test_day_inside_a_path_or_count_is_no_date(self):
        hits = beyin_v3._named_day_hits("2/14 mart", [(1, {"id": "a", "title": "", "text": "14 Mart"})])
        self.assertEqual(hits, frozenset())
        hits = beyin_v3._named_day_hits("14 Mart 2026", [(1, {"id": "a", "title": "", "text": "14 mart 2025"}),
                                                          (1, {"id": "b", "title": "", "text": "14 Mart 2026"})])
        self.assertEqual(hits, frozenset({"b"}))

    def test_general_title_does_not_win_a_detailed_question(self):
        # Neutral ids: a file named after a topic word would earn its own title bonus.
        self.ingest("n1", "Kumsal genel bilgileri, iletisim kisileri ve fiyat listesi.", "Kumsal")
        self.ingest("n2", "Kumsal icin fiyat teklifi revizyonu: ikinci tur indirim ve teslim tarihi. "
                    + "Ayrintilar asagida. " * 20, "Ikinci tur")
        self.assertEqual(self.ids("Kumsal fiyat teklifi revizyonu indirim")[0], "n2")
        # A short question still trusts the title.
        self.assertEqual(self.ids("Kumsal")[0], "n1")
        self.assertEqual(self.ids("Kumsal fiyat")[0], "n1")

    def test_specific_names_keeps_titles_that_nearly_cover(self):
        names = {"a": 1, "b": 1}
        self.assertEqual(beyin_v3._specific_names(names, {"a": 2, "b": 4, "c": 4}, 4), {"b": 1})
        self.assertEqual(beyin_v3._specific_names(names, {"a": 3, "b": 4}, 4), names)
        self.assertEqual(beyin_v3._specific_names(names, {"a": 1, "b": 1}, 4), names)  # nobody covers all
        self.assertEqual(beyin_v3._specific_names(names, {"a": 0}, 2), names)  # too short a question


if __name__ == "__main__":
    unittest.main()
