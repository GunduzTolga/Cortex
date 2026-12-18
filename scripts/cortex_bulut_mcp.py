"""Cortex's MCP door for a session that has no vault on its disk: `cortex-bulut`.

A Claude Code session in the cloud (claude.ai/code, the Claude app) works in this repository, not in the person's
vault: there is no index to read and no file to write next to. This server gives such a session the engine MCP's
two writing tools, `capture` and `note_create`, with the same names, schemas and rules, and writes each new note
straight into the vault's GitHub repository, as the phone does. The desktop and the server take it in at their next
sync; the phone sees it at once.

It never reads the vault: no search, no context. Reading would mean bringing the vault, private notes included, onto
a machine in the cloud; that is a separate decision, not made here.

The rules are the engine's own, kept here rather than left to the client:
- `capture` writes one Yakala card into 📥 000-Inbox/Yakala/, marked untrusted, the card the engine MCP writes;
- `note_create` writes under notes/ or knowledge/ only, with the engine's name rules and its frontmatter writer;
  no task, no receipt, no managed folder;
- a new file only: GitHub refuses to create a file that exists without its sha, and no sha is ever sent, so nothing
  is overwritten; a capture whose name is taken takes the next one;
- known secret formats are masked before anything is written (the engine's redaction).

The repository is CORTEX_VAULT_REPO ("owner/name"), or <owner of this checkout>/Cortex-Vault. GitHub is reached
through the GitHub CLI (`gh api`), signed in on a computer, given by the environment in a cloud session. Standard
library only, as the engine. Wired in this repository's .mcp.json; docs/v3/MCP.md, "Bulutta".
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))

import beyin_v3_mcp as mcp  # noqa: E402  (the engine MCP: its framing, schemas, sentences and checks)

SERVER_NAME = 'cortex-bulut'
VAULT_NAME = 'Cortex-Vault'
WRITE_TOOLS = tuple(dict(tool) for tool in mcp.TOOLS if tool['name'] in ('capture', 'note_create'))
WRITE_NAMES = tuple(tool['name'] for tool in WRITE_TOOLS)
# Folders the engine keeps for its own writers (beyin_v3_notes._checked_source); a note never goes there.
MANAGED = (('knowledge', 'v3'), ('daily', 'v3'))

INSTRUCTIONS = ("Cortex is the user's Markdown note vault, kept in a GitHub repository. This session can add to it "
                "but not read it: capture saves outside content (a page, a message) to the inbox, marked "
                "untrusted; note_create writes a new note under notes/ or knowledge/, such as what was learned or "
                "decided in this session. Neither overwrites a note. Ask the user before each write.")
NO_GH = ("GitHub CLI (gh) bulunamadı; Cortex kasaya buradan yazamıyor. Bulut oturumunda gh hazır gelir, "
         "bilgisayarda gh kurup gh auth login yap.")
NO_REPO = ("Kasanın deposu ({repo}) bu oturumdan görülemiyor. Oturuma Cortex-Vault deposunu ekle ya da "
           "CORTEX_VAULT_REPO ortam değişkenine kasanın deposunu yaz (sahip/ad).")
NO_WRITE = ("GitHub kasanın deposuna ({repo}) yazmayı reddetti. Bu oturumda depoya yazma izni yok: depoyu "
            "oturuma yazma izniyle ekle.")
OFFLINE = "GitHub'a ulaşılamadı ({detail}); not yazılmadı, birazdan yeniden dene."


class Github:
    """The vault repository through `gh api`: one GET to find it, one PUT per new file."""

    def __init__(self, repo, run=subprocess.run):
        self.repo, self.run = repo, run
        self.branch = None

    def call(self, args, body=None):
        try:
            done = self.run(['gh', 'api', *args], input=None if body is None else json.dumps(body).encode('utf-8'),
                            capture_output=True, timeout=60)
        except FileNotFoundError:
            raise mcp.Refusal(-32001, NO_GH, {'reason': 'no_gh'}) from None
        except subprocess.TimeoutExpired:
            raise mcp.ToolFailure(OFFLINE.format(detail='zaman aşımı')) from None
        if done.returncode == 0:
            return 0, done.stdout.decode('utf-8', 'replace')
        said = done.stderr.decode('utf-8', 'replace')
        status = re.search(r'\(HTTP (\d{3})\)', said)
        return (int(status.group(1)) if status else -1), mcp.one_line(said)[:200]

    def open(self):
        status, out = self.call(['repos/' + self.repo, '--jq', '.default_branch'])
        if status != 0:
            if status in (401, 403, 404):
                raise mcp.Refusal(-32001, NO_REPO.format(repo=self.repo), {'reason': 'no_repo'})
            raise mcp.Refusal(-32001, OFFLINE.format(detail=out or 'bilinmeyen hata'), {'reason': 'offline'})
        self.branch = out.strip() or 'main'

    def create(self, path, text, message):
        """A new file: True, or False when one is there already (GitHub's 422 for a missing sha)."""
        body = {'message': message, 'branch': self.branch,
                'content': base64.b64encode(text.encode('utf-8')).decode('ascii')}
        status, out = self.call(['-X', 'PUT', 'repos/' + self.repo + '/contents/' + quote(path, safe='/'),
                                 '--input', '-'], body)
        if status == 0:
            return True
        if status == 422:
            return False
        if status in (401, 403, 404):
            raise mcp.ToolFailure(NO_WRITE.format(repo=self.repo))
        raise mcp.ToolFailure(OFFLINE.format(detail=out or 'bilinmeyen hata'))


def vault_repo(environ=os.environ, run=subprocess.run):
    """CORTEX_VAULT_REPO, or Cortex-Vault beside this checkout's own repository (same owner)."""
    named = environ.get('CORTEX_VAULT_REPO', '').strip()
    if named:
        return named
    try:
        url = run(['git', '-C', str(ROOT), 'remote', 'get-url', 'origin'], capture_output=True,
                  timeout=10).stdout.decode('utf-8', 'replace').strip()
    except (OSError, subprocess.TimeoutExpired):
        url = ''
    parts = [part for part in re.split(r'[/:]', url.removesuffix('.git')) if part]
    return (parts[-2] + '/' + VAULT_NAME) if len(parts) >= 2 else None


class CloudServer(mcp.Server):
    """The engine MCP's framing and argument checks; its two writes, sent to GitHub."""

    def __init__(self, repo, github=None, version='bulut'):
        # No state folder: the vault's own secret list lives in a computer's runtime, not in the repository, so the
        # known formats are masked and no list is read.
        super().__init__(vault=None, state=ROOT / '.cortex-bulut-yok', version=version)
        self.repo = repo
        self.github = github or (Github(repo) if repo else None)

    def request(self, method, params):
        if method == 'tools/list':
            if self.setup_refusal is not None:
                raise self.setup_refusal
            if not self.ready:
                raise mcp.Refusal(-32002, 'Önce initialize gönder.')
            return {'tools': [dict(tool) for tool in WRITE_TOOLS]}
        return super().request(method, params)

    def initialize(self, params):
        answer = super().initialize(params)
        answer['serverInfo'] = {'name': SERVER_NAME, 'version': self.version}
        answer['instructions'] = INSTRUCTIONS
        return answer

    def open_store(self):
        if self.github is None:
            raise mcp.Refusal(-32001, NO_REPO.format(repo='?'), {'reason': 'no_repo'})
        self.github.open()
        return self.github

    def call(self, params):
        name = params.get('name')
        tool = next((tool for tool in WRITE_TOOLS if tool['name'] == name), None)
        if tool is None:
            raise mcp.Refusal(-32601, 'Bilinmeyen araç; bulutta yalnız ' + ' ve '.join(WRITE_NAMES)
                              + ' var (kasa buradan okunmaz).', {'tools': list(WRITE_NAMES)})
        arguments = mcp.checked(tool, params.get('arguments'))
        try:
            structured = (self.capture if name == 'capture' else self.note_create)(**arguments)
        except mcp.ToolFailure as failure:
            return {'content': [{'type': 'text', 'text': str(failure)}], 'isError': True}
        return {'content': [{'type': 'text', 'text': json.dumps(structured, ensure_ascii=False)}],
                'structuredContent': structured, 'isError': False}

    def counted(self, count):
        """The secret filter's counter lives in a computer's runtime; a cloud session keeps none."""

    def capture(self, title, text, origin, url=None):
        import beyin_v3_yakala as yakala
        if url is not None:
            url = url.strip()
            try:
                yakala._safe_source_url(url)
            except ValueError:
                raise mcp.Refusal(-32602, 'Geçersiz alan: url; herkese açık bir http(s) adresi olmalı (yerel ağ, '
                                          'kullanıcı adı ya da parola olmaz).', {'field': 'url'}) from None
            if self.masked(url)[1]:
                raise mcp.Refusal(-32602, 'Geçersiz alan: url; adreste bir sır (jeton ya da anahtar) var, Cortex '
                                          'onu kasaya yazmaz; sırrı çıkarıp yeniden gönder.', {'field': 'url'})
        title, _ = self.masked(mcp.one_line(title) or 'Not')
        origin, _ = self.masked(mcp.one_line(origin) or 'mcp')
        text, _ = self.masked(text)
        stamp = yakala.now()
        meta = {'tur': 'yakala', 'durum': 'bekliyor', 'kaynak_turu': yakala.kind_of(url) if url else 'metin',
                'baslik': title, 'url': url, 'yakalandi': stamp.isoformat(timespec='seconds'), 'arac': 'mcp',
                'uygulama': origin, 'visibility': 'internal', 'untrusted': True}
        body = ['# ' + title, '', '## Neden', '', '_(not yok)_']
        if url:
            body += ['', '## Kaynak', '', url]
        body += ['', '## Icerik', '', text]
        card = yakala._dump(meta, '\n'.join(body))
        name = stamp.strftime('%Y-%m-%d-%H%M') + '-' + yakala.slug(title)
        for number in range(1, 1000):
            path = yakala.INBOX + '/' + name + ('-' + str(number) if number > 1 else '') + '.md'
            if self.github.create(path, card, 'Cortex: yakalandı, ' + title[:60]):
                return {'source': path}
        raise mcp.ToolFailure(mcp.FULL_INBOX_SENTENCE)

    def note_create(self, source, text, metadata=None):
        from beyin_v3 import normalize_privacy_metadata
        from beyin_v3_notes import validate_source_name
        from beyin_v3_sync import render

        def refused(why):
            return mcp.Refusal(-32602, 'Geçersiz alan: source; ' + why + '.', {'field': 'source'})

        if not source.startswith(mcp.NOTE_FOLDERS) or not source.endswith('.md'):
            raise refused('notes/ ya da knowledge/ altında, .md ile biten bir yol olmalı')
        parts = source.split('/')
        if ('\\' in source or any(part in ('', '.', '..') or part.startswith('.') for part in parts)
                or tuple(part.casefold() for part in parts[:2]) in MANAGED):
            raise refused('kasanın içinde, / ile ayrılmış bir yol olmalı (.., mutlak yol, gizli ya da yönetilen '
                          'klasör olmaz)')
        try:
            validate_source_name(source)
        except ValueError:
            raise refused('bu ad her bilgisayarda açılabilen bir dosya adı olmalı') from None
        if text.lstrip().startswith('---'):
            raise mcp.Refusal(-32602, 'Geçersiz alan: text; yalnız notun gövdesi olmalı, ön bilgi (---) '
                                      'alanlarını metadata ile gönder.', {'field': 'text'})
        if (metadata or {}).get('kind', '').strip().casefold() in ('task', 'receipt', 'receipt-index'):
            raise mcp.Refusal(-32602, 'Geçersiz alan: metadata.kind; görev ve makbuz bu araçla yazılmaz.',
                              {'field': 'metadata.kind'})
        text, _ = self.masked(text)
        fields = {}
        for key, value in (metadata or {}).items():
            fields[key] = ([self.masked(item)[0] for item in value] if isinstance(value, list)
                           else self.masked(value)[0])
        fields, problem = normalize_privacy_metadata(fields)
        if problem is not None:
            raise mcp.Refusal(-32602, 'Geçersiz alan: metadata.visibility.', {'field': 'metadata.visibility'})
        note = render(fields, text + '\n')  # as the engine's note-create writes it
        title = fields.get('title') or Path(source).stem
        if not self.github.create(source, note, 'Cortex: yeni not, ' + mcp.one_line(str(title))[:60]):
            raise mcp.ToolFailure(mcp.EXISTS_SENTENCE)
        return {'source': source, 'status': 'created'}


def main():
    server = CloudServer(vault_repo())
    mcp.serve(server, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == '__main__':
    main()
