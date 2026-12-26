#!/usr/bin/env python3
"""Optional voice typing for yakala ("ses"): speak into the Beyne at window, or say "Pyn, not al".

Speech never leaves this machine. Whisper writes what is said, on the best engine the machine
has (`engine_for`):

- an NVIDIA card: faster-whisper on CUDA, its libraries from pip, no CUDA install needed;
- an AMD or Intel card: whisper.cpp's own server, built for Vulkan by Cortex's whisper-vulkan
  workflow (whisper.cpp ships no Vulkan build for Windows), the model held warm on the card;
- neither: faster-whisper on the processor, a few seconds a sentence. So does a card that would
  not start, or one `kur` found slower than the processor's quick model.

A small Turkish Vosk model listens only for the wake phrase, so the processor is not kept busy by
Whisper while nobody is talking to Pyn.

The engine stays standard-library only: the voice runs in its own virtual environment, as a
helper process that yakala's resident listener talks to one JSON line at a time. The helper's
source is WORKER_SOURCE below, a string: written out into the voice folder with the environment
it runs in, so its packages are never imported by the engine. Nothing is installed unless the
user runs `ses kur`; everything it installs (the environment, whisper.cpp, the models) lives in
one voice folder for the person (`ses_dir`: %LOCALAPPDATA%\\beyin-v3\\ses, shared by every vault),
outside the vault, so a synced vault never carries gigabytes of models or one machine's packages
to another.
"""
import argparse
import collections
import contextlib
import difflib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading

sys.dont_write_bytecode = True

SES_DIR = 'ses'
CONFIG = 'ayar.json'
MARKER = 'kurulum.json'
LOG = 'isci.log'
VOSK_DIR = 'vosk-tr'
VOSK_MODEL_URL = 'https://alphacephei.com/vosk/models/vosk-model-small-tr-0.3.zip'
# Its digest, so a cut or wrong archive is not unpacked (36,855,784 bytes; read 2026-11-05).
VOSK_MODEL_SHA256 = '8c8d07cec1bce31add14967c16891c84152cdf76d391e33c08278119b9ea96e5'
WORKER = 'isci.py'
ENGINES = ('cuda', 'vulkan', 'islemci')
# Recording and the wake word, for every engine.
BASE_PACKAGES = ('sounddevice>=0.5', 'numpy', 'vosk>=0.3.45')
# Reading a recorded file (a Telegram voice note is Ogg Opus): faster-whisper brings PyAV itself,
# whisper.cpp's environment needs it on its own.
DECODE_PACKAGES = ('av',)
# Writing on CUDA or on the processor. The Vulkan engine writes with whisper.cpp, and has it too:
# where the card cannot start, the processor writes with the quick model (CPU_MODELS), not with
# whisper.cpp's large-v3-turbo, which took 15-30 seconds a sentence there.
FASTER_PACKAGES = ('faster-whisper>=1.2',)
# Only with an NVIDIA card: CUDA's own libraries, from pip, so no CUDA install is needed.
NVIDIA_PACKAGES = ('nvidia-cublas-cu12', 'nvidia-cudnn-cu12>=9,<10')
PACKAGES = FASTER_PACKAGES + BASE_PACKAGES  # the processor's set
VULKAN_DIR = 'whisper-vulkan'
SERVER_EXE = 'whisper-server.exe'
GGML_DIR = 'ggml'
# whisper.cpp's own model file for the Vulkan engine, pinned by its digest: large-v3-turbo kept in
# 8 bits (q8_0), about half the full one's 1.6 GB and writing practically as well; the full one
# was all read onto the card before the voice could start, and it started late (30 October).
GGML_MODEL = {
    'ad': 'ggml-large-v3-turbo-q8_0.bin',
    'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin',
    'sha256': '317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1',
    'boyut': 874188075,
}
# The model files earlier versions fetched: written with until the pinned one is in place (`kur`
# fetches it), then removed by that `kur`, so 1.6 GB is not left behind.
GGML_EARLIER = ('ggml-large-v3-turbo.bin',)
# whisper.cpp built for Vulkan by .github/workflows/whisper-vulkan.yml, a pre-release of its own
# (published 2026-10-15), never replaced once published: another build gets a tag of its own and is
# taken up by changing the url and sha256 here. A build already in the voice folder is used as it is.
VULKAN_BUILD = {
    'surum': '1.9.5',
    'url': 'https://github.com/GunduzTolga/Cortex/releases/download/whisper-vulkan-1.9.5/whisper-vulkan-win-x64.zip',
    'sha256': '720c36dcce8f2bc007af973aa065ab9f06a1575ba18ae84756afea0ff2f5506e',
}
# The build as the desktop app carries it among its resources (`whisper-vulkan/`), named by this variable:
# used when its digest is the pinned one, so nothing is downloaded for what the app brings. The release it
# is published in can be out of reach - a private repository answers 404 - and the card was then given up
# for the processor at a first install (30 October).
VULKAN_BUNDLE_ENV = 'BEYIN_VULKAN_PAKET'
# Pyn's own voice in the desktop app's voice call (`sohbet`): Supertonic 3 (Supertone Inc.), on
# onnxruntime, set up by `ses dogal-ses kur` in the voice environment, never by `kur` itself; until
# then the call speaks with Windows' voice. It writes speech on the processor some five times faster
# than it is said, needs no graphics card and says both of the app's languages in one voice. Chosen by
# measure over Piper, XTTS, Chatterbox, VoxCPM2 and Trendyol-TTS on the same Turkish text: the highest
# naturalness score (UTMOS), its letters as clear as the best of them
# (docs/superpowers/specs/2026-12-22-pynin-sesi-design.md). Its files are taken from Supertone's
# own repository at one commit, each pinned by its digest; the license (OpenRAIL-M: commercial use
# allowed, misuse forbidden) comes with them.
PYN_DIR = 'supertonic'
PYN_PACKAGE = 'onnxruntime>=1.19,<2'
PYN_REVISION = '724fb5abbf5502583fb520898d45929e62f02c0b'
PYN_URL = 'https://huggingface.co/Supertone/supertonic-3/resolve/%s/%s'
PYN_FILES = {
    'onnx/duration_predictor.onnx': (3700147, 'c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db'),
    'onnx/text_encoder.onnx': (36416150, 'c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff'),
    'onnx/vector_estimator.onnx': (256534781, '883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c'),
    'onnx/vocoder.onnx': (101424195, '085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba'),
    'onnx/unicode_indexer.json': (277676, '9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f'),
    'voice_styles/F1.json': (292046, 'bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2'),
    'voice_styles/M1.json': (291748, 'e35604687f5d23694b8e91593a93eec0e4eca6c0b02bb8ed69139ab2ea6b0a5b'),
    'LICENSE': (15007, '0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f'),
}
# The voices Pyn can speak in (`ses ayar --pyn-sesi`), each the best measured of its kind.
PYN_VOICES = {'kadin': 'F1', 'erkek': 'M1'}
PYN_LANGUAGES = ('tr', 'en')
# What the settings page says of it before anything is downloaded.
PYN_ABOUT = {'ad': 'Supertonic 3', 'kaynak': 'Supertone Inc.', 'lisans': 'OpenRAIL-M',
             'lisans_adresi': 'https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE'}
# What `dogal-ses kur` downloads (the voice, and onnxruntime where Whisper's engine has none) and
# what it wants free besides.
NATURAL_DOWNLOAD_MB = 415
NATURAL_SPARE_GB = 0.3
# The voice before it, only in test builds of the app: taken away as this one is set up.
PIPER_DIR = 'piper'
# The voice packages publish wheels for these first; a newer Python may have none yet.
PYTHON_VERSIONS = ('3.12', '3.13', '3.11', '3.10')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

DEFAULTS = {
    'acik': True,
    'motor': 'otomatik',            # or 'cuda', 'vulkan', 'islemci'; otomatik: what `kur` found
    'gpu': 0,                       # the Vulkan device whisper.cpp writes on
    'dil': 'tr',
    'model': 'large-v3-turbo',      # on an NVIDIA card
    'cpu_model': 'small',           # on the processor (CPU_MODELS): large-v3-turbo is more accurate and far slower there
    'uyandirma': False,             # "Pyn, not al" opens the window: the microphone stays open
    'otomatik_dinle': True,         # the window listens as it opens; typing lets the microphone go
    # Both phrases open the window: "Hey Pyn" is what most people say, and with only "Pyn, not al"
    # listened for it never opened (a Windows user, 1 November). Listening itself stays off.
    'uyandirma_sozu': 'ikisi',
    'sessizlik_sn': 1.4,           # after speech, this much silence ends the recording
    'en_uzun_sn': 120,
    'mikrofon': None,
    'pyn_sesi': 'kadin',            # the voice Pyn answers a voice call with (PYN_VOICES), read as the call starts
    'ipucu': 'Cortex, Pyn, yakala, kasa, not, makbuz, Claude, Codex.',
    # Said alone, with or without Pyn's name before: "sil" empties the field, "iptal" closes it.
    # "kaydet", the clipboard's picture added ("panodaki resmi ekle") and taking the last word or
    # sentence back count at a sentence's end too; so does a "sil" of more than one word ("…. Hepsini
    # sil"), after a full stop, a comma or Pyn's name (command_of).
    'komutlar': {
        'kaydet': ['kaydet'],
        'resim_ekle': ['resmi ekle', 'panodaki resmi ekle', 'görüntüyü ekle', 'panodaki görüntüyü ekle', 'ekran görüntüsünü ekle'],
        'sil': ['sil', 'temizle', 'hepsini sil', 'tümünü sil', 'hepsini temizle'],
        'kelime_sil': ['son kelimeyi sil'],
        'cumle_sil': ['son cümleyi sil'],
        'iptal': ['iptal', 'vazgeç'],
    },
    # These save only right after Pyn's name ("…, Pyn gönder"); anywhere else they are the note's words.
    'adla_kaydet': ['gönder', 'tamam', 'bitti', 'bitir'],
    'surekli_bekle_sn': 24,         # a dictation nobody speaks into for this long ends by itself
}
# A heard "not al" after a word the small model does not know is checked by Whisper on the last
# few seconds of sound, the rest of the phrase included: it waits this long after it for that.
WAKE_CLIP_SN = 4.0
WAKE_AFTER_SN = 0.6
# "Hey Pyn" is recognised by its sound (beyin_v3_uyandirma), not by what Whisper writes of it: Whisper
# knows no "Pyn" and wrote something else for 26 of 60 (23 December). It is looked for this long after the
# small model hears "hey", and this long after somebody begins to speak, for the small model misses one
# voice in five altogether. Each with how sure it must be: speech begins far more often than "hey" is heard.
# Over people talking that is some forty looks a minute: measured on read sentences alone, it was not seen that the
# window opened by itself there (26 December).
HEY_PHRASE = 'hey pyn'
HEY_AFTER_SN, HEY_SURE = (0.3, 0.6), 0.6
HEY_START_SN, HEY_START_SURE = (0.9, 1.2, 1.6), 0.7
# What the person's own "Hey Pyn"s taught it (`--deneme`, HeyNet.learn): numbers of the network's last layer, in
# the voice folder. No sound is kept, and none of it can be heard back from them.
HEY_OWN = 'hey-pyn-sesin.json'
# How many times the phrase is said for that, and how many seconds of ordinary talk are read beside it.
HEY_LESSONS, HEY_TALK_SN = 6, 12.0

# On the processor, Whisper reads every piece of sound as a 30-second window, so a model's size is
# what a check or a sentence costs. large-v3-turbo took 15-30 seconds a time on a laptop's processor
# (an Intel laptop: "Hey Pyn" opened the window half a minute late, 21 October); `small` is about a
# tenth of that, `base` a tenth again. The wake phrase is checked by CHECK_MODEL there, whatever
# writes the dictation; a model in QUICK_MODELS checks it itself.
CPU_MODELS = ('small', 'large-v3-turbo')
CHECK_MODEL = 'base'
QUICK_MODELS = ('tiny', 'tiny.en', 'base', 'base.en')
# While `ses kur` fetches a model, how far it has come ({"mb": …, "toplam": …}), for its steps to say.
PROGRESS_FILE = 'indirme.json'
# What each model downloads the first time, in GB (faster-whisper's CTranslate2 conversions).
DOWNLOAD_GB = {'large-v3-turbo': 1.6, 'large-v3': 3.1, 'medium': 1.5, 'small': 0.5, 'base': 0.15, 'tiny': 0.08}


def download_size(engine, config):
    """About how much `kur` downloads for Whisper on this engine, as a person reads it ("0,7")."""
    if engine == 'islemci':
        model = config.get('cpu_model') or DEFAULTS['cpu_model']
        gb = DOWNLOAD_GB.get(model, 1.6) + (0 if model in QUICK_MODELS else DOWNLOAD_GB[CHECK_MODEL])
    else:
        gb = DOWNLOAD_GB.get(config.get('model') or DEFAULTS['model'], 1.6)
        if engine == 'vulkan':
            gb += DOWNLOAD_GB[CHECK_MODEL]  # the wake phrase is checked on the processor there too (checker_for)
        elif hey_wanted(config):
            gb += DOWNLOAD_GB[CHECK_MODEL]  # "Hey Pyn" is recognised with it on every machine (hey_ear)
    return ('%.1f' % gb).replace('.', ',')


# Another folder for the voice than the person's own (SES_DIR beside every vault's state).
SES_ENV = 'BEYIN_SES_DIR'


def user_base():
    """The person's folder every vault's state sits in (beyin_v3.default_state's parent)."""
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local')))
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library/Application Support'
    else:
        base = Path(os.environ.get('XDG_STATE_HOME', str(Path.home() / '.local/state')))
    return base / 'beyin-v3'


def _beside_others(state):
    """Whether a state is one of the person's default ones, beside every other vault's."""
    return os.path.normcase(os.path.abspath(str(Path(state).parent))) == os.path.normcase(os.path.abspath(str(user_base())))


# How long the steps a person waits for took, for a slow machine to be measured where it runs (the
# first install on another computer: "Hey Pyn" took about a minute to show the window, 1 November,
# and nothing said which part was slow). One JSON line a step, written by the desktop app (its
# opening), yakala's listener and the voice helper into one file beside every vault's state:
# {"at": "2026-11-24T10:12:03+03:00", "adim": "yazi", "ms": 840, "ses_sn": 3.2}. The step's name,
# when, how long and the numbers named for it only: never what was said or written.
# Read them apart, not added up: `uyandirma_pencere` (phrase heard → window drawn) holds
# `uyandirma_dogrulama` (phrase heard → Whisper confirmed) inside it, and `yazi` (sound handed over
# → words back) holds the wait behind sentences still being written, not only Whisper's own time.
TIMES_FILE = 'sureler.jsonl'
TIMES_ENV = 'BEYIN_SURELER'  # another file (the tests'); else Windows' own, where the voice runs
TIMES_MAX = 256 * 1024  # then the file is kept as .1 and begun anew: a few thousand lines at most
TIME_STEPS = ('acilis', 'ses_modeli', 'uyandirma_dogrulama', 'uyandirma_pencere', 'yazi')
TIME_NUMBERS = ('ses_sn',)


def times_file():
    """Where the steps' times are written; None where nothing is (the voice is Windows' only, and a
    test's helper on Linux or macOS is not to write into the person's own folder)."""
    chosen = os.environ.get(TIMES_ENV)
    if chosen:
        return Path(chosen)
    return user_base() / TIMES_FILE if sys.platform == 'win32' else None


def record_time(step, seconds, path=None, **numbers):
    """One step's time, as a line of times_file(); True when it was written. Only the names in
    TIME_STEPS and TIME_NUMBERS, and numbers, are written: a word passed by mistake is dropped, not
    kept. A full disk or a locked file is not the voice's trouble: nothing is said, nothing raised."""
    import math
    from datetime import datetime
    path = path or times_file()
    if path is None or step not in TIME_STEPS or isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
            or not math.isfinite(seconds) or not 0 <= seconds <= 24 * 3600:
        return False
    line = {'at': datetime.now().astimezone().isoformat(timespec='seconds'), 'adim': step, 'ms': int(round(seconds * 1000))}
    for name in TIME_NUMBERS:
        value = numbers.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            line[name] = round(float(value), 1)
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.is_file() and path.stat().st_size > TIMES_MAX:
                os.replace(path, path.with_name(path.name + '.1'))
        except OSError:
            pass  # kept aside next time (the .1 held open, the file gone meanwhile): this line is not lost for it
        with open(path, 'a', encoding='utf-8', newline='\n') as out:
            out.write(json.dumps(line, ensure_ascii=False) + '\n')
    except OSError:
        return False
    return True


def seconds_since(moment, now):
    """How long since `moment` (seconds since the epoch, as another process said it), or None when
    it is not a moment this could be: not a number, in the future, or older than an hour."""
    if isinstance(moment, bool) or not isinstance(moment, (int, float)):
        return None
    elapsed = now - moment
    return elapsed if 0 <= elapsed <= 3600 else None


def _shared_home(state):
    """The person's voice folder for this state, or None for a state kept somewhere of its own (a
    pinned one elsewhere, a test's): that one keeps its voice beside it, as every state did."""
    chosen = os.environ.get(SES_ENV)
    if chosen:
        return Path(os.path.abspath(chosen))  # the helper works in it (chdir): never relative
    return user_base() / SES_DIR if _beside_others(state) else None


def _marker_says_done(text):
    """Whether an install's marker, as written, says the install finished. `kur` writes it before the
    model is fetched, for the helper to read its engine from, and says `tamam: false` in it until
    the install ends (_trial_load): a `kur` closed or killed while it downloaded left a marker
    behind, and the voice read as set up with no model (the review of 1.0.61). A marker from before
    the field, or one that is not JSON, counts as it always did."""
    try:
        said = json.loads(text)
    except ValueError:
        return True
    return not (isinstance(said, dict) and said.get('tamam') is False)


def _marker_done(path):
    """Whether the marker file is there and says its install finished (_marker_says_done)."""
    path = Path(path)
    if not path.is_file():
        return False
    try:
        return _marker_says_done(path.read_text(encoding='utf-8'))
    except OSError:
        return True  # there, and not readable just now (a scanner holds it): as before


def _installed_in(folder):
    return (folder / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')).is_file() and _marker_done(folder / MARKER)


# A state's own install this process could not move to the person's folder: used where it is.
_KEPT = set()


def _earlier_installs(state):
    """Installs a vault's own state holds from before the voice had one folder: this state's, then
    another vault's beside it (the vault opened first after the update need not be the one voice
    was set up in)."""
    own = Path(state) / SES_DIR
    found = [own] if _installed_in(own) else []
    if _beside_others(state):
        try:
            found += [folder for folder in sorted(user_base().glob('*/' + SES_DIR))
                      if folder != own and re.fullmatch('[0-9a-f]{16}', folder.parent.name) and _installed_in(folder)]
        except OSError:
            pass
    return found


def _adopt(own, home):
    """A state's own install made the person's, in one rename on the same disk; False where it
    cannot be (another disk, a helper running from it). What the person's folder held without an
    install (a settings file, a failed install's leftovers) is set aside and removed."""
    if _installed_in(home):
        return True  # another process (the listener, the desktop app's `ses durum`) moved one there just now
    aside = None
    try:
        home.parent.mkdir(parents=True, exist_ok=True)
        if home.exists():
            aside = home.with_name(home.name + '.onceki')
            shutil.rmtree(aside, ignore_errors=True)
            os.replace(home, aside)
        os.replace(own, home)
    except OSError:
        if aside is not None and not home.exists():
            with contextlib.suppress(OSError):
                os.replace(aside, home)
        return False
    if aside is not None:
        shutil.rmtree(aside, ignore_errors=True)
    return True


def ses_dir(state):
    """Where the voice lives: its environment, whisper.cpp, the models, the settings and the logs.

    One folder for the person, beside every vault's state (%LOCALAPPDATA%\\beyin-v3\\ses), or
    BEYIN_SES_DIR: kept in a vault's own state, a vault opened next said voice was not set up and
    downloaded gigabytes again. An install a state holds from before is moved there the first time
    it is looked for; where it cannot be, it is used where it is, never downloaded again.
    """
    own = Path(state) / SES_DIR
    home = _shared_home(state)
    if home is None:
        return own
    if _installed_in(home):
        return home
    for earlier in _earlier_installs(state):
        key = (str(earlier), str(home))
        if key not in _KEPT:
            if _adopt(earlier, home):
                return home
            _KEPT.add(key)  # tried once in this process: not again and again while it runs
        # Not moved by this process, perhaps by another one meanwhile: then it is gone from here.
        return home if _installed_in(home) else earlier
    return home


def venv_python(state):
    venv = ses_dir(state) / 'venv'
    return venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def worker_script(state):
    """The helper's script, in the voice environment's own folder (its source: WORKER_SOURCE)."""
    return ses_dir(state) / WORKER


def write_worker(state):
    """The helper written out where it runs, again whenever this engine's copy changed it."""
    path = worker_script(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.read_text(encoding='utf-8') == WORKER_SOURCE:
            return path
    except OSError:
        pass
    path.write_text(WORKER_SOURCE, encoding='utf-8', newline='\n')
    return path


def worker_command(state, *extra):
    return [str(venv_python(state)), '-u', str(write_worker(state)), '--scripts', str(Path(__file__).resolve().parent),
            '--state', str(state), *extra]


COMMANDS = tuple(DEFAULTS['komutlar'])
# Commands that count at the end of a sentence too ("…, kaydet"); the others only said alone.
AT_END = ('kaydet', 'resim_ekle', 'kelime_sil', 'cumle_sil')
# A command's words as earlier versions wrote them into every settings file: the new default.
OLD_COMMANDS = {'sil': (['sil', 'temizle'], ['sil', 'temizle', 'hepsini sil'])}
# Commands taken loosely when Whisper writes them a letter or two off ("son kelime sil"). Not
# the picture's: "sunuma bir resim ekle" is a note, not "resmi ekle".
LOOSE_COMMANDS = ('sil', 'kelime_sil', 'cumle_sil')
# What a person may set a command's words to.
MOST_PHRASES, LONGEST_PHRASE = 8, 40
# What a running helper takes up when the settings file changes (`ayar`); the rest needs a restart.
LIVE_SETTINGS = ('komutlar', 'adla_kaydet', 'sessizlik_sn', 'en_uzun_sn', 'surekli_bekle_sn', 'ipucu', 'uyandirma_sozu')


# The settings file's own version. Without one it was written whole, every default in it, by a
# version before 1.0.33: its processor model is the old default, large-v3-turbo, not a choice.
CONFIG_VERSION = 2


def load_config(state):
    config = json.loads(json.dumps(DEFAULTS))
    path = ses_dir(state) / CONFIG
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return config
    if isinstance(saved, dict):
        for key, value in saved.items():
            if key == 'komutlar' and isinstance(value, dict):
                config['komutlar'].update({k: list(v) for k, v in value.items()
                                           if isinstance(v, list) and list(v) not in OLD_COMMANDS.get(k, ())})
            elif key in DEFAULTS:
                config[key] = value
        if saved.get('surum') is None:
            # Earlier versions wrote every default into the file, so the processor model they
            # wrote, large-v3-turbo, kept every install on 15-30 seconds a sentence after the
            # default became `small`. Taken as the old default once and written back with the
            # version: one chosen from now on stays (`ses ayar --islemci-modeli`).
            if config.get('cpu_model') == 'large-v3-turbo':
                config['cpu_model'] = DEFAULTS['cpu_model']
            with contextlib.suppress(OSError):
                save_config(state, config)
    return config


def commands_from(text, config):
    """(komutlar, adla_kaydet) from `ses ayar --komutlar` JSON: {command: [words], ...} and
    'adla_kaydet', each given replacing that list, the rest kept. Each phrase tidied; a phrase
    said for two things, one too long, or one without a word is refused, so the setting is
    always one the helper can tell apart."""
    try:
        asked = json.loads(text)
    except ValueError:
        asked = None
    if not isinstance(asked, dict):
        raise SystemExit('Komutlar JSON olarak verilmeli: {"kaydet": ["kaydet", "tamam"]}')
    commands = {name: list(config['komutlar'].get(name, DEFAULTS['komutlar'][name])) for name in COMMANDS}
    after_name = list(config.get('adla_kaydet') or [])
    for name, phrases in asked.items():
        if name not in COMMANDS + ('adla_kaydet',):
            raise SystemExit('Bilinmeyen komut: %s (%s)' % (name, ', '.join(COMMANDS + ('adla_kaydet',))))
        if not isinstance(phrases, list) or not all(isinstance(one, str) for one in phrases):
            raise SystemExit('%s: sözler bir liste olmalı' % name)
        kept = []
        for phrase in phrases:
            phrase = ' '.join(phrase.split())
            if not phrase:
                continue
            if len(phrase) > LONGEST_PHRASE:
                raise SystemExit('“%s…” çok uzun; bir komut en fazla %d harf' % (phrase[:20], LONGEST_PHRASE))
            if not words(phrase):
                raise SystemExit('“%s” bir kelime değil' % phrase)
            if ' '.join(words(phrase)) not in {' '.join(words(one)) for one in kept}:
                kept.append(phrase)
        if len(kept) > MOST_PHRASES:
            raise SystemExit('%s: en fazla %d söz' % (name, MOST_PHRASES))
        if name == 'adla_kaydet':
            after_name = kept
        else:
            commands[name] = kept
    owner = {}
    for name, phrases in list(commands.items()) + [('adla_kaydet', after_name)]:
        for phrase in phrases:
            said = ' '.join(words(phrase))
            if owner.get(said, name) != name and {owner[said], name} != {'kaydet', 'adla_kaydet'}:
                raise SystemExit('“%s” iki komutta birden var; hangisi olduğunu ayırt edemem' % phrase)
            owner.setdefault(said, name)
    return commands, after_name


def save_config(state, config):
    """Only what differs from the defaults is written (and the file's version): a default changed
    in a later version reaches every install, as `small` on the processor did not."""
    path = ses_dir(state) / CONFIG
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = {'surum': CONFIG_VERSION}
    for key, value in config.items():
        if key == 'komutlar' and isinstance(value, dict):
            changed = {name: phrases for name, phrases in value.items() if DEFAULTS['komutlar'].get(name) != phrases}
            if changed:
                kept['komutlar'] = changed
        elif key in DEFAULTS and value != DEFAULTS[key]:
            kept[key] = value
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def installed(state):
    """The environment and the wake model are there, as a `kur` that finished left them (_marker_done)."""
    return venv_python(state).is_file() and _marker_done(ses_dir(state) / MARKER)


def usable(state):
    """Installed and switched on."""
    return installed(state) and bool(load_config(state).get('acik'))


# Cortex's desktop app says here, every few seconds while it runs, that it runs and whether the
# person let the microphone listen all the time (desktop/electron/services/microphone.ts); when it
# quits it says so. The wake phrase was heard with the app closed - the listener starts with
# Windows on its own - and a window opened on "Hey Pyn" (21 October).
DESKTOP_FILE = 'masaustu.json'
DESKTOP_FRESH_SN = 20


def desktop_file():
    """The desktop app's word, one file for the user beside every vault's state (default_state)."""
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'beyin-v3' / DESKTOP_FILE


# And the listener's word back, beside it: whether its voice helper is loading, ready or failed,
# so the desktop app can say "Pyn hazırlanıyor…" while a model loads and "Pyn hazır" when it is
# (a processor takes a while), instead of a wake phrase that seems not to work.
LISTENER_FILE = 'dinleyici.json'


def listener_file():
    return desktop_file().with_name(LISTENER_FILE)


def say_listener(path=None, **fields):
    """The listener's word on its voice, written whole: `ses` (yok, yukleniyor, hazir, hata, kapali),
    `model`, `mesaj` and what kind of trouble it is (`hata_turu`: LOAD_TROUBLE), a download's `mb`
    and `toplam`; `uyandirma` true only while the wake phrase is really listened for, else
    `uyandirma_sorun` (None, 'mikrofon', 'sessiz', 'model') and `uyandirma_mesaj` say why; `duydu`
    while the phrase was heard and no window has opened yet ('bakiyor': Whisper checks it,
    'hazirlaniyor': its model still loads); `kisayol` 'tamam', or 'mesgul' when another app holds the key."""
    import time
    path = Path(path) if path is not None else listener_file()
    word = dict(fields, surum=1, pid=os.getpid(), at=time.time())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + '.%d.tmp' % os.getpid())
        temp.write_text(json.dumps(word, ensure_ascii=False) + '\n', encoding='utf-8')
        os.replace(temp, path)
    except OSError:
        pass


def app_runs(path=None, moment=None):
    """Whether Cortex's desktop app says it runs now (desktop_file): it records for the listener then."""
    try:
        said = json.loads((Path(path) if path is not None else desktop_file()).read_text(encoding='utf-8'))
        at = said.get('at')
        import time
        return not said.get('kapali') and abs((time.time() if moment is None else moment) - at) <= DESKTOP_FRESH_SN
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def wake_allowed(config, path=None, moment=None):
    """Whether the microphone may listen for the wake phrase now. The setting on, and, once Cortex's
    desktop app has run on this machine, only while it runs and the person allowed it there: an
    app that quit, or stopped saying it runs (DESKTOP_FRESH_SN), lets the microphone go. Without
    the app - the engine from the command line - the setting alone, as before."""
    if not config.get('uyandirma'):
        return False
    path = Path(path) if path is not None else desktop_file()
    try:
        said = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    if not isinstance(said, dict) or said.get('kapali'):
        return False
    import time
    at = said.get('at')
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return False
    if abs((time.time() if moment is None else moment) - at) > DESKTOP_FRESH_SN:
        return False
    return said.get('dinle') is True


# --------------------------------------------------------------- words --
_FOLD = str.maketrans('ışğüöç', 'isguoc')
# How recognizers spell the name they hear as "pin" or "payn" (Whisper: "Payn", "Pain", "Payın").
# "Paine" and "Bayn" by name: a letter further off than the loose match (_name_like) now allows.
NAME_SPELLINGS = {'pyn', 'pin', 'pinn', 'pen', 'pine', 'bin', 'fin', 'pay', 'bayan', 'payn', 'pain', 'payin', 'bayin', 'pyne',
                  'payne', 'paine', 'bayn'}
# How the name is said: a heard word close to it is the name, as one close to how it is written is.
NAME_SAID = 'payn'
# Words of the small Turkish model's own vocabulary that sound like "Pyn" said as "payn" or "pin".
# The model can only write words it knows, and "pyn", "payn", "pin" are not among them: listening
# freely, it wrote "payn not al" as "aynen" or "pan am". Given the phrase as a grammar it hears
# one of these instead (tried on synthesized "payn not al": "pay not al", every time).
WAKE_NAMES = ('pay', 'bin', 'bayan')
# The wake phrases a person may choose: Pyn's name first or last. "Hey Pyn" is shorter and was
# heard more surely, but every "hey" said nearby is a candidate Whisper checks for a moment.
WAKE_PHRASES = ('pyn not al', 'hey pyn', 'ikisi')
# 'ikisi': either opens the window; the small model listens for both.
BOTH_PHRASES = ('hey pyn', 'pyn not al')


def tr_lower(text):
    return text.replace('İ', 'i').replace('I', 'ı').lower()


def words(text):
    """The words of a text, lowercased the Turkish way and folded to ASCII: a model that writes
    "kaydi" for "kaydı" still matches."""
    return [w.translate(_FOLD) for w in re.findall(r'\w+', tr_lower(text))]


def _name_like(word, head):
    """Whether a heard word is the phrase's name: one of its spellings, or close to how it is
    written or, for Pyn, said: a short word that starts as the name does (p, or b and f as a
    recognizer hears p) and differs from it by a letter or so ("Py", "Pyne", "Payne"). Matched
    looser, "Hey Aynur", "hey aynen" and "Hey plan" were the wake phrase."""
    if word == head or word in NAME_SPELLINGS:
        return True
    if not word or word[0] not in 'pbf' or len(word) > 5:
        return False
    forms = (head, NAME_SAID) if head == 'pyn' else (head,)
    return any(difflib.SequenceMatcher(None, word, form).ratio() > 0.75 for form in forms)


def phrase_label(phrase):
    """A wake phrase as a person says it: "Pyn, not al", "Hey Pyn"; both, one or the other."""
    phrase = phrase or DEFAULTS['uyandirma_sozu']
    if phrase == 'ikisi':
        return ' ya da '.join(phrase_label(one) for one in BOTH_PHRASES)
    said = words(phrase)
    at_name = _name_at(said)
    shown = [('Pyn' if at == at_name else word) for at, word in enumerate(said)]
    if at_name == 0 and len(shown) > 1:
        return shown[0] + ', ' + ' '.join(shown[1:])
    text = ' '.join(shown)
    return text[:1].upper() + text[1:]


def _name_at(said):
    """Where Pyn's name is in a wake phrase's words: first in "pyn not al", last in "hey pyn"."""
    return next((at for at, word in enumerate(said) if word == 'pyn' or word in NAME_SPELLINGS), 0)


def _matches(got, said, at_name, offset=0):
    """Whether heard words are these words of the phrase (from `offset` on): its name loosely,
    the rest as said."""
    return len(got) >= len(said) and all(_name_like(got[i], word) if offset + i == at_name else got[i] == word for i, word in enumerate(said))


def _apart(got, said, ends=None):
    """Heard words with the phrase's own words written as one taken apart: Whisper writes
    "not al" as "notal" too, and "Hey Pyn" as "Heypin" or "Heypayn": the word before the name
    and a word like the name (_name_like) after it. With `ends` (where each word ends in the
    text), theirs alongside."""
    joined = {''.join(said[i:j]): said[i:j] for i in range(len(said)) for j in range(i + 2, len(said) + 1)}
    at_name = _name_at(said) if said else 0
    lead = said[at_name - 1] if at_name > 0 else None
    words_out, ends_out = [], []
    for at, word in enumerate(got):
        parts = joined.get(word, [word])
        if lead and parts == [word] and word.startswith(lead) and _name_like(word[len(lead):], said[at_name]):
            parts = [lead, word[len(lead):]]
        words_out.extend(parts)
        if ends is not None:
            ends_out.extend([ends[at]] * len(parts))
    return (words_out, ends_out) if ends is not None else words_out


def wake_heard(text, phrase=DEFAULTS['uyandirma_sozu']):
    """Whether the wake phrase is in what was heard. The rest of the phrase must be there as
    said ("not al", or "notal" as one word; "hey"); the name is matched loosely, since nobody
    spells "Pyn" alike."""
    if phrase == 'ikisi':
        return any(wake_heard(text, one) for one in BOTH_PHRASES)
    want = words(phrase)
    got = _apart(words(text), want)
    if not want:
        return False
    at_name = _name_at(want)
    return any(_matches(got[at:at + len(want)], want, at_name) for at in range(len(got) - len(want) + 1))


def wake_verdict(text, phrase=DEFAULTS['uyandirma_sozu']):
    """What the wake listener's words say: 'soz' when the phrase is there, name and all; 'aday'
    when only the rest of it is ("not al"), after a word the small model does not know or after
    nothing. Said by a real voice, the name is mostly such a word: whether it was Pyn's name,
    Whisper decides from the sound (wake_heard on what it writes). None otherwise."""
    if phrase == 'ikisi':
        verdicts = [wake_verdict(text, one) for one in BOTH_PHRASES]
        return 'soz' if 'soz' in verdicts else 'aday' if 'aday' in verdicts else None
    if wake_heard(text, phrase):
        return 'soz'
    said = words(phrase)
    at_name = _name_at(said)
    rest = said[:at_name] + said[at_name + 1:]
    got = _apart(words(text), said)
    if rest and any(got[at:at + len(rest)] == rest for at in range(len(got) - len(rest) + 1)):
        return 'aday'
    return None


def hey_wanted(config):
    """Whether "Hey Pyn" is a wake phrase now: the one recognised by its sound."""
    phrase = config.get('uyandirma_sozu') or DEFAULTS['uyandirma_sozu']
    return HEY_PHRASE in (BOTH_PHRASES if phrase == 'ikisi' else (' '.join(words(phrase)),))


def wake_grammar(phrase=DEFAULTS['uyandirma_sozu']):
    """What the wake listener may hear, as a Vosk grammar (JSON): the wake phrase with Pyn's name
    and the sound-alikes the model knows, the rest of the phrase alone, everything else "[unk]".
    The model knows no "pyn": it leaves the word out, so "not al" was in the grammar already, and
    a real voice saying "payn" is mostly heard as "[unk] not al". "bunu not al" is heard so too:
    "not al" is never the phrase by itself, only a candidate Whisper checks (wake_verdict)."""
    if phrase == 'ikisi':
        heard = []
        for one in BOTH_PHRASES:
            heard += [line for line in json.loads(wake_grammar(one)) if line != '[unk]' and line not in heard]
        return json.dumps(heard + ['[unk]'], ensure_ascii=False)
    said = words(phrase)
    if not said:
        return json.dumps(['[unk]'])
    at_name = _name_at(said)
    before, name, after = said[:at_name], said[at_name], said[at_name + 1:]
    names = [name] + [one for one in WAKE_NAMES if one != name]
    phrases = [' '.join(before + [one] + after) for one in names] + ([' '.join(before + after)] if before or after else [])
    return json.dumps(phrases + ['[unk]'], ensure_ascii=False)


def without_wake(text, phrase=DEFAULTS['uyandirma_sozu']):
    """Dictation begun by the wake phrase, without what of the phrase its recording caught at the
    start ("al.", "not al,", "Pyn, not al"; "Pyn," of "Hey Pyn"): the note begins after it."""
    if phrase == 'ikisi':
        # The one that takes off most: "Pyn, not al, yarın" lost only its "Pyn," to "Hey Pyn"
        # tried first, and the note began "not al".
        return min((without_wake(text, one) for one in BOTH_PHRASES), key=len)
    said = words(phrase)
    at_name = _name_at(said)
    got, ends = _apart(words(text), said, [m.end() for m in re.finditer(r'\w+', tr_lower(text))])
    for size in range(len(said), 0, -1):
        if size == 1 and len(said) - 1 == at_name:
            # The name alone ("Pyn," of "Hey Pyn"): only as Whisper writes Pyn's name, never a
            # word it sounds like, which is the note's own first word: "Bin beş yüz lira" lost its
            # thousand, "Bayan Ayşe aradı" and "Pin kodunu değiştir" their first word.
            if got and _named(got[0]) and got[0] != 'pin':
                return text[ends[0]:].lstrip(' ,.;:!?…-').strip()
            continue
        if _matches(got[:size], said[len(said) - size:], at_name, len(said) - size):
            return text[ends[size - 1]:].lstrip(' ,.;:!?…-').strip()
    return text.strip()


def mic_label(name, names=()):
    """A microphone's name for a person: whole where Windows' oldest sound API cut it at 31
    letters (another API lists it whole), and its own name without "Microphone (…)" around it."""
    name = (name or '').strip()
    if len(name) >= 31:
        longer = [one for one in names if isinstance(one, str) and one.startswith(name) and len(one) > len(name)]
        if longer:
            name = min(longer, key=len)
    inner = re.match(r'^(?:microphone|mikrofon|mic)\s*\((.+?)\)?$', name, re.IGNORECASE)
    return inner.group(1).strip() if inner else name


def _without_last_words(text, count):
    """The text with its last `count` words taken off, its punctuation tidied."""
    spans = [m.start() for m in re.finditer(r'\w+', tr_lower(text))]
    if count > len(spans):
        return ''
    return text[:spans[-count]].rstrip(' ,.;:!?…') if count else text.strip()


def _set_apart(text, count):
    """Whether the text's last `count` words come after a mark that ends a sentence or a clause
    (". Hepsini sil", ", tümünü sil"), not run on from the words before them."""
    spans = [m.start() for m in re.finditer(r'\w+', tr_lower(text))]
    if not 0 < count < len(spans):
        return False
    return bool(re.search(r'[.,;:!?…-]\s*$', text[:spans[-count]]))


def _named(word):
    """Whether a word is Pyn's name however Whisper wrote it (Pyn, pin, Payn, pen...). Not the
    small model's sound-alikes (WAKE_NAMES): those are Turkish words, and in a note "on bin
    kaydet" or "Ali'ye beş bin gönder" is about a thousand."""
    return (word in NAME_SPELLINGS or word == 'pyn') and word not in WAKE_NAMES


# How Whisper writes a command's verb said to it on its own: as it most often reads in a text, "Hepsini
# sildim." for "hepsini sil" (1 November: "hepsini sil diyorum, sürekli hepsini sildim yazıyor"). These
# endings count for a command of more than one word said alone (command_of): the past, the polite and the
# first person, never a negative ("hepsini silme"), and never inside a longer sentence ("Dosyaların hepsini
# sildim" is a note).
SAID_FORMS = ('dim', 'di', 'dik', 'din', 'in', 'yin', 'iniz', 'yiniz', 'sin', 'elim', 'yelim', 'eyim', 'yeyim',
              'iyorum', 'yorum', 'iyor', 'yor')


def _said_as(heard, wanted, loose=False, forms=False):
    """Whether heard words are a command's words as Whisper wrote them: the same letters with the
    spaces elsewhere ("kayd et", "sonkelimeyi sil"); `loose`, for a command of more than one
    word, also its last word the same and the words before it a letter or two off ("son kelime
    sil", "hepsi sil"); `forms`, its last word also with one of Whisper's endings (SAID_FORMS:
    "hepsini sildim"). A one-word command is never loose: "kaydettim" is a word, not "kaydet"."""
    if not heard or not wanted:
        return False
    if ''.join(heard) == ''.join(wanted):
        return True
    if not loose or len(wanted) < 2 or len(heard) != len(wanted):
        return False
    last = heard[-1] == wanted[-1] or (forms and heard[-1].startswith(wanted[-1])
                                        and heard[-1][len(wanted[-1]):] in SAID_FORMS)
    if not last:
        return False
    return difflib.SequenceMatcher(None, ' '.join(heard[:-1]), ' '.join(wanted[:-1])).ratio() >= 0.8


def _tail(said, wanted, loose):
    """How many of the last heard words are `wanted` (spaced otherwise, or loosely); 0 if none."""
    sizes = (len(wanted),) if loose else (len(wanted), len(wanted) - 1, len(wanted) + 1)
    for size in sizes:
        if 0 < size <= len(said) and _said_as(said[-size:], wanted, loose):
            return size
    return 0


def command_of(text, commands=None, after_name=None):
    """(command, text to write) for what was said.

    "kaydet" counts only at the very end ("Toplantı notu, kaydet" writes and saves), as do
    "son kelimeyi sil" and "son cümleyi sil" (the window writes, then takes the word or the
    sentence back); "sil" and "iptal" only when said alone, "hepsini sil" also at the end after a
    full stop, a comma or Pyn's name. Anywhere else a command word is just a word: "notu kaydettim"
    and "bu satırı sil" are written as they are. Pyn's name may come before the command, as
    the wake phrase is said: "…, Pyn kaydet" saves and the name is not written. `after_name`
    ("gönder", "tamam"…) save too, but only right after the name: "Ali'ye gönder" is a note.

    Whisper does not always write a command as it is set: "kayd et", "son kelime sil". Its
    words with the spaces elsewhere count, and a longer command's with its last word right and
    the rest a letter or two off (the deleting ones, LOOSE_COMMANDS); the exact words are looked
    for first.
    """
    commands = commands or DEFAULTS['komutlar']
    after_name = DEFAULTS['adla_kaydet'] if after_name is None else after_name
    said = words(text)
    if not said:
        return None, ''
    for loose in (False, True):
        for name in COMMANDS:
            spoken = [words(p) for p in commands.get(name, ())]
            named = spoken + [words(p) for p in after_name] if name == 'kaydet' else spoken
            if loose and name not in LOOSE_COMMANDS:
                continue
            if any(_said_as(said, one, loose, loose) for one in spoken) or (
                    len(said) > 1 and _named(said[0]) and any(_said_as(said[1:], one, loose, loose) for one in named)):
                return name, ''
    # "hepsini sil" said straight on after the note, without the pause that would make it a
    # sentence of its own, was written in: each try made the note longer (1 November). At the end
    # it empties the field, the words before it with it, when Whisper set it apart from them (a
    # full stop, a comma) or Pyn's name comes before it. Run on, it is the note's own: "Dosyaların
    # hepsini sil". A "sil" of one word ("bu satırı sil") never counts at the end.
    for wanted in sorted((words(p) for p in commands.get('sil', ()) if len(words(p)) > 1), key=len, reverse=True):
        size = _tail(said, wanted, False)
        if size and len(said) > size and (_named(said[-size - 1]) or _set_apart(text, size)):
            return 'sil', ''
    at_end = [(name, words(p)) for name in AT_END for p in commands.get(name, ())]
    for loose in (False, True):
        for name, wanted in sorted(at_end, key=lambda one: len(one[1]), reverse=True):
            if loose and name not in LOOSE_COMMANDS:
                continue
            size = _tail(said, wanted, loose)
            if size:
                cut = size + (1 if len(said) > size and _named(said[-size - 1]) else 0)
                return name, _without_last_words(text, cut)
    for wanted in sorted((words(p) for p in after_name), key=len, reverse=True):
        size = _tail(said, wanted, False)
        if size and len(said) > size and _named(said[-size - 1]):
            return 'kaydet', _without_last_words(text, size + 1)
    return None, text.strip()


# What Whisper writes for silence or noise, learnt from its subtitle training: never a note.
HALLUCINATIONS = {
    'altyazi m k', 'altyazilar m k', 'altyazi mk', 'izlediginiz icin tesekkurler', 'izlediginiz icin tesekkur ederim',
    'abone olmayi unutmayin', 'begenmeyi ve abone olmayi unutmayin', 'blank audio', 'blank_audio', 'muzik', 'alkis',
    'thank you for watching', 'thanks for watching', 'subtitles by the amara org community',
    'izlediginiz icin tesekkur ederiz', 'abone olmayi ve begenmeyi unutmayin', 'kanalima abone olmayi unutmayin',
    'altyazi', 'altyazilar',
}
# Whisper given near-silence says its prompt (`ipucu`) back, or a part of it: so many of its words
# in its order, and nothing else, is never a note ("Cortex, Pyn, yakala.").
PROMPT_ECHO_WORDS = 3


# What faster-whisper says of each piece it wrote: how sure it is nobody spoke (no_speech_prob) and
# how sure of its words (avg_logprob). It drops a piece itself only when both say so past its own
# limits (0.6 and -1.0); near silence it still wrote words nobody said. A piece is dropped here when
# it is fairly sure nobody spoke and not sure of its words, very sure nobody spoke, or its words are
# a guess.
NO_SPEECH, UNSURE_LOGPROB = 0.6, -0.8
SURELY_NO_SPEECH, GUESSED_LOGPROB = 0.9, -1.5


def made_up_segment(no_speech, logprob):
    """Whether a written piece is Whisper's own invention for silence, by what it says of it; a
    piece it says nothing of (None) is kept."""
    no_speech, logprob = [one if isinstance(one, (int, float)) and not isinstance(one, bool) else None
                          for one in (no_speech, logprob)]
    if no_speech is not None and (no_speech >= SURELY_NO_SPEECH or (no_speech > NO_SPEECH and logprob is not None and logprob < UNSURE_LOGPROB)):
        return True
    return logprob is not None and logprob < GUESSED_LOGPROB


def clean_spoken(text, prompt=None):
    """What was written from speech, without what Whisper makes up for silence: a bracketed
    sound ("[Müzik]"), a subtitle line or the prompt it was given said back. Whole, or at the
    end, after the words: "…, Pyn kaydet. Altyazı M.K." still ends with the command."""
    text = ' '.join(re.sub(r'\[[^\]]*\]', ' ', text or '').split())
    if ' '.join(words(text)) in HALLUCINATIONS:
        return ''
    heard, given = words(text), words(prompt) if prompt else []
    if len(heard) >= PROMPT_ECHO_WORDS and any(given[at:at + len(heard)] == heard for at in range(len(given) - len(heard) + 1)):
        return ''
    made_up = [line.split() for line in HALLUCINATIONS if ' ' in line] + ([words(prompt)] if prompt and words(prompt) else [])
    trimmed = True
    while trimmed and text:
        trimmed, said = False, words(text)
        for line in sorted(made_up, key=len, reverse=True):
            if len(said) >= len(line) and said[-len(line):] == line:
                text, trimmed = _without_last_words(text, len(line)), True
                break
    return text.strip()


# The voice call (the worker's converse): how long after speech a pause ends what was said. A person
# waits for an answer as they do of another person, so a sentence that sounds whole goes sooner, and
# one left hanging ("yarın sabah ve…") is given time. `quick` is a call that hears the person while
# Pyn answers too: what they add after a short pause is not lost, so a whole sentence goes at once.
CALL_PAUSE_SN, CALL_WHOLE_SN, CALL_HANGING_SN = 1.0, 0.7, 1.8
# Words a sentence hardly ends on: whoever paused after one is still speaking. As `words` gives them,
# in either language, so none that ends a sentence of the other ("saat on", "mesaj at", "şu an").
HANGING_WORDS = {
    've', 'veya', 'ya', 'ama', 'fakat', 'ancak', 'cunku', 'yani', 'sey', 'hani', 'mesela', 'ornegin', 'eger', 'ile', 'icin', 'diye',
    'ki', 'hem', 'bir', 'bu', 'en', 'ayrica', 'ii', 'iii', 'ee', 'eee', 'hmm',
    'and', 'or', 'but', 'because', 'the', 'to', 'of', 'for', 'with', 'if', 'um', 'uh', 'my', 'your', 'from',
}


def call_pause(text, quick=False):
    """How long a pause ends what was said in a call, by the words so far (Whisper's draft of them,
    written while the pause goes on)."""
    text = (text or '').strip()
    said = words(text)
    if said and text[-1] != '?' and (said[-1] in HANGING_WORDS or text.endswith((',', '…', '...', '-', ':', ';'))):
        return CALL_HANGING_SN
    if quick and (not said or text[-1] in '.!?'):
        return CALL_WHOLE_SN
    return CALL_PAUSE_SN


# ------------------------------------------------------------- install --
def _run(command, timeout=None, run=subprocess.run):
    # Every Python child (the `py` probe, venv, pip) told to write UTF-8 and read as UTF-8. Read
    # with the locale's code page, a Python path under a Turkish user name came back garbled
    # ("C:\Users\GÃ¼ndÃ¼z\…") or not at all (an "Ş" is no letter of cp1254's), and the
    # environment was never built: the desktop app starts the engine with PYTHONIOENCODING=utf-8,
    # which the probe inherited, a terminal does not. Anything else (nvidia-smi, PowerShell's card
    # names) is ASCII; a letter that is not UTF-8 is replaced, never an error.
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
    return run(command, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
               env=env, creationflags=NO_WINDOW)


def python_for_env(which=shutil.which, run=subprocess.run):
    """The Python the voice environment is built with: a 3.10-3.13 the system knows, for which
    the voice packages have wheels, else the one running this. A path that is not a file there
    (read back wrong, whatever the reason) is not taken: the next one is."""
    if os.name == 'nt' and which('py'):
        for version in PYTHON_VERSIONS:
            try:
                done = _run(['py', '-' + version, '-c', 'import sys; print(sys.executable)'], timeout=30, run=run)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                continue
            found = done.stdout.strip().splitlines()[-1].strip() if done.returncode == 0 and done.stdout.strip() else ''
            if found and Path(found).is_file():
                return found
    for version in PYTHON_VERSIONS:
        found = which('python' + version)
        if found:
            return found
    return sys.executable


def has_nvidia(which=shutil.which, run=subprocess.run):
    if not which('nvidia-smi'):
        return False
    try:
        return _run(['nvidia-smi', '-L'], timeout=20, run=run).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def video_cards(run=subprocess.run):
    """The names of the machine's graphics adapters (Windows), as the system knows them."""
    if os.name != 'nt':
        return []
    try:
        done = _run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                     '(Get-CimInstance Win32_VideoController).Name'], timeout=30, run=run)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in (done.stdout or '').splitlines() if line.strip()] if done.returncode == 0 else []


def has_vulkan_card(run=subprocess.run, system=None):
    """An AMD or Intel card with the system's Vulkan loader: whisper.cpp's Vulkan build runs on it."""
    if os.name != 'nt':
        return False
    root = Path(system or os.environ.get('SystemRoot', r'C:\Windows'))
    if not (root / 'System32' / 'vulkan-1.dll').is_file():
        return False
    # whisper.cpp writes on a discrete card when there is one (an APU's Radeon only without one);
    # Intel's integrated graphics stay on the processor, which is not slower there.
    return any(re.search(r'\b(radeon|amd|intel\(r\) arc|arc)\b', name.lower()) for name in video_cards(run))


def engine_for(which=shutil.which, run=subprocess.run, system=None):
    """The fastest engine this machine has: NVIDIA's CUDA, then Vulkan, then the processor."""
    if has_nvidia(which, run):
        return 'cuda'
    if has_vulkan_card(run, system):
        return 'vulkan'
    return 'islemci'


def installed_engine(state):
    """The engine `kur` set up, as its marker says; the processor when it says none."""
    try:
        marker = json.loads((ses_dir(state) / MARKER).read_text(encoding='utf-8'))
        engine = marker.get('motor') or ('cuda' if marker.get('ekran_karti') else None)
    except (OSError, ValueError, AttributeError):
        engine = None
    return engine if engine in ENGINES else 'islemci'


def engine_in_use(state, config=None):
    """The engine the helper writes with: the one chosen in the settings, else the installed one."""
    chosen = (config or load_config(state)).get('motor')
    return chosen if chosen in ENGINES else installed_engine(state)


def server_exe(state):
    return ses_dir(state) / VULKAN_DIR / SERVER_EXE


def ggml_model(state):
    return ses_dir(state) / GGML_DIR / GGML_MODEL['ad']


def ggml_whole(state):
    """Whether the pinned model file is there, all of it."""
    model = ggml_model(state)
    return model.is_file() and model.stat().st_size == GGML_MODEL['boyut']


def ggml_in_place(state):
    """The model file whisper.cpp writes with: the pinned one when it is whole, else one an earlier
    version fetched, still on disk - an engine updated before `kur` ran again keeps writing on the
    card, not on the processor - else the pinned one's path, which the server says it cannot open."""
    if ggml_whole(state):
        return ggml_model(state)
    for name in GGML_EARLIER:
        earlier = ses_dir(state) / GGML_DIR / name
        if earlier.is_file():
            return earlier
    return ggml_model(state)


def ggml_earlier(state):
    """An earlier version's model file is what the card writes with: `kur` fetches the pinned one."""
    return ggml_in_place(state).name in GGML_EARLIER


def packages_for(engine):
    if engine == 'vulkan':
        return list(FASTER_PACKAGES) + list(BASE_PACKAGES) + list(DECODE_PACKAGES)
    return list(FASTER_PACKAGES) + list(BASE_PACKAGES) + (list(NVIDIA_PACKAGES) if engine == 'cuda' else [])


def install_plan(state, which=shutil.which, run=subprocess.run, system=None):
    chosen = load_config(state).get('motor')
    engine = chosen if chosen in ENGINES else engine_for(which, run, system)
    return {
        'klasor': str(ses_dir(state)),
        'python': python_for_env(which, run),
        'motor': engine,
        'paketler': packages_for(engine),
        'ekran_karti': engine in ('cuda', 'vulkan'),
        'vosk_modeli': VOSK_MODEL_URL,
    }


def _download(url, target, say=print):
    """A model archive, over HTTPS only, to `target`: asked again from where a dropped connection
    stopped, its digest checked when known (_download_checked). It was one plain read into a
    temporary file before: a cut left that file behind and failed `kur` after the long pip step,
    and a wrong archive reached the unpacking as "beklenmeyen bir hata" (2026-11-05)."""
    return _download_checked(url, target, VOSK_MODEL_SHA256 if url == VOSK_MODEL_URL else None, say=say)


class DownloadRefused(ValueError):
    """A download the network would not give as it is: the address refused it (HTTP 403, 404, 407…),
    or what came is not the file (its digest). On a company network, or a guest network before its
    sign-in page, that is the network's doing more often than the address's own: said with the
    address by name (setup_error), where the person read "beklenmeyen bir hata (HTTPError)" or
    "SHA-256 tutmadı: vosk.zip" (the review of 1.0.61). Asking again does not help, so it is not."""

    def __init__(self, url, why):
        from urllib.parse import urlsplit
        self.host = urlsplit(url).hostname or url
        self.why = why
        super().__init__('%s: %s' % (self.host, why))


def network_error(exc):
    """Whether an error is the network's: no connection, one cut, a server that could not answer."""
    import http.client
    import socket
    import ssl
    from urllib.error import HTTPError, URLError
    if isinstance(exc, HTTPError):
        # 408 and 425 are a server asking for another try, as 429 is (R2N-2).
        return exc.code >= 500 or exc.code in (408, 425, 429)
    return isinstance(exc, (URLError, ConnectionError, TimeoutError, socket.timeout, socket.gaierror, ssl.SSLError,
                            http.client.HTTPException))


def _fetch_part(url, part, say):
    """The file into `part`, from where an earlier try stopped when the server can (a 206 answer
    to a Range request), else from its start."""
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen
    have = part.stat().st_size if part.is_file() else 0
    try:
        response = urlopen(Request(url, headers={'Range': 'bytes=%d-' % have} if have else {}), timeout=60)
    except HTTPError as exc:
        if have and exc.code == 416:
            return  # nothing after what is there: all of it came; the digest says whether rightly
        raise
    with response:
        headers = getattr(response, 'headers', None) or {}
        resumed = bool(have) and getattr(response, 'status', 200) == 206
        done = have if resumed else 0
        length = int(headers.get('Content-Length') or 0)
        total = done + length if length else 0
        told = done * 10 // total if total else 0
        with open(part, 'ab' if resumed else 'wb') as out:
            while True:
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total and done * 10 // total > told:  # every tenth: a big model is not silence for minutes
                    told = done * 10 // total
                    say('  %%%d (%d / %d MB)' % (told * 10, done >> 20, total >> 20))
    if total and done < total:
        raise ConnectionError('bağlantı dosya bitmeden kapandı (%d / %d MB)' % (done >> 20, total >> 20))


def _download_checked(url, target, sha256, say=print, tries=4, pause=None):
    """A file over HTTPS, its digest checked before it takes its name; a wrong one is removed.

    A dropped connection (1.6 GB over a home line) does not start it over: it is asked again a
    few times from where it stopped, and a later `kur` goes on from the part already there."""
    import time
    from urllib.error import HTTPError
    if not url.startswith('https://'):
        raise ValueError('Yalnız HTTPS adresinden indirilir: ' + url)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + '.part')
    for attempt in range(tries):
        try:
            _fetch_part(url, part, say)  # the address asked again each time: a CDN's redirect expires
            break
        except Exception as exc:
            if isinstance(exc, HTTPError) and 400 <= exc.code < 500 and not network_error(exc):
                exc.close()
                raise DownloadRefused(url, 'adres isteği reddetti (HTTP %d)' % exc.code) from exc
            if attempt == tries - 1 or not network_error(exc):
                raise
            say('  Bağlantı koptu; kaldığı yerden yeniden deneniyor (%d/%d)…' % (attempt + 2, tries))
            (pause or time.sleep)(min(30, 3 * 2 ** attempt))
    if sha256 and _sha256(part) != sha256:
        part.unlink(missing_ok=True)
        raise DownloadRefused(url, 'gelen dosya beklenen dosya değil (SHA-256 tutmadı: %s)' % target.name)
    _replace_retrying(part, target)
    return target


def _replace_retrying(source, target, tries=10, pause=None):
    """os.replace, asked again for a few seconds while another program holds the file: on Windows an
    antivirus scans a file just written (hundreds of MB) and the rename fails with WinError 5/32
    meanwhile. The desktop app's own writes do the same (fileWrite.ts renameRetrying)."""
    import time
    for attempt in range(tries):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise PermissionError('%s yerine taşınamadı: başka bir program (çoğu zaman antivirüs) dosyayı tutuyor; '
                                      'bir dakika sonra yeniden dene.' % Path(target).name)
            (pause or time.sleep)(0.5 * (attempt + 1))


def _sha256(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for chunk in iter(lambda: source.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _unpack(archive, folder):
    """The archive's one top folder (Vosk's) or its files (whisper-vulkan's) become `folder`;
    nothing is written outside it."""
    import zipfile
    folder = Path(folder)
    staging = folder.with_name(folder.name + '.acilan')
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(archive) as zipped:
        for member in zipped.namelist():
            resolved = (staging / member).resolve()
            if staging.resolve() not in resolved.parents and resolved != staging.resolve():
                raise ValueError('Arşivde klasör dışına çıkan bir yol var: ' + member)
        zipped.extractall(staging)
    inner = [p for p in staging.iterdir() if p.is_dir()]
    source = inner[0] if len(inner) == 1 else staging
    shutil.rmtree(folder, ignore_errors=True)
    shutil.move(str(source), str(folder))
    shutil.rmtree(staging, ignore_errors=True)


def worker_env(state):
    """The helper's environment: Hugging Face's cache in the voice folder, UTF-8 pipes, and the
    voice folder itself (SES_ENV): the helper uses the one it was started from, and never tries
    to move an install from before (ses_dir) while it runs out of it."""
    folder = ses_dir(state)
    env = dict(os.environ)
    env.update({SES_ENV: str(folder)}, HF_HOME=str(folder / 'hf'), PYTHONIOENCODING='utf-8', PYTHONUTF8='1',
               HF_HUB_DISABLE_TELEMETRY='1', PYTHONDONTWRITEBYTECODE='1')
    return env


def _bundled_vulkan():
    """The Vulkan build the desktop app carries (VULKAN_BUNDLE_ENV) when it is the pinned one, its
    digest checked; None otherwise, and the release is downloaded as before."""
    given = os.environ.get(VULKAN_BUNDLE_ENV)
    if not given or not VULKAN_BUILD['sha256']:
        return None
    import hashlib
    digest = hashlib.sha256()
    try:
        with open(given, 'rb') as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b''):
                digest.update(chunk)
    except OSError:
        return None
    return Path(given) if digest.hexdigest() == VULKAN_BUILD['sha256'] else None


def _vulkan_ready(state, say, download_checked):
    """whisper.cpp's Vulkan server and its model in place; False when the build cannot be had."""
    exe = server_exe(state)
    if not exe.is_file():
        if not VULKAN_BUILD['sha256']:
            say('Vulkan derlemesi bu sürümde henüz yayımlanmadı.')
            return False
        bundled = _bundled_vulkan()
        say('whisper.cpp (Vulkan) uygulamayla gelen paketten kuruluyor…' if bundled else 'whisper.cpp (Vulkan) indiriliyor…')
        archive = ses_dir(state) / 'whisper-vulkan.zip'
        try:
            if bundled:
                archive.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(bundled, archive)
            else:
                download_checked(VULKAN_BUILD['url'], archive, VULKAN_BUILD['sha256'], say)
            _unpack(archive, exe.parent)  # the same guarded unpack: nothing outside the folder
        except Exception as exc:
            say('whisper.cpp (Vulkan) indirilemedi: ' + str(exc)[:200])
            return False
        finally:
            archive.unlink(missing_ok=True)
        if not exe.is_file():
            return False
    model = ggml_model(state)
    if not ggml_whole(state):
        say('whisper.cpp modeli indiriliyor (yaklaşık 870 MB)…')
        download_checked(GGML_MODEL['url'], model, GGML_MODEL['sha256'], say)
    # An earlier version's file goes only now, with the pinned one checked in its place: a fetch that
    # failed left the voice writing with it. One the running server still holds stays to the next `kur`.
    for name in GGML_EARLIER:
        with contextlib.suppress(OSError):
            (model.parent / name).unlink()
    return True


@contextlib.contextmanager
def relayed_progress(path, say, every=1.0):
    """While the helper fetches a model, how far it has come said as a step ("  %40 (210 / 484 MB)"),
    from the file it writes (PROGRESS_FILE): a first download was minutes of one unchanging line."""
    stop = threading.Event()

    def watch():
        told = None
        while not stop.wait(every):
            try:
                said = json.loads(Path(path).read_text(encoding='utf-8'))
                done, total = int(said['mb']), int(said['toplam'])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            percent = min(100, done * 100 // total) if total > 0 else 0
            if percent != told:
                told = percent
                say('  %%%d (%d / %d MB)' % (percent, done, total))
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(every * 2)


# A model download that has stopped coming: nothing new in Hugging Face's folder for this long while
# the helper says it downloads (PROGRESS_FILE, written every second with the moment and its pid).
# Its only limit was two hours a try, three tries: a connection that hung without closing left
# `kur` at one percentage for hours, and nobody was told (the review of 1.0.61). The helper is
# ended and asked again, from where the download stopped; a load that is not a download (a card's
# pipelines being built) writes no progress and is never taken for one.
STALL_SN = 150.0
STALL_EVERY_SN = 5.0
PROGRESS_FRESH_SN = 15.0


class DownloadStalled(RuntimeError):
    """The model's download stopped coming, each time it was asked again (stall_watch)."""


def _tree_newest(folder):
    """When a folder's most lately written file was written; 0 where there is none."""
    newest = 0.0
    try:
        for one in Path(folder).rglob('*'):
            try:
                if one.is_file() and not one.is_symlink():
                    newest = max(newest, one.stat().st_mtime)
            except OSError:
                continue
    except OSError:
        pass
    return newest


def _tree_bytes(folder):
    """What a folder's files weigh together; 0 where there is none."""
    total = 0
    try:
        for one in Path(folder).rglob('*'):
            try:
                if one.is_file() and not one.is_symlink():
                    total += one.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


def _stop_process(pid):
    """A process ended by its number (Windows: TerminateProcess); one already gone is no error."""
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass


@contextlib.contextmanager
def stall_watch(progress, folder, clock=None):
    """While the helper fetches a model, a download that stopped coming is ended (STALL_SN): the
    helper says every second that it downloads (`at` in PROGRESS_FILE) and who it is (`pid`), and
    what has come is weighed here (`folder`, Hugging Face's own). Yields a list, empty until the
    helper was ended for it."""
    import time
    clock = clock or time.time
    stop, stalled = threading.Event(), []

    def watch():
        most, written, since = -1, 0.0, clock()
        while not stop.wait(STALL_EVERY_SN):
            moment = clock()
            try:
                said = json.loads(Path(progress).read_text(encoding='utf-8'))
                pid, at = said.get('pid'), said.get('at')
            except FileNotFoundError:
                pid = at = None  # nothing is being downloaded
            except (OSError, ValueError, AttributeError):
                continue  # read as it was being written, or held for a moment: the next look reads it
            numbers = all(isinstance(one, (int, float)) and not isinstance(one, bool) for one in (pid, at))
            size = _tree_bytes(folder) if numbers and abs(moment - at) <= PROGRESS_FRESH_SN else None
            # A file being written counts as coming too: a downloader that sets the whole size aside first adds
            # no byte while it fills it (R2N-7).
            last = _tree_newest(folder) if size is not None else 0.0
            if size is None or size > most or last > written:
                most, written, since = (-1 if size is None else size), last, moment  # no download now, or one that comes
            elif moment - since >= STALL_SN:
                stalled.append(True)
                _stop_process(int(pid))
                return
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    try:
        yield stalled
    finally:
        stop.set()
        thread.join(STALL_EVERY_SN * 2)


# A card that took longer than this for a second of sound, its pipelines already built (`--indir`
# measures it), writes slower than the processor's quick model does: a Radeon inside a laptop's
# processor (Vega, 610M), an NVIDIA MX250. `kur` sets up the processor there instead.
SLOW_CARD_SN = 2.0
SETUP_LOG = 'kurulum.log'
ENGINE_NAMES = {'cuda': 'NVIDIA ekran kartı (CUDA)', 'vulkan': 'AMD/Intel ekran kartı (Vulkan, whisper.cpp)', 'islemci': 'işlemci'}


def physical_cores(run=subprocess.run):
    """The processor's cores (not its threads), as Windows knows them; None where it cannot say."""
    if os.name != 'nt':
        return None
    try:
        done = _run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                     '(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum'], timeout=30, run=run)
        cores = int((done.stdout or '').strip().splitlines()[-1]) if done.returncode == 0 else 0
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None
    return cores if cores > 0 else None


def cpu_threads(state=None):
    """How many threads Whisper writes with on the processor: one a core, at most 8. The cores as
    `kur` found them (kurulum.json); else the logical processors, halved only past four: halving
    them gave a 2-core Celeron, which has no second thread a core, one thread and twice the wait."""
    cores = None
    if state is not None:
        try:
            cores = json.loads((ses_dir(state) / MARKER).read_text(encoding='utf-8')).get('cekirdek')
        except (OSError, ValueError, AttributeError):
            cores = None
    if isinstance(cores, bool) or not isinstance(cores, int) or cores < 1:
        count = os.cpu_count() or 4
        cores = count if count <= 4 else count // 2
    return max(1, min(8, cores))


def _venv_works(state, run=subprocess.run):
    """Whether the voice environment is whole: its Python starts and has pip. A venv whose ensurepip
    failed or timed out, one half deleted while its helper ran, or one whose base Python was
    uninstalled still has its python.exe, and every `kur` after it failed at pip."""
    python = venv_python(state)
    if not python.is_file():
        return False
    try:
        return _run([str(python), '-m', 'pip', '--version'], timeout=120, run=run).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


PIP_DOWNLOAD = re.compile(r'^\s*Downloading\s+(\S+)\s+\(([^)]*)\)')
PIP_INSTALLING = re.compile(r'^\s*Installing collected packages:\s*(.+)')


def pip_step(line):
    """A line of pip's as a step a person reads ("  İniyor: numpy-2.1.0-….whl (12.6 MB)"); None for
    one that says nothing new to them."""
    got = PIP_DOWNLOAD.match(line)
    if got:
        name = got.group(1).rsplit('/', 1)[-1]
        return None if name.endswith('.metadata') else '  İniyor: %s (%s)' % (name, got.group(2))
    got = PIP_INSTALLING.match(line)
    if got:
        names = got.group(1).strip()
        return '  Kuruluyor: ' + (names[:120] + '…' if len(names) > 120 else names)
    return None


def _streamed(command, say, timeout, popen=subprocess.Popen):
    """A long command (pip) whose lines are said as steps while it runs (pip_step): about 1.1 GB of
    CUDA's wheels were minutes of one unchanging line. (Its return code, its last lines) once it
    ends; past `timeout` seconds in all it is stopped (TimeoutExpired)."""
    proc = popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                 encoding='utf-8', errors='replace', env=dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1'),
                 creationflags=NO_WINDOW)
    kept = collections.deque(maxlen=400)

    def read():
        for line in proc.stdout:
            kept.append(line)
            step = pip_step(line)
            if step:
                say(step)
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        code = proc.wait(timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise
    finally:
        reader.join(10)
    return code, ''.join(kept)


# What the packages and the environment take besides the model (CUDA's wheels are the most, ~1.1 GB).
SETUP_SPARE_GB = 1.5


def _disk_enough(state, engine, config, usage=None):
    """A first install that cannot fit stops before it starts, not after 1-3 GB of downloads with
    "no space left on device" (2026-11-05). Not on a later `kur`, nor on one after a first that
    broke off (its environment is there: kurulum.json is taken back when a first install fails):
    the packages and part of the model are on the disk already, and the estimate would turn away one
    that fits. On a Vulkan card the processor's estimate: the card's own model is smaller than
    download_size counts it, and the processor is where a card that fails goes."""
    folder = ses_dir(state)
    if (folder / MARKER).exists() or venv_python(state).exists():
        return
    need = float(download_size('islemci' if engine == 'vulkan' else engine, config).replace(',', '.')) + SETUP_SPARE_GB
    try:
        free = (usage or shutil.disk_usage)(folder).free / 1e9
    except OSError:
        return  # unknown: the install says it if it really runs out
    if free < need:
        raise OSError(28, 'No space left on device: %.1f GB boş, ses için yaklaşık %.1f GB gerekir' % (free, need))


FETCH_TRIES = 3  # the model's download, asked again when the network broke off (Hugging Face resumes its own part)
LAST_TRY_ENV = 'BEYIN_SES_SON_DENEME'  # told to the helper on the last: a card's cut download goes to the processor then
# A connection that broke off mid-download, not one that was never there: with no network at all
# (LocalEntryNotFoundError) the install goes on at once to what it can do without (a card that works).
# requests/urllib3's words and httpx's (huggingface_hub 1.x and later: "The read operation timed out",
# "peer closed connection without sending complete message body"), and Windows' socket codes, whose
# text is in the system's language ([WinError 10054]).
CUT_WORDS = ('read timed out', 'read operation timed out', 'readtimeout', 'readerror', 'remoteprotocolerror',
             'peer closed connection', 'connection reset', 'connection aborted', 'connection broken', 'incompleteread',
             'remotedisconnected', 'chunkedencodingerror', 'winerror 10054', 'errno 104', 'bağlantı dosya bitmeden kapandı')


def _remove_models(folder, named):
    """The Whisper models `named` says would not open (Hugging Face's `models--…` folders, as the helper's
    error names their path), deleted from this install's own folder: whether any was. A model not named is
    left - the other engine's, whole, or one half fetched that goes on from where it was - and so is
    everything else of the folder (the third look, U3-1)."""
    removed = False
    hub = Path(folder) / 'hf' / 'hub'
    for name in sorted(set(re.findall(r'models--[A-Za-z0-9._-]+', named))):
        one = hub / name
        try:
            there = one.is_dir() and not one.is_symlink()
        except OSError:
            continue
        if there:
            shutil.rmtree(one, ignore_errors=True)
            removed = removed or not one.exists()
    return removed


def _trial_load(state, marker, say, run, previous, pause=None):
    """The helper loads the model once on the engine `marker` names, so the install fetches it, not
    the first word: (what it loaded, how long a second of sound took on a card, or None). Failed,
    the marker is put back as it was: a working install stays working."""
    folder = ses_dir(state)
    # The helper reads its engine from the marker, so it is written first; until the install ends
    # it says it has not (`tamam`: _marker_says_done), unless a finished install was there before:
    # that one is still set up while this one runs, as it is again if this one fails.
    unfinished = previous is None or not _marker_says_done(previous)
    (folder / MARKER).write_text(json.dumps(dict(marker, tamam=False) if unfinished else marker, ensure_ascii=False) + '\n',
                                 encoding='utf-8')
    say('Whisper modeli hazırlanıyor' + (' (ilk seferde yaklaşık %s GB iner)…' % download_size(marker['motor'], load_config(state))
                                         if marker['motor'] != 'vulkan' else '…'))
    import time

    def fetch():
        for attempt in range(FETCH_TRIES):
            env = dict(worker_env(state), **({LAST_TRY_ENV: '1'} if attempt == FETCH_TRIES - 1 else {}))
            (folder / PROGRESS_FILE).unlink(missing_ok=True)  # a helper that was ended left its last word behind
            with relayed_progress(folder / PROGRESS_FILE, say), stall_watch(folder / PROGRESS_FILE, folder / 'hf') as stalled:
                done = run(worker_command(state, '--indir'), capture_output=True, text=True, encoding='utf-8', errors='replace',
                           timeout=7200, env=env, creationflags=NO_WINDOW)
            output = (done.stderr or done.stdout or '').strip()
            # A dropped connection over 0.5-1.6 GB asked the person to start the whole `kur` again (2026-11-05).
            cut = bool(stalled) or any(word in output.lower() for word in CUT_WORDS)
            if not done.returncode or attempt == FETCH_TRIES - 1 or not cut:
                break
            say(('  İndirme %d saniyedir ilerlemiyor; kaldığı yerden yeniden deneniyor (%d/%d)…' % (STALL_SN, attempt + 2, FETCH_TRIES))
                if stalled else
                '  Bağlantı koptu; model indirmesi kaldığı yerden yeniden deneniyor (%d/%d)…' % (attempt + 2, FETCH_TRIES))
            (pause or time.sleep)(10 * (attempt + 1))
        return done, stalled, output
    try:
        done, stalled, output = fetch()
        # A model on the disk that will not open (a file damaged, or cut short and taken for whole) failed the
        # same way at every `kur`: the advice was "set it up again", and setting up again took the damaged file
        # for the model (R2N-6). Taken away once, and fetched again.
        # Not a download that was cut: the address being fetched ends in model.bin too, and what had come of it
        # is gone on with at the next `kur`, not deleted. Only what the error ends with is read, and only the
        # model it names is taken away.
        low, end = output.lower(), output[-1500:]
        dropped = stalled or any(word in low for word in CUT_WORDS + NETWORK_WORDS)
        wont_open = any(word in end.lower() for word in BROKEN_WORDS if word != 'model.bin')
        if done.returncode and not dropped and wont_open and _remove_models(folder, end):
            say('  Diskteki ses modeli bozuk görünüyor; siliniyor ve yeniden indiriliyor…')
            done, stalled, output = fetch()
        if done.returncode and stalled:
            raise DownloadStalled('Whisper modelinin indirmesi %d denemede de takıldı: ' % FETCH_TRIES + output[-2000:])
        if done.returncode:
            raise RuntimeError('Whisper modeli hazırlanamadı: ' + output[-4000:])
    except Exception:
        if previous is None:
            (folder / MARKER).unlink(missing_ok=True)
        else:
            (folder / MARKER).write_text(previous, encoding='utf-8')
        raise
    lines = (done.stdout or '').strip().splitlines()
    seconds = None
    for line in lines[:-1]:
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if isinstance(said, dict) and isinstance(said.get('sure_sn'), (int, float)) and not isinstance(said['sure_sn'], bool):
            seconds = float(said['sure_sn'])
        if isinstance(said, dict) and said.get('dogrulayici') == 'yok':
            say('Uyarı: "Hey Pyn"i doğrulayan küçük model (%s) indirilemedi; şimdilik yazı modeli doğrulayacak, uyandırma '
                'işlemcide yavaş olabilir. İnternet düzelince sesli yazmayı yeniden kur.' % CHECK_MODEL)
    return (lines[-1] if lines else ''), seconds


# Where `kur` downloads from: pip's packages, the Whisper models, the wake phrase's small model.
PIP_HOSTS = ('pypi.org', 'files.pythonhosted.org')
MODEL_HOST = 'huggingface.co'
VOSK_HOST = 'alphacephei.com'
REACH_SN = 6.0
REACH_WAIT_SN = 30.0


class Unreachable(RuntimeError):
    """Addresses `kur` needs that could not be reached before it began (`hosts`)."""

    def __init__(self, hosts):
        self.hosts = list(hosts)
        super().__init__('ulaşılamayan adresler: ' + ', '.join(self.hosts))


def _reaches(host, timeout=None):
    """Whether an address answers over HTTPS, asked the way the downloads are (the system's proxy
    and certificates): any answer, a refusal too, is one. No name found, no connection in a few
    seconds, a certificate that is not the address's own (a guest network's sign-in page) is not."""
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen
    try:
        with urlopen(Request('https://%s/' % host, method='HEAD'), timeout=timeout or REACH_SN):
            return True
    except HTTPError as answer:
        answer.close()
        return True
    except Exception:
        return False


def needed_hosts(folder):
    """The addresses this `kur` will download from: pip's always (it looks for newer packages each
    time), the wake model's until it is unpacked, Hugging Face's until a model of its is on disk."""
    hosts = list(PIP_HOSTS)
    try:
        fetched = any((Path(folder) / 'hf' / 'hub').glob('models--*'))
    except OSError:
        fetched = False
    if not fetched:
        hosts.append(MODEL_HOST)
    if not (Path(folder) / VOSK_DIR).is_dir():
        hosts.append(VOSK_HOST)
    return hosts


def unreachable_hosts(hosts):
    """Those of the addresses that do not answer, asked at once, each for a few seconds (_reaches)."""
    answers = {}

    def ask(host):
        try:
            answers[host] = bool(_reaches(host))
        except Exception:
            answers[host] = False
    threads = [threading.Thread(target=ask, args=(host,), daemon=True) for host in hosts]
    for thread in threads:
        thread.start()
    # Each try of an address takes up to REACH_SN, and a name may have several (an IPv6 one that does not answer,
    # then its IPv4): waited for long enough that an address slow to answer is not said away (R2N-1).
    import time
    ends = time.time() + REACH_WAIT_SN
    for thread in threads:
        thread.join(max(0.0, ends - time.time()))
    return [host for host in hosts if not answers.get(host)]


def install(state, say=print, run=subprocess.run, download=_download, which=shutil.which, download_checked=_download_checked,
            system=None, popen=subprocess.Popen):
    """Build the environment, install the packages, fetch the models. Each step says what it does."""
    plan = install_plan(state, which, run, system)
    folder = ses_dir(state)
    folder.mkdir(parents=True, exist_ok=True)
    say('Python: ' + plan['python'])
    say('Motor: ' + ENGINE_NAMES[plan['motor']])
    _disk_enough(state, plan['motor'], load_config(state))  # before anything is downloaded, the Vulkan build too
    # A network that keeps one of the addresses away (a company's, a guest network before its sign-in
    # page) was found out only after pip's minutes, or after 40 MB of the wake model: asked first.
    say('İnternet bağlantısı denetleniyor…')
    away = unreachable_hosts(needed_hosts(folder))
    # What the install itself downloads (the models) and cannot reach, it cannot fetch: asked once more, then
    # said and stopped before pip's minutes. pip's own addresses are only said: pip may be set to a company's
    # index, or have what it needs already, and an install that would have worked was stopped (R2N-1).
    direct = [host for host in away if host not in PIP_HOSTS]
    if direct:
        direct = unreachable_hosts(direct)
        if direct:
            raise Unreachable(direct)
    slow = [host for host in away if host in PIP_HOSTS]
    if slow:
        say('%s şu an cevap vermiyor; kurulum yine de deneniyor (paketler başka bir adresten ya da diskten gelebilir).' % ', '.join(slow))
    if plan['motor'] == 'vulkan' and not _vulkan_ready(state, say, download_checked):
        say('İşlemciye geçiliyor.')
        plan.update(motor='islemci', paketler=packages_for('islemci'), ekran_karti=False)
    if not _venv_works(state, run):
        say('Sanal ortam kuruluyor…')
        # --clear: a broken one left from before is built anew, not reused.
        done = _run([plan['python'], '-m', 'venv', '--clear', str(folder / 'venv')], timeout=600, run=run)
        if done.returncode:
            raise RuntimeError('Sanal ortam kurulamadı: ' + (done.stderr or done.stdout).strip()[-4000:])
    say('Paketler yükleniyor (ilk kurulumda birkaç dakika sürer): ' + ', '.join(plan['paketler']))
    code, output = _streamed([str(venv_python(state)), '-m', 'pip', 'install', '--disable-pip-version-check', '--progress-bar', 'off',
                              '--upgrade', *plan['paketler']], say, 3600, popen)
    if code:
        raise RuntimeError('Paketler yüklenemedi: ' + output.strip()[-4000:])
    if not (folder / VOSK_DIR).is_dir():
        say('Uyandırma modeli indiriliyor (yaklaşık 40 MB)…')
        archive = download(VOSK_MODEL_URL, folder / 'vosk.zip', say=say)
        try:
            _unpack(archive, folder / VOSK_DIR)
        finally:
            Path(archive).unlink(missing_ok=True)
    if not (folder / CONFIG).is_file():
        save_config(state, load_config(state))
    marker = {'schema': 1, 'python': plan['python'], 'motor': plan['motor'], 'ekran_karti': plan['ekran_karti']}
    cores = physical_cores(run)
    if cores:
        marker['cekirdek'] = cores
    try:
        previous = (folder / MARKER).read_text(encoding='utf-8')  # a working install stays working if this one fails
    except OSError:
        previous = None
    model, seconds = _trial_load(state, marker, say, run, previous)
    # A card that would not start, or one slower than the processor's quick model, is not kept: the
    # processor writes, with its quick model and the wake phrase's own small checker. Not when the
    # engine was chosen by hand (`ses ayar --motor`).
    if plan['ekran_karti'] and load_config(state).get('motor') not in ENGINES and (
            '(işlemci' in model or (seconds is not None and seconds > SLOW_CARD_SN)):
        say(('Ekran kartı açılamadı' if '(işlemci' in model else
             'Ekran kartı bu bilgisayarda işlemciden yavaş kaldı (%.1f sn)' % seconds).replace('.', ',') + '; işlemciye geçiliyor.')
        card = (dict(plan), dict(marker), model)
        plan.update(motor='islemci', paketler=packages_for('islemci'), ekran_karti=False)
        marker.update(motor='islemci', ekran_karti=False)
        try:
            model, _seconds = _trial_load(state, marker, say, run, previous)
        except Exception:
            if '(işlemci' in card[2]:
                raise
            # A slow card that works is better than none: the processor's models could not be
            # had (no network for them), and the card stays.
            say('İşlemcinin modeli hazırlanamadı; ekran kartı kalıyor.')
            plan, marker, model = card
    marker['model'] = model
    (folder / MARKER).write_text(json.dumps(marker, ensure_ascii=False) + '\n', encoding='utf-8')
    return {'status': 'kuruldu', 'klasor': str(folder), 'motor': plan['motor'], 'ekran_karti': plan['ekran_karti'], 'model': model}


class SetupError(RuntimeError):
    """`kur` that did not finish, said in one sentence for a person. `code` names the trouble for
    the desktop app (voice_network, voice_disk_full, voice_failed); what happened in full is in
    kurulum.log in the voice folder."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# How pip, Hugging Face and urllib say the network was not there or broke off, in the output that
# reaches the install only as text; and how a full disk is said.
NETWORK_WORDS = (
    'failed to establish a new connection', 'max retries exceeded', 'retrying (retry(', 'read timed out', 'connecttimeout',
    'connection timed out', 'getaddrinfo failed', 'temporary failure in name resolution', 'name or service not known',
    'nodename nor servname', 'proxyerror', 'sslerror', 'certificate verify failed', 'connectionerror', 'connection reset',
    'connection aborted', 'connection broken', 'remotedisconnected', 'incompleteread', 'urlopen error',
    'localentrynotfounderror', 'cannot find an appropriate cached snapshot', 'network is unreachable', "couldn't connect",
    'could not fetch url', 'bağlantı dosya bitmeden kapandı',
)
DISK_WORDS = ('no space left on device', 'errno 28', 'winerror 112', 'not enough space on the disk', 'yeterli boş alan yok',
              'disk is full')


def setup_error(exc, state, what='Sesle yazma', need='3 GB', hosts=None, kind='voice'):
    """A failed `kur` as one sentence for a person (SetupError): pip's, urllib's or Hugging Face's
    English, raw, was all the settings page showed. The whole of it goes to kurulum.log. `what` is
    what was being set up (`dogal-ses kur`'s is Pyn's voice), `need` the room it takes, `hosts` the
    addresses it downloads from and `kind` what its codes begin with."""
    import time
    import traceback
    folder = ses_dir(state)
    log = folder / SETUP_LOG
    detail = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    failed = what + ' kurulamadı: '
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(log, 'a', encoding='utf-8') as out:
            out.write(time.strftime('%Y-%m-%d %H:%M:%S') + ' %s yarım kaldı\n' % ('ses kur' if what == 'Sesle yazma' else what)
                      + detail + '\n')
    except OSError:
        pass
    text = detail.lower()
    if (isinstance(exc, OSError) and (exc.errno == 28 or getattr(exc, 'winerror', None) in (39, 112))) or \
            any(word in text for word in DISK_WORDS):
        return SetupError(failed + 'diskte yer kalmadı (%s; ses için yaklaşık %s gerekir); yer açıp yeniden dene.'
                          % (folder, need), kind + '_disk_full')
    if isinstance(exc, PermissionError) and 'antivirüs' in str(exc):
        # _replace_retrying's own sentence: said as it is, not as "beklenmeyen bir hata (PermissionError)".
        return SetupError(failed + str(exc), kind + '_failed')
    if isinstance(exc, Unreachable):
        return SetupError(failed + '%s %s ulaşılamıyor; internet bağlantını denetle, şirket ya da misafir '
                          'ağındaysan bu %s izin verilmesi gerekir (proxy ya da güvenlik sertifikası engelliyor olabilir).'
                          % (', '.join(exc.hosts), 'adresine' if len(exc.hosts) == 1 else 'adreslerine',
                             'adrese' if len(exc.hosts) == 1 else 'adreslere'), kind + '_network')
    if isinstance(exc, DownloadRefused):
        return SetupError(failed + '%s adresinden indirilemedi, %s; ağın bu adresi engelliyor ya da değiştiriyor '
                          'olabilir (şirket ağı, misafir ağının giriş sayfası), başka bir ağda yeniden dene.'
                          % (exc.host, exc.why), kind + '_network')
    if isinstance(exc, DownloadStalled):
        return SetupError(failed + 'model indirmesi takıldı (%d saniye boyunca hiç veri gelmedi); bağlantını '
                          'kontrol edip yeniden dene (inenler korunur), şirket ağındaysan %s engelli olabilir.'
                          % (STALL_SN, MODEL_HOST), kind + '_network')
    timed_out = isinstance(exc, subprocess.TimeoutExpired)
    building = timed_out and 'venv' in [str(part) for part in (exc.cmd or [])]
    if not building and (timed_out or network_error(exc) or any(word in text for word in NETWORK_WORDS)):
        hosts = list(hosts or (*PIP_HOSTS, MODEL_HOST, VOSK_HOST))
        return SetupError(failed + 'indirirken internete bağlanılamadı ya da bağlantı koptu; bağlantını denetleyip '
                          'yeniden dene (inenler korunur), şirket ağındaysan %s ve %s adreslerine izin, proxy ayarı ya da '
                          'şirketin güvenlik sertifikası gerekebilir.' % (', '.join(hosts[:-1]), hosts[-1]),
                          kind + '_network')
    first = (str(exc).strip().splitlines() or [''])[0]
    if 'no matching distribution' in text:
        why = 'bu bilgisayardaki Python için ses paketleri bulunamadı (Python 3.10-3.13 gerekir)'
    elif building:
        why = 'sanal ortamın kurulması çok uzun sürdü'
    elif isinstance(exc, RuntimeError) and ': ' in first:
        why = first.split(': ', 1)[0]
    elif isinstance(exc, ValueError) and first:
        why = first[:200]
    else:
        why = 'beklenmeyen bir hata (%s)' % type(exc).__name__
    if not why.startswith('Whisper'):
        why = tr_lower(why[:1]) + why[1:]
    return SetupError(failed + '%s; ayrıntılar %s dosyasında.' % (why, log), kind + '_failed')


# How a model that does not fit in memory is said (CTranslate2, onnxruntime, Windows), and one whose
# file on disk is cut or not a model (CTranslate2's own words, Vosk's).
MEMORY_WORDS = ('out of memory', 'bad_alloc', 'bad allocation', 'memoryerror', 'cannot allocate memory', 'failed to allocate',
                'not enough memory', 'winerror 8]', 'winerror 1455]', 'paging file is too small')
BROKEN_WORDS = ('is incomplete', 'unable to open file', 'unsupported model binary version', 'invalid model', 'corrupt',
                'unexpected end of file', 'failed to create a model', 'invalid file', 'bad magic', 'model.bin')
# Why the listener's voice model did not load, as the helper names it (`tur` of its 'hata') and the
# desktop app knows it (services/tray.ts), and each as a sentence that says what to do.
LOAD_TROUBLE = {
    'ag': ('Ses modeli indirilemedi: internete bağlanılamadı; bağlantını denetle, şirket ağındaysan %s engelli olabilir.'
           % MODEL_HOST),
    'disk': 'Ses modeli açılamadı: diskte yer kalmadı; biraz yer aç.',
    'bellek': 'Ses modeli için bellek yetmedi; açık programlardan birkaçını kapat.',
    'bozuk': 'Ses modelinin dosyası eksik ya da bozuk; Ayarlar → Sesle yazma\'dan yeniden kur (kurulum bozuk dosyayı silip yeniden indirir).',
    'bilinmeyen': 'Ses modeli yüklenemedi; ayrıntılar ses klasöründeki %s dosyasında.' % LOG,
}


def load_trouble(exc):
    """(what kind, a sentence for a person) for a model that would not load in the listener's helper:
    the tray's notification showed the exception's own English ("Unable to open file 'model.bin' in
    model …"); that goes to isci.log. Sorted as a failed `kur` is (network_error, NETWORK_WORDS,
    DISK_WORDS), the full disk first: a download that ran out of room speaks of the network too."""
    text = ('%s: %s' % (type(exc).__name__, exc)).lower()
    if (isinstance(exc, OSError) and (exc.errno == 28 or getattr(exc, 'winerror', None) in (39, 112))) or \
            any(word in text for word in DISK_WORDS):
        kind = 'disk'
    elif isinstance(exc, MemoryError) or any(word in text for word in MEMORY_WORDS):
        kind = 'bellek'
    elif network_error(exc) or any(word in text for word in NETWORK_WORDS + CUT_WORDS):
        kind = 'ag'
    elif any(word in text for word in BROKEN_WORDS):
        kind = 'bozuk'
    else:
        kind = 'bilinmeyen'
    return kind, LOAD_TROUBLE[kind]


def reads_files(state):
    """Whether the voice environment can open a recorded file (a Telegram voice note): PyAV in it, which
    faster-whisper brings and whisper.cpp's environment has only from 1.0.26 on (`kur` again adds it)."""
    venv = ses_dir(state) / 'venv'
    for site in (venv / 'Lib' / 'site-packages',) + tuple((venv / 'lib').glob('python3*/site-packages')):
        if (site / 'av' / '__init__.py').is_file():
            return True
    return shutil.which('ffmpeg') is not None


def status(state):
    marker = {}
    try:
        marker = json.loads((ses_dir(state) / MARKER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    config = load_config(state)
    engine = engine_in_use(state, config)
    # On the processor, the model chosen now (`--islemci-modeli`), not the one `kur` first set up.
    model = (config.get('cpu_model') or DEFAULTS['cpu_model']) + ' (işlemci)' if engine == 'islemci' and installed(state) else marker.get('model')
    return {'kurulu': installed(state), 'acik': bool(config['acik']), 'uyandirma': bool(config['uyandirma']),
            'uyandirma_sozu': config['uyandirma_sozu'], 'otomatik_dinle': bool(config['otomatik_dinle']),
            'model': model, 'ekran_karti': marker.get('ekran_karti'),
            'motor': engine, 'klasor': str(ses_dir(state)),
            'islemci_modeli': config.get('cpu_model') or DEFAULTS['cpu_model'],
            'komutlar': config['komutlar'], 'adla_kaydet': list(config.get('adla_kaydet') or []),
            'dosya_okur': installed(state) and reads_files(state),
            # The desktop app's voice call (`sohbet`): an engine before it does not say, and is not asked for one.
            'sohbet': True,
            # Pyn's own voice in that call (`dogal-ses kur`): an engine before it does not say either.
            'dogal_ses': natural_status(state, config),
            # A meeting written down (`toplanti`): an engine before it does not say either.
            'toplanti': True,
            # The settings' "Sesi dene" (`deneme`), and when "Hey Pyn" was learnt from the person's own voice.
            'deneme': True, 'ogretildi': taught(state),
            # The card writes with an earlier version's larger model file: `kur` again fetches the lighter one.
            'eski_model': engine == 'vulkan' and installed(state) and ggml_earlier(state)}


def taught(state):
    """When the person's own "Hey Pyn" was learnt (HEY_OWN), in the epoch's seconds; None where it was not."""
    try:
        at = json.loads((ses_dir(state) / HEY_OWN).read_text(encoding='utf-8')).get('at')
        return at if isinstance(at, (int, float)) and not isinstance(at, bool) else None
    except (OSError, ValueError, AttributeError):
        return None


def uninstall(state):
    """The environment and both models, all in the voice folder, go; the vault is not touched. What
    could not be deleted (a file still in use) is said, never called gone: a half-deleted venv was
    taken as installed by the next `kur`, whose pip then failed for good."""
    folder = ses_dir(state)
    existed = folder.exists()
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        left = sorted(str(path.relative_to(folder)) for path in folder.rglob('*') if path.is_file())
        return {'status': 'yarim', 'klasor': str(folder), 'kalan': left[:10]}
    return {'status': 'kaldirildi' if existed else 'zaten-yok', 'klasor': str(folder)}


# ------------------------------------------------------------ Pyn's voice --
def natural_dir(state):
    """Pyn's voice and the record of its install, in the voice folder (PYN_DIR)."""
    return ses_dir(state) / PYN_DIR


def voice_file(state, name):
    """One of the voice's files (PYN_FILES), flat in its folder."""
    return natural_dir(state) / name.rsplit('/', 1)[-1]


def natural_languages(state):
    """The languages Pyn speaks with its own voice: both once `dogal-ses kur` finished and its files
    are there. None where sesle yazma itself is not set up: the call cannot start without it."""
    if not installed(state):
        return []
    try:
        marker = json.loads((natural_dir(state) / MARKER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    if not isinstance(marker, dict) or marker.get('tamam') is not True:
        return []
    return list(PYN_LANGUAGES) if all(voice_file(state, name).is_file() for name in PYN_FILES) else []


def pyn_voice(config):
    """The voice chosen for Pyn (`ses ayar --pyn-sesi`); the first where the setting names none there is."""
    chosen = config.get('pyn_sesi')
    return chosen if chosen in PYN_VOICES else DEFAULTS['pyn_sesi']


def natural_status(state, config=None):
    """Pyn's voice as the settings page shows it: installed or not, in which languages, which voice, and
    whose it is with what license, so that is said before anything is downloaded."""
    spoken = natural_languages(state)
    return {'kurulu': bool(spoken), 'diller': spoken, 'indirme_mb': NATURAL_DOWNLOAD_MB, **PYN_ABOUT,
            'ses': pyn_voice(load_config(state) if config is None else config), 'sesler': list(PYN_VOICES)}


def _natural_disk_enough(state, usage=None):
    """Not started where it cannot fit: what it downloads and what pip and onnxruntime unpack."""
    need = NATURAL_DOWNLOAD_MB / 1000 + NATURAL_SPARE_GB
    try:
        free = (usage or shutil.disk_usage)(ses_dir(state)).free / 1e9
    except OSError:
        return
    if free < need:
        raise OSError(28, 'No space left on device: %.1f GB boş, Pyn\'in sesi için yaklaşık %.1f GB gerekir' % (free, need))


def _whole(path, digest):
    """Whether a voice's file is there as it is pinned: a whole one is not downloaded again."""
    try:
        return Path(path).is_file() and _sha256(path) == digest
    except OSError:
        return False


def trial_voices(state, run=subprocess.run):
    """The helper loads the voice and says a sentence in each language, so one that cannot speak here
    (a package that does not start on this Windows) is found at the install, not in a call: what each
    took, [{"dil", "sure_sn", "ses_sn"}]."""
    done = run(worker_command(state, '--konus-dene'), capture_output=True, text=True, encoding='utf-8', errors='replace',
               timeout=600, env=worker_env(state), creationflags=NO_WINDOW)
    if done.returncode:
        raise RuntimeError('Ses açılamadı: ' + (done.stderr or done.stdout or '').strip()[-4000:])
    said = []
    for line in (done.stdout or '').splitlines():
        try:
            one = json.loads(line)
        except ValueError:
            continue
        if isinstance(one, dict) and one.get('dil') in PYN_LANGUAGES:
            said.append(one)
    return said


def install_natural(state, say=print, run=subprocess.run, popen=subprocess.Popen, download_checked=_download_checked,
                    usage=None):
    """`dogal-ses kur`: onnxruntime into the voice environment, the voice's files beside it, a sentence
    tried in each language. Done again it keeps what is there: pip finds onnxruntime installed, a file
    that is whole is not fetched again. A voice already working keeps working if this one fails: the
    record of the install (kurulum.json in the voice's folder) is written last, and a file is replaced
    only by a whole one."""
    if not installed(state):
        raise RuntimeError('Önce sesle yazma kurulmalı: Ayarlar → Sesle yazma')
    folder = natural_dir(state)
    folder.mkdir(parents=True, exist_ok=True)
    _natural_disk_enough(state, usage)
    wanted = [name for name in PYN_FILES if not _whole(voice_file(state, name), PYN_FILES[name][1])]
    say('İnternet bağlantısı denetleniyor…')
    away = unreachable_hosts(list(PIP_HOSTS) + ([MODEL_HOST] if wanted else []))
    if MODEL_HOST in away and unreachable_hosts([MODEL_HOST]):  # asked once more, as `kur` does
        raise Unreachable([MODEL_HOST])
    slow = [host for host in away if host in PIP_HOSTS]
    if slow:
        say('%s şu an cevap vermiyor; kurulum yine de deneniyor (paketler başka bir adresten ya da diskten gelebilir).' % ', '.join(slow))
    say('Konuşma motoru yükleniyor: ' + PYN_PACKAGE)
    # Not --upgrade: what Whisper's packages need (numpy, onnxruntime) is kept as it is.
    code, output = _streamed([str(venv_python(state)), '-m', 'pip', 'install', '--disable-pip-version-check', '--progress-bar', 'off',
                              PYN_PACKAGE], say, 1800, popen)
    if code:
        raise RuntimeError('Konuşma motoru yüklenemedi: ' + output.strip()[-4000:])
    if wanted:
        say('%s sesi indiriliyor (yaklaşık %d MB)…' % (PYN_ABOUT['ad'], max(1, round(sum(PYN_FILES[name][0] for name in wanted) / 1e6))))
    for name in wanted:
        download_checked(PYN_URL % (PYN_REVISION, name), voice_file(state, name), PYN_FILES[name][1], say=say)
    say('Ses deneniyor…')
    for one in trial_voices(state, run):
        say(('  %s: %.1f saniyelik söz %.2f saniyede hazırlandı' % (one['dil'], float(one.get('ses_sn') or 0),
                                                                    float(one.get('sure_sn') or 0))).replace('.', ','))
    marker = {'schema': 1, 'paket': PYN_PACKAGE, 'revizyon': PYN_REVISION, 'tamam': True}
    (folder / MARKER).write_text(json.dumps(marker, ensure_ascii=False) + '\n', encoding='utf-8')
    _remove_piper(state, run)
    return {'status': 'kuruldu', 'klasor': str(folder), 'diller': list(PYN_LANGUAGES)}


def _remove_piper(state, run=subprocess.run):
    """Piper, Pyn's voice in the app's test builds before this one: its voices and its package."""
    folder = ses_dir(state) / PIPER_DIR
    if not folder.exists():
        return
    if venv_python(state).is_file():
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            _run([str(venv_python(state)), '-m', 'pip', 'uninstall', '--disable-pip-version-check', '-y', 'piper-tts'],
                 timeout=300, run=run)
    shutil.rmtree(folder, ignore_errors=True)


def uninstall_natural(state, run=subprocess.run):
    """`dogal-ses kaldir`: the voice goes; Whisper and its environment stay, onnxruntime too, which
    faster-whisper listens for speech with. What could not be deleted (a call still speaking with the
    voice) is said, as `kaldir` says it."""
    folder = natural_dir(state)
    existed = folder.exists()
    with contextlib.suppress(OSError):
        (folder / MARKER).unlink(missing_ok=True)  # first: a voice left half deleted is not taken for one
    shutil.rmtree(folder, ignore_errors=True)
    _remove_piper(state, run)
    if folder.exists():
        left = sorted(str(path.relative_to(folder)) for path in folder.rglob('*') if path.is_file())
        return {'status': 'yarim', 'klasor': str(folder), 'kalan': left[:10]}
    return {'status': 'kaldirildi' if existed else 'zaten-yok', 'klasor': str(folder)}


def transcribe_file(state, path, run=subprocess.run, timeout=1800):
    """(text, None) for a recorded file written by the helper, or (None, why it could not be).

    The helper starts for this one file and loads the model the dictation uses; it runs beside the
    listener's own helper, never through it.
    """
    if not installed(state):
        return None, 'Sesle yazma kurulu değil (Ayarlar → Sesle yazma).'
    try:
        done = run(worker_command(state, '--dosya', str(path)), capture_output=True, text=True, encoding='utf-8',
                   errors='replace', env=worker_env(state), timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return None, 'Yazıya çevirmek çok uzun sürdü.'
    except OSError as exc:
        return None, 'Ses yardımcısı başlamadı: ' + str(exc)[:200]
    answer = None
    for line in reversed((done.stdout or '').strip().splitlines()):
        try:
            answer = json.loads(line)
        except ValueError:
            continue
        if isinstance(answer, dict):
            break
        answer = None
    if done.returncode or not answer:
        lines = [line.strip() for line in (done.stderr or '').splitlines() if line.strip()]
        return None, (lines[-1] if lines else 'Ses yardımcısı bir hatayla kapandı.')[:300]
    if answer.get('hata'):
        return None, str(answer['hata'])[:300]
    return clean_spoken(str(answer.get('metin') or ''), load_config(state).get('ipucu')), None


def start_call(state, run=subprocess.run, mode='--sohbet'):
    """`sohbet`: the desktop app's voice call. The helper starts in its call mode (`--sohbet`, the
    helper's converse) on this process's own stdin, stdout and stderr: the app writes what its
    microphone hears and reads what was said, a JSON line at a time, and ends the call by closing
    stdin, which ends the helper wherever this process is. Its exit code is this one's. `toplanti`
    starts it the same way in its meeting mode (`--toplanti`, the helper's meet), `deneme` for the
    settings' "Sesi dene" (`--deneme`, its rehearse)."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.flush()
    try:
        done = run(worker_command(state, mode), stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr,
                   env=worker_env(state), creationflags=NO_WINDOW)
    except OSError as exc:
        raise SystemExit('Ses yardımcısı başlamadı: ' + str(exc)[:200]) from None
    return done.returncode


def _startup_shortcut():
    """The Startup shortcut `yakala kur` leaves, which starts the resident listener (Windows)."""
    import beyin_v3_yakala as yakala
    programs, _sendto = yakala._windows_dirs()
    return programs / 'Startup' / yakala.STARTUP_NAME


def _listener_may_restart():
    return os.name == 'nt' and os.environ.get('BEYIN_V3_NO_SPAWN') != '1'


def stop_listener():
    """Yakala's resident listener asked to leave, where it can be started again (its Startup
    shortcut): its voice helper loads models and holds files of the voice folder, which `kur`
    replaces and `kaldir` deletes. Not where no listener may run (tests, CI): the stop event is the
    whole Windows session's."""
    if not _listener_may_restart():
        return False
    try:
        import beyin_v3_yakala as yakala
        return _startup_shortcut().is_file() and yakala.stop_windows_listener()
    except Exception:
        return False


def _key_said_since(moment):
    """What a listener started after `moment` said of its key (dinleyici.json): 'tamam', 'mesgul'
    when another app holds it, None while it has said nothing yet (the one asked to leave wrote
    its last, 'kapali', before; a new one says its key once RegisterHotKey has answered)."""
    try:
        said = json.loads(listener_file().read_text(encoding='utf-8'))
        at = said.get('at')
        if isinstance(at, (int, float)) and not isinstance(at, bool) and at >= moment and said.get('ses') != 'kapali':
            return said.get('kisayol') if said.get('kisayol') in ('tamam', 'mesgul') else None
    except (OSError, ValueError, AttributeError):
        pass
    return None


# How long `kur` waits for the listener it started again: pythonw, Tk and the fonts on a fresh,
# slow laptop with the virus scanner reading each file took longer than yakala's own 8 seconds.
LISTENER_WAIT_SN = 20.0


def restart_listener(state, wait=0.0):
    """Yakala's resident listener started again, so it takes up the voice now (Windows). With
    `wait`, True only once it runs within that many seconds (its lock held and its word on its key
    said since), False as soon as it has left over a key another app holds: `kur` says whether a
    listener runs after it, not only that one was asked to start."""
    if not _listener_may_restart():
        return False
    import time
    try:
        import beyin_v3_yakala as yakala
        startup = _startup_shortcut()
        if not startup.is_file():
            return bool(wait) and bool(yakala.windows_listener_running())
        yakala.stop_windows_listener()
        asked = time.time()
        subprocess.Popen(['explorer.exe', str(startup)], close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait:
            return True
        deadline, taken = time.monotonic() + wait, None
        while time.monotonic() < deadline:
            key, running = _key_said_since(asked), yakala.windows_listener_running()
            if key == 'tamam' and running:
                return True
            if key == 'mesgul':
                # Another app holds the key: a listener that leaves over it is gone in a moment,
                # one that stays without it (for the voice) still runs.
                if not running:
                    return False
                taken = taken or time.monotonic()
                if time.monotonic() - taken >= 2:
                    return True
            time.sleep(0.25)
        return False
    except Exception:
        return False


# --------------------------------------------------------------- helper --
class Worker:
    """The voice helper, started in its environment; commands in, events out, one JSON line each.

    Events are read on a thread into a queue, so a Tk loop takes them when it polls and never
    waits on the pipe. A helper that ends says so with a last event, `bitti`.
    """

    def __init__(self, state, popen=subprocess.Popen, command=None):
        folder = ses_dir(state)
        folder.mkdir(parents=True, exist_ok=True)
        self.events = queue.Queue()
        self._log = open(folder / LOG, 'a', encoding='utf-8')
        args = command or worker_command(state)
        self.proc = popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log, text=True,
                          encoding='utf-8', errors='replace', env=worker_env(state), cwd=str(folder),
                          creationflags=NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and isinstance(event.get('olay'), str):
                self.events.put(event)
        self.events.put({'olay': 'bitti'})

    @property
    def alive(self):
        return self.proc.poll() is None

    def send(self, command, **values):
        if not self.alive:
            return False
        try:
            self.proc.stdin.write(json.dumps(dict(values, komut=command), ensure_ascii=False) + '\n')
            self.proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def take(self):
        """Every event that arrived since the last call."""
        out = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out

    def close(self, wait=3.0):
        self.send('kapat')
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(wait)
        for pipe in (self.proc.stdin, self._log):
            try:
                pipe.close()
            except (OSError, ValueError):
                pass


# ------------------------------------------------------------------ cli --
def human(result, command):
    if command == 'kur':
        return ('Sesle yazma kuruldu (' + (result.get('model') or 'Whisper') + ').\n'
                'Ctrl+Alt+C ile Not al\'ı aç: dinler halde açılır; konuş, bitince "Pyn, kaydet" de.\n'
                '"Pyn, not al" ile açmak için: beyin.py ses ayar --uyandirma ac' +
                ('\nUyarı: Yakala dinleyicisi çalışmıyor; Ctrl+Alt+C ve "Pyn, not al" için: beyin.py yakala kur'
                 if os.name == 'nt' and result.get('dinleyici') is False else ''))
    if command == 'durum':
        if not result['kurulu']:
            return 'Sesle yazma kurulu değil. Kurmak için: beyin.py ses kur'
        return ('Sesle yazma kurulu · ' + ('açık' if result['acik'] else 'kapalı') + ' · model ' + str(result.get('model')) +
                ' · motor ' + {'cuda': 'NVIDIA (CUDA)', 'vulkan': 'Vulkan (whisper.cpp)', 'islemci': 'işlemci'}.get(result.get('motor'), '?') +
                ' · uyandırma ' + ('açık ("' + result['uyandirma_sozu'] + '")' if result['uyandirma'] else 'kapalı'))
    if command == 'kaldir':
        if result['status'] == 'yarim':
            return ('Sesle yazma tam kaldırılamadı: bazı dosyalar kullanımda (' + result['klasor'] + '). '
                    'Bilgisayarı yeniden başlatıp yeniden dene.')
        return 'Sesle yazma kaldırıldı.' if result['status'] == 'kaldirildi' else 'Sesle yazma zaten kurulu değil.'
    if command == 'dogal-ses':
        if result['status'] == 'kuruldu':
            return 'Pyn\'in sesi kuruldu (bu bilgisayarda çalışır): sesli sohbette artık bu sesle konuşur.'
        if result['status'] == 'yarim':
            return ('Pyn\'in sesi tam kaldırılamadı: bazı dosyalar kullanımda (' + result['klasor'] + '). '
                    'Sesli sohbeti kapatıp yeniden dene.')
        return 'Pyn\'in sesi kaldırıldı.' if result['status'] == 'kaldirildi' else 'Pyn\'in sesi zaten kurulu değil.'
    if command == 'ayar':
        return ('Ayar kaydedildi.' + (' Yakala dinleyicisi yeniden başlatıldı.' if result.get('dinleyici') else '') +
                (' Bu motor kurulu değil; kurmak için: beyin.py ses kur' if result.get('kur_gerekli') else ''))
    if command == 'dene':
        return result.get('metin') or '(bir şey duyulmadı)'
    return json.dumps(result, ensure_ascii=False)


def trial_line(event):
    """A line of `ses dene --uyandirma` for a person, from one of the helper's events; None for
    one that says nothing to them."""
    kind = event.get('olay')
    if kind == 'dinliyor':
        return ('%g saniye dinliyorum · %s · Whisper: %s\n"%s" de; birkaç kez, farklı tonlarda dene.'
                % (event.get('sn') or 0, event.get('mikrofon') or 'varsayılan mikrofon', event.get('model') or '?',
                   phrase_label(event.get('soz'))))
    if kind == 'duyulan':
        return '  küçük model: ' + str(event.get('metin') or '')
    if kind == 'karar' and event.get('karar') == 'soz':
        return '  → sözü tam duydu: pencere açılırdı ✓'
    if kind == 'karar' and event.get('karar') == 'bakis':
        return '  → ses: “Hey Pyn” olasılığı %%%d · %s' % (round(100 * (event.get('puan') or 0)),
                                                          'pencere açılırdı ✓' if event.get('uyanir') else 'pencere açılmazdı ✗')
    if kind == 'karar':
        return '  → Whisper: “%s” · %s' % (event.get('whisper') or '', 'pencere açılırdı ✓' if event.get('uyanir')
                                          else 'Pyn\'in adını duymadı, pencere açılmazdı ✗')
    return None


def trial_wake(state, seconds, as_json, popen=subprocess.Popen, say=print):
    """`ses dene --uyandirma`: the helper's wake trial, each thing it hears said as it comes."""
    process = popen(worker_command(state, '--dene-uyandirma', str(seconds)), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding='utf-8', errors='replace', env=worker_env(state), creationflags=NO_WINDOW)
    utf8 = (getattr(sys.stdout, 'encoding', '') or '').lower().replace('-', '') in ('utf8', 'utf8sig')
    decided, other = 0, []
    for line in process.stdout:
        line = line.strip()
        try:
            event = json.loads(line)
        except ValueError:
            event = None
        if not isinstance(event, dict):
            if line:
                other.append(line)
            continue
        decided += event.get('olay') == 'karar'
        text = json.dumps(event, ensure_ascii=not utf8) if as_json else trial_line(event)
        if text:
            say(text)
    if process.wait():
        raise SystemExit('\n'.join(other)[-600:] or 'Ses yardımcısı bir hatayla kapandı.')
    if not as_json and not decided:
        say('"not al" hiç duyulmadı. Doğru mikrofon mu dinleniyor? `beyin.py ses dene` söylediğini yazıya çevirip gösterir.')
    return 0


def main(argv=None, vault=None, state=None):
    parser = argparse.ArgumentParser(prog='beyin.py ses', description='Yakala\'da sesle yazma (yerel Whisper).')
    parser.add_argument('--json', action='store_true')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('kur', help='Sanal ortamı, paketleri ve modelleri kur (yaklaşık 2 GB indirir)')
    sub.add_parser('durum', help='Kurulu mu, hangi model, uyandırma açık mı')
    sub.add_parser('kaldir', help='Sanal ortamı ve modelleri sil')
    sub.add_parser('toplanti', help='Masaüstü uygulamasının toplantı notu: uygulama başlatır, iki sesi stdin\'den verir')
    sub.add_parser('deneme', help='Masaüstü uygulamasının "Sesi dene" ekranı: uygulama başlatır, sesi ve komutları stdin\'den verir')
    sub.add_parser('sohbet', help='Masaüstü uygulamasının sesli sohbeti: uygulama başlatır, sesi ve komutları stdin\'den verir')
    natural = sub.add_parser('dogal-ses', help='Sesli sohbette Pyn\'in doğal sesi (Supertonic 3, bu bilgisayarda): kur ya da kaldır')
    natural.add_argument('islem', choices=('kur', 'kaldir'))
    setting = sub.add_parser('ayar', help='Ayarları değiştir')
    setting.add_argument('--uyandirma', choices=('ac', 'kapat'), help='"Pyn, not al" ile açılsın mı (mikrofon sürekli açık kalır)')
    setting.add_argument('--otomatik', choices=('ac', 'kapat'), help='Pencere açılınca kendiliğinden dinlesin mi')
    setting.add_argument('--ses', choices=('ac', 'kapat'), help='Sesle yazmayı aç ya da kapat')
    setting.add_argument('--model', help='Whisper modeli, örnek: large-v3-turbo, small')
    setting.add_argument('--islemci-modeli', choices=CPU_MODELS,
                         help='İşlemcide yazan model: small (hızlı) ya da large-v3-turbo (daha doğru, işlemcide yavaş)')
    setting.add_argument('--motor', choices=('otomatik',) + ENGINES, help='Yazan motor: otomatik, cuda, vulkan ya da islemci')
    setting.add_argument('--uyandirma-sozu', choices=WAKE_PHRASES, help='Uyandırma sözü: "pyn not al", "hey pyn" ya da ikisi de ("ikisi")')
    setting.add_argument('--pyn-sesi', choices=tuple(PYN_VOICES), help='Sesli sohbette Pyn\'in sesi: kadin ya da erkek (dogal-ses kuruluyken)')
    setting.add_argument('--komutlar', help='Sesli komutların sözleri, JSON: {"kaydet": ["kaydet", "tamam"], "adla_kaydet": ["gönder"]}')
    setting.add_argument('--varsayilan-komutlar', action='store_true', help='Sesli komutları ilk hallerine döndür')
    trial = sub.add_parser('dene', help='Birkaç saniye kaydedip yazıya çevir')
    trial.add_argument('--sn', type=float, help='Kaç saniye (5; --uyandirma ile 20)')
    trial.add_argument('--uyandirma', action='store_true', help='"Pyn, not al"ı dinle: ne duyduğunu ve pencerenin açılıp açılmayacağını söyler')
    argv = list(sys.argv[1:] if argv is None else argv)
    # As beyin.py and yakala decide: text for a terminal, JSON for anything reading the output;
    # --json and --human say it outright, before or after the command.
    as_json = '--json' in argv or ('--human' not in argv and not (sys.stdout and sys.stdout.isatty()))
    args = parser.parse_args([one for one in argv if one not in ('--json', '--human')])
    args.json = as_json
    if not as_json and hasattr(sys.stdout, 'reconfigure'):
        # A piped Windows console is cp1252, which has no dotless i: such a letter prints as '?'.
        sys.stdout.reconfigure(errors='replace')
    if state is None:
        raise SystemExit('Durum klasörü bilinmiyor; beyin.py ses ile çalıştırın.')
    state = Path(state)
    if args.json:
        # Each step its own line ({"adim": ...}), the result the last: the desktop app shows them as they come.
        utf8 = (getattr(sys.stdout, 'encoding', '') or '').lower().replace('-', '') in ('utf8', 'utf8sig')
        say = lambda text: print(json.dumps({'adim': text.strip()}, ensure_ascii=not utf8), flush=True)
    else:
        say = lambda text: print(text, flush=True)
    if args.command == 'kur':
        # The listener's helper is stopped for the install (one model load at a time, no file in
        # use that pip replaces) and the listener started again however the install ended.
        stop_listener()
        try:
            result = install(state, say=say)
        except Exception as exc:
            # One sentence a person reads, with a code the desktop app knows (beyin.py prints both).
            raise setup_error(exc, state) from None
        finally:
            running = restart_listener(state, wait=LISTENER_WAIT_SN)
        result['dinleyici'] = running
    elif args.command == 'durum':
        result = status(state)
    elif args.command == 'kaldir':
        stop_listener()  # on Windows nothing in use can be deleted: its helper runs from the folder
        result = uninstall(state)
        result['dinleyici'] = restart_listener(state)
    elif args.command in ('sohbet', 'toplanti', 'deneme'):
        if not installed(state):
            raise SystemExit('Sesle yazma kurulu değil. Kurmak için: beyin.py ses kur')
        return start_call(state, mode='--' + args.command)
    elif args.command == 'dogal-ses' and args.islem == 'kur':
        # As `kur`: the listener's helper is not running while pip writes into the environment it runs from.
        stop_listener()
        try:
            result = install_natural(state, say=say)
        except Exception as exc:
            raise setup_error(exc, state, what='Pyn\'in sesi', need=('%.1f GB' % (NATURAL_DOWNLOAD_MB / 1000 + NATURAL_SPARE_GB)).replace('.', ','),
                              hosts=(*PIP_HOSTS, MODEL_HOST), kind='natural_voice') from None
        finally:
            restart_listener(state)
    elif args.command == 'dogal-ses':
        result = uninstall_natural(state)
    elif args.command == 'ayar':
        config = load_config(state)
        if args.otomatik:
            config['otomatik_dinle'] = args.otomatik == 'ac'
        if args.uyandirma:
            config['uyandirma'] = args.uyandirma == 'ac'
        if args.ses:
            config['acik'] = args.ses == 'ac'
        if args.model:
            config['model'] = config['cpu_model'] = args.model
        if args.islemci_modeli:
            config['cpu_model'] = args.islemci_modeli
        if args.motor:
            config['motor'] = args.motor
        if args.uyandirma_sozu:
            config['uyandirma_sozu'] = args.uyandirma_sozu
        if args.pyn_sesi:
            config['pyn_sesi'] = args.pyn_sesi  # the next call's: the listener does not speak
        if args.varsayilan_komutlar:
            config['komutlar'] = json.loads(json.dumps(DEFAULTS['komutlar']))
            config['adla_kaydet'] = list(DEFAULTS['adla_kaydet'])
        if args.komutlar is not None:
            config['komutlar'], config['adla_kaydet'] = commands_from(args.komutlar, config)
        save_config(state, config)
        result = {'status': 'kaydedildi', **status(state),
                  'dinleyici': restart_listener(state) if args.ses or args.model or args.islemci_modeli or args.motor else False}
        if args.motor in ENGINES and installed(state) and args.motor != installed_engine(state):
            result['kur_gerekli'] = True  # another engine's packages or whisper.cpp: `kur` sets them up
    else:
        if not installed(state):
            raise SystemExit('Sesle yazma kurulu değil. Kurmak için: beyin.py ses kur')
        if args.uyandirma:
            return trial_wake(state, args.sn or 20.0, args.json)
        done = subprocess.run(worker_command(state, '--dene', str(args.sn or 5.0)), capture_output=True, text=True, encoding='utf-8',
                              env=worker_env(state), timeout=600)
        if done.returncode:
            raise SystemExit((done.stderr or done.stdout).strip()[-600:])
        result = json.loads(done.stdout.strip().splitlines()[-1])
    if args.json:
        # Literal letters only where the stream writes UTF-8; ASCII escapes elsewhere (as yakala does).
        utf8 = (getattr(sys.stdout, 'encoding', '') or '').lower().replace('-', '') in ('utf8', 'utf8sig')
        print(json.dumps(result, ensure_ascii=not utf8))
    else:
        print(human(result, args.command))
    return 0


# The voice helper, run by the voice folder's venv Python (see worker_command). Kept here as text so
# that the packaged engine imports nothing outside the standard library.
WORKER_SOURCE = r'''"""Voice helper for yakala: runs in the voice folder's venv, never in the engine's own Python.

Commands arrive on stdin and events leave on stdout, one JSON object a line (see
beyin_v3_ses.Worker). It loads Whisper on the engine `ses kur` set up (whisper.cpp's server on a
Vulkan card, faster-whisper on CUDA, else on the processor), records the microphone on `dinle`,
writes what was said, and, when the wake word is on and nothing is being recorded, listens with a
small Vosk model for "Pyn, not al" and starts recording by itself. No audio is kept or sent anywhere.

A dictation (`dinle` with `surekli`, and every one the wake phrase begins) is one recording: each
pause hands the sentence to Whisper and the microphone stays open, so nothing said while a
sentence is written is lost. Its sentences come back in order as `metin` events with `son`
false; the last one, `son` true, ends it: "kaydet" said, `bitir`, or a long silence. Each
recording's events name it (`tur`). `iptal` gives a recording up with all it still has to write:
nothing more of it comes; with `sakla` (typing began) the sentences said before still do.

Modes for the command line: `--indir` loads the model once (the install fetches it) and exits;
`--dene N` records N seconds, writes them and exits; `--dene-uyandirma N` listens for the wake
phrase N seconds and says what it hears and what it would do.
"""
import argparse
import collections
import hashlib
import io
import itertools
import json
import math
import os
from pathlib import Path
import queue
import sys
import threading
import time

sys.dont_write_bytecode = True
ses = None  # beyin_v3_ses, imported from the engine's scripts folder named by --scripts

RATE = 16000
# A sentence is kept from a little before its speech to a little after: Whisper given a long
# silence makes words up ("Altyazı M.K."), and quiet word endings are below the speech level.
LEAD_SN, TAIL_SN = 0.3, 0.4
# Speech is sound above the room's noise for this long without a break: three blocks of it were
# enough before, and a knock, a chair or a breath into a headset sent near-silence to Whisper,
# which wrote words nobody said into an open window (1 November). A syllable is longer.
MIN_VOICE_SN = 0.1
# What of the wake listener's last moment begins a dictation the wake phrase opened: the words
# said straight after the phrase, before the dictation's own stream was open, are its first.
SEED_SN = 0.8
# After the wake phrase's end, speech this close to it is still the phrase (its last sound).
PHRASE_TAIL_SN = 0.4
# How many threads Whisper writes with on the processor (ses.cpu_threads: the cores `kur` found).
THREADS = None
now = time.time
_writing = threading.Lock()


def out(**event):
    # One write a line, under a lock: the loader's thread speaks too, and half a line is no event.
    line = json.dumps(event, ensure_ascii=False) + '\n'
    with _writing:
        sys.stdout.write(line)
        sys.stdout.flush()


def log(text):
    """A line for isci.log (the helper's stderr): what the wake listener decided, never what was said."""
    print(time.strftime('%Y-%m-%d %H:%M:%S ') + text, file=sys.stderr, flush=True)


def join_audio(*parts):
    import numpy as np
    parts = [part for part in parts if part is not None and len(part)]
    return np.concatenate(parts) if parts else np.zeros(0, dtype='float32')


def split_clip(clip, seconds=SEED_SN):
    """The wake listener's last seconds as (what Whisper checks the phrase on, the dictation's
    start): the last SEED_SN seconds begin the dictation, and the check hears them there."""
    cut = max(0, len(clip) - int(max(SEED_SN, seconds) * RATE))
    return clip[:cut], clip[cut:]


def keep_speed(handle=None):
    """Windows' power throttling (EcoQoS) off for this process, or the one whose handle is given.
    On battery, Windows slows a process with no window of its own as background work, and the voice
    helper and whisper.cpp's server are such processes: a laptop on battery heard and wrote late
    (1 November, "özellikle laptoplara aşırı geç"). Nothing on other systems, or where Windows is
    older than this setting."""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class Throttling(ctypes.Structure):
            _fields_ = [('Version', wintypes.ULONG), ('ControlMask', wintypes.ULONG), ('StateMask', wintypes.ULONG)]

        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.SetProcessInformation.restype = wintypes.BOOL
        # ProcessPowerThrottling (4), its execution speed (1) taken charge of and left off (0).
        state = Throttling(1, 1, 0)
        target = handle if handle is not None else kernel32.GetCurrentProcess()
        return bool(kernel32.SetProcessInformation(target, 4, ctypes.byref(state), ctypes.sizeof(state)))
    except Exception:
        return False


def _threads():
    if THREADS:
        return THREADS
    count = os.cpu_count() or 4
    return max(1, min(8, count if count <= 4 else count // 2))


def _here(path):
    """A path the voice's native libraries can open: relative to the voice folder, the helper's
    working folder (main), when it is under it and spelled with letters Windows' ANSI code page
    may lack. Vosk (Kaldi) and whisper.cpp open files by narrow paths, which cannot spell a user
    name such as "Şule": a model under C:\\Users\\Şule\\… would not load. The relative path is
    plain ASCII; elsewhere the path is given as it is."""
    path = str(path)
    if path.isascii():
        return path
    try:
        # Both as the disk spells them: a folder reached through a link (macOS's /var, which is
        # /private/var) is still the working folder's own.
        relative = os.path.relpath(os.path.realpath(path), os.path.realpath(os.getcwd()))
    except (ValueError, OSError):  # another drive
        return path
    return relative if relative.isascii() and not relative.startswith('..') else path


def _cuda_dirs():
    """The DLLs of pip's nvidia-* packages made findable (Windows)."""
    import site
    for root in site.getsitepackages():
        nvidia = Path(root) / 'nvidia'
        if not nvidia.is_dir():
            continue
        for package in nvidia.iterdir():
            binary = package / 'bin'
            if binary.is_dir():
                if hasattr(os, 'add_dll_directory'):
                    os.add_dll_directory(str(binary))
                os.environ['PATH'] = str(binary) + os.pathsep + os.environ.get('PATH', '')


# How long the Hub is waited for when asked what a model weighs: it had no limit, and a network that
# takes the question and never answers held the download before it began, with no progress to watch.
SIZE_ASK_SN = 15


def _model_size(repo, name):
    """What a model's files weigh, in bytes: as the Hub says, else about (ses.DOWNLOAD_GB)."""
    import fnmatch
    wanted = ('config.json', 'preprocessor_config.json', 'model.bin', 'tokenizer.json', 'vocabulary.*')
    try:
        import huggingface_hub
        info = huggingface_hub.HfApi().model_info(repo, files_metadata=True, timeout=SIZE_ASK_SN)
        size = sum(one.size or 0 for one in info.siblings if any(fnmatch.fnmatch(one.rfilename, w) for w in wanted))
        if size:
            return size
    except Exception:
        pass
    return int(ses.DOWNLOAD_GB.get(name, 1.0) * 1e9)


FETCH_EVERY = 1.0


def _fetch(name, report):
    """A model fetched once, with how far it has come said every second (`report(done, total)`, bytes):
    a first download is hundreds of megabytes, and the person sees it come, not a silence."""
    from faster_whisper.utils import _MODELS, download_model
    repo = name if '/' in name else _MODELS.get(name, name)
    total = _model_size(repo, name)
    folder = Path(os.environ.get('HF_HOME') or Path.home() / '.cache' / 'huggingface') / 'hub' / ('models--' + repo.replace('/', '--'))
    done = threading.Event()

    def watch():
        while not done.wait(FETCH_EVERY):
            try:
                size = sum(one.stat().st_size for one in folder.rglob('*') if one.is_file() and not one.is_symlink())
            except OSError:
                continue
            report(min(size, total), total)
    threading.Thread(target=watch, daemon=True).start()
    try:
        return download_model(name)
    finally:
        done.set()


def _on_disk(name):
    """A model's folder when it is on disk already (no network asked); None when it is not. A
    download cut off (the network gone, `kur` closed) leaves the snapshot's folder with its small
    files and without model.bin, and an older huggingface_hub gives that folder all the same: taken
    for the model, it failed to load at every start and was never fetched to its end."""
    if os.path.isdir(name):
        return name
    try:
        from faster_whisper.utils import download_model
        path = download_model(name, local_files_only=True)
    except Exception:
        return None
    return path if all(os.path.isfile(os.path.join(path, one)) for one in ('model.bin', 'config.json')) else None


def _open(name, device, compute, report=None):
    """From disk without the network when it is there; else fetched once, saying how far it has come.
    A model on disk that will not load (a card that cannot compute that way) fails as it is: it was
    fetched again, 1.6 GB for nothing, at every start."""
    from faster_whisper import WhisperModel
    path = _on_disk(name)
    if path is None:
        path = _fetch(name, report) if report is not None else name
    return WhisperModel(_here(path), device=device, compute_type=compute, cpu_threads=_threads())


def _cuda_compute():
    """How the card computes Whisper: float16 where it can (compute capability 7.0 and later), else
    int8 on the card, else float32. Asked for float16, a GTX 10xx or an MX150-MX350 refused, and the
    processor wrote after 3 GB of downloads for nothing."""
    try:
        import ctranslate2
        kinds = set(ctranslate2.get_supported_compute_types('cuda'))
    except Exception:
        return 'float16'
    return next((kind for kind in ('float16', 'int8_float32', 'int8', 'float32') if kind in kinds), 'float32')


def _tie(process):
    """The process dies with this helper, even when the helper itself is killed (a Windows job)."""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_longlong), ('PerJobUserTimeLimit', ctypes.c_longlong),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [('BasicLimitInformation', Basic), ('IoInfo', ctypes.c_ulonglong * 6),
                    ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                    ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    limits = Extended()
    limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    kernel32.AssignProcessToJobObject(job, int(process._handle))
    return job  # kept by the caller: when the last handle closes, the process goes with it


# How many times whisper.cpp's server is started again in one helper's life, once gone.
SERVER_RESTARTS = 3


class Server:
    """whisper.cpp's own server, the model held warm on the card, on a free port of this machine only.

    It is asked like faster-whisper's model (`write`), so recording does not care which engine writes.
    """

    def __init__(self, exe, model, config, log, gpu=True):
        # exe: whisper-server.exe, or a command that starts a stand-in (the tests)
        import socket
        import subprocess
        from urllib.request import ProxyHandler, build_opener
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.url = 'http://127.0.0.1:%d' % self.port
        self.opener = build_opener(ProxyHandler({}))  # a system proxy never sees speech
        start = list(exe) if isinstance(exe, (list, tuple)) else [str(exe)]
        command = start + ['-m', _here(model), '--host', '127.0.0.1', '--port', str(self.port),
                           '-l', config.get('dil') or 'auto', '-t', str(_threads()), '-nt']
        if config.get('ipucu'):
            command += ['--prompt', config['ipucu']]
        command += ['-dev', str(int(config.get('gpu') or 0))] if gpu else ['-ng']
        self.log = Path(log)
        self.command = command
        self.restarted = 0
        self._start(config)

    def _start(self, config):
        import subprocess
        with open(self.log, 'wb') as sink:
            self.process = subprocess.Popen(self.command, stdin=subprocess.DEVNULL, stdout=sink, stderr=sink,
                                            creationflags=0x08000000 if os.name == 'nt' else 0)
        self.job = _tie(self.process)
        if os.name == 'nt':
            keep_speed(int(getattr(self.process, '_handle', 0)) or None)
        try:
            self._wait()
            self.write(bytes(2 * RATE), config)  # the first answer builds the card's pipelines: not on the user's sentence
        except Exception:
            self.close()
            raise

    def _wait(self, limit=180):
        deadline = time.time() + limit
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError('whisper.cpp kapandı: ' + self._tail())
            try:
                with self.opener.open(self.url + '/', timeout=2):
                    return
            except OSError:
                time.sleep(0.25)
        raise RuntimeError('whisper.cpp hazır olmadı: ' + self._tail())

    def _tail(self):
        try:
            return self.log.read_text(encoding='utf-8', errors='replace').strip()[-400:]
        except OSError:
            return ''

    def write(self, audio, config):
        # Gone since (a laptop asleep and woken, its card reset): started again, a few times at most,
        # not left failing every check and sentence until the listener started again.
        if self.process.poll() is not None and self.restarted < SERVER_RESTARTS:
            self.restarted += 1
            log('whisper.cpp kapanmış (%s), yeniden başlatılıyor' % self._tail()[-160:])
            self._start(config)
        import uuid
        import wave
        from urllib.request import Request
        if isinstance(audio, bytes):
            pcm = audio  # already 16-bit samples
        else:
            import numpy as np
            pcm = (np.clip(audio, -1, 1) * 32767).astype('<i2').tobytes()
        sound = io.BytesIO()
        with wave.open(sound, 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            wav.writeframes(pcm)
        boundary = uuid.uuid4().hex
        body = b''
        for name, value in server_fields(config):
            body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, name, value)).encode()
        body += ('--%s\r\nContent-Disposition: form-data; name="file"; filename="ses.wav"\r\n'
                 'Content-Type: audio/wav\r\n\r\n' % boundary).encode() + sound.getvalue() + ('\r\n--%s--\r\n' % boundary).encode()
        request = Request(self.url + '/inference', data=body,
                          headers={'Content-Type': 'multipart/form-data; boundary=' + boundary})
        with self.opener.open(request, timeout=300) as response:
            answer = json.loads(response.read().decode('utf-8'))
        if 'error' in answer:
            raise RuntimeError('whisper.cpp: ' + str(answer['error'])[:300])
        return ' '.join(line.strip() for line in str(answer.get('text', '')).splitlines() if line.strip())

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except Exception:
                self.process.kill()


def _silence():
    import numpy as np
    return np.zeros(RATE, dtype='float32')


def _processor_model(config, report):
    """(model, what it is) on the processor: the quick model chosen (cpu_model). One that cannot be
    had (chosen while offline, its download blocked) leaves another of CPU_MODELS already on disk
    writing, not the voice down until the network is back; what it is says which."""
    try:
        return _open(config['cpu_model'], 'cpu', 'int8', report), config['cpu_model'] + ' (işlemci)'
    except ImportError:
        raise
    except Exception as exc:
        for other in ses.CPU_MODELS:
            if other != config['cpu_model'] and _on_disk(other) is not None:
                log('%s açılamadı (%s); diskteki %s yazıyor' % (config['cpu_model'], str(exc)[:200], other))
                return _open(other, 'cpu', 'int8'), other + ' (işlemci)'
        raise


def load_model(state, config, report=None, fetching=False):
    """(model, what it is), on the engine `ses kur` set up; a failed card says why on stderr (isci.log).

    `fetching` (`--indir`, run by `kur`): a CUDA model whose download broke off is raised, not left
    to the processor: `kur` asks it again from where it stopped (_trial_load, CUT_WORDS). Before, a
    cut 1.6 GB download settled the install on the processor for good (the review of 1.0.56). Not
    while listening: there a card that cannot load still leaves the processor writing."""
    engine = ses.engine_in_use(state, config)
    if engine == 'vulkan':
        exe, model, log = ses.server_exe(state), ses.ggml_in_place(state), ses.ses_dir(state) / 'whisper-server.log'
        # Named by the file it writes with: an earlier version's, until `kur` fetches the pinned one.
        name = model.name[len('ggml-'):-len('.bin')]
        try:
            return Server(exe, model, config, log), name + ' (ekran kartı, Vulkan)'
        except Exception as exc:
            print('Vulkan açılamadı, işlemciye geçiliyor: ' + str(exc)[:400], file=sys.stderr, flush=True)
        # The processor writes with its quick model, as without a card: whisper.cpp's large-v3-turbo
        # took 15-30 seconds a sentence there. Only an environment without faster-whisper (set up
        # before 1.0.33), or with no quick model to be had, leaves whisper.cpp writing on it.
        try:
            return _processor_model(config, report)
        except Exception as exc:
            print('İşlemci modeli açılamadı, whisper.cpp işlemcide yazıyor: ' + str(exc)[:300], file=sys.stderr, flush=True)
        return Server(exe, model, config, log, gpu=False), name + ' (işlemci, whisper.cpp)'
    if engine == 'cuda':
        try:
            _cuda_dirs()
            model = _open(config['model'], 'cuda', _cuda_compute(), report)
            list(model.transcribe(_silence(), language=config['dil'])[0])  # CUDA loads on first use
            return model, config['model'] + ' (ekran kartı, CUDA)'
        except Exception as exc:
            if fetching and any(word in ('%s: %s' % (type(exc).__name__, exc)).lower() for word in ses.CUT_WORDS):
                raise
            print('CUDA açılamadı, işlemciye geçiliyor: ' + str(exc)[:400], file=sys.stderr, flush=True)
    return _processor_model(config, report)


def checker_wanted(what):
    """Whether the wake phrase gets its own small checker for the model `what` names (checker_for)."""
    return ('(işlemci' in what or '(ekran kartı, Vulkan)' in what) and what.split(' ', 1)[0] not in ses.QUICK_MODELS


def checker_for(config, what, report=None):
    """The model that checks the wake phrase on the processor (ses.CHECK_MODEL): the dictation's
    took 15-30 seconds a check on a laptop's processor, and the window opened that late. On a
    Vulkan card too: large-v3-turbo there checked 4 seconds of sound in 2-3.5 seconds on a laptop's
    AMD graphics, as long as a sentence, and "Hey Pyn" opened its window that late (1 November);
    `base` on the processor takes a few tenths, and leaves the card to the dictation. None on a CUDA
    card, quick enough to check it itself, for a model quick enough on the processor, or where it
    cannot be had (the dictation's model checks)."""
    if not checker_wanted(what):
        return None
    try:
        return _open(ses.CHECK_MODEL, 'cpu', 'int8', report)
    except Exception as exc:
        log('uyandırma: %s açılamadı, yazı modeli doğrulayacak (%s)' % (ses.CHECK_MODEL, str(exc)[:200]))
        return None


# How long a "Hey Pyn" said to be learnt may be, in seconds: a cough is shorter, a sentence longer.
LESSON_SN = 0.2, 1.8
# How the networks are taught a person's own voice (HeyNet.learn): the steps, how closely they stay to what they
# were, and how sure they are to become of the phrase.
LEARN_STEPS, LEARN_NEAR, LEARN_SURE = 60, 0.01, 1.5
# How near the phrase the ordinary moments that come with the networks may be brought by it (before 0 to 1), and how
# much of what was learnt is tried until they are not.
LEARN_ROOM, LEARN_SHARES = 0.0, (1.0, 0.85, 0.7, 0.55, 0.4, 0.25)


def _along(sound, weight, bias):
    """A convolution over time, the length kept."""
    import numpy as np
    width = weight.shape[2]
    padded = np.pad(sound, ((0, 0), (width // 2, width // 2)))
    return np.einsum('ctk,dck->dt', np.lib.stride_tricks.sliding_window_view(padded, width, axis=1), weight) + bias[:, None]


class HeyNet:
    """The small networks that know "Hey Pyn" by its sound; their numbers are in beyin_v3_uyandirma, and
    what a person's own voice taught them (`learn`) in the file `own`, read again whenever it changes."""

    def __init__(self, own=None):
        import beyin_v3_uyandirma as net
        import numpy as np
        self.frames, self.size = net.FRAMES, net.SIZE
        raw, at = net.numbers(), 0

        def take(kind, *shape):
            nonlocal at
            found = np.frombuffer(raw, kind, int(np.prod(shape)), at)
            at += found.nbytes
            return found.reshape(shape).astype('float32')

        def layer(*shape):
            # Whole numbers with a scale a row: a quarter of the size, the same answers.
            whole, scale, bias = take('i1', *shape), take('<f4', shape[0]), take('<f4', shape[0])
            return whole * scale.reshape((-1,) + (1,) * (len(shape) - 1)), bias

        self.mean, self.spread = take('<f2', net.SIZE), take('<f2', net.SIZE)
        self.nets = [(layer(net.HIDDEN, net.SIZE), layer(net.HIDDEN, net.HIDDEN, net.NEAR), layer(1, net.HIDDEN, net.WIDE))
                     for _ in range(net.NETS)]
        if at != len(raw):
            raise ValueError('uyandırma ağının verisi bozuk')
        # The last layers, each weight in a row with its bias at the end: as they came, and as they are now.
        self.born = np.stack([np.append(last[0].reshape(-1), last[1]) for _first, _second, last in self.nets])
        self.last, self.mark = self.born, hashlib.sha256(raw).hexdigest()[:16]
        self.own, self.seen, self.taught = Path(own) if own is not None else None, None, None
        self.refresh()

    def refresh(self):
        """What the person taught it, read where its file is new or gone since the last time. One that is not
        whole, or was taught to other networks than these (an update), is as none."""
        import base64
        import numpy as np
        if self.own is None:
            return
        try:
            seen = self.own.stat().st_mtime_ns
        except OSError:
            seen = None
        if seen == self.seen:
            return
        self.seen, self.last, self.taught = seen, self.born, None
        if seen is None:
            return
        try:
            said = json.loads(self.own.read_text(encoding='utf-8'))
            change = np.frombuffer(base64.b64decode(said['sayilar']), '<f4').reshape(self.born.shape)
            if said['ag'] == self.mark and np.isfinite(change).all():
                self.last, self.taught = self.born + change, said.get('at')
        except (OSError, ValueError, KeyError, TypeError):
            log('uyandırma: öğretilen ses okunamadı; öğretilmemiş gibi tanınıyor')

    def inside(self, features):
        """What reaches each network's last layer: for every moment, the numbers it weighs, 1 at the end."""
        import numpy as np
        seen, out = (np.asarray(features, dtype='float32') - self.mean) / self.spread, []
        for first, second, last in self.nets:
            found = np.maximum(seen @ first[0].T + first[1], 0).T
            found = np.maximum(_along(found, *second), 0) + found
            width = last[0].shape[2]
            around = np.lib.stride_tricks.sliding_window_view(np.pad(found, ((0, 0), (width // 2, width // 2))), width, axis=1)
            around = around.transpose(1, 0, 2).reshape(found.shape[1], -1)
            out.append(np.concatenate([around, np.ones((len(around), 1), dtype='float32')], axis=1))
        return np.stack(out)

    @staticmethod
    def weigh(inside, last):
        """How sure the networks are of it with these last layers, before it is made 0 to 1."""
        return float(sum((moments @ weights).max() for moments, weights in zip(inside, last)) / len(last))

    def score(self, features):
        """How likely "Hey Pyn" is in the sound, 0 to 1, from Whisper base's features of it (frames, size)."""
        self.refresh()
        return 1 / (1 + math.exp(-max(-60.0, min(60.0, self.weigh(self.inside(features), self.last)))))

    def learn(self, phrase, talk):
        """The last layers brought nearer to a person's own voice: `phrase`, `inside` of each "Hey Pyn" they said;
        `talk`, of their ordinary words. Kept close to what they were, and off the ordinary speech that comes with
        the networks. Tried on 16 voices made hard for it (accents, a Bluetooth headset, the name said oddly): from
        73 of 160 recognised to 138; over 4.5 hours of real conversation, once in two hours it was taken for it."""
        import beyin_v3_uyandirma as net
        import numpy as np
        raw, count = net.ordinary(), net.HIDDEN * net.WIDE
        others = []
        for one in range(net.NETS):
            part = raw[one * (4 + net.ORDINARY * count):][:4 + net.ORDINARY * count]
            cells = np.frombuffer(part, 'u1', offset=4).reshape(net.ORDINARY, count) * np.frombuffer(part, '<f4', 1)[0]
            others.append(np.concatenate([cells, np.ones((net.ORDINARY, 1))], axis=1).astype('float32'))
        said, heard = np.stack(phrase), np.stack(talk) if len(talk) else np.zeros((0,) + np.shape(phrase)[1:], dtype='float32')
        change = np.zeros_like(self.born)
        speed, size = np.zeros_like(change), np.zeros_like(change)
        push = lambda sure: 1 / (1 + np.exp(-np.clip(sure, -60, 60)))
        for step in range(1, LEARN_STEPS + 1):
            now_, slope = self.born + change, 2 * LEARN_NEAR * change
            for sounds, wanted in ((said, 1), (heard, 0)):
                if not len(sounds):
                    continue
                sure = np.einsum('snmw,nw->snm', sounds, now_)
                best = sure.argmax(2)
                total = np.take_along_axis(sure, best[:, :, None], 2)[:, :, 0].mean(1)
                pull = -push(LEARN_SURE - total) if wanted else push(total + 1)
                cells = np.take_along_axis(sounds, best[:, :, None, None], 2)[:, :, 0]
                slope = slope + np.einsum('s,snw->nw', pull, cells) / len(sounds) / len(now_)
            total = sum(cells @ weights for cells, weights in zip(others, now_)) / len(now_)
            pull = push(total + 1) / len(total) / len(now_)
            slope = slope + np.stack([pull @ cells for cells in others])
            speed, size = 0.9 * speed + 0.1 * slope, 0.999 * size + 0.001 * slope ** 2
            change = change - 0.02 * (speed / (1 - 0.9 ** step)) / (np.sqrt(size / (1 - 0.999 ** step)) + 1e-8)
        # Only as much of it as other people's talk allows: taught in full, a voice hard for it opened the window
        # over real conversations three times as often, once every ten minutes and more (26 December).
        def nearest(last):
            return sum(cells @ weights for cells, weights in zip(others, last)) / len(last)

        most = max(LEARN_ROOM, float(nearest(self.born).max()))
        for share in LEARN_SHARES:
            if float(nearest(self.born + share * change).max()) <= most:
                return self.born + share * change
        return self.born

    def keep(self, last, **about):
        """What was learnt written to its file, whole or not at all."""
        import base64
        word = dict(about, surum=1, ag=self.mark, at=time.time(),
                    sayilar=base64.b64encode((last - self.born).astype('<f4').tobytes()).decode('ascii'))
        self.own.parent.mkdir(parents=True, exist_ok=True)
        temp = self.own.with_name(self.own.name + '.%d.tmp' % os.getpid())
        temp.write_text(json.dumps(word) + '\n', encoding='utf-8')
        os.replace(temp, self.own)
        self.seen = -1
        self.refresh()

    def forget(self):
        self.own.unlink(missing_ok=True)
        self.refresh()


class HeyEar:
    """"Hey Pyn" recognised by its sound: what Whisper `base` makes of the last three seconds, read by a
    small network of our own (beyin_v3_uyandirma). A few hundredths of a second a look, where Whisper
    writing the same sound took most of a second and got the name wrong half the time."""

    def __init__(self, model, own=None):
        self.model, self.net = model, HeyNet(own)

    def score(self, sound):
        return self.net.score(self.features(sound))

    def features(self, sound):
        """What Whisper's encoder makes of the last three seconds."""
        import ctranslate2
        import numpy as np
        heard = np.zeros(3 * RATE, dtype='float32')
        last = np.asarray(sound, dtype='float32')[-len(heard):]
        if len(last):
            heard[-len(last):] = last
        spectrum = np.ascontiguousarray(self.model.feature_extractor(heard)[None, :, :300])
        made = self.model.model.encode(ctranslate2.StorageView.from_array(spectrum), to_cpu=True)
        return np.array(made)[0].reshape(self.net.frames, -1, self.net.size).mean(1)


def hey_ear(config, what, model, checker, report=None, own=None):
    """What recognises "Hey Pyn" (HeyEar), on the processor whatever writes the dictation; None where
    it is not a wake phrase or cannot be had, and Whisper's writing decides as before. `own`: the file
    with what the person's own voice taught it."""
    if not ses.hey_wanted(config):
        return None
    try:
        if checker is None:
            checker = model if what.startswith(ses.CHECK_MODEL + ' (işlemci') else _open(ses.CHECK_MODEL, 'cpu', 'int8', report)
        ear = HeyEar(checker, own)
        if ear.score(_silence()) > ses.HEY_SURE:  # its first look, not paid for by the first "Hey Pyn"
            raise RuntimeError('hears it in silence')
        return ear
    except Exception as exc:
        log('uyandırma: "Hey Pyn" sesinden tanınamayacak, yazılışına bakılacak (%s: %s)' % (type(exc).__name__, str(exc)[:200]))
        return None


def release(model):
    """whisper.cpp's server stops with the helper; faster-whisper's model needs nothing."""
    if isinstance(model, Server):
        model.close()


def warm(model, config, what, lock):
    """A model on the processor written with once, on silence, as soon as it is loaded: its first
    pass reads the whole model in, starts its threads and loads the voice detector, and that was
    paid by the first "Hey Pyn" or the first sentence (a weak laptop: the window a minute after
    the phrase; the review of 1.0.61). A CUDA model and whisper.cpp's server are warmed where they
    load (load_model, Server._start). One that will not warm is still the model: said in isci.log."""
    if isinstance(model, Server) or '(ekran kartı, CUDA)' in what:
        return False
    started = now()
    try:
        with lock:
            # The whole 30-second window once, as every check and sentence reads it (card_seconds),
            # then once the way `transcribe` asks, which loads the voice detector and finds no speech.
            list(model.transcribe(_silence(), language=config['dil'] or None, beam_size=BEAM_SIZE)[0])
            list(model.transcribe(_silence(), language=config['dil'] or None, vad_filter=True, beam_size=BEAM_SIZE)[0])
    except Exception as exc:
        log('ısıtma: %s ısıtılamadı (%s)' % (what, str(exc)[:200]))
        return False
    log('süre: %s ısıtıldı, %.1f sn' % (what, now() - started))
    return True


# How Whisper writes, on either engine: the five best guesses weighed, not the first one taken.
BEAM_SIZE = 5


def server_fields(config):
    """What whisper.cpp's server is asked along with the sound: as faster-whisper is (`transcribe`),
    the five best guesses weighed, and the words to expect as the settings say now (the server
    was started with them, `ayar` may have changed them since). Taking its first guess, the
    server wrote Turkish noticeably worse than faster-whisper did on a CUDA card."""
    fields = [('response_format', 'json'), ('temperature', '0.0'), ('beam_size', str(BEAM_SIZE))]
    if config.get('ipucu'):
        fields.append(('prompt', config['ipucu']))
    return fields


def card_seconds(model, config):
    """How long the card takes for a second of sound, its pipelines already built: the whole
    30-second window read, as for every check and sentence (no voice detection skipping the
    silence, which faster-whisper's `transcribe` here would)."""
    started = time.time()
    if isinstance(model, Server):
        model.write(_silence(), config)
    else:
        list(model.transcribe(_silence(), language=config['dil'] or None, beam_size=BEAM_SIZE)[0])
    return time.time() - started


def transcribe(model, audio, config, lock, sure=True):
    """What was said. `sure`: a piece Whisper itself doubts anyone said (ses.made_up_segment) is
    not written; the wake phrase's check takes every piece, Pyn's name is a word it is unsure of."""
    with lock:
        if isinstance(model, Server):
            return model.write(audio, config)
        segments, _info = model.transcribe(audio, language=config['dil'] or None, vad_filter=True, beam_size=BEAM_SIZE,
                                           initial_prompt=config.get('ipucu') or None, condition_on_previous_text=False)
        return ' '.join(s.text.strip() for s in segments if not (
            sure and ses.made_up_segment(getattr(s, 'no_speech_prob', None), getattr(s, 'avg_logprob', None)))).strip()


def _decode_pyav(path):
    import av
    import numpy as np
    resampler = av.AudioResampler(format='s16', layout='mono', rate=RATE)
    chunks = []

    def keep(frames):
        for frame in frames if isinstance(frames, list) else [frames] if frames is not None else []:
            chunks.append(frame.to_ndarray().reshape(-1))
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            keep(resampler.resample(frame))
        keep(resampler.resample(None))
    pcm = np.concatenate(chunks) if chunks else np.zeros(0, dtype='int16')
    return pcm.astype('float32') / 32768.0


def decode_file(path):
    """A recorded file as 16 kHz mono samples: with PyAV (faster-whisper's own), else ffmpeg on the PATH."""
    import numpy as np
    try:
        return _decode_pyav(path)
    except ImportError:
        pass
    import shutil
    import subprocess
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('Ses dosyasını açacak çözücü yok: Ayarlar → Sesle yazma kurulumunu yeniden çalıştır (beyin.py ses kur).')
    done = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-i', str(path), '-f', 's16le', '-ac', '1', '-ar', str(RATE), '-'],
                          capture_output=True, timeout=600, creationflags=0x08000000 if os.name == 'nt' else 0)
    if done.returncode:
        raise RuntimeError('ffmpeg dosyayı açamadı: ' + done.stderr.decode('utf-8', 'replace').strip()[-300:])
    return np.frombuffer(done.stdout, dtype='<i2').astype('float32') / 32768.0


def transcribe_path(state, config, path):
    """`--dosya`: one recorded file written out, as one JSON line."""
    try:
        audio = decode_file(path)
    except Exception as exc:
        out(hata=str(exc)[:400])
        return 0
    if not len(audio):
        out(metin='', model=None)
        return 0
    model, what = load_model(state, config)
    try:
        text = transcribe(model, audio, config, threading.Lock())
    finally:
        release(model)
    out(metin=text, model=what, sure_sn=round(len(audio) / RATE, 1))
    return 0


# The wake listener's microphone: no sound for this long and it is opened again. Nothing at all
# comes from a stream whose device went away; only exact zeros come from one that is not a microphone.
WAKE_STALL_SN, WAKE_SILENT_SN = 5.0, 30.0
# Until the first sound of a stream the desktop app records: its hidden recording window is made
# when sound is first asked for, and on a cold start (Windows signing in, a scanner reading every
# file) that took longer than WAKE_STALL_SN: "mikrofondan ses gelmiyor" was said over a microphone
# about to open, and the helper recorded by itself for a minute (the review of 1.0.61). Once a
# stream has sounded, the five seconds count as before.
WAKE_FIRST_SN = 20.0
# A phrase heard while the dictation's model still loads waits for it, and its check with it, this
# long; past that (a first download takes minutes) a window opening by itself would only surprise.
WAKE_MODEL_WAIT_SN = 120.0
# The wake listener's trouble as the listener says it (after "Uyandırma açılamadı: ").
WAKE_TROUBLE = {
    'mikrofon': 'mikrofondan ses gelmiyor; bağlı ve seçili mi?',
    'sessiz': ('mikrofon yalnız sessizlik veriyor; Windows Ayarlar → Gizlilik ve güvenlik → Mikrofon → '
               '"Masaüstü uygulamalarının mikrofona erişmesine izin ver" açık olmalı, mikrofonun sesi de kapalı olmamalı'),
}
# How often Windows' list of microphones is looked at while the wake listener listens.
INPUTS_EVERY_SN = 3.0
CAPTURE_KEY = r'SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture'


def wake_stall(moment, last_audio, last_sound, came, from_app):
    """How a wake listener's microphone has gone quiet, if it has (Wake.stalled): 'mikrofon' when
    nothing came from its stream for WAKE_STALL_SN - WAKE_FIRST_SN while the app's stream has not
    sent its first sound (`came`, `from_app`) - 'sessiz' when only exact zeros came for
    WAKE_SILENT_SN, None while it hears."""
    if moment - last_audio > (WAKE_FIRST_SN if from_app and not came else WAKE_STALL_SN):
        return 'mikrofon'
    if moment - last_sound > WAKE_SILENT_SN:
        return 'sessiz'
    return None


def _inputs_now():
    """Windows' microphones as they are now: the default one and the ones plugged in, from the
    registry (cheap enough to read every few seconds, and read while a stream is open, which
    PortAudio's own list is not). None where it cannot be read."""
    try:
        import winreg
    except ImportError:
        return None
    import struct
    plugged, default = [], ((), '')
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CAPTURE_KEY) as devices:
            for index in itertools.count():
                try:
                    name = winreg.EnumKey(devices, index)
                except OSError:
                    break
                try:
                    with winreg.OpenKey(devices, name) as device:
                        if winreg.QueryValueEx(device, 'DeviceState')[0] != 1:  # DEVICE_STATE_ACTIVE
                            continue
                        plugged.append(name)
                        # When it was last made the default (a SYSTEMTIME): the newest is the default.
                        when = struct.unpack('<8H', bytes(winreg.QueryValueEx(device, 'Role:0')[0])[:16])
                except (OSError, struct.error):
                    continue
                when = (when[0], when[1], when[3], when[4], when[5], when[6], when[7])  # the weekday aside
                if when > default[0]:
                    default = (when, name)
    except OSError:
        return None
    return default[1], tuple(sorted(plugged))


def loudness(peak):
    """A sample's peak as the window's bars show it, 0 to 1 on a scale of decibels (-54 to -6 dB):
    a headset with little gain moves them too, and a muted microphone leaves them flat."""
    if peak <= 0.0:
        return 0.0
    return round(max(0.0, min(1.0, (20 * math.log10(peak) + 54) / 48)), 2)


def _refresh_audio():
    """The sound devices listed anew (PortAudio started again): a headset that connected, or became
    Windows' default, after the helper started is found. Only while no stream is open."""
    try:
        import sounddevice as sd
        sd._terminate()
        sd._initialize()
        return True
    except Exception as exc:
        log('ses aygıtları yenilenemedi: ' + str(exc)[:200])
        return False


def _device(config):
    """The configured microphone by a part of its name; else the system's default."""
    import sounddevice as sd
    want = config.get('mikrofon')
    if not isinstance(want, str) or not want:
        return None
    for index, device in enumerate(sd.query_devices()):
        if device['max_input_channels'] > 0 and want.lower() in device['name'].lower():
            return index
    return None


def _device_name(config):
    """The microphone listened to, by the name the system gives it; empty when it cannot say."""
    if FEED is not None and FEED.usable() and FEED.device:
        return ses.mic_label(FEED.device, [FEED.device])
    try:
        import sounddevice as sd
        index = _device(config)
        devices = sd.query_devices()
        name = devices[index if index is not None else sd.default.device[0]]['name']
        return ses.mic_label(str(name), [str(device['name']) for device in devices])
    except Exception:
        return ''


# The desktop app's microphone. Windows names the program that holds the microphone in its
# indicator, and the helper is Python: the person saw "Python" listen and did not know it. While
# Cortex runs it records and sends the sound here over 127.0.0.1; without it, or when it cannot
# record, the helper opens the microphone itself (sounddevice) as before. The app finds the port
# and the key in FEED_FILE beside its own word (beyin_v3_ses.desktop_file), as the helper wrote it.
FEED = None
FEED_FILE = 'akis.json'
# How long the app has to say who it is once connected, and the most one of its messages may hold.
FEED_HELLO_SN, FEED_MOST = 2.0, 1 << 20
# Asked for sound and none came in this long: the app cannot record now (Windows' privacy setting,
# no microphone, a renderer that died); the helper's own microphone for FEED_REST_SN, twice as long
# each time it fails again, up to FEED_REST_MOST_SN: the wake listener goes back to it after that.
FEED_START_SN, FEED_REST_SN, FEED_REST_MOST_SN = 3.0, 60.0, 900.0
# How long the wake listener waits for a running app to connect before it opens the microphone itself.
FEED_WAIT_SN = 8.0


class FeedStream:
    """The app's sound as one stream of the Recorder's: started, stopped, closed as sounddevice's is."""

    def __init__(self, feed, callback, microphone):
        self.feed, self.callback, self.microphone = feed, callback, microphone

    def start(self):
        self.feed.add(self.callback, self.microphone)

    def stop(self):
        self.feed.remove(self.callback)

    def close(self):
        pass


class AppFeed:
    """Sound the desktop app records, over a local connection only it may make.

    The app connects to 127.0.0.1, says the key (`{"anahtar": ..., "hz": 16000}` on the first line)
    and is answered `{"tamam": true}`. From then on the helper says, a JSON line each, when it wants
    sound (`{"ac": true, "mikrofon": <the setting's name, or null>}`) and when not (`{"ac": false}`):
    the microphone is open only while a recording or the wake listener needs it. The app sends
    messages of a kind byte and a length (uint32, little-endian): `a`, float32 samples at 16 kHz;
    `j`, a JSON object (`{"aygit": name}` for the microphone it opened, `{"hata": why}` when it
    could not record). One app at a time: a newer one takes the place of the one before.
    """

    def __init__(self, key=None, port=0):
        import secrets
        import socket
        self.key = key or secrets.token_hex(16)
        self.server = socket.create_server(('127.0.0.1', port))
        self.port = self.server.getsockname()[1]
        self.guard, self.sending = threading.Lock(), threading.Lock()
        self.conn, self.listeners, self.microphone = None, [], None
        self.device, self.asked, self.resting_until, self.rest = '', None, 0.0, FEED_REST_SN
        self.closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    def usable(self):
        """Whether a recording begun now takes the app's sound: it is connected and has not failed lately."""
        with self.guard:
            return self.conn is not None and now() >= self.resting_until

    def connected(self):
        """Whether the app is there at all, able to record now or not."""
        with self.guard:
            return self.conn is not None

    def again(self):
        """Another microphone came: the app may be able to record now, whatever it said before."""
        with self.guard:
            self.resting_until, self.rest = 0.0, FEED_REST_SN

    def _rest(self):
        # Under the guard: the app could not record. How long it is left alone, in seconds.
        seconds, self.rest = self.rest, min(self.rest * 2, FEED_REST_MOST_SN)
        self.resting_until = now() + seconds
        return seconds

    def stream(self, callback, microphone=None):
        return FeedStream(self, callback, microphone)

    def add(self, callback, microphone=None):
        with self.guard:
            self.listeners.append(callback)
            first = len(self.listeners) == 1
            if first:
                self.asked, self.microphone = now(), microphone
        if first:
            self._say(ac=True, mikrofon=microphone)

    def remove(self, callback):
        with self.guard:
            if callback in self.listeners:
                self.listeners.remove(callback)
            if self.listeners:
                return
            if self.asked is not None and now() - self.asked > FEED_START_SN:
                # Asked, and nothing came: the next recording opens the microphone itself.
                log('uygulamanın mikrofonundan ses gelmedi; %d sn yardımcının kendi mikrofonu' % self._rest())
            self.asked = None
        self._say(ac=False)

    def close(self):
        self.closed = True
        with self.guard:
            conn, self.conn = self.conn, None
        self._drop(conn)
        self._drop(self.server)

    @staticmethod
    def _drop(conn):
        """Shut down, then closed: a close alone wakes neither the thread waiting on it nor the other end."""
        if conn is None:
            return
        import socket
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

    def _say(self, **word):
        with self.guard:
            conn = self.conn
        if conn is None:
            return
        try:
            with self.sending:
                conn.sendall((json.dumps(word, ensure_ascii=False) + '\n').encode('utf-8'))
        except OSError:
            self._lost(conn)

    def _lost(self, conn):
        with self.guard:
            if self.conn is conn:
                self.conn, self.device = None, ''
        self._drop(conn)

    def _accept(self):
        while not self.closed:
            try:
                conn, _where = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    @staticmethod
    def _exactly(conn, size):
        data = b''
        while len(data) < size:
            part = conn.recv(size - len(data))
            if not part:
                return None
            data += part
        return data

    def _hello(self, conn):
        """The first line, the key and the rate; False for anything else, and the connection goes."""
        import hmac
        conn.settimeout(FEED_HELLO_SN)
        line = b''
        while not line.endswith(b'\n'):
            part = conn.recv(1)
            if not part or len(line) > 1024:
                return False
            line += part
        try:
            hello = json.loads(line.decode('utf-8'))
        except ValueError:
            return False
        if not isinstance(hello, dict) or hello.get('hz') != RATE:
            return False
        return hmac.compare_digest(str(hello.get('anahtar') or '').encode('utf-8'), self.key.encode('utf-8'))

    def _serve(self, conn):
        try:
            if not self._hello(conn):
                self._drop(conn)
                return
            conn.settimeout(None)
        except OSError:
            self._drop(conn)
            return
        with self.guard:
            old, self.conn, self.device = self.conn, conn, ''
            wanted, microphone = bool(self.listeners), self.microphone
            if wanted:
                self.asked = now()
        self._drop(old)
        self._say(tamam=True)
        if wanted:
            self._say(ac=True, mikrofon=microphone)
        import struct
        try:
            while True:
                head = self._exactly(conn, 5)
                if head is None:
                    break
                kind, size = head[:1], struct.unpack('<I', head[1:])[0]
                if size > FEED_MOST:
                    break
                body = self._exactly(conn, size)
                if body is None:
                    break
                if kind == b'a' and size and size % 4 == 0:
                    self._sound(conn, body)
                elif kind == b'j':
                    self._word(body)
        except OSError:
            pass
        self._lost(conn)

    def _sound(self, conn, body):
        import numpy as np
        block = np.frombuffer(body, dtype='<f4').astype('float32').reshape(-1, 1)
        with self.guard:
            if self.conn is not conn:
                return
            self.asked, self.rest = None, FEED_REST_SN
            listeners = list(self.listeners)
        for take in listeners:
            take(block, len(block), None, None)

    def _word(self, body):
        try:
            word = json.loads(body.decode('utf-8'))
        except ValueError:
            return
        if not isinstance(word, dict):
            return
        if isinstance(word.get('aygit'), str):
            with self.guard:
                self.device = word['aygit'][:120]
        if word.get('hata'):
            with self.guard:
                seconds = self._rest()
            log('uygulama kaydedemedi (%s); %d sn yardımcının kendi mikrofonu' % (str(word['hata'])[:120], seconds))


def feed_file():
    return ses.desktop_file().with_name(FEED_FILE)


def open_feed(path=None):
    """The app's way in, its port and key written for the app to read (FEED_FILE); None where it
    cannot be opened, and the helper records itself."""
    global FEED
    try:
        feed = AppFeed()
    except OSError as exc:
        log('uygulama ses bağlantısı açılamadı: %s' % str(exc)[:200])
        return None
    path = Path(path) if path is not None else feed_file()
    word = {'surum': 1, 'pid': os.getpid(), 'port': feed.port, 'anahtar': feed.key}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + '.%d.tmp' % os.getpid())
        temp.write_text(json.dumps(word) + '\n', encoding='utf-8')
        os.replace(temp, path)
    except OSError as exc:
        log('uygulama ses bağlantısı yazılamadı: %s' % str(exc)[:200])
        feed.close()
        return None
    FEED = feed
    return feed


def close_feed(path=None):
    """The helper ends: its way in closed and its file gone, if it is still this helper's."""
    global FEED
    feed, FEED = FEED, None
    if feed is None:
        return
    feed.close()
    path = Path(path) if path is not None else feed_file()
    try:
        if json.loads(path.read_text(encoding='utf-8')).get('pid') == os.getpid():
            path.unlink()
    except (OSError, ValueError, AttributeError):
        pass


# The desktop app's voice call (`--sohbet`, converse): a pause after speech ends what was said, shorter
# than a dictation's (sessizlik_sn); how long, the words say (ses.call_pause). They are written while
# the pause goes on: CALL_DRAFT_SN into it Whisper is given what was said so far, and if nobody speaks
# on, that is the text; the wait is not the pause and then the writing. Where a draft takes longer
# than CALL_DRAFT_SLOW_SN (a slow processor) none is made: one still being written when they speak on
# would hold up the real one. One who speaks longer than CALL_LONGEST_SN without a pause is written in
# pieces as they go, the pieces one message.
CALL_DRAFT_SN, CALL_DRAFT_SLOW_SN, CALL_LONGEST_SN = 0.45, 1.5, 30.0
# The room's silence is kept no longer than this while nobody speaks: a call can stay open an hour.
CALL_QUIET_SN = 10.0
# Pyn's own voice in the call (Talker): the most it is given to say at once, the longest piece of
# sound one event carries (a long sentence goes in lines of 120 KB, not one of a megabyte), and how
# long the call's `hazir` waits for the voice to load beside Whisper.
SAY_MOST = 2000
PIECE_SN = 1.0
# A meeting (`--toplanti`, meet). A pause of MEET_PAUSE_SN ends a piece; once one has gone on for
# MEET_LONG_SN a shorter one does, and one longer than MEET_LONGEST_SN is cut at its quietest moment in
# the last MEET_LOOK_SN: Whisper reads thirty seconds at once. Sound that stops coming for MEET_GAP_SN
# is not joined to what follows. What waits to be written is told every MEET_TOLD_SN of it, and past
# MEET_WAITING_SN (115 MB) no more is taken.
MEET_SIDES = ('ben', 'karsi')
MEET_BLOCK = 480
MEET_PAUSE_SN, MEET_LONG_SN, MEET_SOON_SN, MEET_LONGEST_SN, MEET_LOOK_SN = 0.8, 14.0, 0.35, 28.0, 4.0
MEET_QUIET_SN, MEET_GAP_SN = 3.0, 1.0
# The room's noise until it is heard: a meeting joined while somebody speaks has their first word too.
MEET_FLOOR = 0.002
MEET_TOLD_SN, MEET_WAITING_SN = 10.0, 3600.0
VOICE_WAIT_SN = 20.0
# What `--konus-dene` says in each language.
TRIAL_SAID = {'tr': 'Merhaba, seni dinliyorum.', 'en': "Hello, I'm listening."}
# The voice as Supertone runs it: its rate, the samples one step of its latent holds and the latent's
# width (its tts.json), the steps a sentence is drawn in, and how fast it is said. Twice the steps
# measured no more natural and took half as long again.
VOICE_RATE, VOICE_STEP, VOICE_WIDTH = 44100, 512 * 6, 24 * 6
VOICE_STEPS, VOICE_SPEED = 8, 1.05
# The most letters it is given at once (its own limit); a longer sentence goes in parts.
VOICE_MOST = 300
# It writes a third of a second of silence before a sentence and up to 0.6 after: less is kept, so
# Pyn answers sooner and its sentences follow one another as a person's do.
QUIET_LEVEL, KEPT_BEFORE_SN, KEPT_AFTER_SN = 0.01, 0.05, 0.25
# It speaks softly (a peak of 0.3-0.4, half as loud as Windows' voice): one gain for every sentence, so
# a short one is not made louder than a long one.
VOICE_GAIN = 2.2


class PynVoice:
    """Supertonic 3 on onnxruntime, in the voice chosen for Pyn. Adapted from Supertone's `supertonic`
    package (1.3.1), which brings more packages than this needs:

    MIT License, Copyright (c) 2025 Supertone Inc. Permission is hereby granted, free of charge, to any
    person obtaining a copy of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights to use, copy, modify,
    merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to
    whom the Software is furnished to do so, subject to the following conditions: The above copyright
    notice and this permission notice shall be included in all copies or substantial portions of the
    Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
    INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
    NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
    OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
    CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""

    def __init__(self, state, style):
        import numpy as np
        import onnxruntime as ort
        options = ort.SessionOptions()
        # Half the cores: the others are Whisper's, which may be writing meanwhile. On four virtual
        # cores two threads were quicker than four (0.75 s a sentence, 0.95).
        options.intra_op_num_threads = min(4, max(2, _threads() // 2))

        def opened(name):
            return ort.InferenceSession(_here(ses.voice_file(state, name)), options, providers=['CPUExecutionProvider'])
        self.duration, self.text = opened('duration_predictor.onnx'), opened('text_encoder.onnx')
        self.step, self.sound = opened('vector_estimator.onnx'), opened('vocoder.onnx')
        self.letters = json.loads(ses.voice_file(state, 'unicode_indexer.json').read_text(encoding='utf-8'))
        given = json.loads(ses.voice_file(state, style + '.json').read_text(encoding='utf-8'))
        self.style, self.pace = (np.array(given[key]['data'], dtype=np.float32).reshape(given[key]['dims'])
                                 for key in ('style_ttl', 'style_dp'))

    def written(self, text, language):
        """The text as the model takes it: letters and marks apart (NFKD), those it knows, a full stop at
        the end, in its language's mark. A "<" would begin a mark of its own (`<laugh>`)."""
        import re
        import unicodedata
        for old, new in (('–', '-'), ('—', '-'), ('‑', '-'), ('“', '"'), ('”', '"'), ('’', "'"), ('‘', "'")):
            text = text.replace(old, new)
        text = re.sub(r'[<>*_`#|\[\]\\~^]', ' ', text)
        text = ''.join(letter for letter in unicodedata.normalize('NFKD', text)
                       if letter.isspace() or (ord(letter) < len(self.letters) and self.letters[ord(letter)] >= 0))
        text = re.sub(r'\s+([,.!?;:])', r'\1', re.sub(r'\s+', ' ', text)).strip()
        if not re.search(r'\w', text):
            return ''
        if not re.search(r'[.!?;:,\'")]$', text):
            text += '.'
        return '<%s>%s</%s>' % (language, text, language)

    def say(self, text, language):
        """The sentence's sound: float samples at VOICE_RATE, the silence around it cut; None for no words."""
        import numpy as np
        written = self.written(text, language)
        if not written:
            return None
        ids = np.array([[self.letters[ord(letter)] for letter in written]], dtype=np.int64)
        mask = np.ones((1, 1, ids.shape[1]), dtype=np.float32)
        lasts = self.duration.run(None, {'text_ids': ids, 'style_dp': self.pace, 'text_mask': mask})[0] / VOICE_SPEED
        meant = self.text.run(None, {'text_ids': ids, 'style_ttl': self.style, 'text_mask': mask})[0]
        samples = int(float(lasts.reshape(-1)[0]) * VOICE_RATE)
        length = max(1, -(-samples // VOICE_STEP))
        # The same noise each time: a sentence said again is said the same.
        drawn = np.random.default_rng(7).standard_normal((1, VOICE_WIDTH, length)).astype(np.float32)
        whole, steps = np.ones((1, 1, length), dtype=np.float32), np.array([VOICE_STEPS], dtype=np.float32)
        for step in range(VOICE_STEPS):
            drawn = self.step.run(None, {'noisy_latent': drawn, 'text_emb': meant, 'style_ttl': self.style, 'text_mask': mask,
                                         'latent_mask': whole, 'current_step': np.array([step], dtype=np.float32), 'total_step': steps})[0]
        return trimmed(self.sound.run(None, {'latent': drawn})[0].reshape(-1)[:max(samples, 1)])


def trimmed(samples):
    """Sound without the long silence before and after it (KEPT_BEFORE_SN, KEPT_AFTER_SN)."""
    import numpy as np
    heard = np.flatnonzero(np.abs(samples) > QUIET_LEVEL)
    if not len(heard):
        return samples
    return samples[max(0, heard[0] - int(KEPT_BEFORE_SN * VOICE_RATE)):heard[-1] + 1 + int(KEPT_AFTER_SN * VOICE_RATE)]


def parts(text, most=VOICE_MOST):
    """A text in parts the voice takes at once, cut where a reader would breathe: at a sentence's end,
    else at a comma, else at a space."""
    text = text.strip()
    while len(text) > most:
        head = text[:most]
        cut = max((head.rfind(mark) + 1 for mark in ('. ', '! ', '? ', '… ')), default=0) or \
            max(head.rfind(mark) + 1 for mark in (', ', '; ', ': ')) or head.rfind(' ') or most
        cut = cut if cut > 0 else most
        yield text[:cut].strip()
        text = text[cut:].strip()
    if text:
        yield text


def load_voice(state):
    """Pyn's voice (ses.pyn_voice), loaded from the voice folder."""
    return PynVoice(state, ses.PYN_VOICES[ses.pyn_voice(ses.load_config(state))])


def speak(voice, text, language):
    """(rate, 16-bit mono samples) for each part of `text`, its numbers and initials in words."""
    import numpy as np
    from beyin_v3_okunus import spoken
    try:
        text = spoken(text, language)
    except Exception as exc:  # a number misread is better than Pyn's voice lost for the rest of the call
        log("sohbet: cümle sözle yazılamadı: %s: %s" % (type(exc).__name__, str(exc)[:200]))
    for part in parts(text):
        samples = voice.say(part, language)
        if samples is not None:
            yield VOICE_RATE, (np.clip(samples * VOICE_GAIN, -1, 1) * 32767).astype('<i2').tobytes()


def pieces(samples, rate):
    """Sound cut into pieces of PIECE_SN at most, each whole samples."""
    size = max(2, int(PIECE_SN * rate) * 2)
    for start in range(0, len(samples), size):
        yield samples[start:start + size]


class Talker:
    """Pyn's own voice in a call (converse), on the processor, beside Whisper. `say` gives it a sentence,
    said in the order given: its sound leaves in pieces (`ses_parcasi`, 16-bit mono samples at `hz`,
    base64), then `soylendi`; or `soylenemedi` with why, and the app says that sentence with Windows'
    voice. `hush` drops what waits and what is being written: Pyn was interrupted. Each sentence is
    named by the app (`no`), so it knows which sound is whose."""

    def __init__(self, state, languages, load=None, speak_with=None):
        self.state, self.languages = state, list(languages)
        self.load, self.speak = load or load_voice, speak_with or speak
        self.loaded, self.broken, self.loading = None, None, threading.Lock()
        self.jobs, self.guard, self.generation = queue.Queue(), threading.Lock(), 0
        self.thread = threading.Thread(target=self.run, daemon=True)

    def voice(self):
        """The voice, loaded once: by `warm`, or by the first sentence where that comes first."""
        with self.loading:
            if self.broken is not None:
                raise self.broken
            if self.loaded is None:
                if not self.languages:
                    raise ValueError("Pyn'in sesi kurulu değil")
                try:
                    self.loaded = self.load(self.state)
                except Exception as exc:
                    self.broken = exc
                    raise
            return self.loaded

    def warm(self):
        """The voice loaded before the call's first sentence (a second or two on a laptop); the languages
        it can speak in after, none where it would not load."""
        started = now()
        try:
            self.voice()
            log("süre: sohbet için Pyn'in sesi hazır, %.1f sn" % (now() - started))
        except Exception as exc:
            log("sohbet: Pyn'in sesi açılamadı: %s: %s" % (type(exc).__name__, str(exc)[:300]))
            return []
        return list(self.languages)

    def start(self):
        self.thread.start()

    def say(self, text, number, language):
        with self.guard:
            self.jobs.put((self.generation, number, str(text)[:SAY_MOST], language))

    def hush(self):
        with self.guard:
            self.generation += 1
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                return
            if job is None:  # the end, asked for meanwhile, is kept
                self.jobs.put(None)
                return

    def stop(self):
        self.hush()
        self.jobs.put(None)
        if self.thread.is_alive():
            self.thread.join(5)

    def _current(self, generation):
        with self.guard:
            return generation == self.generation

    def run(self):
        import base64
        while True:
            job = self.jobs.get()
            if job is None:
                return
            generation, number, text, language = job
            if not self._current(generation):
                continue
            try:
                if text.strip():
                    for rate, samples in self.speak(self.voice(), text, language):
                        if not self._current(generation):
                            break
                        for piece in pieces(samples, rate):
                            out(olay='ses_parcasi', no=number, hz=rate, ses=base64.b64encode(piece).decode('ascii'))
                if self._current(generation):
                    out(olay='soylendi', no=number)
            except Exception as exc:
                log('sohbet: söylenemedi: %s: %s' % (type(exc).__name__, str(exc)[:300]))
                if self._current(generation):
                    out(olay='soylenemedi', no=number, mesaj=str(exc)[:300] or type(exc).__name__)


def try_voices(state):
    """`--konus-dene`: the voice loaded and a sentence said in each language, nothing played; what each
    took, a JSON line a language. One that cannot speak ends this with its error (`dogal-ses kur` says it)."""
    started = now()
    voice = load_voice(state)
    loaded = now() - started
    for language in ses.PYN_LANGUAGES:
        started, samples, rate = now(), 0, 0
        for rate, piece in speak(voice, TRIAL_SAID[language], language):
            samples += len(piece) // 2
        if not samples or not rate:
            raise RuntimeError('ses %s cümlesini söyleyemedi' % language)
        print(json.dumps({'dil': language, 'yukleme_sn': round(loaded, 2), 'sure_sn': round(now() - started, 2),
                          'ses_sn': round(samples / rate, 2)}), flush=True)
    return 0


def pushed(text):
    """A block of sound the app wrote to stdin (base64 of 16-bit samples) as samples; None for anything else."""
    import base64
    import binascii
    import numpy as np
    if not isinstance(text, str) or len(text) > FEED_MOST:
        return None
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    raw = raw[:len(raw) - len(raw) % 2]
    return np.frombuffer(raw, dtype='<i2').astype('float32') / 32768.0 if raw else None


class PushFeed:
    """A voice call's sound (converse): the desktop app writes what its microphone hears to stdin, a
    JSON line a block (`{"ses": base64 of 16-bit little-endian samples at 16 kHz}`), and the Recorder
    takes it as it takes AppFeed's. No microphone is opened here, and nothing is kept past a sentence."""

    def __init__(self):
        self.guard, self.listeners = threading.Lock(), []

    def usable(self):
        return True

    def stream(self, callback, microphone=None):
        return FeedStream(self, callback, microphone)

    def add(self, callback, microphone=None):
        with self.guard:
            self.listeners.append(callback)

    def remove(self, callback):
        with self.guard:
            if callback in self.listeners:
                self.listeners.remove(callback)

    def push(self, text):
        """One block of the app's sound; anything that is not one is passed over."""
        block = pushed(text)
        if block is None:
            return
        block = block.reshape(-1, 1)
        with self.guard:
            listeners = list(self.listeners)
        for take in listeners:
            take(block, len(block), None, None)

    def close(self):
        with self.guard:
            self.listeners = []


# Whether somebody speaks is asked of Silero's voice detector, which faster-whisper brings for its own
# use. Loudness alone (five times the room's noise) took a sentence's quiet end for silence: with a
# fan on, 33 of 60 recorded people lost the end of their sentence, and from a microphone further away
# a third of what they said was never written (23 December). SURE begins speech, STILL carries it on.
SPEECH_SURE, SPEECH_STILL = 0.5, 0.35
SPEECH_BLOCK, SPEECH_BEFORE = 512, 64  # samples it reads at a time, and of those before them
# A voice this much below the one dictating is somebody else's: a television, the next room.
SPEECH_FAR = 0.06
SPEECH_NET = None  # open_ear


class Ear:
    """Whether somebody speaks in a sound that comes in blocks of any size, as Silero's detector hears it."""

    def __init__(self, net):
        import numpy as np
        self.net, self.speaking = net, False
        self.rest = np.zeros(SPEECH_BEFORE, dtype='float32')
        self.memory = [np.zeros((1, 1, 128), dtype='float32')] * 2

    def hears(self, sound):
        import numpy as np
        self.rest = np.concatenate([self.rest, np.asarray(sound, dtype='float32')])
        while len(self.rest) >= SPEECH_BEFORE + SPEECH_BLOCK:
            said, *self.memory = self.net.run(None, {
                'input': self.rest[None, :SPEECH_BEFORE + SPEECH_BLOCK], 'h': self.memory[0], 'c': self.memory[1]})
            self.rest = self.rest[SPEECH_BLOCK:]
            self.speaking = float(np.ravel(said)[0]) > (SPEECH_STILL if self.speaking else SPEECH_SURE)
        return self.speaking


def open_ear():
    """Silero's voice detector from faster-whisper's own files, tried once. Where it cannot be had
    (another faster-whisper, no onnxruntime), loudness decides as before; isci.log says so."""
    global SPEECH_NET
    import importlib.util
    try:
        import numpy as np
        import onnxruntime
        place = importlib.util.find_spec('faster_whisper').submodule_search_locations[0]  # found, not imported: that takes seconds
        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        options.log_severity_level = 4
        # Its bytes, not its path: the folder may have letters the library cannot open.
        net = onnxruntime.InferenceSession(sorted(Path(place, 'assets').glob('silero_vad*.onnx'))[-1].read_bytes(),
                                           sess_options=options, providers=['CPUExecutionProvider'])
        if Ear(net).hears(np.zeros(RATE, dtype='float32')):
            raise RuntimeError('hears speech in silence')
        SPEECH_NET = net
    except Exception as exc:
        log('konuşma algılayıcısı açılamadı, ses yüksekliğine bakılıyor (%s: %s)' % (type(exc).__name__, str(exc)[:200]))
    return SPEECH_NET is not None


class Recorder:
    """The microphone into memory, with its level and whether someone has spoken.

    A dictation is one stream: `cut` takes the sentence said so far and the recording goes on,
    so nothing is lost while a sentence is written. A sentence is kept from a little before its
    speech to a little after it (LEAD_SN, TAIL_SN).
    """

    def __init__(self, config):
        self.config = config
        self.stream = None
        self.level = self.loudest = self.near = 0.0
        self.floor, self.loud, self.ear = 1.0, 0, None
        self.held = self.held_since = None
        self.guard = threading.Lock()  # the stream's thread appends while the loop cuts
        self._sentence(now())

    def _sentence(self, at):
        # Positions are samples into the sentence: where its speech starts and where it last was;
        # `seed_to`, where the sound it began with (`go_on`, the wake phrase's end) stops.
        self.chunks, self.count, self.run_from = [], 0, 0
        self.spoke, self.started, self.last_voice = False, at, at
        self.voice_from = self.voice_to = self.seed_to = None
        if self.ear is None and SPEECH_NET is not None:
            self.ear = Ear(SPEECH_NET)  # it was still being opened when the last sentence began

    def start(self, on_chunk=None, held=False):
        """The microphone open. `held`: what it records is held back until `go_on` gives the sound
        that comes before it (the wake listener's last moment), so the two are one in order;
        `held_since` is when its first sound came, where the sound before it ends. While the
        desktop app is connected (FEED) the sound is the app's, and sounddevice is not opened."""
        use_feed = FEED is not None and FEED.usable()
        if not use_feed:
            import sounddevice as sd
        self.from_app = use_feed  # the wake listener waits longer for the app's first sound (wake_stall)
        self.level, self.floor, self.loud = 0.0, 1.0, 0
        self.loudest = self.near = 0.0  # the voice dictating, and what is heard now, over a few blocks
        self.ear = None
        self._sentence(now())
        self.on_chunk = on_chunk
        self.held = [] if held else None
        self.held_since = None

        def take(data, _frames, _time, _status):
            if self.on_chunk is not None:
                self.on_chunk(data.copy())
                return
            with self.guard:
                if self.held is not None:
                    if self.held_since is None:
                        self.held_since = now()
                    self.held.append(data.copy())
                else:
                    self._take(data.copy())

        if use_feed:
            # The desktop app records (Windows names Cortex on the microphone) and sends it here.
            self.stream = FEED.stream(take, self.config.get('mikrofon'))
        else:
            self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype='float32', device=_device(self.config), callback=take)
        self.stream.start()

    def _take(self, data):
        # Under the guard: a block of sound kept, its level, and whether it is speech.
        rms = float((data ** 2).mean() ** 0.5)
        at = self.count
        self.chunks.append(data)
        self.count += len(data)
        self.level = float(abs(data).max()) if len(data) else 0.0
        if self._speech_in(data, rms):
            self.loud += 1
            if self.loud == 1:
                self.run_from = at
            if self.loud >= 3 and self.count - self.run_from >= MIN_VOICE_SN * RATE:
                self.spoke = True
                if self.voice_from is None:
                    self.voice_from = self.run_from
            self.voice_to = self.count
            self.last_voice = now()
        else:
            self.loud = 0

    def _speech_in(self, data, rms):
        """Whether this block is the person speaking."""
        self.floor = min(rms, self.floor * 1.02 + 1e-6)
        if self.ear is None:
            # Clearly above the room's noise. Low enough for a headset mic with little gain.
            return rms > max(0.0025, self.floor * 5)
        share = min(1.0, len(data) / (0.15 * RATE))
        self.near += (rms - self.near) * share
        if not self.ear.hears(data[:, 0]):
            return False
        self.loudest = max(self.loudest, self.near)
        return self.near >= self.loudest * SPEECH_FAR

    def go_on(self, before=None):
        """A held stream (start(held=True)) records from `before` on: that sound (samples), then
        what it held, then what comes; each counted as if it had just been heard."""
        with self.guard:
            held, self.held = self.held or [], None
            if before is not None and len(before):
                block = int(0.03 * RATE)
                for at in range(0, len(before), block):
                    self._take(before[at:at + block].reshape(-1, 1).astype('float32'))
                self.seed_to = self.count
            for data in held:
                self._take(data)

    def phrase_only(self):
        """Whether the only speech so far is the wake phrase's own end, in the sound it began with
        (`go_on`), and a moment after it (PHRASE_TAIL_SN): nobody has said the note yet."""
        with self.guard:
            return (self.seed_to is not None and self.voice_to is not None
                    and self.voice_to <= self.seed_to + int(PHRASE_TAIL_SN * RATE))

    def _speech(self, chunks, start, end):
        """The sentence's sound; only its speech, a little either side, when someone spoke."""
        import numpy as np
        if not chunks:
            return np.zeros(0, dtype='float32')
        audio = np.concatenate(chunks)[:, 0]
        if start is None or end is None:
            return audio
        return audio[max(0, start - int(LEAD_SN * RATE)):end + int(TAIL_SN * RATE)]

    def cut(self):
        """The sentence said so far; the stream goes on into the next one."""
        with self.guard:
            chunks, start, end = self.chunks, self.voice_from, self.voice_to
            self._sentence(now())
        return self._speech(chunks, start, end)

    def so_far(self):
        """The sentence said so far, as `cut` would give it, without taking it."""
        with self.guard:
            chunks, start, end = list(self.chunks), self.voice_from, self.voice_to
        return self._speech(chunks, start, end)

    def peek(self):
        """What it recorded since the last cut, all of it, without taking it."""
        with self.guard:
            chunks = list(self.chunks)
        return self._speech(chunks, None, None)

    def stop(self):
        """The microphone let go; what was said since the last cut. `spoke` still says whether
        anyone did."""
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        with self.guard:
            chunks, start, end = self.chunks, self.voice_from, self.voice_to
            self.chunks, self.held = [], None
        return self._speech(chunks, start, end)


class Wake:
    """"Pyn, not al" heard with a small Vosk model: cheap enough to run while nobody speaks to Pyn.

    It keeps the last few seconds it heard (WAKE_CLIP_SN), so a heard "not al" can be checked by
    Whisper on the sound itself.
    """

    def __init__(self, state, config):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self.phrase = config['uyandirma_sozu']
        # Relative to the helper's own folder where the absolute path has letters Kaldi cannot open.
        self.model = Model(_here(ses.ses_dir(state) / ses.VOSK_DIR))
        # A grammar, not free listening: the model knows no "Pyn" and would never write it.
        self.recognizer = KaldiRecognizer(self.model, RATE, ses.wake_grammar(self.phrase))
        self.audio = queue.Queue()
        self.recent, self.kept = collections.deque(), 0
        self.text, self.last_seen = '', ''
        self.recorder = Recorder(config)
        self.looking = False  # "Hey Pyn" is recognised by its sound (HeyEar), and not a candidate here
        self._quiet()

    def _quiet(self):
        # Where it is in the sound and how long nobody has spoken, in samples, and when to look for
        # "Hey Pyn": (the sample, how sure, how long ago the phrase may have ended).
        self.at, self.silent, self.looks = 0, RATE, []
        # When somebody last began to speak and when they last were, and how long they have in all.
        self.voice, self.voiced = None, 0
        self.ear = Ear(SPEECH_NET) if SPEECH_NET is not None else None

    def start(self):
        self.recognizer.Reset()
        self.recent.clear()
        self.kept = 0
        self._quiet()
        self.last_audio = self.last_sound = now()
        self.sounded = False  # more than digital silence has come since it opened: it really hears
        self.came = False  # anything at all has come from this stream
        self.recorder.start(on_chunk=self._took)

    def _took(self, chunk):
        # The stream's thread: when sound last came, and when it was more than digital silence.
        # Each block is kept with the moment it came (clip's `until`).
        moment = now()
        self.last_audio = moment
        self.came = True
        if len(chunk) and float(abs(chunk).max()) > 0.0:
            self.last_sound = moment
            self.sounded = True
        self.audio.put((moment, chunk))

    def stalled(self, moment):
        """Whether its microphone has gone quiet in a way no room is, and how: 'mikrofon' when nothing
        came from the stream for WAKE_STALL_SN (its device went away; WAKE_FIRST_SN until the desktop
        app's stream sends its first sound: wake_stall), 'sessiz' when only exact zeros came for
        WAKE_SILENT_SN (Windows' privacy setting keeps desktop apps from the microphone, or a muted
        one); None while it hears."""
        # The app's stream is waited for only while the app can still record: one that said it cannot,
        # or went away, is given up as quickly as before, and the helper opens the microphone itself.
        from_app = getattr(self.recorder, 'from_app', False) and FEED is not None and FEED.usable()
        return wake_stall(moment, self.last_audio, self.last_sound, self.came, from_app)

    def stop(self):
        self.recorder.stop()
        self._drain()  # what arrived and was not listened to yet is the clip's end

    @property
    def running(self):
        return self.recorder.stream is not None

    @property
    def from_app(self):
        """Whether it hears the desktop app's microphone, not one the helper opened."""
        return bool(getattr(self.recorder, 'from_app', False))

    def _keep(self, item):
        # item: (when it came, the block)
        self.recent.append(item)
        self.kept += len(item[1])
        while self.recent and self.kept - len(self.recent[0][1]) >= ses.WAKE_CLIP_SN * RATE:
            self.kept -= len(self.recent.popleft()[1])

    def _drain(self):
        while True:
            try:
                self._keep(self.audio.get_nowait())
            except queue.Empty:
                return

    def clip(self, until=None):
        """The last few seconds it heard; with `until`, only what came before that moment (what a
        stream opened then has itself, it does not have twice)."""
        self._drain()
        return join_audio(*[chunk[:, 0] for at, chunk in self.recent if until is None or at < until])

    def forget(self):
        """A candidate dealt with: the next one is judged on its own sound."""
        self.recognizer.Reset()
        self.recent.clear()
        self.kept = 0
        self._quiet()

    def _follow(self, sound):
        """Where somebody begins to speak after a moment's quiet: "Hey Pyn" is looked for there too."""
        self.at += len(sound)
        if self.ear is None:
            if SPEECH_NET is None:
                return
            self.ear = Ear(SPEECH_NET)
        if not self.ear.hears(sound):
            self.silent += len(sound)
            return
        self.voice = (self.at if self.voice is None or self.silent >= 0.3 * RATE else self.voice[0], self.at)
        self.voiced += len(sound)
        if self.silent >= 0.3 * RATE:
            self.looks += [(self.at + int(after * RATE), ses.HEY_START_SURE, after - 0.6) for after in ses.HEY_START_SN]
        self.silent = 0

    def look(self):
        """The sound "Hey Pyn" is to be looked for in now, how sure that must be and how long ago the phrase
        may have ended: `(samples, sure, seconds)`; None while there is nothing to look at."""
        due = [one for one in self.looks if one[0] <= self.at]
        if not due:
            return None
        self.looks = [one for one in self.looks if one[0] > self.at]
        # What it has listened to so far: blocks that came since are left for `heard`.
        return join_audio(*[chunk[:, 0] for _at, chunk in self.recent]), min(one[1] for one in due), max(one[2] for one in due)

    def heard(self, seen=None):
        """What the small model made of what arrived since the last call: 'soz', 'aday' or None
        (ses.wake_verdict); `text` is what it heard then. `seen` is given each new thing it heard."""
        import numpy as np
        while True:
            try:
                item = self.audio.get_nowait()
            except queue.Empty:
                return None
            self._keep(item)
            chunk = item[1]
            if self.looking:
                self._follow(chunk[:, 0])
            pcm = (np.clip(chunk[:, 0], -1, 1) * 32767).astype('<i2').tobytes()
            if self.recognizer.AcceptWaveform(pcm):
                text = json.loads(self.recognizer.Result()).get('text', '')
            else:
                text = json.loads(self.recognizer.PartialResult()).get('partial', '')
            if seen is not None and text and text != self.last_seen:
                seen(text)
            if text:
                self.last_seen = text
            verdict = ses.wake_verdict(text, self.phrase) if text else None
            if verdict:
                self.text, self.last_seen = text, ''
                self.recognizer.Reset()
                if self.looking and ses.wake_verdict(text, ses.HEY_PHRASE):
                    self.looks += [(self.at + int(after * RATE), ses.HEY_SURE, after + 0.1) for after in ses.HEY_AFTER_SN]
                    continue
                return verdict


def _stdin_lines():
    """The commands on stdin, a line at a time. On Windows the pipe is read only when it holds
    something: a read left waiting on a pipe holds it, and a library that looks at stdin as it
    loads waits until that read ends. numpy did, the first time the wake listener opened the
    microphone: it stayed shut until a command came (always-listen switched off and on)."""
    if os.name != 'nt':
        yield from sys.stdin
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes
    peek = ctypes.WinDLL('kernel32', use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                     ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    fd = sys.stdin.fileno()
    handle, ready = msvcrt.get_osfhandle(fd), wintypes.DWORD()
    if not peek(handle, None, 0, None, ctypes.byref(ready), None):
        yield from sys.stdin  # not a pipe (a console, a file): read as it always was
        return
    pending = b''
    while peek(handle, None, 0, None, ctypes.byref(ready), None):  # false once the other end is gone
        if not ready.value:
            time.sleep(0.05)
            continue
        *whole, pending = (pending + os.read(fd, ready.value)).split(b'\n')
        for line in whole:
            yield line.rstrip(b'\r').decode('utf-8', 'replace') + '\n'
    if pending.strip():
        yield pending.decode('utf-8', 'replace')


def serve(state, config, lines=None):
    """The helper's loop: commands from `lines` (stdin), events out. Whisper writes on a thread of
    its own, one piece at a time and in the order said; everything else happens on this one."""
    commands = queue.Queue()

    def read():
        for line in (_stdin_lines() if lines is None else lines):
            try:
                commands.put(json.loads(line))
            except ValueError:
                continue
        commands.put({'komut': 'kapat'})

    threading.Thread(target=read, daemon=True).start()
    if os.name == 'nt' and lines is None:
        open_feed()
    out(olay='yukleniyor')
    loaded, lock = {}, threading.Lock()
    jobs, written = queue.Queue(), queue.Queue()

    def downloading(done, total):
        """A model being fetched: how far, for the listener to show (`indiriliyor`)."""
        out(olay='indiriliyor', mb=done >> 20, toplam=total >> 20)

    def load():
        try:
            started = now()
            model, what = load_model(state, config, downloading)
            warm(model, config, what, lock)  # ready means its first sentence does not pay for the load
            loaded['model'] = model
            # How long it took, for a slow machine to be seen in isci.log (never what is said).
            took = now() - started
            log('süre: model hazır, %s, %.1f sn' % (what, took))
            out(olay='hazir', aciklama=what)
            # And in the steps' times (ses.TIMES_FILE), after `hazir`: written between the model kept
            # and `hazir` said, a slow disk let the loop's own words about the wake check come first,
            # and the listener heard them before it knew the model was there (macOS CI, PR #69).
            ses.record_time('ses_modeli', took)
        except Exception as exc:
            # What the exception says is the library's English: the log's. The person is told what
            # kind of trouble it is and what to do (ses.load_trouble), by the listener and the tray.
            log('model açılamadı: %s: %s' % (type(exc).__name__, str(exc)[:300]))
            kind, sentence = ses.load_trouble(exc)
            out(olay='hata', neden='model', tur=kind, mesaj=sentence)
            return
        # The wake phrase's own small checker after it: dictation does not wait for it (nor for its
        # download), and until it is there the dictation's model checks the phrase.
        started = now()
        checker = checker_for(config, what, downloading)
        if checker is not None:
            warm(checker, config, ses.CHECK_MODEL + ' (işlemci)', lock)  # nor does the first "Hey Pyn" pay for its
            loaded['checker'] = checker
            log('süre: uyandırmayı %s doğrular, %.1f sn' % (ses.CHECK_MODEL, now() - started))
        ear = hey_ear(config, what, model, checker, downloading, ses.ses_dir(state) / ses.HEY_OWN)
        if ear is not None:
            loaded['hey'] = ear
        out(olay='denetci', hazir=checker is not None or ear is not None)

    # The wake listener's small model, loaded on a thread of its own: loading it here kept every
    # command waiting, and it was not begun until the dictation's model was ready (the review of
    # 1.0.61). What it made, or why it could not, comes back with the phrase it was asked for.
    wake_made, wake_loading = queue.Queue(), [None]

    def load_wake(phrase):
        try:
            made = Wake(state, config)
        except Exception as exc:
            made = exc
        wake_made.put((phrase, made))

    def write():
        while True:
            job = jobs.get()
            if job is None:
                return
            if job['audio'] is None or 'model' not in loaded:  # a dictation's end with nothing more to write: in its turn
                written.put(dict(job, metin=''))
                continue
            try:
                if job['is'] == 'bak' or (job['is'] == 'dogrula' and job.get('hey') and 'hey' in loaded):
                    written.put(dict(job, puan=loaded['hey'].score(job['audio']), metin=''))
                    continue
                checking = job['is'] == 'dogrula'
                model = loaded.get('checker', loaded['model']) if checking else loaded['model']
                started = now()
                text = transcribe(model, job['audio'], config, lock, sure=not checking)
                log('süre: %s, %.1f sn ses, %.1f sn' % ('uyandırma doğrulaması' if checking else 'yazı', len(job['audio']) / RATE, now() - started))
                written.put(dict(job, metin=ses.clean_spoken(text, config.get('ipucu'))))
            except Exception as exc:
                written.put(dict(job, hata=str(exc)[:300]))

    # Windows' microphones as the last stream was opened on them, and when they were looked at.
    inputs = {'seen': _inputs_now(), 'at': 0.0}
    threading.Thread(target=load, daemon=True).start()
    threading.Thread(target=write, daemon=True).start()
    # The listener says whether the microphone may listen all the time (`uyandirma`); until it does, the same rule.
    recorder, wake, wake_on = Recorder(config), None, ses.wake_allowed(config)
    mode, last_level = 'bos', 0.0
    # Each recording is a turn. What Whisper writes back names its turn: a turn ended by what
    # was said in it ("kaydet") is gone from `turns`, and nothing it still writes is news.
    turn, turns = 0, {}
    # When the wake listener may try its microphone again, how long it waits after the next trouble;
    # `broken`: its small model would not load, tried again when the phrase or the switch changes.
    wake_retry = {'at': 0.0, 'wait': 5.0, 'failed': False, 'broken': False}
    app_since = [None]  # since when the wake listener waits for the running app to connect

    def app_awaited(moment):
        """Whether the app runs and is about to connect: it looks for this helper every second or so.
        Begun before that, the listener opened the microphone itself, Windows' indicator said "Python"
        for as long as it listened, and at the computer's start it could be a microphone that heard
        nothing until listening was switched off and on (the user, 23 December)."""
        if FEED is None or FEED.connected() or not ses.app_runs():
            app_since[0] = None
            return False
        if app_since[0] is None:
            app_since[0] = moment
        return moment - app_since[0] < FEED_WAIT_SN
    # What the listener was last told of the wake listener (`uyandirma`), so each change is said once.
    wake_said = [None]

    def wake_health(durum, neden=None, mesaj=''):
        """The wake listener's health, for the listener to show (dinleyici.json): 'dinliyor' once its
        microphone really hears, 'sorun' and why ('mikrofon', 'sessiz', 'model'), 'kapali' when let
        go. Before, every trouble was only logged, while the tray said the microphone listened."""
        app = wake is not None and wake.from_app
        word = (durum, neden, app, FEED.device if app and FEED is not None else None)
        if wake_said[0] != word:
            wake_said[0] = word
            # Which microphone, and who holds it: the app, or this helper ("Python" in Windows' indicator).
            hears = {'tutan': 'uygulama' if app else 'yardimci', 'mikrofon': _device_name(config)} if durum == 'dinliyor' else {}
            out(olay='uyandirma', durum=durum, neden=neden, mesaj=mesaj, **hears)

    def inputs_changed(moment):
        """Whether Windows' microphones are not the ones the last stream was opened on."""
        inputs['at'] = moment
        return _inputs_now() != inputs['seen']

    def begin(continuous=False, woke=False, checking=None):
        """Recording. `checking`: begun on a heard "not al" Whisper has yet to confirm; nobody is
        told until it does. The wake listener's stream is let go only once this one records (unless
        the devices must be listed anew, which no open stream allows), and its last moment begins
        the dictation (split_clip): words said straight after the phrase, in one breath, were lost
        between the two streams."""
        nonlocal mode, turn
        if checking is not None:
            checking.setdefault('duydu', now())  # the phrase heard: "Hey Pyn" is timed from here
        held = checking is not None and wake is not None
        refresh = inputs_changed(now())
        if wake is not None and wake.running and (refresh or not held):
            wake.stop()
        if refresh:
            _refresh_audio()  # a headset plugged in, or made the default, since: recorded from it
            inputs['seen'] = _inputs_now()
        try:
            recorder.start(held=held)
        except Exception:
            # A microphone that was not there when the helper started (a headset as Windows signs
            # in), or one that would not open twice: the device list made anew, and once more.
            if wake is not None and wake.running:
                wake.stop()
            _refresh_audio()
            try:
                recorder.start(held=held)
            except Exception as exc:
                out(olay='hata', neden='mikrofon', mesaj=str(exc)[:300])
                return False
        if held:
            if wake.running:
                wake.stop()
            # The two streams heard the same moment while both were open: the wake listener's
            # sound is taken up to where the dictation's own begins, not twice.
            clip = wake.clip(until=recorder.held_since)
            # "Hey Pyn" already recognised: all that was said since goes in, however long the look took.
            checking['clip'], before = split_clip(clip, now() - checking['bitti']) if 'bitti' in checking else split_clip(clip)
            recorder.go_on(before)
        mode, turn = 'kayit', turn + 1
        turns[turn] = {'continuous': continuous, 'woke': woke, 'first': True, 'checking': checking}
        if checking is None:
            out(olay='dinliyor', mikrofon=_device_name(config), tur=turn)
        elif 'bitti' in checking:
            confirmed()
        else:
            # Heard, and being checked: a light word at once, for the tray to show while the check
            # takes its time. 'hazirlaniyor' while the model is still loading: the check waits for
            # it. Not the window: that opens only once Whisper has confirmed the phrase.
            checking['bekledi'] = 'model' not in loaded
            out(olay='duydu', durum='hazirlaniyor' if checking['bekledi'] else 'bakiyor', tur=turn)
        return True

    def settle():
        turns[turn]['yerles'] = None
        if recorder.phrase_only():
            recorder.cut()
            log('uyandırma: sözün kendisi yazılmadı, söylenecek olan bekleniyor')

    def confirmed():
        heard, known = turns[turn]['checking'].get('duydu'), 'bitti' in turns[turn]['checking']
        turns[turn]['checking'] = None
        # Nothing said after the phrase yet (the window waited for): its own last word was cut as a
        # sentence at once and written on its own, ahead of the first one said, and "Pin." could be
        # the note (1 November). It is let go, and the sentence begins with what is said now. Recognised
        # by its sound, the phrase has only just ended: whether more follows it is seen in a moment.
        if known:
            turns[turn]['yerles'] = now() + PHRASE_TAIL_SN + 0.1
        else:
            settle()
        out(olay='dinliyor', mikrofon=_device_name(config), tur=turn)
        # When the phrase was heard (`duydu_at`, the epoch's seconds), for the listener to time the
        # window it opens from it (uyandirma_pencere); how long Whisper's check took, here.
        if heard is not None:
            ses.record_time('uyandirma_dogrulama', now() - heard)
        out(olay='uyandi', mikrofon=_device_name(config), tur=turn, **({'duydu_at': heard} if heard is not None else {}))

    def piece(audio, last):
        # When the sentence's sound was handed to Whisper, and how long it is: its text, when it comes,
        # is timed from here (`yazi`: the microphone let go of it until the words are said back).
        jobs.put({'is': 'parca', 'turn': turn, 'audio': audio, 'son': last, 'verildi': now(),
                  'ses_sn': len(audio) / RATE if audio is not None else 0.0})

    def end(keep=True):
        """The microphone let go: what was said since the last sentence is written, if anything
        was, and the dictation ends with it once what came before is written."""
        nonlocal mode
        audio = recorder.stop()
        # Nothing said (no speech above the room's noise): Whisper given silence makes words up.
        if keep and recorder.spoke and len(audio) >= RATE * 0.3 and 'model' in loaded:
            out(olay='ceviriyor', tur=turn)
            piece(audio, True)
        else:
            piece(None, True)
        mode = 'ceviri'

    def drop():
        """A recording let go with all it still has to write: one nobody was told of, or one
        given up (`iptal`). It says nothing more: its sentences still being written are not news,
        and a window opened next was given them (1 November)."""
        nonlocal mode
        if recorder.stream is not None:
            recorder.stop()
        gone = turns.pop(turn, None)
        if gone is not None and gone['checking'] is not None:
            out(olay='duydu', durum='yok', tur=turn)  # not the phrase after all: its sign goes, without a word
        mode = 'bos'

    def back(result):
        """What Whisper wrote, said, in the order it was said."""
        nonlocal mode
        if 'hata' in result and (result['is'] == 'bak' or result.get('hey')) and loaded.pop('hey', None) is not None:
            log('uyandırma: "Hey Pyn" sesinden tanınamadı, yazılışına bakılacak (%s)' % result['hata'][:200])
        if result['is'] == 'bak':
            if result.get('puan', 0) > result['emin'] and mode == 'bos' and wake_on and wake is not None and wake.running:
                log('uyandırma: "Hey Pyn" sesinden tanındı (%.2f)' % result['puan'])
                begin(continuous=True, woke=True, checking={'sent': True, 'duydu': result['bakildi'], 'bitti': result['bitti']})
            return
        info, own = turns.get(result['turn']), result['turn'] == turn
        if info is None:
            return
        if result['is'] == 'dogrula':
            if own and mode == 'kayit' and info['checking'] is not None:
                by = 'sesi' if 'puan' in result else 'Whisper'
                if 'hata' not in result and (result['puan'] > ses.HEY_SURE if 'puan' in result
                                             else ses.wake_heard(result['metin'], config['uyandirma_sozu'])):
                    log('uyandırma: küçük model "%s" duydu, %s doğruladı' % (wake.text, by))
                    confirmed()
                else:
                    log('uyandırma: küçük model "%s" duydu, %s doğrulamadı' % (wake.text, by))
                    drop()
            return
        if 'hata' in result:
            turns.pop(result['turn'], None)
            if own:
                if mode == 'kayit':
                    recorder.stop()
                mode = 'bos'
            out(olay='hata', neden='ceviri', mesaj=result['hata'], tur=result['turn'])
            return
        text = result['metin']
        if info['woke'] and info['first']:
            text = ses.without_wake(text, config['uyandirma_sozu'])
        info['first'] = False
        command, text = ses.command_of(text, config['komutlar'], config.get('adla_kaydet'))
        last = result['son'] or command in ('kaydet', 'iptal')
        if last:
            turns.pop(result['turn'], None)
            if own:
                if mode == 'kayit':
                    recorder.stop()  # what was said after "kaydet" is not the note
                mode = 'bos'
            elif command not in ('kaydet', 'iptal'):
                # Ended while another recording began: its words go in, its end is not news.
                if text or command:
                    timed(result, text)
                    out(olay='metin', metin=text, komut=command, son=False, tur=result['turn'])
                return
        elif not (text or command):
            return
        timed(result, text)
        # Each sentence names its recording (`tur`): a window takes only those of the one it began.
        out(olay='metin', metin=text, komut=command, son=last, tur=result['turn'])

    def timed(result, text):
        """A sentence's words said back: how long since its sound was handed over (`yazi`), and how
        long the sound was. Only when it has words: a dictation's empty end is no sentence."""
        if text and isinstance(result.get('verildi'), (int, float)):
            ses.record_time('yazi', now() - result['verildi'], ses_sn=result.get('ses_sn'))

    while True:
        try:
            command = commands.get(timeout=0.05)
        except queue.Empty:
            command = None
        while True:
            try:
                back(written.get_nowait())
            except queue.Empty:
                break
        checking = turns[turn]['checking'] if mode == 'kayit' and turn in turns else None
        if command:
            name = command.get('komut')
            if name == 'kapat':
                if recorder.stream is not None:
                    recorder.stop()
                if wake is not None and wake.running:
                    wake.stop()
                jobs.put(None)
                release(loaded.get('model'))
                close_feed()
                return 0
            if name == 'dinle' and mode in ('bos', 'ceviri'):
                begin(continuous=bool(command.get('surekli')))
            elif name == 'dinle' and mode == 'kayit':
                # Asked to listen while it already does (a "not al" still being checked, too).
                turns[turn]['continuous'] = turns[turn]['continuous'] or bool(command.get('surekli'))
                if checking is not None:
                    turns[turn]['checking'] = checking = None
                out(olay='dinliyor', mikrofon=_device_name(config), tur=turn)
            elif name == 'bitir' and mode == 'kayit':
                if checking is not None:
                    drop()
                else:
                    end()
            elif name == 'iptal' and mode == 'kayit' and command.get('sakla') and checking is None:
                # Typing began: the microphone goes, and the sentences said before still go in.
                end(keep=False)
            elif name == 'iptal' and mode in ('kayit', 'ceviri'):
                # The window closed (Esc, saved): nothing of this recording is written any more,
                # not into it nor into the next window (1 November: a window opened next wrote
                # it in while its microphone was off).
                drop()
            elif name == 'uyandirma':
                allowed = bool(command.get('acik'))
                if allowed and not wake_on:
                    wake_retry.update(broken=False, at=0.0, wait=5.0)  # switched on again: tried anew
                wake_on = allowed
                if not wake_on:
                    wake_health('kapali')
            elif name == 'ayar':
                # The settings file changed: the commands and pauses count from the next sentence.
                try:
                    fresh = ses.load_config(state)
                except Exception:
                    fresh = {}
                phrase = config.get('uyandirma_sozu')
                config.update({key: fresh[key] for key in ses.LIVE_SETTINGS if key in fresh})
                if config.get('uyandirma_sozu') != phrase and wake is not None:
                    # Another wake phrase: the small model listens with its grammar from now on.
                    if wake.running:
                        wake.stop()
                    wake = None
                if config.get('uyandirma_sozu') != phrase:
                    wake_retry['broken'] = False
        moment = now()
        if mode == 'kayit' and checking is not None:
            if 'audio' not in checking and moment - recorder.started >= ses.WAKE_AFTER_SN:
                checking['audio'] = join_audio(checking['clip'], recorder.peek())
            if not checking['sent'] and 'audio' in checking and 'model' in loaded:
                # Heard before the model was ready, the check waited here for it: sent before, it
                # came back empty and the phrase was dropped as not said.
                checking['sent'] = True
                if checking.get('bekledi'):
                    # Said to be waiting for the model, which is here now: the sign says what is being
                    # done, where it kept saying "still getting ready" through the check (R2N-4).
                    out(olay='duydu', durum='bakiyor', tur=turn)
                jobs.put({'is': 'dogrula', 'turn': turn, 'audio': checking['audio'], 'son': False, 'hey': checking.get('hey')})
            elif not checking['sent'] and moment - recorder.started > WAKE_MODEL_WAIT_SN:
                log('uyandırma: söz duyuldu, model %d sn içinde hazır olmadı; bırakıldı' % WAKE_MODEL_WAIT_SN)
                drop()
        elif mode == 'kayit':
            if turns[turn].get('yerles') and moment >= turns[turn]['yerles']:
                settle()
            if moment - last_level >= 0.1:
                last_level = moment
                # `konusma`: speech above the room's noise, which a quiet microphone has too.
                out(olay='seviye', deger=loudness(recorder.level), konusma=bool(recorder.spoke))
            spoke_then_quiet = recorder.spoke and moment - recorder.last_voice > float(config['sessizlik_sn'])
            too_long = moment - recorder.started > float(config['en_uzun_sn'])
            if turns[turn]['continuous']:
                if recorder.spoke and (spoke_then_quiet or too_long):
                    piece(recorder.cut(), False)  # the sentence is written, the microphone stays open
                elif not recorder.spoke and moment - recorder.started > float(config['surekli_bekle_sn']):
                    end()  # nobody spoke for a long while: no microphone stays open by itself
            elif spoke_then_quiet or too_long:
                end()
            elif not recorder.spoke and moment - recorder.started > 12:
                end(keep=False)  # nothing said: let the microphone go
        elif mode == 'bos' and wake_on and moment >= wake_retry['at'] and not wake_retry['broken']:
            # Not waited for the dictation's model: the phrase is listened for as soon as its own
            # small model is loaded, and one heard before Whisper is ready waits for it (above).
            if wake is None and wake_loading[0] is None:
                wake_loading[0] = config.get('uyandirma_sozu')
                threading.Thread(target=load_wake, args=(wake_loading[0],), daemon=True).start()
            made = None
            if wake is None:
                try:
                    asked_for, made = wake_made.get_nowait()
                except queue.Empty:
                    pass
                else:
                    wake_loading[0] = None
                    if asked_for != config.get('uyandirma_sozu'):
                        made = None  # the phrase changed while it loaded: loaded again, with its grammar
            if isinstance(made, Exception):
                # The small model would not load (its folder damaged, or a path its library
                # cannot open): no microphone is to blame and trying again changes nothing.
                # Said, and tried again when the wake phrase or always-listen changes.
                log('uyandırma: model açılamadı (%s)' % str(made)[:200])
                wake_retry['broken'] = True
                wake_health('sorun', 'model', 'uyandırma modeli açılamadı; Ayarlar → Sesle yazma\'dan yeniden kur')
            elif made is not None:
                wake = made
            try:
                if wake is None:
                    pass  # its small model would not load: said above
                elif not wake.running and app_awaited(moment):
                    pass
                elif wake.running and FEED is not None and wake.from_app != FEED.usable():
                    # The app connected, or can record again: the microphone is its from now on. Or it no
                    # longer can: the helper's own, at once.
                    log('uyandırma: mikrofonu artık %s tutuyor' % ('uygulama' if FEED.usable() else 'yardımcı'))
                    wake.stop()
                    wake_retry['at'] = moment
                elif not wake.running:
                    wake.start()
                    inputs.update(seen=_inputs_now(), at=moment)
                    if wake_retry['failed']:
                        log('uyandırma: mikrofon yeniden açıldı')
                        wake_retry['failed'] = False
                elif moment - inputs['at'] >= INPUTS_EVERY_SN and inputs_changed(moment):
                    # Another default microphone, or one plugged in: a headset that came after the
                    # helper started (a wireless one as Windows signs in). The stream stays on the
                    # one it opened, and "Pyn" said into the headset was never heard until the
                    # wake phrase was switched off and on. Opened again on the microphone now.
                    log('uyandırma: Windows\'un mikrofonu değişti; yeniden açılıyor')
                    wake.stop()
                    if FEED is not None:
                        FEED.again()
                    _refresh_audio()
                elif wake.stalled(moment):
                    # A headset that went away, a device that is not the microphone, or one Windows
                    # gives only silence (its privacy setting): opened again a little later, the
                    # device list made anew, and the listener told.
                    why = 'sessiz' if wake.stalled(moment) == 'sessiz' else 'mikrofon'
                    log('uyandırma: mikrofondan %s; %d sn sonra yeniden açılacak'
                        % ('yalnız sessizlik geliyor' if why == 'sessiz' else 'ses gelmiyor', wake_retry['wait']))
                    wake.stop()
                    _refresh_audio()
                    wake_retry.update(at=moment + wake_retry['wait'], wait=min(60.0, wake_retry['wait'] * 2), failed=True)
                    wake_health('sorun', why, WAKE_TROUBLE[why])
                else:
                    if moment - wake.last_sound < 1.0:
                        wake_retry['wait'] = 5.0  # it hears: the next trouble starts the waits over
                    if wake.sounded:
                        wake_health('dinliyor')
                    # Whatever the small model heard, the phrase whole or only "not al", Whisper
                    # checks it before a window opens: held to a grammar, the small model takes
                    # talk for the phrase (seen during a game), and a window must not open over it.
                    # "Hey Pyn" is looked for in the listener's own sound instead (HeyEar): nothing is
                    # shown and no other stream opened for the many times it was only talk.
                    wake.looking = 'hey' in loaded and ses.hey_wanted(config)
                    if wake.heard():
                        begin(continuous=True, woke=True, checking={
                            'sent': False, 'hey': bool(ses.wake_verdict(wake.text, ses.HEY_PHRASE))})
                    look = wake.look() if wake.looking and mode == 'bos' else None
                    if look is not None:
                        jobs.put({'is': 'bak', 'turn': None, 'son': False, 'audio': look[0], 'emin': look[1],
                                  'bakildi': now(), 'bitti': now() - look[2]})
            except Exception as exc:
                # The microphone could not be opened (a wireless headset not ready as Windows signs
                # in). It used to switch the wake phrase off until always-listen was switched off and
                # on again; now it is tried again, waiting longer each time, up to a minute.
                log('uyandırma: mikrofon açılamadı (%s); %d sn sonra yeniden denenecek' % (str(exc)[:160], wake_retry['wait']))
                try:
                    if wake is not None and wake.running:
                        wake.stop()
                except Exception:
                    pass
                _refresh_audio()
                wake_retry.update(at=moment + wake_retry['wait'], wait=min(60.0, wake_retry['wait'] * 2), failed=True)
                wake_health('sorun', 'mikrofon', 'mikrofon açılamadı; bağlı ve seçili mi?')
        elif wake is not None and wake.running and not wake_on:
            wake.stop()
            wake_health('kapali')


def trial_wake(state, config, seconds):
    """`--dene-uyandirma N`: the wake listener for N seconds, saying what the small model hears
    and, for a heard "not al", what Whisper writes and whether the window would open."""
    model, what = load_model(state, config)
    try:
        open_ear()
        wake, ear = Wake(state, config), hey_ear(config, what, model, None, own=ses.ses_dir(state) / ses.HEY_OWN)
        wake.looking = ear is not None
        out(olay='dinliyor', model=what, soz=config['uyandirma_sozu'], sn=seconds, mikrofon=_device_name(config))
        wake.start()
        deadline = now() + seconds
        while now() < deadline:
            verdict = wake.heard(lambda text: out(olay='duyulan', metin=text))
            if verdict == 'soz':
                out(olay='karar', karar='soz', duyulan=wake.text, uyanir=True)
                wake.forget()
            elif verdict == 'aday':
                time.sleep(ses.WAKE_AFTER_SN)  # the rest of the phrase, as the listener waits for it
                text = ses.clean_spoken(transcribe(model, wake.clip(), config, threading.Lock(), sure=False), config.get('ipucu'))
                out(olay='karar', karar='aday', duyulan=wake.text, whisper=text,
                    uyanir=ses.wake_heard(text, config['uyandirma_sozu']))
                wake.forget()
            look = wake.look() if wake.looking else None
            if look is not None:
                sure = ear.score(look[0])
                out(olay='karar', karar='bakis', puan=round(sure, 2), uyanir=sure > look[1])
                if sure > look[1]:
                    wake.forget()
            time.sleep(0.05)
        wake.stop()
    finally:
        release(model)
    return 0


def converse(state, config, lines=None, talker=None):
    """`--sohbet`: the desktop app's voice call. Commands and sound arrive on stdin (`lines`), a JSON
    object a line: `{"ses": ...}`, a block of what the app's microphone hears (PushFeed); `{"komut":
    "dinle"}`, listen from now, what came before dropped (Pyn's own voice, the room while it answered);
    with `"hizli": true` the app goes on listening while Pyn answers, so a whole sentence is taken after
    a shorter pause (ses.call_pause);
    `{"komut": "dur"}`, stop listening (Pyn answers); `{"komut": "kapat"}` or the end of stdin, the
    call is over. Events leave on stdout: `yukleniyor`; `hazir` once Whisper is warm (`mikrofon`, the
    setting's name for the app to record from; `konusur`, the languages Pyn's own voice speaks in);
    `dinliyor`; `seviye` ten times a second while it listens; `duydu`, speech and then a pause: it is
    being written; `metin`, what was said (`devam` while one who has not paused is written in pieces);
    `hata`. The model is dictation's; there is no wake listener and no window, and nothing said is
    written anywhere but to the app.

    With Pyn's voice installed (`dogal-ses kur`), `{"soyle": text, "no": n, "dil": "tr"}` says a
    sentence of the answer with it and `{"komut": "sus"}` silences it (Talker). An app that does not
    know them never sends them, and one that does finds `konusur` missing from an older helper's
    `hazir`: it speaks with Windows' voice then."""
    global FEED
    feed = FEED = PushFeed()
    commands = queue.Queue()
    if talker is None:
        talker = Talker(state, ses.natural_languages(state))
    voiced, spoken = threading.Event(), []

    def warm_voice():
        try:
            spoken.extend(talker.warm())
        finally:
            voiced.set()

    talker.start()  # without a voice too: a sentence sent anyway is answered (`soylenemedi`), not left waiting
    if talker.languages:
        threading.Thread(target=warm_voice, daemon=True).start()
    else:
        voiced.set()

    def read():
        for line in (_stdin_lines() if lines is None else lines):
            try:
                said = json.loads(line)
            except ValueError:
                continue
            if not isinstance(said, dict):
                continue
            if 'ses' in said:
                feed.push(said['ses'])  # here, on the reading thread: the recorder's guard keeps each block whole
            elif 'soyle' in said:
                # Here too: a sentence is not held behind the listening loop's commands.
                number = said.get('no')
                if isinstance(said['soyle'], str) and isinstance(number, int) and not isinstance(number, bool):
                    talker.say(said['soyle'], number, said.get('dil') if said.get('dil') in ses.PYN_LANGUAGES else 'tr')
            elif said.get('komut') == 'sus':
                talker.hush()
            elif said.get('komut'):
                commands.put(said)
        commands.put({'komut': 'kapat'})

    threading.Thread(target=read, daemon=True).start()
    out(olay='yukleniyor')
    loaded, lock, ready, jobs = {}, threading.Lock(), threading.Event(), queue.Queue()

    def load():
        try:
            started = now()
            model, what = load_model(state, config, lambda done, total: out(olay='indiriliyor', mb=done >> 20, toplam=total >> 20))
            warm(model, config, what, lock)
            loaded['model'] = model
            log('süre: sohbet için model hazır, %s, %.1f sn' % (what, now() - started))
            voiced.wait(VOICE_WAIT_SN)  # it loads beside Whisper, in far less time
            out(olay='hazir', aciklama=what, mikrofon=config.get('mikrofon'), konusur=list(spoken))
        except Exception as exc:
            log('sohbet: model açılamadı: %s: %s' % (type(exc).__name__, str(exc)[:300]))
            kind, sentence = ses.load_trouble(exc)
            out(olay='hata', neden='model', tur=kind, mesaj=sentence)
        finally:
            ready.set()

    def write():
        while True:
            job = jobs.get()
            if job is None:
                return
            ready.wait()
            draft = job.get('taslak')
            if 'model' not in loaded or ('turn' not in job and draft['atildi']):
                continue
            try:
                text = draft['metin'] if draft is not None else None
                if text is None:
                    started = now()
                    text = ses.clean_spoken(transcribe(loaded['model'], job['audio'], config, lock), config.get('ipucu'))
                    loaded['sure'] = now() - started
                if 'turn' not in job:
                    draft['metin'] = text
                    continue
                out(olay='metin', metin=text, tur=job['turn'], devam=job['devam'])
            except Exception as exc:
                log('sohbet: yazılamadı: %s' % str(exc)[:300])
                if 'turn' not in job:
                    continue  # a draft: the sentence itself is tried once it is over
                out(olay='metin', metin='', tur=job['turn'], devam=job['devam'], hata=str(exc)[:300])

    threading.Thread(target=load, daemon=True).start()
    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    recorder, listening, turn, last_level, quick = Recorder(config), False, 0, 0.0, False
    draft = None  # what was said up to this pause, being written while it goes on
    try:
        while True:
            try:
                command = commands.get(timeout=0.03)
            except queue.Empty:
                command = None
            name = command.get('komut') if command else None
            if name == 'kapat':
                break
            if draft is not None and (name in ('dinle', 'dur') or draft['ses'] != recorder.last_voice):
                draft['atildi'], draft = True, None  # they spoke on, or it is not listened to
            if name == 'dinle':
                quick = command.get('hizli') is True
                if recorder.stream is None:
                    recorder.start()
                else:
                    recorder.cut()
                listening = True
                out(olay='dinliyor')
            elif name == 'dur':
                if recorder.stream is not None:
                    recorder.stop()
                listening = False
            if not listening or recorder.stream is None:
                continue
            moment = now()
            quiet = moment - recorder.last_voice
            if moment - last_level >= 0.1:
                last_level = moment
                # `sustu`: how long the voice heard has been quiet, by which the app knows Pyn's own echo.
                out(olay='seviye', deger=loudness(recorder.level), konusma=bool(recorder.spoke),
                    **({'sustu': round(quiet, 2)} if recorder.spoke else {}))
            if recorder.spoke and draft is None and quiet > CALL_DRAFT_SN and loaded.get('sure', 0.0) <= CALL_DRAFT_SLOW_SN:
                draft = {'ses': recorder.last_voice, 'metin': None, 'atildi': False}
                jobs.put({'taslak': draft, 'audio': recorder.so_far()})
            words_so_far = draft['metin'] if draft is not None else None
            if recorder.spoke and quiet > (ses.CALL_PAUSE_SN if words_so_far is None else ses.call_pause(words_so_far, quick)):
                turn += 1
                jobs.put({'turn': turn, 'audio': recorder.cut(), 'devam': False, 'taslak': draft})
                draft = None
                out(olay='duydu', tur=turn)
            elif recorder.spoke and draft is None and moment - recorder.started > CALL_LONGEST_SN:
                jobs.put({'turn': turn + 1, 'audio': recorder.cut(), 'devam': True})
            elif not recorder.spoke and moment - recorder.started > CALL_QUIET_SN and quiet > ses.CALL_PAUSE_SN:
                recorder.cut()  # only the room: not kept
    finally:
        if recorder.stream is not None:
            recorder.stop()
        feed.close()
        FEED = None
        jobs.put(None)
        talker.stop()
        writer.join(5)
        if 'model' in loaded:
            release(loaded['model'])
    return 0


def rehearse(state, config, lines=None):
    """`--deneme`: the settings' "Sesi dene". The app's microphone comes in on stdin (`lines`), a JSON object a
    line, as a call's does (`{"ses": ...}`), with what the person tries: `{"komut": "soz"}`, "Hey Pyn" said and
    how surely it was recognised; `yaz`, one sentence written; `ogren`, their own "Hey Pyn" said HEY_LESSONS times,
    then `siradan`, ordinary words read for HEY_TALK_SN, and it is learnt; `unut`, what was learnt taken back;
    `dur`, nothing tried; `kapat`, or the end of stdin, it is over.

    Events: `yukleniyor` (`mikrofon`, the setting's name for the app to record from); `seviye` ten times a second,
    whatever is tried; `hazir` (`soz`, whether "Hey Pyn" can be tried here; `ogretildi`, when it was learnt);
    `yazar` once the dictation's model is there too, and a sentence can be written;
    `soz` (`puan` 0 to 1, `acar`, whether the window would open); `ornek` (`no` of `gerek`, or `neden`, why that one
    does not count: 'uzun', 'kisa'); `siradan` (`sn` of `gerek`); `ogrendi` (`once` and `sonra`, how many of the
    `kac` said open the window before and after; `kaydedildi`); `unutuldu`; `yaziliyor` and `metin`; `hata`.
    The sound is kept in memory while it is tried and nowhere else."""
    global FEED
    feed = FEED = PushFeed()
    commands, written, peak = queue.Queue(), queue.Queue(), [0.0]

    def read():
        for line in (_stdin_lines() if lines is None else lines):
            try:
                said = json.loads(line)
            except ValueError:
                continue
            if isinstance(said, dict) and 'ses' in said:
                feed.push(said['ses'])
            elif isinstance(said, dict) and said.get('komut'):
                commands.put(said['komut'])
        commands.put('kapat')

    def loud(block, *_rest):
        peak[0] = max(peak[0], float(abs(block).max()) if len(block) else 0.0)

    feed.add(loud)
    out(olay='yukleniyor', mikrofon=config.get('mikrofon'))
    threading.Thread(target=read, daemon=True).start()
    loaded, lock = {}, threading.Lock()

    def load():
        fetched = lambda done, total: out(olay='indiriliyor', mb=done >> 20, toplam=total >> 20)
        # "Hey Pyn" first: its models are small, and the one that writes takes a processor a while.
        hey = dict(config, uyandirma_sozu=ses.HEY_PHRASE)
        ear = hey_ear(hey, '', None, None, fetched, ses.ses_dir(state) / ses.HEY_OWN)
        if ear is not None and open_ear():
            try:
                loaded['wake'] = Wake(state, hey)
                loaded['wake'].looking = True
                loaded['ear'] = ear
            except Exception as exc:
                log('deneme: uyandırma modeli açılamadı (%s)' % str(exc)[:200])
        out(olay='hazir', soz='ear' in loaded, ogretildi=ear.net.taught if 'ear' in loaded else None)
        try:
            model, what = load_model(state, config, fetched)
            warm(model, config, what, lock)
            loaded['model'] = model
            out(olay='yazar', aciklama=what)
        except Exception as exc:
            log('deneme: model açılamadı: %s: %s' % (type(exc).__name__, str(exc)[:300]))
            kind, sentence = ses.load_trouble(exc)
            out(olay='hata', neden='model', tur=kind, mesaj=sentence)

    def write(audio):
        try:
            written.put({'metin': ses.clean_spoken(transcribe(loaded['model'], audio, config, lock), config.get('ipucu'))})
        except Exception as exc:
            written.put({'metin': '', 'hata': str(exc)[:300]})

    threading.Thread(target=load, daemon=True).start()
    recorder, mode, last_level = Recorder(config), None, 0.0
    # What is being said now: the moments looked at in it. The phrase as said so far, each with how sure it had to
    # be; the ordinary words' moments; and how much of them the app was last told.
    looks, lessons, talk, told = [], [], [], 0.0

    def stop():
        nonlocal mode, looks
        if recorder.stream is not None:
            recorder.stop()
        if 'wake' in loaded and loaded['wake'].running:
            loaded['wake'].stop()
        mode, looks = None, []

    def opens(last):
        """How many of the phrases said open the window with these last layers."""
        net = loaded['ear'].net
        return sum(1 / (1 + math.exp(-net.weigh(inside, last))) > sure for inside, sure in lessons)

    def learn():
        net = loaded['ear'].net
        last = net.learn([inside for inside, _sure in lessons], [inside for inside, _sure in talk])
        before, after = opens(net.last), opens(last)
        wrong = lambda layers: sum(1 / (1 + math.exp(-net.weigh(inside, layers))) > sure for inside, sure in talk)
        # Kept only where it helps: no phrase lost, and their other words open the window no more than before.
        good = after >= before and wrong(last) <= wrong(net.born)
        if good:
            net.keep(last, once=before, sonra=after, kac=len(lessons))
        out(olay='ogrendi', once=before, sonra=after, kac=len(lessons), kaydedildi=good, ogretildi=net.taught)

    def heard():
        """The wake listener's sound, for the phrase tried or taught and the words read beside it."""
        nonlocal looks, told
        wake, ear = loaded['wake'], loaded['ear']
        wake.heard()
        look = wake.look()
        if look is not None:
            inside = ear.net.inside(ear.features(look[0]))
            looks.append((inside, look[1], 1 / (1 + math.exp(-ear.net.weigh(inside, ear.net.last)))))
        if mode == 'siradan':
            talk.extend((inside, sure) for inside, sure, _puan in looks)
            looks = []
            seconds = round(wake.voiced / RATE, 1)
            if seconds - told >= 0.5 or (seconds >= ses.HEY_TALK_SN and told < ses.HEY_TALK_SN):
                told = seconds
                out(olay='siradan', sn=min(seconds, ses.HEY_TALK_SN), gerek=ses.HEY_TALK_SN)
            if seconds >= ses.HEY_TALK_SN and not wake.looks:
                stop()
                learn()
            return
        if wake.voice is None or wake.looks or wake.silent < 0.7 * RATE:
            return
        length, said, looks = (wake.voice[1] - wake.voice[0]) / RATE, looks, []
        wake.voice = None
        best = max(said, key=lambda one: one[2] - one[1], default=None)
        if mode == 'soz':
            out(olay='soz', puan=round(best[2], 2) if best else 0.0, acar=bool(best and best[2] > best[1]), sn=round(length, 2))
        elif best is None or not LESSON_SN[0] <= length <= LESSON_SN[1]:
            out(olay='ornek', no=len(lessons), gerek=ses.HEY_LESSONS, neden='uzun' if length > LESSON_SN[1] else 'kisa')
        else:
            lessons.append((best[0], best[1]))
            out(olay='ornek', no=len(lessons), gerek=ses.HEY_LESSONS, acar=best[2] > best[1])
            if len(lessons) >= ses.HEY_LESSONS:
                stop()  # the ordinary words next, once the person is ready for them

    try:
        while True:
            try:
                name = commands.get(timeout=0.03)
            except queue.Empty:
                name = None
            if name == 'kapat':
                break
            if name in ('soz', 'yaz', 'ogren', 'siradan', 'dur'):
                stop()
                if name in ('soz', 'ogren', 'siradan') and 'ear' in loaded and (name != 'siradan' or len(lessons) >= ses.HEY_LESSONS):
                    if name == 'ogren':
                        lessons.clear()
                    talk.clear()
                    told, mode = 0.0, name
                    loaded['wake'].start()
                elif name == 'yaz' and 'model' in loaded:
                    mode = name
                    recorder.start()
                out(olay='dinliyor', ne=mode)
            elif name == 'unut' and 'ear' in loaded:
                loaded['ear'].net.forget()
                out(olay='unutuldu')
            moment = now()
            if moment - last_level >= 0.1:
                last_level, high, peak[0] = moment, peak[0], 0.0
                out(olay='seviye', deger=loudness(high))
            if mode in ('soz', 'ogren', 'siradan'):
                heard()
            elif mode == 'yaz':
                if recorder.spoke and moment - recorder.last_voice > float(config['sessizlik_sn']):
                    audio, mode = recorder.stop(), None
                    out(olay='yaziliyor')
                    threading.Thread(target=write, args=(audio,), daemon=True).start()
                elif not recorder.spoke and moment - recorder.started > 12:
                    stop()
                    out(olay='metin', metin='', neden='sessiz')
            try:
                out(olay='metin', **written.get_nowait())
            except queue.Empty:
                pass
    finally:
        stop()
        feed.close()
        FEED = None
        if 'model' in loaded:
            release(loaded['model'])
    return 0


class Side:
    """One side of a meeting (meet): its sound cut into pieces of speech by its own pauses. Everything is
    counted in samples, not by the clock: a piece says when in the meeting it was spoken however late
    its sound is read, and an hour's sound given in a minute is cut as it was live."""

    def __init__(self):
        self.floor = MEET_FLOOR
        self.ear = None
        self._begin(0.0)

    def _begin(self, at, rest=None):
        """A new piece from `at` (seconds into the meeting) on; `rest`, sound of it already heard."""
        self.began, self.blocks, self.levels, self.count = at, [], [], 0
        self.loud, self.run_from, self.voice_from, self.voice_to = 0, 0, None, None
        if self.ear is None and SPEECH_NET is not None:
            self.ear = Ear(SPEECH_NET)
        if rest is not None:
            for start in range(0, len(rest), MEET_BLOCK):
                self._hear(rest[start:start + MEET_BLOCK])

    def _hear(self, block):
        # Speech as the Recorder tells it: clearly above the room's noise, without a break.
        level = float((block ** 2).mean() ** 0.5)
        at = self.count
        self.blocks.append(block)
        self.levels.append(level)
        self.count += len(block)
        self.floor = min(level, self.floor * 1.02 + 1e-6)
        if self.ear.hears(block) if self.ear is not None else level > max(0.0025, self.floor * 5):
            self.loud += 1
            if self.loud == 1:
                self.run_from = at
            if self.loud >= 3 and self.count - self.run_from >= MIN_VOICE_SN * RATE and self.voice_from is None:
                self.voice_from = self.run_from
            self.voice_to = self.count
        else:
            self.loud = 0

    def take(self, sound, at):
        """Sound that began `at` seconds into the meeting; the pieces it finished, `(samples, from, to)`."""
        done = []
        if self.count and at - (self.began + self.count / RATE) > MEET_GAP_SN:
            done += self.end()  # the sound stopped for a while: what follows is not joined to it
        for start in range(0, len(sound), MEET_BLOCK):
            if not self.count:
                self.began = at + start / RATE
            self._hear(sound[start:start + MEET_BLOCK])
            if self.voice_from is None:
                if self.count > MEET_QUIET_SN * RATE and not self.loud:
                    self._keep_last()
                continue
            quiet, length = (self.count - self.voice_to) / RATE, (self.count - self.voice_from) / RATE
            if quiet >= (MEET_PAUSE_SN if length < MEET_LONG_SN else MEET_SOON_SN):
                done += self.cut()
            elif length >= MEET_LONGEST_SN:
                done += self.cut(self._quietest())
        return done

    def end(self):
        """What was said so far, and nothing carried on: a pause of the meeting, or its end."""
        done = self.cut()
        self._begin(0.0)
        return done

    def _quietest(self):
        """Where one who does not pause is cut: the quietest moment of the last seconds, not inside a word."""
        first = max(1, len(self.levels) - int(MEET_LOOK_SN * RATE / MEET_BLOCK))
        at = min(range(first, len(self.levels) - 1), key=lambda i: sum(self.levels[i - 1:i + 2]))
        return sum(len(block) for block in self.blocks[:at])

    def _keep_last(self):
        # Nobody speaks: only the moment before the next word is kept.
        kept = join_audio(*self.blocks)[-int(LEAD_SN * RATE):]
        self._begin(self.began + (self.count - len(kept)) / RATE, kept)

    def cut(self, upto=None):
        """What was said so far as a piece, in a list; none where nobody spoke. `upto` (samples), the rest goes on."""
        if self.voice_from is None:
            self._begin(self.began + self.count / RATE)
            return []
        sound, first = join_audio(*self.blocks), max(0, self.voice_from - int(LEAD_SN * RATE))
        last = min(self.voice_to + int(TAIL_SN * RATE), self.count if upto is None else upto)
        piece = (sound[first:last], self.began + self.voice_from / RATE, self.began + min(self.voice_to, last) / RATE)
        if upto is None:
            self._keep_last()
        else:
            self._begin(self.began + upto / RATE, sound[upto:])
        return [piece]


def meet(state, config, lines=None):
    """`--toplanti`: a meeting written down for the desktop app. Its sound arrives on stdin (`lines`), a
    JSON object a line: `{"ses": …, "kim": "ben" | "karsi", "an": 12.3}`, a block of the microphone or of
    what the computer plays, and when in the meeting it began, in seconds. Each side is cut by its own
    pauses (Side) and the pieces are written one after another by dictation's Whisper, silence never given
    to it. `{"komut": "dur"}` ends the pieces being spoken (a pause of the meeting); `bitir`, the meeting is
    over: what waits is written, then `bitti`. The end of stdin, or `kapat`, gives up what waits.

    Events: `yukleniyor` (`mikrofon`, the setting's name for the app to record from); `hazir`; `metin`, a
    piece written (`no`, `kim`, `bas` and `son` in seconds); `atlandi`, one that could not be; `geride`,
    how many seconds of speech wait to be written, as it changes; `dolu`, more waits than is kept
    (MEET_WAITING_SN), and no more sound is taken; `hata`. The sound is kept in memory until it is
    written and nowhere else; what was said goes only to the app."""
    import numpy as np
    # The microphone at once, not once Whisper is ready: the meeting is recorded from its first second.
    out(olay='yukleniyor', mikrofon=config.get('mikrofon'))
    sides, jobs, lock = {one: Side() for one in MEET_SIDES}, queue.Queue(), threading.Lock()
    waits = {'sn': 0.0, 'soylenen': 0}
    guard, given_up, full = threading.Lock(), threading.Event(), False

    def wait_for(seconds):
        with guard:
            waits['sn'] = max(0.0, waits['sn'] + seconds)
            told = int(waits['sn'] / MEET_TOLD_SN) * int(MEET_TOLD_SN)
            if told != waits['soylenen']:
                waits['soylenen'] = told
                out(olay='geride', sn=told)
            return waits['sn']

    def write():
        try:
            started = now()
            model, what = load_model(state, config, lambda done, total: out(olay='indiriliyor', mb=done >> 20, toplam=total >> 20))
            warm(model, config, what, lock)
            log('süre: toplantı için model hazır, %s, %.1f sn' % (what, now() - started))
            out(olay='hazir', aciklama=what)
        except Exception as exc:
            log('toplantı: model açılamadı: %s: %s' % (type(exc).__name__, str(exc)[:300]))
            kind, sentence = ses.load_trouble(exc)
            out(olay='hata', neden='model', tur=kind, mesaj=sentence)
            return
        number = 0
        try:
            while True:
                job = jobs.get()
                if job is None or given_up.is_set():
                    return
                who, sound, begins, ends = job
                try:
                    text = ses.clean_spoken(transcribe(model, sound.astype('float32') / 32767.0, config, lock), config.get('ipucu'))
                    if text:
                        number += 1
                        out(olay='metin', no=number, kim=who, bas=round(begins, 1), son=round(ends, 1), metin=text)
                except Exception as exc:
                    log('toplantı: yazılamadı: %s' % str(exc)[:300])
                    out(olay='atlandi', kim=who, bas=round(begins, 1), son=round(ends, 1), neden=str(exc)[:300])
                wait_for(-len(sound) / RATE)
        finally:
            release(model)

    writer = threading.Thread(target=write, daemon=True)
    writer.start()

    def give(who, pieces):
        waiting = 0.0
        for sound, begins, ends in pieces:
            # Kept as 16-bit while it waits: half the memory (a minute is 1.9 MB).
            jobs.put((who, (np.clip(sound, -1.0, 1.0) * 32767).astype('int16'), begins, ends))
            waiting = wait_for(len(sound) / RATE)
        return waiting

    over = False
    for line in (_stdin_lines() if lines is None else lines):
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if not isinstance(said, dict):
            continue
        who, at = said.get('kim'), said.get('an')
        if 'ses' in said:
            sound = pushed(said['ses'])
            if full or sound is None or who not in sides or not isinstance(at, (int, float)) or isinstance(at, bool):
                continue
            if give(who, sides[who].take(sound, float(at))) > MEET_WAITING_SN:
                full = True
                out(olay='dolu')
        elif said.get('komut') in ('dur', 'bitir'):
            for one, side in sides.items():
                give(one, side.end())
            if said['komut'] == 'bitir':
                over = True
                break
        elif said.get('komut') == 'kapat':
            break
    if not over:
        given_up.set()
    jobs.put(None)
    writer.join(None if over else 5)
    if over:
        out(olay='bitti')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', required=True)
    parser.add_argument('--scripts', required=True)
    parser.add_argument('--indir', action='store_true')
    parser.add_argument('--dene', type=float)
    parser.add_argument('--dene-uyandirma', type=float)
    parser.add_argument('--dosya')
    parser.add_argument('--sohbet', action='store_true')
    parser.add_argument('--toplanti', action='store_true')
    parser.add_argument('--deneme', action='store_true')
    parser.add_argument('--konus-dene', action='store_true')
    args = parser.parse_args(argv)
    keep_speed()  # heard and written at full speed on a laptop's battery too
    global ses, THREADS
    sys.path.insert(0, args.scripts)
    import beyin_v3_ses as engine_ses  # standard library only
    ses = engine_ses
    state = Path(args.state)
    config = ses.load_config(state)
    THREADS = ses.cpu_threads(state)
    dosya = os.path.abspath(args.dosya) if args.dosya else None
    # The voice folder is this helper's working folder: the models in it are opened by paths
    # relative to it where the absolute ones have letters the native libraries cannot open (_here).
    home = ses.ses_dir(state)
    home.mkdir(parents=True, exist_ok=True)
    os.chdir(home)
    if args.indir:
        progress = ses.ses_dir(state) / ses.PROGRESS_FILE

        def downloading(done, total):
            # For `kur`, which reads it while this runs (its steps say "%40 (210 / 484 MB)"); the moment
            # and this helper's number, for it to end a download that has stopped coming (ses.stall_watch).
            try:
                progress.write_text(json.dumps({'mb': done >> 20, 'toplam': total >> 20, 'pid': os.getpid(), 'at': time.time()}),
                                    encoding='utf-8')
            except OSError:
                pass
        try:
            # On `kur`'s last try a cut download goes to the processor as before: a working install over none.
            model, what = load_model(state, config, downloading, fetching=os.environ.get(ses.LAST_TRY_ENV) != '1')
            # Fetched now, with the model, not when the listener first starts. One that would not come
            # was only in isci.log: `kur` said it was ready and every "Hey Pyn" waited on the big model.
            checker = checker_for(config, what, downloading)
            if ((checker_wanted(what) and checker is None)
                    or (ses.hey_wanted(config) and hey_ear(config, what, model, checker, downloading) is None)):
                print(json.dumps({'dogrulayici': 'yok'}), flush=True)
            if '(ekran kartı' in what:
                # How long the card takes for a second of sound, its pipelines built: one slower than
                # the processor's quick model is not kept (`kur`, SLOW_CARD_SN).
                try:
                    print(json.dumps({'sure_sn': round(card_seconds(model, config), 2)}), flush=True)
                except Exception as exc:
                    print('Kartın hızı ölçülemedi: ' + str(exc)[:200], file=sys.stderr, flush=True)
        finally:
            progress.unlink(missing_ok=True)
        release(model)
        print(what, flush=True)
        return 0
    if args.dene:
        open_ear()
        model, what = load_model(state, config)
        try:
            recorder = Recorder(config)
            recorder.start()
            time.sleep(args.dene)
            audio = recorder.stop()
            started = time.time()
            text = transcribe(model, audio, config, threading.Lock())
        finally:
            release(model)
        print(json.dumps({'metin': text, 'model': what, 'sure_sn': round(time.time() - started, 2)}, ensure_ascii=False), flush=True)
        return 0
    if args.dene_uyandirma:
        return trial_wake(state, config, args.dene_uyandirma)
    if dosya:
        return transcribe_path(state, config, dosya)
    if args.deneme:
        return rehearse(state, config)
    # Beside the start, not before it: until it is there loudness decides, and nobody waits for it.
    threading.Thread(target=open_ear, daemon=True).start()
    if args.sohbet:
        return converse(state, config)
    if args.toplanti:
        return meet(state, config)
    if args.konus_dene:
        return try_voices(state)
    return serve(state, config)


if __name__ == '__main__':
    sys.exit(main())
'''


if __name__ == '__main__':
    sys.exit(main())
