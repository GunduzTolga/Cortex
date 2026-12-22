"""A sentence as Pyn says it aloud (beyin_v3_okunus): numbers, times, money, units and initials in words."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_okunus as okunus


class SpokenTest(unittest.TestCase):
    def said(self, pairs, language='tr'):
        for text, words in pairs:
            with self.subTest(text):
                self.assertEqual(okunus.spoken(text, language), words)

    def test_whole_numbers_and_their_order(self):
        for number, words in ((0, 'sıfır'), (10, 'on'), (100, 'yüz'), (101, 'yüz bir'), (1000, 'bin'), (1250, 'bin iki yüz elli'),
                              (2001, 'iki bin bir'), (1000000, 'bir milyon'), (3400250, 'üç milyon dört yüz bin iki yüz elli')):
            self.assertEqual(okunus.cardinal(number), words)
        self.assertEqual(okunus.cardinal(10 ** 15), 'bir ' + ' '.join(['sıfır'] * 15), 'past the names there are, digit by digit')
        for number, words in ((1, 'birinci'), (4, 'dördüncü'), (20, 'yirminci'), (101, 'yüz birinci'), (1000, 'bininci')):
            self.assertEqual(okunus.ordinal(number), words)

    def test_numbers_in_a_sentence(self):
        self.said((
            ('Toplam 1.250 kişi geldi.', 'Toplam bin iki yüz elli kişi geldi.'),
            ('Ortalama 3,5 çıktı.', 'Ortalama üç buçuk çıktı.'),
            ('Sonuç 3,05 oldu.', 'Sonuç üç virgül sıfır beş oldu.'),
            ('1. madde bitti.', 'birinci madde bitti.'),
            ('Toplam 5. Bunu da ekledim.', 'Toplam beş. Bunu da ekledim.'),
            ('10-15 kişi', 'on on beş kişi'),
            ('0532 123 45 67', 'sıfır beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi'),
            ('Sürüm 1.0.70, çıktı.', 'Sürüm bir nokta sıfır nokta yetmiş, çıktı.'),
            ('1920x1080 ekran', 'bin dokuz yüz yirmi çarpı bin seksen ekran'),
        ))

    def test_times_and_dates(self):
        self.said((
            ("Toplantı 14:30'da.", 'Toplantı on dört otuzda.'),
            ("Saat 14:00'te görüşelim.", 'Saat on dörtte görüşelim.'),
            ("09:05'te ararım.", 'dokuz sıfır beşte ararım.'),
            ('14:30-15:45 arası', 'on dört otuz on beş kırk beş arası'),
            ('24.12.2026 günü', 'yirmi dört Aralık iki bin yirmi altı günü'),
            ('2026-12-24 günü', 'yirmi dört Aralık iki bin yirmi altı günü'),
        ))

    def test_money_percent_and_units(self):
        self.said((
            ('Fiyatı 3.499,90 TL.', 'Fiyatı üç bin dört yüz doksan dokuz lira doksan kuruş.'),
            ("250 TL'ye aldım.", 'iki yüz elli liraya aldım.'),
            ('₺99,99', 'doksan dokuz lira doksan dokuz kuruş'),
            ('$20 verdi.', 'yirmi dolar verdi.'),
            ('%20 indirim', 'yüzde yirmi indirim'),
            ('%20-30 arası', 'yüzde yirmi otuz arası'),
            ('45% oldu', 'yüzde kırk beş oldu'),
            ('3,5 GB yer', 'üç buçuk gigabayt yer'),
            ('-5°C soğuk', 'eksi beş derece soğuk'),
            ('12 km/sa rüzgâr', 'saatte on iki kilometre rüzgâr'),
        ))

    def test_a_suffix_takes_the_sounds_of_the_word_said(self):
        self.said((
            ("4'e böl", 'dörde böl'),
            ("3'ü kaldı", 'üçü kaldı'),
            ("6'yı seç", 'altıyı seç'),
            ("2023'te", 'iki bin yirmi üçte'),
            ("3'üncü gün", 'üçüncü gün'),
            ("7'nci sırada", 'yedinci sırada'),
        ))

    def test_initials_are_said_by_letter_and_words_left_alone(self):
        self.said((
            ("PDF'i açtım.", 'pedefeyi açtım.'),
            ("TBMM'de", 'tebememede'),
            ('NATO toplantısı', 'NATO toplantısı'),
            ('ODTÜ mezunu', 'ODTÜ mezunu'),
            ('Elma, armut vb. Bunu gördüm.', 'Elma, armut ve benzeri. Bunu gördüm.'),
            ('Dr. Ahmet geldi.', 'Doktor Ahmet geldi.'),
        ))

    def test_a_sentence_of_words_is_left_as_it_is(self):
        self.said((('Merhaba, bugün nasılsın?', 'Merhaba, bugün nasılsın?'), ('', ''), ('  iki   boşluk ', 'iki boşluk')))

    def test_english_reads_digits_itself_thousands_and_money_apart(self):
        self.said((
            ('It costs $1,250.50 in total.', 'It costs 1250 dollars and 50 cents in total.'),
            ('1,000,000 users & 45% growth at 2:30 PM', '1000000 users and 45 percent growth at 2:30 PM'),
        ), 'en')


if __name__ == '__main__':
    unittest.main()
