// Android's own count of the version, from package.json's: 0.6.0 is 60000. It has to grow with every release and be the
// same wherever an APK is built (mobile.yml and release.yml each count their runs apart), or Android refuses the newer
// app as an older one. Prints it; tests/update.test.ts holds the rule.
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';

export function versionCode(version) {
  const found = /^(\d{1,3})\.(\d{1,2})\.(\d{1,2})$/.exec(version);
  if (!found) throw new Error(`Sürüm 1.2.3 biçiminde olmalı: ${version}`);
  const [major, minor, patch] = found.slice(1).map(Number);
  return major * 1_000_000 + minor * 10_000 + patch * 100;
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(versionCode(JSON.parse(fs.readFileSync(new URL('../package.json', import.meta.url), 'utf8')).version));
}
