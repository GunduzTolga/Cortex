// A stand-in for the vault engine's voice helper in its meeting mode (`beyin.py ses toplanti`, the helper's meet in
// template/.claude/scripts/beyin_v3_ses.py), for the meeting's tests. It speaks the helper's lines: `yukleniyor` with
// the microphone the voice setting names, `hazir`; the first sound of a side that comes, a `metin` of that side; on
// `bitir`, the lines of FAKE_MEETING_SAYS (JSON), then `bitti`. What it is sent is written to FAKE_MEETING_LOG.
// FAKE_MEETING_FAIL: `model`, it would not load; `old`, an engine from before meetings; `once`, it stops by itself
// after the first sound, the first time it is started.
import fs from 'node:fs';
import readline from 'node:readline';

const log = (row) => fs.appendFileSync(process.env.FAKE_MEETING_LOG, `${JSON.stringify(row)}\n`);
const say = (event) => process.stdout.write(`${JSON.stringify(event)}\n`);
const fail = process.env.FAKE_MEETING_FAIL;

if (fail === 'old') {
  process.stderr.write("beyin.py ses: error: argument command: invalid choice: 'toplanti' (choose from 'kur', 'durum', 'sohbet')\n");
  process.exit(2);
}
const again = fs.existsSync(process.env.FAKE_MEETING_LOG);
log({ basladi: true });
say({ olay: 'yukleniyor', mikrofon: 'Kulaklık' });
if (fail === 'model') say({ olay: 'hata', neden: 'model', tur: 'bellek', mesaj: 'Ekran kartının belleği yetmedi.' });
else say({ olay: 'hazir', aciklama: 'small (işlemci)' });

const heard = new Set();
let no = 0;
readline.createInterface({ input: process.stdin }).on('line', (line) => {
  const said = JSON.parse(line);
  log(said.ses ? { ses: Buffer.from(said.ses, 'base64').length / 2, kim: said.kim, an: said.an } : said);
  if (said.ses && !heard.has(said.kim)) {
    heard.add(said.kim);
    if (fail === 'once' && !again) process.exit(3);
    say({ olay: 'metin', no: (no += 1), kim: said.kim, bas: said.an, son: said.an + 2, metin: said.kim === 'ben' ? 'Ben yarın ararım.' : 'Açılış beş ocakta.' });
  }
  if (said.komut === 'bitir') {
    for (const one of JSON.parse(process.env.FAKE_MEETING_SAYS || '[]')) say({ olay: 'metin', no: (no += 1), ...one });
    say({ olay: 'bitti' });
    process.exit(0);
  }
  if (said.komut === 'kapat') process.exit(0);
});
