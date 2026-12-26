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
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(os.environ.get('PI_CODING_AGENT_DIR') or Path.home() / '.pi' / 'agent').expanduser().absolute() / 'sessions'
if hasattr(sys, '_MEIPASS'):
    WEB_ROOT = Path(sys._MEIPASS) / 'web'
else:
    WEB_ROOT = Path(__file__).resolve().parent / 'web'
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
          '/i18n.js': ('i18n.js', 'text/javascript'), '/save-dialog.js': ('save-dialog.js', 'text/javascript')}
REFS = {'compaction': 'firstKeptEntryId', 'context_edit': 'targetId',
        'label': 'targetId', 'branch_summary': 'fromId'}


class EditorError(ValueError):
    def __init__(self, zh, en):
        super().__init__(zh)
        self.en = en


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
    return path.resolve(strict=True)


def load_source(path):
    with session_path(path).open('rb') as f:
        before = os.fstat(f.fileno())
        lines = f.readlines()
        after = os.fstat(f.fileno())
    def revision(stat):
        return f'{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}'
    if revision(before) != revision(after):
        raise EditorError('会话文件已变化，请重新打开。', 'This session changed on disk. Open it again.')
    return revision(after), lines


def parse_line(line):
    def invalid_constant(value):
        raise ValueError(f'Invalid JSON value: {value}')
    return json.loads(line, parse_constant=invalid_constant)


def dump_entry(entry):
    return json.dumps(entry, ensure_ascii=True, allow_nan=False, separators=(',', ':'))


def rewrite_line(original, entry):
    suffix = b'\r\n' if original.endswith(b'\r\n') else b'\n' if original.endswith(b'\n') else b''
    bom = b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b''
    return bom + dump_entry(entry).encode('ascii') + suffix


def prepare_source(path, revision=None, changes=None, *, keep_workspace=False):
    current, lines = load_source(path)
    if revision is not None and revision != current:
        raise EditorError('原会话文件已变化，请重新打开后再导出。', 'The source session changed on disk. Open it again before exporting.')
    if changes is None:
        changes = {}
    if not isinstance(changes, dict):
        raise EditorError('无效的编辑数据。', 'Invalid edit data.')
    slots = [i for i, line in enumerate(lines) if line.strip()]
    drafts = [lines[i].decode('utf-8-sig') for i in slots]
    for key, raw in changes.items():
        if not re.fullmatch(r'0|[1-9][0-9]*', key) or int(key) >= len(drafts) or not isinstance(raw, str):
            raise EditorError('无效的编辑条目。', 'Invalid edit entry.')
        drafts[int(key)] = raw
    entries = []
    for i, raw in enumerate(drafts):
        try:
            entry = parse_line(raw)
        except ValueError as exc:
            raise EditorError(f'条目 #{i} 的 JSON 无效：{exc}', f'Invalid JSON in entry #{i}: {exc}') from exc
        if not isinstance(entry, dict) or not isinstance(entry.get('type'), str):
            raise EditorError(f'条目 #{i} 必须是包含 type 的 JSON 对象。', f'Entry #{i} must be a JSON object with a type.')
        entries.append(entry)
    validate_tree(entries)
    if keep_workspace and '0' in changes:
        src = parse_line(lines[slots[0]].decode('utf-8-sig'))
        entries[0].pop('cwd', None)
        if isinstance(src, dict) and 'cwd' in src:
            entries[0]['cwd'] = src['cwd']
    for key in changes:
        i = int(key)
        slot = slots[i]
        old = lines[slot]
        if drafts[i] == old.decode('utf-8-sig').rstrip('\r\n'):
            continue
        lines[slot] = rewrite_line(old, entries[i])
    return entries, lines, slots


def validate_tree(entries):
    if not entries or entries[0]['type'] != 'session':
        raise EditorError('条目 #0 必须是 session 会话头。', 'Entry #0 must be a session header.')
    version = entries[0].get('version', 1)
    if type(version) is not int or version < 1:
        raise EditorError('会话版本必须是正整数。', 'The session version must be a positive integer.')
    seen = set()
    for i, entry in enumerate(entries[1:], 1):
        if entry['type'] == 'session':
            raise EditorError(f'条目 #{i} 不能是第二个会话头。', f'Entry #{i} cannot be a second session header.')
        if version < 2:
            continue
        key, parent = entry.get('id'), entry.get('parentId')
        if not isinstance(key, str) or not key or key in seen:
            raise EditorError(f'条目 #{i} 的 id 缺失或重复。', f'Entry #{i} has a missing or duplicate ID.')
        if 'parentId' not in entry or (parent is not None and (not isinstance(parent, str) or parent not in seen)):
            raise EditorError(f'条目 #{i} 的 parentId 必须指向前面的条目，或为 null。', f'Entry #{i}: parentId must refer to an earlier entry, or be null.')
        seen.add(key)
    return version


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
        try:
            with f:
                f.writelines(lines)
        except OSError:
            out.unlink(missing_ok=True)
            raise
        return {'path': str(out)}


def existing_folder(value):
    path = Path(value).expanduser() if isinstance(value, str) and value else None
    if path is None or not path.is_absolute() or not path.is_dir():
        raise EditorError('请选择一个已存在的绝对目录。', 'Choose an existing folder using its full path.')
    return Path(os.path.abspath(path))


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
    return isinstance(workspace, str) and Path(workspace).is_absolute() and folder.resolve() == workspace_bucket(workspace).resolve()


def save_file(path, revision, changes, options):
    if not isinstance(revision, str):
        raise EditorError('请重新打开会话。', 'Open the session again before saving.')
    if not isinstance(options, dict) or options.get('mode') not in ('quick', 'custom'):
        raise EditorError('请选择另存方式。', 'Choose a Save As option.')
    quick = options['mode'] == 'quick'
    source = session_path(path)
    entries, lines, slots = prepare_source(source, revision, changes, keep_workspace=quick)
    header = entries[0]
    stem = default_stem(source)
    if quick:
        folder = source.parent
    else:
        workspace = existing_folder(options.get('workspace'))
        stem = validated_stem(options.get('name', ''), stem)
        location = options.get('location')
        if location == 'pi':
            folder = workspace_bucket(workspace)
            folder.mkdir(parents=True, exist_ok=True)
        elif location == 'folder':
            folder = existing_folder(options.get('folder'))
        else:
            raise EditorError('请选择保存位置。', 'Choose where to save the file.')
        header['cwd'] = str(workspace)
    header['id'] = str(uuid.uuid4())
    lines[slots[0]] = rewrite_line(lines[slots[0]], header)
    return {**export_copy(folder, stem, lines), 'in_pi_directory': in_workspace_bucket(folder, header.get('cwd'))}


def encode_entry(entry):
    return (dump_entry(entry) + '\n').encode('ascii')


def split_file(path, revision, changes, start, end):
    entries, lines, slots = prepare_source(path, revision, changes)
    if validate_tree(entries) < 2:
        raise EditorError('请先用 Pi 将旧版本会话迁移到当前格式。', 'Open the legacy session in Pi to upgrade its format first.')
    if not 1 <= start <= end < len(entries):
        raise EditorError('请选择有效的轮次范围。', 'Choose a valid range of turns.')
    header = {**entries[0], 'id': str(uuid.uuid4()), 'timestamp': datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')}
    header.pop('parentSession', None)
    picks = entries[start:end + 1]
    ids = {e['id'] for e in picks}
    output = [encode_entry(header)]
    for i, entry in enumerate(picks, start):
        ref = REFS.get(entry['type'])
        if ref and entry.get(ref) not in (None, 'root') and entry[ref] not in ids:
            raise EditorError(f'条目 #{i} 引用了范围之外的记录。请扩大拆分范围。', f'Entry #{i} refers to a record outside the selection. Select a wider range.')
        line = encode_entry({**entry, 'parentId': None}) if entry['parentId'] not in ids else lines[slots[i]]
        output.append(line)
    return export_copy(desktop_dir(), default_stem(path, '_split'), output)


def merge_files(path_a, path_b):
    a, lines, _ = prepare_source(path_a)
    b, _, _ = prepare_source(path_b)
    if validate_tree(a) < 2 or validate_tree(b) != validate_tree(a):
        raise EditorError('合并要求两个文件使用相同的当前会话格式。', 'Both files must use the same current session format.')
    if not b[1:]:
        raise EditorError('第二个会话没有可合并的条目。', 'The second session has no entries to merge.')
    used = {e['id'] for e in a[1:]}
    mapping = {}
    leaf = a[-1]['id'] if len(a) > 1 else None
    if not lines[-1].endswith(b'\n'):
        lines[-1] += b'\n'
    for entry in b[1:]:
        key = secrets.token_hex(4)
        while key in used:
            key = secrets.token_hex(4)
        used.add(key)
        mapping[entry['id']] = key
    for i, entry in enumerate(b[1:], 1):
        merged = {**entry, 'id': mapping[entry['id']], 'parentId': mapping.get(entry['parentId'], leaf)}
        ref = REFS.get(entry['type'])
        if ref and entry.get(ref) not in (None, 'root'):
            if entry[ref] not in mapping:
                raise EditorError(f'第二个会话的条目 #{i} 引用了不存在的记录。', f'Entry #{i} in the second session refers to a missing record.')
            merged[ref] = mapping[entry[ref]]
        lines.append(encode_entry(merged))
    return export_copy(desktop_dir(), default_stem(path_a, '_merged'), lines)


def preview_of(path):
    try:
        with path.open(encoding='utf-8-sig') as f:
            for i, line in enumerate(f):
                if i >= 200:
                    break
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get('type') == 'message' and e.get('message', {}).get('role') == 'user':
                    content = e['message'].get('content')
                    text = content if isinstance(content, str) else ' '.join(str(b.get('text', '')) for b in (content or []) if isinstance(b, dict))
                    return ' '.join(text[:400].split())[:80]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return ''


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_body(self, data, mime, status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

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
            if url.path == '/api/list':
                folder = desktop_dir() if 'desktop' in q else Path(q.get('dir', [ROOT])[0]).expanduser().resolve()
                dirs, files = [], []
                items = () if not q and not folder.exists() else folder.iterdir()
                for item in items:
                    if item.is_dir():
                        dirs.append({'name': item.name, 'path': str(item)})
                    elif item.suffix.lower() == '.jsonl' and item.is_file():
                        stat = item.stat()
                        files.append({'name': item.name, 'path': str(item), 'size': stat.st_size, 'mtime': stat.st_mtime, 'preview': preview_of(item)})
                dirs.sort(key=lambda item: item['name'].casefold())
                files.sort(key=lambda item: -item['mtime'])
                return self.respond({'dir': str(folder), 'parent': str(folder.parent) if folder.parent != folder else None, 'dirs': dirs, 'files': files})
            if url.path == '/api/folders':
                folder = existing_folder(q.get('path', [str(Path.home())])[0])
                result = {'path': str(folder), 'default_dir': str(workspace_bucket(folder))}
                if 'browse' in q:
                    children = sorted((item for item in folder.iterdir() if item.is_dir()), key=lambda item: item.name.casefold())
                    result['parent'] = str(folder.parent) if folder != folder.parent else None
                    result['dirs'] = [{'name': item.name, 'path': str(item)} for item in children]
                return self.respond(result)
            if url.path == '/api/file':
                path = session_path(q.get('path', [''])[0])
                revision, raw = load_source(path)
                lines = [line.decode('utf-8-sig').rstrip('\r\n') for line in raw if line.strip()]
                try:
                    header = json.loads(lines[0]) if lines else None
                except ValueError:
                    header = None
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
            if not 0 < size <= 64 * 1024 * 1024:
                return self.error(EditorError('请求为空，或编辑内容超过 64 MB。', 'The request is empty or exceeds 64 MB.'), 413)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise EditorError('请求必须是 JSON 对象。', 'The request must be a JSON object.')
            path = urlparse(self.path).path
            if path == '/api/save':
                return self.respond(save_file(data['path'], data['revision'], data['changes'], data.get('options')))
            if path == '/api/split':
                return self.respond(split_file(data['path'], data['revision'], data['changes'], int(data['from']), int(data['to'])))
            if path == '/api/merge':
                return self.respond(merge_files(data['a'], data['b']))
            return self.error(EditorError('找不到这个操作。', 'Action not found.'), 404)
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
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
    parser = argparse.ArgumentParser(prog='python -m pi_retcon', description=__doc__)
    parser.add_argument('--port', default=8765, type=int)
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()
    with bind_server(args.port) as server:
        url = f'http://127.0.0.1:{server.server_port}'
        print(f'Pi-Retcon: {url}', flush=True)
        if not args.no_open:
            threading.Timer(0.3, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
