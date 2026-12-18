// A stand-in for the vault engine's voice helper in its call mode (`beyin.py ses sohbet`, the helper's converse in
// template/.claude/scripts/beyin_v3_ses.py), for the voice call's tests. It speaks the helper's lines: `yukleniyor`,
// then `hazir` with the microphone the voice setting names (FAKE_VOICE_MIC); on `dinle`, `dinliyor`; once sound has
// come while it listens, `seviye`, then `duydu` and `metin` with FAKE_VOICE_SAID ("Merhaba Pyn" when unset). Each
// thing it is sent is written to FAKE_VOICE_LOG, when set: a command by name, sound as `ses <samples>`.
// FAKE_VOICE_FAIL=model says the model would not load and ends; FAKE_VOICE_FAIL=old answers as an engine before the
// call does (argparse's refusal, exit 2).
import fs from 'node:fs';
import readline from 'node:readline';

const log = (line) => process.env.FAKE_VOICE_LOG && fs.appendFileSync(process.env.FAKE_VOICE_LOG, `${line}\n`);
const say = (event) => process.stdout.write(`${JSON.stringify(event)}\n`);

if (process.env.FAKE_VOICE_FAIL === 'old') {
  process.stderr.write("usage: beyin.py ses [-h] [--json] {kur,durum,kaldir,ayar,dene} ...\nbeyin.py ses: error: argument command: invalid choice: 'sohbet' (choose from 'kur', 'durum', 'kaldir', 'ayar', 'dene')\n");
  process.exit(2);
}

say({ olay: 'yukleniyor' });
if (process.env.FAKE_VOICE_FAIL === 'model') {
  say({ olay: 'hata', neden: 'model', tur: 'bellek', mesaj: 'Ekran kartının belleği yetmedi.' });
  process.exitCode = 1;
} else {
  say({ olay: 'hazir', aciklama: 'small (işlemci)', mikrofon: process.env.FAKE_VOICE_MIC || null });
}

let listening = false;
let heard = 0;
let turn = 0;
const lines = readline.createInterface({ input: process.stdin });
lines.on('line', (line) => {
  let said;
  try {
    said = JSON.parse(line);
  } catch {
    return;
  }
  if (typeof said.ses === 'string') {
    const samples = Buffer.from(said.ses, 'base64').length / 2;
    log(`ses ${samples}`);
    if (!listening) return;
    heard += 1;
    if (heard === 1) {
      say({ olay: 'seviye', deger: 0.6, konusma: true });
      turn += 1;
      say({ olay: 'duydu', tur: turn });
      say({ olay: 'metin', metin: process.env.FAKE_VOICE_SAID || 'Merhaba Pyn', tur: turn, devam: false });
    }
    return;
  }
  log(said.komut);
  if (said.komut === 'dinle') {
    listening = true;
    heard = 0;
    say({ olay: 'dinliyor' });
  } else if (said.komut === 'dur') listening = false;
  else if (said.komut === 'kapat') lines.close();
});
lines.on('close', () => {
  log('bitti');
  process.exit(process.exitCode ?? 0);
});
