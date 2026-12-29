"""What `release.yml` publishes by itself once a version is merged (scripts/release_gate.py): every Windows and Linux job
passed; a macOS one passed, or GitHub had no machine for it. The runs are as GitHub's API listed them on 26 December."""
import ast
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('release_gate', ROOT / 'scripts/release_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

STEP = [{'name': 'Set up job', 'conclusion': 'success'}]


def run(**changed):
    """The jobs of a run in which all passed, with some of them otherwise: `windows_3_11={...}`."""
    jobs = [{'name': 'build', 'status': 'completed', 'conclusion': 'success', 'steps': STEP}]
    for system in ('ubuntu', 'windows', 'macos'):
        for python in ('3.11', '3.13'):
            job = {'name': f'verify ({system}-latest, {python})', 'status': 'completed', 'conclusion': 'success', 'steps': STEP}
            change = changed.get(system + '_' + python.replace('.', '_'), {})
            if change is not None:
                jobs.append({**job, **change})
    # The gate reads the run it is in: itself, and what waits for it.
    return jobs + [{'name': 'gate', 'status': 'in_progress', 'conclusion': None, 'steps': STEP}]


NO_MACHINE = {'conclusion': 'cancelled', 'steps': []}


class ReleaseGateTest(unittest.TestCase):
    def test_all_passed_or_a_mac_that_never_came_may_be_published(self):
        self.assertEqual(gate.refusals(run()), [])
        self.assertEqual(gate.refusals(run(macos_3_11=NO_MACHINE)), [])
        self.assertEqual(gate.refusals(run(macos_3_11=NO_MACHINE, macos_3_13=NO_MACHINE)), [])

    def test_anything_else_may_not(self):
        for name, change in (('macos_3_13', {'conclusion': 'failure'}), ('macos_3_13', {'conclusion': 'cancelled'}),  # it began: cut short, or its own limit
                             ('windows_3_11', NO_MACHINE), ('ubuntu_3_13', NO_MACHINE), ('windows_3_13', {'conclusion': 'failure'}),
                             ('ubuntu_3_11', {'conclusion': 'skipped', 'steps': []}), ('windows_3_11', {'status': 'in_progress', 'conclusion': None}),
                             ('windows_3_11', None), ('macos_3_11', None)):
            with self.subTest(name=name, change=change):
                self.assertEqual(len(gate.refusals(run(**{name: change}))), 1)
        self.assertEqual(len(gate.refusals([])), 7)

    def test_said_by_the_command_and_its_exit(self):
        def ask(jobs):
            return subprocess.run([sys.executable, str(ROOT / 'scripts/release_gate.py')], input=json.dumps({'jobs': jobs}), capture_output=True, text=True)
        good = ask(run(macos_3_11=NO_MACHINE))
        self.assertEqual((good.returncode, good.stderr), (0, ''))
        self.assertIn('verify (macos-latest, 3.11): GitHub had no machine', good.stdout)
        bad = ask(run(windows_3_13={'conclusion': 'failure'}))
        self.assertEqual(bad.returncode, 1)
        self.assertIn('verify (windows-latest, 3.13): failure', bad.stderr)

    def test_a_program_a_test_starts_is_given_time_on_a_busy_machine(self):
        # 1.0.91 was not published for it: PowerShell took more than 20 seconds to start on one of GitHub's machines. The
        # limit is there for a program that hangs; how fast something is, is measured where it matters.
        short = []
        for file in sorted((ROOT / 'tests').glob('v3_*.py')):
            for call in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in (
                        'run', 'check_output', 'check_call', 'communicate', 'wait'):
                    short += [f'{file.name}:{call.lineno}' for one in call.keywords if one.arg == 'timeout'
                              and isinstance(one.value, ast.Constant) and type(one.value.value) in (int, float) and one.value.value < 120]
        self.assertEqual(short, [])

    def test_every_version_has_its_line_in_the_history(self):
        # README's own table stood at 1.0.81 while 1.0.88 was out: nothing noticed.
        folder = ROOT / 'docs/v3/releases'
        listed = re.findall(r'(?m)^\| \[(1\.0\.\d+)\]\(\1\.md\)', (folder / 'README.md').read_text(encoding='utf-8'))
        self.assertEqual(listed, sorted(set(listed), key=lambda one: -int(one.split('.')[2])), 'newest first, each once')
        written = {file.stem for file in folder.glob('1.0.*.md')} | {(ROOT / 'VERSION').read_text(encoding='utf-8').strip()}
        self.assertEqual(written - set(listed), set())

    def test_the_workflow_verifies_what_the_gate_asks_for_and_publishes_behind_it(self):
        text = (ROOT / '.github/workflows/release.yml').read_text(encoding='utf-8')
        job = {name: body for name, body in re.findall(r'^  (\w+):\n((?:    .*\n|\s*\n|  #.*\n)+)', text[text.index('\njobs:\n'):], re.M)}
        systems, pythons = (re.search(key + r': \[(.*)\]', job['verify'])[1] for key in ('os', 'python'))
        self.assertEqual(set(systems.split(', ')), set(gate.SYSTEMS))
        self.assertEqual({one.strip("'") for one in pythons.split(', ')}, set(gate.PYTHONS))
        # Merged with a new version, or by hand with `publish`; never from a pull request, never off main.
        self.assertRegex(text, r"  push:\n    branches: \[main\]\n    paths: \['VERSION'\]\n")
        self.assertIn("github.ref == 'refs/heads/main'", job['gate'])
        self.assertIn("(github.event_name == 'push' || (github.event_name == 'workflow_dispatch' && inputs.publish))", job['gate'])
        self.assertEqual(job['verify'].count("if: github.event_name != 'pull_request'"), 3, 'the whole suite runs before a release')
        for name, after in (('draft', 'gate'), ('installer', 'draft'), ('publish', 'installer')):
            self.assertIn("if: ${{ !cancelled() && needs.%s.result == 'success' }}" % after, job[name])
            self.assertRegex(job[name], r'needs: \[build, %s[\],]' % after)
        # The phone's APK is waited for and never holds the release back; without the owner's key nothing is built.
        self.assertRegex(job['publish'], r'needs: \[build, installer, telefon\]')
        self.assertNotIn('needs.telefon.result', text)
        self.assertIn('Cortex-Telefon-$CORTEX_VERSION.apk', job['telefon'])
        steps = job['telefon'].split('\n    steps:\n')[1].split('\n      - ')
        self.assertEqual([one for one in steps if 'if: env.HAS_KEY' not in one], [])


if __name__ == '__main__':
    unittest.main()
