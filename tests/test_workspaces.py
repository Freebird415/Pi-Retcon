import json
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
        self.desktop = self.root / 'Desktop'
        self.desktop.mkdir()
        self.enterContext(patch.object(server, 'ROOT', self.sessions))
        self.enterContext(patch.object(server, 'desktop_dir', return_value=self.desktop))

    def session(self, workspace, name, text, mtime=None):
        bucket = server.workspace_bucket(workspace)
        bucket.mkdir(exist_ok=True)
        path = bucket / name
        write_session(path, workspace, text)
        if mtime is not None:
            import os
            os.utime(path, (mtime, mtime))
        return bucket, path

    def test_workspaces_are_discovered_from_pi_buckets_with_counts_and_desktop_filter(self):
        self.desktop_ws = self.desktop / 'desktop-project'
        self.desktop_ws.mkdir()
        other = self.root / 'other-project'
        other.mkdir()
        _, first = self.session(self.desktop_ws, 'old.jsonl', 'desktop old', 1000)
        _, second = self.session(self.desktop_ws, 'new.jsonl', 'desktop new', 2000)
        self.session(other, 'other.jsonl', 'other session', 3000)
        self.session(self.desktop, 'direct.jsonl', 'desktop itself', 2500)
        # A non-session directory and a bucket without a matching header are ignored.
        (self.sessions / 'not-a-bucket').mkdir()
        stray = self.sessions / '--stray--'
        stray.mkdir()
        write_session(stray / 'stray.jsonl', other, 'wrong bucket')
        entries = server.workspace_entries()
        paths = [item['path'] for item in entries]
        self.assertEqual(paths[0], str(other))
        desktop_entry = next(item for item in entries if item['path'] == str(self.desktop_ws))
        self.assertEqual(desktop_entry['conversations'], 2)
        self.assertEqual(desktop_entry['preview'], 'desktop new')
        self.assertTrue(any(item['path'] == str(self.desktop) for item in entries))
        self.assertFalse(any(item['path'] == str(other) and item['folder'] == str(stray) for item in entries))

        desktop_paths = {item['path'] for item in server.workspace_entries(desktop_only=True)}
        self.assertIn(str(self.desktop_ws), desktop_paths)
        self.assertIn(str(self.desktop), desktop_paths)
        self.assertNotIn(str(other), desktop_paths)
        self.assertEqual(first.parent, second.parent)

    def test_workspace_http_list_and_sessions(self):
        workspace = self.root / 'my workspace'
        workspace.mkdir()
        bucket, session_file = self.session(workspace, 'demo.jsonl', 'hello workspace', 1000)
        (bucket / 'notes.txt').write_text('ignore', encoding='utf-8')
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                conn.request('GET', '/api/workspaces')
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                listing = json.loads(response.read())
                self.assertEqual(listing['kind'], 'workspaces')
                self.assertEqual([item['path'] for item in listing['workspaces']], [str(workspace)])
                self.assertEqual(listing['workspaces'][0]['conversations'], 1)

                conn.request('GET', '/api/workspace?path=' + quote(str(workspace), safe=''))
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                data = json.loads(response.read())
                self.assertEqual(data['kind'], 'workspace')
                self.assertEqual(data['workspace'], str(workspace))
                self.assertTrue(data['exists'])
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
                conn.close()
            finally:
                http.shutdown()
                thread.join(timeout=3)

    def test_workspace_without_sessions_returns_empty_files(self):
        workspace = self.root / 'empty workspace'
        workspace.mkdir()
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
                conn.close()
            finally:
                http.shutdown()
                thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
