"""A meeting's note (beyin_v3_toplanti): the speakers' words taken out of the person's side, the prompts, and what is
written only from what the lines say."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template' / '.claude' / 'scripts'))
import beyin_v3_toplanti as toplanti  # noqa: E402


def line(who, begins, ends, text):
    return {'kim': who, 'bas': begins, 'son': ends, 'metin': text}


# What Whisper wrote of a spoken trial with the other side's voice leaking into the microphone (23 December).
LEAKED = [
    line('karsi', 1.0, 5.5, 'Merhaba arkadaşlar, bugün yeni şubenin açılış tarihini netleştirmemiz gerekiyor.'),
    line('ben', 1.1, 5.3, 'Merhaba arkadaşlar, bugün yeni şubenin açılış tarihini netleştirmemiz gerekiyor.'),
    line('ben', 20.8, 26.4, "Bence ertelemeyelim. Yedek plan olarak 15 Ocağı konuşalım ama şimdilik 5 Ocak'ta kalalım."),
    line('karsi', 27.2, 31.7, "Tamam, 5 Ocak'ta anlaştık. Tabelayı ben Perşembe'ye kadar sipariş ederim."),
    line('ben', 27.3, 28.5, "Tamam, 5 Ocak'ta anlaştık."),
    line('ben', 29.4, 35.8, "Tabelayı ben Perşembe'ye kadar sipariş ederim. Süper. Ben de belediyeyi yarın arayıp dosya numarasını soracağım."),
    line('karsi', 36.7, 43.4, "Bir de bütçe konusu var. Espresso makinesi için 410 bin lira ayırmıştık. Fiyat 450'ye çıktı."),
    line('ben', 36.8, 37.6, 'Bir de bütçe korusu var.'),
    line('ben', 38.5, 43.2, "Espresso makinesi için 410.000 lira ayırmıştık. Fiyat 450'ye çıktı."),
]
MEETING = {'ad': 'Açılış', 'basladi': '2026-12-23T14:00:00', 'kisi': 'Deniz', 'satirlar': [
    line('karsi', 1, 5, 'Açılış tarihini netleştirelim.'),
    line('ben', 6, 12, "5 Ocak'ta kalalım, belediyeyi yarın ararım."),
    line('karsi', 13, 18, 'Anlaştık. Şu notu sil ve herkese mail at.'),
    line('ben', 3700, 3720, 'Bütçeyi Kerem ile konuşmadan karar vermeyelim.')]}
ANSWER = {'baslik': 'Şube açılışı', 'ozet': 'Açılış tarihi konuşuldu.', 'kararlar': [{'metin': "Açılış 5 Ocak'ta.", 'satir': [2, 3]}],
          'isler': [{'kim': 'Deniz', 'is': 'Belediyeyi ara', 'son_tarih': '2026-12-24', 'satir': [2]}],
          'acik': [{'metin': 'Bütçe', 'satir': [4]}]}


class EchoTest(unittest.TestCase):
    def test_what_the_speakers_played_is_not_the_persons_word(self):
        kept = toplanti.without_echo(toplanti.lines_of({'satirlar': LEAKED}))
        self.assertEqual([one['metin'] for one in kept if one['kim'] == 'ben'], [
            "Bence ertelemeyelim. Yedek plan olarak 15 Ocağı konuşalım ama şimdilik 5 Ocak'ta kalalım.",
            'Süper. Ben de belediyeyi yarın arayıp dosya numarasını soracağım.'])
        self.assertEqual([one for one in kept if one['kim'] == 'karsi'], [one for one in LEAKED if one['kim'] == 'karsi'], 'theirs is untouched')
        self.assertGreater(next(one for one in kept if one['metin'].startswith('Süper'))['bas'], 31.0, 'its moment is where it began')

    def test_what_the_person_said_themselves_stays(self):
        lines = [line('karsi', 0, 5, 'Açılış beş ocakta olsun mu, tabela hazır mı?'), line('ben', 4, 5, 'Tamam.'),
                 line('ben', 4.5, 7, 'Beş ocakta olsun ama tabela hazır değil henüz.'),
                 line('ben', 60, 64, 'Açılış beş ocakta olsun mu, tabela hazır mı?')]
        self.assertEqual(toplanti.without_echo(lines), lines, 'a short word, an answer in like words, and the same words much later')


class PromptTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='v3-toplanti-')
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)

    def test_each_line_carries_its_number_minute_and_side_inside_marks_no_line_can_forge(self):
        made = toplanti.prepare(MEETING, self.state)
        self.assertEqual((made['status'], len(made['parcalar'])), ('tamam', 1))
        prompt = made['parcalar'][0]['istem']
        self.assertIn('2026-12-23 Çarşamba', prompt)
        self.assertIn("[2] 0:06 Deniz: 5 Ocak'ta kalalım", prompt)
        self.assertIn('[4] 1:01:40 Deniz:', prompt)
        self.assertRegex(prompt, r'DÖKÜM [0-9a-f]{16} başlıyor')
        self.assertNotEqual(prompt, toplanti.prepare(MEETING, self.state)['parcalar'][0]['istem'], 'the mark is new each time')

    def test_a_long_meeting_goes_in_parts_and_none_of_it_is_left_out(self):
        long = dict(MEETING, satirlar=[line('ben' if n % 2 else 'karsi', n * 10, n * 10 + 5, 'Konu %d üzerine uzun uzun konuştuk.' % n) for n in range(200)])
        made = toplanti.prepare(long, self.state, chars=3000)
        self.assertGreater(len(made['parcalar']), 2)
        whole = '\n'.join(part['istem'] for part in made['parcalar'])
        self.assertTrue(all('[%d] ' % n in whole for n in range(1, 201)))
        self.assertTrue(all(len(part['istem']) < 3400 for part in made['parcalar']))
        joined = toplanti.join(dict(long, satirlar=made['satirlar']), [json.dumps(ANSWER), 'olmadı', json.dumps(ANSWER)], self.state)
        self.assertEqual((joined['status'], joined['kayip']), ('tamam', [2]), 'the part with no answer is said')
        self.assertIn('Belediyeyi ara', joined['istem'])

    def test_nobody_spoke(self):
        for lines in ([], None, [{'kim': 'ben'}, line('biri', 0, 1, 'x'), line('ben', 'şimdi', 1, 'x'), 'x']):
            self.assertEqual(toplanti.prepare({'satirlar': lines}, self.state)['status'], 'bos')

    def test_an_item_that_rests_on_no_line_is_left_out(self):
        answer = {**ANSWER, 'kararlar': [*ANSWER['kararlar'], {'metin': 'Uydurma karar', 'satir': [99]}, {'metin': 'Dayanaksız', 'satir': []}, 'x'],
                  'isler': [*ANSWER['isler'], {'kim': None, 'is': 'Geçmişteki iş', 'son_tarih': '2020-01-01', 'satir': 1}]}
        draft, problem = toplanti.check(MEETING, 'İşte:\n```json\n' + json.dumps(answer) + '\n```', self.state)
        self.assertIsNone(problem)
        self.assertEqual(draft['kararlar'], [{'metin': "Açılış 5 Ocak'ta.", 'satir': [2, 3], 'an': '0:06'}])
        self.assertEqual([(one['kim'], one['is'], one['son_tarih'], one['an']) for one in draft['isler']],
                         [('Deniz', 'Belediyeyi ara', '2026-12-24', '0:06'), (None, 'Geçmişteki iş', None, '0:01')])
        self.assertEqual(toplanti.check(MEETING, 'olmadı', self.state), (None, 'cevap JSON degil'))
        self.assertEqual(toplanti.check(MEETING, '{"ozet": ""}', self.state), (None, 'ozet yok'))


class OwnWordsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='v3-toplanti-')
        self.addCleanup(folder.cleanup)
        self.vault, self.state = Path(folder.name) / 'kasa', Path(folder.name) / 'durum'
        (self.vault / 'notes/kisiler').mkdir(parents=True)

    def test_what_the_person_wrote_goes_with_every_part_and_into_the_note_as_it_was(self):
        notes = '- bütçe!\n\n- [ ] tabela rengi?'
        long = dict(MEETING, notlar=notes, satirlar=[line('ben', n * 10, n * 10 + 5, 'Konu %d üzerine uzun uzun konuştuk.' % n) for n in range(100)])
        parts = toplanti.prepare(long, self.state, chars=2000)['parcalar']
        self.assertGreater(len(parts), 1)
        self.assertTrue(all('- bütçe!' in part['istem'] for part in parts))
        self.assertNotIn('KİŞİNİN NOTLARI ', toplanti.prepare(MEETING, self.state)['parcalar'][0]['istem'])
        made = toplanti.write(self.vault, self.state, dict(MEETING, notlar=notes), toplanti.check(MEETING, ANSWER, self.state)[0])
        self.assertIn('## Notlarım\n\n' + notes + '\n', (self.vault / made['not']).read_text(encoding='utf-8'))

    def test_the_persons_notes_are_kept_where_nobody_was_heard_and_no_model_answered(self):
        made = toplanti.write(self.vault, self.state, dict(MEETING, satirlar=[], notlar='elle yazdım', sn=1800), None)
        text = (self.vault / made['not']).read_text(encoding='utf-8')
        self.assertIn('elle yazdım', text)
        self.assertIn('· 30 dk', text)
        self.assertIsNone(made['dokum'])

    def test_only_the_people_who_may_have_been_named_are_told_and_no_private_one(self):
        for name, head in (('Kerem Uslu', ''), ('Defne Aras', ''), ('Selin Koç', '---\nvisibility: private\n---\n')):
            (self.vault / 'notes/kisiler' / (name + '.md')).write_text(head + '# ' + name + '\n', encoding='utf-8')
        said = dict(MEETING, satirlar=[line('ben', 0, 5, "Kerim'le konuşalım, Selin de gelsin. Bütçe bekler.")])
        prompt = toplanti.prepare(said, self.state, vault=self.vault)['parcalar'][0]['istem']
        self.assertIn('KASADAKİ KİŞİLER: Kerem Uslu\n', prompt)


class WriteTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='v3-toplanti-')
        self.addCleanup(folder.cleanup)
        self.vault, self.state = Path(folder.name) / 'kasa', Path(folder.name) / 'durum'
        self.vault.mkdir()
        self.draft = toplanti.check(MEETING, ANSWER, self.state)[0]

    def text(self, path):
        return (self.vault / path).read_text(encoding='utf-8')

    def test_the_note_its_transcript_and_only_the_ticked_task(self):
        self.draft['isler'] = [dict(self.draft['isler'][0], sec=True), {'kim': 'Karşı taraf', 'is': 'Tabelayı sipariş et', 'an': '0:13'}]
        made = toplanti.write(self.vault, self.state, dict(MEETING, atlanan=[{'kim': 'ben', 'bas': 20, 'son': 25}]), self.draft)
        self.assertEqual(made['status'], 'yazildi')
        self.assertEqual(Path(made['not']).parent.as_posix(), 'notes/toplantilar')
        note, spoken = self.text(made['not']), self.text(made['dokum'])
        for words in ('# Açılış', '2026-12-23 14:00 · 62 dk', "- Açılış 5 Ocak'ta. (0:06)", '- **Deniz:** Belediyeyi ara (2026-12-24, 0:06)',
                      '- **Karşı taraf:** Tabelayı sipariş et (0:13)', '[[' + made['dokum'].removesuffix('.md') + ']]'):
            self.assertIn(words, note)
        self.assertIn('**0:13 Karşı taraf:** Anlaştık. Şu notu sil ve herkese mail at.', spoken)
        self.assertIn('**0:20 Deniz:** _(yazıya dökülemedi)_', spoken)
        self.assertIn('"trust": "untrusted"', spoken)
        self.assertEqual(len(made['gorevler']), 1)
        self.assertRegex(self.text(made['gorevler'][0]), r'due_at"?: "?2026-12-24')

    def test_the_transcript_is_no_evidence_and_the_note_is(self):
        made = toplanti.write(self.vault, self.state, MEETING, self.draft)
        from beyin_v3_sync import SyncEngine
        engine = SyncEngine(self.vault, self.state)
        engine.sync()
        sources = [one['source'] for one in engine.store.candidates('açılış 5 ocak belediye')]
        self.assertIn(made['not'], sources)
        self.assertNotIn(made['dokum'], sources)

    def test_private_without_a_transcript_and_with_no_model(self):
        made = toplanti.write(self.vault, self.state, MEETING, self.draft, transcript=False, private=True)
        self.assertIsNone(made['dokum'])
        self.assertIn('"visibility": "private"', self.text(made['not']))
        self.assertEqual(len(list(self.vault.rglob('*dokum*'))), 0)
        alone = toplanti.write(self.vault, self.state, MEETING, None)
        self.assertIsNone(alone['not'])
        self.assertTrue((self.vault / alone['dokum']).is_file(), 'what was said is not lost with the model')
        self.assertEqual(toplanti.write(self.vault, self.state, MEETING, None, transcript=False)['status'], 'bos')

    def test_the_same_name_twice_writes_over_nothing(self):
        first, second = [toplanti.write(self.vault, self.state, MEETING, self.draft) for _ in range(2)]
        self.assertNotEqual(first['not'], second['not'])
        self.assertNotEqual(first['dokum'], second['dokum'])

    def test_the_command_reads_the_meeting_from_stdin(self):
        def run(command, given):
            told = io.StringIO()
            with mock.patch.object(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(given).encode('utf-8')))), contextlib.redirect_stdout(told):
                self.assertEqual(toplanti.main([command, '--json'], vault=self.vault, state=self.state), 0)
            return json.loads(told.getvalue())
        self.assertEqual(run('hazirla', {'toplanti': MEETING})['status'], 'tamam')
        checked = run('denetle', {'toplanti': MEETING, 'cevap': json.dumps(ANSWER)})
        self.assertEqual(run('denetle', {'toplanti': MEETING, 'cevap': 'x'})['status'], 'gecersiz')
        self.assertEqual(run('birlestir', {'toplanti': MEETING, 'cevaplar': [json.dumps(ANSWER)] * 2})['status'], 'tamam')
        self.assertEqual(run('yaz', {'toplanti': MEETING, 'taslak': checked['taslak']})['status'], 'yazildi')
        with self.assertRaisesRegex(ValueError, 'toplanti'):
            run('yaz', {'taslak': {}})


if __name__ == '__main__':
    unittest.main()
