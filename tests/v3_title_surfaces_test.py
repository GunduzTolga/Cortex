"""One input table for every list that names a note without a usable frontmatter title.

From AvenoxBeyin 3.28.2 (#1566, #1569), 3.29.0 (#1579) and 3.30.0 (#1689, #1691, #1693, #1697),
MIT License, Copyright (c) 2026 Avenox. Triage, the morning summary, the MCP server and the capture
server each choose a title. A line of Obsidian tags (#görev #acil) was taken for the heading, a
comment in a code block or in the frontmatter for a title, and `title: C# notları` was cut at its #.
"""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template/.claude/scripts'))
import beyin_v3_gunluk as gunluk
import beyin_v3_hygiene as hygiene
import beyin_v3_ingest_server as ingest
import beyin_v3_mcp as mcp
import beyin_v3_triage as triage
from beyin_v3_sync import parse

STEM = 'dosya-adi'
SURFACES = ('triage', 'digest', 'brief', 'mcp')

# (name, note, title everywhere, {surface: its own answer}); the MCP server reads an H1 only.
TABLE = (
    ('tags above the H1', '#görev #acil\n\n# Faturayı öde\n', 'Faturayı öde', {}),
    ('nested tags', '#iş/Şifre #İstanbul #çok-acil\n# Müşteri Arşivi\n', 'Müşteri Arşivi', {}),
    ('empty title, tags, H1', '---\ntitle: ""\n---\n#etiket\n\n# Başlık\n', 'Başlık', {}),
    ('name with a hash', '---\ntitle: C# notları\n---\n# Başka\n', 'C# notları', {}),
    ('title with a comment', '---\ntitle: Notlar # sonra bak\n---\n# Başka\n', 'Notlar', {}),
    ('title with an apostrophe', "---\ntitle: Ali'nin planı\n---\n# Başka\n", "Ali'nin planı", {}),
    ('quoted title with a hash', '---\ntitle: "Proje #3"\n---\n# Başka\n', 'Proje #3', {}),
    ('escaped quote', '---\ntitle: "Toplantı \\"önemli\\""\n---\n# Başka\n', 'Toplantı "önemli"', {}),
    ('word that JSON reads as a number', '---\ntitle: Infinity\n---\n# Başka\n', 'Infinity', {}),
    ('numeric title', '---\ntitle: 2026\n---\n# Başka\n', '2026', {}),
    ('frontmatter comment', '---\n# yorum\ntags: [a]\n---\n# Başlık\n', 'Başlık', {}),
    ('closing hashes', '# Başlık ##\n', 'Başlık', {}),
    ('heading that ends in a hash', '# Neden C#\n', 'Neden C#', {}),
    ('only tags', '#görev #acil\n', STEM, {}),
    ('no space after the hash', '#Faturayı öde\nmetin\n', STEM, {}),
    ('comment in a fence', '```sh\n# yorum\n```\n\n# Başlık\n', 'Başlık', {}),
    ('comment in an indented example', 'Metin\n\n    # yorum\n\n# Başlık\n', 'Başlık', {}),
    ('H2 only', '#etiket\n## Alt başlık\n', 'Alt başlık', {'mcp': STEM}),
    ('no heading', 'Düz metin\n', STEM, {}),
)


class TitleSurfacesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-titles-')
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name).resolve() / 'vault'
        self.state = Path(self.tmp.name).resolve() / 'state'
        self.vault.mkdir()
        self.state.mkdir()

    def titles(self, note, encoding='utf-8', name=STEM + '.md'):
        old = '---\nupdated_at: 2026-01-01\n'
        for folder, text in (('knowledge', note),
                             ('tasks', old + (note[4:] if note.startswith('---\n') else '---\n' + note))):
            (self.vault / folder).mkdir(exist_ok=True)
            (self.vault / folder / name).write_text(text, encoding=encoding, newline='\n')
        metadata, body = parse(note)
        now = time.time()
        return {
            'triage': triage.scan_stale_tasks(self.vault, now)['stale_tasks'][0]['title'],
            'digest': triage.scan_knowledge_digest(self.vault, now)['items'][0]['title'],
            'brief': gunluk.open_tasks(self.vault, self.state)[0]['baslik'],
            'mcp': mcp.title_of(dict(metadata, source=f'tasks/{name}', text=body), lambda text: text),
        }

    def test_every_surface_reads_the_same_title(self):
        for name, note, title, own in TABLE:
            found = self.titles(note)
            for surface in SURFACES:
                with self.subTest(note=name, surface=surface):
                    self.assertEqual(found[surface], own.get(surface, title))

    def test_a_note_saved_with_a_bom_reads_the_same(self):
        # Notepad and Windows PowerShell 5.1 start the file with a BOM, which is not part of the --- line.
        found = self.titles('---\n# yorum\n---\n# Başlık\n', encoding='utf-8-sig')
        for surface in ('triage', 'digest', 'brief'):
            with self.subTest(surface=surface):
                self.assertEqual(found[surface], 'Başlık')

    def test_a_private_note_saved_with_a_bom_is_not_listed(self):
        # With the BOM in front of --- the scan saw no frontmatter, so the private title reached the agent.
        for folder in ('tasks', 'knowledge'):
            (self.vault / folder).mkdir()
            (self.vault / folder / 'gizli.md').write_text(
                '---\nvisibility: private\nupdated_at: 2026-01-01\n---\n# Gizli iş\n', encoding='utf-8-sig')
        now = time.time()
        self.assertEqual(triage.scan_stale_tasks(self.vault, now)['open_count'], 0)
        self.assertEqual(triage.scan_knowledge_digest(self.vault, now, digest_days=3650)['items'], [])

    def test_an_untitled_note_drops_only_its_extension(self):
        for name, title in (('Fatura.MD', 'Fatura'), ('readme.md-notlari.md', 'readme.md-notlari')):
            found = self.titles('metin\n', name=name)
            for folder in ('knowledge', 'tasks'):
                os.unlink(self.vault / folder / name)
            for surface in SURFACES:
                with self.subTest(name=name, surface=surface):
                    self.assertEqual(found[surface], title)

    def test_the_status_line_keeps_its_meaning(self):
        # The value reader serves the status too: a comment, quotes and Turkish letters stay readable.
        for header, is_open in (('status: done # bitti', False), ('status: "done"', False), ("status: 'iptal'", False),
                                ('durum: tamamlandı', False), ('status: active', True), ('status:', True)):
            with self.subTest(header=header):
                (self.vault / 'tasks').mkdir(exist_ok=True)
                (self.vault / 'tasks/a.md').write_text(f'---\n{header}\n---\nmetin\n', encoding='utf-8')
                self.assertEqual(triage.scan_stale_tasks(self.vault, time.time())['open_count'], int(is_open))


class CompanionBomTest(unittest.TestCase):
    def test_companion_files_saved_with_a_bom_are_counted_whole(self):
        with tempfile.TemporaryDirectory(prefix='v3-triage-bom-') as temp:
            vault = Path(temp).resolve()
            folder = vault / '🔮 850-Companion'
            folder.mkdir()
            for name, text in (('Kurallar.md', '- Kısa yaz.\n- Kaynağı aç.\n'),
                               ('Threads.md', '## Active Threads\n### Konu A\nmetin\n## Closed Threads\n### Eski\n'),
                               ('Last-Session.md', '## 2026-12-20 10:00 · Ofis\nmetin\n')):
                (folder / name).write_text(text, encoding='utf-8-sig')
            found = triage.scan_companion(vault)
            self.assertEqual((found['rules_count'], found['active_threads'], found['last_session']),
                             (2, 1, '2026-12-20 10:00'))


class ArchivedNoteCapTest(unittest.TestCase):
    def test_retired_and_closed_notes_get_no_length_warning_in_either_field(self):
        with tempfile.TemporaryDirectory(prefix='v3-cap-') as temp:
            vault = Path(temp).resolve()
            path = vault / 'Makaleler/not.md'
            path.parent.mkdir()
            for front, warned in (
                    ('status: archived', False), ('status: superseded', False), ('status: arşiv', False),
                    ('status: tamamlandı', False), ('durum: iptal', False), ('durum: archived', False),
                    ('durum: eski', False), ('status: done', False), ('type: gecmis', False),
                    ('status: active', True), ('durum: aktif', True), ('status: arşivlenecek', True)):
                with self.subTest(front=front):
                    path.write_text(f'---\n{front}\n---\n' + 'kelime ' * 900, encoding='utf-8')
                    self.assertEqual(hygiene.file_over_cap(vault, path), (900, True) if warned else None)


class CaptureTitleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-capture-title-')
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name).resolve()

    def save(self, data):
        target, _ = ingest.save_capture(self.vault, data)
        return target, target.read_text(encoding='utf-8').split('---\n', 2)[2].strip()

    def test_a_capture_is_named_by_its_text_not_by_the_tags_above_it(self):
        for text, first, slug in (
                ('#görev #acil\n\n# Faturayı öde\nmetin', '#görev #acil', 'faturayı-ode'),  # its own heading, once
                ('#market\nSüt, ekmek al', '# Süt, ekmek al', 'sut-ekmek-al'),
                ('#alisveris süt al', '# #alisveris süt al', 'alisveris-sut-al'),
                ('#1 öncelik: fatura', '# #1 öncelik: fatura', '1-oncelik-fatura'),
                ('## Başlık\nmetin', '## Başlık', 'baslık'),
                ('#market #ev', '# #market #ev', 'market-ev')):  # only tags: there is nothing else to show
            for data in (text, {'text': text}):
                with self.subTest(data=data):
                    target, body = self.save(data)
                    self.assertEqual(body.splitlines()[0], first)
                    self.assertTrue(body.endswith(text))
                    self.assertIn('-' + slug, target.stem)
        # A title the client sends is shown above a text that opens with tags.
        self.assertEqual(self.save({'title': 'Market', 'text': '#ev süt al'})[1], '# Market\n\n#ev süt al')

    def test_json_null_is_no_text(self):
        target, body = self.save({'title': None, 'text': 'merhaba dünya'})
        self.assertEqual(body, '# merhaba dünya\n\nmerhaba dünya')
        self.assertNotIn('None', self.save({'title': 'Başlık', 'text': None})[1])


if __name__ == '__main__':
    unittest.main()
