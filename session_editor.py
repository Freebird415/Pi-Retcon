#!/usr/bin/env python3
"""Local Pi session editor. Run with 启动.bat or python session_editor.py."""
import argparse
import json
import os
import secrets
import threading
import uuid
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path.home() / '.pi' / 'agent' / 'sessions'
APP = Path(__file__).resolve().parent
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript')}
REFS = {'compaction': 'firstKeptEntryId', 'context_edit': 'targetId',
        'label': 'targetId', 'branch_summary': 'fromId'}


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
        raise ValueError('请选择 .jsonl 文件。')
    return path.resolve(strict=True)


def load_source(path):
    with session_path(path).open('rb') as f:
        before = os.fstat(f.fileno())
        lines = f.readlines()
        after = os.fstat(f.fileno())
    def revision(stat):
        return f'{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}'
    if revision(before) != revision(after):
        raise ValueError('会话文件已变化，请重新打开。')
    return revision(after), lines


def parse_line(line):
    def invalid_constant(value):
        raise ValueError(f'非法 JSON 值：{value}')
    return json.loads(line, parse_constant=invalid_constant)


def dump_entry(entry):
    return json.dumps(entry, ensure_ascii=True, allow_nan=False, separators=(',', ':'))


def prepare_source(path, revision=None, changes=None):
    current, lines = load_source(path)
    if revision is not None and revision != current:
        raise ValueError('原会话文件已变化，请重新打开后再导出。')
    if changes is None:
        changes = {}
    if not isinstance(changes, dict):
        raise ValueError('无效的编辑数据。')
    slots = [i for i, line in enumerate(lines) if line.strip()]
    drafts = [lines[i].decode('utf-8-sig') for i in slots]
    for key, raw in changes.items():
        if not key.isascii() or not key.isdecimal() or int(key) >= len(drafts) or not isinstance(raw, str):
            raise ValueError('无效的编辑条目。')
        drafts[int(key)] = raw
    entries = []
    for i, raw in enumerate(drafts):
        try:
            entry = parse_line(raw)
        except ValueError as exc:
            raise ValueError(f'条目 #{i} 的 JSON 无效：{exc}') from exc
        if not isinstance(entry, dict) or not isinstance(entry.get('type'), str):
            raise ValueError(f'条目 #{i} 必须是包含 type 的 JSON 对象。')
        entries.append(entry)
    validate_tree(entries)
    for key in changes:
        i = int(key)
        slot = slots[i]
        old = lines[slot]
        if drafts[i] == old.decode('utf-8-sig').rstrip('\r\n'):
            continue
        suffix = b'\r\n' if old.endswith(b'\r\n') else b'\n' if old.endswith(b'\n') else b''
        bom = b'\xef\xbb\xbf' if old.startswith(b'\xef\xbb\xbf') else b''
        lines[slot] = bom + dump_entry(entries[i]).encode('ascii') + suffix
    return entries, lines, slots


def validate_tree(entries):
    if not entries or entries[0]['type'] != 'session':
        raise ValueError('条目 #0 必须是 session 会话头。')
    version = entries[0].get('version', 1)
    if type(version) is not int or version < 1:
        raise ValueError('会话版本必须是正整数。')
    seen = set()
    for i, entry in enumerate(entries[1:], 1):
        if entry['type'] == 'session':
            raise ValueError(f'条目 #{i} 不能是第二个会话头。')
        if version < 2:
            continue
        key, parent = entry.get('id'), entry.get('parentId')
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError(f'条目 #{i} 的 id 缺失或重复。')
        if 'parentId' not in entry or (parent is not None and (not isinstance(parent, str) or parent not in seen)):
            raise ValueError(f'条目 #{i} 的 parentId 必须指向前面的条目，或为 null。')
        seen.add(key)
    return version


def export_copy(source, suffix, lines):
    folder = desktop_dir()
    stem = Path(source).stem[:150]
    n = 1
    while True:
        serial = f' ({n})' if n > 1 else ''
        out = folder / f'{stem}{suffix}{serial}.jsonl'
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


def save_file(path, revision, changes):
    if not isinstance(revision, str):
        raise ValueError('请重新打开会话。')
    _, lines, _ = prepare_source(path, revision, changes)
    return export_copy(path, ' - 编辑', lines)


def encode_entry(entry):
    return (dump_entry(entry) + '\n').encode('ascii')


def split_file(path, revision, changes, start, end):
    entries, lines, slots = prepare_source(path, revision, changes)
    if validate_tree(entries) < 2:
        raise ValueError('请先用 Pi 将旧版本会话迁移到当前格式。')
    if not 1 <= start <= end < len(entries):
        raise ValueError('请选择有效的轮次范围。')
    header = {**entries[0], 'id': str(uuid.uuid4()), 'timestamp': datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')}
    header.pop('parentSession', None)
    picks = entries[start:end + 1]
    ids = {e['id'] for e in picks}
    output = [encode_entry(header)]
    for i, entry in enumerate(picks, start):
        ref = REFS.get(entry['type'])
        if ref and entry.get(ref) not in (None, 'root') and entry[ref] not in ids:
            raise ValueError(f'条目 #{i} 引用了范围之外的记录。请扩大拆分范围。')
        line = encode_entry({**entry, 'parentId': None}) if entry['parentId'] not in ids else lines[slots[i]]
        output.append(line)
    return export_copy(path, ' - 拆分', output)


def merge_files(path_a, path_b):
    a, lines, _ = prepare_source(path_a)
    b, _, _ = prepare_source(path_b)
    if validate_tree(a) < 2 or validate_tree(b) != validate_tree(a):
        raise ValueError('合并要求两个文件使用相同的当前会话格式。')
    if not b[1:]:
        raise ValueError('第二个会话没有可合并的条目。')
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
                raise ValueError(f'第二个会话的条目 #{i} 引用了不存在的记录。')
            merged[ref] = mapping[entry[ref]]
        lines.append(encode_entry(merged))
    return export_copy(path_a, ' - 合并', lines)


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

    def local_request(self):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        host, origin = self.headers.get('Host'), self.headers.get('Origin')
        if host not in hosts or origin not in (None, f'http://{host}'):
            self.respond({'error': '仅允许本地编辑器访问。'}, 403)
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
                return self.send_body((APP / filename).read_bytes(), mime)
            if url.path == '/favicon.ico':
                return self.send_body(b'', 'image/x-icon', 204)
            if url.path == '/api/list':
                folder = desktop_dir() if 'desktop' in q else Path(q.get('dir', [ROOT])[0]).expanduser().resolve()
                dirs, files = [], []
                for item in folder.iterdir():
                    if item.is_dir():
                        dirs.append({'name': item.name, 'path': str(item)})
                    elif item.suffix.lower() == '.jsonl' and item.is_file():
                        stat = item.stat()
                        files.append({'name': item.name, 'path': str(item), 'size': stat.st_size, 'mtime': stat.st_mtime, 'preview': preview_of(item)})
                dirs.sort(key=lambda item: item['name'].casefold())
                files.sort(key=lambda item: -item['mtime'])
                return self.respond({'dir': str(folder), 'parent': str(folder.parent) if folder.parent != folder else None, 'dirs': dirs, 'files': files})
            if url.path == '/api/file':
                path = session_path(q.get('path', [''])[0])
                revision, lines = load_source(path)
                return self.respond({'path': str(path), 'revision': revision, 'lines': [line.decode('utf-8-sig').rstrip('\r\n') for line in lines if line.strip()]})
            return self.respond({'error': '找不到这个页面。'}, 404)
        except (OSError, ValueError) as exc:
            return self.respond({'error': str(exc)}, 400)

    def do_POST(self):
        if not self.local_request():
            return
        if self.headers.get_content_type() != 'application/json':
            return self.respond({'error': '请求必须是 JSON。'}, 415)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= 64 * 1024 * 1024:
                return self.respond({'error': '请求为空，或编辑内容超过 64 MB。'}, 413)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('请求必须是 JSON 对象。')
            path = urlparse(self.path).path
            if path == '/api/save':
                return self.respond(save_file(data['path'], data['revision'], data['changes']))
            if path == '/api/split':
                return self.respond(split_file(data['path'], data['revision'], data['changes'], int(data['from']), int(data['to'])))
            if path == '/api/merge':
                return self.respond(merge_files(data['a'], data['b']))
            return self.respond({'error': '找不到这个操作。'}, 404)
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            return self.respond({'error': str(exc)}, 400)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default=8765, type=int)
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        url = f'http://127.0.0.1:{server.server_port}'
        print(f'Pi 会话编辑器：{url}', flush=True)
        if not args.no_open:
            threading.Timer(0.3, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
