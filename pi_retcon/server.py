#!/usr/bin/env python3
"""Pi-Retcon: a local editor for Pi sessions."""
import argparse
import json
import os
import re
import secrets
import sys
import threading
import uuid
import webbrowser
from functools import lru_cache
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import session_draft as drafts
from .json_line import rewrite_object
from .replay_checks import joined_tool_findings, replay_findings_for_draft
from .session_draft import EditorError, dump_entry

MAX_BYTES = 64 * 1024 * 1024
ROOT = Path(os.environ.get('PI_CODING_AGENT_DIR') or Path.home() / '.pi' / 'agent').expanduser().absolute() / 'sessions'
if hasattr(sys, '_MEIPASS'):
    WEB_ROOT = Path(sys._MEIPASS) / 'web'
else:
    WEB_ROOT = Path(__file__).resolve().parent / 'web'
ASSETS = {'/': ('index.html', 'text/html'), '/editor.css': ('editor.css', 'text/css'),
          '/motion.css': ('motion.css', 'text/css'),
          **{f'/{name}.js': (f'{name}.js', 'text/javascript') for name in
             ('app', 'i18n', 'save-dialog', 'session-tree', 'editor-view', 'motion')}}
REFS = drafts.REFS


def desktop_dir():
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
                value, _ = winreg.QueryValueEx(key, 'Desktop')
            return Path(winreg.ExpandEnvironmentStrings(value))
        except OSError:
            pass
    return Path.home() / 'Desktop'


def session_path(path):
    path = Path(path).expanduser()
    if path.suffix.lower() != '.jsonl':
        raise EditorError('请选择 .jsonl 文件。', 'Select a .jsonl file.')
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise EditorError('找不到这个会话文件。', 'This session file does not exist.') from exc
    except OSError as exc:
        raise EditorError('无法读取这个会话文件。', 'This session file cannot be read.') from exc
    if not resolved.is_file():
        raise EditorError('请选择 .jsonl 文件。', 'Select a .jsonl file.')
    return resolved


def load_source(path):
    with session_path(path).open('rb') as f:
        before = os.fstat(f.fileno())
        # readlines(size) may return one line larger than size; cap the total read.
        raw = f.read(MAX_BYTES + 1) if before.st_size <= MAX_BYTES else None
        after = os.fstat(f.fileno())
    if raw is None or len(raw) > MAX_BYTES:
        raise EditorError('会话文件超过 64 MiB；请先在 Pi 拆分或打开较小的副本。',
                          'This session exceeds 64 MiB. Split it in Pi or open a smaller copy.')
    def revision(stat):
        return f'{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}'
    if revision(before) != revision(after):
        raise EditorError('会话文件已变化，请重新打开。', 'This session changed on disk. Open it again.')
    # Split only at JSONL newline boundaries, not bare CR bytes in a bad record.
    return revision(after), BytesIO(raw).readlines()


def prepare_source(path, revision=None, changes=None, *, removed=(), leaf=None, span=None, tools='unknown'):
    if tools not in ('unknown', 'on', 'off'):
        raise EditorError('无效的工具配置。', 'Invalid next-request tools setting.')
    current, lines = load_source(path)
    if revision is not None and revision != current:
        raise EditorError('原会话文件已变化，请重新打开后再导出。', 'The source session changed on disk. Open it again before exporting.')
    try:
        draft = drafts.build_draft(lines, changes, removed=removed, leaf=leaf, span=span)
        if not any(finding['severity'] == 'error' for finding in draft.findings):
            draft.findings.extend(replay_findings_for_draft(
                draft.original, draft.projected, draft.active, draft.before_active, tools))
            output = draft.output_lines(keep_blanks=span is None and leaf is None)
            if sum(map(len, output)) > MAX_BYTES:
                draft.findings.append(drafts.issue(
                    'error', 'output_too_large', None,
                    '导出副本会超过 64 MiB；请先删除部分记录或拆分会话。',
                    'The exported copy would exceed 64 MiB; remove some records or split the session first.'))
    except UnicodeError as exc:
        raise EditorError('不是有效的 UTF-8 会话，请用 Pi 重新导出。', 'Invalid UTF-8 session. Re-export it from Pi.') from exc
    return draft


def ensure_export_size(lines):
    total = sum(map(len, lines))
    if total > MAX_BYTES:
        raise EditorError('导出副本会超过 64 MiB；请先删除部分记录或拆分会话。',
                          'The exported copy would exceed 64 MiB; remove some records or split the session first.')
    return total


def require_revision(revision):
    if not isinstance(revision, str):
        raise EditorError('请重新打开会话。', 'Open the session again before saving.')


def inspect_file(path, revision, changes=None, *, removed=(), leaf=None, tools='unknown', span=None):
    require_revision(revision)
    return prepare_source(path, revision, changes, removed=removed, leaf=leaf, span=span, tools=tools).report()


def export_copy(folder, stem, lines):
    n = 1
    while True:
        serial = f' ({n})' if n > 1 else ''
        out = folder / f'{stem}{serial}.jsonl'
        try:
            f = out.open('xb')
        except FileExistsError:
            n += 1
            continue
        except OSError:
            # Windows reports an existing directory with this exact filename as
            # PermissionError rather than FileExistsError.
            if out.is_dir():
                n += 1
                continue
            raise
        try:
            with f:
                f.writelines(lines)
        except OSError:
            out.unlink(missing_ok=True)
            raise
        return {'path': str(out)}


DRIVES_ROOT = '::drives::'


def list_drives():
    if os.name != 'nt':
        return []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        return []
    return [{'name': f'{letter}:\\', 'path': f'{letter}:\\'}
            for index, letter in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ') if mask & (1 << index)]


def existing_folder(value):
    path = Path(value).expanduser() if isinstance(value, str) and value else None
    if path is None or not path.is_absolute() or not path.is_dir():
        raise EditorError('请选择一个已存在的绝对目录。', 'Choose an existing folder using its full path.')
    # Resolve symlinks and Windows junctions so a workspace always maps to the
    # physical Pi session bucket instead of creating a hidden duplicate.
    return Path(os.path.realpath(path))


def workspace_bucket(workspace):
    value = str(workspace)
    safe = re.sub(r'[/\\:]', '-', value[1:] if value.startswith(('/', '\\')) else value)
    return ROOT / f'--{safe}--'


def default_stem(path, suffix='_edited'):
    return Path(path).stem.encode('utf-8')[:170].decode('utf-8', 'ignore') + suffix


def validated_stem(value, fallback):
    if not isinstance(value, str):
        raise EditorError('文件名无效。', 'Invalid filename.')
    name = value.strip()
    if not name:
        return fallback
    if name.lower().endswith('.jsonl'):
        name = name[:-6]
    reserved = re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]', name.split('.', 1)[0].rstrip(), re.I)
    if not name or name.endswith(('.', ' ')) or reserved or len(name.encode('utf-8')) > 200 or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise EditorError('请输入有效文件名，不要包含路径或保留字符。', 'Enter a valid filename without a path or reserved characters.')
    return name


def in_workspace_bucket(folder, workspace):
    try:
        return (isinstance(workspace, str) and Path(workspace).is_absolute()
                and folder.resolve() == workspace_bucket(workspace).resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def save_file(path, revision, changes, options, *, removed=(), leaf=None, tools='unknown', acknowledged=False):
    require_revision(revision)
    if not isinstance(options, dict) or options.get('mode') not in ('quick', 'custom'):
        raise EditorError('请选择另存方式。', 'Choose a Save As option.')
    quick = options['mode'] == 'quick'
    source = session_path(path)
    draft = prepare_source(source, revision, changes, removed=removed, leaf=leaf, tools=tools)
    draft.require_exportable(acknowledged)
    missing = object()
    original = draft.original[0]
    submitted_cwd = draft.projected[0].get('cwd', missing)
    cwd_edited = original.get('cwd', missing) != submitted_cwd
    header = {**draft.projected[0]}
    stem = default_stem(source, '_branch' if leaf is not None else '_edited')
    create_bucket = False
    if quick:
        folder = source.parent
        header.pop('cwd', None)
        if 'cwd' in original:
            header['cwd'] = original['cwd']
    else:
        workspace = existing_folder(options.get('workspace'))
        stem = validated_stem(options.get('name', ''), stem)
        location = options.get('location')
        if location == 'pi':
            folder = workspace_bucket(workspace)
            create_bucket = True
        elif location == 'folder':
            folder = existing_folder(options.get('folder'))
        else:
            raise EditorError('请选择保存位置。', 'Choose where to save the file.')
        header['cwd'] = str(workspace)
    header['id'] = str(uuid.uuid4())
    cwd_override = cwd_edited and header.get('cwd', missing) != submitted_cwd
    draft.update_row(0, header)
    lines = draft.output_lines(keep_blanks=leaf is None)
    ensure_export_size(lines)
    if create_bucket:
        folder.mkdir(parents=True, exist_ok=True)
    in_pi_directory = in_workspace_bucket(folder, header.get('cwd'))
    return {**export_copy(folder, stem, lines), 'in_pi_directory': in_pi_directory,
            'workspace': header.get('cwd'), 'header_cwd_override': cwd_override}


def encode_entry(entry):
    return (dump_entry(entry) + '\n').encode('ascii')


def split_file(path, revision, changes, start, end, *, branch=None, removed=(), tools='unknown', acknowledged=False):
    require_revision(revision)
    draft = prepare_source(path, revision, changes, removed=removed, leaf=branch, span=(start, end), tools=tools)
    draft.require_exportable(acknowledged)
    header = {**draft.projected[0], 'id': str(uuid.uuid4()), 'timestamp': datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')}
    header.pop('parentSession', None)
    draft.update_row(0, header)
    lines = draft.output_lines(keep_blanks=False)
    ensure_export_size(lines)
    return export_copy(desktop_dir(), default_stem(path, '_split'), lines)


def _merge_candidate(path_a, path_b):
    first, second = prepare_source(path_a), prepare_source(path_b)
    first.require_exportable(acknowledged=True)
    second.require_exportable(acknowledged=True)
    version = first.projected[0].get('version', 1)
    if version < 2 or second.projected[0].get('version', 1) != version:
        raise EditorError('合并要求两个文件使用相同的当前会话格式。', 'Both files must use the same current session format.')
    body_a = [first.projected[i] for i in sorted(first.projected) if i > 0]
    body_b = [second.projected[i] for i in sorted(second.projected) if i > 0]
    if not body_b:
        raise EditorError('第二个会话没有可合并的条目。', 'The second session has no entries to merge.')
    header = {**first.projected[0], 'id': str(uuid.uuid4())}
    first.update_row(0, header)
    lines = first.output_lines()
    used = {entry.get('id') for entry in first.projected.values() if isinstance(entry.get('id'), str)}
    mapping = {}
    for entry in body_b:
        key = secrets.token_hex(4)
        while key in used:
            key = secrets.token_hex(4)
        used.add(key)
        mapping[entry['id']] = key
    leaf = body_a[-1]['id'] if body_a else None
    if lines and not lines[-1].endswith(b'\n'):
        lines[-1] += b'\n'
    all_second_lines = second.output_lines(keep_blanks=False)
    second_lines = dict(zip(sorted(second.projected), all_second_lines))
    for step, entry in enumerate(body_b, start=1):
        merged = {'id': mapping[entry['id']], 'parentId': mapping.get(entry['parentId'], leaf)}
        ref = drafts.REFS.get(entry['type'])
        if ref and isinstance(entry.get(ref), str) and entry[ref] in mapping:
            merged[ref] = mapping[entry[ref]]
        raw = second_lines[sorted(second.projected)[step]]
        line = rewrite_object(raw, updates=merged)
        if line.startswith(b'\xef\xbb\xbf'):
            line = line[3:]
        if not line.endswith(b'\n'):
            line += b'\n'
        lines.append(line)
    draft = drafts.build_draft(lines)
    findings = list(draft.findings)
    known = {(item['index'], item['code']) for item in findings}
    for item in joined_tool_findings(draft.original, draft.projected, draft.active,
                                     [(first.projected, first.active), (second.projected, second.active)]):
        if (item['index'], item['code']) not in known:
            findings.append(item)
    total = sum(map(len, lines))
    if total > MAX_BYTES and not any(item['code'] == 'output_too_large' for item in findings):
        findings.append(drafts.issue(
            'error', 'output_too_large', None,
            '合并后的副本会超过 64 MiB；请先拆分会话。',
            'The merged copy would exceed 64 MiB; split the sessions first.'))
    order = {'error': 0, 'warning': 1, 'note': 2}
    findings.sort(key=lambda item: order[item['severity']])
    return lines, findings


def merge_files(path_a, path_b, *, acknowledged=False):
    lines, findings = _merge_candidate(path_a, path_b)
    error = next((item for item in findings if item['severity'] == 'error'), None)
    if error:
        prefix = f"#{error['index']}: " if error['index'] is not None else ''
        raise EditorError(prefix + error['zh'], prefix + error['en'])
    if acknowledged is not True and any(item['severity'] == 'warning' for item in findings):
        raise EditorError('合并后的副本有新的续聊警告，请查看并确认后再导出。',
                          'The merged copy has new replay warnings; review and acknowledge them before exporting.')
    ensure_export_size(lines)
    return export_copy(desktop_dir(), default_stem(path_a, '_merged'), lines)


def inspect_merge(path_a, path_b):
    _, findings = _merge_candidate(path_a, path_b)
    return {'findings': findings}


def resolve_workspace(value):
    if not isinstance(value, str) or not value.strip():
        raise EditorError('请输入工作区路径。', 'Enter a workspace path.')
    path = Path(value.strip()).expanduser()
    if not path.is_absolute():
        raise EditorError('请输入工作区的完整路径。', 'Enter the full path to a workspace.')
    path = Path(os.path.abspath(path))
    folder = workspace_bucket(path)
    # Pi records the physical cwd. Prefer the physical bucket when the caller
    # used a symlink/junction, then fall back to the alias bucket for old copies.
    try:
        resolved = Path(os.path.realpath(path))
    except OSError:
        resolved = path
    if resolved != path and workspace_bucket(resolved).is_dir():
        folder = workspace_bucket(resolved)
    if not path.is_dir() and not folder.is_dir():
        raise EditorError('找不到这个工作区，也没有对应的 Pi 会话。',
                          'This workspace does not exist and has no Pi sessions.')
    return path, folder


def session_files(folder):
    files = []
    try:
        items = list(folder.iterdir())
    except OSError:
        return files
    for item in items:
        try:
            if item.is_file() and item.suffix.lower() == '.jsonl':
                stat = item.stat()
                files.append({'name': item.name, 'path': str(item), 'size': stat.st_size,
                              'mtime': stat.st_mtime, 'preview': preview_of(item)})
        except OSError:
            continue
    files.sort(key=lambda item: -item['mtime'])
    return files


def recent_sessions():
    """All JSONL files under Pi session buckets, newest first (plus root files)."""
    if not ROOT.is_dir():
        return []
    files = session_files(ROOT)
    try:
        entries = list(ROOT.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        try:
            if entry.is_dir():
                files.extend(session_files(entry))
        except OSError:
            continue
    unique = {item['path']: item for item in files}
    return sorted(unique.values(), key=lambda item: -item['mtime'])


@lru_cache(maxsize=4096)
def _preview_cached(path, mtime_ns, size):
    try:
        with open(path, 'rb') as f:
            # Bound listing work: a single oversized JSONL line must not pull the
            # whole file into memory just to show a conversation preview.
            raw = f.read(256 * 1024)
        # JSONL records end at LF. str.splitlines() would also split legal
        # U+2028/U+2029/U+0085 characters inside a JSON string.
        for line in raw.split(b'\n')[:200]:
            try:
                e = json.loads(line.decode('utf-8-sig', errors='ignore'))
            except (ValueError, RecursionError):
                continue
            message = e.get('message') if isinstance(e, dict) else None
            if (isinstance(e, dict) and e.get('type') == 'message' and isinstance(message, dict)
                    and message.get('role') == 'user'):
                content = message.get('content')
                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    text = ' '.join(str(b.get('text', '')) for b in content if isinstance(b, dict))
                else:
                    continue
                return ' '.join(text[:400].split())[:80]
    except (OSError, ValueError, AttributeError, TypeError, RecursionError):
        pass
    return ''


def preview_of(path):
    try:
        stat = path.stat()
    except OSError:
        return ''
    return _preview_cached(str(path), stat.st_mtime_ns, stat.st_size)


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, fmt, *args):
        pass

    def send_body(self, data, mime, status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        try:
            self.end_headers()
            self.wfile.write(data)
        except ConnectionError:
            # The client may cancel a superseded live preflight request.
            self.close_connection = True

    def respond(self, obj, status=200):
        self.send_body(json.dumps(obj, ensure_ascii=True).encode('ascii'), 'application/json', status)

    def error(self, exc, status=400):
        english = self.headers.get('Accept-Language', '').lower().startswith('en')
        return self.respond({'error': exc.en if english and isinstance(exc, EditorError) else str(exc)}, status)

    def local_request(self):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        host, origin = self.headers.get('Host'), self.headers.get('Origin')
        if host not in hosts or origin not in (None, f'http://{host}'):
            self.error(EditorError('仅允许本地编辑器访问。', 'Only the local editor may access this server.'), 403)
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        url = urlparse(self.path)
        q = parse_qs(url.query)
        try:
            if url.path in ASSETS:
                filename, mime = ASSETS[url.path]
                return self.send_body((WEB_ROOT / filename).read_bytes(), mime)
            if url.path == '/favicon.ico':
                return self.send_body(b'', 'image/x-icon', 204)
            if url.path == '/api/recent':
                return self.respond({'kind': 'recent', 'files': recent_sessions()})
            if url.path == '/api/workspace':
                workspace, folder = resolve_workspace(q.get('path', [''])[0])
                files = session_files(folder) if folder.is_dir() else []
                dirs = []
                if workspace.is_dir():
                    try:
                        dirs = [{'name': item.name, 'path': str(item)}
                                for item in workspace.iterdir() if item.is_dir()]
                    except OSError:
                        dirs = []
                    dirs.sort(key=lambda item: item['name'].casefold())
                parent = workspace.parent
                return self.respond({'kind': 'workspace', 'workspace': str(workspace),
                                     'parent': str(parent) if parent != workspace else None,
                                     'folder': str(folder), 'exists': folder.is_dir(),
                                     'dir_exists': workspace.is_dir(),
                                     'files': files, 'dirs': dirs})
            if url.path == '/api/list':
                folder = Path(q.get('dir', [ROOT])[0]).expanduser().resolve()
                if not folder.is_dir():
                    if q:
                        raise EditorError('找不到这个文件夹。', 'This folder does not exist.')
                    return self.respond({'dir': str(folder), 'parent': None, 'dir_exists': False,
                                         'dirs': [], 'files': []})
                try:
                    items = list(folder.iterdir())
                except OSError as exc:
                    raise EditorError('无法读取这个文件夹。', 'This folder cannot be read.') from exc
                dirs, files = [], []
                for item in items:
                    try:
                        if item.is_dir():
                            dirs.append({'name': item.name, 'path': str(item)})
                        elif item.suffix.lower() == '.jsonl' and item.is_file():
                            stat = item.stat()
                            files.append({'name': item.name, 'path': str(item), 'size': stat.st_size,
                                          'mtime': stat.st_mtime, 'preview': preview_of(item)})
                    except OSError:
                        continue
                dirs.sort(key=lambda item: item['name'].casefold())
                files.sort(key=lambda item: -item['mtime'])
                return self.respond({'dir': str(folder), 'parent': str(folder.parent) if folder.parent != folder else None,
                                     'dir_exists': True, 'dirs': dirs, 'files': files})
            if url.path == '/api/folders':
                if 'drives' in q or q.get('path', [''])[0] == DRIVES_ROOT:
                    return self.respond({'path': DRIVES_ROOT, 'root': True, 'parent': None,
                                         'default_dir': str(workspace_bucket(Path.home())),
                                         'dirs': list_drives()})
                folder = existing_folder(q.get('path', [str(Path.home())])[0])
                result = {'path': str(folder), 'default_dir': str(workspace_bucket(folder))}
                if 'browse' in q:
                    try:
                        children = sorted((item for item in folder.iterdir() if item.is_dir()), key=lambda item: item.name.casefold())
                    except OSError as exc:
                        raise EditorError('无法读取这个文件夹。', 'This folder cannot be read.') from exc
                    if os.name == 'nt' and folder.parent == folder:
                        result['parent'] = DRIVES_ROOT
                    else:
                        result['parent'] = str(folder.parent) if folder != folder.parent else None
                    result['dirs'] = [{'name': item.name, 'path': str(item)} for item in children]
                return self.respond(result)
            if url.path == '/api/file':
                path = session_path(q.get('path', [''])[0])
                revision, raw = load_source(path)
                try:
                    lines = [raw[slot].decode('utf-8-sig').rstrip('\r\n') for slot in drafts.line_slots(raw)]
                except UnicodeError as exc:
                    raise EditorError('不是有效的 UTF-8 会话，请用 Pi 重新导出。',
                                      'This session is not valid UTF-8. Re-export it from Pi.') from exc
                header = drafts.read_record(lines[0]) if lines else None
                cwd = header.get('cwd') if isinstance(header, dict) else None
                return self.respond({'path': str(path), 'folder': str(path.parent), 'revision': revision,
                                     'lines': lines, 'suggested_name': default_stem(path),
                                     'in_pi_directory': in_workspace_bucket(path.parent, cwd)})
            return self.error(EditorError('找不到这个页面。', 'Page not found.'), 404)
        except (OSError, ValueError) as exc:
            return self.error(exc)

    def do_POST(self):
        if not self.local_request():
            return
        if self.headers.get_content_type() != 'application/json':
            return self.error(EditorError('请求必须是 JSON。', 'The request must use JSON.'), 415)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= MAX_BYTES:
                return self.error(EditorError('请求为空，或编辑内容超过 64 MB。', 'The request is empty or exceeds 64 MB.'), 413)
            data = drafts.parse_line(self.rfile.read(size))
            if not isinstance(data, dict):
                raise EditorError('请求必须是 JSON 对象。', 'The request must be a JSON object.')
            path = urlparse(self.path).path
            if path in ('/api/inspect', '/api/save', '/api/split'):
                args = (data['path'], data['revision'], data.get('changes', {}))
                options = {'removed': data.get('removed', []), 'tools': data.get('tools', 'unknown')}
                if path == '/api/inspect':
                    if 'from' in data or 'to' in data:
                        return self.respond(inspect_file(*args, **options, leaf=data.get('branch'), span=(data.get('from'), data.get('to'))))
                    return self.respond(inspect_file(*args, **options, leaf=data.get('leaf')))
                options['acknowledged'] = data.get('acknowledged') is True
                if path == '/api/save':
                    return self.respond(save_file(*args, data.get('options'), **options, leaf=data.get('leaf')))
                return self.respond(split_file(*args, data['from'], data['to'], **options, branch=data.get('branch')))
            if path == '/api/merge':
                if data.get('preview') is True:
                    return self.respond(inspect_merge(data['a'], data['b']))
                return self.respond(merge_files(data['a'], data['b'], acknowledged=data.get('acknowledged') is True))
            return self.error(EditorError('找不到这个操作。', 'Action not found.'), 404)
        except json.JSONDecodeError:
            return self.error(EditorError('请求不是有效的 JSON。', 'The request is not valid JSON.'), 400)
        except KeyError:
            return self.error(EditorError('请求缺少必要字段。', 'A required field is missing.'), 400)
        except (OSError, ValueError, TypeError, OverflowError, RecursionError) as exc:
            return self.error(exc)


class LocalHTTPServer(ThreadingHTTPServer):
    # ThreadingHTTPServer inherits SO_REUSEADDR, which on Windows lets a second
    # instance bind the same port instead of failing and picking the next one.
    allow_reuse_address = False


def bind_server(port, attempts=20):
    for candidate in range(port, port + attempts):
        try:
            return LocalHTTPServer(('127.0.0.1', candidate), Handler)
        except OSError:
            if candidate == port + attempts - 1:
                raise


def main():
    # PyInstaller --windowed and pythonw provide no stdio streams; argparse and
    # startup diagnostics expect writable objects even when output is discarded.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')
    parser = argparse.ArgumentParser(prog='python -m pi_retcon', description=__doc__)
    parser.add_argument('--port', default=8765, type=int)
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()
    with bind_server(args.port) as server:
        url = f'http://127.0.0.1:{server.server_port}'
        if sys.stdout is not None:
            print(f'Pi-Retcon: {url}', flush=True)
        if not args.no_open:
            threading.Timer(0.3, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
