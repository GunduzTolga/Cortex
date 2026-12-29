"""The word a question uses and the one the note writes: kiranın / kira, depodaki / depo, 18500 / 18.500.

A stem alone keeps these apart ("kiranın" stems to "kiran"), so a question found nothing beside the
note that answers it. Only the question tries the second stem, only where the note writes that very
word, and it never counts as one more word. Both ways of searching are checked: the per-turn context
(passages, and the note-level fallback) and the search someone asks for.

Adapted from AvenoxBeyin 3.33.0 to 3.38.0 (#1834, #2049, #2056, #2057, #2064, #2099), MIT License,
Copyright (c) 2026 Avenox. Synthetic notes only.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3  # noqa: E402
import beyin_v3_passage  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402


class Vault(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beyin-turkish-question-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.engine = SyncEngine(self.vault, root / 'state')
        self.store = self.engine.store
        self.store.PASSAGE_INDEX = False  # the search behind beyin_v3_arama is what is looked at here

    def notes(self, **texts):
        for name, text in texts.items():
            path = self.vault / 'knowledge' / f'{name}.md'
            path.parent.mkdir(exist_ok=True)
            path.write_text(text + '\n', encoding='utf-8')
        self.engine.sync()

    def turn(self, query):
        """What the per-turn context brings; the note-level fallback has to agree on the notes."""
        names = []
        for passages in (True, False):
            self.store.STRICT_PASSAGES = passages
            names.append({Path(r['source']).stem for r in self.store.context_for('claude', query, strict=True)['records']})
        self.store.STRICT_PASSAGES = True
        self.assertEqual(names[0], names[1], 'passages and the note-level fallback: ' + query)
        return names[0]

    def found(self, query):
        """The notes of a search someone asked for, best first."""
        return [Path(r['source']).stem for r in self.store.candidates(query, audience='internal')]

    def check(self, cases):
        for query, wanted in cases:
            with self.subTest(query=query):
                self.assertEqual(self.turn(query), set(wanted))


class LocativeKiTest(Vault):
    def setUp(self):
        super().setUp()
        self.notes(depo='Depo anahtarı mavi çekmecede duruyor.', telefon='Telefon yedeği her pazar alınır.',
                   bahce='Bahçe çiti salı günü boyanacak.')

    def test_a_locative_with_ki_finds_the_note_that_says_the_root(self):
        self.check((('depodaki anahtar nerede', ['depo']), ('telefondaki yedek ne zaman alınıyor', ['telefon']),
                    ('telefonda yedek var mı', ['telefon']), ('telefonun yedeği', ['telefon']), ('DEPODAKİ ANAHTAR', ['depo'])))
        self.assertEqual(self.found('depodaki anahtar')[0], 'depo')

    def test_a_word_that_only_points_brings_nothing(self):
        self.notes(masa='Metin masanın üzerinde kaldı, işte o kadar; kontrol yarın. Aynı anda iki iş var. '
                        'Sıra bizde, bastı, önce orta boy, dışarıda rüzgar.')
        self.check((query, []) for query in (
            'şu üzerindeki yorumu kontrol et', 'bunun içindeki metni düzelt', 'şu andaki metni düzelt', 'işteki kontrol listesi',
            'sıradaki metni düzelt', 'baştaki metni düzelt', 'öncesindeki metni düzelt', 'ortadaki metni düzelt', 'dışardaki masa rengi'))
        for word, root in (('aralarındaki', 'ara'), ('sendeki', 'send'), ('soldaki', 'sold'), ('bendeki', 'bend')):
            self.assertFalse(beyin_v3._tokens(word) & beyin_v3._tokens(root), word)

    def test_a_case_ending_after_ki_reaches_the_same_root(self):
        for word in ('çekmecedeki', 'mutfaktaki', 'telefondaki', 'buzdolabındaki'):
            for ending in ('ni', 'ne', 'nin', 'nde', 'nden', 'ler', 'leri'):
                self.assertEqual(beyin_v3._tokens(word + ending), beyin_v3._tokens(word), word + ending)

    def test_words_that_end_in_o_keep_their_own_ending(self):
        for root, form in (('video', 'videonun'), ('radyo', 'radyonun'), ('metro', 'metronun'), ('simülasyon', 'simülasyondan'),
                           ('telefon', 'telefonda'), ('salon', 'salonun'), ('balkon', 'balkondaki')):
            self.assertEqual(beyin_v3._tokens(root), beyin_v3._tokens(form), form)


class SecondStemTest(Vault):
    def test_the_genitive_of_a_four_letter_root(self):
        self.notes(ofis='Ofis kira bedeli aylık 900 lira.', vergi='Vergi vade tarihi ayın sonu.')
        self.check((('kiranın bedeli ne', ['ofis']), ('KİRANIN BEDELİ', ['ofis']), ('vadenin tarihi', ['vergi'])))
        self.notes(okul='Mezuniyet balo salonu tutuldu.', gezi='Sıcak hava balon turu iptal.')
        self.check((('balonun turu', ['gezi']), ('balonun salonu', [])))

    def test_the_search_someone_asks_for(self):
        self.notes(kira='---\ntitle: Kira\n---\nKira her ayın beşinde ödeniyor.', rapor='Raporda günü geçmiş bir iş var.')
        self.assertEqual(self.found('Kiranın günü ne zaman')[0], 'kira')
        self.assertEqual(self.found('kiranın'), ['kira'])

    def test_a_root_that_itself_ends_in_n(self):
        self.notes(paket='Altı aylık paket fiyatı 900 lira.', gezi='Roma gezisinin özeti burada.', kapi='Kapı bakımı asla ertelenmez.',
                   koy='Şirince köyü nüfusu 600 kişi.')
        self.check((('altının fiyatı ne', []), ('ALTININ FİYATI', []), ('romanın özeti', []), ('aslanın bakımı', []),
                    ('köyünün nüfusu kaç', ['koy'])))

    def test_a_case_ending_after_the_possessive(self):
        self.notes(plan='Kestane kafenin sitesini Ghost üzerine kuruyoruz.', karar='Karar değişti: Kestane sitesi Eleventy ile yayınlanıyor.',
                   siparis='Toptancı sipariş takvimi: her salı.', arka='Arka kapı salı boyanacak.')
        self.check((("Kestane'nin sitesini hangi altyapıyla yayınlıyoruz?", ['plan', 'karar']), ("KESTANE'NİN SİTESİNİ TAŞI", ['plan', 'karar']),
                    ('toptancı siparişini ne zaman veriyoruz', ['siparis']), ('arkadaşını salı ara', [])))

    def test_the_possessive_and_the_bare_root_find_each_other(self):
        self.notes(yalin='Depo adres: Rıhtım Caddesi 4.', ekli='Şantiye adresi: Çınar Sokak 9.', siparis='Toptancı sipariş takvimi: her salı.')
        self.check((('depo adresi neydi', ['yalin']), ('depo adresinde kim var', ['yalin']), ('şantiye adres', ['ekli']),
                    ('şantiye adresimiz', ['ekli']), ('toptancı siparişi ne zaman', ['siparis']), ('toptanci siparisi ne zaman', ['siparis'])))
        self.assertEqual(self.found('depo adresi')[0], 'yalin')

    def test_the_note_has_to_write_the_word_itself(self):
        # One stem holds kulübe and kulüp, yasa and yaşa.
        self.notes(kulube='Köpek kulübesi yağmurda su alıyor.', kulup='Satranç kulübü çatıda, köpek giremez.',
                   yasa='Dernekler yasası defteri altı yıl saklatıyor.', yas='Yaşa bakmadan herkes dernekler gününe gelebilir.')
        self.check((('Köpek kulübesini nereye koyduk?', ['kulube']), ('Dernekler yasasını okudun mu?', ['yasa']),
                    ('kopek kulubesini nereye koyduk', ['kulube'])))
        self.notes(salon='Düğün bizde olmasın, salon tutulsun.', kapi='Kapı kartını başkasına verme.', pazar='Elma 50 kuruş oldu, pazar pahalı.',
                   gezi='Amasya gezisi: annem elmas yüzük baktı.', tarla='Ali tarlada iki karış toprak kazdı.', kosu='Koşu yarış takvimi asıldı.')
        self.check((('salonun geniş olması lazım mı', []), ('kapıyı başkası mı açtı', []), ('elma kurusu nerede', []),
                    ('Amasya elması ne zaman toplanır', []), ('Ali karisi kim', []), ('koşu yarışı ne zaman', ['kosu'])))

    def test_an_everyday_root_is_not_a_second_stem(self):
        self.notes(toplanti='Sunucu ekibi pazartesi toplanır. Her toplantıda en çok üç konu konuşulur.',
                   oda='Sunucu kendi odasında durur. Aynı oda yazın geri verilir.', cit='Bahçe ekibiyle konuş, çit yarım kaldı.',
                   park='Sunucu taşınırken başka araç bulundu, burada park zor.')
        self.check((query, []) for query in (
            'Sunucu soğutması konusunu özetle', 'Sunucu soğutması kendisini göster', 'Sunucu soğutması aynısını göster',
            'Sunucu soğutması gerisini göster', 'Sunucu soğutması başkasını göster', 'Sunucu soğutması burasını göster',
            'Bahçe çiçeği konusu ne oldu', 'bahçe konusu neydi'))

    def test_a_second_stem_is_never_a_second_word(self):
        self.notes(bakim='Site bakımı bitti.')
        self.check((('site sitesini', []),))


class NumberTest(Vault):
    def test_a_plain_number_and_its_grouped_spelling(self):
        self.notes(kombi='Kombi teklifi 18.500 TL, montaj dahil.', cati='Çatı teklifi 18.500.000 TL geldi, 500 kiremit var.',
                   boya='Boya teklifi 500 TL.', klima='Klima teklifi 24.750,00 TL.', tur='Tur teklifi 31200 TL.')
        self.check((('teklif 18500 müydü', ['kombi']), ('teklif 18500000 müydü', ['cati']), ('teklif 28500 müydü', []),
                    ('teklif 24750 müydü', ['klima']), ('teklif 31.200 müydü', ['tur'])))
        for query, note in (('18500', 'kombi'), ('18500 lira teklif veren kimdi', 'kombi'), ('31.200', 'tur')):
            self.assertEqual(self.found(query)[:1], [note], query)
        self.assertEqual(self.found('28500'), [])

    def test_a_year_a_date_a_code_and_a_phone_number_are_not_grouped(self):
        self.notes(kaporta='Arabaya 2.000 TL kaporta masrafı.', aidat='Site aidatı 2.000 TL.')
        self.check((('2000 model araba', []), ('site 2000 yılında mı yapıldı', []), ('aidat 2000 miydi', ['aidat'])))
        self.assertEqual(set(beyin_v3._grouped_numbers('05321234567, 2026-12-25, 2024 raporu, D-1234, 18500, a1234, 12.5000 ve 1500.')),
                         {'18500', '1500'})


class CodeTest(Vault):
    def test_a_code_with_a_turkish_letter_finds_only_its_own_note(self):
        self.notes(cozum='ÇÖZÜM-10 kaydı: mercek hizası yenilendi.', surum='SÜRÜM-10 kaydı: tarayıcı desteği eklendi.',
                   api='APİ-42 anahtarı her ay döner.', cozumler='Çözüm arayan 10 kişi vardı.')
        for query, note in (('ÇÖZÜM-10', 'cozum'), ('çözüm-10 ne oldu', 'cozum'), ('cozum-10', 'cozum'), ('SÜRÜM-10', 'surum'),
                            ("SÜRÜM-10'u açıkla", 'surum'), ('APİ-42', 'api')):
            with self.subTest(query=query):
                self.assertEqual(self.found(query), [note])
                self.assertEqual(self.turn(query), {note})

    def test_a_code_in_a_file_name_and_beside_other_words(self):
        self.notes(**{'2026-12-01-GÖREV-42': 'Mercek hizası yenilendi.', 'gorev': 'Görev listesi, 42 madde.', 'hiza': 'Mercek hizası kaydı.'})
        self.assertEqual(self.found('GÖREV-42'), ['2026-12-01-GÖREV-42'])
        self.assertEqual(self.turn('GÖREV-42 ne oldu'), {'2026-12-01-GÖREV-42'})
        self.assertEqual(self.found('GÖREV-42 mercek hizası'), ['2026-12-01-GÖREV-42', 'hiza'])

    def test_a_code_no_note_holds(self):
        self.notes(api='APİ anahtarı 42 günde döner.', gorev='Görev listesi hazır.')
        self.assertEqual(self.turn('GÖREV-77 ne oldu'), set())
        self.assertEqual(self.found('GÖREV-77'), ['gorev'], 'a search someone asked for still shows what is near')

    def test_a_version_or_an_encoding_is_not_a_code(self):
        self.notes(metin='utf-8 kaydet.', plan='Plan-2 sonraki hafta.')
        self.assertEqual(self.found('utf-8 dosya')[:1], ['metin'])


class NameTest(Vault):
    def test_an_ending_after_an_apostrophe_is_not_a_word(self):
        self.notes(mustafa='Mustafa randevu salı 14:00.', ayse="Ayşe'nin randevusu çarşamba günü.", liste="Kaya'nın ve Ali'nin listesi, nin.")
        self.check((("Mustafa'nın randevusu ne zaman", ['mustafa']), ('MUSTAFA’NIN RANDEVUSU', ['mustafa'])))
        self.assertNotIn('liste', self.found("Mustafa'nın randevusu"))

    def test_a_name_with_an_apostrophe_keeps_its_second_part(self):
        self.notes(kitap="O'Reilly kitabı masada.", krem="L'Oréal kremi bitti.", kaya="Kaya'dakiler geldi, X'in payı ayrı.")
        self.check((('reilly kitabı', ['kitap']), ("o'reilly kitabı nerede", ['kitap']), ("L'Oréal kremi", ['krem'])))
        self.assertEqual(beyin_v3._tokens("Kaya'dakiler X'in C'deki"), {'kaya', 'x', 'c'})

    def test_one_alias_written_without_a_list(self):
        self.notes(ali='---\ntitle: Rıza Kaya\naliases: Alirıza\n---\nMuhasebeci, telefonu ofiste.',
                   veli='---\ntitle: Veli Can\naliases: "Koca Veli"\n---\nMarangoz.')
        self.assertEqual(self.found('Alirıza kim'), ['ali'])
        self.check((('Alirıza', ['ali']), ('koca veli kim', ['veli'])))


class IndexTest(Vault):
    def test_an_index_from_before_these_rules_is_built_again(self):
        import hashlib
        old = "Kütüphanesindeki notlarımızı güncellediler; running tests quickly İstanbul ŞEHİR 2026 kurulmalı metni claude Kaya'nın"
        # 1.0.77 stemmed "kütüphanesindeki" to "kutuphanesindek" and "telefonda" to "telefo".
        self.assertNotIn('kutuphanesindek', beyin_v3._tokens(old))
        self.assertNotEqual(beyin_v3_passage._PARAMS[2], hashlib.sha256(' '.join(sorted(
            (beyin_v3._tokens(old) - {'kutuphane'}) | {'kutuphanesindek'})).encode()).hexdigest()[:16])


if __name__ == '__main__':
    unittest.main()
