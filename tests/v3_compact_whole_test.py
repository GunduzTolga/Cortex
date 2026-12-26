"""companion-compact takes a topic's next step and a decision whole, or leaves them where they are.

`**Sonraki adım:**` below a topic whose newest update stands on top went into the archive with the
oldest update above it. A decision that wrapped onto a second line, or was written as a list under
its label, reached Kararlar.md cut short or empty.

Adapted from AvenoxBeyin 3.34.0 to 3.36.0 (#1875, #1890, #1975, #2135), MIT License, Copyright (c) 2026 Avenox.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_compact as compact  # noqa: E402

FILLER = 'Bu satır dosyayı sınırın üstüne taşıyan sentetik bir dolgu metnidir. ' * 6


class Companion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='beyin-compact-whole-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        self.folder = self.vault / '🔮 850-Companion'
        self.folder.mkdir(parents=True)
        self.state.mkdir()

    def compact(self, name, text, limit=900):
        (self.folder / name).write_text(text, encoding='utf-8', newline='')
        result = compact.plan(text, name, limit, compact.POINTER.format('Arşiv/x.md'))
        self.assertIsNotNone(result)
        return result


class TopicFieldTest(Companion):
    def threads(self, updates, field, newline='\n'):
        text = '# Konular\n\n## Aktif\n\n### Bahçe\n\n' + ''.join(f'- {day}: {FILLER}\n' for day in updates) + '\n' + field + '\n\n### Çatı\n\n- 2026-12-01: Usta geldi.\n'
        return text.replace('\n', newline)

    def test_the_next_step_of_a_newest_first_topic_stays(self):
        days = ['2026-12-20', '2026-11-10', '2026-10-05']
        for newline in ('\n', '\r\n'):
            for field in ('**Sonraki adım:** Tohum sipariş et.', '**Durum:** Bekliyor.', 'Next: Tohum al.',
                          '**Sonraki adım:** Tohum sipariş et,\nönce fiyat sor.', '**Durum:** Bekliyor.\n\n**Sonraki adım:** Tohum al.'):
                with self.subTest(field=field, newline=newline):
                    text = self.threads(days, field, newline)
                    result = self.compact('Threads.md', text)
                    live = result['live'].replace('\r\n', '\n')
                    self.assertIn(field, live)
                    self.assertNotIn('Sonraki', result['archive'])
                    self.assertIn('2026-10-05', result['archive'])
                    self.assertIn('2026-12-20', live)
                    # Compacting again after more updates still leaves it: the blank line above it stayed.
                    self.assertIn('\n\n' + field, live)
                    again = compact.plan(result['live'].replace('### Bahçe\n\n', f'### Bahçe\n\n- 2026-12-28: {FILLER}\n- 2026-12-27: {FILLER}\n').replace(
                        '### Bahçe\r\n\r\n', f'### Bahçe\r\n\r\n- 2026-12-28: {FILLER}\r\n- 2026-12-27: {FILLER}\r\n'), 'Threads.md', 900, 'x')
                    self.assertIn(field, again['live'].replace('\r\n', '\n'))

    def test_a_field_that_belongs_to_one_update_moves_with_it(self):
        text = ('# Konular\n\n## Aktif\n\n### Bahçe\n\n' + ''.join(
            f'- {day}: {FILLER}\n\n**Sonraki adım:** {day} adımı.\n\n' for day in ('2026-12-20', '2026-11-10', '2026-10-05')))
        result = self.compact('Threads.md', text)
        self.assertIn('2026-10-05 adımı', result['archive'])
        self.assertIn('2026-12-20 adımı', result['live'])

    def test_every_line_is_still_either_kept_or_moved(self):
        text = self.threads(['2026-12-20', '2026-11-10', '2026-10-05'], '**Sonraki adım:** Tohum sipariş et.')
        result = self.compact('Threads.md', text)
        for line in filter(str.strip, text.splitlines()):
            self.assertEqual((line in result['live']) + (line in result['archive']) >= 1, True, line)


class WholeDecisionTest(Companion):
    def card(self, decision):
        return ('# Son oturum\n\n## 2026-12-20 10:00\n\nBugün. ' + FILLER + '\n\n## 2026-10-05 09:00\n\n' + FILLER + '\n\n' + decision + '\n\n'
                '**Dosyalar:** notlar\n')

    def copied(self, decision):
        text = self.card(decision)
        result = self.compact('Last-Session.md', text)
        return [line for _heading, line in compact.decisions(text, result['moved_lines'])]

    def test_a_decision_is_copied_whole(self):
        for written, copied in (
                ('**Karar:** Teklifi gönder,\nama onay gelmeden gönderme.', '**Karar:** Teklifi gönder, ama onay gelmeden gönderme.'),
                ('- **Karar:** Teklifi gönder\n  ama onay gelmeden gönderme.', '- **Karar:** Teklifi gönder ama onay gelmeden gönderme.'),
                ('**Karar:**\n- Teklif cuma gidecek.\n- Onay beklenecek.', '**Karar:**\n- Teklif cuma gidecek.\n- Onay beklenecek.'),
                ('- **Karar:**\n  - Teklif cuma gidecek.\n  - Onay beklenecek.', '- **Karar:**\n  - Teklif cuma gidecek.\n  - Onay beklenecek.'),
                ('- [x] **Karar:** Depo kiralandı.', '- [x] **Karar:** Depo kiralandı.'),
                ('**Karar:** Depo kiralandı.\nBaşka bir cümle.', '**Karar:** Depo kiralandı.'),
                ('**Karar:** Depo kiralandı.\n**Karar 2:** Kasa taşındı.', '**Karar:** Depo kiralandı.')):
            with self.subTest(written=written):
                self.assertEqual(self.copied(written)[0], copied)

    def test_the_ledger_holds_the_whole_decision_once(self):
        (self.folder / 'Core.md').write_text('# Ben\n', encoding='utf-8')
        (self.folder / 'Threads.md').write_text('# Konular\n', encoding='utf-8')
        (self.folder / 'Last-Session.md').write_text(self.card('**Karar:**\n- Teklif cuma gidecek,\n  sabah.\n- Onay beklenecek.'), encoding='utf-8')
        (self.state / 'companion.json').write_text('{}', encoding='utf-8')
        from beyin_v3_companion import LIMITS
        text = (self.folder / 'Last-Session.md').read_text(encoding='utf-8')
        found = compact.decisions(text, range(len(text.splitlines())))
        self.assertEqual(compact._record_decisions(self.folder, self.vault, found, 'Arşiv/x.md', '\n'), 1)
        self.assertEqual(compact._record_decisions(self.folder, self.vault, found, 'Arşiv/x.md', '\n'), 0)
        ledger = (self.folder / 'Kararlar.md').read_text(encoding='utf-8')
        for line in ('- Teklif cuma gidecek,', '  sabah.', '- Onay beklenecek.'):
            self.assertIn('\n' + line + '\n', ledger)
        self.assertIn('Last-Session.md', LIMITS)


if __name__ == '__main__':
    unittest.main()
