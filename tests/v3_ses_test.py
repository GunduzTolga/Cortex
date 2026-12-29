"""Optional voice typing for yakala (beyin_v3_ses): words, install plan, helper protocol.

Offline and silent: nothing is installed, downloaded or recorded. The helper process is stood
in for by a small script that speaks the same protocol, and the installer's commands are
recorded instead of run.
"""
import base64
import gc
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock
import zipfile

from v3_package_helpers import require_numpy

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
import beyin_v3_ses as ses  # noqa: E402
import beyin_v3_yakala as yakala  # noqa: E402

REAL_REACHES = ses._reaches  # the tests that install stand in for it (setUp): the real one is tried on a stand-in urlopen
# Pyn's voice as the engine pins it, before NaturalVoiceTest stands in for its files.
REAL_PIN = dict(ses.PYN_FILES)

# The person's own LOCALAPPDATA as the run began, before any test moves it: what no test may time into.
PERSON_LOCALAPPDATA = os.environ.get('LOCALAPPDATA')
_TIMES_DIR = None


def setUpModule():
    """Every helper these tests start, in this process or as a child, times its steps into a file of the
    tests' own (ses.TIMES_ENV): on Windows the default is the person's %LOCALAPPDATA%\\beyin-v3\\sureler.jsonl,
    and a test run's `ses_modeli` and `yazi` lines would sit among a real machine's (the review of olcum/sure-gunlugu)."""
    global _TIMES_DIR
    _TIMES_DIR = tempfile.TemporaryDirectory(prefix='v3-sureler-modul-')
    os.environ[ses.TIMES_ENV] = str(Path(_TIMES_DIR.name) / ses.TIMES_FILE)


def tearDownModule():
    os.environ.pop(ses.TIMES_ENV, None)
    if _TIMES_DIR is not None:
        _TIMES_DIR.cleanup()



def popen_from(run):
    """A Popen stand-in made of a test's `run`: the command's output, there at once (pip's step)."""
    def popen(command, **_options):
        done = run(command)
        return types.SimpleNamespace(stdout=io.StringIO((done.stdout or '') + (done.stderr or '')),
                                     wait=lambda timeout=None: done.returncode, kill=lambda: None)
    return popen


class WordsTest(unittest.TestCase):
    def test_the_wake_phrase_is_heard_however_the_name_is_spelled(self):
        for said in ('Pyn, not al', 'pyn not al.', 'pin not al', 'Pın not al', 'hey pen not al lütfen', 'PİN NOT AL'):
            self.assertTrue(ses.wake_heard(said), said)
        for said in ('not al', 'pyn not', 'bunu not alma', 'pyn notları aç', 'pin kodunu al'):
            self.assertFalse(ses.wake_heard(said), said)

    def test_the_wake_listener_hears_a_grammar_of_the_phrase_and_its_sound_alikes(self):
        grammar = json.loads(ses.wake_grammar('pyn not al'))
        self.assertEqual(grammar[0], 'pyn not al')
        self.assertIn('pay not al', grammar, '"payn not al" as the small model hears it')
        self.assertIn('not al', grammar, 'the rest of the phrase alone: a real voice saying "payn" is mostly [unk] to it')
        self.assertEqual(grammar[-1], '[unk]', 'anything else is nothing')
        for heard in ('pay not al', 'bin not al', 'bayan not al'):
            self.assertTrue(ses.wake_heard(heard), heard)
        self.assertEqual(json.loads(ses.wake_grammar('hey pyn not al'))[1], 'hey pay not al', 'the name where it is in the phrase')

    def test_what_the_small_model_hears_is_the_phrase_a_candidate_for_whisper_or_nothing(self):
        for heard in ('pay not al', 'bin not al', 'pyn not al'):
            self.assertEqual(ses.wake_verdict(heard), 'soz', heard)
        for heard in ('[unk] not al', 'not al', '[unk] [unk] not al', 'pay [unk] not al'):
            self.assertEqual(ses.wake_verdict(heard), 'aday', heard)
        for heard in ('[unk]', '[unk] not', 'not [unk] al', 'pay', ''):
            self.assertIsNone(ses.wake_verdict(heard), heard)

    def test_whisper_hears_pyns_name_however_it_writes_it_and_no_other_word(self):
        for written in ('Pyn, not al.', 'Payn not al', 'Pain, not al.', 'Bayın not al.', 'Payın not al', 'Pin not al.',
                        'Pyn not al. Yarın toplantı var'):
            self.assertTrue(ses.wake_heard(written), written)
        for written in ('Bunu not al.', 'Bana not al.', 'Şunu not al', 'Onu not al', 'Not al.', 'Notları al.', ''):
            self.assertFalse(ses.wake_heard(written), written)

    def test_a_dictation_the_wake_phrase_began_starts_after_the_phrase(self):
        self.assertEqual(ses.without_wake('Al. Yarın toplantı var'), 'Yarın toplantı var', 'the end of "al" the recording caught')
        self.assertEqual(ses.without_wake('not al, yarın onda'), 'yarın onda')
        self.assertEqual(ses.without_wake('Payn, not al. Süt al'), 'Süt al', 'the name however written; the last "al" is a word')
        self.assertEqual(ses.without_wake('Pyn, not al'), '')
        for kept in ('Alışveriş listesi', 'Yarın onda', 'Notlar hazır'):
            self.assertEqual(ses.without_wake(kept), kept)

    def test_hey_pyn_is_heard_with_the_name_last(self):
        phrase = 'hey pyn'
        self.assertEqual(json.loads(ses.wake_grammar(phrase)), ['hey pyn', 'hey pay', 'hey bin', 'hey bayan', 'hey', '[unk]'])
        for written in ('Hey Pyne.', 'Hey Payne, yarın toplantı var', 'hey pin', 'Hey Pain!'):
            self.assertTrue(ses.wake_heard(written, phrase), written)
        for written in ('Hey, nasılsın?', 'Hey millet', 'Pyn hey', 'Çok heyecanlıyım'):
            self.assertFalse(ses.wake_heard(written, phrase), written)
        self.assertEqual(ses.wake_verdict('hey pay', phrase), 'soz')
        self.assertEqual(ses.wake_verdict('hey', phrase), 'aday', 'a "hey" alone: Whisper checks the name')
        self.assertIsNone(ses.wake_verdict('[unk]', phrase))
        self.assertEqual(ses.without_wake('Pyne, yarın toplantı var', phrase), 'yarın toplantı var', 'the name the recording caught')
        self.assertEqual(ses.without_wake('Hey Pyn, süt al', phrase), 'süt al')
        self.assertEqual(ses.without_wake('Yarın toplantı var', phrase), 'Yarın toplantı var')
        self.assertEqual(ses.wake_verdict('not al'), 'aday', '"Pyn, not al" as it was')

    def test_both_wake_phrases_at_once(self):
        both = 'ikisi'
        grammar = json.loads(ses.wake_grammar(both))
        for line in ('hey pyn', 'hey pay', 'hey', 'pyn not al', 'pay not al', 'not al'):
            self.assertIn(line, grammar)
        self.assertEqual(grammar[-1], '[unk]')
        self.assertEqual(len(grammar), len(set(grammar)), 'each once')
        for written in ('Hey Pyne.', 'Payn, not al.', 'Pin not al'):
            self.assertTrue(ses.wake_heard(written, both), written)
        for written in ('Hey, nasılsın?', 'Bunu not al.'):
            self.assertFalse(ses.wake_heard(written, both), written)
        self.assertEqual([ses.wake_verdict(heard, both) for heard in ('hey pay', 'not al', 'hey', '[unk]')], ['soz', 'aday', 'aday', None])
        self.assertEqual(ses.without_wake('Pyne, yarın toplantı var', both), 'yarın toplantı var')
        self.assertEqual(ses.without_wake('Al. Süt al', both), 'Süt al')
        self.assertEqual(ses.phrase_label(both), 'Hey Pyn ya da Pyn, not al')

    def test_hey_pyn_is_heard_however_whisper_joins_or_spells_it(self):
        # 1 November: "Hey Pyn" never opened the window on Windows. By default both phrases count
        # now, and the check takes the name as Whisper writes it, joined to "hey" too.
        self.assertEqual(ses.DEFAULTS['uyandirma_sozu'], 'ikisi')
        self.assertFalse(ses.DEFAULTS['uyandirma'], 'the microphone is still not listened to unless switched on')
        for written in ('Heypyn.', 'Heypin!', 'Hey pin.', 'Hey bin', 'Hey pay.', 'Heypayn', 'Hey, Pyn.', 'Heybin'):
            for phrase in ('hey pyn', 'ikisi'):
                self.assertTrue(ses.wake_heard(written, phrase), (phrase, written))
        for written in ('Heybet verici', 'Heyecanlıyım', 'Hey, nasılsın?', 'Heyy', 'Hey Aynur'):
            self.assertFalse(ses.wake_heard(written, 'ikisi'), written)
        self.assertEqual(ses.without_wake('Heypin, süt al', 'ikisi'), 'süt al', 'the phrase is not the note')
        self.assertEqual(ses.without_wake('Pyn, not al, yarın onda', 'ikisi'), 'yarın onda', 'the phrase said, whole')
        self.assertEqual(ses.without_wake('Hey Pyn, süt al', 'ikisi'), 'süt al')
        self.assertEqual(ses.without_wake('Heybet verici', 'ikisi'), 'Heybet verici')

    def test_a_word_that_only_sounds_like_pyn_is_neither_the_wake_phrase_nor_taken_off_a_note(self):
        # "Hey Pyn, …" then "Bin beş yüz lira market": the note was saved as "beş yüz lira market".
        for phrase in ('hey pyn', 'ikisi'):
            for kept in ('Bin lira ödedim.', 'Ayın sonunda ödeme var.', 'Bayan Ayşe aradı.', 'Payını ayır.', 'Pin kodunu değiştir.',
                         'Plan yap.'):
                self.assertEqual(ses.without_wake(kept, phrase), kept, (phrase, kept))
            for written in ('Pyn, yarın', 'Payn yarın', 'Pyne, yarın', 'Pain yarın', 'Payın, yarın', 'Payne, yarın', 'Hey Payne, yarın'):
                self.assertEqual(ses.without_wake(written, phrase), 'yarın', (phrase, written))
        # "aynen" is said all day: "Hey, aynen öyle" opened the window and recorded for 24 seconds.
        for said in ('Hey aynen', 'Hey Aynur', 'Hey Ayten', 'Hey ayna', 'Hey plan', 'Hey panik', 'Hey kayın', 'Hey payını'):
            self.assertFalse(ses.wake_heard(said, 'hey pyn'), said)
        for said in ('Hey Py', 'Hey Pyne.', 'Hey Payne', 'Hey Pain!', 'hey pin', 'Hey Paine.', 'Hey Bayn'):
            self.assertTrue(ses.wake_heard(said, 'hey pyn'), said)
        self.assertTrue(ses.wake_heard('Paine, not al.', 'pyn not al'))

    def test_the_picture_on_the_clipboard_is_added_by_voice(self):
        self.assertEqual(ses.command_of('Panodaki resmi ekle.'), ('resim_ekle', ''))
        self.assertEqual(ses.command_of('Pyn, resmi ekle'), ('resim_ekle', ''))
        self.assertEqual(ses.command_of('Bu hata tekrar çıktı, panodaki resmi ekle'), ('resim_ekle', 'Bu hata tekrar çıktı'), 'the longest phrase first')
        self.assertEqual(ses.command_of('Ekran görüntüsünü ekle'), ('resim_ekle', ''))
        self.assertEqual(ses.command_of('Resimler güzel olmuş'), (None, 'Resimler güzel olmuş'))

    def test_a_wake_phrase_is_named_as_it_is_said(self):
        self.assertEqual(ses.phrase_label('pyn not al'), 'Pyn, not al')
        self.assertEqual(ses.phrase_label('hey pyn'), 'Hey Pyn')
        self.assertEqual(ses.phrase_label(None), 'Hey Pyn ya da Pyn, not al', 'the default: both')

    def test_the_wake_phrase_is_a_setting_of_its_two(self):
        tmp = tempfile.TemporaryDirectory(prefix='v3-ses-soz-')
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / 'state'
        out = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(out), mock.patch.object(ses, 'restart_listener', return_value=False):
            ses.main(['ayar', '--uyandirma-sozu', 'hey pyn', '--json'], state=state)
        self.assertEqual(json.loads(out.getvalue())['uyandirma_sozu'], 'hey pyn')
        with self.assertRaises(SystemExit), mock.patch('sys.stderr', io.StringIO()):
            ses.main(['ayar', '--uyandirma-sozu', 'merhaba', '--json'], state=state)

    def test_the_processor_model_is_a_setting_of_its_own_and_starts_the_listener_again(self):
        tmp = tempfile.TemporaryDirectory(prefix='v3-ses-model-')
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / 'state'
        out = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(out), mock.patch.object(ses, 'restart_listener', return_value=True) as restarted:
            ses.main(['ayar', '--islemci-modeli', 'large-v3-turbo', '--json'], state=state)
        said = json.loads(out.getvalue())
        self.assertEqual((said['islemci_modeli'], said['dinleyici']), ('large-v3-turbo', True))
        self.assertEqual(restarted.call_count, 1, 'the helper loads the model it is given when it starts')
        config = ses.load_config(state)
        self.assertEqual((config['cpu_model'], config['model']), ('large-v3-turbo', ses.DEFAULTS['model']), 'the card\'s model is its own')
        with self.assertRaises(SystemExit), mock.patch('sys.stderr', io.StringIO()):
            ses.main(['ayar', '--islemci-modeli', 'medium', '--json'], state=state)
        # Set up on the processor with the large model before 1.0.32: the settings say the one it writes with now.
        ses.venv_python(state).parent.mkdir(parents=True, exist_ok=True)
        ses.venv_python(state).write_text('')
        (ses.ses_dir(state) / ses.MARKER).write_text(json.dumps({'motor': 'islemci', 'model': 'large-v3-turbo (işlemci)'}), encoding='utf-8')
        self.assertEqual(ses.status(state)['model'], 'large-v3-turbo (işlemci)')
        ses.save_config(state, dict(ses.load_config(state), cpu_model='small'))
        self.assertEqual(ses.status(state)['model'], 'small (işlemci)')

    def test_whisper_writing_the_phrase_joined_is_still_the_phrase(self):
        # Seen in the window: "Py notal. Şu an ne yapıyoruz?", the phrase left at the note's start.
        self.assertEqual(ses.without_wake('Py notal. Şu an ne yapıyoruz?'), 'Şu an ne yapıyoruz?')
        self.assertEqual(ses.without_wake('Notal, yarın onda'), 'yarın onda')
        self.assertTrue(ses.wake_heard('Py notal.'))
        self.assertTrue(ses.wake_heard('Payn notal'))
        self.assertFalse(ses.wake_heard('Bunu notal.'))
        self.assertEqual(ses.without_wake('Notalar hazır'), 'Notalar hazır', 'a word that only starts like it is a word')

    def test_kaydet_counts_at_the_end_sil_and_iptal_only_alone(self):
        self.assertEqual(ses.command_of('Toplantı notu, kaydet.'), ('kaydet', 'Toplantı notu'))
        self.assertEqual(ses.command_of('Kaydet'), ('kaydet', ''))
        self.assertEqual(ses.command_of('sil'), ('sil', ''))
        self.assertEqual(ses.command_of('Vazgeç.'), ('iptal', ''))
        self.assertEqual(ses.command_of('notu kaydettim'), (None, 'notu kaydettim'), 'a word that starts like a command is a word')
        self.assertEqual(ses.command_of('bu satırı sil'), (None, 'bu satırı sil'), 'sil inside a sentence is written')
        self.assertEqual(ses.command_of('   '), (None, ''))

    def test_a_deleting_command_said_alone_counts_as_whisper_writes_its_verb(self):
        # "hepsini sil diyorum, sürekli hepsini sildim yazıyor" (1 November): Whisper writes the verb as a text has it.
        for said in ('Hepsini sildim.', 'Tümünü sildim', 'Hepsini silin.', 'Hepsini siliyorum.', 'Hepsini temizledim.', 'Pyn, hepsini sildim.'):
            self.assertEqual(ses.command_of(said), ('sil', ''), said)
        self.assertEqual(ses.command_of('Son cümleyi sildim.'), ('cumle_sil', ''))
        self.assertEqual(ses.command_of('Son kelimeyi silin.'), ('kelime_sil', ''))
        # Never a negative, a one-word command, another word, or a sentence with more in it.
        for note in ('Hepsini silme.', 'Sildim.', 'Hepsini silah.', 'Dosyaların hepsini sildim.', 'Notu yazdım. Hepsini sildim.', 'Kaydettim.'):
            self.assertEqual(ses.command_of(note), (None, note), note)
        self.assertEqual(ses.command_of('Haftalık plan kaydı kaydet'), ('kaydet', 'Haftalık plan kaydı'))

    def test_pyn_kaydet_saves_and_the_name_is_not_written(self):
        self.assertEqual(ses.command_of('Toplantı yarın onda, Pyn kaydet.'), ('kaydet', 'Toplantı yarın onda'))
        self.assertEqual(ses.command_of('Pyn kaydet'), ('kaydet', ''))
        self.assertEqual(ses.command_of('pın, kaydet'), ('kaydet', ''))
        self.assertEqual(ses.command_of('Pyn sil'), ('sil', ''))
        self.assertEqual(ses.command_of('Pinpon oynadık, kaydet'), ('kaydet', 'Pinpon oynadık'), 'only the name itself is taken off')
        self.assertEqual(ses.command_of('Market listesi, Payn kaydet.'), ('kaydet', 'Market listesi'), 'the name as Whisper writes it')

    def test_the_window_takes_back_the_last_word_or_sentence(self):
        self.assertEqual(yakala.without_last_word("Toplantı yarın Ali'ye."), 'Toplantı yarın')
        self.assertEqual(yakala.without_last_word('tek'), '')
        self.assertEqual(yakala.without_last_sentence('Py notal. Şu an ne yapıyoruz? Bunların hepsini kay'), 'Py notal. Şu an ne yapıyoruz?')
        self.assertEqual(yakala.without_last_sentence('Bir. İki.'), 'Bir.')
        self.assertEqual(yakala.without_last_sentence('Kira 12.500 lira'), '', 'a full stop inside a number ends no sentence')
        self.assertEqual(yakala.without_last_sentence(''), '')

    def test_the_field_counts_the_lines_a_note_takes_wrapped(self):
        measure = lambda text: len(text) * 10
        self.assertEqual(yakala.wrapped_lines('', measure, 100), 1)
        self.assertEqual(yakala.wrapped_lines('kısa not', measure, 100), 1)
        self.assertEqual(yakala.wrapped_lines('bir iki üç dört beş altı', measure, 100), 3)
        self.assertEqual(yakala.wrapped_lines('a\nb', measure, 100), 2)
        self.assertEqual(yakala.wrapped_lines('x' * 35, measure, 100), 4, 'a word longer than the line breaks inside it')

    def test_the_panel_says_the_commands_by_the_words_set_for_them(self):
        line = yakala.spoken_commands_line(ses.DEFAULTS['komutlar'])
        self.assertEqual(line, 'Komutlar: “kaydet” · “resmi ekle” · “son kelimeyi sil” · “son cümleyi sil” · “hepsini sil” · “iptal”')
        self.assertEqual(yakala.spoken_commands_line({'kaydet': ['tamam'], 'sil': []}), 'Komutlar: “tamam”')
        self.assertEqual(yakala.spoken_commands_line({}), '')

    def test_the_last_word_or_sentence_is_taken_back_alone_or_at_the_end_everything_alone_or_set_apart_at_the_end(self):
        self.assertEqual(ses.command_of('Son kelimeyi sil.'), ('kelime_sil', ''))
        self.assertEqual(ses.command_of('Toplantı yarın saat beş, son kelimeyi sil'), ('kelime_sil', 'Toplantı yarın saat beş'))
        self.assertEqual(ses.command_of('Pyn, son cümleyi sil'), ('cumle_sil', ''))
        self.assertEqual(ses.command_of('Hayır öyle değil, son cümleyi sil.'), ('cumle_sil', 'Hayır öyle değil'))
        self.assertEqual(ses.command_of('Hepsini sil.'), ('sil', ''))
        self.assertEqual(ses.command_of('Pyn, hepsini sil'), ('sil', ''))
        # Pinned "only alone" until 1 November: said straight on after the note, without the 1.4 s pause
        # that makes it a sentence of its own, "hepsini sil" was written in and every try made the
        # note longer (1 November). At the end it now empties the field, the words before it with
        # it, once Whisper sets it apart (a full stop, a comma) or Pyn's name comes before it. Run on,
        # as in "Dosyaların hepsini sil", it is the note's own words; a bare "sil" still only alone.
        for said in ('Yarın markete gideceğim. Hepsini sil.', 'Yanlış oldu, tümünü sil', 'Bunu yazma! Hepsini temizle.',
                     'Toplantı yarın onda Pyn hepsini sil', 'Bir şey. Hepsini  sil'):
            self.assertEqual(ses.command_of(said), ('sil', ''), said)
        for note in ('Dosyaların hepsini sil', 'Son kelimeyi silmeyi unutma', 'son kelime güzeldi', 'Yanlış oldu. Sil.',
                     'Eski kayıtların tümünü sil'):
            self.assertEqual(ses.command_of(note), (None, note), note)

    def test_gonder_tamam_bitti_save_only_right_after_the_name(self):
        self.assertEqual(ses.command_of('Pyn, gönder.'), ('kaydet', ''))
        self.assertEqual(ses.command_of('Toplantı yarın onda, Pyn tamam'), ('kaydet', 'Toplantı yarın onda'))
        self.assertEqual(ses.command_of('Pin bitti.'), ('kaydet', ''))
        for note in ("Raporu Ali'ye gönder", 'Tamam', 'Proje bitti', 'tamam mı'):
            self.assertEqual(ses.command_of(note), (None, note), note)
        self.assertEqual(ses.command_of('Pyn gönder', after_name=[]), (None, 'Pyn gönder'), 'the list is a setting')

    def test_a_command_whisper_writes_a_little_otherwise_still_counts(self):
        # Turkish commands were missed when Whisper spaced them otherwise or dropped a suffix.
        self.assertEqual(ses.command_of('Toplantı notu, kayd et.'), ('kaydet', 'Toplantı notu'))
        self.assertEqual(ses.command_of('Pyn, kay det'), ('kaydet', ''))
        self.assertEqual(ses.command_of('Son cümle yi sil'), ('cumle_sil', ''))
        self.assertEqual(ses.command_of('Bugün hava güzel, son kelime sil'), ('kelime_sil', 'Bugün hava güzel'))
        self.assertEqual(ses.command_of('Pin, son kelime sil'), ('kelime_sil', ''))
        self.assertEqual(ses.command_of('Hepsi sil.'), ('sil', ''))
        self.assertEqual(ses.command_of('son cümleyi sil'), ('cumle_sil', ''), 'the exact words first')
        # "son kelimeyi sildim" said alone is the command since 1.0.44: Whisper writes "sil" so
        # (test_a_deleting_command_said_alone_counts_as_whisper_writes_its_verb). A passive is still a note.
        for note in ('notu kaydettim', 'Hepsi silindi', 'Son dakika sil', 'herkesi sil',
                     'Sunuma bir resim ekle', 'Listeye görüntü ekle'):
            self.assertEqual(ses.command_of(note), (None, note), note)

    def test_the_small_models_sound_alikes_are_turkish_words_in_a_note_not_the_name(self):
        # "bin", "pay", "bayan" stand for Pyn only to the wake listener; Whisper writes the name.
        for note in ("Ali'ye beş bin gönder", 'Fiyat on bin tamam', 'Kira bitti, pay bitti'):
            self.assertEqual(ses.command_of(note), (None, note), note)
        self.assertEqual(ses.command_of('Maaş on bin, kaydet'), ('kaydet', 'Maaş on bin'))
        self.assertEqual(ses.command_of('Bin kaydet'), ('kaydet', 'Bin'))
        self.assertTrue(ses.wake_heard('pay not al'), 'still the name to the wake listener')

    def test_what_whisper_makes_up_for_silence_is_never_a_note(self):
        for made_up in ('Altyazı M.K.', 'İzlediğiniz için teşekkürler.', 'Abone olmayı unutmayın!', '[BLANK_AUDIO]', '[Müzik]'):
            self.assertEqual(ses.clean_spoken(made_up), '', made_up)
        self.assertEqual(ses.clean_spoken(' Altyazı dosyasını düzelt '), 'Altyazı dosyasını düzelt')

    def test_what_whisper_makes_up_after_the_words_is_cut_so_kaydet_is_still_the_end(self):
        cleaned = ses.clean_spoken('Toplantı notu, Pyn kaydet. Altyazı M.K.')
        self.assertEqual(cleaned, 'Toplantı notu, Pyn kaydet')
        self.assertEqual(ses.command_of(cleaned), ('kaydet', 'Toplantı notu'))
        self.assertEqual(ses.clean_spoken('Merhaba [Müzik] dünya'), 'Merhaba dünya')
        prompt = ses.DEFAULTS['ipucu']
        self.assertEqual(ses.clean_spoken('Süt al. ' + prompt, prompt), 'Süt al', 'its prompt said back')
        self.assertEqual(ses.clean_spoken(prompt, prompt), '')
        self.assertEqual(ses.clean_spoken('Yarın konser var, müzik'), 'Yarın konser var, müzik', 'one word is a word')

    def test_what_whisper_writes_for_near_silence_is_dropped(self):
        prompt = ses.DEFAULTS['ipucu']
        for echo in ('Cortex, Pyn, yakala.', 'Pyn, yakala, kasa, not', 'not, makbuz, Claude, Codex.', 'Altyazı',
                     'İzlediğiniz için teşekkür ederiz.'):
            self.assertEqual(ses.clean_spoken(echo, prompt), '', echo)
        self.assertEqual(ses.clean_spoken('Claude, Codex.', prompt), 'Claude, Codex.', 'two of its words may be a note')
        self.assertEqual(ses.clean_spoken('Cortex kasa yakala', prompt), 'Cortex kasa yakala', 'not in its order: said')
        self.assertEqual(ses.clean_spoken('Pyn yakala kasa not al', prompt), 'Pyn yakala kasa not al', 'more than the prompt: said')
        # What faster-whisper says of each piece: sure nobody spoke, or unsure of its words.
        self.assertTrue(ses.made_up_segment(0.95, -0.2), 'very sure nobody spoke')
        self.assertTrue(ses.made_up_segment(0.7, -0.9), 'fairly sure nobody spoke, unsure of its words')
        self.assertTrue(ses.made_up_segment(0.1, -1.8), 'its words a guess')
        self.assertFalse(ses.made_up_segment(0.7, -0.3), 'fairly sure nobody spoke but sure of the words: kept')
        self.assertFalse(ses.made_up_segment(0.2, -0.6), 'speech')
        self.assertFalse(ses.made_up_segment(None, None), 'a piece it says nothing of is kept')
        self.assertFalse(ses.made_up_segment(True, 'x'), 'only numbers count')

    def test_what_is_said_goes_after_what_was_typed(self):
        self.assertEqual(yakala.with_spoken('', 'merhaba dünya'), 'merhaba dünya')
        self.assertEqual(yakala.with_spoken('Toplantı:', 'yarın onda'), 'Toplantı: yarın onda')
        self.assertEqual(yakala.with_spoken('aynı ', ''), 'aynı')


class SetupTest(unittest.TestCase):
    def setUp(self):
        # `kur` asks the disk before it starts (_disk_enough): not this machine's, whose free space is not the test's.
        disk = mock.patch.object(ses.shutil, 'disk_usage', lambda _path: types.SimpleNamespace(free=int(1e12)))
        disk.start()
        self.addCleanup(disk.stop)
        # And the addresses it downloads from (unreachable_hosts): never the real network's answer.
        reach = mock.patch.object(ses, '_reaches', lambda _host, timeout=None: True)
        reach.start()
        self.addCleanup(reach.stop)
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-')
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'

    def test_settings_are_their_defaults_until_changed_and_unknown_keys_are_dropped(self):
        config = ses.load_config(self.state)
        self.assertFalse(config['uyandirma'], 'the wake word starts off: the microphone is not listened to by default')
        # Once switched on, "Hey Pyn" and "Pyn, not al" both open the window: with only the second
        # listened for by default, "Hey Pyn" never did (1 November).
        self.assertEqual(config['uyandirma_sozu'], 'ikisi')
        (ses.ses_dir(self.state)).mkdir(parents=True)
        (ses.ses_dir(self.state) / ses.CONFIG).write_text(json.dumps({'uyandirma': True, 'yabanci': 1, 'komutlar': {'kaydet': ['tamam', 'kaydet']}}), encoding='utf-8')
        config = ses.load_config(self.state)
        self.assertTrue(config['uyandirma'])
        self.assertNotIn('yabanci', config)
        self.assertEqual(config['komutlar']['kaydet'], ['tamam', 'kaydet'])
        self.assertEqual(config['komutlar']['sil'], ses.DEFAULTS['komutlar']['sil'], 'the other commands keep their words')
        self.assertFalse(ses.installed(self.state))
        self.assertFalse(ses.usable(self.state))

    def test_listening_all_the_time_only_while_cortex_runs_and_the_person_allowed_it(self):
        # 21 October: the app quit, and "Hey Pyn" still opened a window - the listener starts with
        # Windows by itself. Once the desktop app has run here, its word decides.
        word = Path(self.tmp.name) / 'masaustu.json'
        on, off = {'uyandirma': True}, {'uyandirma': False}
        self.assertTrue(ses.wake_allowed(on, word), 'no desktop app here: the setting alone, as from the command line')
        self.assertFalse(ses.wake_allowed(off, word))
        say = lambda **fields: word.write_text(json.dumps(fields), encoding='utf-8')
        say(at=1000.0, dinle=True)
        self.assertTrue(ses.wake_allowed(on, word, moment=1005.0), 'the app runs, and the person allowed it')
        self.assertFalse(ses.wake_allowed(off, word, moment=1005.0), 'the setting still has to be on')
        self.assertFalse(ses.wake_allowed(on, word, moment=1000.0 + ses.DESKTOP_FRESH_SN + 1), 'an app that stopped saying it runs (it crashed)')
        say(at=1000.0, dinle=False)
        self.assertFalse(ses.wake_allowed(on, word, moment=1005.0), 'running, but not allowed')
        say(at=1000.0, dinle=True, kapali=True)
        self.assertFalse(ses.wake_allowed(on, word, moment=1005.0), 'the app quit')
        for broken in ('{', '[]', json.dumps({'at': 'dun', 'dinle': True}), json.dumps({'at': True, 'dinle': True}), json.dumps({'at': 1000.0, 'dinle': 'evet'})):
            word.write_text(broken, encoding='utf-8')
            self.assertFalse(ses.wake_allowed(on, word, moment=1005.0), broken)
        with mock.patch.dict(os.environ, {'LOCALAPPDATA': 'C:/Users/x/AppData/Local'}):
            self.assertEqual(ses.desktop_file(), Path('C:/Users/x/AppData/Local') / 'beyin-v3' / 'masaustu.json')

    def test_the_listener_says_whether_its_voice_is_loading_ready_or_failed(self):
        # For the desktop app to say "Pyn hazırlanıyor…" while a model loads and "Pyn hazır" after.
        word = Path(self.tmp.name) / 'dinleyici.json'
        ses.say_listener(word, ses='yukleniyor', model='', mesaj='', uyandirma=False)
        said = json.loads(word.read_text(encoding='utf-8'))
        self.assertEqual((said['ses'], said['surum'], said['pid']), ('yukleniyor', 1, os.getpid()))
        self.assertIsInstance(said['at'], float)
        ses.say_listener(word, ses='hazir', model='small (işlemci)', uyandirma=True)
        self.assertEqual(json.loads(word.read_text(encoding='utf-8'))['model'], 'small (işlemci)')
        self.assertEqual([one.name for one in word.parent.iterdir() if one.name.endswith('.tmp')], [], 'written whole')
        with mock.patch.dict(os.environ, {'LOCALAPPDATA': 'C:/Users/x/AppData/Local'}):
            self.assertEqual(ses.listener_file(), Path('C:/Users/x/AppData/Local') / 'beyin-v3' / 'dinleyici.json')

    def test_a_voice_helper_whose_model_would_not_load_is_started_again_later_not_never(self):
        # Before: "Ses hazırlanıyor…" for ever, until the listener started again with the computer.
        sent, started = [], []
        worker = types.SimpleNamespace(send=lambda command, **values: sent.append(command))
        link = yakala.VoiceLink(worker, start=lambda: started.append(1) or worker)
        self.assertEqual(link.word(), 'yukleniyor')
        self.assertTrue(link.heard({'olay': 'hata', 'neden': 'model', 'mesaj': 'no network'}, 100.0))
        self.assertEqual((link.ready, link.error, sent), (False, 'no network', ['kapat']), 'the helper without a model is ended')
        self.assertFalse(link.heard({'olay': 'hata', 'neden': 'mikrofon'}, 100.0), 'a microphone\'s trouble is not the model\'s')
        self.assertTrue(link.heard({'olay': 'bitti'}, 100.0))
        self.assertEqual(link.word(), 'hata')
        self.assertFalse(link.revive(105.0), 'not before its wait')
        self.assertTrue(link.revive(110.0))
        self.assertEqual((started, link.word()), ([1], 'yukleniyor'))
        link.heard({'olay': 'bitti'}, 200.0)
        self.assertEqual(link.retry_at, 220.0, 'twice as long the next time')
        link.revive(220.0)
        self.assertTrue(link.heard({'olay': 'hazir', 'aciklama': 'small (işlemci)'}, 230.0))
        self.assertEqual((link.word(), link.what, link.error, link.wait), ('hazir', 'small (işlemci)', '', link.FIRST_WAIT))
        for _ in range(10):
            link.heard({'olay': 'bitti'}, 0.0)
            link.revive(10 ** 6)
        self.assertEqual(link.wait, link.LONGEST_WAIT, 'never longer than five minutes')
        # A model being fetched is carried, for the settings' bar; ready, it is gone.
        self.assertTrue(link.heard({'olay': 'indiriliyor', 'mb': 120, 'toplam': 484}, 240.0))
        self.assertFalse(link.heard({'olay': 'indiriliyor', 'mb': 120, 'toplam': 484}, 241.0), 'the same, nothing new')
        self.assertEqual(link.progress, (120, 484))
        link.heard({'olay': 'hazir', 'aciklama': 'small (işlemci)'}, 250.0)
        self.assertIsNone(link.progress)
        alone = yakala.VoiceLink(worker)
        alone.heard({'olay': 'bitti'}, 0.0)
        self.assertFalse(alone.revive(10 ** 6), 'a link that cannot start a helper does not try')

        def gone():
            raise FileNotFoundError('venv yok')
        broken = yakala.VoiceLink(worker, start=gone)
        broken.heard({'olay': 'bitti'}, 0.0)
        self.assertTrue(broken.revive(10.0), 'tried, and the listener goes on')
        self.assertEqual((broken.word(), broken.retry_at), ('hata', 30.0), 'tried again later')
        self.assertIn('venv yok', broken.error)

    def test_the_listener_says_the_wake_phrase_is_listened_for_only_while_it_really_is(self):
        link = yakala.VoiceLink(types.SimpleNamespace(send=lambda *_a, **_k: True), start=lambda: None)
        link.heard({'olay': 'hazir', 'aciklama': 'small (işlemci)'}, 0.0)
        self.assertFalse(link.listens(), 'ready, but the wake listener has not heard its microphone yet')
        self.assertTrue(link.heard({'olay': 'uyandirma', 'durum': 'dinliyor'}, 1.0))
        self.assertTrue(link.listens())
        trouble = {'olay': 'uyandirma', 'durum': 'sorun', 'neden': 'sessiz', 'mesaj': 'mikrofon yalnız sessizlik veriyor'}
        self.assertTrue(link.heard(trouble, 2.0))
        self.assertEqual((link.listens(), link.wake_problem, link.wake_message), (False, 'sessiz', 'mikrofon yalnız sessizlik veriyor'))
        self.assertFalse(link.heard(trouble, 3.0), 'nothing new')
        link.heard({'olay': 'uyandirma', 'durum': 'sorun', 'neden': 'bilinmeyen'}, 4.0)
        self.assertIsNone(link.wake_problem, 'only the reasons the desktop app knows')
        link.heard({'olay': 'bitti'}, 5.0)
        self.assertEqual((link.wake, link.wake_problem, link.wake_message), (None, None, ''), 'a new helper says it anew')
        link.progress = (10, 150)
        self.assertTrue(link.heard({'olay': 'denetci', 'hazir': True}, 6.0), 'the checker fetched: no bar left behind')
        self.assertIsNone(link.progress)

    def test_a_model_being_fetched_is_said_as_it_comes_not_one_line_for_minutes(self):
        progress = Path(self.tmp.name) / ses.PROGRESS_FILE
        said = []

        def heard(line, wait=5.0):
            # Each value is waited for, not a fixed sleep: a slow machine's watcher reads late.
            deadline = time.monotonic() + wait
            while line not in said and time.monotonic() < deadline:
                time.sleep(0.01)
            return line in said
        with ses.relayed_progress(progress, said.append, every=0.01):
            for done, line in ((0, '  %0 (0 / 484 MB)'), (120, '  %24 (120 / 484 MB)'), (242, '  %50 (242 / 484 MB)')):
                progress.write_text(json.dumps({'mb': done, 'toplam': 484}), encoding='utf-8')
                self.assertTrue(heard(line), line)
            progress.write_text(json.dumps({'mb': 243, 'toplam': 484}), encoding='utf-8')  # still 50%
            time.sleep(0.1)
            progress.write_text(json.dumps({'mb': 484, 'toplam': 484}), encoding='utf-8')
            self.assertTrue(heard('  %100 (484 / 484 MB)'))
        self.assertEqual(said, ['  %0 (0 / 484 MB)', '  %24 (120 / 484 MB)', '  %50 (242 / 484 MB)', '  %100 (484 / 484 MB)'], 'each new percent once')
        progress.write_text('{', encoding='utf-8')
        with ses.relayed_progress(progress, said.append, every=0.02):
            time.sleep(0.08)
        self.assertEqual(len(said), 4, 'a half-written file says nothing')

    def test_the_processor_writes_with_a_quick_model_and_says_what_it_downloads(self):
        self.assertEqual(ses.DEFAULTS['cpu_model'], 'small', 'large-v3-turbo took half a minute a sentence on a laptop')
        self.assertIn(ses.DEFAULTS['cpu_model'], ses.CPU_MODELS)
        self.assertEqual(ses.download_size('islemci', ses.DEFAULTS), '0,7', 'small and the wake phrase\'s checker')
        self.assertEqual(ses.download_size('islemci', dict(ses.DEFAULTS, cpu_model='large-v3-turbo')), '1,8')
        self.assertEqual(ses.download_size('cuda', ses.DEFAULTS), '1,8', '"Hey Pyn" is recognised with the small model there too')
        self.assertEqual(ses.download_size('cuda', dict(ses.DEFAULTS, uyandirma_sozu='pyn not al')), '1,6')
        self.assertEqual(ses.download_size('vulkan', ses.DEFAULTS), '1,8', 'with the wake phrase\'s checker for the processor')

    def test_commands_saved_as_the_old_defaults_get_the_new_words_ones_chosen_stay(self):
        ses.ses_dir(self.state).mkdir(parents=True)
        path = ses.ses_dir(self.state) / ses.CONFIG
        path.write_text(json.dumps({'komutlar': {'kaydet': ['kaydet'], 'sil': ['sil', 'temizle'], 'iptal': ['iptal', 'vazgeç']}}), encoding='utf-8')
        config = ses.load_config(self.state)
        self.assertIn('hepsini sil', config['komutlar']['sil'], 'every older settings file holds the old default')
        self.assertEqual(config['komutlar']['kelime_sil'], ['son kelimeyi sil'])
        path.write_text(json.dumps({'komutlar': {'sil': ['temizle']}}), encoding='utf-8')
        self.assertEqual(ses.load_config(self.state)['komutlar']['sil'], ['temizle'], 'a list someone chose is theirs')

    def ayar(self, *args):
        out = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(out), mock.patch.object(ses, 'restart_listener', return_value=False):
            ses.main(['ayar', *args, '--json'], state=self.state)
        return json.loads(out.getvalue())

    def test_the_commands_words_are_a_setting_checked_before_they_are_kept(self):
        result = self.ayar('--komutlar', json.dumps({'kaydet': ['kaydet', ' Tamamdır  '], 'kelime_sil': ['geri al'],
                                                     'adla_kaydet': ['yolla']}, ensure_ascii=False))
        self.assertEqual(result['komutlar']['kaydet'], ['kaydet', 'Tamamdır'])
        self.assertEqual(result['komutlar']['kelime_sil'], ['geri al'])
        self.assertEqual(result['komutlar']['sil'], ses.DEFAULTS['komutlar']['sil'], 'what was not given stays')
        self.assertEqual(result['adla_kaydet'], ['yolla'])
        config = ses.load_config(self.state)
        self.assertEqual(ses.command_of('Bugün bitti, tamamdır', config['komutlar'], config['adla_kaydet']), ('kaydet', 'Bugün bitti'))
        for wrong, why in (({'kaydet': ['sil']}, 'iki komutta'), ({'uydur': ['x']}, 'Bilinmeyen'), ({'sil': ['a' * 41]}, 'uzun'),
                           ({'sil': 'sil'}, 'liste'), ({'sil': ['...']}, 'kelime')):
            with self.assertRaises(SystemExit) as raised:
                self.ayar('--komutlar', json.dumps(wrong))
            self.assertIn(why, str(raised.exception), wrong)
        self.assertEqual(ses.load_config(self.state)['komutlar']['kaydet'], ['kaydet', 'Tamamdır'], 'a refused change keeps nothing')
        reset = self.ayar('--varsayilan-komutlar')
        self.assertEqual((reset['komutlar'], reset['adla_kaydet']), (ses.DEFAULTS['komutlar'], ses.DEFAULTS['adla_kaydet']))

    def test_a_microphones_name_is_whole_and_without_the_word_microphone_around_it(self):
        names = ['Microsoft Sound Mapper - Input', 'Microphone (HyperX Cloud III Wi', 'Microphone (HyperX Cloud III Wireless)']
        self.assertEqual(ses.mic_label('Microphone (HyperX Cloud III Wi', names), 'HyperX Cloud III Wireless', 'MME cuts at 31 letters')
        self.assertEqual(ses.mic_label('Mikrofon (USB Audio)'), 'USB Audio')
        self.assertEqual(ses.mic_label('Headset Microphone'), 'Headset Microphone')
        self.assertEqual(ses.mic_label(''), '')

    def test_the_plan_picks_a_python_with_wheels_and_adds_cuda_only_with_an_nvidia_card(self):
        calls = []
        python313 = Path(self.tmp.name) / 'Python313' / 'python.exe'
        python313.parent.mkdir()
        python313.write_bytes(b'')

        def run(command, **_options):
            calls.append(command)
            if command[:2] == ['py', '-3.12']:
                return subprocess.CompletedProcess(command, 1, '', 'not installed')
            if command[:2] == ['py', '-3.13']:
                return subprocess.CompletedProcess(command, 0, str(python313) + '\n', '')
            if command[0] == 'nvidia-smi':
                return subprocess.CompletedProcess(command, 0, 'GPU 0: RTX', '')
            return subprocess.CompletedProcess(command, 1, '', '')

        found = {'py': 'C:\\Windows\\py.exe', 'nvidia-smi': 'C:\\nvidia-smi.exe'}
        plan = ses.install_plan(self.state, which=found.get, run=run)
        if os.name == 'nt':
            self.assertEqual(plan['python'], str(python313), '3.12 missing, 3.13 next')
        self.assertTrue(plan['ekran_karti'])
        self.assertIn('nvidia-cublas-cu12', plan['paketler'])
        self.assertTrue(plan['klasor'].endswith(ses.SES_DIR), 'everything under state/ses, outside the vault')
        self.assertEqual(plan['motor'], 'cuda')
        plan = ses.install_plan(self.state, which={'py': None}.get, run=run, system=self.tmp.name)
        self.assertFalse(plan['ekran_karti'])
        self.assertEqual(plan['motor'], 'islemci')
        self.assertNotIn('nvidia-cublas-cu12', plan['paketler'])
        self.assertIn('faster-whisper>=1.2', plan['paketler'])

    @unittest.skipUnless(os.name == 'nt', 'graphics cards are looked up the Windows way')
    def test_an_amd_or_intel_arc_card_with_vulkan_writes_with_whisper_cpp_and_integrated_intel_does_not(self):
        system = Path(self.tmp.name) / 'Windows'
        cards = []

        def run(command, **_options):
            if command[0] == 'powershell':
                return subprocess.CompletedProcess(command, 0, '\n'.join(cards) + '\n', '')
            return subprocess.CompletedProcess(command, 1, '', '')

        cards[:] = ['AMD Radeon(TM) Graphics', 'AMD Radeon RX 7800 XT']
        self.assertEqual(ses.engine_for(which={}.get, run=run, system=system), 'islemci', 'no Vulkan loader, no Vulkan')
        (system / 'System32').mkdir(parents=True)
        (system / 'System32' / 'vulkan-1.dll').write_bytes(b'')
        self.assertEqual(ses.engine_for(which={}.get, run=run, system=system), 'vulkan')
        plan = ses.install_plan(self.state, which={}.get, run=run, system=system)
        self.assertEqual(plan['paketler'], list(ses.FASTER_PACKAGES) + list(ses.BASE_PACKAGES) + list(ses.DECODE_PACKAGES),
                         'whisper.cpp writes, faster-whisper only where the card will not start; no CUDA')
        cards[:] = ['Intel(R) Arc(TM) A770 Graphics']
        self.assertEqual(ses.engine_for(which={}.get, run=run, system=system), 'vulkan')
        cards[:] = ['Intel(R) UHD Graphics 770', 'Intel(R) Iris(R) Xe Graphics']
        self.assertEqual(ses.engine_for(which={}.get, run=run, system=system), 'islemci')
        nvidia = {'nvidia-smi': 'C:\\nvidia-smi.exe'}.get
        found = lambda command, **_options: subprocess.CompletedProcess(command, 0, 'GPU 0: RTX', '')
        self.assertEqual(ses.engine_for(which=nvidia, run=found, system=system), 'cuda', 'an NVIDIA card goes first')
        ses.save_config(self.state, dict(ses.load_config(self.state), motor='islemci'))
        self.assertEqual(ses.install_plan(self.state, which={}.get, run=run, system=system)['motor'], 'islemci', 'a chosen engine wins')

    def test_the_engine_in_use_is_the_chosen_one_else_the_installed_one_and_a_1_0_8_install_keeps_cuda(self):
        folder = ses.ses_dir(self.state)
        folder.mkdir(parents=True)
        self.assertEqual(ses.engine_in_use(self.state), 'islemci', 'nothing installed: the processor')
        (folder / ses.MARKER).write_text(json.dumps({'schema': 1, 'ekran_karti': True}), encoding='utf-8')
        self.assertEqual(ses.engine_in_use(self.state), 'cuda', 'before engines, the NVIDIA flag said CUDA')
        (folder / ses.MARKER).write_text(json.dumps({'schema': 1, 'motor': 'vulkan', 'ekran_karti': True}), encoding='utf-8')
        self.assertEqual(ses.engine_in_use(self.state), 'vulkan')
        ses.save_config(self.state, dict(ses.load_config(self.state), motor='islemci'))
        self.assertEqual(ses.engine_in_use(self.state), 'islemci')

    def test_install_builds_the_environment_fetches_both_models_and_says_each_step(self):
        archive = Path(self.tmp.name) / 'vosk.zip'
        with zipfile.ZipFile(archive, 'w') as zipped:
            zipped.writestr('vosk-model-small-tr-0.3/am/final.mdl', b'model')
        commands, said = [], []

        def run(command, **_options):
            commands.append(command)
            if '-m' in command and 'venv' in command:
                python = ses.venv_python(self.state)
                python.parent.mkdir(parents=True, exist_ok=True)
                python.write_text('')
            if '--indir' in command:
                return subprocess.CompletedProcess(command, 0, 'large-v3-turbo (işlemci)\n', '')
            return subprocess.CompletedProcess(command, 0, '', '')

        def download(url, target, say=None):
            self.assertTrue(url.startswith('https://'))
            copy = target.with_name('indirilen.zip')
            copy.write_bytes(archive.read_bytes())
            return copy

        result = ses.install(self.state, say=said.append, run=run, download=download, which={}.get, popen=popen_from(run))
        self.assertEqual(result['model'], 'large-v3-turbo (işlemci)')
        self.assertTrue(ses.installed(self.state))
        self.assertTrue((ses.ses_dir(self.state) / ses.VOSK_DIR / 'am/final.mdl').is_file(), 'the archive’s top folder is the model folder')
        pip = next(c for c in commands if 'pip' in c)
        self.assertIn('faster-whisper>=1.2', pip)
        self.assertIn('vosk>=0.3.45', pip)
        fetch = next(c for c in commands if '--indir' in c)
        self.assertIn('--scripts', fetch, 'the Whisper model is fetched by the install, not by the first word')
        self.assertTrue(any('Whisper' in line for line in said))
        self.assertFalse((ses.ses_dir(self.state) / 'indirilen.zip').exists(), 'the archive is removed')
        self.assertEqual(ses.uninstall(self.state)['status'], 'kaldirildi')
        self.assertFalse(ses.ses_dir(self.state).exists())

    def vulkan_install(self, fetched, build=None):
        """An install with the Vulkan engine chosen; downloads and commands recorded, not run."""
        ses.save_config(self.state, dict(ses.load_config(self.state), motor='vulkan'))
        (ses.ses_dir(self.state) / ses.VOSK_DIR).mkdir(parents=True, exist_ok=True)  # the wake model is not this test's
        commands, said = [], []

        def run(command, **_options):
            commands.append(command)
            if '-m' in command and 'venv' in command:
                python = ses.venv_python(self.state)
                python.parent.mkdir(parents=True, exist_ok=True)
                python.write_text('')
            if '--indir' in command:
                engine = json.loads((ses.ses_dir(self.state) / ses.MARKER).read_text(encoding='utf-8'))['motor']
                return subprocess.CompletedProcess(command, 0, 'large-v3-turbo (%s)\n' % engine, '')
            return subprocess.CompletedProcess(command, 0, '', '')

        def download_checked(url, target, sha256, say=print):
            fetched.append((url, sha256))
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_bytes(build.read_bytes() if url == ses.VULKAN_BUILD['url'] else b'ggml')
            return target

        result = ses.install(self.state, say=said.append, run=run, download=None, which={}.get, download_checked=download_checked,
                             popen=popen_from(run))
        return result, next(c for c in commands if 'pip' in c), said

    def test_with_whisper_cpp_in_place_the_vulkan_install_fetches_its_model_by_digest(self):
        exe = ses.server_exe(self.state)
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b'MZ')  # a build put there by hand, as before the pre-release is published
        fetched = []
        result, pip, _said = self.vulkan_install(fetched)
        self.assertEqual((result['motor'], result['model']), ('vulkan', 'large-v3-turbo (vulkan)'), 'the trial load ran on Vulkan')
        self.assertEqual(fetched, [(ses.GGML_MODEL['url'], ses.GGML_MODEL['sha256'])])
        self.assertIn('faster-whisper>=1.2', pip, 'a card that will not start leaves the processor\'s quick model writing, '
                                                  'not whisper.cpp\'s large-v3-turbo on the processor')
        self.assertIn('vosk>=0.3.45', pip)
        self.assertEqual(ses.engine_in_use(self.state), 'vulkan')

    def test_an_install_with_the_earlier_full_model_fetches_the_lighter_one_then_removes_the_earlier(self):
        # 30 October: the full large-v3-turbo (1.6 GB) gave way to its q8_0, about half of it, as it was
        # all read onto the card before the voice could start. Set up before, an install keeps writing
        # with the earlier file until `kur` has the pinned one in its place.
        exe = ses.server_exe(self.state)
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b'MZ')
        earlier = ses.ses_dir(self.state) / ses.GGML_DIR / ses.GGML_EARLIER[0]
        earlier.parent.mkdir(parents=True)
        earlier.write_bytes(b'eski')
        self.assertEqual(ses.ggml_in_place(self.state), earlier, 'written with until the lighter one is in place')
        fetched = []
        _result, _pip, said = self.vulkan_install(fetched)
        self.assertEqual(fetched, [(ses.GGML_MODEL['url'], ses.GGML_MODEL['sha256'])])
        self.assertTrue(any('870 MB' in line for line in said), said)
        self.assertFalse(earlier.exists(), 'the earlier 1.6 GB file is removed once the lighter one is in')
        self.assertEqual(ses.ggml_in_place(self.state), ses.ggml_model(self.state))

    def test_a_failed_fetch_of_the_lighter_model_leaves_the_earlier_one_writing(self):
        exe = ses.server_exe(self.state)
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b'MZ')
        earlier = ses.ses_dir(self.state) / ses.GGML_DIR / ses.GGML_EARLIER[0]
        earlier.parent.mkdir(parents=True)
        earlier.write_bytes(b'eski')

        def failing(url, target, sha256, say=print):
            raise OSError('bağlantı koptu')

        with self.assertRaises(OSError):
            ses._vulkan_ready(self.state, lambda _line: None, failing)
        self.assertTrue(earlier.is_file(), 'kept: the voice still writes with it')
        self.assertEqual(ses.ggml_in_place(self.state), earlier)

    def test_the_status_says_when_the_card_writes_with_the_earlier_larger_model(self):
        ses.save_config(self.state, dict(ses.load_config(self.state), motor='vulkan'))
        python = ses.venv_python(self.state)
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text('')
        (ses.ses_dir(self.state) / ses.MARKER).write_text(json.dumps({'schema': 1, 'motor': 'vulkan'}), encoding='utf-8')
        folder = ses.ses_dir(self.state) / ses.GGML_DIR
        folder.mkdir(parents=True)
        (folder / ses.GGML_EARLIER[0]).write_bytes(b'eski')
        self.assertTrue(ses.status(self.state)['eski_model'], 'the settings offer the lighter one')
        with mock.patch.dict(ses.GGML_MODEL, boyut=4):
            ses.ggml_model(self.state).write_bytes(b'yeni')
            self.assertFalse(ses.status(self.state)['eski_model'], 'the pinned one whole: written with, nothing to fetch')

    def test_whisper_cpp_comes_from_its_pre_release_and_without_one_the_processor_writes(self):
        fetched = []
        with mock.patch.dict(ses.VULKAN_BUILD, sha256=None):
            result, pip, said = self.vulkan_install(fetched)
        self.assertEqual(result['motor'], 'islemci')
        self.assertIn('faster-whisper>=1.2', pip, 'the processor writes with faster-whisper')
        self.assertTrue(any('İşlemciye' in line for line in said))
        self.assertEqual(fetched, [], 'nothing fetched for an engine that is not used')
        build = Path(self.tmp.name) / 'whisper-vulkan-win-x64.zip'
        with zipfile.ZipFile(build, 'w') as zipped:  # as the workflow packs it: the files at the top
            zipped.writestr(ses.SERVER_EXE, b'MZ')
            zipped.writestr('LICENSE-whisper.cpp.txt', b'MIT')
        fetched.clear()
        with mock.patch.dict(ses.VULKAN_BUILD, sha256='ab' * 32):
            result, _pip, _said = self.vulkan_install(fetched, build)
        self.assertEqual(result['motor'], 'vulkan')
        self.assertEqual(fetched[0], (ses.VULKAN_BUILD['url'], 'ab' * 32), 'the build is checked by its digest')
        self.assertTrue(ses.server_exe(self.state).is_file())
        self.assertFalse((ses.ses_dir(self.state) / 'whisper-vulkan.zip').exists(), 'the archive is removed')

    def test_the_build_the_app_carries_is_used_without_a_download(self):
        # 30 October: the release the build is published in answered 404 (a private repository), and a first
        # install on an AMD card went to the processor. The desktop app carries the build; it is checked by its digest.
        build = Path(self.tmp.name) / 'whisper-vulkan-win-x64.zip'
        with zipfile.ZipFile(build, 'w') as zipped:
            zipped.writestr(ses.SERVER_EXE, b'MZ')
            zipped.writestr('LICENSE-whisper.cpp.txt', b'MIT')
        digest = hashlib.sha256(build.read_bytes()).hexdigest()
        fetched = []
        with mock.patch.dict(ses.VULKAN_BUILD, sha256=digest), mock.patch.dict(os.environ, {ses.VULKAN_BUNDLE_ENV: str(build)}):
            result, _pip, said = self.vulkan_install(fetched)
        self.assertEqual(result['motor'], 'vulkan')
        self.assertEqual(fetched, [(ses.GGML_MODEL['url'], ses.GGML_MODEL['sha256'])], 'only the model is downloaded')
        self.assertTrue(ses.server_exe(self.state).is_file())
        self.assertTrue(any('uygulamayla gelen paketten' in line for line in said), said)

    def test_a_carried_build_with_another_digest_is_not_used(self):
        build = Path(self.tmp.name) / 'whisper-vulkan-win-x64.zip'
        with zipfile.ZipFile(build, 'w') as zipped:
            zipped.writestr(ses.SERVER_EXE, b'MZ')
        other = Path(self.tmp.name) / 'baska.zip'
        other.write_bytes(b'not the build')
        fetched = []
        with mock.patch.dict(ses.VULKAN_BUILD, sha256=hashlib.sha256(build.read_bytes()).hexdigest()), \
                mock.patch.dict(os.environ, {ses.VULKAN_BUNDLE_ENV: str(other)}):
            result, _pip, _said = self.vulkan_install(fetched, build)
        self.assertEqual(result['motor'], 'vulkan')
        self.assertEqual(fetched[0][0], ses.VULKAN_BUILD['url'], 'downloaded, as the carried one was not the pinned build')

    def test_a_failed_reinstall_leaves_the_working_install_as_it_was(self):
        folder = ses.ses_dir(self.state)
        (folder / ses.VOSK_DIR).mkdir(parents=True)
        before = json.dumps({'schema': 1, 'motor': 'islemci', 'ekran_karti': False, 'model': 'small (işlemci)'})
        (folder / ses.MARKER).write_text(before, encoding='utf-8')
        python = ses.venv_python(self.state)
        python.parent.mkdir(parents=True)
        python.write_text('')

        def run(command, **_options):
            failed = '--indir' in command
            return subprocess.CompletedProcess(command, 1 if failed else 0, '', 'CUDA failed' if failed else '')

        with self.assertRaises(RuntimeError):
            ses.install(self.state, say=lambda _text: None, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
        self.assertEqual((folder / ses.MARKER).read_text(encoding='utf-8'), before)

    def test_a_download_whose_digest_does_not_match_never_takes_the_name(self):
        folder = Path(self.tmp.name) / 'indirme'
        target = folder / 'model.bin'

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

        with mock.patch('urllib.request.urlopen', lambda url, timeout: Response(b'not the model')):
            with self.assertRaises(ValueError):
                ses._download_checked('https://example.invalid/model.bin', target, '0' * 64)
        self.assertEqual(list(folder.iterdir()), [], 'neither the name nor a partial file is left')
        with self.assertRaises(ValueError):
            ses._download_checked('http://example.invalid/model.bin', target, None)

    def test_a_big_download_says_how_far_it_is_and_the_install_says_each_step_as_a_line(self):
        data = os.urandom(3 << 20)

        class Response(io.BytesIO):
            headers = {'Content-Length': str(len(data))}

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

        import hashlib
        said = []
        with mock.patch('urllib.request.urlopen', lambda url, timeout: Response(data)):
            ses._download_checked('https://example.invalid/m.bin', Path(self.tmp.name) / 'm.bin', hashlib.sha256(data).hexdigest(), said.append)
        self.assertEqual(said[-1].strip(), '%100 (3 / 3 MB)')
        self.assertLessEqual(len(said), 10, 'a tenth at a time, not a line a megabyte')

        def install(state, say):
            say('Motor: işlemci')
            say('  %50 (800 / 1600 MB)')
            return {'status': 'kuruldu', 'motor': 'islemci'}

        out = io.StringIO()
        from contextlib import redirect_stdout
        # The listener stand-ins too: on a Windows machine with Cortex set up, the real stop would
        # end the person's own listener (its stop event is the whole session's).
        with mock.patch.object(ses, 'install', install), mock.patch.object(ses, 'restart_listener', lambda _state, wait=0: True), \
                mock.patch.object(ses, 'stop_listener', lambda: True), redirect_stdout(out):
            ses.main(['kur', '--json'], state=self.state)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(lines[:2], [{'adim': 'Motor: işlemci'}, {'adim': '%50 (800 / 1600 MB)'}])
        self.assertEqual((lines[-1]['status'], lines[-1]['dinleyici']), ('kuruldu', True), 'the result is the last line')

    def test_an_archive_that_reaches_outside_its_folder_is_refused(self):
        archive = Path(self.tmp.name) / 'kotu.zip'
        with zipfile.ZipFile(archive, 'w') as zipped:
            zipped.writestr('../../disari.txt', b'x')
        with self.assertRaises(ValueError):
            ses._unpack(archive, Path(self.tmp.name) / 'model')
        self.assertFalse((Path(self.tmp.name).parent / 'disari.txt').exists())

    def test_the_command_line_says_when_it_is_not_installed(self):
        out = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(out):
            ses.main(['durum', '--human'], state=self.state)
        self.assertIn('kurulu değil', out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            ses.main(['durum'], state=self.state)
        self.assertFalse(json.loads(out.getvalue())['kurulu'], 'read by a program, not a terminal: JSON')
        out = io.StringIO()
        with redirect_stdout(out):
            ses.main(['durum', '--json'], state=self.state)
        self.assertFalse(json.loads(out.getvalue())['kurulu'])


class InstallRobustnessTest(unittest.TestCase):
    """What a real install meets: a Turkish user name, a broken venv, a slow card, no network."""

    def setUp(self):
        # `kur` asks the disk before it starts (_disk_enough): not this machine's, whose free space is not the test's.
        disk = mock.patch.object(ses.shutil, 'disk_usage', lambda _path: types.SimpleNamespace(free=int(1e12)))
        disk.start()
        self.addCleanup(disk.stop)
        # And the addresses it downloads from (unreachable_hosts): never the real network's answer.
        reach = mock.patch.object(ses, '_reaches', lambda _host, timeout=None: True)
        reach.start()
        self.addCleanup(reach.stop)
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-kurulum-')
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'

    def test_a_child_python_is_read_as_utf8_whatever_the_locale_says(self):
        # The desktop app starts the engine with PYTHONIOENCODING=utf-8, which the `py` probe
        # inherited; read with the code page, "C:\Users\Gündüz" came back garbled and "Şule" not at all.
        path = 'C:\\Users\\Şule Gündüz\\AppData\\Local\\Programs\\Python\\Python312\\python.exe'
        with mock.patch.dict(os.environ, {'PYTHONIOENCODING': 'latin-1'}):
            done = ses._run([sys.executable, '-c', 'import sys; print(sys.argv[1])', path], timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, path))
        seen = {}

        def run(command, **options):
            seen.update(options)
            return subprocess.CompletedProcess(command, 0, '', '')
        ses._run(['py', '-3.12', '-c', 'pass'], run=run)
        self.assertEqual((seen['encoding'], seen['errors'], seen['env']['PYTHONIOENCODING']), ('utf-8', 'replace', 'utf-8'))

    @unittest.skipUnless(os.name == 'nt', 'the py launcher is asked only on Windows')
    def test_a_python_path_that_is_not_there_is_not_taken(self):
        def run(command, **_options):
            return subprocess.CompletedProcess(command, 0, 'C:\\Users\\GÃ¼ndÃ¼z\\python.exe\n', '')
        self.assertEqual(ses.python_for_env(which={'py': 'C:\\Windows\\py.exe'}.get, run=run), sys.executable)

    def test_settings_written_whole_before_keep_no_old_default_and_a_choice_made_stays(self):
        # Every earlier version wrote all its defaults: cpu_model large-v3-turbo kept the processor
        # at 15-30 seconds a sentence after `small` became the default.
        folder = ses.ses_dir(self.state)
        folder.mkdir(parents=True)
        old = dict(ses.DEFAULTS, cpu_model='large-v3-turbo', uyandirma=True)
        (folder / ses.CONFIG).write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
        config = ses.load_config(self.state)
        self.assertEqual((config['cpu_model'], config['uyandirma']), ('small', True))
        written = json.loads((folder / ses.CONFIG).read_text(encoding='utf-8'))
        self.assertEqual(written, {'surum': ses.CONFIG_VERSION, 'uyandirma': True}, 'only what differs from the defaults')
        out = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(out), mock.patch.object(ses, 'restart_listener', return_value=False):
            ses.main(['ayar', '--islemci-modeli', 'large-v3-turbo', '--json'], state=self.state)
        self.assertEqual(ses.load_config(self.state)['cpu_model'], 'large-v3-turbo', 'chosen now: it stays')
        self.assertEqual(json.loads((folder / ses.CONFIG).read_text(encoding='utf-8'))['cpu_model'], 'large-v3-turbo')
        commands = dict(ses.DEFAULTS['komutlar'], kaydet=['tamam'])
        ses.save_config(self.state, dict(ses.load_config(self.state), komutlar=commands))
        self.assertEqual(json.loads((folder / ses.CONFIG).read_text(encoding='utf-8'))['komutlar'], {'kaydet': ['tamam']})
        self.assertEqual(ses.load_config(self.state)['komutlar'], commands)

    def run_install(self, run, **options):
        said = []
        (ses.ses_dir(self.state) / ses.VOSK_DIR).mkdir(parents=True, exist_ok=True)  # the wake model is not these tests'
        result = ses.install(self.state, say=said.append, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run), **options)
        return result, said

    def test_a_venv_without_a_working_pip_is_built_again_not_reused(self):
        python = ses.venv_python(self.state)
        python.parent.mkdir(parents=True)
        python.write_text('')  # ensurepip failed, or `kaldir` deleted all but the running python.exe
        commands = []

        def run(command, **_options):
            commands.append(command)
            if command[1:4] == ['-m', 'pip', '--version']:
                return subprocess.CompletedProcess(command, 1, '', 'No module named pip')
            if '--indir' in command:
                return subprocess.CompletedProcess(command, 0, 'small (işlemci)\n', '')
            return subprocess.CompletedProcess(command, 0, '', '')
        self.run_install(run)
        venv = next(command for command in commands if 'venv' in command)
        self.assertIn('--clear', venv, 'the broken one is made anew')
        self.assertLess(commands.index(venv), next(i for i, c in enumerate(commands) if 'install' in c), 'before pip')

    def test_a_working_venv_is_kept(self):
        python = ses.venv_python(self.state)
        python.parent.mkdir(parents=True)
        python.write_text('')
        commands = []

        def run(command, **_options):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, 'small (işlemci)\n' if '--indir' in command else '', '')
        self.run_install(run)
        self.assertFalse([command for command in commands if 'venv' in command])

    def test_a_card_slower_than_the_processor_is_not_kept(self):
        # A Radeon inside a laptop's processor wrote large-v3-turbo seconds a check: the processor's
        # quick model is faster there, and `kur` sets it up instead.
        ses.server_exe(self.state).parent.mkdir(parents=True)
        ses.server_exe(self.state).write_bytes(b'MZ')
        trials = []

        offline = []

        def run(command, **_options):
            if '--indir' in command:
                engine = json.loads((ses.ses_dir(self.state) / ses.MARKER).read_text(encoding='utf-8'))['motor']
                trials.append(engine)
                if engine == 'islemci' and offline:
                    return subprocess.CompletedProcess(command, 1, '', 'LocalEntryNotFoundError: small')
                out = '{"sure_sn": 3.4}\nlarge-v3-turbo (ekran kartı, Vulkan)\n' if engine == 'vulkan' else 'small (işlemci)\n'
                return subprocess.CompletedProcess(command, 0, out, '')
            if '-m' in command and 'venv' in command:
                ses.venv_python(self.state).parent.mkdir(parents=True, exist_ok=True)
                ses.venv_python(self.state).write_text('')
            return subprocess.CompletedProcess(command, 0, '', '')

        def download_checked(url, target, sha256, say=print):
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_bytes(b'ggml')
            return target
        with mock.patch.object(ses, 'engine_for', lambda *_a, **_k: 'vulkan'):
            result, said = self.run_install(run, download_checked=download_checked)
        self.assertEqual(trials, ['vulkan', 'islemci'])
        self.assertEqual((result['motor'], result['model'], result['ekran_karti']), ('islemci', 'small (işlemci)', False))
        self.assertEqual(json.loads((ses.ses_dir(self.state) / ses.MARKER).read_text(encoding='utf-8'))['motor'], 'islemci')
        self.assertTrue(any('yavaş kaldı (3,4 sn)' in line for line in said), said)
        # The processor's models cannot be had (no network for them): the slow card that works stays.
        (ses.ses_dir(self.state) / ses.MARKER).unlink()
        trials.clear()
        offline.append(1)
        with mock.patch.object(ses, 'engine_for', lambda *_a, **_k: 'vulkan'):
            result, said = self.run_install(run, download_checked=download_checked)
        self.assertEqual(trials, ['vulkan', 'islemci'])
        self.assertEqual((result['motor'], result['ekran_karti']), ('vulkan', True))
        marker = json.loads((ses.ses_dir(self.state) / ses.MARKER).read_text(encoding='utf-8'))
        self.assertEqual((marker['motor'], marker['model']), ('vulkan', 'large-v3-turbo (ekran kartı, Vulkan)'))
        self.assertTrue(any('ekran kartı kalıyor' in line for line in said), said)

    def test_a_card_that_would_not_start_at_install_leaves_the_processor_set_up(self):
        # A GTX 1050 or an MX250: CUDA fell back to the processor at every start, the settings said CUDA.
        trials = []

        def run(command, **_options):
            if '--indir' in command:
                trials.append(json.loads((ses.ses_dir(self.state) / ses.MARKER).read_text(encoding='utf-8'))['motor'])
                return subprocess.CompletedProcess(command, 0, 'small (işlemci)\n', '')
            if command[0] == 'nvidia-smi':
                return subprocess.CompletedProcess(command, 0, 'GPU 0: GTX 1050', '')
            if '-m' in command and 'venv' in command:
                ses.venv_python(self.state).parent.mkdir(parents=True, exist_ok=True)
                ses.venv_python(self.state).write_text('')
            return subprocess.CompletedProcess(command, 0, '', '')
        said = []
        (ses.ses_dir(self.state) / ses.VOSK_DIR).mkdir(parents=True)
        result = ses.install(self.state, say=said.append, run=run, which={'nvidia-smi': 'nvidia-smi'}.get, system=self.tmp.name,
                             popen=popen_from(run))
        self.assertEqual((trials, result['motor']), (['cuda', 'islemci'], 'islemci'))
        # Chosen by hand, the engine stays what was chosen.
        trials.clear()
        ses.save_config(self.state, dict(ses.load_config(self.state), motor='cuda'))
        result = ses.install(self.state, say=said.append, run=run, which={'nvidia-smi': 'nvidia-smi'}.get, system=self.tmp.name,
                             popen=popen_from(run))
        self.assertEqual((trials, result['motor']), (['cuda'], 'cuda'))

    def test_the_processors_cores_are_kept_and_its_threads_not_halved_on_a_small_one(self):
        with mock.patch.object(ses.os, 'cpu_count', lambda: 2):
            self.assertEqual(ses.cpu_threads(), 2, 'a 2-core Celeron: both cores, not one')
        with mock.patch.object(ses.os, 'cpu_count', lambda: 4):
            self.assertEqual(ses.cpu_threads(), 4)
        with mock.patch.object(ses.os, 'cpu_count', lambda: 12):
            self.assertEqual(ses.cpu_threads(), 6, 'six cores, two threads each')
        with mock.patch.object(ses.os, 'cpu_count', lambda: 32):
            self.assertEqual(ses.cpu_threads(), 8)
        folder = ses.ses_dir(self.state)
        folder.mkdir(parents=True)
        (folder / ses.MARKER).write_text(json.dumps({'motor': 'islemci', 'cekirdek': 3}), encoding='utf-8')
        self.assertEqual(ses.cpu_threads(self.state), 3, 'as `kur` found them')

        def run(command, **_options):
            if '--indir' in command:
                return subprocess.CompletedProcess(command, 0, 'small (işlemci)\n', '')
            if '-m' in command and 'venv' in command:
                ses.venv_python(self.state).parent.mkdir(parents=True, exist_ok=True)
                ses.venv_python(self.state).write_text('')
            return subprocess.CompletedProcess(command, 0, '', '')
        with mock.patch.object(ses, 'physical_cores', lambda _run: 4):
            self.run_install(run)
        self.assertEqual(json.loads((folder / ses.MARKER).read_text(encoding='utf-8'))['cekirdek'], 4)

    @unittest.skipUnless(os.name == 'nt', 'Windows says its cores through PowerShell')
    def test_windows_says_its_physical_cores(self):
        run = lambda command, **_options: subprocess.CompletedProcess(command, 0, '4\r\n', '')
        self.assertEqual(ses.physical_cores(run), 4)
        self.assertIsNone(ses.physical_cores(lambda command, **_options: subprocess.CompletedProcess(command, 1, '', 'x')))

    def test_pips_downloads_are_said_as_they_come(self):
        self.assertEqual(ses.pip_step('Collecting faster-whisper>=1.2'), None)
        self.assertEqual(ses.pip_step('  Downloading nvidia_cudnn_cu12-9.1.0.70-py3-none-win_amd64.whl (679.1 MB)\n'),
                         '  İniyor: nvidia_cudnn_cu12-9.1.0.70-py3-none-win_amd64.whl (679.1 MB)')
        self.assertIsNone(ses.pip_step('  Downloading numpy-2.1.0-cp312-cp312-win_amd64.whl.metadata (59 kB)'))
        self.assertEqual(ses.pip_step('Installing collected packages: numpy, av, faster-whisper'),
                         '  Kuruluyor: numpy, av, faster-whisper')
        lines = ['Collecting numpy\n', '  Downloading numpy-2.1.0-cp312-cp312-win_amd64.whl (12.6 MB)\n',
                 'Installing collected packages: numpy\n', 'Successfully installed numpy-2.1.0\n']

        def popen(command, **options):
            self.assertEqual((options['stderr'], options['env']['PYTHONIOENCODING']), (subprocess.STDOUT, 'utf-8'))
            return types.SimpleNamespace(stdout=iter(lines), wait=lambda timeout=None: 0, kill=lambda: None)
        said = []
        code, output = ses._streamed(['pip'], said.append, 60, popen)
        self.assertEqual((code, said), (0, ['  İniyor: numpy-2.1.0-cp312-cp312-win_amd64.whl (12.6 MB)', '  Kuruluyor: numpy']))
        self.assertIn('Successfully installed', output)
        killed = []

        def stuck(command, **_options):
            def wait(timeout=None):
                if timeout is not None:
                    raise subprocess.TimeoutExpired(command, timeout)
                return -9
            return types.SimpleNamespace(stdout=iter([]), wait=wait, kill=lambda: killed.append(1))
        with self.assertRaises(subprocess.TimeoutExpired):
            ses._streamed(['pip'], said.append, 1, stuck)
        self.assertEqual(killed, [1], 'stopped at its deadline')

    def test_a_failed_setup_is_one_turkish_sentence_with_a_code_and_the_rest_in_its_log(self):
        from urllib.error import URLError

        def error(exc):
            try:
                raise exc
            except Exception as raised:
                return ses.setup_error(raised, self.state)
        offline = error(RuntimeError('Paketler yüklenemedi: WARNING: Retrying (Retry(total=4)) after connection broken by '
                                     "'NewConnectionError(Failed to establish a new connection: [Errno 11001] getaddrinfo failed)'\n"
                                     'ERROR: No matching distribution found for faster-whisper>=1.2'))
        self.assertEqual(offline.code, 'voice_network')
        self.assertIn('internete bağlanılamadı', str(offline))
        self.assertNotIn('ERROR', str(offline))
        self.assertEqual(error(URLError('[Errno 11001] getaddrinfo failed')).code, 'voice_network')
        self.assertEqual(error(subprocess.TimeoutExpired(['python', '--indir'], 7200)).code, 'voice_network')
        hub = error(RuntimeError('Whisper modeli hazırlanamadı: Traceback ...\nhuggingface_hub.errors.LocalEntryNotFoundError: '
                                 'An error happened while trying to locate the files on the Hub'))
        self.assertEqual(hub.code, 'voice_network')
        full = error(OSError(28, 'No space left on device'))
        self.assertEqual(full.code, 'voice_disk_full')
        self.assertIn('diskte yer kalmadı', str(full))
        self.assertEqual(error(RuntimeError('Paketler yüklenemedi: OSError: [Errno 28] No space left on device')).code, 'voice_disk_full')
        wheels = error(RuntimeError('Paketler yüklenemedi: ERROR: No matching distribution found for ctranslate2'))
        self.assertEqual(wheels.code, 'voice_failed')
        self.assertIn('Python 3.10-3.13', str(wheels))
        other = error(RuntimeError('Sanal ortam kurulamadı: Error: [WinError 5] Access is denied'))
        self.assertEqual(other.code, 'voice_failed')
        self.assertEqual(str(other), 'Sesle yazma kurulamadı: sanal ortam kurulamadı; ayrıntılar %s dosyasında.'
                         % (ses.ses_dir(self.state) / ses.SETUP_LOG))
        self.assertEqual(error(subprocess.TimeoutExpired(['python', '-m', 'venv', 'x'], 600)).code, 'voice_failed')
        log = (ses.ses_dir(self.state) / ses.SETUP_LOG).read_text(encoding='utf-8')
        self.assertIn('getaddrinfo failed', log, 'the whole of it kept for whoever helps')
        self.assertIn('Access is denied', log)

    def test_kur_stops_the_listener_for_the_install_and_says_whether_one_runs_after(self):
        order = []

        def install(_state, say):
            order.append('kur')
            return {'status': 'kuruldu', 'motor': 'islemci'}

        def restart(_state, wait=0):
            order.append(('baslat', wait))
            return False
        out = io.StringIO()
        from contextlib import redirect_stdout
        with mock.patch.object(ses, 'install', install), mock.patch.object(ses, 'stop_listener', lambda: order.append('durdur')), \
                mock.patch.object(ses, 'restart_listener', restart), redirect_stdout(out):
            ses.main(['kur', '--json'], state=self.state)
        self.assertEqual(order, ['durdur', 'kur', ('baslat', ses.LISTENER_WAIT_SN)])
        self.assertIs(json.loads(out.getvalue().splitlines()[-1])['dinleyici'], False, 'no listener runs: said, not hidden')

        def broken(_state, say):
            order.append('kur')
            raise RuntimeError('Paketler yüklenemedi: ERROR: Could not install packages due to an OSError: [Errno 28] No space left')
        order.clear()
        with mock.patch.object(ses, 'install', broken), mock.patch.object(ses, 'stop_listener', lambda: order.append('durdur')), \
                mock.patch.object(ses, 'restart_listener', restart), redirect_stdout(io.StringIO()):
            with self.assertRaises(ses.SetupError) as raised:
                ses.main(['kur', '--json'], state=self.state)
        self.assertEqual(raised.exception.code, 'voice_disk_full')
        self.assertEqual(order, ['durdur', 'kur', ('baslat', ses.LISTENER_WAIT_SN)], 'the listener comes back after a failed install too')

    def restart(self, words, running=True):
        """restart_listener(wait) with the listener's words (dinleyici.json) coming one a look, its
        Startup shortcut there, a clock that moves a second a look: (what it said, how often it looked)."""
        word_file = Path(self.tmp.name) / 'dinleyici.json'
        startup = Path(self.tmp.name) / 'Pyn Yakala.lnk'
        startup.write_text('lnk')
        words, looks, clock = iter(words), [], iter(range(10 ** 6))
        me, real, rest = threading.get_ident(), time.monotonic, time.sleep

        def tick():  # this thread's clock only: another test's thread waiting on a queue keeps the real one
            return float(next(clock)) if threading.get_ident() == me else real()

        def look(seconds):
            if threading.get_ident() != me:
                return rest(seconds)
            looks.append(1)
            word = next(words, None)
            if word is not None:
                word_file.write_text(json.dumps(dict(word, at=time.time() + 60)), encoding='utf-8')
        stand_in = types.SimpleNamespace(stop_windows_listener=lambda: True, windows_listener_running=lambda: running)
        with mock.patch.object(ses, '_listener_may_restart', lambda: True), mock.patch.object(ses, '_startup_shortcut', lambda: startup), \
                mock.patch.object(ses, 'listener_file', lambda: word_file), mock.patch.dict(sys.modules, {'beyin_v3_yakala': stand_in}), \
                mock.patch.object(ses.subprocess, 'Popen', lambda *_a, **_k: look(0)), \
                mock.patch('time.monotonic', tick), mock.patch('time.sleep', look):
            said = ses.restart_listener(self.state, wait=ses.LISTENER_WAIT_SN)
        return said, len(looks) - 1

    def test_kur_says_a_listener_runs_only_once_its_key_is_its_own(self):
        # Before the key is known the listener says nothing of it: its first word is not taken for a working one.
        self.assertEqual(self.restart([{'ses': 'yok'}, {'ses': 'yok'}, {'ses': 'yok', 'kisayol': 'tamam'}]), (True, 2))
        self.assertEqual(self.restart([{'ses': 'yok', 'kisayol': 'mesgul'}], running=False), (False, 0),
                         'it left over a key another app holds: said at once')
        said, looks = self.restart([{'ses': 'yok', 'kisayol': 'mesgul'}])
        self.assertEqual((said, looks < 5), (True, True), 'one that stays without the key (for the voice) runs')
        said, looks = self.restart([{'ses': 'yok'}])
        self.assertEqual((said, looks >= ses.LISTENER_WAIT_SN - 2), (False, True), 'never heard from: not running')
        self.assertEqual(self.restart([{'ses': 'kapali', 'kisayol': 'tamam'}])[0], False, 'the one asked to leave is not the new one')
        self.assertEqual(self.restart([{'ses': 'yok', 'kisayol': 'tamam'}], running=False)[0], False, 'said, then gone')

    def test_kaldir_says_what_it_could_not_delete(self):
        folder = ses.ses_dir(self.state)
        (folder / 'venv').mkdir(parents=True)
        (folder / 'venv' / 'python.exe').write_text('')
        (folder / 'isci.log').write_text('')

        def in_use(path, ignore_errors=False):
            for one in Path(path).rglob('*'):
                if one.is_file() and one.name != 'python.exe':
                    one.unlink()
        with mock.patch.object(ses.shutil, 'rmtree', in_use):
            result = ses.uninstall(self.state)
        self.assertEqual((result['status'], result['kalan']), ('yarim', [str(Path('venv') / 'python.exe')]))
        self.assertIn('tam kaldırılamadı', ses.human(result, 'kaldir'))
        self.assertEqual(ses.uninstall(self.state)['status'], 'kaldirildi')
        self.assertEqual(ses.uninstall(self.state)['status'], 'zaten-yok')

    def test_a_dropped_download_goes_on_from_where_it_stopped(self):
        import hashlib
        import http.client
        data = os.urandom(3 << 20)
        asked = []

        class Response(io.BytesIO):
            def __init__(self, body, status, length, cut=None):
                super().__init__(body)
                self.status, self.headers, self.cut = status, {'Content-Length': str(length)}, cut

            def read(self, size=-1):
                if self.cut is not None and self.tell() >= self.cut:
                    raise http.client.IncompleteRead(b'')
                return super().read(min(size, self.cut - self.tell()) if self.cut is not None else size)

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

        def urlopen(request, timeout):
            asked.append(request.get_header('Range'))
            if len(asked) == 1:
                return Response(data, 200, len(data), cut=1 << 20)  # the connection drops after 1 MB
            start = int(request.get_header('Range').split('=')[1].rstrip('-'))
            return Response(data[start:], 206, len(data) - start)
        paused, said = [], []
        target = Path(self.tmp.name) / 'ggml.bin'
        with mock.patch('urllib.request.urlopen', urlopen):
            ses._download_checked('https://example.invalid/ggml.bin', target, hashlib.sha256(data).hexdigest(), said.append,
                                  pause=paused.append)
        self.assertEqual(asked, [None, 'bytes=%d-' % (1 << 20)], 'asked again from where it stopped')
        self.assertEqual(target.read_bytes(), data)
        self.assertEqual(len(paused), 1)
        self.assertTrue(any('kaldığı yerden' in line for line in said))
        self.assertFalse(target.with_name('ggml.bin.part').exists())

    def test_the_wake_model_archive_is_fetched_resumably_and_checked(self):
        # It was one plain read into a temporary file: a cut left the file behind and failed `kur`
        # after the long pip step; a wrong archive met the unpacking as "beklenmeyen bir hata".
        asked = []
        with mock.patch.object(ses, '_download_checked', lambda url, target, sha256, say=print: asked.append((url, sha256)) or target):
            ses._download(ses.VOSK_MODEL_URL, Path(self.tmp.name) / 'vosk.zip')
            ses._download('https://example.invalid/other.zip', Path(self.tmp.name) / 'other.zip')
        self.assertEqual(asked, [(ses.VOSK_MODEL_URL, ses.VOSK_MODEL_SHA256), ('https://example.invalid/other.zip', None)])
        self.assertRegex(ses.VOSK_MODEL_SHA256, r'^[0-9a-f]{64}$')

    def test_a_file_an_antivirus_holds_is_moved_once_it_lets_go(self):
        source, target = Path(self.tmp.name) / 'model.bin.part', Path(self.tmp.name) / 'model.bin'
        source.write_bytes(b'model')
        real, tries, paused = os.replace, [], []

        def held_twice(a, b):
            tries.append(a)
            if len(tries) <= 2:
                raise PermissionError(32, 'The process cannot access the file because it is being used by another process')
            real(a, b)
        with mock.patch.object(ses.os, 'replace', held_twice):
            ses._replace_retrying(source, target, pause=paused.append)
        self.assertEqual((target.read_bytes(), len(tries), len(paused)), (b'model', 3, 2))

        def held(a, b):
            raise PermissionError(5, 'Access is denied')
        with mock.patch.object(ses.os, 'replace', held), self.assertRaises(PermissionError) as caught:
            ses._replace_retrying(source, Path(self.tmp.name) / 'other.bin', tries=3, pause=paused.append)
        self.assertIn('antivirüs', str(caught.exception))
        said = str(ses.setup_error(caught.exception, self.state))
        self.assertIn('antivirüs', said, 'the person reads the sentence, not "beklenmeyen bir hata (PermissionError)"')
        self.assertNotIn('beklenmeyen', said)

    def test_a_first_install_that_cannot_fit_stops_before_downloading(self):
        folder = ses.ses_dir(self.state)
        folder.mkdir(parents=True)
        small = lambda _path: types.SimpleNamespace(free=int(1.2e9))
        with self.assertRaises(OSError) as caught:
            ses._disk_enough(self.state, 'islemci', dict(ses.DEFAULTS), usage=small)
        self.assertEqual(caught.exception.errno, 28)
        error = ses.setup_error(caught.exception, self.state)
        self.assertEqual(error.code, 'voice_disk_full', 'said as the full disk it is, not "beklenmeyen bir hata"')
        ses._disk_enough(self.state, 'islemci', dict(ses.DEFAULTS), usage=lambda _path: types.SimpleNamespace(free=int(50e9)))
        # A Vulkan card is asked for the processor's estimate (2.2 GB), not its own model counted as 1.6 GB (3.3 GB).
        ses._disk_enough(self.state, 'vulkan', dict(ses.DEFAULTS), usage=lambda _path: types.SimpleNamespace(free=int(2.6e9)))
        with self.assertRaises(OSError):
            ses._disk_enough(self.state, 'cuda', dict(ses.DEFAULTS), usage=lambda _path: types.SimpleNamespace(free=int(2.6e9)))
        # A first install that broke off: its environment is there, and part of what it needs with it.
        ses.venv_python(self.state).parent.mkdir(parents=True)
        ses.venv_python(self.state).write_text('')
        ses._disk_enough(self.state, 'islemci', dict(ses.DEFAULTS), usage=small)
        ses.venv_python(self.state).unlink()
        (folder / ses.MARKER).write_text('{}', encoding='utf-8')
        ses._disk_enough(self.state, 'islemci', dict(ses.DEFAULTS), usage=small)  # a later `kur`: mostly there already
        (folder / ses.MARKER).unlink()

        def unknown(_path):
            raise OSError('no such drive')
        ses._disk_enough(self.state, 'cuda', dict(ses.DEFAULTS), usage=unknown)

    def test_a_wake_checker_that_did_not_come_is_said_by_kur(self):
        # Only isci.log knew: `kur` said it was ready, and every "Hey Pyn" waited on the big model.
        def run(command, **_options):
            return subprocess.CompletedProcess(command, 0, '{"dogrulayici": "yok"}\nsmall (işlemci)\n', '')
        said = []
        ses.ses_dir(self.state).mkdir(parents=True)
        model, seconds = ses._trial_load(self.state, {'motor': 'islemci'}, said.append, run, None)
        self.assertEqual((model, seconds), ('small (işlemci)', None))
        self.assertTrue(any(line.startswith('Uyarı:') and ses.CHECK_MODEL in line for line in said), said)

    def test_a_model_download_the_network_broke_is_asked_again_not_left_to_the_person(self):
        # httpx's words, as huggingface_hub 1.x and later say a cut (the review of 1.0.56: the first list knew only requests').
        answers = [subprocess.CompletedProcess([], 1, '', 'httpx.RemoteProtocolError: peer closed connection without sending complete message body'),
                   subprocess.CompletedProcess([], 1, '', 'httpx.ReadTimeout: The read operation timed out'),
                   subprocess.CompletedProcess([], 0, 'small (işlemci)\n', '')]
        said, paused = [], []
        ses.ses_dir(self.state).mkdir(parents=True)
        model, _seconds = ses._trial_load(self.state, {'motor': 'islemci'}, said.append, lambda *_a, **_k: answers.pop(0), None,
                                          pause=paused.append)
        self.assertEqual((model, len(paused)), ('small (işlemci)', 2))
        self.assertTrue(any('yeniden deneniyor (3/3)' in line for line in said), said)
        # Only the last try lets a card's cut download go to the processor (a working install over none).
        tries = []
        answers = [subprocess.CompletedProcess([], 1, '', 'Read timed out.')] * 2 + [subprocess.CompletedProcess([], 0, 'small (işlemci)\n', '')]

        def run(_command, **options):
            tries.append(options['env'].get(ses.LAST_TRY_ENV))
            return answers[len(tries) - 1]
        ses._trial_load(self.state, {'motor': 'islemci'}, said.append, run, None, pause=paused.append)
        self.assertEqual(tries, [None, None, '1'])
        # Not the network's: said at once, not asked three times.
        broken = [subprocess.CompletedProcess([], 1, '', 'ValueError: model.bin bozuk')] * 3
        with self.assertRaises(RuntimeError):
            ses._trial_load(self.state, {'motor': 'islemci'}, said.append, lambda *_a, **_k: broken.pop(0), None, pause=paused.append)
        self.assertEqual((len(broken), len(paused)), (2, 4))

    def recording_run(self, seen=None):
        """An installer's commands recorded, not run; `seen` is given how things stand while the model is fetched."""
        def run(command, **_options):
            if '-m' in command and 'venv' in command:
                python = ses.venv_python(self.state)
                python.parent.mkdir(parents=True, exist_ok=True)
                python.write_text('')
            if '--indir' in command:
                if seen is not None:
                    marker = json.loads((ses.ses_dir(self.state) / ses.MARKER).read_text(encoding='utf-8'))
                    seen.append((ses.installed(self.state), ses.status(self.state)['kurulu'], marker['motor']))
                return subprocess.CompletedProcess(command, 0, 'small (işlemci)\n', '')
            return subprocess.CompletedProcess(command, 0, '', '')
        return run

    def test_a_first_install_counts_as_set_up_only_once_it_has_finished(self):
        # N6: the marker was written before the model was fetched (the helper reads its engine from it). A `kur`
        # closed or killed while it downloaded left it behind, and the voice read as set up with no model.
        folder = ses.ses_dir(self.state)
        (folder / ses.VOSK_DIR).mkdir(parents=True)
        seen = []
        run = self.recording_run(seen)
        ses.install(self.state, say=lambda _text: None, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
        self.assertEqual(seen, [(False, False, 'islemci')], 'stopped here, it is not set up; the helper still reads its engine')
        self.assertTrue(ses.installed(self.state), 'finished: set up')
        self.assertNotIn('tamam', json.loads((folder / ses.MARKER).read_text(encoding='utf-8')))
        # A second `kur` over a finished install: set up all the while, as it stays if this one is stopped.
        seen.clear()
        ses.install(self.state, say=lambda _text: None, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
        self.assertEqual(seen, [(True, True, 'islemci')])
        # A marker from before the field counts as it did; one that says it did not finish does not.
        (folder / ses.MARKER).write_text(json.dumps({'schema': 1, 'motor': 'islemci'}), encoding='utf-8')
        self.assertTrue(ses.installed(self.state))
        (folder / ses.MARKER).write_text('not json', encoding='utf-8')
        self.assertTrue(ses.installed(self.state), 'there and unreadable: as before')
        (folder / ses.MARKER).write_text(json.dumps({'schema': 1, 'motor': 'islemci', 'tamam': False}), encoding='utf-8')
        self.assertFalse(ses.installed(self.state))
        self.assertFalse(ses.usable(self.state), 'the listener starts no helper on it')
        self.assertEqual(ses.installed_engine(self.state), 'islemci', 'its engine is still read: the helper loads on it')
        # And a `kur` after one that was stopped finishes it.
        seen.clear()
        ses.install(self.state, say=lambda _text: None, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
        self.assertEqual(seen, [(False, False, 'islemci')])
        self.assertTrue(ses.installed(self.state))

    def test_a_model_on_disk_that_will_not_open_is_fetched_again_by_the_install(self):
        # R2N-6: "yeniden kur" was the advice for a model file that is damaged, and `kur` took the damaged file for
        # the model on disk: the same failure every time, with nothing left for a person to do.
        folder = ses.ses_dir(self.state)
        (folder / ses.VOSK_DIR).mkdir(parents=True)
        damaged = folder / 'hf' / 'hub' / 'models--Systran--faster-whisper-small' / 'snapshots' / 'x'
        damaged.mkdir(parents=True)
        (damaged / 'model.bin').write_bytes(b'half of it')
        other = folder / 'hf' / 'hub' / 'version.txt'
        other.write_text('1')
        whole = folder / 'hf' / 'hub' / 'models--Systran--faster-whisper-large-v3' / 'snapshots' / 'y' / 'model.bin'
        whole.parent.mkdir(parents=True)
        whole.write_bytes(b'all of it')
        wont_open = "RuntimeError: Unable to open file 'model.bin' in model '%s'" % damaged
        tries, said = [], []

        def run(command, **_options):
            if '-m' in command and 'venv' in command:
                python = ses.venv_python(self.state)
                python.parent.mkdir(parents=True, exist_ok=True)
                python.write_text('')
            if '--indir' in command:
                tries.append((damaged / 'model.bin').exists())
                if len(tries) == 1:
                    return subprocess.CompletedProcess(command, 1, '', wont_open)
                return subprocess.CompletedProcess(command, 0, 'small (işlemci)\n', '')
            return subprocess.CompletedProcess(command, 0, '', '')
        ses.install(self.state, say=said.append, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
        self.assertEqual(tries, [True, False], 'the damaged model was taken away before the second try')
        self.assertTrue(other.exists(), 'nothing but the models is removed')
        self.assertTrue(whole.exists(), 'and of the models only the one that would not open: the other is whole')
        self.assertTrue([line for line in said if 'bozuk' in line and 'yeniden indiriliyor' in line], said)
        self.assertTrue(ses.installed(self.state))
        # Once: a model that will not open after a fresh download is said, not fetched for ever.
        tries.clear()

        def always(command, **_options):
            if '--indir' in command:
                tries.append(1)
                return subprocess.CompletedProcess(command, 1, '', wont_open)
            return run(command)
        damaged.mkdir(parents=True, exist_ok=True)
        with self.assertRaises(RuntimeError):
            ses.install(self.state, say=said.append, run=always, which={}.get, system=self.tmp.name, popen=popen_from(always))
        self.assertEqual(len(tries), 2)
        # A failure that is not a damaged file removes nothing.
        damaged.mkdir(parents=True, exist_ok=True)
        (damaged / 'model.bin').write_bytes(b'whole')

        def other_failure(command, **_options):
            if '--indir' in command:
                return subprocess.CompletedProcess(command, 1, '', 'RuntimeError: CUDA driver version is insufficient')
            return run(command)
        with self.assertRaises(RuntimeError):
            ses.install(self.state, say=said.append, run=other_failure, which={}.get, system=self.tmp.name, popen=popen_from(other_failure))
        self.assertTrue((damaged / 'model.bin').exists())

    def test_a_download_that_was_cut_is_not_taken_for_a_damaged_model_and_nothing_is_deleted(self):
        # The third look, U3-1: the address of the file being fetched ends in model.bin, which was among the words
        # for a damaged file. A connection lost three times over deleted what had come, and every other model
        # with it, and started from nothing three times more.
        folder = ses.ses_dir(self.state)
        (folder / ses.VOSK_DIR).mkdir(parents=True)
        hub = folder / 'hf' / 'hub'
        half = hub / 'models--Systran--faster-whisper-small' / 'blobs' / 'abc.incomplete'
        half.parent.mkdir(parents=True)
        half.write_bytes(b'half, to be gone on with')
        whole = hub / 'models--Systran--faster-whisper-large-v3' / 'snapshots' / 'y' / 'model.bin'
        whole.parent.mkdir(parents=True)
        whole.write_bytes(b'all of it')
        tries, said = [], []
        warned = ('Error while downloading from https://cdn-lfs.huggingface.co/repos/x/resolve/main/model.bin: '
                  "HTTPSConnectionPool(host='cdn-lfs.huggingface.co', port=443): Read timed out.\nTrying to resume download...\n"
                  'requests.exceptions.ConnectionError: (ProtocolError(\'Connection aborted.\', '
                  "RemoteDisconnected('Remote end closed connection without response')))")

        def run(command, **_options):
            tries.append((half.exists(), whole.exists()))
            return subprocess.CompletedProcess(command, 1, '', warned)
        with self.assertRaises(RuntimeError):
            ses._trial_load(self.state, {'motor': 'islemci'}, said.append, run, None, pause=lambda _seconds: None)
        self.assertEqual(tries, [(True, True)] * ses.FETCH_TRIES, 'tried as many times as a cut download is, and no more')
        self.assertTrue(half.exists(), 'what had come is still there to be gone on with')
        self.assertTrue(whole.exists())
        self.assertFalse([line for line in said if 'bozuk' in line], said)
        # A file that will not open, named with no model's folder: nothing is known to delete, and nothing is.
        tries.clear()

        def unnamed(command, **_options):
            tries.append(1)
            return subprocess.CompletedProcess(command, 1, '', 'RuntimeError: Unsupported model binary version')
        with self.assertRaises(RuntimeError):
            ses._trial_load(self.state, {'motor': 'islemci'}, said.append, unnamed, None, pause=lambda _seconds: None)
        self.assertEqual(len(tries), 1)
        self.assertTrue(half.exists() and whole.exists())

    def test_a_download_whose_file_is_being_written_is_not_ended_though_the_folder_weighs_the_same(self):
        # R2N-7: a downloader that sets a file's whole size aside first adds no byte while it fills it; weighed by
        # bytes alone, that download was ended every 150 seconds and said stuck.
        import time as real
        folder = Path(self.tmp.name) / 'hf-yazilan'
        folder.mkdir()
        part = folder / 'model.bin.incomplete'
        part.write_bytes(b'0' * 64)
        progress = Path(self.tmp.name) / 'ilerleme-yazilan.json'
        clock = {'now': 1000.0}
        progress.write_text(json.dumps({'pid': 4242, 'at': clock['now']}), encoding='utf-8')
        stopped = []
        # The helper's word is taken as fresh whatever the clock says: this is about what is weighed, and a look
        # between the clock moved and the word written again read it as stale and began its wait anew (it failed
        # so once on a slow CI machine, the helper never ended).
        with mock.patch.object(ses, '_stop_process', stopped.append), mock.patch.object(ses, 'STALL_EVERY_SN', 0.01), \
                mock.patch.object(ses, 'PROGRESS_FRESH_SN', float('inf')):
            with ses.stall_watch(progress, folder, clock=lambda: clock['now']) as stalled:
                for step in range(1, 8):  # 7 minutes, far past the wait, the file written each minute
                    # Written before the minute passes: whenever the watcher looks, however late, the file it finds
                    # is newer than the one it saw a minute before.
                    os.utime(part, (2000.0 + step, 2000.0 + step))
                    clock['now'] += 60.0
                    real.sleep(0.05)
                self.assertEqual((stopped, list(stalled)), ([], []), 'written to all the while: not stuck')
                deadline = real.monotonic() + 20
                while not stopped and real.monotonic() < deadline:  # and now nothing is written: ended after the wait
                    clock['now'] += 60.0
                    real.sleep(0.02)
                self.assertEqual(stopped, [4242])

    def test_a_download_the_server_asks_to_be_tried_again_is_tried_again_not_said_refused(self):
        # R2N-2: 408 and 425 are a server asking for another try; they were said "the network refuses this address".
        from urllib.error import HTTPError
        for code in (408, 425, 429, 500, 503):
            self.assertTrue(ses.network_error(HTTPError('https://x', code, 'x', {}, None)), code)
        for code in (401, 403, 404, 407, 410, 451):
            self.assertFalse(ses.network_error(HTTPError('https://x', code, 'x', {}, None)), code)

    def test_a_model_download_that_stopped_coming_is_ended_asked_again_and_then_said(self):
        # N4: its only limit was two hours a try. A connection that hung without closing left `kur` at one
        # percentage for hours; nobody was told.
        folder = ses.ses_dir(self.state)
        folder.mkdir(parents=True)
        ended, said, paused = [], [], []

        def run(command, **_options):
            # A helper that says it downloads, as the real one does every second, until it is ended; nothing comes.
            before, deadline = len(ended), time.monotonic() + 10
            while len(ended) == before and time.monotonic() < deadline:
                # Written as the real helper writes it (`downloading`): in place, and a moment it is held by
                # whoever reads it is let go by. Renamed into place it failed on Windows, where a file being read
                # cannot be replaced (WinError 5 on CI, the watcher reading a hundred times a second here).
                try:
                    (folder / ses.PROGRESS_FILE).write_text(
                        json.dumps({'mb': 3, 'toplam': 484, 'pid': 4242, 'at': time.time()}), encoding='utf-8')
                except OSError:
                    pass
                time.sleep(0.01)
            return subprocess.CompletedProcess(command, 1, '', '')
        with mock.patch.object(ses, 'STALL_SN', 0.15), mock.patch.object(ses, 'STALL_EVERY_SN', 0.01), \
                mock.patch.object(ses, '_stop_process', ended.append):
            with self.assertRaises(ses.DownloadStalled) as caught:
                ses._trial_load(self.state, {'motor': 'islemci'}, said.append, run, None, pause=paused.append)
        self.assertEqual((ended, len(paused)), ([4242] * ses.FETCH_TRIES, ses.FETCH_TRIES - 1), 'the helper ended each time, by its number')
        self.assertTrue(any('ilerlemiyor' in line and '(2/3)' in line for line in said), said)
        self.assertFalse((folder / ses.MARKER).exists(), 'a first install that failed leaves no marker')
        error = ses.setup_error(caught.exception, self.state)
        self.assertEqual(error.code, 'voice_network')
        for part in ('indirmesi takıldı', 'bağlantını kontrol edip yeniden dene', 'şirket ağındaysan huggingface.co engelli olabilir'):
            self.assertIn(part, str(error))

    def watched(self, script):
        """stall_watch with a clock that moves 50 seconds a look; `script(look, moment)` sets, before each look, what
        the helper says and what has come. (whether the helper was ended, how many looks it took.)"""
        folder = ses.ses_dir(self.state)
        (folder / 'hf').mkdir(parents=True, exist_ok=True)
        looks, ended, over = [0], [], threading.Event()

        def clock():
            looks[0] += 1
            if looks[0] > 1:  # the first call is the watch's own start
                if looks[0] - 1 > 30:
                    over.set()
                else:
                    script(looks[0] - 1, looks[0] * 50.0)
            return looks[0] * 50.0

        def end(pid):
            ended.append(pid)
            over.set()
        with mock.patch.object(ses, 'STALL_EVERY_SN', 0.001), mock.patch.object(ses, '_stop_process', end):
            with ses.stall_watch(folder / ses.PROGRESS_FILE, folder / 'hf', clock=clock) as stalled:
                self.assertTrue(over.wait(10), 'the watch looks')
        return ended, bool(stalled), looks[0] - 1

    def test_a_download_is_ended_only_once_nothing_has_come_for_the_whole_wait(self):
        folder = ses.ses_dir(self.state)
        self.assertEqual(ses.STALL_SN, 150.0)

        def says(moment):
            (folder / ses.PROGRESS_FILE).write_text(json.dumps({'mb': 1, 'toplam': 9, 'pid': 4242, 'at': moment}), encoding='utf-8')

        def comes(size):
            (folder / 'hf' / 'model.bin.incomplete').write_bytes(b'x' * size)

        def slow_then_stuck(look, moment):
            says(moment)
            if look <= 6 or look == 9:
                comes(look)  # something new at each of the first six looks, and once more after two without
        self.assertEqual(self.watched(slow_then_stuck), ([4242], True, 12),
                         'however slowly it comes it is left alone; ended 150 seconds after the last of it came')

        def loading(look, moment):
            (folder / ses.PROGRESS_FILE).unlink(missing_ok=True)  # a card's pipelines being built: no download is said
        self.assertEqual(self.watched(loading)[:2], ([], False), 'a load that is not a download is never ended')

        def said_long_ago(look, moment):
            says(moment - 3600)  # a helper's last word left behind
        self.assertEqual(self.watched(said_long_ago)[:2], ([], False))

    def test_a_download_the_network_refuses_or_changes_is_said_with_its_address(self):
        # N8: a 4xx was "beklenmeyen bir hata (HTTPError)", a sign-in page instead of the archive "SHA-256 tutmadı: vosk.zip".
        from urllib.error import HTTPError
        asked, target = [], Path(self.tmp.name) / 'vosk.zip'

        def refused(request, timeout):
            asked.append(request.full_url)
            raise HTTPError(request.full_url, 403, 'Forbidden', {}, None)
        with mock.patch('urllib.request.urlopen', refused), self.assertRaises(ses.DownloadRefused) as caught:
            ses._download_checked(ses.VOSK_MODEL_URL, target, ses.VOSK_MODEL_SHA256, lambda _line: None, pause=lambda _seconds: None)
        self.assertEqual(asked, [ses.VOSK_MODEL_URL], 'a refusal is not asked again')
        said = str(ses.setup_error(caught.exception, self.state))
        for part in ('alphacephei.com adresinden indirilemedi', 'HTTP 403', 'ağın bu adresi engelliyor ya da değiştiriyor olabilir',
                     'şirket ağı', 'misafir ağının giriş sayfası'):
            self.assertIn(part, said)
        self.assertNotIn('beklenmeyen', said)
        self.assertEqual(ses.setup_error(caught.exception, self.state).code, 'voice_network')

        class Page(io.BytesIO):
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False
        with mock.patch('urllib.request.urlopen', lambda request, timeout: Page(b'<html>Misafir girisi</html>')), \
                self.assertRaises(ses.DownloadRefused) as caught:
            ses._download_checked(ses.VOSK_MODEL_URL, target, ses.VOSK_MODEL_SHA256, lambda _line: None)
        said = str(ses.setup_error(caught.exception, self.state))
        for part in ('alphacephei.com', 'beklenen dosya değil', 'ağın bu adresi engelliyor ya da değiştiriyor olabilir'):
            self.assertIn(part, said)
        self.assertFalse(target.exists() or target.with_name('vosk.zip.part').exists(), 'what came is not kept')

    def test_addresses_out_of_reach_stop_the_install_before_anything_long_begins(self):
        # N9: a network that keeps one address away was found out after pip's minutes.
        commands, asked, said = [], [], []

        def run(command, **_options):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, '', '')
        with mock.patch.object(ses, '_reaches', lambda host, timeout=None: asked.append(host) or host not in ('huggingface.co', 'alphacephei.com')):
            with self.assertRaises(ses.Unreachable) as caught:
                ses.install(self.state, say=said.append, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
        self.assertEqual(sorted(set(asked)), sorted(ses.PIP_HOSTS + (ses.MODEL_HOST, ses.VOSK_HOST)))
        # Asked a second time before the install is given up: a moment's trouble is not an address kept away (R2N-1).
        self.assertEqual(asked.count('huggingface.co'), 2)
        self.assertEqual(asked.count('pypi.org'), 1, 'what answered is not asked again')
        self.assertEqual(caught.exception.hosts, ['huggingface.co', 'alphacephei.com'])
        self.assertEqual([c for c in commands if 'pip' in c or 'venv' in c], [], 'nothing was begun')
        error = ses.setup_error(caught.exception, self.state)
        self.assertEqual(error.code, 'voice_network')
        for part in ('huggingface.co, alphacephei.com adreslerine ulaşılamıyor', 'şirket ya da misafir ağındaysan', 'proxy', 'sertifika'):
            self.assertIn(part, str(error))
        one = str(ses.setup_error(ses.Unreachable(['pypi.org']), self.state))
        self.assertIn('pypi.org adresine ulaşılamıyor', one)
        # What is on the disk already is not asked for again.
        folder = ses.ses_dir(self.state)
        (folder / ses.VOSK_DIR).mkdir(parents=True)
        (folder / 'hf' / 'hub' / 'models--Systran--faster-whisper-small').mkdir(parents=True)
        self.assertEqual(ses.needed_hosts(folder), list(ses.PIP_HOSTS))
        # An address that answers with a refusal has answered; one that does not answer has not.
        from urllib.error import HTTPError, URLError

        def refusing(request, timeout):
            raise HTTPError(request.full_url, 405, 'Method Not Allowed', {}, None)

        def silent(request, timeout):
            raise URLError('[Errno 11001] getaddrinfo failed')
        with mock.patch('urllib.request.urlopen', refusing):
            self.assertTrue(REAL_REACHES('pypi.org'))
        with mock.patch('urllib.request.urlopen', silent):
            self.assertFalse(REAL_REACHES('pypi.org'))
            with mock.patch.object(ses, '_reaches', REAL_REACHES):
                self.assertEqual(ses.unreachable_hosts(['pypi.org', 'huggingface.co']), ['pypi.org', 'huggingface.co'])

    def test_pips_own_addresses_out_of_reach_are_said_and_the_install_goes_on(self):
        # R2N-1: pip may be set to a company's own index, or have all it needs on the disk: its two public
        # addresses not answering stopped an install that would have worked. They are said, and pip is left to try.
        commands, said = [], []

        def run(command, **_options):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, '', '')
        with mock.patch.object(ses, '_reaches', lambda host, timeout=None: host not in ses.PIP_HOSTS):
            try:
                ses.install(self.state, say=said.append, run=run, which={}.get, system=self.tmp.name, popen=popen_from(run))
            except ses.Unreachable:
                self.fail('pip’s addresses alone stopped the install')
            except Exception:
                pass  # what comes after the check is other tests' to follow: the stand-ins here install nothing
        self.assertTrue([c for c in commands if 'venv' in c or 'pip' in c], 'the install was begun')
        self.assertTrue([line for line in said if 'pypi.org' in line and 'yine de deneniyor' in line], said)
        # An address that only answered late is not said away: each is waited for longer than one try of it takes.
        self.assertGreaterEqual(ses.REACH_WAIT_SN, ses.REACH_SN * 4)

    def test_a_network_failure_names_the_addresses_a_company_network_must_allow(self):
        # N5: "internete bağlanılamadı" alone sent a person on a company network to check a connection that worked.
        from urllib.error import URLError
        try:
            raise URLError('[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate in certificate chain')
        except URLError as raised:
            error = ses.setup_error(raised, self.state)
        self.assertEqual(error.code, 'voice_network')
        for part in ('pypi.org', 'files.pythonhosted.org', 'huggingface.co', 'alphacephei.com', 'şirket ağındaysan', 'proxy', 'sertifika'):
            self.assertIn(part, str(error))
        self.assertLess(len(str(error)), 400, 'the desktop app shows at most that much')

    def test_a_model_that_would_not_load_is_sorted_and_said_in_a_sentence(self):
        # N7: the tray's notification showed the exception's own English.
        from urllib.error import URLError
        kinds = {
            'ag': [URLError('[Errno 11001] getaddrinfo failed'),
                   RuntimeError('LocalEntryNotFoundError: Cannot find an appropriate cached snapshot folder'),
                   RuntimeError('httpx.ReadTimeout: The read operation timed out')],
            'disk': [OSError(28, 'No space left on device'), RuntimeError('[WinError 112] There is not enough space on the disk')],
            'bellek': [MemoryError(), RuntimeError('std::bad_alloc'), OSError('[WinError 1455] The paging file is too small')],
            'bozuk': [RuntimeError("Unable to open file 'model.bin' in model 'C:\\Users\\x\\ses\\hf'"),
                      RuntimeError('File model.bin is incomplete: failed to read a buffer of size 4')],
            'bilinmeyen': [KeyError('x'), RuntimeError('whisper.cpp hazır olmadı: ')],
        }
        for kind, errors in kinds.items():
            for error in errors:
                got, sentence = ses.load_trouble(error)
                self.assertEqual(got, kind, error)
                self.assertEqual(sentence, ses.LOAD_TROUBLE[kind])
                self.assertNotIn(str(error)[:12] or 'x' * 12, sentence, 'never the library\'s own words')
        for sentence in ses.LOAD_TROUBLE.values():
            self.assertTrue(sentence.startswith('Ses model') and len(sentence) < 180, sentence)
        # The listener carries the kind to the desktop app, which says it in the window's language.
        link = yakala.VoiceLink(types.SimpleNamespace(send=lambda *_a, **_k: True), start=lambda: None)
        link.heard({'olay': 'hata', 'neden': 'model', 'tur': 'bozuk', 'mesaj': ses.LOAD_TROUBLE['bozuk']}, 0.0)
        self.assertEqual((link.error_kind, link.error), ('bozuk', ses.LOAD_TROUBLE['bozuk']))
        link.heard({'olay': 'hazir', 'aciklama': 'small (işlemci)'}, 1.0)
        self.assertEqual((link.error_kind, link.error), (None, ''))

    def test_the_vulkan_build_is_pinned_to_a_tag_the_workflow_never_replaces(self):
        workflow = (ROOT / '.github/workflows/whisper-vulkan.yml').read_text(encoding='utf-8')
        self.assertNotIn('--clobber', workflow, 'a published build is never replaced: its SHA-256 is pinned here')
        self.assertIn("WHISPER_VERSION: '%s'" % ses.VULKAN_BUILD['surum'], workflow, 'the version pinned is the one the workflow builds')
        self.assertIn('tag="whisper-vulkan-${WHISPER_VERSION}-vk${VULKAN_SDK_VERSION}"', workflow)
        self.assertRegex(ses.VULKAN_BUILD['url'], r'^https://github\.com/GunduzTolga/Cortex/releases/download/whisper-vulkan-%s(-vk[0-9.]+)?/'
                         r'whisper-vulkan-win-x64\.zip$' % re.escape(ses.VULKAN_BUILD['surum']))
        self.assertRegex(ses.VULKAN_BUILD['sha256'], r'^[0-9a-f]{64}$')


class VoiceHomeTest(unittest.TestCase):
    """One voice folder for the person, whichever vault is open (beside every vault's state)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-ev-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / 'beyin-v3'
        patcher = mock.patch.object(ses, 'user_base', lambda: self.base)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(ses.SES_ENV, None)
        self.first, self.second = self.base / ('a' * 16), self.base / ('b' * 16)

    def put_install(self, folder):
        python = folder / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        python.parent.mkdir(parents=True)
        python.write_text('')
        (folder / ses.MARKER).write_text(json.dumps({'motor': 'islemci', 'model': 'small (işlemci)'}), encoding='utf-8')
        (folder / ses.CONFIG).write_text(json.dumps({'surum': 2, 'uyandirma': True}), encoding='utf-8')
        (folder / 'hf').mkdir()
        (folder / 'hf' / 'model.bin').write_bytes(b'model')

    def test_every_vault_sees_the_one_install(self):
        home = self.base / ses.SES_DIR
        self.assertEqual(ses.ses_dir(self.first), home)
        self.put_install(home)
        for state in (self.first, self.second):
            self.assertTrue(ses.installed(state))
            self.assertTrue(ses.status(state)['kurulu'], 'switching vaults: still set up, nothing downloaded again')
        self.assertEqual(ses.worker_env(self.second)['HF_HOME'], str(home / 'hf'))

    def test_an_install_in_a_vaults_own_state_moves_to_the_persons_folder_once(self):
        own = self.first / ses.SES_DIR
        self.put_install(own)
        home = self.base / ses.SES_DIR
        home.mkdir(parents=True)
        (home / ses.CONFIG).write_text('{"surum": 2}', encoding='utf-8')  # a setting written before, no install
        self.assertEqual(ses.ses_dir(self.first), home)
        self.assertFalse(own.exists(), 'moved, not copied: gigabytes are not kept twice')
        self.assertEqual((home / 'hf' / 'model.bin').read_bytes(), b'model')
        self.assertTrue(ses.load_config(self.second)['uyandirma'], 'its settings came with it')
        self.assertFalse(self.base.joinpath('ses.onceki').exists())

    def test_another_vaults_install_from_before_is_the_persons_too(self):
        # The vault opened first after the update was not the one voice was set up in.
        self.put_install(self.first / ses.SES_DIR)
        (self.base / 'yabanci' / ses.SES_DIR).mkdir(parents=True)  # not a vault's state: never looked into
        self.assertTrue(ses.installed(self.second))
        self.assertEqual(ses.ses_dir(self.second), self.base / ses.SES_DIR)
        self.assertFalse((self.first / ses.SES_DIR).exists())
        self.assertTrue(ses.installed(self.first))

    def test_an_install_that_cannot_move_is_used_where_it_is_and_not_tried_again_and_again(self):
        own = self.second / ses.SES_DIR
        self.put_install(own)
        tried = []

        def replace(source, target):
            tried.append(source)
            raise OSError(17, 'The system cannot move the file to a different disk drive')
        with mock.patch.object(ses.os, 'replace', replace):
            self.assertEqual(ses.ses_dir(self.second), own)
            self.assertEqual(ses.ses_dir(self.second), own)
        self.assertEqual(len(tried), 1, 'once in this process')
        self.assertTrue(ses.installed(self.second), 'used where it is, never downloaded again')

    def test_an_install_another_process_moved_meanwhile_is_used_and_never_set_aside(self):
        # The listener and the desktop app's `ses durum` look at once after the update: one moves
        # the install, the other must not take the person's folder for a failed install's leftovers.
        own, home = self.first / ses.SES_DIR, self.base / ses.SES_DIR
        self.put_install(home)
        self.put_install(own)
        self.assertTrue(ses._adopt(own, home), 'there already')
        self.assertTrue(own.exists() and ses.installed(self.first))
        self.assertFalse(self.base.joinpath('ses.onceki').exists())
        shutil.rmtree(home)

        def moved_by_another(earlier, target):
            os.replace(earlier, target)  # the other process got there first: this one's move fails
            return False
        with mock.patch.object(ses, '_adopt', moved_by_another):
            self.assertEqual(ses.ses_dir(self.first), home, 'not the folder that is gone')
        self.assertTrue(ses.installed(self.first))

    def test_the_helper_is_told_the_folder_it_was_started_from(self):
        # Started from an install used where it is, the helper did not try to move the folder it
        # runs out of (macOS and Linux allow it; its packages were then gone from under it).
        own = self.second / ses.SES_DIR
        self.put_install(own)
        with mock.patch.object(ses.os, 'replace', mock.Mock(side_effect=OSError(18, 'Invalid cross-device link'))):
            env = ses.worker_env(self.second)
        self.assertEqual((env[ses.SES_ENV], env['HF_HOME']), (str(own), str(own / 'hf')))
        with mock.patch.dict(os.environ, {ses.SES_ENV: env[ses.SES_ENV]}), mock.patch.object(ses, '_adopt') as adopt:
            self.assertEqual(ses.ses_dir(self.second), own)
        adopt.assert_not_called()

    def test_a_state_of_its_own_keeps_its_voice_and_the_variable_names_another_folder(self):
        elsewhere = Path(self.tmp.name) / 'baska' / 'state'
        self.assertEqual(ses.ses_dir(elsewhere), elsewhere / ses.SES_DIR)
        chosen = Path(self.tmp.name) / 'secilen'
        os.environ[ses.SES_ENV] = str(chosen)
        self.assertEqual(ses.ses_dir(elsewhere), chosen)
        self.assertEqual(ses.ses_dir(self.first), chosen)


class NaturalVoiceTest(unittest.TestCase):
    """Pyn's own voice in the voice call (`ses dogal-ses`): onnxruntime into the voice environment, the
    voice's files pinned, tried once; offline, the network, pip and the helper stood in for."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-dogal-ses-')
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'
        self.free = int(1e12)
        for target, name, value in ((ses.shutil, 'disk_usage', lambda _path: types.SimpleNamespace(free=self.free)),
                                    (ses, '_reaches', lambda host, timeout=None: self.reached.append(host) or host not in self.away)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.files = {name: name.encode('utf-8') for name in REAL_PIN}
        pins = {name: (len(content), hashlib.sha256(content).hexdigest()) for name, content in self.files.items()}
        for name, value in (('PYN_FILES', pins), ('PYN_REVISION', 'a' * 40)):
            patcher = mock.patch.object(ses, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.reached, self.away, self.fetched, self.commands, self.said = [], set(), [], [], []
        self.trial = types.SimpleNamespace(returncode=0, stdout='{"dil": "tr", "yukleme_sn": 0.4, "sure_sn": 0.05, "ses_sn": 1.6}\n'
                                                                '{"dil": "en", "yukleme_sn": 0.4, "sure_sn": 0.04, "ses_sn": 1.2}\n', stderr='')

    def set_up_voice_typing(self):
        python = ses.venv_python(self.state)
        python.parent.mkdir(parents=True)
        python.write_text('')
        (ses.ses_dir(self.state) / ses.MARKER).write_text(json.dumps({'schema': 1, 'motor': 'islemci'}), encoding='utf-8')

    def download(self, url, target, sha256, say=print):
        self.fetched.append(url)
        content = self.files[url.split('/resolve/' + 'a' * 40 + '/', 1)[1]]
        self.assertEqual(hashlib.sha256(content).hexdigest(), sha256, 'each file asked for with its pinned digest')
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_bytes(content)
        return Path(target)

    def run_command(self, command, **_options):
        self.commands.append([str(part) for part in command])
        if '--konus-dene' in command:
            return self.trial
        return types.SimpleNamespace(returncode=0, stdout='', stderr='')

    def install(self):
        return ses.install_natural(self.state, say=self.said.append, run=self.run_command, popen=popen_from(self.run_command),
                                   download_checked=self.download)

    def test_before_it_is_installed_whose_it_is_is_said_with_its_license(self):
        said = ses.status(self.state)['dogal_ses']
        self.assertEqual((said['kurulu'], said['diller']), (False, []))
        self.assertEqual((said['ad'], said['kaynak'], said['lisans']), ('Supertonic 3', 'Supertone Inc.', 'OpenRAIL-M'))
        self.assertTrue(said['lisans_adresi'].startswith('https://huggingface.co/Supertone/supertonic-3/'))
        self.assertEqual((said['ses'], said['sesler']), ('kadin', ['kadin', 'erkek']))
        real = sum(size for size, _digest in REAL_PIN.values()) / 1e6
        self.assertTrue(real < said['indirme_mb'] < real + 40, 'what it downloads, onnxruntime with it')

    def test_the_voice_pyn_speaks_in_is_chosen(self):
        self.set_up_voice_typing()
        with mock.patch('sys.stdout', io.StringIO()):
            self.assertEqual(ses.main(['ayar', '--pyn-sesi', 'erkek', '--json'], state=self.state), 0)
        self.assertEqual(ses.status(self.state)['dogal_ses']['ses'], 'erkek')
        ses.save_config(self.state, dict(ses.load_config(self.state), pyn_sesi='robot'))
        self.assertEqual(ses.status(self.state)['dogal_ses']['ses'], 'kadin', 'a voice there is not: the first')

    def test_it_needs_voice_typing_set_up_first(self):
        with self.assertRaises(RuntimeError) as raised:
            self.install()
        self.assertIn('sesle yazma', str(raised.exception))
        self.assertEqual(self.fetched, [])

    def test_the_pinned_voice_is_installed_and_tried(self):
        self.set_up_voice_typing()
        result = self.install()
        self.assertEqual((result['status'], result['diller']), ('kuruldu', ['tr', 'en']))
        pip = next(command for command in self.commands if 'pip' in command)
        self.assertIn(ses.PYN_PACKAGE, pip)
        self.assertNotIn('--upgrade', pip, "Whisper's own packages are left as they are")
        self.assertEqual(self.fetched, ['https://huggingface.co/Supertone/supertonic-3/resolve/%s/%s' % ('a' * 40, name) for name in REAL_PIN])
        self.assertIn('LICENSE', [path.name for path in ses.natural_dir(self.state).iterdir()], 'its license comes with it')
        self.assertIn('--konus-dene', self.commands[-1], 'tried once before it is called installed')
        self.assertEqual(ses.natural_languages(self.state), ['tr', 'en'])
        status = ses.status(self.state)['dogal_ses']
        self.assertEqual((status['kurulu'], status['diller']), (True, ['tr', 'en']))
        self.assertTrue(any('Supertonic 3 sesi indiriliyor' in step for step in self.said), self.said)
        self.assertTrue(any('1,6 saniyelik söz' in step for step in self.said), self.said)
        self.assertIn('huggingface.co', self.reached)

    def test_done_again_it_keeps_the_files_that_are_whole(self):
        self.set_up_voice_typing()
        self.install()
        self.fetched, self.reached = [], []
        ses.voice_file(self.state, 'onnx/vocoder.onnx').write_bytes(b'kesik')  # one cut short: fetched again
        self.install()
        self.assertEqual([url.rsplit('/', 1)[-1] for url in self.fetched], ['vocoder.onnx'])
        self.fetched, self.reached = [], []
        self.install()
        self.assertEqual(self.fetched, [])
        self.assertNotIn('huggingface.co', self.reached, 'nothing to download from it: not asked')

    def test_a_voice_that_cannot_speak_here_leaves_nothing_installed(self):
        self.set_up_voice_typing()
        self.trial = types.SimpleNamespace(returncode=1, stdout='', stderr='Traceback …\nImportError: DLL load failed while importing onnxruntime_pybind11_state')
        with self.assertRaises(RuntimeError) as raised:
            self.install()
        self.assertEqual(ses.natural_languages(self.state), [])
        error = ses.setup_error(raised.exception, self.state, what="Pyn'in sesi", kind='natural_voice')
        self.assertEqual(error.code, 'natural_voice_failed')
        self.assertTrue(str(error).startswith("Pyn'in sesi kurulamadı: ses açılamadı; ayrıntılar"), str(error))
        log = (ses.ses_dir(self.state) / ses.SETUP_LOG).read_text(encoding='utf-8')
        self.assertIn("Pyn'in sesi yarım kaldı", log)
        self.assertIn('DLL load failed', log)

    def test_a_voice_already_working_keeps_working_when_another_install_fails(self):
        self.set_up_voice_typing()
        self.install()
        ses.voice_file(self.state, 'onnx/vocoder.onnx').write_bytes(b'eski')

        def refused(url, target, sha256, say=print):
            raise ses.DownloadRefused(url, 'adres isteği reddetti (HTTP 403)')
        with self.assertRaises(ses.DownloadRefused):
            ses.install_natural(self.state, say=self.said.append, run=self.run_command, popen=popen_from(self.run_command),
                                download_checked=refused)
        self.assertEqual(ses.natural_languages(self.state), ['tr', 'en'])

    def test_failures_are_said_with_codes_of_their_own(self):
        self.set_up_voice_typing()
        self.away, real = {'huggingface.co'}, ses.install_natural
        with mock.patch.object(ses, 'install_natural', lambda state, say: real(
                state, say=say, run=self.run_command, popen=popen_from(self.run_command), download_checked=self.download)), \
                mock.patch('sys.stdout', io.StringIO()):
            with self.assertRaises(ses.SetupError) as raised:
                ses.main(['dogal-ses', 'kur', '--json'], state=self.state)
            self.assertEqual(raised.exception.code, 'natural_voice_network')
            self.assertIn('huggingface.co adresine ulaşılamıyor', str(raised.exception))
            self.away, self.free = set(), int(1e8)
            with self.assertRaises(ses.SetupError) as raised:
                ses.main(['dogal-ses', 'kur', '--json'], state=self.state)
            self.assertEqual(raised.exception.code, 'natural_voice_disk_full')
            self.assertIn('yaklaşık 0,7 GB', str(raised.exception))
        self.assertEqual(self.fetched, [])

    def test_the_command_line_says_each_step_and_the_result(self):
        self.set_up_voice_typing()
        out = io.StringIO()
        with mock.patch.object(ses, 'install_natural', lambda state, say: (say('Ses deneniyor…'), {'status': 'kuruldu', 'diller': ['tr']})[1]), \
                mock.patch('sys.stdout', out):
            self.assertEqual(ses.main(['dogal-ses', 'kur', '--json'], state=self.state), 0)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(lines[0], {'adim': 'Ses deneniyor…'})
        self.assertEqual(lines[-1]['status'], 'kuruldu')
        self.assertIn('Pyn\'in sesi kuruldu', ses.human({'status': 'kuruldu'}, 'dogal-ses'))

    def test_removing_it_keeps_voice_typing(self):
        self.set_up_voice_typing()
        self.install()
        self.commands = []
        result = ses.uninstall_natural(self.state, run=self.run_command)
        self.assertEqual(result['status'], 'kaldirildi')
        self.assertFalse(ses.natural_dir(self.state).exists())
        self.assertEqual(self.commands, [], "onnxruntime stays: Whisper's engine listens for speech with it")
        self.assertTrue(ses.installed(self.state), 'voice typing stays')
        self.assertEqual(ses.natural_languages(self.state), [])
        self.assertEqual(ses.uninstall_natural(self.state, run=self.run_command)['status'], 'zaten-yok')

    def test_piper_from_a_test_build_is_taken_away_once_the_new_voice_works(self):
        self.set_up_voice_typing()
        piper = ses.ses_dir(self.state) / ses.PIPER_DIR
        piper.mkdir()
        (piper / 'tr_TR-dfki-medium.onnx').write_bytes(b'eski ses')
        self.assertEqual(ses.natural_languages(self.state), [], 'the earlier voice is not the one spoken with now')
        self.install()
        self.assertFalse(piper.exists())
        self.assertEqual(self.commands[-1][-4:], ['uninstall', '--disable-pip-version-check', '-y', 'piper-tts'])

    def test_a_voice_whose_file_is_gone_is_not_spoken_with(self):
        self.set_up_voice_typing()
        self.install()
        marker = ses.natural_dir(self.state) / ses.MARKER
        whole = marker.read_text(encoding='utf-8')
        marker.write_text('{"tamam": false}', encoding='utf-8')
        self.assertEqual(ses.natural_languages(self.state), [], 'an install that did not finish')
        marker.write_text(whole, encoding='utf-8')
        ses.voice_file(self.state, 'voice_styles/M1.json').unlink()
        self.assertEqual(ses.natural_languages(self.state), [])

    def test_the_voice_is_pinned_to_one_commit_and_its_digests(self):
        source = (SCRIPTS / 'beyin_v3_ses.py').read_text(encoding='utf-8')
        self.assertRegex(source, r"PYN_REVISION = '[0-9a-f]{40}'", 'a commit of Supertone/supertonic-3, not a branch')
        for name, (size, digest) in REAL_PIN.items():
            self.assertGreater(size, 0, name)
            self.assertRegex(digest, r'^[0-9a-f]{64}$', name)
        for style in ses.PYN_VOICES.values():
            self.assertIn('voice_styles/%s.json' % style, REAL_PIN)


class EntryErrorTest(unittest.TestCase):
    def test_beyin_py_says_a_failed_setup_with_its_code(self):
        from v3_package_helpers import install, isolated_env, run_python
        with tempfile.TemporaryDirectory(prefix='v3-ses-giris-') as tmp:
            root = Path(tmp)
            vault, state = root / 'vault', root / 'state'
            vault.mkdir()
            env = isolated_env(root / 'home')
            installed = install(vault, state, env)
            self.assertEqual(installed.returncode, 0, installed.stderr)
            blocked = root / 'dosya'
            blocked.write_text('')  # the voice folder's name taken by a file: the install cannot begin
            done = run_python(vault / 'beyin.py', ['ses', 'kur', '--json'], vault, dict(env, BEYIN_SES_DIR=str(blocked)))
            self.assertEqual(done.returncode, 1, done.stderr)
            error = json.loads(done.stderr.decode('utf-8').strip().splitlines()[-1])
            self.assertEqual((error['error'], error['code']), ('SetupError', 'voice_failed'))
            self.assertTrue(error['message'].startswith('Sesle yazma kurulamadı'), error['message'])


FAKE_HELPER = r'''
import json, sys
print(json.dumps({"olay": "yukleniyor"}), flush=True)
print(json.dumps({"olay": "hazir", "aciklama": "sahte (islemci)"}), flush=True)
for line in sys.stdin:
    command = json.loads(line)
    name = command["komut"]
    if name == "dinle":
        print(json.dumps({"olay": "dinliyor"}), flush=True)
    elif name == "bitir":
        print(json.dumps({"olay": "ceviriyor"}), flush=True)
        print(json.dumps({"olay": "metin", "metin": "Toplantı notu", "komut": "kaydet"}, ensure_ascii=False), flush=True)
    elif name == "kapat":
        break
'''


class TimesTest(unittest.TestCase):
    """The steps' times (ses.TIMES_FILE): a step's name, when and how long, and nothing that was said."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-sureler-')
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / 'beyin-v3' / 'sureler.jsonl'

    def lines(self):
        return [json.loads(line) for line in self.file.read_text(encoding='utf-8').splitlines()]

    def test_a_step_is_written_as_its_name_when_and_how_long_and_named_numbers_only(self):
        self.assertTrue(ses.record_time('yazi', 1.2345, path=self.file, ses_sn=3.21, metin='Yarın toplantı var', ses_sn_yazi='x'))
        (line,) = self.lines()
        self.assertEqual(set(line), {'at', 'adim', 'ms', 'ses_sn'})
        self.assertEqual((line['adim'], line['ms'], line['ses_sn']), ('yazi', 1234, 3.2))
        self.assertRegex(line['at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$')
        self.assertNotIn('Yarın', self.file.read_text(encoding='utf-8'))

    def test_what_is_not_a_step_or_not_a_time_is_not_written(self):
        for step, seconds in (('baska', 1.0), ('yazi', -0.1), ('yazi', float('nan')), ('yazi', True), ('yazi', '1'), ('yazi', 90000)):
            self.assertFalse(ses.record_time(step, seconds, path=self.file), (step, seconds))
        self.assertFalse(self.file.exists())

    def test_a_full_file_is_kept_aside_and_begun_anew(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text('x' * (ses.TIMES_MAX + 1), encoding='utf-8')
        self.assertTrue(ses.record_time('acilis', 2.0, path=self.file))
        self.assertEqual([line['adim'] for line in self.lines()], ['acilis'])
        self.assertTrue(self.file.with_name('sureler.jsonl.1').is_file())

    def test_a_file_that_cannot_be_kept_aside_still_takes_the_line(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text('x' * (ses.TIMES_MAX + 1), encoding='utf-8')
        with mock.patch.object(ses.os, 'replace', side_effect=PermissionError(13, 'held open')):
            self.assertTrue(ses.record_time('yazi', 1.0, path=self.file))
        self.assertTrue(self.file.read_text(encoding='utf-8').endswith('"adim": "yazi", "ms": 1000}\n'))

    def test_these_tests_time_into_a_file_of_their_own_never_the_persons(self):
        # On Windows, with no file named, the helper times into the person's %LOCALAPPDATA%: these tests name theirs.
        person = Path(PERSON_LOCALAPPDATA or Path.home() / 'AppData' / 'Local') / 'beyin-v3' / ses.TIMES_FILE
        with mock.patch.object(sys, 'platform', 'win32'):
            used = ses.times_file()
        self.assertNotEqual(used, person)
        self.assertEqual(used.parent, Path(_TIMES_DIR.name), 'the module\'s own file')
        with mock.patch.dict(os.environ, {'LOCALAPPDATA': str(person.parent.parent)}), mock.patch.object(sys, 'platform', 'win32'):
            self.assertNotEqual(ses.times_file(), person, 'not even with the person\'s LOCALAPPDATA in the environment')

    def test_a_file_that_cannot_be_written_is_not_the_voices_trouble(self):
        blocked = Path(self.tmp.name) / 'dosya'
        blocked.write_text('', encoding='utf-8')
        self.assertFalse(ses.record_time('yazi', 1.0, path=blocked / 'sureler.jsonl'))

    def test_the_file_is_windows_own_or_the_one_named(self):
        with mock.patch.dict(os.environ, {ses.TIMES_ENV: str(self.file)}):
            self.assertEqual(ses.times_file(), self.file)
        with mock.patch.dict(os.environ, {'LOCALAPPDATA': self.tmp.name}), mock.patch.object(sys, 'platform', 'win32'):
            os.environ.pop(ses.TIMES_ENV, None)
            self.assertEqual(ses.times_file(), Path(self.tmp.name) / 'beyin-v3' / 'sureler.jsonl')
        with mock.patch.dict(os.environ, {}), mock.patch.object(sys, 'platform', 'linux'):
            os.environ.pop(ses.TIMES_ENV, None)
            self.assertIsNone(ses.times_file(), 'the voice is Windows\' only: a test\'s helper writes nothing of the person\'s')

    def test_a_moment_from_another_process_is_taken_only_when_it_can_be_one(self):
        self.assertEqual(ses.seconds_since(100.0, 102.5), 2.5)
        for moment in (None, 'dün', True, 200.0, 100.0 - 7200):
            self.assertIsNone(ses.seconds_since(moment, 102.5), moment)

    def test_the_listener_times_the_window_the_wake_phrase_opened_once_it_is_drawn(self):
        drawn, written = [], []
        window = types.SimpleNamespace(update_idletasks=lambda: drawn.append(1))
        fake = types.SimpleNamespace(seconds_since=ses.seconds_since, record_time=lambda step, seconds: written.append((step, seconds)))
        self.assertEqual(yakala.time_wake_window({'olay': 'uyandi', 'duydu_at': 100.0}, window, fake, now=103.25), 3.25)
        self.assertEqual((drawn, written), ([1], [('uyandirma_pencere', 3.25)]))
        self.assertIsNone(yakala.time_wake_window({'olay': 'uyandi'}, window, fake, now=103.25), 'an older helper says no moment')
        self.assertIsNone(yakala.time_wake_window({'olay': 'uyandi', 'duydu_at': 100.0}, None, fake, now=103.25))
        self.assertEqual(len(written), 1)


class TrialWakeTest(unittest.TestCase):
    def test_the_wake_trial_says_what_was_heard_and_whether_the_window_would_open(self):
        events = [{'olay': 'dinliyor', 'sn': 20, 'mikrofon': 'Mikrofon (USB)', 'model': 'large-v3-turbo', 'soz': 'pyn not al'},
                  {'olay': 'duyulan', 'metin': '[unk] not al'},
                  {'olay': 'karar', 'karar': 'aday', 'duyulan': '[unk] not al', 'whisper': 'Payn, not al.', 'uyanir': True},
                  {'olay': 'karar', 'karar': 'aday', 'duyulan': '[unk] not al', 'whisper': 'Bunu not al.', 'uyanir': False},
                  {'olay': 'karar', 'karar': 'soz', 'duyulan': 'pay not al', 'uyanir': True}]
        asked = []

        def popen(command, **_options):
            asked.append(command)
            lines = [json.dumps(event, ensure_ascii=False) + '\n' for event in events]
            return types.SimpleNamespace(stdout=iter(lines), wait=lambda: 0)

        said = []
        with tempfile.TemporaryDirectory(prefix='v3-ses-dene-') as tmp:
            self.assertEqual(ses.trial_wake(Path(tmp), 20, False, popen=popen, say=said.append), 0)
        self.assertEqual(asked[0][-2:], ['--dene-uyandirma', '20'])
        text = '\n'.join(said)
        self.assertIn('20 saniye dinliyorum · Mikrofon (USB)', text)
        self.assertIn('"Pyn, not al" de', text)
        self.assertIn('küçük model: [unk] not al', text)
        self.assertIn('Whisper: “Payn, not al.” · pencere açılırdı ✓', text)
        self.assertIn('Whisper: “Bunu not al.” · Pyn\'in adını duymadı, pencere açılmazdı ✗', text)
        self.assertIn('sözü tam duydu: pencere açılırdı ✓', text)


class WorkerTest(unittest.TestCase):
    def test_commands_go_in_and_events_come_out_one_line_each(self):
        with tempfile.TemporaryDirectory(prefix='v3-ses-isci-') as tmp:
            script = Path(tmp) / 'sahte.py'
            script.write_text(FAKE_HELPER, encoding='utf-8')
            worker = ses.Worker(Path(tmp) / 'state', command=[sys.executable, '-u', str(script)])
            try:
                events = self.until(worker, 'hazir')
                self.assertEqual([e['olay'] for e in events], ['yukleniyor', 'hazir'])
                self.assertTrue(worker.send('dinle'))
                self.assertEqual(self.until(worker, 'dinliyor')[-1]['olay'], 'dinliyor')
                worker.send('bitir')
                spoken = self.until(worker, 'metin')[-1]
                self.assertEqual((spoken['metin'], spoken['komut']), ('Toplantı notu', 'kaydet'))
            finally:
                worker.close()
            self.assertFalse(worker.alive)
            self.assertEqual(self.until(worker, 'bitti')[-1]['olay'], 'bitti', 'a helper that ends says so')
            self.assertFalse(worker.send('dinle'), 'nothing is sent to a helper that is gone')

    def until(self, worker, kind, wait=10.0):
        seen, deadline = [], time.monotonic() + wait
        while time.monotonic() < deadline:
            seen.extend(worker.take())
            if any(e.get('olay') == kind for e in seen):
                return seen
            time.sleep(0.02)
        self.fail('no %s event; saw %s' % (kind, seen))


# The helper's stdin reader on its own: what it reads is printed, and while it waits on an empty
# pipe the main thread does what a MinGW-built library (numpy's) does as it loads, an fstat of stdin.
STDIN_PROBE = r'''
import ctypes, importlib.util, queue, sys, threading, time
spec = importlib.util.spec_from_file_location('isci', sys.argv[1])
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
read = queue.Queue()
threading.Thread(target=lambda: ([read.put(line) for line in helper._stdin_lines()], read.put(None)), daemon=True).start()
if sys.argv[2] == 'kutuphane':
    time.sleep(0.5)  # the reader waits on the empty pipe
    ctypes.CDLL('msvcrt')._fstat64(0, ctypes.create_string_buffer(64))
    print('yuklendi', flush=True)
while True:
    line = read.get()
    print('<son>' if line is None else 'satir ' + line.strip(), flush=True)
    if line is None:
        break
'''


class StdinTest(unittest.TestCase):
    """The helper's commands come on stdin, a pipe from yakala's listener."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-stdin-')
        self.addCleanup(self.tmp.cleanup)  # after the probe is gone: it holds files in there

    def run_probe(self, mode, stdin):
        script = Path(self.tmp.name) / 'stdin_deneme.py'
        script.write_text(STDIN_PROBE, encoding='utf-8')
        worker = ses.write_worker(Path(self.tmp.name) / 'state')
        proc = subprocess.Popen([sys.executable, '-u', str(script), str(worker), mode],
                                stdin=stdin, stdout=subprocess.PIPE, text=True, encoding='utf-8')
        self.addCleanup(lambda: (proc.kill(), proc.wait(), proc.stdout.close()))
        said = queue.Queue()
        threading.Thread(target=lambda: [said.put(line.strip()) for line in proc.stdout], daemon=True).start()
        return proc, said

    def next_line(self, said, why):
        try:
            return said.get(timeout=10)
        except queue.Empty:
            self.fail('nothing in 10 s: ' + why)

    @unittest.skipUnless(os.name == 'nt', 'a read left waiting holds a Windows pipe')
    def test_a_library_loading_while_no_command_comes_is_not_held_up(self):
        # A read left waiting on the pipe held numpy's first load (the wake listener's microphone
        # opening) until a command came: always-listen had to be switched off and on.
        proc, said = self.run_probe('kutuphane', subprocess.PIPE)
        self.assertEqual(self.next_line(said, 'the library waited for a command'), 'yuklendi')
        proc.stdin.write('{"komut": "ayar"}\n')
        proc.stdin.flush()
        self.assertEqual(self.next_line(said, 'a command was not read'), 'satir {"komut": "ayar"}')
        proc.stdin.write('{"komut": "uyandirma", "acik": true}\n{"komut": "dinle"}\n')  # two at once
        proc.stdin.flush()
        self.assertEqual([self.next_line(said, 'two commands'), self.next_line(said, 'two commands')],
                         ['satir {"komut": "uyandirma", "acik": true}', 'satir {"komut": "dinle"}'])
        proc.stdin.close()
        self.assertEqual(self.next_line(said, 'the closed pipe was not its end'), '<son>')

    def test_stdin_that_is_not_a_pipe_is_read_as_it_is(self):
        given = Path(self.tmp.name) / 'komutlar.txt'
        given.write_text('{"komut": "dinle"}\n{"komut": "bitir"}\n', encoding='utf-8')
        with open(given, 'rb') as stdin:
            _proc, said = self.run_probe('dosya', stdin)
        self.assertEqual([self.next_line(said, 'a file as stdin') for _ in range(3)],
                         ['satir {"komut": "dinle"}', 'satir {"komut": "bitir"}', '<son>'])


class FakeWorker:
    def __init__(self):
        self.sent, self.values = [], []

    def send(self, command, **values):
        self.sent.append(command)
        self.values.append(values)
        return True


class PopupVoiceTest(unittest.TestCase):
    """The capture window ("Not al") with a microphone, built on a hidden Tk root and never shown."""

    def setUp(self):
        try:
            import tkinter as tk
            self.root = tk.Tk()
        except Exception as exc:  # no Tk, or no display
            self.skipTest('Tk yok: %s' % exc)
        self.root.withdraw()
        # Built and never shown, as the tests' listener does it: no window put on screen, and on a
        # Mac none of the native window calls (_style_mac). A Tk update() in a test with them hung
        # GitHub's macOS runner for good (17-18 October); these tests need no update() either.
        patcher = mock.patch.dict(os.environ, {'BEYIN_YAKALA_GIZLI': '1'})
        patcher.start()
        self.addCleanup(patcher.stop)
        # Tk's images are freed here, after the root: freed later on another test's thread, each
        # one waits there for a main loop that is not running.
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        from unittest.mock import patch
        # Nothing appears on the screen and nothing is read from the person's clipboard, nor the
        # desktop app's language setting (masaustu.json): an English app made these windows English.
        for target in ('tkinter.Toplevel.deiconify', 'tkinter.Toplevel.lift', 'tkinter.Toplevel.focus_force'):
            patcher = patch(target, lambda *_a, **_k: None)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in (('_clipboard', lambda _root: ''), ('clipboard_image', lambda *_a: None), ('_bring_to_front', lambda *_a: False),
                            ('_desktop_language', lambda: 'tr')):
            patcher = patch.object(yakala, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-pencere-')
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name) / 'Kasa'
        self.vault.mkdir()
        self.link = yakala.VoiceLink(FakeWorker())

    def window(self, **options):
        win = yakala.popup(self.vault, {}, master=self.root, state=Path(self.tmp.name) / 'state', voice=self.link, **options)
        self.root.update_idletasks()
        return win

    @staticmethod
    def texts(win):
        canvas = next(child for child in win.winfo_children() if child.winfo_class() == 'Canvas')
        return [canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text']

    def cards(self):
        return list((self.vault / yakala.INBOX).glob('*.md'))

    def test_it_is_named_for_what_it_does_and_says_what_to_do_while_it_listens(self):
        self.link.ready = True
        win = self.window()
        texts = self.texts(win)
        self.assertIn('Not al', texts)
        self.assertNotIn('Beyne at', texts)
        self.assertTrue(any(text.startswith('Konuşmak için mikrofona tıkla') for text in texts), 'what a press does')
        commands = next(text for text in texts if text.startswith('Komutlar:'))
        for said in ('“kaydet”', '“resmi ekle”', '“son kelimeyi sil”', '“son cümleyi sil”', '“hepsini sil”', '“iptal”'):
            self.assertIn(said, commands, 'the spoken commands are written down')
        win.voice_toggle()
        win.voice_event({'olay': 'dinliyor', 'mikrofon': 'Microphone (HyperX Cloud III Wireless)'})
        texts = self.texts(win)
        self.assertIn('● Dinliyorum · Microphone (HyperX Cloud III Wireless)', texts, 'which microphone is listened to')
        self.assertTrue(any('Susunca yazarım' in text and 'Enter' in text and 'Esc' in text for text in texts),
                        'how to stop is said while it listens')

    def test_it_listens_as_it_opens_and_typing_lets_the_microphone_go(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        self.assertEqual(self.link.worker.sent, ['dinle'], 'listening at once')
        win.voice_event({'olay': 'dinliyor'})
        win.typed()
        self.assertEqual(self.link.worker.sent, ['dinle', 'iptal'], 'a key typed: the microphone goes')
        self.assertTrue(any('Yazmaya başladın' in text for text in self.texts(win)))
        # What the helper still says about that recording changes nothing.
        for event in ({'olay': 'dinliyor'}, {'olay': 'metin', 'metin': '', 'komut': None}):
            win.voice_event(event)
        self.assertIn('Yazmaya başladın; dinlemeyi bıraktım', self.texts(win), 'still let go')
        win.voice_toggle()
        self.assertEqual(self.link.worker.sent, ['dinle', 'iptal', 'dinle'], 'and a press listens again')

    def test_opened_before_the_model_is_loaded_it_listens_once_it_is(self):
        win = self.window(auto_listen=True)
        self.assertEqual(self.link.worker.sent, [])
        self.assertTrue(any(text.startswith('Ses hazırlanıyor') for text in self.texts(win)))
        self.link.ready = True
        win.voice_event({'olay': 'hazir', 'aciklama': 'large-v3-turbo (ekran kartı, Vulkan)'})
        self.assertEqual(self.link.worker.sent, ['dinle'])

    def test_opened_listening_it_takes_dictation_until_pyn_kaydet(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        self.assertEqual((self.link.worker.sent, self.link.worker.values), (['dinle'], [{'surekli': True}]),
                         'one dictation: the helper keeps the microphone open between sentences')
        win.voice_event({'olay': 'dinliyor'})
        self.assertTrue(any('Pyn, kaydet' in text for text in self.texts(win)), 'how to finish is said')
        # A pause: the sentence is written in and the microphone was never let go.
        win.voice_event({'olay': 'metin', 'metin': 'Cuma günü', 'komut': None, 'son': False})
        self.assertEqual(self.link.worker.sent, ['dinle'], 'nothing to ask: it still listens')
        self.assertTrue(any(text.startswith('● Dinliyorum') for text in self.texts(win)))
        self.assertEqual(self.cards(), [])
        win.voice_event({'olay': 'metin', 'metin': 'sunum provası', 'komut': 'kaydet', 'son': True})
        cards = self.cards()
        self.assertEqual(len(cards), 1, 'saved without a key pressed')
        self.assertIn('Cuma günü sunum provası', cards[0].read_text(encoding='utf-8'))

    def test_a_long_silence_ends_the_dictation(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor'})
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': None, 'son': True})  # the helper's own end
        self.assertEqual(self.link.worker.sent, ['dinle'], 'it does not listen again by itself')
        self.assertIn('Bir süredir ses gelmedi; dinlemeyi bıraktım', self.texts(win))

    def test_enter_while_it_listens_ends_it_and_saves_what_was_said(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor'})
        win.enter()
        self.assertEqual(self.link.worker.sent, ['dinle', 'bitir'])
        self.assertEqual(self.cards(), [], 'not saved before the words are written')
        win.voice_event({'olay': 'ceviriyor'})
        win.voice_event({'olay': 'metin', 'metin': 'Cuma', 'komut': None, 'son': False})
        self.assertEqual(self.cards(), [], 'a sentence said before it: the last one is still to come')
        win.voice_event({'olay': 'metin', 'metin': 'sunum provası', 'komut': None, 'son': True})
        cards = self.cards()
        self.assertEqual(len(cards), 1)
        self.assertIn('Cuma sunum provası', cards[0].read_text(encoding='utf-8'))

    def test_sil_in_a_dictation_clears_the_field_and_it_goes_on_listening(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor'})
        win.voice_event({'olay': 'metin', 'metin': 'yanlış bir şey', 'komut': None, 'son': False})
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': 'sil', 'son': False})
        win.voice_event({'olay': 'metin', 'metin': 'Doğrusu bu', 'komut': 'kaydet', 'son': True})
        cards = self.cards()
        self.assertEqual(len(cards), 1)
        self.assertNotIn('yanlış', cards[0].read_text(encoding='utf-8'))
        self.assertIn('Doğrusu bu', cards[0].read_text(encoding='utf-8'))

    def field(self, win):
        return next(child for child in win.winfo_children() if child.winfo_class() == 'Text')

    def test_son_kelimeyi_sil_and_son_cumleyi_sil_take_back_what_was_said_and_it_goes_on(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor'})
        win.voice_event({'olay': 'metin', 'metin': 'Toplantı yarın.', 'komut': None, 'son': False})
        win.voice_event({'olay': 'metin', 'metin': 'Saat beş altı', 'komut': 'kelime_sil', 'son': False})
        self.assertEqual(self.field(win).get('1.0', 'end-1c'), 'Toplantı yarın. Saat beş')
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': 'cumle_sil', 'son': False})
        self.assertEqual(self.field(win).get('1.0', 'end-1c'), 'Toplantı yarın.')
        self.assertEqual(self.link.worker.sent, ['dinle'], 'it still listens')
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': 'cumle_sil', 'son': False})
        self.assertTrue(any('Konuş, ben yazayım' in text for text in [self.field(win).get('1.0', 'end-1c')]), 'nothing left: the hint again')
        win.voice_event({'olay': 'metin', 'metin': 'Saat altıda', 'komut': 'kaydet', 'son': True})
        self.assertIn('Saat altıda', self.cards()[0].read_text(encoding='utf-8'))

    def test_panodaki_resmi_ekle_adds_the_picture_copied_last_and_the_note_is_saved_with_it(self):
        from unittest.mock import patch
        folder = Path(tempfile.mkdtemp(prefix='v3-pano-'))
        png = folder / 'pano-goruntusu.png'
        png.write_bytes(bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000'
                                      '1f15c4890000000d49444154789c6300010000050001'
                                      '0d0a2db40000000049454e44ae426082'))
        picture = {'path': str(png), 'folder': str(folder), 'width': 1, 'height': 1, 'age': None, 'stale': False, 'on': False}
        self.link.ready = True
        win = self.window(auto_listen=True)  # nothing on the clipboard as it opened
        win.voice_event({'olay': 'dinliyor'})
        with patch.object(yakala, 'clipboard_image', lambda *_a: dict(picture)):
            win.voice_event({'olay': 'metin', 'metin': 'Hata yine çıktı', 'komut': 'resim_ekle', 'son': False})
        self.assertTrue(any('Panodaki görüntü eklendi' in text for text in self.texts(win)), 'it says the picture goes')
        win.voice_event({'olay': 'metin', 'metin': 'Ekranı Ali\'ye göster', 'komut': 'kaydet', 'son': True})
        card = self.cards()[0].read_text(encoding='utf-8')
        self.assertIn('Hata yine çıktı', card)
        saved = [path for path in (self.vault / yakala.INBOX / 'dosyalar').glob('*') if not path.name.startswith('.')]
        self.assertEqual(len(saved), 1, 'the picture is saved with the note')

    def test_panodaki_resmi_ekle_with_nothing_on_the_clipboard_says_so(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor'})
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': 'resim_ekle', 'son': False})
        self.assertTrue(any('Panoda görüntü yok' in text for text in self.texts(win)))

    def test_a_long_note_wraps_and_the_window_grows_to_show_it(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        canvas = next(child for child in win.winfo_children() if child.winfo_class() == 'Canvas')
        before = int(canvas.cget('height'))
        win.voice_event({'olay': 'dinliyor'})
        said = 'Şu an ne yapıyoruz? Bunların hepsini kaydedip yarın sabah toplantıda konuşalım, sonra da raporu bitirelim.'
        win.voice_event({'olay': 'metin', 'metin': said, 'komut': None, 'son': False})
        field = self.field(win)
        self.assertEqual(field.get('1.0', 'end-1c'), said, 'all of it in the field')
        self.assertGreater(int(field.cget('height')), 1, 'more than one line shown')
        self.assertGreater(int(canvas.cget('height')), before, 'the window grew with it')
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': 'sil', 'son': False})
        self.assertEqual((int(field.cget('height')), int(canvas.cget('height'))), (1, before), 'and back once emptied')

    def test_typing_in_a_dictation_keeps_what_was_said_before_but_no_command(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor'})
        win.typed()
        self.assertEqual(self.link.worker.sent, ['dinle', 'iptal'])
        win.voice_event({'olay': 'metin', 'metin': 'Söylenen', 'komut': 'kaydet', 'son': False})
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': None, 'son': True})
        self.assertEqual(self.cards(), [], 'nothing saved by itself once typing began')
        win.enter()
        self.assertIn('Söylenen', self.cards()[0].read_text(encoding='utf-8'))

    def test_a_window_writes_in_only_the_sentences_of_the_recording_it_began(self):
        # 1 November, Windows: Ctrl+Alt+C opened a window and text came into it, the microphone
        # shown off: the sentences of a recording an earlier window had let go.
        self.link.ready = True
        win = self.window()
        field = self.field(win)
        win.voice_event({'olay': 'metin', 'metin': 'Eski cümle', 'komut': None, 'son': False, 'tur': 1})
        win.voice_event({'olay': 'metin', 'metin': 'Eski son', 'komut': None, 'son': True})
        self.assertNotIn('Eski', field.get('1.0', 'end-1c'), 'not listening: nothing is written in')
        win.voice_toggle()
        self.assertEqual(self.link.worker.sent, ['dinle'])
        win.voice_event({'olay': 'metin', 'metin': 'Eski cümle', 'komut': None, 'son': False, 'tur': 1})
        self.assertNotIn('Eski', field.get('1.0', 'end-1c'), 'asked to listen, its own recording not begun yet')
        win.voice_event({'olay': 'dinliyor', 'tur': 2})
        win.voice_event({'olay': 'metin', 'metin': 'Eski son', 'komut': 'kaydet', 'son': True, 'tur': 1})
        self.assertEqual(self.cards(), [], 'another recording\'s "kaydet" saves nothing here')
        win.voice_event({'olay': 'metin', 'metin': 'Yeni not', 'komut': None, 'son': False, 'tur': 2})
        win.voice_event({'olay': 'hata', 'neden': 'ceviri', 'mesaj': 'eski hata', 'tur': 1})
        self.assertFalse(any('eski hata' in text for text in self.texts(win)))
        win.voice_event({'olay': 'metin', 'metin': 'kaydedilsin', 'komut': 'kaydet', 'son': True, 'tur': 2})
        card = self.cards()[0].read_text(encoding='utf-8')
        self.assertIn('Yeni not kaydedilsin', card)
        self.assertNotIn('Eski', card)

    def test_a_window_closed_while_its_words_are_written_gives_them_up(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor', 'tur': 1})
        win.enter()
        win.voice_event({'olay': 'ceviriyor', 'tur': 1})
        win.leave()  # Esc while the helper writes
        self.assertEqual(self.link.worker.sent, ['dinle', 'bitir', 'iptal'], 'the helper writes none of it into the next window')

    def test_typing_asks_the_helper_to_keep_the_sentences_said_before(self):
        self.link.ready = True
        win = self.window(auto_listen=True)
        win.voice_event({'olay': 'dinliyor', 'tur': 3})
        win.typed()
        self.assertEqual((self.link.worker.sent, self.link.worker.values[-1]), (['dinle', 'iptal'], {'sakla': True}))
        win.voice_event({'olay': 'metin', 'metin': 'Söylenen', 'komut': None, 'son': False, 'tur': 3})
        self.assertIn('Söylenen', self.field(win).get('1.0', 'end-1c'))

    def test_the_wake_phrase_said_to_an_open_window_begins_a_dictation(self):
        self.link.ready = True
        win = self.window()
        win.voice_event({'olay': 'dinliyor'})
        win.voice_event({'olay': 'uyandi'})
        self.assertTrue(any('Pyn, kaydet' in text for text in self.texts(win)), 'it takes dictation')

    def test_what_is_said_is_written_into_the_field_and_kaydet_at_the_end_saves_it(self):
        self.link.ready = True
        win = self.window()
        win.voice_toggle()
        self.assertEqual(self.link.worker.sent, ['dinle'])
        for event in ({'olay': 'dinliyor'}, {'olay': 'seviye', 'deger': 0.6}, {'olay': 'ceviriyor'}):
            win.voice_event(event)
        win.voice_toggle()  # writing: a press does nothing more
        self.assertEqual(self.link.worker.sent, ['dinle'])
        win.voice_event({'olay': 'metin', 'metin': 'Yarın onda toplantı', 'komut': 'kaydet'})
        cards = list((self.vault / yakala.INBOX).glob('*.md'))
        self.assertEqual(len(cards), 1, 'saved as a card in the inbox')
        self.assertIn('Yarın onda toplantı', cards[0].read_text(encoding='utf-8'))

    def test_a_quiet_microphone_that_hears_speech_is_not_called_silent(self):
        # Seen: "Mikrofondan ses gelmiyor" over a sentence being written, from a headset with little gain.
        self.link.ready = True
        clock = types.SimpleNamespace(t=1000.0)
        with mock.patch.object(yakala, 'time_now', lambda: clock.t):
            win = self.window()
            win.voice_toggle()
            win.voice_event({'olay': 'dinliyor', 'mikrofon': 'HyperX'})
            clock.t += 4
            win.voice_event({'olay': 'seviye', 'deger': 0.1, 'konusma': True})
            self.assertFalse(any('ses gelmiyor' in text for text in self.texts(win)), 'speech came in')
            win.voice_event({'olay': 'dinliyor', 'mikrofon': 'HyperX'})
            clock.t += 4
            win.voice_event({'olay': 'seviye', 'deger': 0.0})
            # 30 October: a headset with a noise gate sends exact silence until the first word; a pause is not a dead microphone.
            self.assertFalse(any('ses gelmiyor' in text for text in self.texts(win)), 'a pause before the first word: not said')
            clock.t += yakala.SILENT_MIC_AFTER
            win.voice_event({'olay': 'seviye', 'deger': 0.0})
            self.assertTrue(any('Mikrofondan ses gelmiyor · HyperX' in text for text in self.texts(win)), 'nothing at all for long: said')
            win.voice_event({'olay': 'metin', 'metin': 'Beni duyuyor musun?', 'son': False})
            self.assertFalse(any('ses gelmiyor' in text for text in self.texts(win)), 'a sentence written: the warning goes')
            self.assertTrue(any('Dinliyorum' in text for text in self.texts(win)))
            clock.t += yakala.SILENT_MIC_AFTER + 1
            win.voice_event({'olay': 'seviye', 'deger': 0.0})
            self.assertFalse(any('ses gelmiyor' in text for text in self.texts(win)), 'and does not come back in that dictation')

    def test_opened_by_the_wake_phrase_it_is_already_listening_and_closing_lets_the_microphone_go(self):
        win = self.window(listening=True)
        win.voice_toggle()
        self.assertEqual(self.link.worker.sent, ['bitir'], 'a press ends what the wake phrase began')
        win.voice_event({'olay': 'dinliyor'})
        win.leave()  # Esc
        self.assertEqual(self.link.worker.sent, ['bitir', 'iptal'])

    def test_until_the_model_is_loaded_the_microphone_waits_and_a_failure_is_said(self):
        win = self.window()
        win.voice_toggle()
        self.assertEqual(self.link.worker.sent, [], 'not ready: nothing is recorded yet')
        self.link.ready = True
        win.voice_event({'olay': 'hazir', 'aciklama': 'large-v3-turbo (işlemci)'})
        self.assertEqual(self.link.worker.sent, ['dinle'], 'pressed while loading: it listens once loaded')
        win.voice_event({'olay': 'hata', 'neden': 'mikrofon', 'mesaj': 'Mikrofon açılamadı'})
        self.assertIn('Ses: Mikrofon açılamadı', self.texts(win))
        win.voice_toggle()
        self.assertEqual(self.link.worker.sent, ['dinle', 'dinle'], 'ready again after the failure')
        win.voice_event({'olay': 'metin', 'metin': 'sil bunu', 'komut': None})
        win.voice_event({'olay': 'metin', 'metin': '', 'komut': 'sil'})
        win.voice_event({'olay': 'bitti'})


# whisper.cpp's server stood in for: the same flags, GET / when ready, POST /inference with a WAV.
FAKE_SERVER = r'''
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
record, args = sys.argv[1], sys.argv[2:]
with open(record, 'a', encoding='utf-8') as log:
    log.write(json.dumps({'argv': args}) + '\n')
if 'kart-yok' in args and '-dev' in args:
    print('ggml_vulkan: no devices found', file=sys.stderr, flush=True)
    sys.exit(3)
port = int(args[args.index('--port') + 1])


class Answer(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'ok')

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        silent = body.count(b'\x00' * 64) > 100
        with open(record, 'a', encoding='utf-8') as log:
            log.write(json.dumps({'yol': self.path, 'wav': b'RIFF' in body and b'WAVEfmt' in body,
                                  'json': b'name="response_format"\r\n\r\njson' in body, 'sessiz': silent,
                                  'beam': b'name="beam_size"\r\n\r\n5\r\n' in body,
                                  'ipucu': b'name="prompt"\r\n\r\nPyn, Cortex\r\n' in body}) + '\n')
        text = ' [BLANK_AUDIO]\n' if silent else ' Merhaba\n dünya\n'
        payload = json.dumps({'text': text}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


HTTPServer(('127.0.0.1', port), Answer).serve_forever()
'''


class VulkanServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-sunucu-')
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        (self.folder / 'sunucu.py').write_text(FAKE_SERVER, encoding='utf-8')
        self.record = self.folder / 'kayit.jsonl'
        # The helper as it runs: written into a voice folder and loaded from there.
        spec = importlib.util.spec_from_file_location('isci_sunucu_testi', ses.write_worker(self.folder / 'state'))
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)
        self.helper.ses = ses

    def stand_in(self, *extra):
        return [sys.executable, str(self.folder / 'sunucu.py'), str(self.record), *extra]

    def seen(self):
        return [json.loads(line) for line in self.record.read_text(encoding='utf-8').splitlines()]

    def test_whisper_cpp_starts_on_a_local_port_is_warmed_up_and_is_asked_with_a_wav(self):
        import threading
        config = dict(ses.DEFAULTS, ipucu='Pyn, Cortex')
        server = self.helper.Server(self.stand_in(), self.folder / 'model.bin', config, self.folder / 'sunucu.log')
        try:
            text = self.helper.transcribe(server, b'\x10\x00\xf0\xff' * 8000, config, threading.Lock())
        finally:
            self.helper.release(server)
        self.assertEqual(text, 'Merhaba dünya', 'its lines joined, its spaces trimmed')
        self.assertIsNotNone(server.process.poll(), 'released with the helper')
        launch, warm, asked = self.seen()
        argv = launch['argv']
        self.assertEqual(argv[argv.index('--host') + 1], '127.0.0.1', 'only this machine can reach it')
        self.assertEqual(argv[argv.index('-l') + 1], 'tr')
        self.assertEqual(argv[argv.index('--prompt') + 1], 'Pyn, Cortex')
        self.assertEqual(argv[argv.index('-dev') + 1], '0')
        self.assertIn('-nt', argv)
        self.assertEqual((warm['yol'], warm['sessiz']), ('/inference', True), 'warmed up on silence before the first sentence')
        self.assertEqual((asked['wav'], asked['json'], asked['sessiz']), (True, True, False))
        # As faster-whisper writes on a CUDA card: the five best guesses weighed, the words to expect
        # as the settings say now. Taking its first guess, it wrote Turkish noticeably worse.
        self.assertEqual((asked['beam'], asked['ipucu']), (True, True))

    def test_whisper_cpp_gone_is_started_again_for_the_next_sentence(self):
        # A laptop asleep and woken: the server gone, every check and sentence failed until the listener started again.
        import threading
        config = dict(ses.DEFAULTS)
        logged = []
        self.helper.log = logged.append
        server = self.helper.Server(self.stand_in(), self.folder / 'model.bin', config, self.folder / 'sunucu.log')
        try:
            server.process.kill()
            server.process.wait(5)
            text = self.helper.transcribe(server, b'\x10\x00\xf0\xff' * 8000, config, threading.Lock())
        finally:
            self.helper.release(server)
        self.assertEqual(text, 'Merhaba dünya')
        self.assertEqual(sum(1 for one in self.seen() if 'argv' in one), 2, 'started again, once')
        self.assertTrue(any('yeniden başlatılıyor' in line for line in logged), logged)
        self.assertFalse(self.helper.keep_speed() and os.name != 'nt', 'power throttling is Windows\' only')

    def test_a_card_that_fails_is_said_and_whisper_cpp_writes_on_the_processor(self):
        from contextlib import redirect_stderr
        stand_in = self.stand_in('kart-yok')
        self.helper.ses = types.SimpleNamespace(
            engine_in_use=lambda _state, _config: 'vulkan', server_exe=lambda _state: stand_in,
            ggml_in_place=lambda _state: self.folder / 'ggml-large-v3-turbo.bin', ses_dir=lambda _state: self.folder,
            GGML_MODEL=ses.GGML_MODEL)
        errors = io.StringIO()
        with redirect_stderr(errors):
            model, what = self.helper.load_model(self.folder, dict(ses.DEFAULTS))
        self.helper.release(model)
        self.assertEqual(what, 'large-v3-turbo (işlemci, whisper.cpp)')
        self.assertIn('Vulkan açılamadı', errors.getvalue())
        self.assertIn('no devices found', errors.getvalue(), 'why, from whisper.cpp itself (isci.log)')
        first, second = [entry['argv'] for entry in self.seen() if 'argv' in entry]
        self.assertIn('-dev', first)
        self.assertIn('-ng', second)

    def test_a_card_that_fails_leaves_the_processors_quick_model_writing(self):
        # whisper.cpp's large-v3-turbo on the processor took 15-30 seconds a sentence.
        from contextlib import redirect_stderr
        stand_in = self.stand_in('kart-yok')
        self.helper.ses = types.SimpleNamespace(
            engine_in_use=lambda _state, _config: 'vulkan', server_exe=lambda _state: stand_in,
            ggml_in_place=lambda _state: self.folder / 'ggml-large-v3-turbo.bin', ses_dir=lambda _state: self.folder,
            GGML_MODEL=ses.GGML_MODEL, CPU_MODELS=ses.CPU_MODELS)
        opened = []
        self.helper._open = lambda name, device, compute, report=None: opened.append((name, device, compute)) or 'yazi'
        with redirect_stderr(io.StringIO()):
            model, what = self.helper.load_model(self.folder, dict(ses.DEFAULTS))
        self.assertEqual((model, what, opened), ('yazi', 'small (işlemci)', [('small', 'cpu', 'int8')]))
        self.assertEqual(len([entry for entry in self.seen() if 'argv' in entry]), 1, 'whisper.cpp not started on the processor')

    def test_a_cuda_download_that_broke_off_is_asked_again_by_kur_not_left_to_the_processor(self):
        # The review of 1.0.56: a cut 1.6 GB download settled the install on the processor for good.
        from contextlib import redirect_stderr
        self.helper.ses = types.SimpleNamespace(engine_in_use=lambda _state, _config: 'cuda', CUT_WORDS=ses.CUT_WORDS,
                                                CPU_MODELS=ses.CPU_MODELS)
        self.helper._cuda_dirs = lambda: None
        self.helper._cuda_compute = lambda: 'float16'

        def cut(name, device, compute, report=None):
            if device == 'cuda':
                raise OSError('httpx.RemoteProtocolError: peer closed connection without sending complete message body')
            return 'yazi'
        self.helper._open = cut
        with redirect_stderr(io.StringIO()), self.assertRaises(OSError):
            self.helper.load_model(self.folder, dict(ses.DEFAULTS), fetching=True)
        # While listening, or a card that does not work (not a cut download): the processor writes, as before.
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.helper.load_model(self.folder, dict(ses.DEFAULTS))[1], 'small (işlemci)')

        def no_card(name, device, compute, report=None):
            if device == 'cuda':
                raise RuntimeError('CUDA failed with error no CUDA-capable device is detected')
            return 'yazi'
        self.helper._open = no_card
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.helper.load_model(self.folder, dict(ses.DEFAULTS), fetching=True)[1], 'small (işlemci)')

    def test_a_cards_speed_is_measured_on_the_whole_window(self):
        require_numpy(self)
        asked = []

        class Model:
            def transcribe(self, audio, **options):
                asked.append((len(audio), options))
                return iter([]), None
        self.assertGreaterEqual(self.helper.card_seconds(Model(), dict(ses.DEFAULTS)), 0.0)
        self.assertEqual(asked[0][0], 16000)
        self.assertNotIn('vad_filter', asked[0][1], 'silence skipped by voice detection would measure nothing')

    def test_the_card_computes_as_it_can(self):
        # Asked for float16, a GTX 10xx or an MX150 refused, and the processor wrote after 3 GB of downloads.
        for kinds, expected in ((['float32', 'int8', 'int8_float32', 'float16', 'int8_float16'], 'float16'),
                                (['float32', 'int8', 'int8_float32'], 'int8_float32'), (['float32'], 'float32')):
            fake = types.SimpleNamespace(get_supported_compute_types=lambda _device, kinds=kinds: set(kinds))
            with mock.patch.dict(sys.modules, {'ctranslate2': fake}):
                self.assertEqual(self.helper._cuda_compute(), expected, kinds)

    def test_a_model_on_disk_that_will_not_load_is_not_fetched_again(self):
        fetched, asked = [], []

        class WhisperModel:
            def __init__(self, path, **options):
                asked.append((path, options['compute_type']))
                raise ValueError('Requested float16 compute type, but the target device or backend do not support efficient '
                                 'float16 computation.')
        snapshot = self.folder / 'snapshot'
        snapshot.mkdir()
        for name in ('config.json', 'model.bin', 'tokenizer.json'):
            (snapshot / name).write_text('x')
        utils = types.SimpleNamespace(download_model=lambda _name, local_files_only=False: str(snapshot), _MODELS={})
        faster = types.SimpleNamespace(WhisperModel=WhisperModel, utils=utils)
        self.helper._fetch = lambda name, _report: fetched.append(name)
        with mock.patch.dict(sys.modules, {'faster_whisper': faster, 'faster_whisper.utils': utils}):
            with self.assertRaises(ValueError):
                self.helper._open('large-v3-turbo', 'cuda', 'float16', lambda _done, _total: None)
        self.assertEqual((fetched, asked), ([], [(str(snapshot), 'float16')]))

    def test_a_download_cut_off_is_fetched_to_its_end_not_taken_for_the_model(self):
        # The network gone during `kur`: the snapshot's folder has its small files, not model.bin,
        # and an older huggingface_hub gives it as the model on disk. Taken for it, it failed to
        # load at every start and every `kur`, and nothing fetched the rest.
        snapshot = self.folder / 'snapshot'
        snapshot.mkdir()
        (snapshot / 'config.json').write_text('{}')
        fetched, asked = [], []

        class WhisperModel:
            def __init__(self, path, **_options):
                asked.append(path)
        utils = types.SimpleNamespace(download_model=lambda _name, local_files_only=False: str(snapshot), _MODELS={})
        faster = types.SimpleNamespace(WhisperModel=WhisperModel, utils=utils)

        def fetch(name, _report):
            fetched.append(name)
            (snapshot / 'model.bin').write_text('x')
            return str(snapshot)
        self.helper._fetch = fetch
        with mock.patch.dict(sys.modules, {'faster_whisper': faster, 'faster_whisper.utils': utils}):
            self.assertIsNone(self.helper._on_disk('small'))
            self.helper._open('small', 'cpu', 'int8', lambda _done, _total: None)
            self.assertEqual(self.helper._on_disk('small'), str(snapshot), 'whole now: on disk')
        self.assertEqual((fetched, asked), (['small'], [str(snapshot)]))

    def test_a_chosen_model_that_cannot_be_had_leaves_one_on_disk_writing(self):
        def opened(name, device, compute, report=None):
            if name == 'large-v3-turbo':
                raise OSError('no network')
            return 'kucuk'
        self.helper._open = opened
        self.helper._on_disk = lambda name: '/hf/small' if name == 'small' else None
        self.helper.log = lambda _text: None
        config = dict(ses.DEFAULTS, cpu_model='large-v3-turbo')
        self.assertEqual(self.helper._processor_model(config, None), ('kucuk', 'small (işlemci)'), 'says which one writes')
        self.helper._on_disk = lambda name: None
        with self.assertRaises(OSError):
            self.helper._processor_model(config, None)

    def test_a_model_under_a_turkish_user_name_is_opened_by_a_plain_path(self):
        # Kaldi and whisper.cpp open files by the ANSI code page's narrow paths: no "Ş" there.
        home = self.folder / 'Şule' / 'ses'
        (home / 'vosk-tr').mkdir(parents=True)
        here = os.getcwd()
        os.chdir(home)
        self.addCleanup(os.chdir, here)
        self.assertEqual(self.helper._here(home / 'vosk-tr'), 'vosk-tr')
        self.assertEqual(self.helper._here(self.folder / 'model.bin'), str(self.folder / 'model.bin'), 'a plain path as it is')
        self.assertEqual(self.helper._here(self.folder / 'Şule' / 'baska'), str(self.folder / 'Şule' / 'baska'), 'not under it')


class Sound:
    """A piece of recorded sound, by name: what the stand-in Whisper is asked to write."""

    def __init__(self, name, seconds=1.0):
        self.name, self.seconds = name, seconds

    def __len__(self):
        return int(self.seconds * 16000)


class FakeRecorder:
    """The microphone, played by the test: it says when someone speaks and what each sentence is."""

    def __init__(self, clock):
        self.clock, self.stream, self.level, self.said = clock, None, 0.0, []
        self.starts = self.stops = 0
        self._sentence()

    def _sentence(self):
        self.spoke, self.started, self.last_voice = False, self.clock.t, self.clock.t

    def start(self, on_chunk=None, held=False):
        self.stream, self.said, self.held_since = 'open', [], None
        self.starts += 1
        self.seeded = self.voiced = False
        self._sentence()

    def go_on(self, before=None):
        # The sound before the stream opened (the wake listener's last moment) comes first; it is
        # the phrase's end, and speech.
        if before is not None and before.name:
            self.said.insert(0, before.name)
            self.seeded = True
            self.spoke, self.last_voice = True, self.clock.t

    def speak(self, name):
        self.said.append(name)
        self.voiced = True
        self.spoke, self.last_voice = True, self.clock.t

    def phrase_only(self):
        return self.seeded and not self.voiced

    def cut(self):
        sound = Sound('+'.join(self.said))
        self.said = []
        self.seeded = False
        self._sentence()
        return sound

    def peek(self):
        return Sound('+'.join(self.said))

    def so_far(self):
        return Sound('+'.join(self.said))

    def stop(self):
        self.stream = None
        self.stops += 1
        sound, self.said = Sound('+'.join(self.said), 1.0 if self.said else 0.0), []
        return sound


class FakeWake:
    def __init__(self):
        self.running, self.verdicts, self.text, self.starts = False, [], '', 0
        self.fail, self.stall, self.last_sound = 0, False, 0.0
        self.sounded, self.silent = False, False
        self.looking, self.looks = False, []
        self.feed, self.from_app = None, False  # the desktop app's microphone, and whether it is the one heard

    def start(self):
        self.starts += 1
        if self.fail:
            self.fail -= 1
            raise OSError('Error opening InputStream: Invalid device')
        self.running, self.sounded = True, not self.silent
        self.from_app = self.feed is not None and self.feed.usable()

    def stalled(self, _moment):
        return self.stall

    def stop(self):
        self.running = False

    def heard(self, seen=None):
        if self.verdicts:
            self.text = '[unk] not al'
            return self.verdicts.pop(0)
        return None

    def look(self):
        return self.looks.pop(0) if self.looks else None

    def clip(self, until=None):
        return Sound('once')


class ServeTest(unittest.TestCase):
    """The helper's loop with the microphone, Vosk and Whisper stood in for and the clock held."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-dongu-')
        self.addCleanup(self.tmp.cleanup)
        # The helper asks the desktop app's word (desktop_file, %LOCALAPPDATA%/beyin-v3/masaustu.json) whether the
        # microphone may listen all the time. On a machine where Cortex runs that file said no, and the sixteen
        # wake tests waited for a listener that never started (30 October). Here there is no app, and nothing the
        # helper writes beside that file reaches the person's own.
        patcher = mock.patch.dict(os.environ, {'LOCALAPPDATA': self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        spec = importlib.util.spec_from_file_location('isci_dongu_testi', ses.write_worker(Path(self.tmp.name) / 'state'))
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        helper.ses = ses
        self.clock = types.SimpleNamespace(t=1000.0)
        self.recorder, self.wake = FakeRecorder(self.clock), FakeWake()
        self.events, self.asked, self.written = queue.Queue(), [], {}
        self.logged, self.refreshed = [], []
        self.hey = None  # what recognises "Hey Pyn" by its sound; without it, Whisper's writing decides
        self.hold = threading.Event()
        self.hold.set()

        def transcribe(_model, audio, _config, _lock, **_options):
            self.asked.append(audio.name)
            self.hold.wait(5)
            return self.written.get(audio.name, '')

        for name, value in (('Recorder', lambda _config: self.recorder), ('Wake', lambda _state, _config: self.wake),
                            ('load_model', lambda _state, _config, _report=None: ('model', 'sahte')), ('release', lambda _model: None),
                            ('transcribe', transcribe), ('_device_name', lambda _config: 'Mikrofon'),
                            ('warm', lambda *_args: True),
                            ('join_audio', lambda *parts: Sound('+'.join(part.name for part in parts if part.name))),
                            ('split_clip', lambda clip, _seconds=0: (clip, Sound(''))), ('hey_ear', lambda *_args: self.hey),
                            ('out', lambda **event: self.events.put(event)), ('log', lambda text: None if text.startswith('süre:') else self.logged.append(text)),
                            ('_refresh_audio', lambda: self.refreshed.append(1) or True),
                            ('now', lambda: self.clock.t)):
            setattr(helper, name, value)
        self.helper, self.lines = helper, queue.Queue()

    def serve(self, _until='hazir', **config):
        def lines():
            while True:
                line = self.lines.get()
                if line is None:
                    return
                yield line
        settings = dict(ses.DEFAULTS, **config)
        thread = threading.Thread(target=self.helper.serve, args=(Path(self.tmp.name) / 'state', settings, lines()), daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.send('kapat'), self.hold.set(), thread.join(5)))
        if _until:
            self.until(_until)

    def send(self, command, **values):
        self.lines.put(json.dumps(dict(values, komut=command)) + '\n')

    def until(self, kind, wait=5.0, **fields):
        seen, deadline = [], time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                event = self.events.get(timeout=0.02)
            except queue.Empty:
                continue
            seen.append(event)
            if event.get('olay') == kind and all(event.get(k) == v for k, v in fields.items()):
                return event
        self.fail('no %s %s; saw %s' % (kind, fields, seen))

    def quiet(self, wait=0.4):
        """What it said in a little while, `seviye` aside."""
        deadline, seen = time.monotonic() + wait, []
        while time.monotonic() < deadline:
            try:
                event = self.events.get(timeout=0.02)
            except queue.Empty:
                continue
            if event.get('olay') != 'seviye':
                seen.append(event)
        return seen

    def pause(self, seconds=1.5):
        self.clock.t += seconds

    def until_asked(self, *names, wait=5.0):
        deadline = time.monotonic() + wait
        while self.asked != list(names) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.asked, list(names), 'what Whisper was asked to write')

    def until_recording(self, wait=5.0):
        deadline = time.monotonic() + wait
        while self.recorder.stream is None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.recorder.stream, 'open')

    def test_a_dictation_keeps_the_microphone_open_while_a_sentence_is_written(self):
        self.serve()
        self.written.update({'cuma': 'Cuma günü', 'prova': 'sunum provası, Pyn kaydet.'})
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.hold.clear()  # Whisper is slow: the first sentence is still being written...
        self.recorder.speak('cuma')
        self.pause()
        self.until_asked('cuma')
        self.recorder.speak('prova')  # ...while the next one is said into the open microphone
        self.assertEqual((self.recorder.stream, self.recorder.stops), ('open', 0), 'never let go between sentences')
        self.hold.set()
        first = self.until('metin')
        self.assertEqual((first['metin'], first['komut'], first['son']), ('Cuma günü', None, False))
        self.pause()
        last = self.until('metin')
        self.assertEqual((last['metin'], last['komut'], last['son']), ('sunum provası', 'kaydet', True))
        self.assertEqual(self.asked, ['cuma', 'prova'])
        self.assertIsNone(self.recorder.stream, 'saved: the microphone goes')

    def test_commands_changed_in_the_settings_count_from_the_next_sentence(self):
        self.serve()
        state = Path(self.tmp.name) / 'state'
        ses.save_config(state, dict(ses.load_config(state), komutlar=dict(ses.DEFAULTS['komutlar'], kaydet=['yolla'])))
        self.send('ayar')  # the listener saw the settings file change
        self.written.update({'not': 'Market listesi, yolla.'})
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.recorder.speak('not')
        self.pause()
        last = self.until('metin')
        self.assertEqual((last['metin'], last['komut'], last['son']), ('Market listesi', 'kaydet', True))

    def wait_for(self, test, wait=5.0):
        deadline = time.monotonic() + wait
        while not test() and time.monotonic() < deadline:
            time.sleep(0.02)
        return test()

    def test_a_microphone_not_there_yet_at_start_is_tried_again_and_the_wake_phrase_stays_on(self):
        # Seen as "on first start it never works; switching the microphone off and on fixes it":
        # a headset not ready as Windows signs in switched the wake phrase off for good.
        self.wake.fail = 2
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.starts == 1))
        self.assertTrue(self.wait_for(lambda: len(self.refreshed) == 1), 'the device list made anew')
        self.assertIn('mikrofon açılamadı', self.logged[0])
        self.assertFalse(self.wake.running)
        self.pause(5)  # the first wait
        self.assertTrue(self.wait_for(lambda: self.wake.starts == 2))
        time.sleep(0.2)
        self.assertEqual(self.wake.starts, 2, 'then a longer wait')
        self.pause(10)
        self.assertTrue(self.wait_for(lambda: self.wake.running), 'listening again, never switched off')
        self.assertTrue(self.wait_for(lambda: 'mikrofon yeniden açıldı' in self.logged[-1]))
        self.assertEqual([e for e in self.quiet(0.2) if e['olay'] == 'hata'], [], 'nobody is bothered with it')

    def test_a_wake_microphone_gone_quiet_is_opened_again(self):
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        self.wake.stall = True
        self.assertTrue(self.wait_for(lambda: not self.wake.running), 'let go')
        self.assertEqual(len(self.refreshed), 1)
        self.assertIn('mikrofondan ses gelmiyor', self.logged[-1])
        self.wake.stall = False
        self.pause(5)
        self.assertTrue(self.wait_for(lambda: self.wake.running and self.wake.starts == 2), 'and opened again')

    def test_a_microphone_windows_makes_the_default_later_is_listened_to(self):
        # Seen: "Hey Pyn" never heard after the first start until the wake phrase was switched off and
        # on; a wireless headset that became Windows' microphone after the helper opened the old one.
        mics = ['dahili']
        self.helper._inputs_now = lambda: tuple(mics)
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        self.pause(5)
        time.sleep(0.2)
        self.assertEqual((self.wake.starts, self.refreshed), (1, []), 'the same microphone: left as it is')
        mics[:] = ['hyperx']
        self.pause(5)
        self.assertTrue(self.wait_for(lambda: self.wake.starts == 2 and self.wake.running), 'opened again')
        self.assertEqual(len(self.refreshed), 1, 'on the device list made anew')
        self.assertIn('mikrofonu değişti', self.logged[-1])
        self.pause(5)
        time.sleep(0.2)
        self.assertEqual(self.wake.starts, 2)

    def test_a_recording_lists_the_devices_anew_when_the_microphones_changed(self):
        mics = ['dahili']
        self.helper._inputs_now = lambda: tuple(mics)
        self.serve()
        mics[:] = ['hyperx']
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.assertEqual(len(self.refreshed), 1)
        level = self.until('seviye')
        self.assertIn('konusma', level)

    def test_the_level_is_on_a_scale_a_quiet_headset_moves(self):
        self.assertEqual(self.helper.loudness(0.0), 0.0)
        self.assertEqual(self.helper.loudness(1.0), 1.0)
        self.assertGreater(self.helper.loudness(0.01), 0.25, 'speech from a headset with little gain shows')
        self.assertLess(self.helper.loudness(0.0015), 0.05, 'a room\'s faint noise barely does')

    def test_a_recording_whose_microphone_fails_lists_the_devices_anew_and_tries_once_more(self):
        self.serve()
        tries = []
        real = self.recorder.start

        def start(*args, **kwargs):
            tries.append(1)
            if len(tries) == 1:
                raise OSError('Error opening InputStream: Invalid device')
            return real(*args, **kwargs)
        self.recorder.start = start
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.assertEqual((len(tries), len(self.refreshed)), (2, 1))

    def test_a_wake_phrase_changed_in_the_settings_is_listened_for_at_once(self):
        built = []
        self.helper.Wake = lambda _state, config: built.append(config['uyandirma_sozu']) or self.wake
        self.serve(uyandirma=True)
        deadline = time.monotonic() + 5
        while not built and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(built, ['ikisi'], 'both phrases by default')
        state = Path(self.tmp.name) / 'state'
        ses.save_config(state, dict(ses.load_config(state), uyandirma=True, uyandirma_sozu='hey pyn'))
        self.send('uyandirma', acik=True)
        self.send('ayar')  # the listener saw the settings file change
        deadline = time.monotonic() + 5
        while len(built) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(built, ['ikisi', 'hey pyn'], 'the small model listens for the new phrase')

    def test_bitir_writes_the_last_sentence_after_the_ones_before_it(self):
        self.serve()
        self.written.update({'bir': 'Birinci', 'iki': 'ikinci'})
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.hold.clear()
        self.recorder.speak('bir')
        self.pause()
        self.until_asked('bir')
        self.recorder.speak('iki')
        self.send('bitir')  # Enter
        self.until('ceviriyor')
        self.hold.set()
        events = [e for e in self.quiet(1.0) if e['olay'] == 'metin']
        self.assertEqual([(e['metin'], e['son']) for e in events], [('Birinci', False), ('ikinci', True)])

    def test_iptal_gives_the_recording_up_and_nothing_it_still_writes_comes(self):
        # 1 November, Windows: a window closed while a sentence was being written; the next window
        # Ctrl+Alt+C opened got that sentence, written in with its microphone shown off.
        self.serve()
        self.written.update({'bir': 'Birinci', 'iki': 'ikinci'})
        self.send('dinle', surekli=True)
        first = self.until('dinliyor')
        self.hold.clear()  # Whisper still writes the first sentence...
        self.recorder.speak('bir')
        self.pause()
        self.until_asked('bir')
        self.recorder.speak('iki')
        self.send('iptal')  # ...when the window closes
        self.assertTrue(self.wait_for(lambda: self.recorder.stream is None), 'the microphone goes')
        self.hold.set()
        self.assertEqual([e for e in self.quiet(0.6) if e['olay'] in ('metin', 'ceviriyor')], [], 'nothing more of it')
        self.written.update({'uc': 'Üçüncü'})
        self.send('dinle', surekli=True)  # the next window
        second = self.until('dinliyor')
        self.assertEqual((first['tur'], second['tur']), (1, 2), 'each recording named')
        self.recorder.speak('uc')
        self.pause()
        said = self.until('metin')
        self.assertEqual((said['metin'], said['tur']), ('Üçüncü', 2), 'only its own sentences, named by it')

    def test_iptal_after_bitir_drops_what_is_still_being_written(self):
        self.serve()
        self.written.update({'bir': 'Birinci'})
        self.send('dinle')
        self.until('dinliyor')
        self.hold.clear()
        self.recorder.speak('bir')
        self.send('bitir')
        self.assertEqual(self.until('ceviriyor')['tur'], 1)
        self.until_asked('bir')
        self.send('iptal')  # Esc while it writes
        time.sleep(0.2)
        self.hold.set()
        self.assertEqual([e for e in self.quiet(0.6) if e['olay'] == 'metin'], [])

    def test_iptal_for_typing_lets_the_microphone_go_and_the_sentences_said_before_still_come(self):
        self.serve()
        self.written.update({'bir': 'Birinci'})
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.hold.clear()
        self.recorder.speak('bir')
        self.pause()
        self.until_asked('bir')
        self.send('iptal', sakla=True)
        self.assertTrue(self.wait_for(lambda: self.recorder.stream is None))
        self.hold.set()
        events = [e for e in self.quiet(1.0) if e['olay'] == 'metin']
        self.assertEqual([(e['metin'], e['son'], e['tur']) for e in events], [('Birinci', False, 1), ('', True, 1)])

    def test_a_dictation_nobody_speaks_into_ends_by_itself(self):
        self.serve()
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.pause(10)
        self.assertEqual([e for e in self.quiet() if e['olay'] == 'metin'], [], 'ten seconds of quiet is a pause')
        self.pause(15)
        last = self.until('metin')
        self.assertEqual((last['metin'], last['son']), ('', True))
        self.assertIsNone(self.recorder.stream)

    def test_a_heard_not_al_whisper_confirms_opens_listening_and_the_phrase_is_not_written(self):
        self.serve(uyandirma=True)
        self.written.update({'once': 'Payn, not al.', 'once+al': 'Payn, not al.', 'al+yarin': 'Al. Yarın toplantı var.'})
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.recorder.speak('al')  # the end of "al" the recording caught
        nothing = self.quiet()
        self.assertFalse([e for e in nothing if e['olay'] in ('dinliyor', 'uyandi')], 'nobody is told before Whisper says so')
        self.assertEqual(self.recorder.stream, 'open', 'but the recording has begun: no word after the phrase is lost')
        self.pause(ses.WAKE_AFTER_SN)
        self.assertEqual(self.until('uyandi')['mikrofon'], 'Mikrofon', 'the window it opens says which microphone')
        self.assertEqual(self.asked[0], 'once+al', 'Whisper heard the seconds before it and the phrase\'s end')
        self.recorder.speak('yarin')
        self.pause()
        first = self.until('metin')
        self.assertEqual((first['metin'], first['son']), ('Yarın toplantı var.', False))

    def test_a_helper_these_tests_start_times_into_the_tests_file(self):
        # A test that names no file of its own (all of them but one) still never reaches the person's.
        module_file = Path(os.environ[ses.TIMES_ENV])
        before = module_file.read_text(encoding='utf-8') if module_file.is_file() else ''
        self.serve()  # its model loads: `ses_modeli`
        deadline = time.monotonic() + 5
        while (module_file.read_text(encoding='utf-8') if module_file.is_file() else '') == before and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(module_file.parent, Path(_TIMES_DIR.name))
        self.assertIn('"adim": "ses_modeli"', module_file.read_text(encoding='utf-8')[len(before):])

    def test_the_wake_phrase_and_each_sentence_are_timed_never_what_was_said(self):
        # 1 November: on another computer "Hey Pyn" took about a minute to show the window, and nothing said which
        # part was slow. The helper writes how long Whisper's check took and how long each sentence took to come
        # back (ses.TIMES_FILE), and tells the listener when the phrase was heard, for it to time its window.
        times = Path(self.tmp.name) / 'sureler.jsonl'
        environment = mock.patch.dict(os.environ, {ses.TIMES_ENV: str(times)})
        environment.start()
        self.addCleanup(environment.stop)
        self.serve(uyandirma=True)
        self.written.update({'once': 'Payn, not al.', 'once+al': 'Payn, not al.', 'al+yarin': 'Al. Yarın toplantı var.'})
        self.wake.verdicts = ['aday']
        self.until_recording()
        heard = self.clock.t
        self.recorder.speak('al')
        self.quiet()
        self.pause(ses.WAKE_AFTER_SN)
        woke = self.until('uyandi')
        self.assertEqual(woke['duydu_at'], heard, 'the listener is told when the phrase was heard')
        self.hold.clear()  # Whisper takes its time with the sentence
        self.recorder.speak('yarin')
        self.pause()
        given = self.clock.t
        deadline = time.monotonic() + 5
        while len(self.asked) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.clock.t += 2.5
        self.hold.set()
        self.until('metin')
        lines = [json.loads(line) for line in times.read_text(encoding='utf-8').splitlines()]
        steps = {line['adim']: line for line in lines}
        self.assertEqual(steps['uyandirma_dogrulama']['ms'], round(ses.WAKE_AFTER_SN * 1000))
        self.assertEqual(steps['yazi']['ms'], round((self.clock.t - given) * 1000), 'from the sound handed over to the words back')
        self.assertEqual(steps['yazi']['ses_sn'], 1.0)
        self.assertIn('ses_modeli', steps)
        for line in lines:
            self.assertLessEqual(set(line), {'at', 'adim', 'ms', 'ses_sn'}, line)
        text = times.read_text(encoding='utf-8')
        for said in ('Yarın', 'toplantı', 'Payn', 'not al', 'Mikrofon'):
            self.assertNotIn(said, text, 'never what was said, nor the microphone')

    def test_on_the_processor_the_wake_phrase_is_checked_by_a_small_model_of_its_own(self):
        # 21 October: on an Intel laptop's processor the dictation's model took half a minute a
        # check, and "Hey Pyn" opened the window that late. The dictation keeps its own model.
        opened, used = [], []
        self.helper.load_model = lambda _state, _config, _report=None: ('yazi-modeli', 'small (işlemci)')
        self.helper._open = lambda name, device, compute, _report=None: opened.append((name, device, compute)) or 'denetci'
        inner = self.helper.transcribe
        self.helper.transcribe = lambda model, audio, config, lock, **options: used.append(model) or inner(model, audio, config, lock, **options)
        self.serve(uyandirma=True)
        self.until('denetci', hazir=True)  # loaded after the model: dictation does not wait for it
        self.assertEqual(opened, [(ses.CHECK_MODEL, 'cpu', 'int8')])
        self.written.update({'once+al': 'Payn, not al.', 'al+yarin': 'Al. Yarın toplantı var.'})
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.recorder.speak('al')
        self.pause(ses.WAKE_AFTER_SN)
        self.until('uyandi')
        self.recorder.speak('yarin')
        self.pause()
        self.assertEqual(self.until('metin')['metin'], 'Yarın toplantı var.')
        self.assertEqual(used, ['denetci', 'yazi-modeli'], 'the check by the small model, the sentence by the dictation\'s')

    def app(self, connected=False, running=True):
        """The desktop app: running as its own word says, its microphone connected or not yet."""
        feed = types.SimpleNamespace(on=connected, device='', closed=False, close=lambda: None)
        feed.usable = lambda: feed.on
        feed.connected = lambda: feed.on
        feed.again = lambda: setattr(feed, 'asked_again', True)
        self.helper.FEED = self.wake.feed = feed
        path = Path(self.tmp.name) / 'masaustu.json'
        path.write_text(json.dumps({'at': time.time(), 'dinle': True} if running else {'at': 0, 'kapali': True}), encoding='utf-8')
        patcher = mock.patch.object(ses, 'desktop_file', lambda: path)
        patcher.start()
        self.addCleanup(patcher.stop)
        return feed

    def test_the_wake_listener_waits_for_the_app_s_microphone_and_windows_never_says_python(self):
        # The app looks for the helper every few seconds: begun between two looks, the listener opened the
        # microphone itself, Windows said "Python", and it stayed so until listening was switched off and on.
        feed = self.app()
        self.serve(uyandirma=True)
        time.sleep(0.3)
        self.assertEqual(self.wake.starts, 0, 'waited for: the app runs')
        self.pause(2.0)
        feed.on = True
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        self.assertTrue(self.wake.from_app)

    def test_an_app_that_does_not_come_is_not_waited_for_long_and_is_moved_to_when_it_does(self):
        feed = self.app()
        self.serve(uyandirma=True)
        time.sleep(0.2)
        self.pause(self.helper.FEED_WAIT_SN + 0.1)
        self.assertTrue(self.wait_for(lambda: self.wake.running), 'the helper hears by itself meanwhile')
        self.assertFalse(self.wake.from_app)
        feed.on = True
        self.assertTrue(self.wait_for(lambda: self.wake.from_app and self.wake.running), 'moved over, nobody asked')
        self.assertEqual(self.wake.starts, 2)

    def test_an_app_that_can_no_longer_record_is_left_at_once(self):
        feed = self.app(connected=True)
        feed.connected = lambda: True  # connected still, but it said it cannot record
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running and self.wake.from_app))
        feed.on = False
        self.assertTrue(self.wait_for(lambda: self.wake.running and not self.wake.from_app), 'no ten deaf seconds')

    def test_another_microphone_gives_the_app_another_try(self):
        feed, plugged = self.app(connected=True), [('mikrofon', ('mikrofon',))]
        self.helper._inputs_now = lambda: plugged[0]
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        plugged[0] = ('kulaklik', ('kulaklik', 'mikrofon'))
        self.pause(self.helper.INPUTS_EVERY_SN)
        self.assertTrue(self.wait_for(lambda: getattr(feed, 'asked_again', False)))

    def test_without_the_app_the_helper_s_own_microphone_is_not_kept_waiting(self):
        self.app(running=False)
        with mock.patch.object(ses, 'wake_allowed', lambda *_args: True):
            self.serve(uyandirma=True)
            self.assertTrue(self.wait_for(lambda: self.wake.running))

    def test_hey_pyn_is_recognised_by_its_sound_and_what_follows_is_the_note(self):
        # 23 December: Whisper wrote the name wrong for 26 of 60 "Hey Pyn"s, and each took most of a second.
        self.hey, heard = types.SimpleNamespace(score=lambda sound: 0.95 if sound.name == 'hey' else 0.2), []
        self.helper.split_clip = lambda clip, seconds=0: heard.append(round(seconds, 1)) or (clip, Sound('hey-sonu'))
        self.serve(uyandirma=True)
        self.until('denetci', hazir=True)
        self.assertTrue(self.wait_for(lambda: self.wake.looking))
        self.wake.looks = [(Sound('soz'), ses.HEY_START_SURE, 0.3)]
        self.assertEqual([e['olay'] for e in self.quiet() if e['olay'] != 'uyandirma'], [], 'only talk: nothing is shown')
        self.assertEqual((self.wake.running, self.recorder.starts), (True, 0), 'and no other stream is opened')
        self.wake.looks = [(Sound('hey'), ses.HEY_START_SURE, 0.6)]
        self.until('dinliyor')
        self.until('uyandi')
        self.assertEqual((self.asked, heard), ([], [0.6]), 'Whisper is not asked, and all said since goes into the dictation')
        self.written['yarin'] = 'Yarın toplantı var.'
        self.pause(0.6)  # nobody goes on in the same breath: the phrase's own sound is let go
        self.assertTrue(self.wait_for(lambda: self.recorder.said == []))
        self.recorder.speak('yarin')
        self.pause()
        self.assertEqual(self.until('metin')['metin'], 'Yarın toplantı var.')

    def test_hey_pyn_and_the_note_in_one_breath_lose_nothing(self):
        self.hey = types.SimpleNamespace(score=lambda _sound: 0.95)
        self.helper.split_clip = lambda clip, _seconds=0: (clip, Sound('hey'))
        self.written['hey+yarin'] = 'Hey Pyn, yarın toplantı var.'
        self.serve(uyandirma=True)
        self.until('denetci', hazir=True)
        self.wake.looks = [(Sound('hey'), ses.HEY_START_SURE, 0.3)]
        self.until('uyandi')
        self.recorder.speak('yarin')
        self.pause(0.6)
        time.sleep(0.1)
        self.assertEqual(self.recorder.said, ['hey', 'yarin'])
        self.pause()
        self.assertEqual(self.until('metin')['metin'], 'yarın toplantı var.', 'without the phrase')

    def test_a_recogniser_that_fails_leaves_the_phrase_to_whisper(self):
        self.hey = types.SimpleNamespace(score=mock.Mock(side_effect=RuntimeError('bozuk')))
        self.serve(uyandirma=True)
        self.until('denetci', hazir=True)
        self.wake.looks = [(Sound('hey'), ses.HEY_START_SURE, 0.3)]
        self.assertTrue(self.wait_for(lambda: any('yazılışına bakılacak' in line for line in self.logged)))
        self.assertTrue(self.wait_for(lambda: not self.wake.looking), 'the small model\'s candidates go to Whisper again')
        self.written['once+hey'] = 'Hey Pyn.'
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.recorder.speak('hey')
        self.pause(ses.WAKE_AFTER_SN)
        self.until('uyandi')

    def test_hey_pyn_heard_while_the_model_loads_is_judged_by_its_sound_too(self):
        self.hey = types.SimpleNamespace(score=lambda _sound: 0.1)
        gate, load = threading.Event(), self.helper.load_model
        self.helper.load_model = lambda *args: gate.wait(5) and load(*args)
        self.wake.verdicts, heard = ['aday'], self.wake.heard
        self.wake.heard = lambda seen=None: heard(seen) and setattr(self.wake, 'text', 'hey bayan') is None
        self.serve(_until=None, uyandirma=True)
        self.until('duydu', durum='hazirlaniyor')
        self.pause(ses.WAKE_AFTER_SN)
        gate.set()
        self.until('duydu', durum='yok')

    def test_a_first_download_says_how_much_of_the_model_has_come(self):
        # What arrives in Hugging Face's folder is counted every second, against what the Hub says it weighs.
        hub = Path(self.tmp.name) / 'hf'
        blobs = hub / 'hub' / 'models--Systran--faster-whisper-small' / 'blobs'
        reported = []

        def counted(seen, wait=5.0):
            # Waited for, not slept: a slow machine's watcher counts late.
            deadline = time.monotonic() + wait
            while seen not in reported and time.monotonic() < deadline:
                time.sleep(0.01)

        def download_model(name):
            blobs.mkdir(parents=True, exist_ok=True)
            (blobs / 'a.incomplete').write_bytes(b'x' * 300)
            counted((300, 500))
            (blobs / 'a.incomplete').write_bytes(b'x' * 600)
            counted((500, 500))
            return str(hub / 'snapshot')
        utils = types.SimpleNamespace(_MODELS={'small': 'Systran/faster-whisper-small'}, download_model=download_model)
        self.helper._model_size = lambda repo, name: 500
        self.helper.FETCH_EVERY = 0.01
        with mock.patch.dict(sys.modules, {'faster_whisper': types.SimpleNamespace(utils=utils), 'faster_whisper.utils': utils}), \
                mock.patch.dict(os.environ, {'HF_HOME': str(hub)}):
            path = self.helper._fetch('small', lambda done, total: reported.append((done, total)))
        self.assertEqual(path, str(hub / 'snapshot'))
        self.assertIn((300, 500), reported)
        self.assertIn((500, 500), reported, 'never more than all of it')

    def test_the_wake_checker_is_only_for_the_processor_and_not_needed_by_a_quick_model(self):
        helper = self.helper
        helper._open = lambda name, device, compute, _report=None: 'denetci'
        self.assertEqual(helper.checker_for(dict(ses.DEFAULTS), 'small (işlemci)'), 'denetci')
        self.assertEqual(helper.checker_for(dict(ses.DEFAULTS, cpu_model='large-v3-turbo'), 'large-v3-turbo (işlemci)'), 'denetci')
        self.assertIsNone(helper.checker_for(dict(ses.DEFAULTS), 'large-v3-turbo (ekran kartı, CUDA)'), 'a CUDA card is quick enough')
        # A laptop's AMD graphics took as long to check the phrase as to write a sentence (1 November).
        self.assertEqual(helper.checker_for(dict(ses.DEFAULTS), 'ggml-large-v3-turbo-q8_0.bin (ekran kartı, Vulkan)'), 'denetci')
        self.assertEqual(helper.checker_for(dict(ses.DEFAULTS), 'large-v3-turbo (işlemci, whisper.cpp)'), 'denetci',
                         'whisper.cpp writing on the processor is as slow there: checked by the small model where it can be had')
        self.assertIsNone(helper.checker_for(dict(ses.DEFAULTS, cpu_model='base'), 'base (işlemci)'), 'it checks itself')
        self.assertEqual([helper.checker_wanted(w) for w in ('small (işlemci)', 'base (işlemci)', 'large-v3-turbo (ekran kartı, CUDA)')],
                         [True, False, False], '`--indir` says a missing checker only where one is wanted')

        def offline(*_args):
            raise OSError('no network')
        helper._open = offline
        self.assertIsNone(helper.checker_for(dict(ses.DEFAULTS), 'small (işlemci)'), 'not to be had: the dictation\'s model checks')
        self.assertIn('açılamadı', self.logged[-1])

    def test_a_heard_not_al_whisper_does_not_confirm_says_nothing_and_listens_for_the_phrase_again(self):
        self.serve(uyandirma=True)
        self.written.update({'once': 'Bunu not al.'})
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.pause(ses.WAKE_AFTER_SN)
        self.until_asked('once')
        said = self.quiet(0.6)
        self.assertFalse([e for e in said if e['olay'] in ('dinliyor', 'uyandi', 'metin')], said)
        self.assertIsNone(self.recorder.stream, 'the recording let go')
        self.assertTrue(self.wake.running and self.wake.starts >= 2, 'listening for the phrase again')

    def test_the_whole_phrase_the_small_model_heard_is_checked_by_whisper_too(self):
        # Seen during a game: talk the small model took for "pay not al" opened the window over it.
        self.serve(uyandirma=True)
        self.written.update({'once': 'CS, CS. Ne oldu?'})
        self.wake.verdicts = ['soz']
        self.until_recording()
        self.pause(ses.WAKE_AFTER_SN)
        self.until_asked('once')
        said = self.quiet(0.6)
        self.assertFalse([e for e in said if e['olay'] in ('dinliyor', 'uyandi')], 'Whisper did not hear it: no window')
        self.written.update({'once': 'Pyn, not al.'})
        self.wake.verdicts = ['soz']
        self.until_recording()
        self.pause(ses.WAKE_AFTER_SN)
        self.assertEqual(self.until('uyandi')['mikrofon'], 'Mikrofon', 'heard by Whisper: the window opens')

    def test_asked_to_listen_while_a_not_al_is_being_checked_it_listens(self):
        self.serve(uyandirma=True)
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.assertEqual(self.recorder.starts, 1, 'the same recording')
        self.pause(ses.WAKE_AFTER_SN)
        self.assertFalse([e for e in self.quiet() if e['olay'] == 'uyandi'])

    def collect_until(self, kind, wait=5.0, **fields):
        """Every event until one of `kind` (with `fields`), that one too."""
        seen, deadline = [], time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                event = self.events.get(timeout=0.02)
            except queue.Empty:
                continue
            seen.append(event)
            if event.get('olay') == kind and all(event.get(k) == v for k, v in fields.items()):
                return seen
        self.fail('no %s %s; saw %s' % (kind, fields, seen))

    def test_a_wake_model_that_will_not_load_is_said_once_and_not_tried_again_and_again(self):
        # Seen as silence: "Hey Pyn" never worked, the tray said the microphone listened, and
        # isci.log blamed the microphone every minute.
        built = []

        def broken(_state, _config):
            built.append(1)
            raise OSError('Failed to create a model')
        self.helper.Wake = broken
        self.serve(uyandirma=True)
        event = self.until('uyandirma', durum='sorun')
        self.assertEqual(event['neden'], 'model')
        self.assertIn('uyandırma modeli açılamadı', event['mesaj'])
        self.assertIn('model açılamadı', self.logged[-1])
        self.pause(120)
        time.sleep(0.3)
        self.assertEqual(len(built), 1, 'its folder does not mend itself: not tried every minute')
        self.send('uyandirma', acik=False)
        self.until('uyandirma', durum='kapali')
        self.send('uyandirma', acik=True)
        self.assertTrue(self.wait_for(lambda: len(built) == 2), 'switched off and on: tried anew')

    def test_a_microphone_that_will_not_open_is_said_once_and_so_is_its_recovery(self):
        self.wake.fail = 2
        self.serve(uyandirma=True)
        seen = self.collect_until('uyandirma', durum='sorun')
        self.assertEqual((seen[-1]['neden'], 'mikrofon açılamadı' in seen[-1]['mesaj']), ('mikrofon', True))
        self.pause(5)
        self.assertTrue(self.wait_for(lambda: self.wake.starts == 2))
        self.pause(10)
        seen = self.collect_until('uyandirma', durum='dinliyor')
        self.assertEqual([e for e in seen if e['olay'] == 'uyandirma'], [seen[-1]], 'the second failure is not news')
        self.assertEqual([e for e in self.quiet(0.3) if e['olay'] == 'uyandirma'], [], 'each change once')

    def test_a_microphone_windows_gives_only_silence_says_where_to_allow_it(self):
        self.serve(uyandirma=True)
        self.until('uyandirma', durum='dinliyor')
        self.wake.stall = 'sessiz'
        event = self.until('uyandirma', durum='sorun')
        self.assertEqual(event['neden'], 'sessiz')
        self.assertIn('Gizlilik', event['mesaj'])
        self.assertIn('yalnız sessizlik', self.logged[-1])

    def test_a_microphone_that_never_heard_is_not_said_to_listen(self):
        self.wake.silent = True  # exact zeros from the start: Windows keeps desktop apps from the microphone
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        self.assertEqual([e for e in self.quiet(0.4) if e['olay'] == 'uyandirma'], [], 'not "dinliyor" before it hears')

    def test_listening_let_go_is_said(self):
        self.serve(uyandirma=True)
        self.until('uyandirma', durum='dinliyor')
        self.send('uyandirma', acik=False)
        self.until('uyandirma', durum='kapali')
        self.assertTrue(self.wait_for(lambda: not self.wake.running))

    def test_words_said_straight_after_the_phrase_begin_the_dictation(self):
        # "Pyn, not al yarın saat üçte dişçi" in one breath lost "yarın" between the two streams.
        order = []
        start, stop = self.recorder.start, self.wake.stop
        self.recorder.start = lambda *args, **options: (order.append('kayit'), start(*args, **options))[1]
        self.wake.stop = lambda: (order.append('uyandirma bitti'), stop())[1]
        self.helper.split_clip = lambda clip: (Sound('once'), Sound('sonu'))
        self.serve(uyandirma=True)
        self.written.update({'once+sonu+al': 'Pyn, not al, yarın', 'sonu+al+saat': 'Not al, yarın saat üçte dişçi.'})
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.assertEqual(order[-2:], ['kayit', 'uyandirma bitti'], 'the dictation records before the wake listener lets go')
        self.recorder.speak('al')
        self.pause(ses.WAKE_AFTER_SN)
        self.until('uyandi')
        self.assertEqual(self.asked[0], 'once+sonu+al', 'the check hears it all once, in order')
        self.recorder.speak('saat')
        self.pause()
        self.assertEqual(self.until('metin')['metin'], 'yarın saat üçte dişçi.')
        self.assertEqual(self.asked[1], 'sonu+al+saat', 'the wake listener\'s last moment is the dictation\'s start')

    def test_the_phrase_alone_is_not_written_as_a_sentence_while_the_window_is_waited_for(self):
        # "Hey Pyn", then a pause for the window: the phrase's own end was cut at once as a sentence and
        # written ahead of the first one said, a whole pass on a laptop's card, and "Pin." could be the note.
        self.helper.split_clip = lambda clip: (Sound('once'), Sound('pyn'))
        self.serve(uyandirma=True)
        self.written.update({'once+pyn': 'Hey Pyn.', 'not': 'Yarın dişçi.'})
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.pause(ses.WAKE_AFTER_SN)
        self.until('uyandi')
        self.pause()  # longer than a sentence's pause
        self.recorder.speak('not')
        self.pause()
        self.assertEqual(self.until('metin')['metin'], 'Yarın dişçi.')
        self.assertEqual(self.asked, ['once+pyn', 'not'], 'the phrase checked, then only what was said after it written')
        self.assertIn('uyandırma: sözün kendisi yazılmadı, söylenecek olan bekleniyor', self.logged)

    def test_with_the_microphones_changed_the_wake_listener_lets_go_before_the_dictation_opens(self):
        mics, order = ['dahili'], []
        self.helper._inputs_now = lambda: tuple(mics)
        start, stop = self.recorder.start, self.wake.stop
        self.recorder.start = lambda *args, **options: (order.append('kayit'), start(*args, **options))[1]
        self.wake.stop = lambda: (order.append('uyandirma bitti'), stop())[1]
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        mics[:] = ['hyperx']
        self.wake.verdicts = ['aday']
        self.until_recording()
        self.assertEqual(order[-2:], ['uyandirma bitti', 'kayit'], 'no stream may be open while the devices are listed anew')
        self.assertEqual(len(self.refreshed), 1)

    def test_dictation_is_ready_before_the_wake_phrases_checker_is_loaded(self):
        release = threading.Event()
        self.addCleanup(release.set)
        self.helper.load_model = lambda _state, _config, _report=None: ('yazi-modeli', 'small (işlemci)')
        self.helper._open = lambda name, device, compute, _report=None: release.wait(5) and 'denetci'
        self.serve()  # 'hazir' while the checker still loads
        self.assertEqual([e for e in self.quiet(0.2) if e['olay'] == 'denetci'], [])
        release.set()
        self.until('denetci', hazir=True)


    # ---- the review of 1.0.61: a weak laptop's window came a minute after "Hey Pyn" ----

    def test_a_model_on_the_processor_is_warmed_once_and_one_that_will_not_warm_is_still_the_model(self):
        # N1: only a CUDA model was written with once after it loaded. On the processor the first check or
        # sentence read the whole model in and loaded the voice detector: the first "Hey Pyn" paid for it.
        helper = importlib.util.module_from_spec(importlib.util.spec_from_file_location('isci_isitma_testi', self.helper.__file__))
        helper.__spec__.loader.exec_module(helper)
        logged, asked = [], []
        helper.ses, helper.log, helper._silence = ses, logged.append, lambda: 'sessizlik'

        class Model:
            def transcribe(self, audio, **options):
                asked.append((audio, options.get('vad_filter', False), options.get('language')))
                return iter(['parca']), None
        lock = threading.Lock()
        self.assertTrue(helper.warm(Model(), dict(ses.DEFAULTS), 'small (işlemci)', lock))
        self.assertEqual(asked, [('sessizlik', False, 'tr'), ('sessizlik', True, 'tr')],
                         'the whole window once, then once as a sentence is asked for: with the voice detector')
        self.assertFalse(lock.locked())
        self.assertTrue(logged[-1].startswith('süre: small (işlemci) ısıtıldı'))
        asked.clear()
        self.assertFalse(helper.warm(Model(), dict(ses.DEFAULTS), 'large-v3-turbo (ekran kartı, CUDA)', lock), 'warmed where it loads')
        self.assertEqual(asked, [])

        class Broken:
            def transcribe(self, audio, **options):
                raise RuntimeError('onnxruntime: cannot load silero_vad')
        self.assertFalse(helper.warm(Broken(), dict(ses.DEFAULTS), 'small (işlemci)', lock), 'not an error: it is still the model')
        self.assertIn('ısıtma: small (işlemci) ısıtılamadı', logged[-1])
        self.assertFalse(lock.locked())

    def test_the_model_and_the_wake_checker_are_warmed_before_each_is_said_ready(self):
        order = []
        said = self.helper.out
        self.helper.out = lambda **event: (order.append(event['olay']), said(**event))[1]
        self.helper.warm = lambda model, _config, what, _lock: order.append('ısıt:%s:%s' % (model, what)) or True
        self.helper.load_model = lambda _state, _config, _report=None: ('yazi-modeli', 'small (işlemci)')
        self.helper._open = lambda name, device, compute, _report=None: 'denetci'
        self.serve()
        self.until('denetci', hazir=True)
        wanted = ['ısıt:yazi-modeli:small (işlemci)', 'hazir', 'ısıt:denetci:%s (işlemci)' % ses.CHECK_MODEL, 'denetci']
        self.assertEqual([one for one in order if one in wanted], wanted)

    def test_the_wake_phrase_is_listened_for_before_the_dictations_model_is_ready_and_its_check_waits_for_it(self):
        # N2: the wake listener was not begun until the large model had loaded, and a phrase said in that
        # minute was never heard.
        ready = threading.Event()
        self.addCleanup(ready.set)
        self.helper.load_model = lambda _state, _config, _report=None: ready.wait(10) and ('model', 'sahte')
        self.serve(_until='yukleniyor', uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running), 'listening while the model still loads')
        self.until('uyandirma', durum='dinliyor')
        self.written.update({'once': 'Hey Pyn.'})
        self.wake.verdicts = ['aday']
        self.assertEqual(self.until('duydu')['durum'], 'hazirlaniyor', 'heard: said at once, with what it waits for')
        self.until_recording()
        self.pause(ses.WAKE_AFTER_SN)
        self.assertFalse([e for e in self.quiet(0.3) if e['olay'] in ('duydu', 'uyandi', 'dinliyor')], 'waiting, not dropped')
        self.assertEqual((self.asked, self.recorder.stream), ([], 'open'), 'nothing to check it with yet; what is said is kept')
        ready.set()
        self.until('hazir')
        self.assertEqual(self.until('duydu')['durum'], 'bakiyor', 'the model is there: the sign no longer says it is waited for')
        self.assertEqual(self.until('uyandi')['mikrofon'], 'Mikrofon', 'checked as soon as the model is there: the window opens')
        self.assertEqual(self.asked, ['once'])

    def test_a_phrase_heard_long_before_the_model_is_ready_is_let_go_without_a_word(self):
        ready = threading.Event()
        self.addCleanup(ready.set)
        self.helper.load_model = lambda _state, _config, _report=None: ready.wait(10) and ('model', 'sahte')
        self.serve(_until='yukleniyor', uyandirma=True)
        self.assertTrue(self.wait_for(lambda: self.wake.running))
        self.wake.verdicts = ['aday']
        self.assertEqual(self.until('duydu')['durum'], 'hazirlaniyor')
        self.pause(self.helper.WAKE_MODEL_WAIT_SN + 1)  # a first download takes minutes: no window by itself that late
        self.assertEqual(self.until('duydu')['durum'], 'yok')
        self.assertIsNone(self.recorder.stream)
        self.assertTrue(any('hazır olmadı' in line for line in self.logged), self.logged)
        self.assertTrue(self.wait_for(lambda: self.wake.running and self.wake.starts >= 2), 'listening for the phrase again')

    def test_the_wake_listeners_model_loads_without_keeping_commands_waiting(self):
        # N2: its small model was loaded in the loop itself, and nothing was answered until it had.
        gate = threading.Event()
        self.addCleanup(gate.set)
        built = []
        self.helper.Wake = lambda _state, _config: built.append(1) or (gate.wait(10) and self.wake)
        self.serve(uyandirma=True)
        self.assertTrue(self.wait_for(lambda: built == [1]))
        self.send('dinle', surekli=True)
        self.until('dinliyor', wait=2.0)
        self.send('iptal')
        gate.set()
        self.assertTrue(self.wait_for(lambda: self.wake.running), 'loaded meanwhile: listening once the dictation is over')
        self.assertEqual(built, [1], 'loaded once')

    def test_a_heard_phrase_is_said_lightly_at_once_and_taken_back_when_it_was_not_the_phrase(self):
        # N1: until Whisper had confirmed the phrase the person was shown nothing, however long that took.
        self.serve(uyandirma=True)
        self.written.update({'once': 'Bunu not al.'})
        self.hold.clear()  # Whisper is slow
        self.wake.verdicts = ['aday']
        heard = self.until('duydu')
        self.assertEqual((heard['durum'], heard['tur']), ('bakiyor', 1))
        self.pause(ses.WAKE_AFTER_SN)
        self.until_asked('once')
        self.assertFalse([e for e in self.quiet(0.3) if e['olay'] in ('duydu', 'uyandi', 'dinliyor')], 'still being checked')
        self.hold.set()
        self.assertEqual(self.until('duydu')['durum'], 'yok', 'not the phrase: the sign goes, without a word')
        # Confirmed, the window's own events end it: nothing is taken back.
        self.written.update({'once': 'Hey Pyn.'})
        self.wake.verdicts = ['soz']
        self.assertEqual(self.until('duydu')['durum'], 'bakiyor')
        self.pause(ses.WAKE_AFTER_SN)
        self.until('uyandi')
        self.assertFalse([e for e in self.quiet(0.3) if e['olay'] == 'duydu'])
        # A recording given up that was never a candidate takes nothing back either.
        self.send('iptal')
        self.send('dinle', surekli=True)
        self.until('dinliyor')
        self.send('iptal')
        self.assertFalse([e for e in self.quiet(0.3) if e['olay'] == 'duydu'])

    def test_the_listener_carries_a_heard_phrase_until_its_window_or_its_end(self):
        link = yakala.VoiceLink(types.SimpleNamespace(send=lambda *_a, **_k: True), start=lambda: None)
        self.assertTrue(link.heard({'olay': 'uyandirma', 'durum': 'dinliyor'}, 0.0))
        self.assertTrue(link.listens(), 'the microphone is open while the model still loads: said as open')
        self.assertFalse(link.heard({'olay': 'dinliyor', 'tur': 1}, 0.5), 'a recording alone changes nothing it says')
        self.assertTrue(link.heard({'olay': 'duydu', 'durum': 'hazirlaniyor', 'tur': 1}, 1.0))
        self.assertEqual(link.candidate, 'hazirlaniyor')
        self.assertFalse(link.heard({'olay': 'duydu', 'durum': 'hazirlaniyor', 'tur': 1}, 1.5), 'nothing new')
        self.assertTrue(link.heard({'olay': 'uyandi', 'tur': 1}, 2.0))
        self.assertIsNone(link.candidate, 'the window opened')
        link.heard({'olay': 'duydu', 'durum': 'bakiyor', 'tur': 2}, 3.0)
        self.assertTrue(link.heard({'olay': 'duydu', 'durum': 'yok', 'tur': 2}, 4.0))
        self.assertIsNone(link.candidate, 'not the phrase')
        link.heard({'olay': 'duydu', 'durum': 'bakiyor', 'tur': 3}, 5.0)
        link.heard({'olay': 'bitti'}, 6.0)
        self.assertIsNone(link.candidate, 'the helper ended')
        word = Path(self.tmp.name) / 'dinleyici.json'
        ses.say_listener(word, ses='yukleniyor', duydu='hazirlaniyor', hata_turu=None, uyandirma=True)
        self.assertEqual(json.loads(word.read_text(encoding='utf-8'))['duydu'], 'hazirlaniyor')

    def test_a_model_that_would_not_load_is_said_as_a_sentence_and_its_own_words_are_logged(self):
        # N7: `mesaj` was the exception's text, and the tray's notification showed it.
        def broken(_state, _config, _report=None):
            raise RuntimeError("Unable to open file 'model.bin' in model 'C:\\Users\\x\\ses\\hf\\hub'")
        self.helper.load_model = broken
        self.serve(_until=None)
        event = self.until('hata', neden='model')
        self.assertEqual((event['tur'], event['mesaj']), ('bozuk', ses.LOAD_TROUBLE['bozuk']))
        self.assertTrue(any('Unable to open file' in line for line in self.logged), 'the log keeps what the library said')

    def test_the_hub_is_asked_what_a_model_weighs_with_a_limit(self):
        # N4: asked without one, a network that never answers held the download before it began.
        asked = {}

        class Api:
            def model_info(self, repo, **options):
                asked.update(options, repo=repo)
                raise TimeoutError('timed out')
        with mock.patch.dict(sys.modules, {'huggingface_hub': types.SimpleNamespace(HfApi=Api)}):
            size = self.helper._model_size('Systran/faster-whisper-small', 'small')
        self.assertEqual((asked.get('repo'), asked.get('timeout')), ('Systran/faster-whisper-small', self.helper.SIZE_ASK_SN))
        self.assertTrue(0 < self.helper.SIZE_ASK_SN <= 30)
        self.assertEqual(size, int(ses.DOWNLOAD_GB['small'] * 1e9), 'no answer: about what it weighs')

    def test_the_apps_recording_window_is_waited_for_longer_until_its_first_sound(self):
        # N3: the hidden window is made when sound is first asked for; cold, it took longer than five seconds,
        # and "mikrofondan ses gelmiyor" was said over a microphone about to open.
        stall = self.helper.wake_stall
        self.assertIsNone(stall(6.0, 0.0, 0.0, False, True), 'the app\'s stream has not sounded yet: waited for')
        self.assertIsNone(stall(self.helper.WAKE_FIRST_SN, 0.0, 0.0, False, True))
        self.assertEqual(stall(self.helper.WAKE_FIRST_SN + 1, 0.0, 0.0, False, True), 'mikrofon', 'not for ever')
        self.assertEqual(stall(106.0, 100.0, 100.0, True, True), 'mikrofon', 'once it has sounded, five seconds as before')
        self.assertEqual(stall(6.0, 0.0, 0.0, False, False), 'mikrofon', 'the helper\'s own microphone gives sound at once or not at all')
        self.assertIsNone(stall(104.0, 100.0, 100.0, True, True))
        self.assertEqual(stall(131.0, 130.0, 100.0, True, False), 'sessiz')
        self.assertGreater(self.helper.WAKE_FIRST_SN, self.helper.WAKE_STALL_SN)


class SideTest(unittest.TestCase):
    """One side of a meeting cut into pieces of speech, counted in samples (the helper's Side)."""

    def setUp(self):
        self.np = require_numpy(self)
        folder = tempfile.TemporaryDirectory(prefix='v3-ses-toplanti-')
        self.addCleanup(folder.cleanup)
        spec = importlib.util.spec_from_file_location('isci_toplanti_testi', ses.write_worker(Path(folder.name) / 'state'))
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)

    def sound(self, *parts):
        """Speech ('s') and silence ('-') of so many seconds, as one signal; speech is noise at a voice's level,
        in syllables of 240 ms with 60 ms between them: a voice is never one steady sound, and a steady one is the room's."""
        noise, made = self.np.random.default_rng(1), []
        for kind, sn in parts:
            count = int(sn * 16000)
            heard = (self.np.arange(count) % 4800 < 3840) * noise.normal(0, 0.05, count) if kind == 's' else self.np.zeros(count)
            made.append((heard + noise.normal(0, 0.0002, count)).astype('float32'))
        return self.np.concatenate(made)

    def cut(self, signal, start=0.0, block=480, side=None):
        side, pieces = side or self.helper.Side(), []
        for at in range(0, len(signal), block):
            pieces += side.take(signal[at:at + block], start + at / 16000)
        return pieces + side.end()

    def test_each_pause_ends_a_piece_and_says_when_it_was_spoken(self):
        pieces = self.cut(self.sound(('-', 5), ('s', 2), ('-', 1.5), ('s', 3), ('-', 2)))
        self.assertEqual([(round(a, 1), round(b, 1)) for _sound, a, b in pieces], [(5.0, 7.0), (8.5, 11.5)])
        for sound, begins, ends in pieces:
            self.assertAlmostEqual(len(sound) / 16000, ends - begins + 0.7, delta=0.1, msg='a little either side of the speech')

    def test_the_size_of_a_block_and_the_hour_change_nothing(self):
        signal = self.sound(('-', 1), ('s', 2), ('-', 1), ('s', 1))
        whole = self.cut(signal, start=3600.0, block=16000)
        self.assertEqual([(round(a, 1), round(b, 1)) for _s, a, b in whole], [(3601.0, 3603.0), (3604.0, 3605.0)])

    def test_one_who_does_not_pause_is_cut_at_a_quiet_moment_and_nothing_is_lost(self):
        pieces = self.cut(self.sound(('s', 26), ('-', 0.15), ('s', 20)))
        self.assertEqual(len(pieces), 2)
        self.assertAlmostEqual(pieces[0][2], 26.0, delta=0.2, msg='between two words')
        self.assertAlmostEqual(pieces[1][1], 26.15, delta=0.2)
        self.assertTrue(all(len(sound) <= 30 * 16000 for sound, _a, _b in pieces), 'Whisper reads thirty seconds at once')

    def test_silence_a_knock_and_a_pause_of_the_meeting(self):
        self.assertEqual(self.cut(self.sound(('-', 60))), [])
        self.assertEqual(self.cut(self.sound(('-', 2), ('s', 0.05), ('-', 2))), [], 'a knock is not a word')
        side = self.helper.Side()
        self.cut(self.sound(('-', 40)), side=side)
        self.assertLess(side.count, 16000 * 4, 'silence is not kept')
        said = [one for at in (0.0, 300.0) for one in side.take(self.sound(('s', 2)), at)] + side.end()
        self.assertEqual([(round(a, 1), round(b, 1)) for _s, a, b in said], [(0.0, 2.0), (300.0, 302.0)], 'two sounds far apart are not one')


class MeetTest(unittest.TestCase):
    """The desktop app's meeting (`--toplanti`): two sides in, what each said and when out."""

    setUp, sound = SideTest.setUp, SideTest.sound

    def meet(self, *lines, write=None, load=None):
        events = []
        with mock.patch.object(self.helper, 'out', lambda **event: events.append(event)), \
                mock.patch.object(self.helper, 'log', lambda _text: None), \
                mock.patch.object(self.helper, 'ses', ses), \
                mock.patch.object(self.helper, 'load_model', load or (lambda *_a: ('model', 'deneme'))), \
                mock.patch.object(self.helper, 'warm', lambda *_a: None), mock.patch.object(self.helper, 'release', lambda _m: None), \
                mock.patch.object(self.helper, 'transcribe', write or (lambda _m, audio, *_a: '%.1f saniyelik söz' % (len(audio) / 16000))):
            self.assertEqual(self.helper.meet(Path('state'), dict(ses.DEFAULTS), [json.dumps(one) for one in lines]), 0)
        return events

    def said(self, who, at, signal):
        raw = (signal * 32767).astype('int16').tobytes()
        return [{'ses': base64.b64encode(raw[i:i + 9600]).decode(), 'kim': who, 'an': at + i / 32000} for i in range(0, len(raw), 9600)]

    def test_both_sides_are_written_apart_with_their_moments_and_the_end_waits_for_all(self):
        events = self.meet(*self.said('karsi', 1.0, self.sound(('s', 2), ('-', 1))), *self.said('ben', 4.0, self.sound(('s', 1))), {'komut': 'bitir'})
        written = [one for one in events if one['olay'] == 'metin']
        self.assertEqual([(one['no'], one['kim'], one['bas'], one['son']) for one in written], [(1, 'karsi', 1.0, 3.0), (2, 'ben', 4.0, 5.0)])
        self.assertEqual(events[-1], {'olay': 'bitti'})

    def test_a_piece_that_could_not_be_written_is_said_and_the_rest_goes_on(self):
        def write(_m, audio, *_a):
            if len(audio) > 30000:
                raise RuntimeError('bellek yetmedi')
            return 'kısa söz'
        events = self.meet(*self.said('ben', 0.0, self.sound(('s', 3), ('-', 1), ('s', 1))), {'komut': 'bitir'}, write=write)
        self.assertEqual([one['olay'] for one in events if one['olay'] in ('metin', 'atlandi', 'bitti')], ['atlandi', 'metin', 'bitti'])
        self.assertEqual(next(one for one in events if one['olay'] == 'atlandi')['neden'], 'bellek yetmedi')

    def test_what_is_not_a_sound_of_a_side_is_passed_over(self):
        block = self.said('ben', 0.0, self.sound(('s', 1)))[0]
        events = self.meet(dict(block, kim='biri'), dict(block, an='şimdi'), dict(block, ses='%%'), dict(block, an=None), [1], 'x', {'komut': 'bitir'})
        self.assertEqual([one['olay'] for one in events if one['olay'] != 'yukleniyor'], ['hazir', 'bitti'])

    def test_more_waiting_than_is_kept_is_said_once_and_a_model_that_will_not_load_too(self):
        hold = threading.Event()
        self.addCleanup(hold.set)

        def slow(*_a):
            hold.wait(5)
            return 'söz'
        with mock.patch.object(self.helper, 'MEET_WAITING_SN', 4.0):
            threading.Timer(0.5, hold.set).start()
            events = self.meet(*self.said('ben', 0.0, self.sound(*(('s', 2), ('-', 1)) * 5)), {'komut': 'bitir'}, write=slow)
        self.assertEqual([one['olay'] for one in events].count('dolu'), 1)
        self.assertLess(len([one for one in events if one['olay'] == 'metin']), 5)

        def broken(*_a):
            raise RuntimeError('model yok')
        events = self.meet({'komut': 'bitir'}, load=broken)
        self.assertEqual([one['olay'] for one in events], ['yukleniyor', 'hata', 'bitti'])


class RehearseTest(unittest.TestCase):
    """The settings' "Sesi dene" (`--deneme`): the wake phrase tried, a sentence written, and the phrase learnt
    from the person's own voice, with the microphone, the models and the clock stood in for."""

    setUp0 = ServeTest.setUp
    send, until, quiet, pause, until_asked = ServeTest.send, ServeTest.until, ServeTest.quiet, ServeTest.pause, ServeTest.until_asked
    wait_for = ServeTest.wait_for

    def setUp(self):
        self.setUp0()
        test = self

        class Net:
            """Knows a moment by one number; taught, it is as sure of the phrase as `after` says."""
            born, last, taught, after, spoils = 0.0, 0.0, None, 9.0, False

            def inside(self, sound):
                return sound.name

            def weigh(self, inside, last):
                if inside == 'laf':
                    return 9.0 if last and self.spoils else -9.0
                return last if last else {'iyi': 9.0, 'zor': -1.0}[inside]

            def learn(self, phrase, talk):
                test.learnt = (phrase, talk)
                return self.after

            def keep(self, last, **about):
                self.last, self.taught, test.kept = last, 123.0, about

            def forget(self):
                self.last, self.taught = 0.0, None
        self.net, self.kept = Net(), None
        self.hey = types.SimpleNamespace(net=self.net, features=lambda sound: sound)
        self.helper.open_ear = lambda: True
        self.wake.at, self.wake.silent, self.wake.voice, self.wake.voiced = 0, 16000, None, 0
        self.wake.heard = lambda seen=None: None

    def rehearse(self, _until='yazar', **config):
        def lines():
            while True:
                line = self.lines.get()
                if line is None:
                    return
                yield line
        self.thread = threading.Thread(target=self.helper.rehearse, args=(Path(self.tmp.name) / 'state', dict(ses.DEFAULTS, **config), lines()), daemon=True)
        self.thread.start()
        self.addCleanup(lambda: (self.send('kapat'), self.hold.set(), self.thread.join(5)))
        return self.until(_until)

    def say(self, name, seconds=0.8, sure=0.7):
        """Someone says it into the microphone, and pauses."""
        self.wake.looks = [(Sound(name), sure, 0.3)]
        self.assertTrue(self.wait_for(lambda: not self.wake.looks), 'looked at')
        self.wake.voice, self.wake.silent = (0, int(seconds * 16000)), 16000

    def test_the_phrase_is_tried_before_the_writing_model_has_loaded(self):
        gate, load = threading.Event(), self.helper.load_model
        self.helper.load_model = lambda *args: gate.wait(5) and load(*args)
        self.addCleanup(gate.set)
        first = self.rehearse('hazir', mikrofon='Kulaklık')
        self.assertEqual((first['soz'], first['ogretildi']), (True, None))
        self.send('soz')
        self.assertEqual(self.until('dinliyor')['ne'], 'soz')
        self.say('zor', sure=0.7)
        tried = self.until('soz')
        self.assertEqual((tried['puan'], tried['acar']), (0.27, False), 'how surely, and that the window would stay shut')
        self.say('iyi')
        self.assertEqual((self.until('soz')['acar'], self.asked), (True, []), 'Whisper writes nothing for it')
        self.send('yaz')
        self.assertIsNone(self.until('dinliyor')['ne'], 'the writing model is not there yet')
        gate.set()
        self.until('yazar')

    def test_a_sentence_is_written_once_and_the_microphone_let_go(self):
        self.written['cumle'] = 'Yarın toplantı var.'
        self.rehearse()
        self.send('yaz')
        self.assertEqual(self.until('dinliyor')['ne'], 'yaz')
        self.recorder.speak('cumle')
        self.pause()
        self.until('yaziliyor')
        self.assertEqual(self.until('metin')['metin'], 'Yarın toplantı var.')
        self.assertIsNone(self.recorder.stream)
        self.send('yaz')
        self.until('dinliyor')
        self.pause(12.5)
        self.assertEqual(self.until('metin')['neden'], 'sessiz', 'nobody spoke')

    def teach(self):
        self.send('ogren')
        self.assertEqual(self.until('dinliyor')['ne'], 'ogren')
        for number in range(1, ses.HEY_LESSONS + 1):
            self.say('zor')
            sample = self.until('ornek')
            self.assertEqual((sample['no'], sample['gerek']), (number, ses.HEY_LESSONS))
        self.assertTrue(self.wait_for(lambda: not self.wake.running), 'the microphone rests until the person goes on')
        self.send('siradan')
        self.until('dinliyor')
        self.wake.looks = [(Sound('laf'), 0.85, 0.3)]
        self.assertTrue(self.wait_for(lambda: not self.wake.looks))
        self.wake.voiced = 5 * 16000
        self.assertEqual(self.until('siradan')['sn'], 5.0)
        self.wake.voiced = int(13 * 16000)
        return self.until('ogrendi')

    def test_a_persons_own_phrase_is_learnt_from_six_and_their_ordinary_words(self):
        self.rehearse()
        done = self.teach()
        self.assertEqual((done['once'], done['sonra'], done['kac'], done['kaydedildi'], done['ogretildi']), (0, 6, 6, True, 123.0))
        self.assertEqual(self.learnt, (['zor'] * 6, ['laf']))
        self.assertEqual(self.kept, {'once': 0, 'sonra': 6, 'kac': 6}, 'numbers only: no sound is kept')
        self.send('soz')
        self.until('dinliyor')
        self.say('zor')
        self.assertTrue(self.until('soz')['acar'], 'recognised from now on')
        self.send('unut')
        self.until('unutuldu')
        self.assertIsNone(self.net.taught)

    def test_what_would_open_the_window_over_their_ordinary_words_is_not_kept(self):
        self.net.spoils = True
        self.rehearse()
        done = self.teach()
        self.assertEqual((done['kaydedildi'], self.kept, done['ogretildi']), (False, None, None))

    def test_a_sentence_or_a_cough_is_no_lesson(self):
        self.rehearse()
        self.send('ogren')
        self.until('dinliyor')
        self.say('laf', seconds=3.0)
        self.assertEqual(self.until('ornek')['neden'], 'uzun')
        self.say('laf', seconds=0.1)
        self.assertEqual(self.until('ornek')['neden'], 'kisa')
        self.send('siradan')
        self.assertIsNone(self.until('dinliyor')['ne'], 'not before the phrase was said enough')

    def test_where_the_phrase_cannot_be_tried_a_sentence_still_can(self):
        self.hey = None
        self.assertFalse(self.rehearse('hazir')['soz'])
        self.until('yazar')
        self.send('soz')
        self.assertIsNone(self.until('dinliyor')['ne'])
        self.send('yaz')
        self.assertEqual(self.until('dinliyor')['ne'], 'yaz')


class ConverseTest(unittest.TestCase):
    """The desktop app's voice call (`--sohbet`): the app's sound in, what was said out after each pause,
    with the microphone, Whisper and the clock stood in for as ServeTest has them."""

    setUp = ServeTest.setUp
    send, until, quiet, pause, until_asked = ServeTest.send, ServeTest.until, ServeTest.quiet, ServeTest.pause, ServeTest.until_asked

    def converse(self, _until='hazir', talker=None, **config):
        def lines():
            while True:
                line = self.lines.get()
                if line is None:
                    return
                yield line
        settings = dict(ses.DEFAULTS, **config)
        self.thread = threading.Thread(target=self.helper.converse, args=(Path(self.tmp.name) / 'state', settings, lines()),
                                       kwargs={'talker': talker}, daemon=True)
        self.thread.start()
        self.addCleanup(lambda: (self.send('kapat'), self.hold.set(), self.thread.join(5)))
        if _until:
            return self.until(_until)

    def test_what_was_said_comes_back_after_a_pause_and_the_microphone_stays_open(self):
        ready = self.converse(mikrofon='Kulaklık')
        self.assertEqual(ready['mikrofon'], 'Kulaklık', 'the app records from the microphone the voice setting chose')
        self.written['soru'] = 'Yarın hava nasıl olacak?'
        self.send('dinle')
        self.until('dinliyor')
        self.recorder.speak('soru')
        self.pause(0.2)
        level = self.until('seviye', konusma=True)  # the orb moves with it
        self.assertAlmostEqual(level['sustu'], 0.2, delta=0.15, msg='and how long it has been quiet')
        self.pause(0.9)
        self.assertEqual(self.until('duydu')['tur'], 1)
        said = self.until('metin')
        self.assertEqual((said['metin'], said['tur'], said['devam']), ('Yarın hava nasıl olacak?', 1, False))
        self.assertEqual((self.recorder.stream, self.recorder.stops), ('open', 0))

    def test_while_pyn_answers_nothing_is_heard_and_listening_again_starts_afresh(self):
        self.converse()
        self.send('dinle')
        self.until('dinliyor')
        self.recorder.speak('yarim')
        self.send('dur')
        deadline = time.monotonic() + 5
        while self.recorder.stream is not None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIsNone(self.recorder.stream, 'stopped: the app sends no sound and none is listened to')
        self.pause(2)
        self.assertEqual([event for event in self.quiet() if event.get('olay') in ('duydu', 'metin')], [], 'what was cut off is not said')
        self.send('dinle')
        self.until('dinliyor')
        self.assertEqual(self.recorder.starts, 2)
        self.recorder.speak('eski')
        self.send('dinle')  # listening again while it listens: what came before is dropped (Pyn's own voice)
        self.until('dinliyor')
        self.recorder.speak('yeni')
        self.pause(1.1)
        self.until('metin')
        self.assertEqual(self.asked, ['yeni'])

    def test_one_who_speaks_long_without_a_pause_is_written_in_pieces_of_one_message(self):
        self.converse()
        self.written.update({'bir': 'Birinci kısım', 'iki': 'ikinci kısım.'})
        self.send('dinle')
        self.until('dinliyor')
        self.recorder.speak('bir')
        self.recorder.started = self.clock.t - 31
        piece = self.until('metin')
        self.assertEqual((piece['metin'], piece['devam'], piece['tur']), ('Birinci kısım', True, 1))
        self.recorder.speak('iki')
        self.pause(1.1)
        last = self.until('metin')
        self.assertEqual((last['metin'], last['devam'], last['tur']), ('ikinci kısım.', False, 1))

    def test_a_draft_is_written_while_the_pause_goes_on_and_is_the_text_if_nobody_speaks_on(self):
        self.converse()
        self.written['soru'] = 'Yarın hava nasıl olacak?'
        self.lines.put(json.dumps({'komut': 'dinle', 'hizli': True}) + '\n')
        self.until('dinliyor')
        self.recorder.speak('soru')
        self.pause(0.5)
        self.until_asked('soru')
        self.assertEqual([event for event in self.quiet() if event.get('olay') in ('duydu', 'metin')], [], 'the pause is not over')
        self.pause(0.25)  # 0.75 s in all: a whole sentence, in a call that hears on while Pyn answers
        self.until('duydu')
        self.assertEqual(self.until('metin')['metin'], 'Yarın hava nasıl olacak?')
        self.assertEqual(self.asked, ['soru'], 'written once: the draft was the text')

    def test_who_speaks_on_after_the_draft_is_written_whole(self):
        self.converse()
        self.written.update({'yarin': 'Yarın sabah.', 'yarin+dokuzda': 'Yarın sabah dokuzda ara.'})
        self.lines.put(json.dumps({'komut': 'dinle', 'hizli': True}) + '\n')
        self.until('dinliyor')
        self.recorder.speak('yarin')
        self.pause(0.5)
        self.until_asked('yarin')
        self.recorder.speak('dokuzda')
        self.pause(0.8)
        self.assertEqual(self.until('metin')['metin'], 'Yarın sabah dokuzda ara.')

    def test_a_sentence_left_hanging_is_waited_on(self):
        self.converse()
        self.written['yarim'] = 'Yarın sabah toplantı var ve'
        self.lines.put(json.dumps({'komut': 'dinle', 'hizli': True}) + '\n')
        self.until('dinliyor')
        self.recorder.speak('yarim')
        self.pause(0.5)
        self.until_asked('yarim')
        self.pause(0.8)  # 1.3 s: past every pause but this one
        self.assertEqual([event for event in self.quiet() if event.get('olay') == 'duydu'], [])
        self.pause(0.6)
        self.assertEqual(self.until('metin')['metin'], 'Yarın sabah toplantı var ve')

    def test_a_slow_processor_makes_no_drafts(self):
        self.converse()
        write = self.helper.transcribe

        def slow(*args, **options):
            self.clock.t += 3.0
            return write(*args, **options)
        self.helper.transcribe = slow
        self.send('dinle')
        self.until('dinliyor')
        self.recorder.speak('bir')
        self.pause(1.1)
        self.until('metin')
        self.recorder.speak('iki')
        self.pause(0.6)
        self.quiet()
        self.assertEqual(self.asked, ['bir'], 'a draft still being written would hold up the sentence')
        self.pause(0.5)
        self.until('metin')
        self.assertEqual(self.asked, ['bir', 'iki'])

    def test_how_long_a_pause_ends_what_was_said(self):
        for text, quick, expected in (
            ('Yarın hava nasıl?', True, ses.CALL_WHOLE_SN), ('Yarın hava nasıl?', False, ses.CALL_PAUSE_SN),
            ('Takvime bak ve', True, ses.CALL_HANGING_SN), ('Takvime bak ve.', False, ses.CALL_HANGING_SN),
            ('Şey,', True, ses.CALL_HANGING_SN), ('Ne için?', True, ses.CALL_WHOLE_SN), ('Saat on.', True, ses.CALL_WHOLE_SN),
            ('yarına kadar', True, ses.CALL_PAUSE_SN), ('', True, ses.CALL_WHOLE_SN), (None, False, ses.CALL_PAUSE_SN),
            ('Look at my', True, ses.CALL_HANGING_SN),
        ):
            with self.subTest(text=text, quick=quick):
                self.assertEqual(ses.call_pause(text, quick), expected)

    def test_the_room_alone_is_not_kept(self):
        self.converse()
        self.send('dinle')
        self.until('dinliyor')
        self.recorder.started = self.recorder.last_voice = self.clock.t - 11
        deadline = time.monotonic() + 5
        while self.recorder.started != self.clock.t and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.recorder.started, self.clock.t, 'cut: a sentence begun again')
        self.assertEqual(self.asked, [], 'and nothing written')

    def test_the_end_of_stdin_ends_the_call_and_lets_the_microphone_go(self):
        self.converse()
        self.send('dinle')
        self.until('dinliyor')
        self.lines.put(None)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual((self.recorder.stream, self.recorder.stops), (None, 1))
        self.assertIsNone(self.helper.FEED)

    def test_a_model_that_will_not_load_is_said(self):
        def broken(_state, _config, _report=None):
            raise RuntimeError('CUDA failed with error out of memory')
        self.helper.load_model = broken
        trouble = self.converse(_until='hata')
        self.assertEqual(trouble['neden'], 'model')
        self.assertTrue(trouble['mesaj'])

    def test_the_apps_sound_is_16_bit_samples_in_base64(self):
        np = require_numpy(self)
        import base64
        feed, got = self.helper.PushFeed(), []
        feed.add(lambda block, frames, _time, _status: got.append((block, frames)))
        feed.push(base64.b64encode(np.array([0, 16384, -32768], dtype='<i2').tobytes()).decode('ascii'))
        self.assertEqual(len(got), 1)
        block, frames = got[0]
        self.assertEqual((block.shape, frames, block.dtype.name), ((3, 1), 3, 'float32'))
        self.assertEqual(block[:, 0].tolist(), [0.0, 0.5, -1.0])
        for bad in ('bu ses değil!', 12, None, 'AA'[:1]):
            feed.push(bad)
        feed.push(base64.b64encode(b'\x01\x00\x02').decode('ascii'))  # half a sample at the end is dropped
        self.assertEqual([frames for _block, frames in got], [3, 1])
        feed.close()
        feed.push(base64.b64encode(b'\x01\x00').decode('ascii'))
        self.assertEqual(len(got), 2, 'closed: nobody listens')

    def talker(self, languages=('tr', 'en'), broken=False, hold=None):
        """Pyn's voice with the model stood in for: a sentence's sound is its language and its words."""
        self.loaded = 0

        def load(_state):
            if broken:
                raise RuntimeError('onnxruntime: ses açılamadı')
            self.loaded += 1
            return 'ses'

        def speak(voice, text, language):
            if hold is not None:
                hold.wait(5)
            yield 44100, (b'\x01\x00' * 50000 if text == 'uzun' else ('%s-%s:%s' % (voice, language, text)).encode('utf-8').ljust(16, b'.'))
        return self.helper.Talker(Path(self.tmp.name) / 'state', languages, load=load, speak_with=speak)

    def say(self, text, number, language='tr'):
        self.lines.put(json.dumps({'soyle': text, 'no': number, 'dil': language}) + '\n')

    def test_pyn_answers_with_its_own_voice_where_it_is_installed(self):
        import base64
        ready = self.converse(talker=self.talker())
        self.assertEqual(ready['konusur'], ['tr', 'en'], 'the app speaks with these, Windows\' voice with any other')
        self.assertEqual(self.loaded, 1, 'loaded before the first sentence')
        self.say('Merhaba.', 1)
        piece = self.until('ses_parcasi')
        self.assertEqual((piece['no'], piece['hz']), (1, 44100))
        self.assertEqual(base64.b64decode(piece['ses']), b'ses-tr:Merhaba.'.ljust(16, b'.'))
        self.until('soylendi', no=1)
        self.say('uzun', 2, 'en')  # a long sentence leaves in pieces, not one line of a megabyte
        sizes = [len(base64.b64decode(self.until('ses_parcasi', no=2)['ses'])) for _ in range(2)]
        self.assertEqual(sizes, [int(self.helper.PIECE_SN * 44100) * 2, 100000 - int(self.helper.PIECE_SN * 44100) * 2])
        self.until('soylendi', no=2)
        self.say('Hello.', 3, 'en')
        self.assertEqual(base64.b64decode(self.until('ses_parcasi', no=3)['ses']), b'ses-en:Hello.'.ljust(16, b'.'))
        self.assertEqual(self.loaded, 1, 'one voice says both languages')

    def test_hushed_pyn_says_nothing_more_of_what_it_was_given(self):
        hold, hushed = threading.Event(), threading.Event()
        talker = self.talker(hold=hold)
        real_hush = talker.hush
        talker.hush = lambda: (real_hush(), hushed.set())
        self.converse(talker=talker)
        self.say('Birinci cümle.', 1)
        self.say('İkinci cümle.', 2)
        time.sleep(0.1)  # the first is being written
        self.send('sus')
        self.assertTrue(hushed.wait(5), 'sus reached the voice')  # the reading thread's, not the test's, to order
        hold.set()
        said = [event for event in self.quiet() if event.get('olay') in ('ses_parcasi', 'soylendi', 'soylenemedi')]
        self.assertEqual(said, [], 'interrupted: neither the sentence being written nor the next')
        self.say('Sonra.', 3)
        self.until('soylendi', no=3)

    def test_a_voice_that_will_not_load_is_left_to_windows(self):
        ready = self.converse(talker=self.talker(broken=True))
        self.assertEqual(ready['konusur'], [])
        self.say('Merhaba.', 1)
        failed = self.until('soylenemedi')
        self.assertEqual(failed['no'], 1)
        self.assertIn('açılamadı', failed['mesaj'])

    def test_without_pyns_voice_a_sentence_is_answered_not_left_waiting(self):
        ready = self.converse()
        self.assertEqual(ready['konusur'], [], 'not installed: the app speaks with Windows\' voice')
        self.say('Merhaba.', 7)
        self.assertEqual(self.until('soylenemedi')['no'], 7)

    def test_a_sentence_that_is_not_one_is_passed_over(self):
        self.converse(talker=self.talker())
        for line in ({'soyle': 'numarasız'}, {'soyle': 5, 'no': 1}, {'soyle': 'doğru değil', 'no': True}, {'soyle': 'x', 'no': '2'}):
            self.lines.put(json.dumps(line) + '\n')
        self.say('Tamam.', 4, 'de')  # a language it has no voice for is said in Turkish
        self.until('soylendi', no=4)
        self.assertEqual([event for event in self.quiet() if event.get('olay') in ('ses_parcasi', 'soylendi', 'soylenemedi')], [])

    def test_the_voice_is_tried_once_in_each_language_as_it_is_installed(self):
        said, state = [], Path(self.tmp.name) / 'state'
        self.helper.load_voice = lambda _state: 'ses'
        self.helper.speak = lambda voice, text, language: (said.append((language, text)), iter([(44100, b'\x00\x00' * 44100)]))[1]
        out = io.StringIO()
        with mock.patch('sys.stdout', out):
            self.assertEqual(self.helper.try_voices(state), 0)
        self.assertEqual([(json.loads(line)['dil'], json.loads(line)['ses_sn']) for line in out.getvalue().splitlines()], [('tr', 1.0), ('en', 1.0)])
        self.assertEqual([language for language, _text in said], ['tr', 'en'])
        self.helper.speak = lambda voice, text, language: iter([])
        with mock.patch('sys.stdout', io.StringIO()), self.assertRaises(RuntimeError):
            self.helper.try_voices(state)

    def voice(self, sound=None):
        """Pyn's voice over stood-in model parts: what each is given is kept, the sound is `sound`."""
        import numpy as np
        voice, self.given = self.helper.PynVoice.__new__(self.helper.PynVoice), []

        def part(name, answer):
            return types.SimpleNamespace(run=lambda _names, given: (self.given.append((name, given)), [answer(given)])[1])
        voice.duration = part('süre', lambda _given: np.array([2.1], dtype=np.float32))
        voice.text = part('metin', lambda given: np.zeros((1, 256, given['text_ids'].shape[1]), dtype=np.float32))
        voice.step = part('adım', lambda given: given['noisy_latent'])
        voice.sound = part('ses', lambda given: np.zeros((1, given['latent'].shape[2] * self.helper.VOICE_STEP), dtype=np.float32) if sound is None else sound)
        known = {ord(letter): number for number, letter in enumerate("abcçdefgğhıijklmnoöprsştuüvyzABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ .,!?;:'\"-<>/\u0327\u0306\u0308\u0307")}
        voice.letters = [known.get(code, -1) for code in range(0x500)]
        voice.style = voice.pace = np.zeros((1, 1, 1), dtype=np.float32)
        return voice

    def test_a_sentence_is_written_as_the_voice_takes_it(self):
        require_numpy(self)
        voice = self.voice()
        self.assertEqual(voice.written('Merhaba  dünya', 'tr'), '<tr>Merhaba du\u0308nya.</tr>')
        self.assertEqual(voice.written('**Tamam** 😀 “bitti”!', 'tr'), '<tr>Tamam "bitti"!</tr>')
        self.assertEqual(voice.written('<laugh> olur mu?', 'tr'), '<tr>laugh olur mu?</tr>', 'no mark of its own begins in an answer')
        for nothing in ('', ' … ', '😀', '---'):
            self.assertEqual(voice.written(nothing, 'tr'), '', repr(nothing))
        self.assertIsNone(voice.say('😀', 'tr'))
        self.assertEqual(self.given, [], 'nothing to say: the model is not asked')

    def test_a_sentence_is_said_as_long_as_the_voice_means_and_its_silence_is_cut(self):
        np = require_numpy(self)
        helper = self.helper
        rate = helper.VOICE_RATE
        sound = np.zeros((1, 2 * rate + 4000), dtype=np.float32)
        sound[0, rate // 2:rate] = 0.5   # half a second of silence, half of sound, a second of silence
        sound[0, 2 * rate + 100:] = 0.9  # past what the sentence lasts (2.1 / 1.05 = 2 s): not said
        said = self.voice(sound).say('Merhaba.', 'tr')
        self.assertEqual(len(said), rate // 2 + int(helper.KEPT_BEFORE_SN * rate) + int(helper.KEPT_AFTER_SN * rate))
        steps = [given for name, given in self.given if name == 'adım']
        self.assertEqual([float(given['current_step'][0]) for given in steps], [float(step) for step in range(helper.VOICE_STEPS)])
        self.assertEqual(steps[0]['noisy_latent'].shape, (1, helper.VOICE_WIDTH, -(-2 * rate // helper.VOICE_STEP)))

    def test_numbers_are_said_in_words_and_a_long_text_in_parts(self):
        np = require_numpy(self)
        asked = []
        voice = types.SimpleNamespace(say=lambda text, language: asked.append((language, text)) or np.array([0.0, 2.0, -0.25], dtype=np.float32))
        rate, samples = next(iter(self.helper.speak(voice, "Toplantı 14:30'da, 250 TL.", 'tr')))
        self.assertEqual(asked, [('tr', 'Toplantı on dört otuzda, iki yüz elli lira.')])
        self.assertEqual((rate, list(np.frombuffer(samples, dtype='<i2'))), (44100, [0, 32767, int(-0.25 * self.helper.VOICE_GAIN * 32767)]), 'made louder; past the loudest it is held there')
        import beyin_v3_okunus
        with mock.patch.object(beyin_v3_okunus, 'spoken', side_effect=ValueError('olmadı')), mock.patch.object(self.helper, 'log'):
            list(self.helper.speak(voice, '250 TL.', 'tr'))
        self.assertEqual(asked[-1], ('tr', '250 TL.'), 'one that cannot be put in words is said as it is written')
        parts = list(self.helper.parts('Birinci cümle bu. ' * 40))
        self.assertTrue(all(len(one) <= 300 and one.endswith('bu.') for one in parts), parts)
        self.assertEqual(' '.join(parts), ('Birinci cümle bu. ' * 40).strip())
        self.assertEqual([len(one) for one in self.helper.parts('a' * 700)], [300, 300, 100], 'no place to breathe: cut all the same')

    def test_the_engine_starts_the_helper_on_its_own_stdin_and_stdout(self):
        state = Path(self.tmp.name) / 'state'
        seen = {}

        def run(command, **options):
            seen.update(command=command, **options)
            return types.SimpleNamespace(returncode=3)
        self.assertEqual(ses.start_call(state, run=run), 3)
        self.assertEqual(seen['command'][-1], '--sohbet')
        self.assertIs(seen['stdin'], sys.stdin)
        self.assertIs(seen['stdout'], sys.stdout)
        self.assertIn(ses.SES_ENV, seen['env'])
        with self.assertRaises(SystemExit) as raised:
            ses.main(['sohbet'], state=state)
        self.assertIn('ses kur', str(raised.exception))


class RecorderTest(unittest.TestCase):
    """The helper's microphone on real sample arrays (numpy, which the engine's own Python may lack)."""

    def setUp(self):
        self.np = require_numpy(self)
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-kayit-')
        self.addCleanup(self.tmp.cleanup)
        spec = importlib.util.spec_from_file_location('isci_kayit_testi', ses.write_worker(Path(self.tmp.name) / 'state'))
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)
        self.helper.ses = ses
        self.clock = types.SimpleNamespace(t=0.0)
        self.helper.now = lambda: self.clock.t
        self.streams = []
        test = self

        class Stream:
            def __init__(self, callback=None, **_settings):
                self.callback, self.open = callback, False
                test.streams.append(self)

            def start(self):
                self.open = True

            def stop(self):
                self.open = False

            def close(self):
                pass

        fake = types.SimpleNamespace(InputStream=Stream, query_devices=lambda *_a: [], default=types.SimpleNamespace(device=[0]))
        patcher = mock.patch.dict(sys.modules, {'sounddevice': fake})
        patcher.start()
        self.addCleanup(patcher.stop)

    def feed(self, seconds, loud):
        """Ten-millisecond blocks into the stream, as the sound card gives them."""
        stream = self.streams[-1]
        for _ in range(int(round(seconds * 100))):
            block = self.np.full((160, 1), 0.1 if loud else 0.0005, dtype='float32')
            if loud:
                block[::2] *= -1
            stream.callback(block, 160, None, None)
            self.clock.t += 0.01

    def test_a_cut_takes_the_sentence_trimmed_to_its_speech_and_the_stream_goes_on(self):
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.feed(1.0, False)
        self.feed(1.0, True)
        self.feed(1.5, False)
        self.assertTrue(recorder.spoke)
        self.assertAlmostEqual(self.clock.t - recorder.last_voice, 1.5, places=1)
        sentence = recorder.cut()
        self.assertAlmostEqual(len(sentence) / 16000, 0.3 + 1.0 + 0.4, places=1, msg='the speech, a little either side')
        self.assertTrue(self.streams[-1].open, 'the microphone stays open')
        self.assertFalse(recorder.spoke, 'the next sentence begins unsaid')
        self.feed(0.5, True)
        self.feed(0.2, False)
        last = recorder.stop()
        self.assertTrue(recorder.spoke)
        self.assertFalse(self.streams[-1].open)
        self.assertAlmostEqual(len(last) / 16000, 0.5 + 0.2, places=1, msg='what was said since the cut, no sound lost between')

    def test_the_wake_listener_keeps_the_last_seconds_and_says_a_candidate_with_what_it_heard(self):
        heard = {'partial': '[unk]'}

        class Recognizer:
            def __init__(self, _model, _rate, grammar):
                self.grammar = json.loads(grammar)

            def Reset(self):
                pass

            def AcceptWaveform(self, _pcm):
                return False

            def PartialResult(self):
                return json.dumps(heard)

        vosk = types.SimpleNamespace(KaldiRecognizer=Recognizer, Model=lambda _path: None, SetLogLevel=lambda _level: None)
        with mock.patch.dict(sys.modules, {'vosk': vosk}):
            wake = self.helper.Wake(Path(self.tmp.name) / 'state', dict(ses.DEFAULTS))
        self.assertIn('not al', wake.recognizer.grammar)
        wake.start()
        self.feed(6.0, False)  # six seconds of the room
        seen = []
        self.assertIsNone(wake.heard(seen.append))
        self.assertEqual(seen, ['[unk]'], 'what it heard, each new thing once')
        heard['partial'] = '[unk] not al'
        self.feed(0.02, True)
        self.assertEqual(wake.heard(seen.append), 'aday')
        self.assertEqual(wake.text, '[unk] not al')
        self.feed(0.5, True)  # the rest of the phrase, waiting in the queue
        clip = wake.clip()
        self.assertLessEqual(len(clip) / 16000, ses.WAKE_CLIP_SN + 0.02, 'only the last few seconds')
        self.assertGreater(float(abs(clip[-800:]).max()), 0.05, 'what still waited is its end')
        wake.stop()
        self.assertFalse(wake.running)

    def detector(self, speaks):
        """Silero's stand-in: `speaks` says how sure it is of a block of 512 samples, given it."""
        asked = []

        def run(_names, given):
            asked.append(given['input'].shape)
            return [self.np.array([[speaks(given['input'][0, 64:])]], dtype='float32'), given['h'], given['c']]
        self.helper.SPEECH_NET = types.SimpleNamespace(run=run)
        return asked

    def level(self, seconds, level):
        for _ in range(int(round(seconds * 100))):
            block = self.np.full((160, 1), level, dtype='float32')
            block[::2] *= -1
            self.streams[-1].callback(block, 160, None, None)
            self.clock.t += 0.01

    def test_the_quiet_end_of_a_sentence_is_kept_with_a_fan_on(self):
        # 23 December: by loudness alone, 33 of 60 recorded people lost the end of theirs beside a fan.
        def said(sure):
            recorder = self.helper.Recorder(dict(ses.DEFAULTS))
            recorder.start()
            for seconds, level in ((1.0, 0.005), (1.0, 0.1), (0.9, 0.02), (1.5, 0.005)):
                self.level(seconds, level)
            self.assertEqual(recorder.ear is not None, sure)
            return len(recorder.cut()) / 16000
        self.assertLess(said(False), 0.3 + 1.0 + 0.4 + 0.1, 'loudness: the quiet end is cut off')
        asked = self.detector(lambda block: 0.9 if abs(block).max() > 0.01 else 0.05)
        self.assertAlmostEqual(said(True), 0.3 + 1.0 + 0.9 + 0.4, delta=0.08)
        self.assertEqual(set(asked), {(1, 576)}, 'its own block size, the 64 samples before it with it')

    def test_a_television_behind_the_one_dictating_does_not_keep_the_sentence_open(self):
        self.detector(lambda block: 0.9 if abs(block).max() > 0.001 else 0.05)
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.level(1.0, 0.1)
        self.level(3.0, 0.004)  # speech too, but far below the voice of the one dictating
        self.assertGreater(self.clock.t - recorder.last_voice, 2.0)
        self.assertLess(len(recorder.cut()) / 16000, 1.0 + 0.4 + 0.7)

    def test_a_detector_opened_late_is_used_from_the_next_sentence_on(self):
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.level(0.5, 0.1)
        self.detector(lambda _block: 0.9)
        self.assertIsNone(recorder.ear)
        recorder.cut()
        self.assertIsNotNone(recorder.ear)

    def test_without_the_detector_the_helper_says_so_and_goes_by_loudness(self):
        logged = []
        self.helper.log = logged.append
        with mock.patch.dict(sys.modules, {'onnxruntime': None}):
            self.assertFalse(self.helper.open_ear())
        self.assertIsNone(self.helper.SPEECH_NET)
        self.assertIn('ses yüksekliğine bakılıyor', logged[0])

    def test_hey_pyn_is_looked_for_where_speech_begins_and_where_hey_is_heard(self):
        heard = {'partial': ''}
        recognizer = types.SimpleNamespace(Reset=lambda: heard.update(partial=''), AcceptWaveform=lambda _pcm: False,
                                           PartialResult=lambda: json.dumps(heard))
        vosk = types.SimpleNamespace(KaldiRecognizer=lambda *_a: recognizer, Model=lambda _path: None, SetLogLevel=lambda _level: None)
        self.detector(lambda block: 0.9 if abs(block).max() > 0.01 else 0.05)
        with mock.patch.dict(sys.modules, {'vosk': vosk}):
            wake = self.helper.Wake(Path(self.tmp.name) / 'state', dict(ses.DEFAULTS))

        def looks(seconds, level):
            found = []
            for _ in range(int(round(seconds * 100))):
                self.level(0.01, level)
                self.assertIsNone(wake.heard(), '"hey" is no candidate of its own')
                look = wake.look()
                if look:
                    found.append((round(self.clock.t - began[0], 1), look[1], len(look[0])))
            return found
        wake.looking, began = True, [0.0]
        wake.start()
        self.assertEqual(looks(1.0, 0.0005), [], 'a quiet room')
        began[0] = self.clock.t
        self.assertEqual([look[:2] for look in looks(2.5, 0.1)], [(at, ses.HEY_START_SURE) for at in ses.HEY_START_SN],
                         'once where speech began, not all the while it goes on')
        heard['partial'], began[0] = 'hey', self.clock.t
        self.assertEqual([look[:2] for look in looks(1.0, 0.1)], [(at, ses.HEY_SURE) for at in ses.HEY_AFTER_SN])
        heard['partial'] = '[unk] not al'
        self.level(0.02, 0.1)
        self.assertEqual(wake.heard(), 'aday', '"Pyn, not al" is Whisper\'s to check, as before')

    def test_the_networks_own_numbers_open_and_hear_nothing_in_nothing(self):
        net = self.helper.HeyNet()
        self.assertLess(net.score(self.np.zeros((net.frames, net.size), dtype='float32')), 0.5)
        self.assertLess(net.score(self.np.tile(net.mean, (net.frames, 1))), 0.5)
        self.assertEqual((len(net.nets), net.mean.shape, float(net.spread.min()) > 0), (3, (512,), True))

    def test_a_voice_is_learnt_kept_read_again_and_forgotten(self):
        np, own = self.np, Path(self.tmp.name) / 'state' / 'ses' / ses.HEY_OWN
        logged, rng = [], np.random.default_rng(4)
        self.helper.log = logged.append
        net, other = self.helper.HeyNet(own), self.helper.HeyNet(own)
        voice = net.mean + net.spread * rng.normal(0, 1, (net.frames, net.size))
        phrase = [voice + net.spread * rng.normal(0, 0.2, voice.shape) for _ in range(6)]
        talk = [net.mean + net.spread * rng.normal(0, 1, voice.shape) for _ in range(8)]
        before = [net.score(one) for one in phrase]
        self.assertLess(max(before), 0.7, 'not recognised as it came')
        last = net.learn([net.inside(one) for one in phrase], [net.inside(one) for one in talk])
        self.assertEqual([net.score(one) for one in phrase], before, 'learning alone changes nothing')
        net.keep(last, once=0, sonra=6, kac=6)
        self.assertGreater(min(net.score(one) for one in phrase), 0.7)
        self.assertLess(max(net.score(one) for one in talk), 0.7)
        self.assertGreater(other.score(phrase[0]), 0.7, 'the listener, running all the while, takes it up by itself')
        self.assertEqual(set(json.loads(own.read_text(encoding='utf-8'))), {'surum', 'ag', 'at', 'sayilar', 'once', 'sonra', 'kac'})
        self.assertIsNotNone(net.taught)
        net.forget()
        self.assertEqual((own.exists(), net.score(phrase[0]), other.score(phrase[0]), other.taught), (False, before[0], before[0], None))
        net.keep(last)
        said = json.loads(own.read_text(encoding='utf-8'))
        own.write_text(json.dumps(dict(said, ag='baska-ag')), encoding='utf-8')
        self.assertEqual(self.helper.HeyNet(own).score(phrase[0]), before[0], 'taught to other networks: not used')
        own.write_text('{bozuk', encoding='utf-8')
        self.assertEqual(self.helper.HeyNet(own).score(phrase[0]), before[0])
        self.assertTrue(any('öğretilmemiş gibi' in line for line in logged))

    def test_teaching_brings_other_peoples_talk_no_nearer_than_is_allowed(self):
        # 26 December: a voice taught in full opened the window over real conversations every five or ten minutes.
        import beyin_v3_uyandirma as numbers
        np, net, count = self.np, self.helper.HeyNet(), numbers.HIDDEN * numbers.WIDE
        raw, others = numbers.ordinary(), []
        for one in range(numbers.NETS):
            part = raw[one * (4 + numbers.ORDINARY * count):][:4 + numbers.ORDINARY * count]
            cells = np.frombuffer(part, 'u1', offset=4).reshape(-1, count) * np.frombuffer(part, '<f4', 1)[0]
            others.append(np.concatenate([cells, np.ones((len(cells), 1))], axis=1).astype('float32'))
        nearest = lambda last: float((sum(cells @ weights for cells, weights in zip(others, last)) / numbers.NETS).max())
        # A voice as unlucky as can be: its "Hey Pyn" is, to the networks, the talk they must stay shut for.
        phrase = [np.stack([np.repeat(cells[[at]], net.frames, 0) for cells in others]) for at in range(6)]
        most = max(self.helper.LEARN_ROOM, nearest(net.born))
        self.assertLessEqual(nearest(net.learn(phrase, [])), most + 1e-3)
        self.helper.LEARN_SHARES = (1.0,)
        self.helper.LEARN_ROOM = 99.0
        self.assertGreater(nearest(net.learn(phrase, [])), most, 'without the bound it would come nearer')

    def test_a_click_is_not_speech_and_nothing_said_is_kept_whole(self):
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.feed(0.5, False)
        self.feed(0.02, True)  # two loud blocks: a click
        self.feed(0.5, False)
        self.assertFalse(recorder.spoke)
        self.assertAlmostEqual(len(recorder.stop()) / 16000, 1.02, places=1)

    def test_a_short_knock_is_not_speech_a_syllable_is(self):
        # 1 November: three loud blocks (30 ms) were speech, and the near-silence around a knock or
        # a breath went to Whisper, which wrote words nobody said.
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.feed(0.5, False)
        self.feed(0.06, True)
        self.feed(0.5, False)
        self.assertFalse(recorder.spoke, 'shorter than MIN_VOICE_SN: not speech')
        self.feed(0.15, True)
        self.assertTrue(recorder.spoke, 'a syllable is')
        recorder.stop()

    def test_pieces_whisper_doubts_anyone_said_are_not_written(self):
        piece = lambda text, no_speech, logprob: types.SimpleNamespace(text=text, no_speech_prob=no_speech, avg_logprob=logprob)
        pieces = [piece(' Yarın toplantı var.', 0.05, -0.3), piece(' Altyazı M.K.', 0.95, -0.2), piece(' ve', 0.7, -1.1)]
        model = types.SimpleNamespace(transcribe=lambda _audio, **_options: (iter(pieces), None))
        config = dict(ses.DEFAULTS)
        self.assertEqual(self.helper.transcribe(model, self.np.zeros(16000, dtype='float32'), config, threading.Lock()),
                         'Yarın toplantı var.')
        self.assertEqual(self.helper.transcribe(model, self.np.zeros(16000, dtype='float32'), config, threading.Lock(), sure=False),
                         'Yarın toplantı var. Altyazı M.K. ve', 'the wake phrase\'s check takes every piece')

    def test_a_held_stream_records_from_the_sound_before_it_in_order(self):
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start(held=True)
        self.feed(0.5, True)  # said while the wake listener still had the microphone too
        self.assertEqual(len(recorder.peek()), 0, 'held until the sound before it is given')
        before = self.np.full(int(0.8 * 16000), 0.0005, dtype='float32')
        before[int(0.4 * 16000)::2], before[int(0.4 * 16000) + 1::2] = 0.1, -0.1
        recorder.go_on(before)
        audio = recorder.peek()
        self.assertEqual(len(audio), len(before) + 50 * 160)
        self.assertTrue(self.np.array_equal(audio[:len(before)], before), 'the sound before it first')
        self.assertTrue(recorder.spoke, 'speech in it counts as speech')
        self.feed(0.2, True)
        self.assertEqual(len(recorder.peek()), len(before) + 70 * 160, 'then it records as it comes')
        sentence = recorder.cut()
        self.assertGreater(len(sentence), 0.9 * 16000, 'its speech kept from where it began, before the stream opened')
        head, tail = self.helper.split_clip(self.np.zeros(4 * 16000, dtype='float32'))
        self.assertEqual((len(head), len(tail)), (int(3.2 * 16000), int(0.8 * 16000)))

    def test_the_wake_phrase_alone_is_told_from_a_note_begun_after_it(self):
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start(held=True)
        self.feed(0.3, False)  # quiet while the wake listener still had the microphone too
        before = self.np.full(int(0.8 * 16000), 0.0005, dtype='float32')
        before[int(0.4 * 16000)::2], before[int(0.4 * 16000) + 1::2] = 0.1, -0.1  # the phrase's last word
        recorder.go_on(before)
        self.assertTrue(recorder.spoke, 'the phrase\'s end is speech')
        self.assertTrue(recorder.phrase_only(), 'and all of it so far')
        self.feed(1.0, False)  # the window waited for
        self.assertTrue(recorder.phrase_only())
        self.feed(0.3, True)  # the note begins
        self.assertFalse(recorder.phrase_only())
        recorder.cut()
        self.assertFalse(recorder.phrase_only(), 'the sentences after it have no phrase in them')
        plain = self.helper.Recorder(dict(ses.DEFAULTS))
        plain.start()
        self.feed(0.3, True)
        self.assertFalse(plain.phrase_only(), 'a recording not begun by the phrase')
        head, tail = self.helper.split_clip(self.np.zeros(100, dtype='float32'))
        self.assertEqual((len(head), len(tail)), (0, 100))

    def test_the_wake_listener_says_how_its_microphone_went_quiet(self):
        vosk = types.SimpleNamespace(KaldiRecognizer=lambda *_a: types.SimpleNamespace(Reset=lambda: None), Model=lambda _path: None,
                                     SetLogLevel=lambda _level: None)
        with mock.patch.dict(sys.modules, {'vosk': vosk}):
            wake = self.helper.Wake(Path(self.tmp.name) / 'state', dict(ses.DEFAULTS))
        wake.start()
        self.feed(10.0, False)
        self.assertEqual((wake.stalled(self.clock.t), wake.sounded), (None, True), 'a room is never exact zeros')
        stream = self.streams[-1]
        for _ in range(3100):  # 31 seconds of exact zeros: Windows' privacy setting gives desktop apps nothing else
            stream.callback(self.np.zeros((160, 1), dtype='float32'), 160, None, None)
            self.clock.t += 0.01
        self.assertEqual(wake.stalled(self.clock.t), 'sessiz')
        self.clock.t += 6  # and nothing at all: the device went away
        self.assertEqual(wake.stalled(self.clock.t), 'mikrofon')
        wake.stop()

    def test_the_wake_listener_waits_for_the_apps_first_sound_longer_than_for_a_stream_that_stopped(self):
        # N3: with the desktop app recording, the first sound comes once its hidden window is made.
        vosk = types.SimpleNamespace(KaldiRecognizer=lambda *_a: types.SimpleNamespace(Reset=lambda: None), Model=lambda _path: None,
                                     SetLogLevel=lambda _level: None)
        taken, can_record = [], [True]
        self.helper.FEED = types.SimpleNamespace(
            usable=lambda: can_record[0], device='',
            stream=lambda callback, microphone=None: types.SimpleNamespace(start=lambda: taken.append(callback), stop=lambda: None,
                                                                            close=lambda: None))
        with mock.patch.dict(sys.modules, {'vosk': vosk}):
            wake = self.helper.Wake(Path(self.tmp.name) / 'state', dict(ses.DEFAULTS))
        wake.start()
        self.assertEqual((len(taken), self.streams), (1, []), 'the app records: no microphone of the helper\'s own')
        self.clock.t += 8
        self.assertIsNone(wake.stalled(self.clock.t), 'the window is still being made')
        can_record[0] = False  # the app said it cannot record, or went away: not waited for any longer
        self.assertEqual(wake.stalled(self.clock.t), 'mikrofon')
        can_record[0] = True
        taken[0](self.np.full((160, 1), 0.01, dtype='float32'), 160, None, None)
        self.clock.t += 4
        self.assertIsNone(wake.stalled(self.clock.t))
        self.clock.t += 2
        self.assertEqual(wake.stalled(self.clock.t), 'mikrofon', 'six seconds after its last sound: gone, as before')
        wake.stop()
        wake.start()
        self.clock.t += self.helper.WAKE_FIRST_SN + 1
        self.assertEqual(wake.stalled(self.clock.t), 'mikrofon', 'a window that never sends anything is not waited for for ever')
        wake.stop()

    def test_a_dictation_opened_on_the_phrase_has_each_moment_once(self):
        # Both streams hear the moments between the dictation's opening and the wake listener's
        # letting go: taken from both, a syllable was said twice.
        vosk = types.SimpleNamespace(KaldiRecognizer=lambda *_a: types.SimpleNamespace(Reset=lambda: None), Model=lambda _path: None,
                                     SetLogLevel=lambda _level: None)
        with mock.patch.dict(sys.modules, {'vosk': vosk}):
            wake = self.helper.Wake(Path(self.tmp.name) / 'state', dict(ses.DEFAULTS))
        wake.start()
        listening, numbers = self.streams[-1], iter(range(1, 10 ** 6))

        def moment(*streams):  # ten milliseconds, numbered, into each stream open then
            block = self.np.full((160, 1), next(numbers) * 1e-4, dtype='float32')
            for stream in streams:
                stream.callback(block, 160, None, None)
            self.clock.t += 0.01
        for _ in range(100):
            moment(listening)
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start(held=True)
        for _ in range(20):
            moment(listening, self.streams[-1])
        wake.stop()
        for _ in range(10):
            moment(self.streams[-1])
        head, before = self.helper.split_clip(wake.clip(until=recorder.held_since))
        recorder.go_on(before)
        heard = self.np.concatenate([head, recorder.peek()])[::160]
        self.assertEqual([int(round(value * 1e4)) for value in heard], list(range(1, 131)), 'each moment once, in order')


class AppFeedTest(unittest.TestCase):
    """The desktop app's microphone (Windows names Cortex, not Python): its sound over 127.0.0.1, only with the key,
    and the helper's own microphone again whenever the app cannot record."""

    def setUp(self):
        self.np = require_numpy(self)
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-ses-akis-')
        self.addCleanup(self.tmp.cleanup)
        spec = importlib.util.spec_from_file_location('isci_akis_testi', ses.write_worker(Path(self.tmp.name) / 'state'))
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)
        self.helper.ses = ses
        self.clock = types.SimpleNamespace(t=1000.0)
        self.helper.now = lambda: self.clock.t
        self.helper.log = lambda _text: None
        self.streams = []
        test = self

        class Stream:
            def __init__(self, callback=None, **_settings):
                self.callback, self.open = callback, False
                test.streams.append(self)

            def start(self):
                self.open = True

            def stop(self):
                self.open = False

            def close(self):
                pass

        fake = types.SimpleNamespace(InputStream=Stream, query_devices=lambda *_a: [], default=types.SimpleNamespace(device=[0]))
        patcher = mock.patch.dict(sys.modules, {'sounddevice': fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.feed = self.helper.AppFeed(key='dogru-anahtar')
        self.addCleanup(self.feed.close)
        self.helper.FEED = self.feed

    def wait_for(self, condition, what):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(0.01)
        self.fail('never: ' + what)

    def connect(self, key='dogru-anahtar', hz=16000):
        import socket
        app = socket.create_connection(('127.0.0.1', self.feed.port), timeout=5)
        self.addCleanup(app.close)
        app.sendall((json.dumps({'anahtar': key, 'hz': hz}) + '\n').encode('utf-8'))
        reader = app.makefile('rb')
        self.addCleanup(reader.close)
        return app, reader

    @staticmethod
    def said(reader):
        return json.loads(reader.readline().decode('utf-8'))

    def send(self, app, kind, body):
        import struct
        app.sendall(kind + struct.pack('<I', len(body)) + body)

    def sound(self, app, seconds, loud):
        for _ in range(int(round(seconds * 100))):
            block = self.np.full(160, 0.1 if loud else 0.0005, dtype='<f4')
            if loud:
                block[::2] *= -1
            self.send(app, b'a', block.tobytes())

    def test_without_the_key_nothing_connects_and_the_helper_records_itself(self):
        for key, hz in (('yanlis', 16000), ('dogru-anahtar', 48000)):
            app, reader = self.connect(key, hz)
            self.assertEqual(reader.readline(), b'', 'the connection is closed at its first line')
        self.assertFalse(self.feed.usable())
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.assertEqual(len(self.streams), 1, 'sounddevice opened, as before')

    def test_a_recording_takes_the_apps_sound_and_asks_for_it_only_while_it_records(self):
        app, reader = self.connect()
        self.assertEqual(self.said(reader), {'tamam': True})
        self.wait_for(self.feed.usable, 'the app connected')
        self.send(app, b'j', json.dumps({'aygit': 'Mikrofon (USB Kulaklık)'}).encode('utf-8'))
        self.wait_for(lambda: self.feed.device, 'the device said')
        config = dict(ses.DEFAULTS, mikrofon='USB')
        recorder = self.helper.Recorder(config)
        recorder.start()
        self.assertEqual(self.streams, [], 'sounddevice not opened: Windows names Cortex on the microphone')
        self.assertEqual(self.said(reader), {'ac': True, 'mikrofon': 'USB'})
        self.sound(app, 0.5, False)
        self.sound(app, 1.0, True)
        self.wait_for(lambda: recorder.spoke and recorder.count >= 1.5 * 16000, 'the sound recorded')
        self.assertIn('USB', self.helper._device_name(config))
        recorder.stop()
        self.assertEqual(self.said(reader), {'ac': False})
        self.assertTrue(self.feed.usable(), 'sound came: the app stays the microphone')

    def test_two_streams_at_once_hear_the_same_sound_and_the_microphone_closes_after_the_last(self):
        app, reader = self.connect()
        self.said(reader)
        self.wait_for(self.feed.usable, 'the app connected')
        wake, dictation = self.helper.Recorder(dict(ses.DEFAULTS)), self.helper.Recorder(dict(ses.DEFAULTS))
        heard = []
        wake.start(on_chunk=heard.append)
        self.assertEqual(self.said(reader)['ac'], True)
        dictation.start(held=True)
        self.sound(app, 0.3, True)
        self.wait_for(lambda: len(heard) == 30 and len(dictation.held) == 30, 'both streams heard each block')
        wake.stop()
        dictation.go_on()
        dictation.stop()
        self.assertEqual(self.said(reader), {'ac': False}, 'asked to close once, after the last stream')

    def test_an_app_that_sends_nothing_rests_and_the_next_recording_opens_the_microphone_itself(self):
        app, reader = self.connect()
        self.said(reader)
        self.wait_for(self.feed.usable, 'the app connected')
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start()
        self.clock.t += self.helper.FEED_START_SN + 2  # the wake listener's stall: nothing came
        recorder.stop()
        self.assertFalse(self.feed.usable())
        recorder.start()
        self.assertEqual(len(self.streams), 1, 'sounddevice opened instead')
        recorder.stop()
        self.clock.t += self.helper.FEED_REST_SN
        self.assertTrue(self.feed.usable(), 'tried again after the rest')
        recorder.start()
        self.clock.t += self.helper.FEED_START_SN + 2
        recorder.stop()
        self.clock.t += self.helper.FEED_REST_SN
        self.assertFalse(self.feed.usable(), 'left alone longer each time it fails')
        self.clock.t += self.helper.FEED_REST_SN
        self.assertTrue(self.feed.usable())
        self.send(app, b'j', json.dumps({'hata': 'NotReadableError'}).encode('utf-8'))
        self.wait_for(lambda: not self.feed.usable(), 'the app rests')
        self.feed.again()
        self.assertTrue(self.feed.usable(), 'another microphone came')

    def test_an_app_that_cannot_record_says_so_and_the_helper_records_itself(self):
        app, reader = self.connect()
        self.said(reader)
        self.wait_for(self.feed.usable, 'the app connected')
        self.send(app, b'j', json.dumps({'hata': 'NotAllowedError'}).encode('utf-8'))
        self.wait_for(lambda: not self.feed.usable(), 'the app rests')

    def test_an_app_that_goes_away_leaves_the_microphone_to_the_helper_and_a_newer_one_takes_its_place(self):
        import socket
        first, first_reader = self.connect()
        self.said(first_reader)
        self.wait_for(self.feed.usable, 'the app connected')
        recorder = self.helper.Recorder(dict(ses.DEFAULTS))
        recorder.start(on_chunk=lambda _chunk: None)
        self.said(first_reader)
        second, second_reader = self.connect()
        self.assertEqual(self.said(second_reader), {'tamam': True})
        self.assertEqual(self.said(second_reader), {'ac': True, 'mikrofon': None}, 'the newer app is asked at once')
        self.assertEqual(first_reader.readline(), b'', 'the older one is let go')
        second.shutdown(socket.SHUT_RDWR)  # the app quit
        self.wait_for(lambda: not self.feed.usable(), 'gone')

    def test_its_port_and_key_are_written_for_the_app_and_removed_when_the_helper_ends(self):
        self.feed.close()
        self.helper.FEED = None
        path = Path(self.tmp.name) / 'akis.json'
        feed = self.helper.open_feed(path)
        self.assertIs(self.helper.FEED, feed)
        word = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual((word['port'], word['anahtar'], word['pid']), (feed.port, feed.key, os.getpid()))
        self.assertGreaterEqual(len(feed.key), 32)
        self.helper.close_feed(path)
        self.assertFalse(path.exists())
        self.assertIsNone(self.helper.FEED)


class HelperModuleTest(unittest.TestCase):
    def test_the_helper_is_written_into_the_voice_folder_and_loads_its_packages_only_when_it_runs(self):
        with tempfile.TemporaryDirectory(prefix='v3-ses-kaynak-') as tmp:
            state = Path(tmp) / 'state'
            path = ses.write_worker(state)
            self.assertEqual(path, ses.ses_dir(state) / 'isci.py', 'beside its environment, outside the vault and the engine')
            self.assertEqual(path.read_text(encoding='utf-8'), ses.WORKER_SOURCE)
            stamp = path.stat().st_mtime_ns
            ses.write_worker(state)
            self.assertEqual(path.stat().st_mtime_ns, stamp, 'written again only when it changed')
            command = ses.worker_command(state, '--indir')
            self.assertEqual(command[2:4], [str(path), '--scripts'])
            # Imported by the engine's own Python (no faster-whisper, no vosk), it must not fail.
            done = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import isci', str(path.parent)],
                                  capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == '__main__':
    unittest.main()
