// A stand-in for the vault engine's voice helper trying the voice (`beyin.py ses deneme`, the helper's rehearse in
// template/.claude/scripts/beyin_v3_ses.py): `yukleniyor` with the microphone the setting names, `hazir`, `yazar`, then
// what it is asked by name in REHEARSAL_LOG, and one answer for each. REHEARSAL_FAIL=old answers as an engine before it does.
import fs from 'node:fs';
import readline from 'node:readline';

const log = (line) => process.env.REHEARSAL_LOG && fs.appendFileSync(process.env.REHEARSAL_LOG, `${line}\n`);
const say = (event) => process.stdout.write(`${JSON.stringify(event)}\n`);
if (process.env.REHEARSAL_FAIL === 'old') {
  process.stderr.write("beyin.py ses: error: argument command: invalid choice: 'deneme' (choose from 'kur', 'durum')\n");
  process.exit(2);
}
say({ olay: 'yukleniyor', mikrofon: 'Kulaklık' });
say({ olay: 'hazir', soz: true, ogretildi: null });
say({ olay: 'yazar', aciklama: 'small (işlemci)' });
const answers = {
  soz: [{ olay: 'dinliyor', ne: 'soz' }, { olay: 'soz', puan: 0.98, acar: true, sn: 0.7 }],
  yaz: [{ olay: 'dinliyor', ne: 'yaz' }, { olay: 'yaziliyor' }, { olay: 'metin', metin: 'Yarın toplantı var.' }],
};
let heard = false;
const lines = readline.createInterface({ input: process.stdin });
lines.on('line', (line) => {
  const said = JSON.parse(line);
  if (typeof said.ses === 'string') {
    if (!heard) log(`ses ${Buffer.from(said.ses, 'base64').length / 2}`);
    heard = true;
    return;
  }
  log(said.komut);
  for (const answer of answers[said.komut] ?? []) say(answer);
  if (said.komut === 'kapat') process.exit(0);
});
lines.on('close', () => process.exit(0));
