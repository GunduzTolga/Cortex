"""The phone app's signing key: made on the person's Windows (scripts/imza-anahtari.ps1), used in CI (scripts/imzali-apk.sh).

Run from the repository's root: python -m unittest discover -s mobile/tests -p "*_test.py". The first half runs on Windows
(PowerShell 5.1, and 7 where it is), the second where there is bash; both want a JDK's keytool. mobile.yml runs both."""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
NAMES = ['CORTEX_KEYSTORE_BASE64', 'CORTEX_KEYSTORE_PASSWORD']


def keytool():
    java = os.environ.get('JAVA_HOME')
    beside = Path(java) / 'bin' / ('keytool.exe' if os.name == 'nt' else 'keytool') if java else None
    return str(beside) if beside and beside.is_file() else shutil.which('keytool')


# What the script asks of the person and the machine, stood in for: what it copies and opens is written down, and
# "Parola" is answered from CEVAP. The script itself is read as irm hands it over, and run by iex.
STAND_IN = r'''
$ErrorActionPreference = 'Stop'
$global:olan = New-Object System.Collections.ArrayList
function Read-Host($soru) { if ($soru -eq 'Parola') { return $env:CEVAP }; return '' }
function Set-Clipboard($Value) { [void]$global:olan.Add([string]$Value) }
function Start-Process($sayfa) { [void]$global:olan.Add('SAYFA ' + $sayfa) }
[IO.File]::ReadAllText($env:BETIK, [Text.Encoding]::UTF8) | Invoke-Expression
$depo = New-Object System.Security.Cryptography.X509Certificates.X509Store 'My', 'CurrentUser'
$depo.Open('ReadOnly')
$kalan = @($depo.Certificates | Where-Object { $_.Subject -eq 'CN=Cortex' }).Count
$depo.Close()
$json = ConvertTo-Json -Compress -InputObject @{ olan = @($global:olan); kalan = $kalan }
[IO.File]::WriteAllText($env:SONUC, $json, (New-Object Text.UTF8Encoding $false))
'''


@unittest.skipUnless(os.name == 'nt', 'made on the person’s Windows')
class KeyMadeOnWindowsTest(unittest.TestCase):
    def setUp(self):
        self.shell = 'powershell.exe'
        folder = tempfile.TemporaryDirectory(prefix='cortex-imza-')
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.key = self.base / 'İmza klasörü' / 'cortex-imza.pfx'
        (self.base / 'dene.ps1').write_text(STAND_IN, encoding='utf-8-sig')

    def run_script(self, answer=''):
        result = self.base / 'sonuc.json'
        result.unlink(missing_ok=True)
        # As from the Start menu: another PowerShell's modules, which the job's own shell leaves in the environment, are not its.
        env = {name: value for name, value in os.environ.items() if name.upper() != 'PSMODULEPATH'}
        env = {**env, 'BETIK': str(SCRIPTS / 'imza-anahtari.ps1'), 'SONUC': str(result), 'CEVAP': answer,
               'CORTEX_IMZA_KLASORU': str(self.key.parent)}
        done = subprocess.run([self.shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.base / 'dene.ps1')],
                              env=env, capture_output=True, timeout=180)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).decode('utf-8', 'replace'))
        return json.loads(result.read_text(encoding='utf-8'))

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell 7')
    def test_and_in_powershell_7(self):
        self.shell = 'pwsh'
        self.test_a_key_is_made_once_and_both_secrets_are_handed_over()

    def test_a_key_is_made_once_and_both_secrets_are_handed_over(self):
        first = self.run_script()
        opened = [one for one in first['olan'] if one.startswith('SAYFA ')]
        copied = [one for one in first['olan'] if not one.startswith('SAYFA ')]
        self.assertEqual(opened, ['SAYFA https://github.com/GunduzTolga/Cortex/settings/secrets/actions/new'] * 2)
        self.assertEqual([copied[0], copied[2]], NAMES)
        self.assertEqual(copied[4:], [' '], 'the password does not stay on the clipboard')
        password = copied[3]
        self.assertRegex(password, r'^[A-Za-z0-9]{40}$')
        whole = self.key.read_bytes()
        self.assertEqual(base64.b64decode(copied[1], validate=True), whole)
        self.assertEqual([one.name for one in self.key.parent.iterdir()], ['cortex-imza.pfx'])
        self.assertEqual(first['kalan'], 0, 'no copy of it is left in the certificate store')

        self.assertTrue(keytool(), 'a JDK is wanted here: Gradle opens the key with it')
        # keytool opens no path with letters outside the machine's code page; the key itself was made in such a folder.
        plain = shutil.copyfile(self.key, self.base / 'anahtar.pfx')
        listed = subprocess.run([keytool(), '-J-Duser.language=en', '-list', '-v', '-keystore', str(plain), '-storepass', password],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(listed.returncode, 0, listed.stdout + listed.stderr)
        self.assertRegex(listed.stdout, r'(?m)^Alias name: \S')
        self.assertIn('Entry type: PrivateKeyEntry', listed.stdout)
        self.assertIn('4096-bit RSA key', listed.stdout)

        # Run again, it makes no other key: the same one is handed over, once its password opens it.
        again = self.run_script(password)
        self.assertEqual(again['olan'], first['olan'])
        self.assertEqual(self.run_script('yanlış')['olan'], [], 'a wrong password hands over nothing')
        self.assertEqual(self.key.read_bytes(), whole)


@unittest.skipIf(os.name == 'nt', 'CI signs on Linux')
@unittest.skipUnless(keytool() and shutil.which('bash'), 'keytool and bash')
class SignedInCiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='cortex-imza-')
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        (self.base / 'tmp').mkdir()
        # Named as Windows names an exported key: by its container, not as the person would.
        self.made = self.base / 'yapilan.pfx'
        subprocess.run([keytool(), '-genkeypair', '-storetype', 'PKCS12', '-keystore', str(self.made), '-storepass', 'gizli-Parola1',
                        '-alias', 'te-3f0c 1b', '-keyalg', 'RSA', '-keysize', '2048', '-dname', 'CN=Cortex'],
                       check=True, capture_output=True, timeout=60)
        gradlew = self.base / 'gradlew'
        gradlew.write_text('#!/usr/bin/env bash\nenv | grep ^CORTEX_ > gradle.env\nprintf "%s\\n" "$@" > gradle.args\ncp "$CORTEX_KEYSTORE" gradle.key\n')
        gradlew.chmod(0o755)

    def sign(self, **secrets):
        env = {name: value for name, value in os.environ.items() if not name.startswith('CORTEX_')}
        env.update(secrets, TMPDIR=str(self.base / 'tmp'), PATH=str(Path(keytool()).parent) + os.pathsep + env['PATH'])
        return subprocess.run(['bash', str(SCRIPTS / 'imzali-apk.sh'), 'assembleRelease', '-PcortexVersionCode=7'],
                              cwd=self.base, env=env, capture_output=True, text=True, timeout=60)

    def secret(self):
        return base64.b64encode(self.made.read_bytes()).decode()

    def gradle(self):
        return dict(line.split('=', 1) for line in (self.base / 'gradle.env').read_text().splitlines())

    def test_two_secrets_are_enough(self):
        # An unset repository secret comes as an empty variable; a pasted one may end in a line end.
        done = self.sign(CORTEX_KEYSTORE_BASE64=self.secret() + '\r\n', CORTEX_KEYSTORE_PASSWORD='gizli-Parola1', CORTEX_KEY_ALIAS='', CORTEX_KEY_PASSWORD='')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        told = self.gradle()
        self.assertEqual(told['CORTEX_KEY_ALIAS'], 'te-3f0c 1b')
        self.assertEqual(told['CORTEX_KEY_PASSWORD'], 'gizli-Parola1')
        self.assertNotIn('CORTEX_KEYSTORE_BASE64', told)
        self.assertEqual((self.base / 'gradle.key').read_bytes(), self.made.read_bytes())
        self.assertEqual((self.base / 'gradle.args').read_text().split()[-2:], ['assembleRelease', '-PcortexVersionCode=7'])
        self.assertEqual(list((self.base / 'tmp').iterdir()), [], 'the key does not stay on the runner')
        self.assertNotIn('gizli-Parola1', done.stdout + done.stderr)

    def test_a_name_and_a_password_of_the_key_itself_are_used_when_given(self):
        done = self.sign(CORTEX_KEYSTORE_BASE64=self.secret(), CORTEX_KEYSTORE_PASSWORD='gizli-Parola1', CORTEX_KEY_ALIAS='cortex', CORTEX_KEY_PASSWORD='öbürü')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual((self.gradle()['CORTEX_KEY_ALIAS'], self.gradle()['CORTEX_KEY_PASSWORD']), ('cortex', 'öbürü'))

    def test_a_secret_pasted_wrong_is_said_and_nothing_is_built(self):
        for secrets, said in (
            ({'CORTEX_KEYSTORE_BASE64': self.secret(), 'CORTEX_KEYSTORE_PASSWORD': ''}, 'CORTEX_KEYSTORE_PASSWORD sirri yok'),
            ({'CORTEX_KEYSTORE_BASE64': self.secret(), 'CORTEX_KEYSTORE_PASSWORD': 'yanlis-parola'}, 'Imza anahtari acilmadi'),
            ({'CORTEX_KEYSTORE_BASE64': self.secret()[:400], 'CORTEX_KEYSTORE_PASSWORD': 'gizli-Parola1'}, 'Imza anahtari acilmadi'),
            ({'CORTEX_KEYSTORE_BASE64': 'C:\\cortex.pfx', 'CORTEX_KEYSTORE_PASSWORD': 'gizli-Parola1'}, 'base64 degil'),
        ):
            with self.subTest(said):
                done = self.sign(**secrets)
                self.assertEqual(done.returncode, 1)
                self.assertRegex(done.stderr, r'(?m)^::error::.*' + re.escape(said))
                self.assertFalse((self.base / 'gradle.env').exists())
                self.assertEqual(list((self.base / 'tmp').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
