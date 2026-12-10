"""Local skill additions and an update that names every file standing in its way.

A person who wrote their own lines into a Cortex skill met the update one file at a time: the
installer stopped at the first changed SKILL.md (one edit is mirrored to all three skill roots),
and each retry named the next. Every blocker is now named in one refusal, and a skill edit is told
where it belongs: `.agents/skills-local/<skill>.md`, which every managed skill reads on top of
itself and which no install, update or rollback writes.

From AvenoxBeyin 3.19.0 (#995), MIT License, Copyright (c) 2026 Avenox. Adapted to Cortex's
installer, its three managed skills and its Turkish refusals.
"""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from v3_package_helpers import ROOT, build_package, install, isolated_env, run_python, snapshot

SKILLS = ('beyin', 'beyin-doktor', 'beyin-guncelle')
ROOTS = ('.agents', '.claude', '.kiro')


def load_installer():
    spec = importlib.util.spec_from_file_location('beyin_skill_overlay_installer', ROOT / 'scripts/install_v3.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SkillOverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        built = tempfile.TemporaryDirectory(prefix='v3-skill-overlay-package-')
        cls.addClassCleanup(built.cleanup)
        cls.package = build_package(Path(built.name) / 'release.zip', '3.0.1',
                                    isolated_env(Path(built.name) / 'home'))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='v3-skill-overlay-')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.vault, self.state = root / 'vault', root / 'state'
        self.vault.mkdir()
        self.env = dict(isolated_env(root / 'home'), BEYIN_UPDATES_OFF='1')
        result = install(self.vault, self.state, self.env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def update(self, *extra):
        return run_python(self.vault / 'beyin.py', ['update', '--package', self.package, *extra],
                          self.vault, self.env)

    def test_every_managed_skill_points_every_client_to_the_same_addition(self):
        for name in SKILLS:
            for root in ROOTS:
                with self.subTest(skill=name, root=root):
                    text = (self.vault / root / 'skills' / name / 'SKILL.md').read_text(encoding='utf-8')
                    body = text.split('\n---\n', 1)[1]
                    # The first paragraph under the title, read before any instruction it could change.
                    paragraph = body.strip().split('\n\n')[1]
                    self.assertIn(f'`.agents/skills-local/{name}.md`', paragraph)
                    self.assertIn('güvenlik ve onay', paragraph)

    def test_refused_update_names_every_blocker_and_the_next_step(self):
        added = b'\nKendi kuralim: her notu iki kez oku.\n'
        changed = [f'{root}/skills/{skill}/SKILL.md' for skill in ('beyin', 'beyin-doktor') for root in ROOTS]
        kept = {}
        for name in changed:
            path = self.vault / name
            stock = path.read_bytes()
            kept[name.split('/')[2]] = stock.count(b'\n')
            path.write_bytes(stock + added)
        deleted = '.claude/scripts/beyin_v3_triage.py'
        (self.vault / deleted).unlink()
        # A file the install record does not hold, with the person's own bytes at a Cortex path.
        unmanaged = '.claude/scripts/beyin_v3_tema.py'
        manifest = self.state / 'v3-install.json'
        data = json.loads(manifest.read_bytes())
        del data['files'][unmanaged]
        manifest.write_text(json.dumps(data), encoding='utf-8')
        (self.vault / unmanaged).write_bytes(b'# my own file\n')

        before = snapshot(self.vault), snapshot(self.state)
        refused = self.update('--json')
        self.assertEqual(refused.returncode, 1, refused.stdout)
        error = json.loads(refused.stderr.decode('utf-8').strip().splitlines()[-1])
        self.assertEqual(error['code'], 'update_conflict')
        message = error['message']
        for name in changed + [deleted, unmanaged]:
            self.assertIn(name, message)
        # Each case is said once, with its files, before what to do about them.
        self.assertEqual(message.count('elle değiştirilmiş'), 1, message)
        self.assertEqual(message.count('silinmiş'), 1, message)
        self.assertEqual(message.count('zaten var ve içeriği farklı'), 1, message)
        self.assertIn('`.agents/skills-local/<beceri-adı>.md`', message)
        for skill, lines in kept.items():
            self.assertIn(f'{skill}: ilk {lines} satırdan sonrası', message)
        self.assertIn('yeniden dene', message)
        self.assertEqual(before, (snapshot(self.vault), snapshot(self.state)))

        # The installer run directly (a reinstall) refuses with the same list.
        installer = load_installer()
        with self.assertRaises(ValueError) as raised:
            installer.install(self.vault, self.state)
        self.assertEqual(raised.exception.code, 'update_conflict')
        for name in changed + [deleted, unmanaged]:
            self.assertIn(name, str(raised.exception))
        self.assertEqual(before, (snapshot(self.vault), snapshot(self.state)))

    def test_one_edited_skill_names_its_own_addition_file(self):
        names = [f'{root}/skills/beyin-guncelle/SKILL.md' for root in ROOTS]
        for name in names:
            path = self.vault / name
            path.write_bytes(b'# Benim baslik\n' + path.read_bytes())  # not only appended
        refused = self.update('--json')
        self.assertEqual(refused.returncode, 1, refused.stdout)
        error = json.loads(refused.stderr.decode('utf-8').strip().splitlines()[-1])
        self.assertEqual(error['code'], 'update_conflict')
        for name in names:
            self.assertIn(name, error['message'])
        self.assertIn('`.agents/skills-local/beyin-guncelle.md`', error['message'])
        self.assertNotIn('satırdan sonrası', error['message'])
        # The desktop app shows this sentence as it is, up to 400 characters: the step fits.
        self.assertLessEqual(len(error['message']), 400, error['message'])

    def test_one_managed_file_keeps_its_own_sentence(self):
        name = '.claude/scripts/beyin_v3_triage.py'
        (self.vault / name).write_bytes((self.vault / name).read_bytes() + b'# mine\n')
        installer = load_installer()
        with self.assertRaises(ValueError) as raised:
            installer.install(self.vault, self.state)
        self.assertEqual(raised.exception.code, 'update_conflict')
        self.assertEqual(str(raised.exception),
                         "Cortex'in yönettiği " + name + " dosyası elle değiştirilmiş; üzerine yazılmadı. "
                         "O değişikliği geri alıp ya da dosyayı başka bir yere taşıyıp yeniden dene.")

    def test_additions_survive_update_and_rollback_and_stay_out_of_the_record(self):
        folder = self.vault / '.agents/skills-local'
        folder.mkdir(parents=True)
        (folder / 'beyin.md').write_bytes('Yerel ek: notları kısa tut.\r\n'.encode('utf-8'))
        for args, status in ((['update', '--package', self.package], 'updated'), (['rollback'], 'rolled_back')):
            with self.subTest(command=args[0]):
                done = run_python(self.vault / 'beyin.py', args, self.vault, self.env)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(json.loads(done.stdout)['status'], status)
                self.assertEqual((folder / 'beyin.md').read_bytes(), 'Yerel ek: notları kısa tut.\r\n'.encode('utf-8'))
                files = json.loads((self.state / 'v3-install.json').read_bytes())['files']
                self.assertFalse(any(name.startswith('.agents/skills-local/') for name in files))


if __name__ == '__main__':
    unittest.main()
