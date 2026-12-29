"""`<!-- beyin:pin -->` keeps a rule whole when Kurallar.md does not fit the opening, in both rule
orders, and the omission marker and doctor count only the rules really left out. Synthetic rules.

From AvenoxBeyin 3.18.0 (#890) and 3.19.0, MIT License, Copyright (c) 2026 Avenox.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import inherited_env
import v3_companion_snapshot_rules_test as base

ROOT = base.ROOT
COMPANION = base.COMPANION
MARKER = base.MARKER
PIN = '<!-- beyin:pin -->'
companion = base.companion
rules_file = base.rules_file
section = base.section
CLIP_MARKER = '\n[truncated: read source]\n'


def widest_gap(total):
    return len(f'\n[truncated: rules {total}-{total} ({total} of {total}) omitted here; read source]\n')


class PinnedRulesTest(unittest.TestCase):
    def test_pinned_rules_take_at_most_half_the_room_in_both_orders(self):
        # Pinned rules from the omitted range come before the marker, whole; the marker and the
        # report count only what is left out; pins past half the room clip like other rules.
        text, count = rules_file(12000)
        pins = {7, 40, 90, 120}
        for n in pins:
            text = text.replace(f'- R{n:04d} ', f'- R{n:04d} {PIN} ')
        for latest in (False, True):
            source = (companion.LATEST_RULES + '\n' if latest else '') + text
            for budget in (900, 1500, 2600, 4000):
                with self.subTest(latest=latest, budget=budget):
                    report = {}
                    shown = companion.clip(source, budget, both=True, tail=True, rules_report=report)
                    self.assertLessEqual(len(shown), budget)
                    first, last, omitted, total = map(int, MARKER.search(shown).groups())
                    numbers = [int(n) for n in re.findall(r'(?m)^- R(\d{4}) ', shown)]
                    self.assertEqual(len(numbers), len(set(numbers)))
                    inside = [n for n in numbers if first <= n <= last]
                    self.assertTrue(set(inside) <= pins, inside)
                    self.assertEqual(omitted, last - first + 1 - len(inside))
                    self.assertEqual(report['omitted_rules'],
                                     {'first': first, 'last': last, 'count': omitted, 'total': total})
                    self.assertEqual(report.get('pinned_omitted', 0),
                                     sum(first <= n <= last and n not in inside for n in pins))
                    pinned_chars = sum(len(re.search(rf'(?m)^- R{n:04d} .*\n', source)[0]) for n in inside)
                    self.assertLessEqual(pinned_chars, (budget - widest_gap(total)) // 2)
                    if budget >= 1500:
                        self.assertTrue(pins & set(numbers) >= {7, 40}, numbers)
                    # The pinned rules shown are the source's own lines, in source order.
                    self.assertEqual(numbers, sorted(numbers))
                    for n in inside:
                        self.assertIn(re.search(rf'(?m)^- R{n:04d} .*\n', source)[0], shown)

    def test_without_a_pin_the_cut_is_unchanged(self):
        # The same length with and without the quoted marker, so only the marker could move the cut.
        raw, _ = rules_file(12000)
        text = raw.replace('- R0050 ', '- R0050 `' + 'x' * len(PIN) + '` ')
        decoy = raw.replace('- R0050 ', '- R0050 `' + PIN + '` ')
        for latest in (False, True):
            for budget in (900, 1500, 2600, 4000):
                with self.subTest(latest=latest, budget=budget):
                    plain = (companion.LATEST_RULES + '\n' if latest else '') + text
                    quoted = (companion.LATEST_RULES + '\n' if latest else '') + decoy
                    report, quoted_report = {}, {}
                    shown = companion.clip(plain, budget, both=True, tail=True, rules_report=report)
                    first, last, omitted, _ = map(int, MARKER.search(shown).groups())
                    self.assertEqual(omitted, last - first + 1)
                    self.assertNotIn('pinned_omitted', report)
                    # A marker quoted as inline code pins nothing: the same cut, rule for rule.
                    other = companion.clip(quoted, budget, both=True, tail=True, rules_report=quoted_report)
                    self.assertEqual(MARKER.search(other).groups(), MARKER.search(shown).groups())
                    self.assertEqual(quoted_report, report)

    def test_pin_written_after_the_reason_survives_dropping_reasons(self):
        # The installed template writes `- **kural:** ... **neden:** ...`; a pin at the end of
        # that item, or on its reason line, stays with the rule when the reasons go.
        def item(n, pin, continued):
            reason = f'**neden:** Gerekçe {n:02d} uzun bir açıklama taşır ve yer kaplar.'
            joint = '\n  ' if continued else ' '
            return f'- **kural:** Kural {n:02d} metni biraz uzun bir cümle olarak durur.{joint}{reason}{pin}\n'
        for continued in (False, True):
            with self.subTest(continued=continued):
                text = base.HEAD + ''.join(item(n, ' ' + PIN if n == 20 else '', continued) for n in range(1, 41))
                stripped = companion.without_reasons(text)
                self.assertNotIn('Gerekçe', stripped)
                self.assertIn('Kural 20 metni biraz uzun bir cümle olarak durur. ' + PIN + '\n', stripped)
                self.assertEqual(len(companion.PINNED_RULE.findall(stripped)), 1)
                report = {}
                shown = companion.clip(stripped, 1500, both=True, tail=True, rules_report=report)
                self.assertLessEqual(len(shown), 1500)
                self.assertIn('Kural 20 ', shown)
                first, last, omitted, total = map(int, MARKER.search(shown).groups())
                self.assertTrue(first < 20 < last, (first, last))
                self.assertEqual((omitted, total), (last - first, 40))
                self.assertNotIn('pinned_omitted', report)

    def test_pin_marker_in_code_pins_nothing(self):
        # A marker shown as an example (a fenced block, an indented fence, inline code) does not
        # pin the rule that carries it, and dropping a reason never unquotes it into a live pin.
        text, count = rules_file(12000)
        item = '- R0050 kural metni burada durur, kısa ve tek satır.\n'
        for extra, pinned in (('  ```markdown\n  - örnek ' + PIN + '\n  ```\n', False),
                              ('  Not satırı ' + PIN + '\n', True)):
            with self.subTest(pinned=pinned):
                self.assertEqual(companion._is_pinned(item + extra), pinned)
                report = {}
                shown = companion.clip(text.replace(item, item + extra), 1500, both=True, tail=True,
                                       rules_report=report)
                first, last, omitted, total = map(int, MARKER.search(shown).groups())
                self.assertTrue(first < 50 < last, (first, last))
                self.assertEqual('- R0050 ' in shown, pinned)
                self.assertEqual((omitted, total), (last - first + 1 - pinned, count))
                self.assertNotIn('pinned_omitted', report)
        for quoted in ('- Kritik kurallara `' + PIN + '` etiketi koy.\n', '- Ornek ``' + PIN + '`` kullanimi.\n',
                       '- Ornek ```' + PIN + '``` tek satir.\n', '- Ornek:\n    ~~~\n    ' + PIN + '\n    ~~~\n',
                       '- Ornek:\n    ```md\n    ' + PIN + '\n    ```\n'):
            with self.subTest(quoted=quoted):
                self.assertFalse(companion._is_pinned(quoted))
        self.assertTrue(companion._is_pinned('- `' + PIN + '` kullanimi ' + PIN + '\n'))
        self.assertTrue(companion._is_pinned('- `kod` metni ' + PIN + '\n'))
        quoted_reason = companion.without_reasons('- **kural:** Normal kural metni. **neden:** `' + PIN +
                                                  '` ornegini aciklar.\n')
        self.assertNotIn(PIN, quoted_reason)
        both = companion.without_reasons('- **kural:** Kritik kural. **neden:** `' + PIN + '` kurali anlatir. ' +
                                         PIN + '\n')
        self.assertIn('Kritik kural. ' + PIN + '\n', both)

    def test_a_pinned_rule_with_only_prose_around_it_names_no_empty_rule_range(self):
        # When the rules in the cut are all pinned ones shown, only text that is no rule was left
        # out: "rules 3-3 (0 of 5)" would misreport it, so the plain marker stands in its place.
        prose = ''.join(f'Açıklama satırı {k}, kural değil.\n' for k in range(12))
        pinned = '- P001 sabit kural ' + PIN + '\n'
        text = ('# Kurallar\n- A001 ilk kural.\n- A002 ikinci kural.\n\n' + prose + pinned + '\n' + prose +
                '- Z001 son kural.\n- Z002 en son kural.\n')
        report = {}
        shown = companion.clip(text, 400, both=True, tail=True, rules_report=report)
        self.assertLessEqual(len(shown), 400)
        self.assertIsNone(MARKER.search(shown), shown)
        self.assertIn(CLIP_MARKER + pinned, shown)
        self.assertTrue(shown.startswith('# Kurallar\n- A001 '), shown)
        self.assertTrue(shown.endswith('- Z002 en son kural.\n'), shown)
        self.assertEqual(report, {})
        # The same in the latest order: the pinned first rule is shown, the prose around it is not.
        pinned = '- X000 ' + 'k' * 60 + ' ' + PIN + '\n'
        items = pinned + '\n' + 'ara açıklama ' * 10 + '\n' + ''.join(f'- X{i:03d} ' + 'k' * 60 + '\n' for i in range(1, 5))
        latest = companion.LATEST_RULES + '\n# Kurallar\n' + 'giriş metni ' * 30 + '\n' + items
        report = {}
        shown = companion.clip(latest, 450, both=True, tail=True, rules_report=report)
        self.assertLessEqual(len(shown), 450)
        self.assertIsNone(MARKER.search(shown), shown)
        self.assertEqual(shown, CLIP_MARKER + pinned + latest[latest.index('- X001 '):])
        self.assertEqual(report, {})

    def test_doctor_line_for_pins_past_their_cap(self):
        entry = base.load('beyin_entry_pins', 'scripts/beyin_entry.py')
        opening = {'status': 'clipped', 'chars': 25000, 'budget': 5000, 'share': 1800,
                   'omitted_rules': {'first': 10, 'last': 400, 'count': 380, 'total': 420}, 'pinned_omitted': 3}
        human = entry.human_result({'status': 'ok', 'companion_rules_opening': opening}, 'doctor')
        self.assertIn('Sabitlenmis (beyin:pin) 3 kural acilis payina sigmiyor (bilgi)', human)
        opening.pop('pinned_omitted')
        human = entry.human_result({'status': 'ok', 'companion_rules_opening': opening}, 'doctor')
        self.assertNotIn('Sabitlenmis', human)
        self.assertIn('beyin:pin', human)  # the clipped line names the marker as a remedy


class InstalledPinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pin-installed-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        home = root / 'home'
        home.mkdir()
        self.vault = root / 'Örnek Beyin'
        self.vault.mkdir()
        self.state = root / 'state'
        self.env = inherited_env(HOME=str(home), USERPROFILE=str(home), BEYIN_V3_NO_SPAWN='1',
                                 BEYIN_UPDATES_OFF='1', PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        self.run_cli(ROOT / 'scripts/install_v3.py', '--vault', self.vault, '--state', self.state)

    def run_cli(self, script, *args, payload=None):
        result = subprocess.run([sys.executable, str(script), *map(str, args)],
                                input=json.dumps(payload) if payload is not None else None,
                                capture_output=True, text=True, encoding='utf-8', env=self.env,
                                cwd=self.vault, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def rules(self, text):
        (self.vault / COMPANION / 'Kurallar.md').write_text(text, encoding='utf-8', newline='\n')
        self.run_cli(self.vault / 'beyin.py', 'sync')

    def session_start(self):
        payload = {'hook_event_name': 'SessionStart', 'session_id': 'pin-test', 'source': 'startup',
                   'cwd': str(self.vault)}
        output = json.loads(self.run_cli(self.vault / '.claude/scripts/beyin_v3_hook.py', '--vault', self.vault,
                                         '--state', self.state, '--harness', 'claude', payload=payload))
        return output['hookSpecificOutput']['additionalContext']

    def doctor(self):
        return json.loads(self.run_cli(self.vault / 'beyin.py', 'doctor', '--json'))['companion_rules_opening']

    def tree(self):
        return {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                for root in (self.vault, self.state) for path in sorted(root.rglob('*')) if path.is_file()}

    def test_a_pinned_rule_stays_in_the_opening_and_doctor_counts_only_omitted_rules(self):
        text, count = rules_file(25000)
        self.rules(text.replace('- R0050 ', '- R0050 ' + PIN + ' '))
        context = self.session_start()
        self.assertLessEqual(len(context.encode('utf-16-le')) // 2, 10000)
        shown = section(context, 'Kurallar.md')
        self.assertIn('- R0050 ' + PIN, shown)
        first, last, omitted, total = map(int, MARKER.search(shown).groups())
        self.assertTrue(first < 50 < last, (first, last))
        self.assertEqual(omitted, last - first)
        report = self.doctor()
        self.assertEqual(report['omitted_rules'], {'first': first, 'last': last, 'count': omitted, 'total': total})
        self.assertNotIn('pinned_omitted', report)

    def test_pins_work_with_the_latest_rule_order(self):
        raw, count = rules_file(15600)
        self.rules(companion.LATEST_RULES + '\n' + raw.replace('- R0003 ', '- R0003 ' + PIN + ' '))
        shown = section(self.session_start(), 'Kurallar.md')
        first, last, omitted, total = map(int, MARKER.search(shown).groups())
        numbers = [int(n) for n in re.findall(r'(?m)^- R(\d{4}) ', shown)]
        self.assertEqual((first, total), (1, count))
        self.assertEqual(numbers, [3] + list(range(last + 1, count + 1)))
        self.assertEqual(omitted, last - 1)
        self.assertLess(shown.index('- R0003 '), shown.index('[truncated: rules'))

    def test_doctor_reports_pins_past_their_cap(self):
        # Pinning every rule cannot bring the clipping back: pins take at most half the rule
        # room, the rest clip as usual and doctor counts them.
        text, count = rules_file(25000)
        self.rules(re.sub(r'(?m)^- (R\d{4}) ', r'- \1 ' + PIN + ' ', text))
        context = self.session_start()
        self.assertLessEqual(len(context.encode('utf-16-le')) // 2, 10000)
        before = self.tree()
        report = self.doctor()
        human = self.run_cli(self.vault / 'beyin.py', 'doctor', '--human')
        self.assertEqual(self.tree(), before, 'doctor must not write')
        self.assertEqual(report['status'], 'clipped')
        self.assertEqual(report['pinned_omitted'], report['omitted_rules']['count'])
        self.assertIn(f'Sabitlenmis (beyin:pin) {report["pinned_omitted"]} kural acilis payina sigmiyor (bilgi)', human)


if __name__ == '__main__':
    unittest.main()
