import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from pi_retcon.server import Handler


class AppAssetsTest(unittest.TestCase):
    def test_server_serves_the_ui_and_its_scripts_from_the_package(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            conn = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
            try:
                conn.request('GET', '/')
                page = conn.getresponse()
                self.assertEqual(page.status, 200)
                self.assertIn('text/html', page.getheader('Content-Type'))
                html = page.read()
                self.assertIn(b'<title>Pi-Retcon</title>', html)
                self.assertIn(b'<h1>Pi-Retcon</h1>', html)
                for asset in ('/app.js', '/i18n.js', '/save-dialog.js', '/session-tree.js', '/editor-view.js', '/motion.js'):
                    with self.subTest(asset=asset):
                        self.assertIn(f'src="{asset}"'.encode(), html)
                        conn.request('GET', asset)
                        response = conn.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertIn('text/javascript', response.getheader('Content-Type'))
                        self.assertTrue(response.read())
                conn.request('GET', '/editor.css')
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn('text/css', response.getheader('Content-Type'))
                self.assertIn(b'.tree-slot', response.read())
                conn.request('GET', '/motion.css')
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn('text/css', response.getheader('Content-Type'))
                self.assertIn(b'prefers-reduced-motion', response.read())
            finally:
                conn.close()
                server.shutdown()
                thread.join(timeout=3)
