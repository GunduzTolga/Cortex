"""`beyin.py projeler`: the person's projects from the vault, their folders and GitHub, and where the last installer is."""
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template/.claude/scripts'))
import beyin_v3_projeler as projeler
from beyin_v3_sync import SyncEngine

TODAY = date.today()
REAL_GET = projeler._get


def ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='projeler-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.vault, self.state, self.code = self.base / 'kasa', self.base / 'durum', self.base / 'Projelerim'
        for folder in (self.vault, self.code):
            folder.mkdir()
        blocked = mock.patch.object(projeler, '_get', side_effect=AssertionError('GitHub asked'))
        self.github = blocked.start()
        self.addCleanup(blocked.stop)

    def note(self, path, **front):
        text = front.pop('text', 'Bir not.')
        target = self.vault / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('---\n' + json.dumps(front, ensure_ascii=False, indent=1) + '\n---\n' + text + '\n', encoding='utf-8')

    def task(self, name, project, status='active', **more):
        self.note(f'tasks/{name}.md', id=name, title=more.pop('title', name), kind='task', status=status, project=project, updated_at=more.pop('updated_at', ago(1)), **more)

    def sync(self):
        SyncEngine(self.vault, self.state).sync()

    def repo(self, name, remote=None, days=0, plan=None):
        folder = self.code / name
        folder.mkdir(parents=True)
        run = lambda *args: subprocess.run(['git', '-C', str(folder), '-c', 'user.name=a', '-c', 'user.email=a@example.com', '-c', 'commit.gpgsign=false', *args], check=True,
                                           capture_output=True, env={**os.environ, 'GIT_COMMITTER_DATE': f'{ago(days)}T12:00:00', 'GIT_AUTHOR_DATE': f'{ago(days)}T12:00:00'})
        run('init', '-q')
        if remote:
            run('remote', 'add', 'origin', remote)
        if plan:
            (folder / 'YOL-HARITASI.md').write_text(plan, encoding='utf-8')
            run('add', '.')
        run('commit', '-qm', 'ilk', '--allow-empty')
        return folder

    def gather(self):
        self.sync()
        return {one['ad']: one for one in projeler.gather(self.vault, self.state)}


class VaultTest(Case):
    def test_a_project_is_what_the_vault_names_as_one(self):
        self.note('projects/Stok-Takip/Kimlik.md', title='Stok kimliği', project='Stok-Takip', text='Repo: https://github.com/ayse/Stok-Takip.git ve https://github.com/baska/arac')
        self.task('barkod', 'stok takip', due_at=ago(2), next_action='Kamerayı aç')
        self.task('rapor', 'Stok-Takip', status='waiting')
        self.task('eski', 'Stok-Takip', status='done')
        self.note('notes/tek.md', title='Tek not', project='Rastgele', updated_at=ago(1))
        found = self.gather()
        self.assertEqual(list(found), ['Stok-Takip'], 'one spelling, and one stray note is no project')
        one = found['Stok-Takip']
        self.assertEqual((one['repo'], one['durum'], one['durum_kaynak'], one['son']), ('ayse/Stok-Takip', 'suruyor', 'tahmin', ago(1)))
        self.assertEqual(one['gorev'], {'acik': 2, 'bekleyen': 1, 'geciken': 1, 'biten': 1})
        self.assertEqual(one['dikkat'], ['geciken'])

    def test_private_notes_are_not_told_of(self):
        self.note('projects/Gizli-Is/Kimlik.md', title='x', project='Gizli-Is', visibility='private')
        self.task('sir', 'Gizli-Is', visibility='private')
        self.note('projects/Acik/Kimlik.md', title='Açık', project='Acik')
        self.task('ozel', 'Acik', visibility='private', title='SÖYLENMEZ')
        found = self.gather()
        self.assertEqual(list(found), ['Acik'])
        self.assertNotIn('SÖYLENMEZ', json.dumps(projeler.detail(self.vault, self.state, 'acik'), ensure_ascii=False))

    def test_silent_and_old(self):
        for name, days in (('Yeni', 3), ('Sessiz', 41), ('Eski', 200)):
            self.note(f'projects/{name}/Kimlik.md', title=name, project=name, updated_at=ago(days))
        found = self.gather()
        self.assertEqual({name: (one['durum'], one['gun']) for name, one in found.items()}, {'Yeni': ('suruyor', 3), 'Sessiz': ('sessiz', 41), 'Eski': ('eski', 200)})
        self.assertEqual(list(found), ['Yeni', 'Sessiz', 'Eski'])

    def test_what_the_person_says_of_it_stays_in_the_vault(self):
        self.note('projects/Sessiz/Kimlik.md', title='S', project='Sessiz', updated_at=ago(41))
        self.sync()
        projeler.choose(self.vault, 'Sessiz', 'bitti')
        self.assertEqual((self.gather()['Sessiz']['durum'], self.gather()['Sessiz']['durum_kaynak']), ('bitti', 'secim'))
        projeler.choose(self.vault, 'sessiz', 'kendi')
        self.assertEqual(self.gather()['Sessiz']['durum'], 'sessiz')
        (self.vault / projeler.CHOICE_FILE).write_text('{bozuk', encoding='utf-8')
        with self.assertRaises(projeler.ProjectError):
            projeler.choose(self.vault, 'Sessiz', 'bitti')
        self.assertEqual((self.vault / projeler.CHOICE_FILE).read_text(encoding='utf-8'), '{bozuk')

    def test_no_index_yet(self):
        self.assertEqual(projeler.gather(self.vault, self.state), [])
        self.assertIn('klasor ekle', projeler.human_list([], False))


class FolderTest(Case):
    def test_folders_plans_and_the_vault_meet_in_one_project(self):
        self.note('projects/Stok/Kimlik.md', title='Stok', project='Stok', updated_at=ago(60))
        self.repo('stok-kopyasi', 'git@github.com:ayse/stok.git', days=2, plan='Durum: bekliyor\n\n## A\n- [x] a\n- [ ] b\n')
        self.repo('is/Rapor', 'https://user:gizli@github.com/ayse/Rapor', days=1)
        self.repo('kutuphane', 'https://github.com/baska/kutuphane', days=0)
        self.repo('yerel', days=40)
        (self.code / 'bos').mkdir()
        projeler.set_root(self.state, self.code, True)
        found = self.gather()
        self.assertEqual({name: (one['durum'], one['durum_kaynak'], one['repo'], one['gun']) for name, one in found.items()}, {
            'Stok': ('bekliyor', 'plan', 'ayse/stok', 2), 'Rapor': ('suruyor', 'tahmin', 'ayse/Rapor', 1),
            'yerel': ('sessiz', 'tahmin', None, 40), 'kutuphane': ('eski', 'baskasi', 'baska/kutuphane', 0)})
        self.assertEqual((found['Stok']['plan']['yuzde'], found['Stok']['klasor']), (50, str(self.code / 'stok-kopyasi')))
        self.note('🏰 300-Projects/depo/Not.md', title='Depo', project='Depo Sayımı')
        self.repo('Depo-Sayimi', 'https://github.com/ayse/warehouse', days=3)
        depo = self.gather()['Depo Sayımı']
        self.assertEqual((depo['repo'], depo['klasor'], depo['not']), ('ayse/warehouse', str(self.code / 'Depo-Sayimi'), 1), 'known by its folder where the repository is called otherwise')
        self.assertNotIn('gizli', json.dumps(found))

    def test_a_plan_without_git_or_a_status_is_going_on(self):
        folder = self.code / 'Kağıt Üstünde'
        folder.mkdir()
        (folder / 'YOL-HARITASI.md').write_text('## A\n- [ ] a\n', encoding='utf-8')
        projeler.set_root(self.state, self.code, True)
        one = self.gather()['Kağıt Üstünde']
        self.assertEqual((one['durum'], one['durum_kaynak'], one['gun']), ('suruyor', 'tahmin', 0))

    def test_the_vault_second_copies_and_links_are_no_projects(self):
        self.repo('asil', 'https://github.com/ayse/asil')
        worktree = self.code / 'asil-dal'
        worktree.mkdir()
        (worktree / '.git').write_text('gitdir: ../asil/.git/worktrees/dal', encoding='utf-8')
        subprocess.run(['git', 'init', '-q', str(self.vault)], check=True)
        if os.name != 'nt':
            (self.code / 'baglanti').symlink_to(self.code / 'asil', target_is_directory=True)
        self.assertEqual([one.name for one in projeler.folders(self.vault, [str(self.code), str(self.vault), str(self.base)])], ['asil'])

    def test_the_folder_list_is_this_computers(self):
        self.assertEqual(projeler.set_root(self.state, self.code, True), [str(self.code)])
        self.assertEqual(projeler.set_root(self.state, str(self.code) + os.sep, True), [str(self.code)])
        with self.assertRaises(projeler.ProjectError):
            projeler.set_root(self.state, self.code / 'yok', True)
        self.assertEqual(projeler.set_root(self.state, self.code, False), [])
        with self.assertRaises(projeler.ProjectError):
            projeler.set_root(self.state, self.code, False)

    def built(self, *files):
        for name, days, *size in files:
            path = self.code / 'p' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'\0' * (size[0] if size else 20_000))
            when = time.time() - days * 86_400
            os.utime(path, (when, when))
        return {one['tur']: (Path(one['yol']).relative_to(self.code / 'p').as_posix(), one['surum'], one['tarih']) for one in projeler.built(self.code / 'p')}

    def test_the_newest_program_of_each_kind(self):
        self.assertEqual(self.built(
            ('desktop/dist/Stok Setup 1.2.0.exe', 5), ('desktop/dist/Stok Setup 1.3.0.exe', 1), ('desktop/dist/win-unpacked/Stok.exe', 0),
            ('desktop/dist/elevate.exe', 0), ('bin/Release/net8.0/win-x64/publish/Stok.exe', 3), ('bin/Debug/Stok.exe', 0),
            ('node_modules/x/bin/arac.exe', 0), ('build/app/outputs/flutter-apk/app-release.apk', 2), ('build/app/outputs/flutter-apk/app-debug-1.apk', 9),
            ('notlar/baska.exe', 0), ('dist/kucuk.apk', 0, 100), ('unins000.exe', 0)),
            {'exe': ('desktop/dist/Stok Setup 1.3.0.exe', '1.3.0', ago(1)), 'apk': ('build/app/outputs/flutter-apk/app-release.apk', None, ago(2))})

    def test_of_one_day_the_installer_is_handed_on(self):
        self.assertEqual(self.built(('dist/Stok-Setup.exe', 1), ('dist/Stok.exe', 1))['exe'][0], 'dist/Stok-Setup.exe')

    def test_a_large_tree_is_left_in_time(self):
        for number in range(40):
            self.built((f'dist/{number}/a/b/c.txt', 0))
        with mock.patch.object(projeler, 'BUILD_ENTRIES', 20):
            self.assertEqual(projeler.built(self.code / 'p'), [])


def artifact(number, name, day, branch='main', size=9_000_000, expired=False, head=1):
    return {'id': number, 'name': name, 'size_in_bytes': size, 'expired': expired, 'created_at': f'{day}T10:00:00Z', 'expires_at': f'{day}T10:00:00Z',
            'workflow_run': {'id': number * 10, 'head_branch': branch, 'head_repository_id': head, 'repository_id': 1}}


def release(tag, day, *names, repo='ayse/stok', **more):
    return {'tag_name': tag, 'draft': False, 'prerelease': False, 'published_at': f'{day}T10:00:00Z', **more, 'assets': [
        {'name': name, 'size': 1_500_000, 'state': 'uploaded', 'browser_download_url': f'https://github.com/{repo}/releases/download/{tag}/{name}'} for name in names]}


class GithubTest(Case):
    def answers(self, **parts):
        def answer(path):
            for word, said in parts.items():
                if word in path:
                    return said
            return {'default_branch': 'main', 'pushed_at': '2026-12-24T10:00:00Z', 'archived': False} if path.count('/') == 2 else []
        self.github.side_effect = answer

    def test_the_release_and_the_newer_build_behind_it(self):
        self.answers(releases=[release('v2.0-beta', '2026-12-20', 'Stok-Setup-2.0.exe', prerelease=True), release('v9', '2026-12-25', 'Stok-Setup-9.exe', draft=True),
                               release('v1.2.0', '2026-11-25', 'Stok-1.2.0-portable.exe', 'Stok-Setup-1.2.0.exe', 'Stok-Setup-1.2.0.exe.blockmap', 'latest.yml', 'stok.apk')],
                     artifacts={'artifacts': [artifact(1, 'stok-setup-windows', '2026-12-23'), artifact(2, 'stok-setup-windows', '2026-12-10'),
                                              artifact(3, 'stok-setup-windows', '2026-12-24', branch='deneme'), artifact(4, 'stok-linux', '2026-12-01', branch='deneme'),
                                              artifact(5, 'desktop-kurulu-uygulama', '2026-12-24', size=900), artifact(6, 'stok-telefon-apk', '2026-12-22'),
                                              artifact(7, 'stok-telefon-apk', '2026-12-25', expired=True)]},
                     checks={}, pulls=[{'user': {'type': 'Bot'}}, {'user': {'type': 'User'}}])
        said = projeler.ask_github(self.state, 'ayse/stok')
        self.assertEqual((said['yayin']['surum'], said['yayin']['tarih'], said['pr']['acik'], said['pr']['bot'], said['testler']), ('v1.2.0', '2026-11-25', 2, 1, None))
        self.assertEqual([(one['tur'], one['yer'], one['ad'], one['tarih'], one.get('dal')) for one in said['ciktilar']], [
            ('exe', 'yayin', 'Stok-Setup-1.2.0.exe', '2026-11-25', None), ('apk', 'yayin', 'stok.apk', '2026-11-25', None),
            ('exe', 'derleme', 'stok-setup-windows', '2026-12-23', None), ('exe', 'derleme', 'stok-setup-windows', '2026-12-24', 'deneme'),
            ('apk', 'derleme', 'stok-telefon-apk', '2026-12-22', None), ('linux', 'derleme', 'stok-linux', '2026-12-01', 'deneme')])
        self.assertEqual(said['ciktilar'][2]['link'], 'https://github.com/ayse/stok/actions/runs/10/artifacts/1')

    def test_a_strangers_build_is_never_offered(self):
        self.answers(artifacts={'artifacts': [artifact(1, 'stok-setup-windows', '2026-12-25', head=2), artifact(2, 'stok-setup-windows', '2026-12-25', head=None)]})
        self.assertEqual(projeler.ask_github(self.state, 'ayse/stok')['ciktilar'], [])

    def test_a_release_file_that_leads_elsewhere_is_left_out(self):
        bad = release('v1', '2026-12-01', 'Stok-Setup.exe')
        bad['assets'][0]['browser_download_url'] = 'https://example.com/Stok-Setup.exe'
        self.answers(releases=[bad])
        self.assertEqual(projeler.ask_github(self.state, 'ayse/stok')['ciktilar'], [])

    def test_a_stopped_job_is_not_a_broken_test(self):
        run = lambda end, name='t', status='completed': {'conclusion': end, 'name': name, 'status': status, 'completed_at': '2026-12-23T10:00:00Z'}
        for runs, how in (([run('success'), run('cancelled')], 'gecti'), ([run('cancelled')], 'yarim'), ([run('success'), run('failure', 'desktop')], 'kirik'),
                          ([run('success'), run(None, status='queued')], 'suruyor')):
            with self.subTest(how=how):
                self.assertEqual(projeler.checks_of('a/b', {'check_runs': runs})['durum'], how)
        self.assertEqual(projeler.checks_of('a/b', {'check_runs': [run('failure', 'desktop')]})['kirik'], ['desktop'])

    def test_asked_once_in_ten_minutes_and_kept_when_not_reached(self):
        self.answers()
        projeler.ask_github(self.state, 'ayse/stok', now=1_000_000)
        asked = self.github.call_count
        projeler.ask_github(self.state, 'Ayse/Stok', now=1_000_500)
        self.assertEqual(self.github.call_count, asked)
        self.github.side_effect = lambda path: 'sinir'
        late = projeler.ask_github(self.state, 'ayse/stok', now=1_002_000)
        self.assertEqual((late['durum'], late['eski'], late['son']), ('tamam', True, '2026-12-24'))
        self.assertEqual(projeler.ask_github(self.state, 'ayse/baska')['durum'], 'sinir')

    def test_a_private_repository_says_so(self):
        self.github.side_effect = lambda path: 'yok'
        self.assertEqual(projeler.ask_github(self.state, 'ayse/ozel')['durum'], 'yok')
        for name in ('', 'a', '../x/y', 'a/b/c', 'a/b?x=1', 'a b/c'):
            with self.subTest(name=name), self.assertRaises(projeler.ProjectError):
                projeler.ask_github(self.state, name)

    def test_answers_that_are_not_what_was_asked_for(self):
        for junk in ({}, [], [1], {'artifacts': 'x'}, {'artifacts': [{'workflow_run': 3}]}, [{'tag_name': 5}], [{'draft': False, 'tag_name': 'v1', 'assets': [{}]}], 'ag'):
            with self.subTest(junk=junk):
                self.assertEqual(projeler.releases_of('a/b', junk)[1], [])
                self.assertEqual(projeler.builds_of('a/b', junk, 'main'), [])
                self.assertIsNone(projeler.checks_of('a/b', junk))

    def test_asked_too_often_is_not_the_same_as_not_to_be_seen(self):
        for code, headers, word in ((403, {'X-RateLimit-Remaining': '0'}, 'sinir'), (403, {'X-RateLimit-Remaining': '41'}, 'yok'), (429, {}, 'sinir'),
                                    (404, {}, 'yok'), (500, {}, 'ag')):
            with self.subTest(code=code, headers=headers), mock.patch.object(projeler.urllib.request, 'build_opener') as opener:
                opener.return_value.open.side_effect = urllib.error.HTTPError('https://api.github.com/x', code, '', headers, io.BytesIO())
                self.assertEqual(REAL_GET('x'), word)

    def test_the_installers_digest_is_told_so_it_can_be_held_against_it(self):
        page = 'https://github.com/me/app/releases/download/v1/'
        asset = lambda name, **more: {'name': name, 'size': 5, 'browser_download_url': page + name, **more}
        answer = [{'tag_name': 'v1', 'draft': False, 'published_at': '2026-12-20T10:00:00Z', 'assets': [
            asset('App-Setup-1.exe', id=7, digest='sha256:' + 'a' * 64), asset('app.apk', id=8, digest='md5:1'), asset('app.dmg', digest='sha256:' + 'b' * 64)]}]
        files = {one['tur']: (one.get('ozet'), one.get('kimlik')) for one in projeler.releases_of('me/app', answer)[1]}
        self.assertEqual(files, {'exe': ('a' * 64, 7), 'apk': (None, None), 'mac': (None, None)})

    def test_the_sign_in_reads_a_private_repository_and_anybodys_answer_does_for_the_rest(self):
        asked = []

        def ask(path, token):
            asked.append((path.split('?')[0], token))
            if path == 'repos/me/gizli':
                return {'default_branch': 'main', 'private': True} if token else 'yok'
            return [] if path.startswith('repos/me/gizli/releases') and token else 'yok'
        with mock.patch.object(projeler, '_get', REAL_GET), mock.patch.object(projeler, '_ask', ask), \
                mock.patch.dict(projeler.os.environ, {'CORTEX_GIT_TOKEN': ''}):
            self.assertEqual(projeler.ask_github(self.state, 'me/gizli', now=1000)['durum'], 'yok')
            self.assertEqual({token for _, token in asked}, {''})
            projeler.os.environ['CORTEX_GIT_TOKEN'] = 'ghu_deneme'
            said = projeler.ask_github(self.state, 'me/gizli', now=1001)
            self.assertEqual((said['durum'], said['gizli'], said['yayin']), ('tamam', True, None), 'asked again with the sign-in')
            self.assertIn(('repos/me/gizli/pulls', ''), asked, 'what it may not see is asked as anybody')
            asked.clear()
            projeler.ask_github(self.state, 'me/gizli', now=1002)
            self.assertEqual(asked, [], 'kept, though a part was not to be seen')
            for bad in ('a b', 'x\r\nHost: kotu', 'ş'):
                projeler.os.environ['CORTEX_GIT_TOKEN'] = bad
                self.assertEqual(projeler._token(), '')
        self.assertNotIn('ghu_deneme', (self.state / projeler.CACHE_FILE).read_text(encoding='utf-8'))

    def test_only_githubs_own_address_is_followed(self):
        handler = projeler._GithubOnly()
        with self.assertRaises(urllib.error.HTTPError) as refused:
            handler.redirect_request(mock.Mock(), io.BytesIO(), 302, '', {}, 'https://example.com/x')
        refused.exception.close()

    def test_one_project_whole(self):
        self.note('projects/Stok/Kimlik.md', title='Kimlik', project='Stok', text='https://github.com/ayse/stok')
        folder = self.repo('Stok', 'https://github.com/ayse/stok', plan='## Şu an\n1.2 sitede, ghp_' + 'a1B2' * 9 + ' ile.\n\n## A\n- [ ] b\n\n## Sürümler\n- 1.2 (2026-11-25): sayım\n')
        (folder / 'dist').mkdir()
        (folder / 'dist' / 'Stok-Setup-1.3.exe').write_bytes(b'\0' * 20_000)
        projeler.set_root(self.state, self.code, True)
        self.sync()
        self.answers(releases=[release('v1.2', '2026-11-25', 'Stok-Setup-1.2.exe')])
        one = projeler.detail(self.vault, self.state, 'stok', github=True)
        self.assertEqual([(file['yer'], file['surum']) for file in one['ciktilar']], [('yayin', '1.2'), ('bilgisayar', '1.3')])
        said = projeler.human_one(one)
        for words in ('https://github.com/ayse/stok/releases/download/v1.2/Stok-Setup-1.2.exe', str(folder / 'dist' / 'Stok-Setup-1.3.exe'), '0/1 bitti', '1.2 sitede', 'Sürüm: 1.2: sayım (2026-11-25)'):
            self.assertIn(words, said)
        self.assertNotIn('a1B2a1B2', said + json.dumps(one, ensure_ascii=False, default=str))


class NameTest(Case):
    def test_which_project_a_person_means(self):
        projects = [{'ad': name, 'anahtar': projeler.key_of(name)} for name in ('Cortex', 'Cortex-Vault', 'Şifre Kasası', 'Gıda-Radar')]
        for typed, name in (('cortex', 'Cortex'), ('CORTEX VAULT', 'Cortex-Vault'), ('sifre', 'Şifre Kasası'), ('radar', 'Gıda-Radar'), ('ayse/cortex', 'Cortex')):
            with self.subTest(typed=typed):
                self.assertEqual(projeler.pick(projects, typed)['ad'], name)
        for typed, why in (('cor', 'birden çok'), ('yok', 'bulunamadı'), ('', 'bulunamadı')):
            with self.subTest(typed=typed), self.assertRaisesRegex(projeler.ProjectError, why):
                projeler.pick(projects, typed)

    def test_whose_accounts(self):
        self.assertEqual(projeler.own_accounts([('Ayse/a', True), ('ayse/b', False), ('x/c', False), ('y/d', False)]), {'ayse'})
        self.assertEqual(projeler.own_accounts([('ayse/a', False), ('x/c', False)]), {'ayse', 'x'})
        self.assertEqual(projeler.own_accounts([]), set())


class CommandTest(Case):
    def run_it(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch('sys.stdout', out), mock.patch('sys.stderr', err):
            code = projeler.main(list(args), vault=self.vault, state=self.state)
        return code, out.getvalue(), err.getvalue()

    def test_the_words_a_person_types(self):
        self.repo('Stok', 'https://github.com/ayse/stok', plan='Durum: sürüyor\n\n## A\n- [x] a\n- [ ] b\n')
        self.note('projects/Kitaplar/Kimlik.md', title='K', project='Kitaplar', updated_at=ago(50))
        self.sync()
        self.assertEqual(self.run_it('klasor', 'ekle', str(self.code))[0], 0)
        code, out, _ = self.run_it()
        self.assertEqual((code, out.splitlines()), (0, ['stok · sürüyor · 1/2 (%50) · bugün', 'Kitaplar · sessiz · 50 gün önce']))
        self.assertIn('Kurulum dosyası bulunamadı', self.run_it('stok')[1])
        self.assertEqual(json.loads(self.run_it('--json', 'stok')[1])['proje']['ad'], 'stok')
        self.assertEqual(self.run_it('durum', 'kitaplar', 'bitti')[:2], (0, 'Kitaplar: bitti\n'))
        code, _, err = self.run_it('durum', 'stok', 'bitti')
        self.assertEqual(code, 1)
        self.assertIn('YOL-HARITASI.md', err)
        code, out, err = self.run_it('yok-boyle', '--json')
        self.assertEqual((code, out), (1, ''))
        self.assertIn('bulunamadı', json.loads(err)['message'])


if __name__ == '__main__':
    unittest.main()
