"""URL noise must not admit unrelated notes into strict search.

From AvenoxBeyin 3.21.0, MIT License, Copyright (c) 2026 Avenox.
"""
import unittest
from unittest.mock import patch

from tests import v3_passage_test

runtime = v3_passage_test.runtime
passage = v3_passage_test.passage


class SearchUrlNoiseTest(v3_passage_test.Vault):
    def test_unrelated_url_does_not_match(self):
        self.ingest('other', '# Başka\n\nBağlantı https://example.com/other', 'notes/other.md')
        self.ingest('target', '# Fxtwitter\n\nApi fxtwitter status kullanıcı paylaşımı.', 'notes/target.md')
        self.assertEqual(self.sources('https://api.fxtwitter.com/user/status/1'), ['notes/target.md'])

    def test_unrelated_url_does_not_match_on_the_note_level_fallback(self):
        # While the passage index is cold, the note-level strict path answers the turn.
        self.ingest('other', '# Başka\n\nBağlantı https://www.example.com/other', 'notes/other.md')
        self.ingest('target', '# Fxtwitter\n\nApi fxtwitter status kullanıcı paylaşımı.', 'notes/target.md')
        with patch.object(passage, 'context_for', side_effect=passage.IndexPending('cold', 2)):
            self.assertEqual(self.sources('https://www.example.com/news'), [])

    def test_url_terms(self):
        for query, expected in [
            ('https://www.bbc.co.uk/news', {'bbc', 'news'}),
            ('foo.com.tr', {'foo'}),
            ('http://192.168.1.5:8080/x', set()),
            ('http://localhost:3000', {'localhost'}),
            ('https://github.com/user/config.json', {'githup', 'user', 'confik', 'json'}),
            ('api.fxtwitter.com', {'api', 'fxtwitter'}),
            ('www.example.de', {'example'}),
        ]:
            with self.subTest(query=query):
                self.assertEqual(runtime._strict_terms(runtime.query_words(query)), expected)
                self.assertEqual(runtime._strict_terms(runtime._strict_query_tokens(query) - runtime.STOPWORDS),
                                 expected)

    def test_non_url_query_unchanged(self):
        query = 'Kombi bakımı config.json main.py README.md notes.yaml run.sh app.ts site.de'
        self.assertEqual(runtime._clean_query_urls(query), query)

    def test_punctuation_and_userinfo(self):
        for query, expected in [
            ('https://example.com.', 'example .'),
            ('example.com.', 'example .'),
            ('(https://example.com)', '(example )'),
            ('[a](https://example.com/x)', '[a](example /x)'),
            ('x, example.com, y', 'x, example , y'),
            ('https://user@example.com/path', 'example /path'),
            ('ali@example.com', 'ali@example.com'),
        ]:
            with self.subTest(query=query):
                self.assertEqual(runtime._clean_query_urls(query), expected)


if __name__ == '__main__':
    unittest.main()
