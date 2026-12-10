import { strict as assert } from 'node:assert';
import test from 'node:test';
import { ENGINE_CODES, ENGINE_SENTENCES, engineFailureText, engineSentence, readEngineError } from '../shared/engineError';

/**
 * What the vault's engine says when a command fails, said to the person
 * (shared/engineError.ts): the JSON line it ends with is read, never shown.
 */

/** As beyin.py and install_v3.py write it: `json.dumps(..., ensure_ascii=True)`, every Turkish letter escaped. */
const asPython = (value: Record<string, unknown>) => JSON.stringify(value).replace(/[\u0080-\uffff]/g, (one) => `\\u${one.charCodeAt(0).toString(16).padStart(4, '0')}`);

test('the engine’s JSON line is read whole: its letters come back, and nothing of the JSON is shown', () => {
  const line = asPython({ error: 'RuntimeError', message: 'Paketler yüklenemedi: ağ yok' });
  assert.match(line, /\\u00fc/, 'escaped, as the engine writes it');
  const text = engineFailureText(`Uyari: bir şey\n${line}\n`, 'tr');
  assert.equal(text, 'Paketler yüklenemedi: ağ yok');
  assert.doesNotMatch(text ?? '', /[{}"\\]/);
});

test('a long message is read before it is cut: an escaped pip error longer than a toast is not shown as broken JSON', () => {
  const long = `Sesle yazma kurulamadı: ${'ş'.repeat(700)}`;
  const line = asPython({ error: 'SetupError', message: long });
  assert.ok(line.length > 4000);
  const text = engineFailureText(line, 'tr') ?? '';
  assert.ok(text.startsWith('Sesle yazma kurulamadı: şşş'));
  assert.ok(text.length <= 400 && text.endsWith('…'));
});

test('a failure that names itself is said in the window’s language: the engine’s own Turkish sentence, or the English one', () => {
  const line = asPython({ error: 'SetupError', message: 'Sesle yazma kurulamadı: indirirken internete bağlanılamadı.', code: 'voice_network' });
  assert.equal(engineFailureText(line, 'tr'), 'Sesle yazma kurulamadı: indirirken internete bağlanılamadı.');
  assert.equal(engineFailureText(line, 'en'), ENGINE_SENTENCES.voice_network.en);
  assert.equal(readEngineError(line)?.code, 'voice_network');
  assert.equal(readEngineError(line)?.named, true);
});

test('an engine from before the codes is known by its English words, and said in either language', () => {
  const busy = asPython({ error: 'ValueError', message: 'runtime/updater busy; retry after active work finishes' });
  assert.equal(readEngineError(busy)?.code, 'updater_busy');
  assert.equal(engineFailureText(busy, 'tr'), ENGINE_SENTENCES.updater_busy.tr);
  assert.equal(engineFailureText(busy, 'en'), ENGINE_SENTENCES.updater_busy.en);
  const legacy = asPython({ error: 'ValueError', message: 'Customized legacy runner requires review .claude/scripts/flush.py' });
  assert.equal(readEngineError(legacy)?.code, 'legacy_review');
  assert.match(engineFailureText(legacy, 'tr') ?? '', /\(\.claude\/scripts\/flush\.py\)/, 'the file it names is said');
  assert.match(engineFailureText(legacy, 'en') ?? '', /\(\.claude\/scripts\/flush\.py\)/);
  assert.equal(readEngineError(asPython({ error: 'ValueError', message: 'unsupported Python runtime' }))?.code, 'python_too_old');
  assert.equal(readEngineError(asPython({ error: 'ValueError', message: 'Pending installation; run installed beyin.py recover or rollback first' }))?.code, 'pending_journal');
  assert.equal(readEngineError(asPython({ error: 'ValueError', message: 'runtime belongs to another vault' }))?.code, 'vault_moved');
  assert.equal(readEngineError(asPython({ error: 'ValueError', message: 'update conflict: managed target changed .claude/settings.local.json' }))?.code, 'update_conflict');
  assert.equal(readEngineError(asPython({ error: 'ValueError', message: 'migration marker changed; rollback conflict' }))?.code, 'rollback_conflict');
  // pip's words, inside the old voice setup's Turkish, and urllib's as a traceback's last line.
  assert.equal(readEngineError(asPython({ error: 'RuntimeError', message: 'Paketler yüklenemedi: ERROR: No matching distribution found for faster-whisper>=1.2' }))?.code, 'network');
  assert.equal(readEngineError('Traceback (most recent call last):\n  ...\nurllib.error.URLError: <urlopen error [Errno 11001] getaddrinfo failed>')?.code, 'network');
  assert.equal(readEngineError(asPython({ error: 'OSError', message: '[Errno 28] No space left on device' }))?.code, 'disk_full');
});

test('an update stopped by many files changed by hand is said whole, with where a skill’s own text goes', () => {
  const copies = ['.agents', '.claude', '.kiro'].flatMap((root) => ['beyin', 'beyin-doktor'].map((skill) => `${root}/skills/${skill}/SKILL.md`));
  const message =
    `Cortex'in yönettiği şu dosyalar elle değiştirilmiş: ${copies.join(', ')}, .claude/settings.local.json. Hiçbirinin üzerine yazılmadı. ` +
    'Beceriye eklediğin metni `.agents/skills-local/<beceri-adı>.md` dosyasına taşı ve beceri dosyalarını kurulu haline döndür; Cortex bu eki beceriyle birlikte okur. Sonra yeniden dene.';
  assert.ok(message.length > 400);
  const line = asPython({ error: 'ValueError', message, code: 'update_conflict' });
  assert.equal(engineFailureText(line, 'tr'), message, 'not cut at 400: the next step is at its end');
  const english = engineFailureText(line, 'en') ?? '';
  assert.match(english, /\(\.agents\/skills\/beyin\/SKILL\.md\)/, 'the first file it names');
  assert.match(english, /skills-local/);
});

test('anything else is the engine’s sentence with its hint, or the line as it came; a code no one knows is no code', () => {
  assert.equal(engineFailureText(asPython({ error: 'ValueError', message: 'laya_shadow_only', hint: 'Laya yalniz golge modda calisir.' }), 'en'), 'laya_shadow_only Laya yalniz golge modda calisir.');
  assert.equal(engineFailureText('bilinmeyen komut', 'en'), 'bilinmeyen komut');
  assert.equal(engineFailureText(asPython({ error: 'ValueError', message: 'x', code: 'made_up' }), 'tr'), 'x');
  assert.equal(engineFailureText(asPython({ error: 'KeyError' }), 'en'), 'Cortex’s engine failed (KeyError).');
  assert.equal(engineFailureText('', 'tr'), null);
  // A sentence already said is said again as it is: reading twice changes nothing.
  const once = engineFailureText(asPython({ error: 'ValueError', message: 'runtime/updater busy; retry after active work finishes' }), 'en') ?? '';
  assert.equal(engineFailureText(once, 'en'), once);
});

test('no JSON is ever the sentence: a line cut short is read for what it still says, and JSON that is not an error is passed over', () => {
  const line = asPython({ error: 'SetupError', message: 'Sesle yazma kurulamadı: indirirken bağlantı koptu.', code: 'voice_network' });
  // Its end lost (a program stopped mid-line), cut inside an escape: the sentence up to there, its letters whole.
  const ended = line.slice(0, line.indexOf('\\u0131') + 4);
  assert.equal(readEngineError(ended)?.message, 'Sesle yazma kurulamad');
  assert.equal(readEngineError(ended)?.type, 'SetupError');
  // Its start lost (a buffer that keeps the last of what was written): the code it names still says it.
  const started = line.slice(line.indexOf('kopt'));
  assert.equal(readEngineError(started)?.code, 'voice_network');
  assert.equal(engineFailureText(started, 'tr'), ENGINE_SENTENCES.voice_network.tr);
  assert.equal(engineFailureText(started, 'en'), ENGINE_SENTENCES.voice_network.en);
  // A result or a warning written as JSON is no sentence: the words before it are, or nothing is.
  assert.equal(engineFailureText('Islem tamamlanamadi.\n{"source_sync": {"status": "degraded"}}', 'tr'), 'Islem tamamlanamadi.');
  assert.equal(readEngineError('{"source_sync": {"status": "degraded"}}'), null);
  assert.equal(readEngineError('y\\u00fckle\\u015fmedi"}'), null, 'a piece with nothing of the engine’s left in it');
  for (const text of [ended, started, '{"source_sync": {}}', 'kurulama\\u0131"}']) {
    assert.doesNotMatch(engineFailureText(text, 'tr') ?? '', /[{}"]|\\u/, text);
  }
});

test('a line that only looks escaped is words: a Windows path is said as it came, and what failed is read near the end', () => {
  // A user folder named like an escape (u1234…, as some workplaces name them), in Python's single quotes: not JSON.
  const path = "PermissionError: [WinError 5] Access is denied: 'C:\\Users\\u1234567\\AppData\\Local\\beyin-v3'";
  assert.equal(engineFailureText(`Traceback (most recent call last):\n  ...\n${path}`, 'en'), path);
  // A connection tried again long before is not why a command failed at its end.
  const retried = `WARNING: Retrying after connection broken by NewConnectionError: Failed to establish a new connection\n${'x'.repeat(9000)}\nKurulum durdu: CUDA bulunamadı.`;
  assert.equal(readEngineError(retried)?.code, null);
  assert.equal(engineFailureText(retried, 'tr'), 'Kurulum durdu: CUDA bulunamadı.');
});

test('every failure the engine names is said in Turkish and in English', () => {
  for (const code of ENGINE_CODES) {
    const said = ENGINE_SENTENCES[code];
    assert.ok(said.tr.trim() && said.en.trim(), code);
    assert.notEqual(said.tr, said.en, code);
    assert.doesNotMatch(said.tr, /[\u00e2\u00c2]/, 'written as the rest of the window writes it');
    assert.equal(engineSentence({ type: 'ValueError', code, message: '', hint: null, named: false, given: null }, 'en'), said.en.replace('{file}', ''));
  }
});

test('Python’s own last words are not the sentence: a module’s exception is named, a script it could not open is said, no path shown', () => {
  // 29 October: a package that was not a zip showed "zipfile.BadZipFile: File is not a zip file" in the Turkish window,
  // and a missing installer the whole python.exe and script paths.
  const zip = 'Traceback (most recent call last):\n  File "x.py", line 3\nzipfile.BadZipFile: File is not a zip file';
  assert.match(engineFailureText(zip, 'tr') ?? '', /^Cortex’in motoru açıklamadığı bir hatayla durdu \(BadZipFile\)/);
  assert.match(engineFailureText(zip, 'en') ?? '', /^Cortex’s engine stopped with an error it does not explain \(BadZipFile\)/);
  const script = "C:\\Python312\\python.exe: can't open file 'C:\\Temp\\cortex-kurulum-1\\scripts\\install_v3.py': [Errno 2] No such file or directory";
  const said = engineFailureText(script, 'tr') ?? '';
  assert.match(said, /gereken bir dosya yok/);
  assert.doesNotMatch(said, /Temp|python\.exe|install_v3/);
  // A built-in error with what it was refused still says it, and a sentence of the engine's own is left as it is.
  assert.match(engineFailureText("PermissionError: [WinError 5] Access is denied: 'C:\\x'", 'en') ?? '', /^PermissionError/);
  assert.equal(engineFailureText('bilinmeyen komut', 'en'), 'bilinmeyen komut');
});

test('A download that timed out or was cut off is said as the connection, not as an error to install the app again for', () => {
  // 30 October: pip's "Read timed out." on a slow connection told the person to install the app again.
  for (const line of [
    "pip._vendor.urllib3.exceptions.ReadTimeoutError: HTTPSConnectionPool(host='files.pythonhosted.org', port=443): Read timed out.",
    'http.client.RemoteDisconnected: Remote end closed connection without response',
  ]) {
    assert.match(engineFailureText(line, 'tr') ?? '', /^İnternete bağlanılamadı/);
    assert.match(engineFailureText(line, 'en') ?? '', /^The internet could not be reached/);
  }
  // Read on the error's own line only: pip's warning that it tries again uses these words, far above another failure.
  const retried = "WARNING: Retrying (Retry(total=4)) after connection broken by 'ReadTimeoutError(Read timed out.)': /simple/x/\nzipfile.BadZipFile: File is not a zip file";
  assert.match(engineFailureText(retried, 'en') ?? '', /\(BadZipFile\)/);
});
