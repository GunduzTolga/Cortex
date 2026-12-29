"""scripts/cortex_bulut_mcp.py: the engine MCP over a git copy of the vault's repository, its writes pushed there.

GitHub is a git repository in a temporary folder here (it takes pushes into its own checkout), so every test clones,
fetches and pushes for real without the network.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import cortex_bulut_mcp as bulut  # noqa: E402

PRIVATE_CANARY = 'GIZLI-KANARYA-7f3a'
TOKEN = 'ghp_' + 'b' * 36
NOTES = {
    'notes/kuvars.md': '---\ntitle: Kuvars planı\n---\nQuartz rollout plan for the amber team, on Tuesday.\n',
    'notes/gizli.md': '---\nvisibility: private\n---\nQuartz rollout amber ' + PRIVATE_CANARY + '\n',
    'notes/sir.md': 'Quartz rollout amber deploy key: ' + TOKEN + '\n',
    'knowledge/var.md': 'eski\n',
}
IDENTITY = ['-c', 'user.name=Test', '-c', 'user.email=test@example.com']


def git(*args):
    return subprocess.run(['git', *IDENTITY, '-c', 'init.defaultBranch=main', *args], check=True,
                          capture_output=True, text=True, encoding='utf-8').stdout.strip()


def commit(origin, files):
    for name, text in files.items():
        path = origin / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    git('-C', str(origin), 'add', '-A')
    git('-C', str(origin), 'commit', '-q', '-m', 'notlar')


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CloudMcpTest(unittest.TestCase):
    """Each test: a vault repository of its own (the GitHub stand-in) and an empty cache."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='v3-bulut-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.origin = self.root / 'Cortex-Vault'
        git('init', '-q', str(self.origin))
        git('-C', str(self.origin), 'config', 'receive.denyCurrentBranch', 'updateInstead')
        commit(self.origin, NOTES)
        self.cache, self.clock = self.root / 'cache', Clock()
        self.run = subprocess.run

    def session(self, repo='me/Cortex-Vault'):
        def run(argv, **kwargs):
            return self.run(argv, **kwargs)
        self.copy = bulut.Copy(repo, home=self.cache, url=self.origin.as_uri(), run=run, clock=self.clock)
        server = bulut.CloudServer(repo, self.copy)
        started = server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                 'params': {'protocolVersion': '2025-06-18'}})
        return server, started

    def call(self, server, name, arguments):
        answer = server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                                'params': {'name': name, 'arguments': arguments}})
        return answer.get('result'), answer.get('error')

    def on_github(self, path):
        target = self.origin.joinpath(*path.split('/'))
        return target.read_text(encoding='utf-8') if target.is_file() else None

    def found(self, server, query):
        result, _ = self.call(server, 'search', {'query': query, 'limit': 10})
        return [item['source'] for item in result['structuredContent']['results']]

    def copy_is_githubs(self):
        here = str(self.copy.vault)
        self.assertEqual(git('-C', here, 'status', '--porcelain'), '')
        self.assertEqual(git('-C', here, 'rev-parse', 'HEAD'), git('-C', str(self.origin), 'rev-parse', 'HEAD'))

    # --- the contract --------------------------------------------------------------------------------------------
    def test_offers_the_engines_four_tools_with_their_own_schemas(self):
        server, started = self.session()
        self.assertEqual(started['result']['serverInfo']['name'], 'cortex-bulut')
        self.assertIn('private are never returned', started['result']['instructions'])
        listed = server.handle({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'})['result']['tools']
        self.assertEqual(listed, [dict(tool) for tool in bulut.mcp.TOOLS])

    def test_mcp_json_starts_this_server(self):
        config = json.loads((ROOT / '.mcp.json').read_text(encoding='utf-8'))
        server = config['mcpServers']['cortex-bulut']
        self.assertEqual(server['command'], 'python3')
        self.assertTrue(server['args'][0].endswith('/scripts/cortex_bulut_mcp.py'))

    # --- reading -------------------------------------------------------------------------------------------------
    def test_search_and_context_read_the_copy_but_never_a_private_note_or_a_secret(self):
        server, _ = self.session()
        found = self.found(server, 'Quartz rollout amber')
        self.assertIn('notes/kuvars.md', found)
        self.assertNotIn('notes/gizli.md', found)
        result, _ = self.call(server, 'context', {'query': 'Quartz rollout amber'})
        for answer in (json.dumps(result, ensure_ascii=False),
                       json.dumps(self.call(server, 'search', {'query': 'Quartz', 'limit': 10})[0],
                                  ensure_ascii=False)):
            self.assertNotIn(PRIVATE_CANARY, answer)
            self.assertNotIn(TOKEN, answer)
        self.copy_is_githubs()

    def test_the_searchs_index_is_made_behind_the_copy_not_at_every_question(self):
        import beyin_v3_arama as arama
        server, _ = self.session()
        self.found(server, 'kombi')
        self.assertFalse(arama.missing(server.open_store()))
        with mock.patch.object(arama, '_step', side_effect=AssertionError('indexed for a question')):
            self.found(server, 'kombi')

    def test_the_copy_follows_github_a_minute_or_a_write_later(self):
        server, _ = self.session()
        commit(self.origin, {'knowledge/yeni.md': 'Zirkon kararı: masaüstü sürümü cuma çıkar.\n'})
        self.assertNotIn('knowledge/yeni.md', self.found(server, 'Zirkon'))   # read under a minute ago
        self.clock.now += bulut.FRESH_SECONDS
        self.assertIn('knowledge/yeni.md', self.found(server, 'Zirkon'))
        commit(self.origin, {'knowledge/oniks.md': 'Oniks notu: telefon sürümü pazartesi.\n'})
        self.assertNotIn('knowledge/oniks.md', self.found(server, 'Oniks'))
        written, _ = self.call(server, 'note_create', {'source': 'notes/baska.md', 'text': 'Safir notu.'})
        self.assertFalse(written['isError'])
        found = self.found(server, 'Oniks Safir')
        self.assertIn('knowledge/oniks.md', found)    # a write here: the next read fetches
        self.assertIn('notes/baska.md', found)        # and finds the note just written

    def test_a_folder_that_is_not_its_own_copy_is_never_touched(self):
        other = self.cache / 'me__Cortex-Vault' / 'kasa'
        git('init', '-q', str(other))
        git('-C', str(other), 'remote', 'add', 'origin', 'https://example.com/baska.git')
        (other / 'benim.md').write_text('benim notum\n', encoding='utf-8')
        _, started = self.session()
        self.assertIn('kasanın kopyası değil', started['error']['message'])
        self.assertEqual((other / 'benim.md').read_text(encoding='utf-8'), 'benim notum\n')

    def test_a_repository_that_cannot_be_cloned_is_said_plainly(self):
        self.origin = self.root / 'yok'
        _, started = self.session()
        self.assertIn('Oturuma Cortex-Vault deposunu ekle', started['error']['message'])

    # --- writing -------------------------------------------------------------------------------------------------
    def test_note_create_pushes_a_new_note_with_the_engines_frontmatter_and_masks_secrets(self):
        server, _ = self.session()
        token = 'ghp_' + 'a' * 36
        result, error = self.call(server, 'note_create', {
            'source': 'knowledge/kararlar/openbot.md', 'text': 'OpenBot incelendi. Jeton: ' + token,
            'metadata': {'title': 'OpenBot değerlendirmesi', 'tags': ['karar'], 'kind': 'decision'}})
        self.assertIsNone(error)
        self.assertFalse(result['isError'], result)
        self.assertEqual(result['structuredContent'], {'source': 'knowledge/kararlar/openbot.md', 'status': 'created'})
        written = self.on_github('knowledge/kararlar/openbot.md')
        self.assertTrue(written.startswith('---\n{'), written)
        header = json.loads(written.split('---\n')[1])
        self.assertEqual((header['title'], header['tags']), ('OpenBot değerlendirmesi', ['karar']))
        self.assertNotIn(token, written)
        self.assertIn('[REDACTED]', written)
        self.assertEqual(git('-C', str(self.origin), 'log', '-1', '--format=%s'),
                         'Cortex: yeni not, OpenBot değerlendirmesi')
        self.copy_is_githubs()

    def test_note_create_never_overwrites(self):
        server, _ = self.session()
        result, _ = self.call(server, 'note_create', {'source': 'knowledge/var.md', 'text': 'yeni'})
        self.assertTrue(result['isError'])
        self.assertIn('üzerine yazmaz', result['content'][0]['text'])
        self.assertEqual(self.on_github('knowledge/var.md'), 'eski\n')
        self.copy_is_githubs()

    def test_note_create_keeps_to_notes_and_knowledge_and_the_engine_rules(self):
        server, _ = self.session()
        before = git('-C', str(self.origin), 'rev-parse', 'HEAD')
        for source in ('🧠 500-Knowledge/x.md', 'knowledge/../x.md', 'knowledge/.gizli/x.md', 'knowledge/v3/x.md',
                       'daily/v3/x.md', 'notes/x.txt', 'notes/CON.md', 'notes\\x.md'):
            _, error = self.call(server, 'note_create', {'source': source, 'text': 'metin'})
            self.assertIsNotNone(error, source)
            self.assertEqual(error['data'], {'field': 'source'}, source)
        _, error = self.call(server, 'note_create', {'source': 'notes/a.md', 'text': '---\ntitle: x\n---\nmetin'})
        self.assertEqual(error['data'], {'field': 'text'})
        _, error = self.call(server, 'note_create', {'source': 'notes/a.md', 'text': 'x',
                                                      'metadata': {'kind': 'Task'}})
        self.assertEqual(error['data'], {'field': 'metadata.kind'})
        self.assertEqual(git('-C', str(self.origin), 'rev-parse', 'HEAD'), before)

    @unittest.skipIf(os.name == 'nt', 'git for Windows checks a symlink out as a plain file')
    def test_note_create_never_writes_through_a_linked_folder(self):
        outside = self.root / 'disari'
        outside.mkdir()
        os.symlink(outside, self.origin / 'notes' / 'bag')
        commit(self.origin, {})
        server, _ = self.session()
        result, _ = self.call(server, 'note_create', {'source': 'notes/bag/x.md', 'text': 'metin'})
        self.assertTrue(result['isError'])
        self.assertIn('bağlantının ardına yazmaz', result['content'][0]['text'])
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_path_the_disk_refuses_is_said_plainly(self):
        commit(self.origin, {'notes/dosya': 'bir dosya, klasör değil\n'})
        server, _ = self.session()
        result, _ = self.call(server, 'note_create', {'source': 'notes/dosya/x.md', 'text': 'metin'})
        self.assertTrue(result['isError'])
        self.assertIn('Not bu yola yazılamadı', result['content'][0]['text'])
        self.copy_is_githubs()

    def test_capture_pushes_a_yakala_card_and_takes_the_next_name_when_one_is_taken(self):
        server, _ = self.session()
        arguments = {'title': 'Bir sayfa', 'text': 'içerik', 'origin': 'claude-code', 'url': 'https://example.com/a'}
        # A card is named by its minute: two of them a second apart fell on either side of one (28 December, the release).
        import beyin_v3_yakala as yakala
        with mock.patch.object(yakala, 'now', return_value=yakala.now()):
            first, _ = self.call(server, 'capture', arguments)
            second, _ = self.call(server, 'capture', arguments)
        one, two = first['structuredContent']['source'], second['structuredContent']['source']
        self.assertTrue(one.startswith('📥 000-Inbox/Yakala/') and one.endswith('-bir-sayfa.md'), one)
        self.assertEqual(two, one[:-3] + '-2.md')
        card = self.on_github(one)
        for line in ('tur: "yakala"', 'untrusted: true', 'arac: "mcp"', 'uygulama: "claude-code"',
                     'visibility: "internal"', 'url: "https://example.com/a"'):
            self.assertIn(line, card)
        self.assertIn('## Icerik\n\niçerik', card)

    def test_capture_refuses_a_private_address(self):
        server, _ = self.session()
        _, error = self.call(server, 'capture', {'title': 'x', 'text': 'y', 'origin': 'o', 'url': 'http://127.0.0.1/a'})
        self.assertEqual(error['data'], {'field': 'url'})

    def test_a_push_that_loses_a_race_is_made_again_on_the_newer_commit(self):
        server, _ = self.session()
        raced = []

        def racing(argv, **kwargs):
            if 'push' in argv and not raced:
                raced.append(True)
                commit(self.origin, {'notes/araya.md': 'araya giren not\n'})
            return subprocess.run(argv, **kwargs)
        self.run = racing
        result, _ = self.call(server, 'note_create', {'source': 'notes/yarisan.md', 'text': 'yarışan not'})
        self.assertFalse(result['isError'], result)
        self.assertEqual(self.on_github('notes/araya.md'), 'araya giren not\n')
        self.assertIn('yarışan not', self.on_github('notes/yarisan.md'))
        self.copy_is_githubs()

    def test_a_refused_push_is_said_plainly_and_leaves_nothing_behind(self):
        server, _ = self.session()
        hook = self.origin / '.git' / 'hooks' / 'pre-receive'
        hook.write_text('#!/bin/sh\necho "Write access not permitted" >&2\nexit 1\n', encoding='utf-8')
        hook.chmod(0o755)
        result, _ = self.call(server, 'note_create', {'source': 'notes/red.md', 'text': 'reddedilecek'})
        self.assertTrue(result['isError'])
        self.assertIn('yazmayı reddetti', result['content'][0]['text'])
        self.assertIsNone(self.on_github('notes/red.md'))
        self.copy_is_githubs()
        self.assertFalse((self.copy.vault / 'notes' / 'red.md').exists())

    def test_the_vault_repository_is_named_or_found_beside_this_checkout(self):
        self.assertEqual(bulut.vault_repo({'CORTEX_VAULT_REPO': ' a/kasa '}), 'a/kasa')

        def remote(url):
            return lambda *_args, **_kwargs: subprocess.CompletedProcess([], 0, url.encode(), b'')
        for url in ('https://github.com/Ben/Cortex.git', 'git@github.com:Ben/Cortex.git',
                    'http://local_proxy@127.0.0.1:4/git/Ben/Cortex'):
            self.assertEqual(bulut.vault_repo({}, run=remote(url)), 'Ben/Cortex-Vault', url)
        self.assertIsNone(bulut.vault_repo({}, run=remote('')))


if __name__ == '__main__':
    unittest.main()
