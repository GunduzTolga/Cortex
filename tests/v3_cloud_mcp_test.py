"""scripts/cortex_bulut_mcp.py: the engine MCP over a copy of the vault's GitHub repository, its writes sent there.

GitHub is two stand-ins here. The writes go to a fake `gh api` (a function standing in for subprocess.run): it keeps
the files a PUT creates and answers 422 for one that exists, as GitHub does without a sha. The copy is cloned from a
git repository in a temporary folder. Nothing is sent anywhere.
"""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import cortex_bulut_mcp as bulut  # noqa: E402


class FakeGh:
    """`gh api` over a dict of files: GET a repository, PUT a new file."""

    def __init__(self, files=None, refuse=None, repo_status=0):
        self.files = dict(files or {})
        self.refuse, self.repo_status = refuse, repo_status
        self.calls = []

    def __call__(self, argv, input=None, capture_output=True, timeout=None):
        self.calls.append((argv, input))
        assert argv[:2] == ['gh', 'api'], argv
        args = argv[2:]

        def answer(code, out='', err=''):
            return subprocess.CompletedProcess(argv, code, out.encode('utf-8'), err.encode('utf-8'))

        if args[0] != '-X':
            if self.repo_status:
                return answer(1, err='gh: Not Found (HTTP %d)' % self.repo_status)
            return answer(0, 'main\n')
        assert args[:2] == ['-X', 'PUT'] and args[3:] == ['--input', '-'], args
        if self.refuse:
            return answer(1, err='gh: Resource not accessible (HTTP %d)' % self.refuse)
        path = unquote(args[2].split('/contents/', 1)[1])
        body = json.loads(input)
        assert set(body) == {'message', 'content', 'branch'}, 'never a sha: nothing is overwritten'
        if path in self.files:
            return answer(1, err='gh: Invalid request. "sha" wasn\'t supplied. (HTTP 422)')
        self.files[path] = base64.b64decode(body['content']).decode('utf-8')
        return answer(0, '{}')


PRIVATE_CANARY = 'GIZLI-KANARYA-7f3a'
TOKEN = 'ghp_' + 'b' * 36
NOTES = {
    'notes/kuvars.md': '---\ntitle: Kuvars planı\n---\nQuartz rollout plan for the amber team, on Tuesday.\n',
    'notes/gizli.md': '---\nvisibility: private\n---\nQuartz rollout amber ' + PRIVATE_CANARY + '\n',
    'notes/sir.md': 'Quartz rollout amber deploy key: ' + TOKEN + '\n',
}


def git(*args):
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com', '-c', 'init.defaultBranch=main',
                    *args], check=True, capture_output=True)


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


class Case(unittest.TestCase):
    """Each test: a vault repository of its own (the GitHub stand-in) and an empty cache."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='v3-bulut-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.origin = self.root / 'Cortex-Vault'
        git('init', '-q', str(self.origin))
        commit(self.origin, NOTES)
        self.cache, self.clock = self.root / 'cache', Clock()

    def session(self, gh, repo='me/Cortex-Vault'):
        copy = bulut.Copy(repo, home=self.cache, url=self.origin.as_uri(), clock=self.clock)
        server = bulut.CloudServer(repo, bulut.Github(repo, run=gh), copy)
        started = server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                 'params': {'protocolVersion': '2025-06-18'}})
        return server, started


def call(server, name, arguments):
    answer = server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                            'params': {'name': name, 'arguments': arguments}})
    return answer.get('result'), answer.get('error')


class CloudMcpTest(Case):
    def test_offers_the_engines_four_tools_with_their_own_schemas(self):
        server, started = self.session(FakeGh())
        self.assertEqual(started['result']['serverInfo']['name'], 'cortex-bulut')
        self.assertIn('private are never returned', started['result']['instructions'])
        listed = server.handle({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'})['result']['tools']
        self.assertEqual(listed, [dict(tool) for tool in bulut.mcp.TOOLS])

    def test_search_and_context_read_the_copy_but_never_a_private_note_or_a_secret(self):
        server, _ = self.session(FakeGh())
        result, error = call(server, 'search', {'query': 'Quartz rollout amber', 'limit': 10})
        self.assertIsNone(error)
        found = [item['source'] for item in result['structuredContent']['results']]
        self.assertIn('notes/kuvars.md', found)
        self.assertNotIn('notes/gizli.md', found)
        result, _ = call(server, 'context', {'query': 'Quartz rollout amber'})
        for answer in (json.dumps(result, ensure_ascii=False),
                       json.dumps(call(server, 'search', {'query': 'Quartz', 'limit': 10})[0], ensure_ascii=False)):
            self.assertNotIn(PRIVATE_CANARY, answer)
            self.assertNotIn(TOKEN, answer)
        # The copy is the vault's: nothing in it changed, and it sits in the cache, outside the vault repository.
        copy = self.cache / 'me__Cortex-Vault' / 'kasa'
        self.assertEqual(subprocess.run(['git', '-C', str(copy), 'status', '--porcelain'], capture_output=True,
                                        text=True).stdout, '')

    def test_the_copy_follows_github_a_minute_or_a_write_later(self):
        server, _ = self.session(FakeGh())

        def found(query):
            result, _ = call(server, 'search', {'query': query, 'limit': 10})
            return [item['source'] for item in result['structuredContent']['results']]

        commit(self.origin, {'knowledge/yeni.md': 'Zirkon kararı: masaüstü sürümü cuma çıkar.\n'})
        self.assertNotIn('knowledge/yeni.md', found('Zirkon'))   # read under a minute ago: the same copy
        self.clock.now += bulut.FRESH_SECONDS
        self.assertIn('knowledge/yeni.md', found('Zirkon'))
        commit(self.origin, {'knowledge/oniks.md': 'Oniks notu: telefon sürümü pazartesi.\n'})
        self.assertNotIn('knowledge/oniks.md', found('Oniks'))
        written, _ = call(server, 'note_create', {'source': 'notes/baska.md', 'text': 'başka'})
        self.assertFalse(written['isError'])
        self.assertIn('knowledge/oniks.md', found('Oniks'))      # a write here: the next read fetches

    def test_a_folder_that_is_not_its_own_copy_is_never_touched(self):
        other = self.cache / 'me__Cortex-Vault' / 'kasa'
        git('init', '-q', str(other))
        git('-C', str(other), 'remote', 'add', 'origin', 'https://example.com/baska.git')
        (other / 'benim.md').write_text('benim notum\n', encoding='utf-8')
        _, started = self.session(FakeGh())
        self.assertIn('kasanın kopyası değil', started['error']['message'])
        self.assertEqual((other / 'benim.md').read_text(encoding='utf-8'), 'benim notum\n')

    def test_a_copy_that_cannot_be_cloned_is_said_plainly(self):
        self.origin = self.root / 'yok'
        _, started = self.session(FakeGh())
        self.assertIn("Kasanın kopyası GitHub'dan alınamadı", started['error']['message'])

    def test_note_create_writes_a_new_note_with_the_engines_frontmatter_and_masks_secrets(self):
        gh = FakeGh()
        server, _ = self.session(gh)
        token = 'ghp_' + 'a' * 36
        result, error = call(server, 'note_create', {
            'source': 'knowledge/kararlar/openbot.md', 'text': 'OpenBot incelendi. Jeton: ' + token,
            'metadata': {'title': 'OpenBot değerlendirmesi', 'tags': ['karar'], 'kind': 'decision'}})
        self.assertIsNone(error)
        self.assertFalse(result['isError'])
        self.assertEqual(result['structuredContent'], {'source': 'knowledge/kararlar/openbot.md', 'status': 'created'})
        written = gh.files['knowledge/kararlar/openbot.md']
        self.assertTrue(written.startswith('---\n{'), written)
        header = json.loads(written.split('---\n')[1])
        self.assertEqual(header['title'], 'OpenBot değerlendirmesi')
        self.assertEqual(header['tags'], ['karar'])
        self.assertNotIn(token, written)
        self.assertIn('[REDACTED]', written)

    def test_note_create_never_overwrites(self):
        gh = FakeGh({'knowledge/var.md': 'eski'})
        server, _ = self.session(gh)
        result, _ = call(server, 'note_create', {'source': 'knowledge/var.md', 'text': 'yeni'})
        self.assertTrue(result['isError'])
        self.assertIn('üzerine yazmaz', result['content'][0]['text'])
        self.assertEqual(gh.files['knowledge/var.md'], 'eski')

    def test_note_create_keeps_to_notes_and_knowledge_and_the_engine_rules(self):
        gh = FakeGh()
        server, _ = self.session(gh)
        for source in ('🧠 500-Knowledge/x.md', 'knowledge/../x.md', 'knowledge/.gizli/x.md', 'knowledge/v3/x.md',
                       'daily/v3/x.md', 'notes/x.txt', 'notes/CON.md', 'notes\\x.md'):
            result, error = call(server, 'note_create', {'source': source, 'text': 'metin'})
            self.assertIsNotNone(error, source)
            self.assertEqual(error['data'], {'field': 'source'}, source)
        _, error = call(server, 'note_create', {'source': 'notes/a.md', 'text': '---\ntitle: x\n---\nmetin'})
        self.assertEqual(error['data'], {'field': 'text'})
        _, error = call(server, 'note_create', {'source': 'notes/a.md', 'text': 'x', 'metadata': {'kind': 'Task'}})
        self.assertEqual(error['data'], {'field': 'metadata.kind'})
        self.assertEqual(gh.files, {})

    def test_capture_writes_a_yakala_card_and_takes_the_next_name_when_one_is_taken(self):
        gh = FakeGh()
        server, _ = self.session(gh)
        first, _ = call(server, 'capture', {'title': 'Bir sayfa', 'text': 'içerik', 'origin': 'claude-code',
                                            'url': 'https://example.com/a'})
        second, _ = call(server, 'capture', {'title': 'Bir sayfa', 'text': 'içerik', 'origin': 'claude-code',
                                             'url': 'https://example.com/a'})
        one, two = first['structuredContent']['source'], second['structuredContent']['source']
        self.assertTrue(one.startswith('📥 000-Inbox/Yakala/') and one.endswith('-bir-sayfa.md'), one)
        self.assertEqual(two, one[:-3] + '-2.md')
        card = gh.files[one]
        for line in ('tur: "yakala"', 'untrusted: true', 'arac: "mcp"', 'uygulama: "claude-code"',
                     'visibility: "internal"', 'url: "https://example.com/a"'):
            self.assertIn(line, card)
        self.assertIn('## Icerik\n\niçerik', card)
        put = gh.calls[-1][0][4]
        self.assertIn('/contents/%F0%9F%93%A5%20000-Inbox/Yakala/', put)

    def test_capture_refuses_a_private_address(self):
        server, _ = self.session(FakeGh())
        _, error = call(server, 'capture', {'title': 'x', 'text': 'y', 'origin': 'o', 'url': 'http://127.0.0.1/a'})
        self.assertEqual(error['data'], {'field': 'url'})

    def test_a_repository_it_cannot_see_or_write_is_said_plainly(self):
        server, started = self.session(FakeGh(repo_status=404))
        self.assertIn('Cortex-Vault deposunu ekle', started['error']['message'])
        server, _ = self.session(FakeGh(refuse=403))
        result, _ = call(server, 'note_create', {'source': 'notes/a.md', 'text': 'x'})
        self.assertTrue(result['isError'])
        self.assertIn('yazma izniyle ekle', result['content'][0]['text'])

    def test_no_gh_is_said_plainly(self):
        def missing(*_args, **_kwargs):
            raise FileNotFoundError('gh')
        _, started = self.session(missing)
        self.assertIn('GitHub CLI (gh) bulunamadı', started['error']['message'])

    def test_the_vault_repository_is_named_or_found_beside_this_checkout(self):
        self.assertEqual(bulut.vault_repo({'CORTEX_VAULT_REPO': ' a/kasa '}), 'a/kasa')

        def remote(url):
            return lambda *_args, **_kwargs: subprocess.CompletedProcess([], 0, url.encode(), b'')
        for url in ('https://github.com/Ben/Cortex.git', 'git@github.com:Ben/Cortex.git',
                    'http://local_proxy@127.0.0.1:4/git/Ben/Cortex'):
            self.assertEqual(bulut.vault_repo({}, run=remote(url)), 'Ben/Cortex-Vault', url)
        self.assertIsNone(bulut.vault_repo({}, run=remote('')))

    def test_mcp_json_starts_this_server(self):
        config = json.loads((ROOT / '.mcp.json').read_text(encoding='utf-8'))
        server = config['mcpServers']['cortex-bulut']
        self.assertEqual(server['command'], 'python3')
        self.assertTrue(server['args'][0].endswith('/scripts/cortex_bulut_mcp.py'))


if __name__ == '__main__':
    unittest.main()
