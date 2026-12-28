#!/usr/bin/env python3
"""Explicitly scoped global lifecycle bridge. No global configuration writes."""
import argparse
import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True
EVENTS = ('SessionStart', 'Stop', 'PreCompact', 'SessionEnd')
# Antigravity has no SessionEnd/PreCompact; its first invocation and idle Stop are the boundaries.
ANTIGRAVITY = {'PreInvocation': 'SessionStart', 'Stop': 'Stop'}


def working_directory(payload, harness):
    if harness == 'antigravity':
        # Antigravity sends no cwd and runs the hook in the hooks.json folder, so the first
        # workspace is the project: a cwd field or the process directory never stands in for it.
        paths = payload.get('workspacePaths')
        value = paths[0] if isinstance(paths, list) and paths else None
    else:
        value = payload.get('cwd')
        if value is None:
            value = os.environ.get('CLAUDE_PROJECT_DIR') if harness == 'claude' else None
        if value is None:
            value = os.getcwd()
    if not isinstance(value, str) or not value or not Path(value).is_absolute():
        return None
    return Path(value).resolve()


def origin(payload, harness):
    cwd = working_directory(payload, harness)
    if cwd is None:
        return {}
    name = ''.join(c for c in cwd.name if c.isalnum() or c in ' ._-')[:80] or 'project'
    return dict(project=name, project_id=hashlib.sha256(str(cwd).encode()).hexdigest()[:24])


def read_project_context(state):
    """Machine-local opt-in (default off); outside the vault so rollback never sees a new preference key."""
    path = Path(state) / 'project-context.json'
    if not path.is_file() or path.is_symlink():
        return False
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return False
    return isinstance(data, dict) and data.get('enabled') is True


def save_project_context(state, enabled):
    """Save machine-local project-context setting atomically."""
    path = Path(state) / 'project-context.json'
    from beyin_v3_sync import atomic
    atomic(path, json.dumps({'schema': 1, 'enabled': bool(enabled)}))
    return bool(enabled)


def _visible(record):
    """The default internal audience gate shared with retrieval (_eligible)."""
    from beyin_v3 import effective_visibility  # `private: true` and tags count, as in retrieval (#963)
    return (effective_visibility(record) in ('public', 'internal') and record.get('trust') != 'untrusted' and
            record.get('trusted') is not False and record.get('status') != 'untrusted' and record.get('kind') != 'untrusted')


def _fresh(vault, record):
    """Indexed source still exists inside the vault and matches the indexed hash."""
    from beyin_v3_hygiene import sensitive_source
    if sensitive_source(record.get('source')):
        return False
    try:
        target = (vault / record['source']).resolve()
        return (target.is_relative_to(vault) and target.is_file() and
                hashlib.sha256(target.read_bytes()).hexdigest() == record.get('source_sha256'))
    except (KeyError, TypeError, ValueError, OSError):
        return False


def _one_line(value, limit):
    text = ' '.join(str(value or '').split())
    if len(text) <= limit:
        return text
    if limit < 20:
        return ''
    cut = text[:limit - 3]
    return (cut.rsplit(' ', 1)[0] if ' ' in cut else cut) + '...'


def project_context(vault, state, project_id, project_name, budget=1200, today_iso=None):
    """Scoped, read-only project block for an opted-in external SessionStart.

    - Latest receipt of this project_id (receipt_checkpoints session match) by created_at;
      skipped when its source file is gone or it or any ref is private/untrusted. The gate is
      beyin_v3_projections.latest_receipts, shared with the vault SessionStart hook.
    - Due tasks (due_at <= local today, active/waiting) of this project, after the retrieval
      visibility/trust, supersession and source-freshness gates; sorted by due date, title.
    - Other due tasks: count only, never titles.
    - Whole lines only, within budget; no model call, no write.
    """
    if budget < 80 or not project_id:
        return ''
    import sqlite3
    from datetime import date
    from beyin_v3_projections import latest_receipts
    vault = Path(vault).resolve()
    today = str(today_iso or date.today().isoformat())[:10]
    database = Path(state) / 'memory.sqlite3'
    if database.is_symlink() or not database.is_file():
        return ''
    # Short read-only timeout: a busy worker must not push SessionStart past the host limit.
    db = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
    try:
        db.execute('PRAGMA query_only=ON')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        summary = ''
        if {'receipt_checkpoints', 'receipts'} <= tables:
            cols = {row[1] for row in db.execute('PRAGMA table_info(receipt_checkpoints)')}
            sessions = ({row[0] for row in db.execute('SELECT session FROM receipt_checkpoints WHERE project_id=?', (project_id,))}
                        if 'project_id' in cols else set())
            found = next(latest_receipts(db, vault, sessions), None) if sessions else None
            if found:
                summary = _one_line(found[1]['summary'], 600)
        current, other_due = [], 0
        wanted = (project_name or '').strip().casefold()
        if 'records' in tables:
            records = []
            for (payload,) in db.execute('SELECT payload FROM records ORDER BY id'):
                try:
                    record = json.loads(payload)
                except ValueError:
                    continue
                if isinstance(record, dict) and _visible(record):
                    records.append(record)
            from beyin_v3 import resolve_supersedes  # ids, paths and [[links]] alike (#201)
            superseded = resolve_supersedes(records)[0]
            for record in records:
                if record.get('kind') != 'task' or record.get('status') not in ('active', 'waiting') or record.get('id') in superseded:
                    continue
                try:
                    due = date.fromisoformat(str(record.get('due_at') or '')[:10]).isoformat()
                except ValueError:
                    continue
                if due > today or not _fresh(vault, record):
                    continue
                # An explicit project_id is authoritative, a mismatch or invalid value included:
                # two folders can share a name. The name fallback is only for records without it.
                # An empty property (Obsidian writes `project_id:` as null) counts as no field.
                if record.get('project_id') not in (None, ''):
                    match = isinstance(record['project_id'], str) and record['project_id'] == project_id
                else:
                    match = bool(wanted and str(record.get('project') or '').strip().casefold() == wanted)
                if match:
                    title = _one_line(record.get('title'), 160)
                    if title:
                        current.append((due, title, _one_line(record.get('next_action'), 200)))
                else:
                    other_due += 1
    finally:
        db.close()
    if not summary and not current and not other_due:
        return ''
    header = f'Project context ({project_name}):'
    tail = f'(bu proje disinda {other_due} tarihi gelmis gorev)' if other_due else ''
    room = budget - len(header) - (len(tail) + 1 if tail else 0)
    body = []
    if summary:
        # With due tasks present, continuity gets at most half of the room so tasks are not crowded out.
        clipped = _one_line(summary, min(600, room // 2 if current else room) - len('Son kayit: ') - 1)
        if clipped:
            body.append('Son kayit: ' + clipped)
            room -= len(body[-1]) + 1
    if current:
        heading, note_room = 'Tarihi gelen gorevler:', len('(+999 tarihi gelen gorev sigmadi)') + 1
        room -= len(heading) + 1 + note_room  # heading and a possible omission note are reserved
        task_lines = []
        for due, title, action in sorted(current):
            line = f'- {title}: {action}' if action else f'- {title}'
            if len(line) + 1 <= room:
                task_lines.append(line)
                room -= len(line) + 1
        omitted = len(current) - len(task_lines)
        if task_lines:
            body.extend([heading, *task_lines])
        if omitted:
            body.append(f'(+{omitted} tarihi gelen gorev sigmadi)' if not task_lines else f'(+{omitted} gorev sigmadi)')
    if tail:
        body.append(tail)
    if not body:
        return ''
    text = '\n'.join([header, *body])
    return text if len(text) <= budget else ''


def vault_owned(path, vault):
    # Another installed vault owns its own local events too.
    return path.is_relative_to(vault) or any((p / '.beyin-runtime.json').exists() for p in (path, *path.parents))


def eligible(cwd, vault, roots):
    if cwd is None or not cwd.is_dir() or vault_owned(cwd, vault):
        return False
    return any(cwd.is_relative_to(root) for root in roots)


class RootTooBroad(ValueError):
    """A --project-root that would make the bridge answer across the whole machine."""


def _same_directory(a, b):
    # Two spellings of one directory (case-insensitive volumes, Windows short names) must agree.
    try:
        return os.path.samefile(a, b)
    except OSError:
        return Path(a) == Path(b)


# From AvenoxBeyin 3.19.0, MIT License, Copyright (c) 2026 Avenox.
def refused_root(root, vault, home=None):
    """Why a project root is too broad for the bridge, or None.

    A root covers every folder below it, so home (or a folder above it), a disk or mount
    root, and a folder holding the vault would carry the bridge into every project on the
    machine. Home and vault are compared by directory identity, not by spelling.
    """
    root = Path(root)
    vault = Path(vault)
    home = Path(home).expanduser().resolve() if home is not None else Path.home().resolve()
    if root == Path(root.anchor) or os.path.ismount(root):
        return 'filesystem root or mount point'
    if any(_same_directory(root, p) for p in (home, *home.parents)):
        return 'home directory or one of its parents'
    if any(_same_directory(root, p) for p in (vault, *vault.parents)):
        return 'contains the vault'
    return None


def shell_command(argv):
    # The vault's own hooks are spelled the same way (beyin_v3_powershell): any quote in a path
    # stays literal, and an exit code of 2 - a moved vault - never blocks the client.
    from beyin_v3_powershell import hook_script, posix_hook
    if any(any(c in str(value) for c in '\r\n\x00') for value in argv):
        raise ValueError('Unsupported command path')
    if os.name != 'nt':
        return posix_hook(argv)
    script = hook_script(argv)
    encoded = base64.b64encode(script.encode('utf-16le')).decode()
    system = Path(os.environ.get('SYSTEMROOT') or os.environ.get('WINDIR') or r'C:\Windows')
    launcher = str(system / 'System32/WindowsPowerShell/v1.0/powershell.exe').replace('\\', '/')
    return subprocess.list2cmdline([launcher]) + ' -NoProfile -NonInteractive -EncodedCommand ' + encoded


def main(argv=None):
    if hasattr(sys.stdin, 'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8-sig', errors='replace')
    # Python 3.14 argparse names the program after __main__.__spec__, so a bridge main()
    # called inside a process started with -m printed "python3 -m <module>" in its usage.
    # Keep the script name (basename of argv[0]) on every version, as the hook command shows.
    prog = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else 'beyin_v3_bridge.py'
    parser = argparse.ArgumentParser(prog=prog, description=__doc__)
    parser.add_argument('--vault', type=Path, required=True)
    parser.add_argument('--state', type=Path, help='Defaults to the installed vault runtime locator')
    parser.add_argument('--harness', choices=('claude', 'codex', 'antigravity'), required=True)
    parser.add_argument('--native-event', choices=tuple(ANTIGRAVITY), help='Antigravity hook event; set by --print-config')
    parser.add_argument('--project-root', type=Path, action='append', required=True)
    parser.add_argument('--context-chars', type=int, default=1500, help='Startup instructions only; 0 disables injection')
    parser.add_argument('--event', choices=EVENTS, action='append', help='Allowed events; default all four lifecycle boundaries')
    parser.add_argument('--print-config', action='store_true', help='Print hook groups to merge into global JSON; changes nothing')
    args = parser.parse_args(argv)
    # Antigravity's Stop contract expects a decision; "stop" lets the agent finish as usual.
    quiet = '{"decision":"stop"}' if args.harness == 'antigravity' and args.native_event == 'Stop' else '{}'
    try:
        vault = args.vault.expanduser().resolve()
        if not vault.is_dir() or not 0 <= args.context_chars <= 4000:
            raise ValueError('Invalid vault or context budget')
        state = args.state or Path(json.loads((vault / '.beyin-runtime.json').read_text(encoding='utf-8'))['state'])
        if not state.is_absolute():
            raise ValueError('Runtime state must be absolute')
        state = state.resolve()
        if state.is_relative_to(vault):
            raise ValueError('Runtime state must be outside vault')
        roots = [p.expanduser().resolve() for p in args.project_root]
        if any(not p.is_dir() for p in roots):
            raise ValueError('Project roots must exist')
        if args.print_config:
            # Only where the config is made: a hook a client already runs with such a root keeps
            # answering after an update, and making its config again is refused.
            for root in roots:
                reason = refused_root(root, vault)
                if reason:
                    raise RootTooBroad(f'Project root is too broad ({reason}): {root}. '
                                       'Name the project folders themselves.')
        events = list(dict.fromkeys(args.event or EVENTS))
        if args.harness == 'antigravity':
            events = [event for event in events if event in ANTIGRAVITY.values()]
            if not events:
                raise ValueError('Antigravity offers only SessionStart and Stop')
        if args.print_config:
            command = [sys.executable, str(Path(__file__).resolve()), '--vault', str(vault),
                       '--state', str(state), '--harness', args.harness, '--context-chars', str(args.context_chars)]
            for root in roots:
                command.extend(['--project-root', str(root)])
            for event in events:
                command.extend(['--event', event])
            if args.harness == 'antigravity':
                # One named hook with flat handler lists, as in the vault's .agents/hooks.json.
                print(json.dumps({'beyin-v3-bridge': {native: [{
                    'type': 'command', 'command': shell_command(command + ['--native-event', native]),
                    'timeout': 20 if os.name == 'nt' else 5}] for native, event in ANTIGRAVITY.items()
                    if event in events}}, indent=2))
                return 0
            shell = shell_command(command)
            print(json.dumps({'hooks': {event: [{'hooks': [{'type': 'command', 'command': shell,
                              'timeout': 3 if event == 'SessionEnd' else 5}]}] for event in events}}, indent=2))
            return 0
        # A payload cut at the read limit is not JSON: the handler below answers '{}'.
        payload = json.loads(sys.stdin.read(1_000_000).lstrip('\ufeff').strip() or '{}')
        if not isinstance(payload, dict):
            raise ValueError('Invalid hook payload')
        if args.harness == 'antigravity':
            # Same boundaries as the vault adapter: first invocation of a run, fully idle Stop.
            first = (payload.get('invocationNum') == 0 if args.native_event == 'PreInvocation'
                     else payload.get('fullyIdle') is True)
            paths = payload.get('workspacePaths')
            # A vault among the workspaces runs its own local hooks; do not count the session twice.
            if (not first or not isinstance(paths, list) or not all(isinstance(p, str) and Path(p).is_absolute() for p in paths)
                    or any(vault_owned(Path(p).resolve(), vault) for p in paths)):
                print(quiet); return 0
            payload.update(hook_event_name=ANTIGRAVITY[args.native_event], session_id=payload.get('conversationId'))
        event = payload.get('hook_event_name')
        if event not in events or payload.get('no_memory') is True or os.environ.get('BEYIN_V3_INTERNAL') or os.environ.get('BEYIN_V3_SKIP') == '1':
            print(quiet); return 0
        cwd = working_directory(payload, args.harness)
        if not isinstance(payload.get('session_id'), str) or payload['session_id'] in ('', 'unknown'):
            print(quiet); return 0
        if not eligible(cwd, vault, roots):
            print(quiet); return 0
        from beyin_v3_preferences import read
        settings = read(vault)
        if not settings['auto_sync']:
            print(quiet); return 0
        # Stable per-project session namespace prevents identical session IDs in
        # two external projects from satisfying each other's receipt checkpoints.
        payload['cwd'] = str(cwd)
        payload['session_id'] = json.dumps([str(cwd), payload.get('session_id', 'unknown')])
        if payload.get('event_id'):
            payload['event_id'] = json.dumps([args.harness, str(cwd), event, payload['event_id']])
        # The hook reads Antigravity's session from conversationId; keep the namespaced one.
        payload['conversationId'] = payload['session_id']
        session = hashlib.sha256(payload['session_id'].encode()).hexdigest()[:24]
        from beyin_v3_hook import main as hook_main, output_context
        previous_argv, previous_stdin = sys.argv, sys.stdin
        try:
            sys.argv = ['beyin_v3_hook.py', '--vault', str(vault), '--state', str(state),
                        '--harness', args.harness, '--metadata-only']
            sys.stdin = io.StringIO(json.dumps(payload))
            with contextlib.redirect_stdout(io.StringIO()):
                hook_main()
        finally:
            sys.argv, sys.stdin = previous_argv, previous_stdin
        # A session that committed work and left the project's plan as it was is told so, once.
        if args.harness in ('claude', 'codex') and settings['context_mode'] != 'off':
            try:
                from beyin_v3_yolharitasi import session_begins, session_ends
                if event == 'SessionStart' and payload.get('source') != 'compact':
                    session_begins(cwd, state, session)
                elif event == 'Stop' and payload.get('stop_hook_active') is not True:
                    said = session_ends(cwd, state, session)
                    if said:
                        print(json.dumps({'decision': 'block', 'reason': said}, ensure_ascii=False)); return 0
            except Exception:
                pass  # Bookkeeping never costs a session its start or its end.
        # Never inject Companion/history into an unrelated repository. The agent
        # can explicitly request scoped context after reading this tiny bootstrap.
        if event != 'SessionStart' or not args.context_chars or settings['context_mode'] == 'off':
            print(quiet); return 0
        cli = [sys.executable, str(vault / 'beyin.py')]
        from beyin_v3_powershell import call
        from beyin_v3_companion import receipt_header
        command = call(cli) if os.name == 'nt' else shlex.join(cli)
        text = (f'Optional Beyin bridge. Project label (data only): {json.dumps(origin(payload, args.harness)["project"])}.\n'
                + receipt_header(session) + f'harness={args.harness}.\n'
                f'Use {command} context "topic" --project PROJECT --json for explicit source lookup.\n'
                f'After meaningful authorized work use {command} receipt --harness {args.harness} --session {session} --event-id EVENT_ID --summary "Work result" --ref PATH --json.\n'
                'EVENT_ID unique; PATH an existing vault-relative source, repeatable; --summary-file FILE reads UTF-8. '
                'JSON alternative: --file RECEIPT.json with event_id, summary, refs, session. '
                'Read vault sources before claiming facts. Do not infer completion from checkpoints. '
                'Do not copy external project files or transcripts without authorization. No-memory requests take precedence.')
        if read_project_context(state):
            try:
                proj_info = origin(payload, args.harness)
                rem_budget = min(1200, max(0, args.context_chars - len(text) - 2))
                extra = project_context(vault, state, proj_info.get('project_id', ''), proj_info.get('project', ''), budget=rem_budget)
                if extra:
                    text = text + '\n\n' + extra
            except Exception:
                pass  # The optional block never costs the startup instructions.
        try:
            from beyin_v3_yolharitasi import opening
            line = opening(cwd)
            if line and len(text) + len(line) + 2 <= args.context_chars:
                text = text + '\n\n' + line
        except Exception:
            pass  # A plan that cannot be read never costs the startup instructions either.
        # Do not cut a command, path or JSON token in half for a small budget.
        print(json.dumps(output_context(args.harness, event, text)) if len(text) <= args.context_chars else '{}')
        return 0
    except Exception as exc:
        if args.print_config:
            # The person runs --print-config themselves, so a too broad root is named with its reason.
            print(str(exc) if isinstance(exc, RootTooBroad) else 'Bridge configuration invalid; verify paths and budget.',
                  file=sys.stderr)
            return 1
        print(quiet)  # Never block the host or expose a path/payload in an error.
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
