#!/usr/bin/env python3
"""A sentence as it is said aloud: numbers, times, money, units and initials written out in words.

Pyn's own voice (beyin_v3_ses, `dogal-ses`) reads words well and digits badly: it said "1.250 lira"
as "bir iki yüz elli", "%20" as "yüz yirmi" and "GB" as "gebeğ". So a sentence is given to it as a
person would read it out:

    Toplantı 14:30'da, 3.499,90 TL.  ->  Toplantı on dört otuzda, üç bin dört yüz doksan dokuz lira doksan kuruş.

Standard library only, and pure: the voice helper imports it (`beyin_v3_ses.WORKER_SOURCE`).
"""
import re

ONES = ('sıfır', 'bir', 'iki', 'üç', 'dört', 'beş', 'altı', 'yedi', 'sekiz', 'dokuz')
TENS = ('', 'on', 'yirmi', 'otuz', 'kırk', 'elli', 'altmış', 'yetmiş', 'seksen', 'doksan')
SCALES = ('', 'bin', 'milyon', 'milyar', 'trilyon')
ORDINALS = {'sıfır': 'sıfırıncı', 'bir': 'birinci', 'iki': 'ikinci', 'üç': 'üçüncü', 'dört': 'dördüncü', 'beş': 'beşinci',
            'altı': 'altıncı', 'yedi': 'yedinci', 'sekiz': 'sekizinci', 'dokuz': 'dokuzuncu', 'on': 'onuncu',
            'yirmi': 'yirminci', 'otuz': 'otuzuncu', 'kırk': 'kırkıncı', 'elli': 'ellinci', 'altmış': 'altmışıncı',
            'yetmiş': 'yetmişinci', 'seksen': 'sekseninci', 'doksan': 'doksanıncı', 'yüz': 'yüzüncü', 'bin': 'bininci',
            'milyon': 'milyonuncu', 'milyar': 'milyarıncı', 'trilyon': 'trilyonuncu'}
MONTHS = ('Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık')
# A currency: its name and its hundredth's.
MONEY = {'TL': ('lira', 'kuruş'), 'TRY': ('lira', 'kuruş'), '₺': ('lira', 'kuruş'), '$': ('dolar', 'sent'), 'USD': ('dolar', 'sent'),
         '€': ('avro', 'sent'), 'EUR': ('avro', 'sent'), '£': ('sterlin', 'peni'), 'GBP': ('sterlin', 'peni')}
# Units, only right after a number; the ones said "saatte … kilometre" apart.
UNITS = {'KB': 'kilobayt', 'kB': 'kilobayt', 'MB': 'megabayt', 'GB': 'gigabayt', 'TB': 'terabayt', 'Mbps': 'megabit', 'km': 'kilometre',
         'm': 'metre', 'cm': 'santimetre', 'mm': 'milimetre', 'km²': 'kilometrekare', 'm²': 'metrekare', 'm2': 'metrekare',
         'm³': 'metreküp', 'm3': 'metreküp', 'kg': 'kilo', 'g': 'gram', 'gr': 'gram', 'mg': 'miligram', 'lt': 'litre', 'L': 'litre',
         'ml': 'mililitre', '°C': 'derece', '°': 'derece', '°F': 'fahrenhayt', 'dk': 'dakika', 'sn': 'saniye', 'sa': 'saat',
         'ms': 'milisaniye', 'px': 'piksel', 'W': 'vat', 'kW': 'kilovat', 'kWh': 'kilovatsaat', 'V': 'volt', 'Hz': 'hertz',
         'MHz': 'megahertz', 'GHz': 'gigahertz', 'MP': 'megapiksel'}
PER_HOUR = {'km/sa': 'kilometre', 'km/h': 'kilometre', 'km/s': 'kilometre'}  # km/s: written for "saat" as often as for a second
SHORT = {'vb.': 've benzeri', 'vs.': 'vesaire', 'örn.': 'örneğin', 'Örn.': 'Örneğin', 'bkz.': 'bakınız', 'Bkz.': 'Bakınız',
         'Dr.': 'Doktor', 'Prof.': 'Profesör', 'Doç.': 'Doçent', 'Av.': 'Avukat', 'Sn.': 'Sayın'}
LETTERS = {'A': 'a', 'B': 'be', 'C': 'ce', 'Ç': 'çe', 'D': 'de', 'E': 'e', 'F': 'fe', 'G': 'ge', 'Ğ': 'yumuşak ge', 'H': 'he', 'I': 'ı',
           'İ': 'i', 'J': 'je', 'K': 'ka', 'L': 'le', 'M': 'me', 'N': 'ne', 'O': 'o', 'Ö': 'ö', 'P': 'pe', 'Q': 'kü', 'R': 're',
           'S': 'se', 'Ş': 'şe', 'T': 'te', 'U': 'u', 'Ü': 'ü', 'V': 've', 'W': 'dablyu', 'X': 'iks', 'Y': 'ye', 'Z': 'ze'}
# Initials with a vowel in them, still said letter by letter (NATO and ODTÜ are words). An I in one of these is an "i".
SPELLED = {'API', 'URL', 'USB', 'CPU', 'GPU', 'ABD', 'AB', 'AI', 'IP', 'IT', 'UI', 'UX', 'APK', 'IDE', 'CLI', 'İTÜ', 'YTÜ'}
VOWELS = 'aeıioöuü'
HARD = 'çfhkpsşt'

_NUM = r'\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+\.\d+|\d+(?:[.,]\d+)?'
_longest_first = lambda words: '|'.join(re.escape(one) for one in sorted(words, key=len, reverse=True))
_MONEY_SIGN = '[₺$€£]'
_NUMBER = re.compile(r"(?<![\w.,])(?:(?P<per>%\s?)|(?P<sign>" + _MONEY_SIGN + r")\s?)?(?P<num>" + _NUM + r")"
                     r"(?:(?P<pct>\s?%)|\s?(?P<unit>" + _longest_first([*MONEY, *UNITS, *PER_HOUR]) + r")(?![\w/²³]))?"
                     r"(?:'(?P<tail>[a-zçğıöşü]+)|(?P<nth>\.)(?=\s+[a-zçğıöşü])|(?P<bare>n?c[ıiuü][a-zçğıöşü]*|[ıiuü]nc[ıiuü][a-zçğıöşü]*))?(?!\w)")
_NTH = re.compile(r'^(?:[ıiuü]?n)?c[ıiuü]')


def cardinal(number):
    """A whole number in words: 1250 -> bin iki yüz elli."""
    if number == 0:
        return ONES[0]
    if number >= 1000 ** len(SCALES):
        return ' '.join(ONES[int(digit)] for digit in str(number))
    said, scale = [], 0
    while number:
        number, three = divmod(number, 1000)
        if three:
            hundreds, rest = divmod(three, 100)
            part = ([ONES[hundreds]] if hundreds > 1 else []) + (['yüz'] if hundreds else [])
            part += ([TENS[rest // 10]] if rest >= 10 else []) + ([ONES[rest % 10]] if rest % 10 else [])
            if scale:
                part = ([] if scale == 1 and three == 1 else part) + [SCALES[scale]]  # bin, not bir bin
            said = part + said
        scale += 1
    return ' '.join(said)


def ordinal(number):
    """bin iki yüz ellinci."""
    *before, last = cardinal(number).split()
    return ' '.join([*before, ORDINALS[last]])


def _digits(text):
    """A run of digits: its leading zeros said one by one (0532: sıfır beş yüz otuz iki)."""
    whole = text.lstrip('0')
    zeros = len(text) - len(whole)
    if not whole:
        return ' '.join([ONES[0]] * max(1, zeros))
    return ' '.join([ONES[0]] * zeros + [cardinal(int(whole))])


def _split(text):
    """(the whole part's digits, the fraction's, the word between): 1.250,5 · 1,250.50 · 1.5 · 3,5."""
    if re.fullmatch(r'\d{1,3}(?:,\d{3})+\.\d+', text):
        whole, fraction = text.replace(',', '').split('.')
        return whole, fraction, 'nokta'
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})+(?:,\d+)?', text):
        text = text.replace('.', '')
    for mark, word in ((',', 'virgül'), ('.', 'nokta')):
        if mark in text:
            whole, fraction = text.split(mark)
            return whole, fraction, word
    return text, '', ''


def quantity(text):
    """A number as it is written, in words: 3,5 -> üç buçuk; 3,05 -> üç virgül sıfır beş."""
    whole, fraction, word = _split(text)
    if not fraction or (word == 'virgül' and not fraction.strip('0')):
        return _digits(whole)
    if fraction == '5' and word == 'virgül' and int(whole):
        return _digits(whole) + ' buçuk'
    return ' '.join((_digits(whole), word, _digits(fraction)))


def _money(text, names):
    whole, fraction, _word = _split(text)
    if len(fraction) != 2:
        return quantity(text) + ' ' + names[0]
    said = [] if not int(whole) and int(fraction) else [_digits(whole), names[0]]
    return ' '.join(said + ([cardinal(int(fraction)), names[1]] if int(fraction) else []))


def with_suffix(word, suffix):
    """A word and the suffix written after its apostrophe, in the word's own sounds: TL'ye is said
    "liraya", 14:00'te "on dörtte", 4'e "dörde"."""
    if not suffix:
        return word
    last = next((letter for letter in reversed(word.lower()) if letter in VOWELS), 'e')
    vowel_end = word[-1].lower() in VOWELS
    if vowel_end and suffix[0] in VOWELS and len(suffix) == 1:
        suffix = 'y' + suffix
    elif not vowel_end and len(suffix) == 2 and suffix[0] in 'ys' and suffix[1] in VOWELS:
        suffix = suffix[1:]
    elif not vowel_end and re.fullmatch(r'n[ıiuü]n', suffix):
        suffix = suffix[1:]
    if suffix[0] in 'dt' and suffix[1:2] in ('a', 'e'):
        suffix = ('t' if word[-1].lower() in HARD else 'd') + suffix[1:]
    said = ''
    for part in re.split(r'(ki)', suffix):
        if part == 'ki' and said:  # "-ki" stays as it is: 14:30'daki
            said, last = said + part, 'i'
            continue
        for letter in part:
            if letter in 'ae':
                letter = last = 'a' if last in 'aıou' else 'e'
            elif letter in 'ıiuü':
                letter = last = {'a': 'ı', 'ı': 'ı', 'e': 'i', 'i': 'i', 'o': 'u', 'u': 'u', 'ö': 'ü', 'ü': 'ü'}[last]
            said += letter
    if word.endswith('dört') and said[0] in VOWELS:
        word = word[:-1] + 'd'
    return word + said


def _number(match):
    text, unit, tail = match['num'], match['unit'], match['tail'] or ''
    plain = text.replace('.', '') if re.fullmatch(r'\d{1,3}(?:\.\d{3})+', text) else text
    if match['per'] or match['pct']:
        return 'yüzde ' + with_suffix(quantity(text), tail)
    if match['sign']:
        return with_suffix(_money(text, MONEY[match['sign']]), tail) + (' ' + unit if unit else '')
    if unit in MONEY:
        return with_suffix(_money(text, MONEY[unit]), tail)
    if unit in PER_HOUR:
        return 'saatte ' + with_suffix(quantity(text) + ' ' + PER_HOUR[unit], tail)
    if unit:
        return with_suffix(quantity(text) + ' ' + UNITS[unit], tail)
    nth = match['bare'] or (tail if _NTH.match(tail) else '')
    if plain.isdigit() and (match['nth'] or nth) and int(plain) < 1000 ** len(SCALES):
        return ordinal(int(plain)) + _NTH.sub('', nth)
    if match['nth']:
        return quantity(text) + '.'
    return with_suffix(quantity(text), tail or match['bare'])


def _date(day, month, year, whole):
    day, month = int(day), int(month)
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return whole
    return '%s %s %s' % (cardinal(day), MONTHS[month - 1], cardinal(int(year)))


def _time(match):
    hour, minute, second = int(match['h']), int(match['m']), match['s']
    said = cardinal(hour)
    if minute or second:
        said += ' ' + _digits(match['m'] if minute else '0')
    if second and int(second):
        said += ' ' + _digits(second)
    return with_suffix(said, match['tail'])


def _initials(match):
    word, tail = match['word'], match['tail']
    foreign = word in SPELLED
    if not foreign and any(letter in 'AEIİOÖUÜ' for letter in word):
        return match[0]
    # As one word: said apart, "te be me me" came out as "te bemen".
    said = ''.join('i' if letter == 'I' and foreign else LETTERS[letter] for letter in word)
    return with_suffix(said, tail)


def _turkish(text):
    text = re.sub(r'(?<!\w)(\d{4})-(\d{1,2})-(\d{1,2})(?!\w)', lambda m: _date(m[3], m[2], m[1], m[0]), text)
    text = re.sub(r'(?<![\w./])(\d{1,2})([./])(\d{1,2})\2(\d{4})(?!\w)', lambda m: _date(m[1], m[3], m[4], m[0]), text)
    text = re.sub(r'(?<=[\d%])\s?[-–]\s?(?=[%\d])', ' ', text)  # 10-15 kişi: on on beş; a day and month alone (3.5) is as often a number
    text = re.sub(r"(?<![\w:.,])(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?::(?P<s>[0-5]\d))?(?:'(?P<tail>[a-zçğıöşü]+))?(?![\w:])", _time, text)
    text = re.sub(r"(?<=[Ss]aat )(?P<h>[01]?\d|2[0-3])\.(?P<m>[0-5]\d)(?P<s>)(?:'(?P<tail>[a-zçğıöşü]+))?(?![\w,])", _time, text)
    # A version, or an address: more than one dot, and not a number's thousands.
    text = re.sub(r'(?<![\w.,])[vV]?(\d+(?:\.\d+){2,})(?!\w|[.,]\d)',
                  lambda m: m[0] if re.fullmatch(r'\d{1,3}(?:\.\d{3})+', m[1]) else ' nokta '.join(_digits(one) for one in m[1].split('.')), text)
    text = re.sub(r'(?<!\w)([A-ZÇĞİÖŞÜ]{2,})(\d+)(?!\w)', r'\1 \2', text)          # MP3
    text = re.sub(r'(?<=\d)\s?[x×]\s?(?=\d)', ' çarpı ', text)
    text = re.sub(r'(?<=\d)\s?\+\s?(?=\d)', ' artı ', text)
    text = re.sub(r'(?<=\d)\s?=\s?(?=\d)', ' eşittir ', text)
    text = re.sub(r'(?<![\w/])(\d+)/(\d+)(?![\w/])', r'\1 bölü \2', text)
    text = re.sub(r'(?<![\w])[-−](?=[%₺$€£]?\d)', 'eksi ', text)
    text = re.sub(r'(?<!\w)\+(?=\d)', 'artı ', text)
    text = re.sub(r'[~≈]\s?(?=[%₺$€£]?\d)', 'yaklaşık ', text)
    text = re.sub(r'#(?=\d)', '', text)
    text = _NUMBER.sub(_number, text)
    text = re.sub(r"(?<!\w)(?:TL|₺)(?:'([a-zçğıöşü]+))?(?!\w)", lambda m: with_suffix('lira', m[1]), text)  # 3 milyon TL
    for short, said in SHORT.items():
        # The dot is the word's own; at a sentence's end (vb., vs.) it is that too.
        ends = r'(?=\s*$|\s+[A-ZÇĞİÖŞÜ])' if short[0] == 'v' else r'(?=\s*$)'
        text = re.sub(r'(?<!\w)' + re.escape(short) + '(' + ends + ')?', lambda m, said=said: said + ('.' if m[1] is not None else ''), text)
    text = re.sub(r"(?<!\w)(?P<word>[A-ZÇĞİÖŞÜ]{2,6})(?:'(?P<tail>[a-zçğıöşü]+))?(?!\w)", _initials, text)
    text = re.sub(r'\s?&\s?', ' ve ', text)
    text = re.sub(r'\s=\s', ' eşittir ', text)
    return re.sub(r'(?<=\w)/(?=\w)', ' ', text)  # ve/veya


def _english(text):
    """English the voice reads itself (2:30 PM, 3 meetings); what it did not: thousands and money."""
    number = r'(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{2}))?(?![\d,]*\d)'
    for sign, name, part in (('$', 'dollars', 'cents'), ('€', 'euros', 'cents'), ('£', 'pounds', 'pence')):
        text = re.sub(re.escape(sign) + number, lambda m: m[1].replace(',', '') + ' ' + name + (' and %d %s' % (int(m[2]), part) if int(m[2] or 0) else ''), text)
    text = re.sub(r'(?<![\w.,])\d{1,3}(?:,\d{3})+(?![\d,])', lambda m: m[0].replace(',', ''), text)
    text = re.sub(r'(?<=\d)\s?%', ' percent', text)
    return re.sub(r'\s?&\s?', ' and ', text)


def spoken(text, language='tr'):
    """The sentence as it is read aloud, in `language` ('tr' or 'en')."""
    text = str(text).replace('’', "'").replace('‘', "'").replace('\u00a0', ' ').replace('\u202f', ' ')
    text = _turkish(text) if language == 'tr' else _english(text)
    return re.sub(r'\s+', ' ', text).strip()
