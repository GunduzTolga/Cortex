"""A write run from outside the vault that carries a secret is refused, never masked.

The secret_filter preference is off by default, but the global bridge asks agents working in
other repositories to save receipts, and they can also write notes and tasks through beyin.py.
Such a request is refused before anything is journaled or written when any caller-supplied
string in it holds a recognized secret. Nothing is masked, so what is stored always equals what
was asked. Inside the vault, and with the preference on, behaviour is unchanged.
All keys below are synthetic.

Adapted from AvenoxBeyin 3.19.0, MIT License, Copyright (c) 2026 Avenox. Cortex has no
checkpoint, chat-trace or mutation-queue commands, so the covered writes are note-create,
note-edit, task-create, task-update and receipt.
"""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from v3_package_helpers import ROOT, install, isolated_env, run_python, snapshot

KEY = 'AKIA' + 'SYNTHETICKEY0042'
ENV_LINE = 'AWS_SECRET_ACCESS_KEY=' + 'Synthetic0nlyValue' * 2

SPEC = importlib.util.spec_from_file_location('outside_secret_cli', ROOT / 'scripts/beyin_v3.py')
cli = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cli)


def tree(root):
    """File hashes plus the folder list, so a created empty folder also counts as a change."""
    root = Path(root)
    return snapshot(root), sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_dir())


class OutsideSecretRefusalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='v3-outside-secret-')
        root = Path(cls.tmp.name).resolve()
        cls.vault, cls.state = root / 'vault', root / 'state'
        cls.vault.mkdir()
        cls.env = isolated_env(root / 'home')
        installed = install(cls.vault, cls.state, cls.env)
        if installed.returncode:
            raise AssertionError(installed.stderr.decode('utf-8', errors='replace'))
        # An ordinary project folder next to the vault, as the global bridge sees it.
        cls.repo = root / 'repo'
        cls.repo.mkdir()
        (cls.vault / 'notes').mkdir(exist_ok=True)
        (cls.vault / 'notes/reference.md').write_text('Synthetic reference.\n', encoding='utf-8')
        code, _, err = cls.run_cli(cls.vault, 'sync')
        if code:
            raise AssertionError(err)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def run_cli(cls, cwd, *args, payload=None, env=None):
        done = run_python(cls.vault / 'beyin.py', ['--json', *args], cwd, env or cls.env, payload=payload)
        stdout, stderr = done.stdout.decode('utf-8'), done.stderr.decode('utf-8')
        text = stdout if stdout.strip() else stderr
        try:
            result = json.loads(text) if text.strip() else {}
        except ValueError:
            result = {'raw': text}
        return done.returncode, result, stderr

    def assert_refused(self, field, *args, payload=None, env=None):
        before = tree(self.vault), tree(self.state)
        code, result, err = self.run_cli(self.repo, *args, payload=payload, env=env)
        self.assertEqual(code, 1, (result, err))
        self.assertEqual(result.get('error'), 'OutsideSecretRefused', result)
        self.assertIn('refused: ' + field + ' holds', result['message'])
        self.assertNotIn(KEY, json.dumps(result) + err)
        self.assertNotIn('Synthetic0nlyValue', json.dumps(result) + err)
        self.assertEqual((tree(self.vault), tree(self.state)), before)

    def assert_written(self, cwd, *args, payload=None):
        code, result, err = self.run_cli(cwd, *args, payload=payload)
        self.assertEqual(code, 0, (result, err))
        return result

    # note-create -----------------------------------------------------------------------
    def test_note_create_with_a_key_is_refused_from_outside(self):
        self.assert_refused('text', 'note-create', payload={
            'source': 'notes/outside-body.md', 'text': 'Deploy notu: ' + KEY})
        self.assert_refused('metadata.tags[0]', 'note-create', payload={
            'source': 'notes/outside-tag.md', 'text': 'Temiz govde.', 'metadata': {'tags': [KEY]}})
        self.assert_refused('metadata.title', 'note-create', payload={
            'source': 'notes/outside-title.md', 'text': 'Temiz govde.', 'metadata': {'title': 'Kur ' + KEY}})
        self.assert_refused('text', 'note-create', payload={
            'source': 'notes/outside-env.md', 'text': 'Ortam:\n' + ENV_LINE + '\n'})
        self.assert_refused('metadata.facts.password', 'note-create', payload={
            'source': 'notes/numeric-fact.md', 'text': 'Temiz.', 'metadata': {'facts': {'password': 123456789}}})

    def test_note_create_from_inside_keeps_the_key_as_before(self):
        for cwd, source in ((self.vault, 'notes/inside.md'), (self.vault / 'notes', 'notes/inside-sub.md')):
            with self.subTest(cwd=cwd.name):
                result = self.assert_written(cwd, 'note-create', payload={
                    'source': source, 'text': 'Deploy notu: ' + KEY, 'metadata': {'tags': [KEY]}})
                self.assertEqual(result['secrets_redacted'], 0)
                self.assertIn(KEY, (self.vault / source).read_text(encoding='utf-8'))

    def test_a_clean_request_from_outside_writes_the_same_bytes_as_inside(self):
        # The check reads stdin once and hands the same input on: BOM, CRLF and Turkish
        # letters arrive as they do without it.
        text = 'Şirket notu: İstanbul ıspanak, çağrı ve öğün.\r\nAWS anahtarı AKIA ile başlar.\r\n'
        raw = '﻿' + json.dumps({'text': text, 'metadata': {'tags': ['güvenlik']}}, ensure_ascii=False)
        written = {}
        for name, cwd in (('inside', self.vault), ('outside', self.repo)):
            source = 'notes/clean-' + name + '.md'
            body = raw.replace('{', '{"source": "' + source + '", ', 1).encode('utf-8')
            done = subprocess.run(
                [sys.executable, str(self.vault / 'beyin.py'), '--json', 'note-create'], cwd=cwd, env=self.env,
                input=body, capture_output=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr)
            written[name] = (self.vault / source).read_bytes()
        self.assertEqual(written['inside'].replace(b'clean-inside', b'clean-outside'), written['outside'])

    def test_a_note_about_key_formats_is_not_refused(self):
        result = self.assert_written(self.repo, 'note-create', payload={
            'source': 'notes/key-formats.md',
            'text': 'AWS anahtarı AKIA ile başlar; GITHUB_TOKEN ortam değişkeninden okunur.'})
        self.assertEqual(result['secrets_redacted'], 0)

    def test_with_the_secret_filter_on_the_key_is_masked_as_before(self):
        self.assert_written(self.vault, 'preferences', '--secret-filter', 'on')
        try:
            result = self.assert_written(self.repo, 'note-create', payload={
                'source': 'notes/masked.md', 'text': 'Deploy notu: ' + KEY})
            self.assertGreater(result['secrets_redacted'], 0)
            written = (self.vault / 'notes/masked.md').read_text(encoding='utf-8')
            self.assertNotIn(KEY, written)
            self.assertIn('[REDACTED]', written)
        finally:
            self.assert_written(self.vault, 'preferences', '--secret-filter', 'off')

    # note-edit -------------------------------------------------------------------------
    def test_note_edit_with_a_key_is_refused_from_outside(self):
        note = self.vault / 'notes/edit-me.md'
        note.write_text('# Edit me\n\nPlain line.\n', encoding='utf-8')
        read = self.assert_written(self.vault, 'note-read', 'notes/edit-me.md')
        edit = {'source': 'notes/edit-me.md', 'expected_sha256': read['sha256'],
                'edits': [{'old': 'Plain line.', 'new': 'Plain line. ' + KEY}]}
        self.assert_refused('edits[0].new', 'note-edit', payload=edit)
        result = self.assert_written(self.vault, 'note-edit', payload=edit)
        self.assertEqual(result['status'], 'written')
        self.assertIn(KEY, note.read_text(encoding='utf-8'))

    # task-create / task-update ---------------------------------------------------------
    def test_task_create_and_update_with_a_key_are_refused_from_outside(self):
        task = {'source': 'tasks/outside-task.md', 'text': 'Kurulum.',
                'metadata': {'id': 'outside-task', 'title': 'Kurulum', 'status': 'active', 'owner': 'Synthetic Owner'}}
        self.assert_refused('text', 'task-create', payload=dict(task, text='Anahtar: ' + KEY))
        self.assert_refused('metadata.owner', 'task-create',
                            payload=dict(task, metadata=dict(task['metadata'], owner=KEY)))
        created = self.assert_written(self.repo, 'task-create', payload=task)
        update = {'id': 'outside-task', 'expected_revision': created['revision']}
        self.assert_refused('changes.next_action', 'task-update',
                            payload=dict(update, changes={'next_action': 'Sonra ' + KEY}))
        self.assert_refused('changes.title', 'task-update', payload=dict(update, changes={'title': KEY}))
        self.assert_written(self.vault, 'task-update', payload=dict(update, changes={'next_action': 'Sonra ' + KEY}))
        self.assertIn(KEY, (self.vault / 'tasks/outside-task.md').read_text(encoding='utf-8'))

    # receipt ---------------------------------------------------------------------------
    def test_receipt_with_a_key_is_refused_from_outside(self):
        base = ('receipt', '--harness', 'codex', '--ref', 'notes/reference.md')
        self.assert_refused('--summary', *base, '--event-id', 'outside-r1', '--summary', 'Bitti ' + KEY)
        self.assert_refused('--event-id', *base, '--event-id', KEY, '--summary', 'Temiz ozet.')
        self.assert_refused('--link[0]', *base, '--event-id', 'outside-r2', '--summary', 'Temiz ozet.',
                            '--link', 'https://example.com/pr?token=' + KEY)
        summary = self.repo / 'summary.txt'
        summary.write_text('Ozet\n' + ENV_LINE + '\n', encoding='utf-8')
        self.assert_refused('--summary-file', *base, '--event-id', 'outside-r3', '--summary-file', summary)
        self.assert_refused('summary', 'receipt', '--harness', 'codex', payload={
            'event_id': 'outside-r4', 'summary': 'Bitti ' + KEY, 'refs': ['notes/reference.md']})
        result = self.assert_written(self.vault, *base, '--event-id', 'inside-r1', '--summary', 'Bitti ' + KEY)
        self.assertIn(KEY, (self.vault / result['source']).read_text(encoding='utf-8'))

    def test_an_inside_receipt_retried_exactly_from_outside_is_unchanged(self):
        args = ('receipt', '--harness', 'codex', '--event-id', 'retry-r1',
                '--summary', 'Temiz ozet, AKIA biçimi anlatıldı.', '--ref', 'notes/reference.md')
        first = self.assert_written(self.vault, *args)
        path = self.vault / first['source']
        written = path.read_bytes()
        again = self.assert_written(self.repo, *args)
        self.assertEqual(again['source'], first['source'])
        self.assertEqual(path.read_bytes(), written)

    # what does not change the decision ------------------------------------------------
    def test_refusal_holds_with_agent_session_variables(self):
        env = dict(self.env, BEYIN_V3_SKIP='1', BEYIN_V3_INTERNAL='1', CLAUDE_CODE_SESSION_ID='synthetic-session')
        self.assert_refused('text', 'note-create', env=env, payload={
            'source': 'notes/outside-env-vars.md', 'text': 'Deploy notu: ' + KEY})

    def test_a_key_in_an_input_file_name_is_refused_by_option_name(self):
        named = self.repo / (KEY + '.json')
        named.write_text(json.dumps({'source': 'notes/named.md', 'text': 'Temiz.'}), encoding='utf-8')
        self.assert_refused('--file', 'note-create', '--file', named)
        self.assert_refused('--file', 'note-create', '--file', self.repo / ('missing-' + KEY + '.json'))
        self.assert_refused('--summary-file', 'receipt', '--event-id', 'named-r1', '--ref', 'notes/reference.md',
                            '--summary-file', self.repo / ('missing-' + KEY + '.txt'))

    def test_a_pretty_printed_facts_list_is_read_like_the_metadata_filter(self):
        # The existing facts filter reads `password: "..."` for a list element; so does the check.
        request = self.repo / 'facts.json'
        request.write_text(json.dumps({'source': 'notes/outside-facts.md', 'text': 'Temiz.',
                                       'metadata': {'facts': {'password': ['hunter2hunter2']}}}, indent=2),
                           encoding='utf-8')
        self.assert_refused('metadata.facts.password[0]', 'note-create', '--file', request)

    def test_a_custom_literal_counts(self):
        # A value the owner listed in secret-patterns.txt is a secret here too.
        literal = 'c0ffee0123456789abcdef42'
        patterns = self.state / 'secret-patterns.txt'
        patterns.write_text(literal + '\n', encoding='utf-8')
        try:
            self.assert_refused('--session', 'receipt', '--event-id', 'literal-r1', '--summary', 'Temiz ozet.',
                                '--ref', 'notes/reference.md', '--session', literal)
        finally:
            patterns.unlink()

    def test_reads_are_not_checked(self):
        code, result, err = self.run_cli(self.repo, 'note-read', 'notes/reference.md')
        self.assertEqual(code, 0, (result, err))
        code, result, err = self.run_cli(self.repo, 'context', KEY)
        self.assertNotEqual(result.get('error'), 'OutsideSecretRefused', result)

    # in-process ------------------------------------------------------------------------
    def test_an_input_is_read_once(self):
        request = self.repo / 'once.json'
        request.write_text(json.dumps({'source': 'notes/read-once.md', 'text': 'Temiz.'}), encoding='utf-8')
        argv = ['--vault', str(self.vault), '--state', str(self.state), 'note-create', '--file', str(request)]
        self.assertTrue(cli.outside_vault(self.vault))  # The suite runs from the checkout.
        with patch.object(cli, 'read_json', wraps=cli.read_json) as reader:
            result, code = cli.main(argv, return_result=True)
        self.assertEqual(code, 0, result)
        self.assertEqual(reader.call_count, 1)
        summary = self.repo / 'once.txt'
        summary.write_text('Temiz ozet.\n', encoding='utf-8')
        opened = []
        original = Path.open

        def counting(path, *args, **kwargs):
            if Path(path) == summary:
                opened.append(path)
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', counting):
            result, code = cli.main(['--vault', str(self.vault), '--state', str(self.state), 'receipt',
                                     '--event-id', 'read-once-r1', '--summary-file', str(summary),
                                     '--ref', 'notes/reference.md'], return_result=True)
        self.assertEqual(code, 0, result)
        self.assertEqual(len(opened), 1)

    def test_embedded_refusal_leaves_the_callers_stdin_alone(self):
        stream = io.StringIO(json.dumps({'source': 'notes/embedded.md', 'text': 'Deploy ' + KEY}))
        argv = ['--vault', str(self.vault), '--state', str(self.state), 'note-create']
        with patch('sys.stdin', stream):
            result, code = cli.main(argv, return_result=True)
            self.assertIs(sys.stdin, stream)
        self.assertEqual((code, result['error']), (1, 'OutsideSecretRefused'))
        self.assertEqual(stream.read(), '')
        self.assertFalse((self.vault / 'notes/embedded.md').exists())

    def test_a_working_folder_is_inside_only_by_identity(self):
        self.assertFalse(cli.outside_vault(self.vault, cwd=self.vault / 'notes'))
        self.assertTrue(cli.outside_vault(self.vault, cwd=self.repo))
        link = self.repo / 'vault-link'
        try:
            link.symlink_to(self.vault, target_is_directory=True)
        except (OSError, NotImplementedError):
            return
        self.assertFalse(cli.outside_vault(self.vault, cwd=link / 'notes'))


if __name__ == '__main__':
    unittest.main()
