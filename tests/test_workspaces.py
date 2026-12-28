import json
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from pi_retcon import server
from pi_retcon.server import Handler


def write_session(path, cwd, text):
    rows = [
        {'type': 'session', 'version': 3, 'id': path.stem, 'cwd': str(cwd)},
        {'type': 'message', 'id': 'u', 'parentId': None,
         'message': {'role': 'user', 'content': text}},
    ]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')


class WorkspaceDiscoveryTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.sessions = self.root / 'sessions'
        self.sessions.mkdir()
        self.enterContext(patch.object(server, 'ROOT', self.sessions))

    def session(self, workspace, name, text, mtime=None):
        bucket = server.workspace_bucket(workspace)
        bucket.mkdir(exist_ok=True)
        path = bucket / name
        write_session(path, workspace, text)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return bucket, path

    def test_recent_lists_all_session_files_newest_first(self):
        first_ws = self.root / 'first-project'
        second_ws = self.root / 'second-project'
        first_ws.mkdir()
        second_ws.mkdir()
        _, old = self.session(first_ws, 'old.jsonl', 'older conversation', 1000)
        _, newest = self.session(second_ws, 'newest.jsonl', 'newest conversation', 3000)
        _, middle = self.session(first_ws, 'middle.jsonl', 'middle conversation', 2000)
        bucket, _ = self.session(second_ws, 'ignore.txt', 'ignored', 4000)
        journal = self.sessions / 'direct.jsonl'
        write_session(journal, first_ws, 'stored at root')
        os.utime(journal, (1500, 1500))
        entries = server.recent_sessions()
        self.assertEqual([item['path'] for item in entries],
                         [str(newest), str(middle), str(journal), str(old)])
        self.assertEqual(entries[0]['preview'], 'newest conversation')
        self.assertTrue(all(item['path'].endswith('.jsonl') for item in entries))
        self.assertEqual(len({item['path'] for item in entries}), len(entries))
        self.assertTrue((bucket / 'ignore.txt').exists())

    def test_workspace_http_lists_subfolders_parent_and_recent(self):
        workspace = self.root / 'my workspace'
        workspace.mkdir()
        child = workspace / 'child folder'
        child.mkdir()
        (workspace / 'not a folder.txt').write_text('ignore', encoding='utf-8')
        bucket, session_file = self.session(workspace, 'demo.jsonl', 'hello workspace', 1000)
        (bucket / 'notes.txt').write_text('ignore', encoding='utf-8')
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                conn.request('GET', '/api/recent')
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                listing = json.loads(response.read())
                self.assertEqual(listing['kind'], 'recent')
                self.assertEqual([item['path'] for item in listing['files']], [str(session_file)])

                conn.request('GET', '/api/workspace?path=' + quote(str(workspace), safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                data = json.loads(response.read())
                self.assertEqual(data['kind'], 'workspace')
                self.assertEqual(data['workspace'], str(workspace))
                self.assertEqual(data['parent'], str(self.root))
                self.assertTrue(data['dir_exists'])
                self.assertTrue(data['exists'])
                self.assertEqual([item['name'] for item in data['dirs']], ['child folder'])
                self.assertEqual([item['name'] for item in data['files']], [session_file.name])
                self.assertEqual(data['files'][0]['preview'], 'hello workspace')

                missing = self.root / 'no-such-workspace'
                conn.request('GET', '/api/workspace?path=' + quote(str(missing), safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 400)
                self.assertIn('error', json.loads(response.read()))

                conn.request('GET', '/api/workspace?path=' + quote(str(session_file), safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 400)
                conn.close()
            finally:
                http.shutdown()
                thread.join(timeout=3)

    def test_deleted_workspace_bucket_can_still_open_saved_sessions(self):
        workspace = self.root / 'deleted workspace'
        workspace.mkdir()
        _, session_file = self.session(workspace, 'old.jsonl', 'still readable')
        workspace.rmdir()
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                conn.request('GET', '/api/workspace?path=' + quote(str(workspace), safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                data = json.loads(response.read())
                self.assertEqual([item['name'] for item in data['files']], [session_file.name])
                self.assertFalse(data['dir_exists'])
                conn.close()
            finally:
                http.shutdown()
                thread.join(timeout=3)

    def test_windows_folder_picker_can_reach_this_pc_from_drive_root(self):
        if os.name != 'nt':
            self.skipTest('Windows drive roots only')
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                conn.request('GET', '/api/folders?browse=1&drives=1')
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                drives = json.loads(response.read())
                self.assertEqual(drives['path'], '::drives::')
                self.assertTrue(drives['root'])
                self.assertIsNone(drives['parent'])
                drive_paths = {item['path'] for item in drives['dirs']}
                self.assertIn(Path.home().anchor, drive_paths)
                anchor = Path.home().anchor
                conn.request('GET', '/api/folders?browse=1&path=' + quote(anchor, safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                root = json.loads(response.read())
                self.assertEqual(root['parent'], '::drives::')
                self.assertEqual(root['path'], anchor)
                conn.close()
            finally:
                http.shutdown()
                thread.join(timeout=3)

    def test_preview_keeps_unicode_line_separators_inside_one_jsonl_record(self):
        workspace = self.root / 'unicode-workspace'
        workspace.mkdir()
        bucket = server.workspace_bucket(workspace)
        bucket.mkdir()
        path = bucket / 'unicode.jsonl'
        rows = [{'type': 'session', 'version': 3, 'id': 'u', 'cwd': str(workspace)},
                {'type': 'message', 'id': 'm', 'parentId': None,
                 'message': {'role': 'user', 'content': 'hello\u2028world'}}]
        path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')
        self.assertIn(b'\xe2\x80\xa8', path.read_bytes())
        self.assertEqual(server.preview_of(path), 'hello world')

    def test_workspace_symlink_uses_recorded_physical_bucket(self):
        real = self.root / 'real workspace'
        real.mkdir()
        _, session_file = self.session(real, 'real.jsonl', 'real session')
        link = self.root / 'linked workspace'
        try:
            link.symlink_to(real, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'Directory symlinks unavailable: {exc}')
        workspace, folder = server.resolve_workspace(str(link))
        self.assertEqual(workspace, Path(os.path.abspath(link)))
        self.assertEqual(folder, server.workspace_bucket(real))
        self.assertTrue((folder / session_file.name).exists())

    def test_list_missing_root_reports_dir_missing(self):
        missing = self.root / 'missing-sessions'
        with patch.object(server, 'ROOT', missing):
            with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
                thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.05})
                thread.start()
                try:
                    conn = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                    conn.request('GET', '/api/list')
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    data = json.loads(response.read())
                    self.assertFalse(data['dir_exists'])
                    self.assertEqual(data['files'], [])
                    conn.close()
                finally:
                    http.shutdown()
                    thread.join(timeout=3)

    def test_workspace_without_sessions_returns_empty_files_and_subfolders(self):
        workspace = self.root / 'empty workspace'
        workspace.mkdir()
        (workspace / 'sub').mkdir()
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                conn.request('GET', '/api/workspace?path=' + quote(str(workspace), safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                data = json.loads(response.read())
                self.assertFalse(data['exists'])
                self.assertEqual(data['files'], [])
                self.assertEqual([item['name'] for item in data['dirs']], ['sub'])
                conn.close()
            finally:
                http.shutdown()
                thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
