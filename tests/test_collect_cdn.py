import logging
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

try:
    import collect_cdn
except ImportError as e:
    raise unittest.SkipTest(f'requirements-dev.txt is not installed: {e}')

import site_export

CHALLENGE = '<!doctype html><title>Bot Detection</title>' + 'x' * 19000
UP = '<a href="../">../</a>\n'
STAMP = '22-Oct-2012 08:33'


class Handler(BaseHTTPRequestHandler):
    """Serves server.pages ({path: body}, a body may be a file size) and redirects the rest to /challenge."""

    def do_GET(self):
        self.reply(with_body=True)

    def do_HEAD(self):
        self.reply(with_body=False)

    def reply(self, with_body):
        page = CHALLENGE if self.path.startswith('/challenge') else self.server.pages.get(self.path)
        if page is None:
            self.send_response(302)
            self.send_header('Location', '/challenge?next=' + self.path)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Length', str(page if isinstance(page, int) else len(page)))
        self.end_headers()
        if with_body:
            self.wfile.write(page.encode())

    def log_message(self, *args):
        pass


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output_dir = Path(tmp.name)

        for patcher in (
            mock.patch.object(collect_cdn, 'BASE_URL', f'http://127.0.0.1:{self.server.server_port}/public/'),
            mock.patch.object(collect_cdn, 'load_known_sizes', return_value={}),
            mock.patch.object(collect_cdn.time, 'sleep'),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def collect(self, pages):
        """Exit code and {path: size} of the written list, or None when no list was written."""
        self.server.pages = pages
        code = collect_cdn.main(['--workers', '1', '--output-dir', str(self.output_dir)])
        written = list(self.output_dir.iterdir())
        if not written:
            return code, None
        rows = site_export.load_cdn(written[0], '2026-01-01')['rows']
        return code, {r['dir'] + r['filename']: r['bytes'] for r in rows}

    def test_complete_crawl(self):
        code, files = self.collect({
            '/public/': f'{UP}<a href="a/">a/</a>   {STAMP}      -\n',
            '/public/a/': f'{UP}<a href="b/">b/</a>   {STAMP}      -\n<a href="big.7z">big.7z</a>   {STAMP}      3G\n',
            '/public/a/b/': f'{UP}<a href="small.txt">small.txt</a>   {STAMP}      42\n',
            '/public/a/big.7z': 3 << 30,
        })
        self.assertEqual((code, files), (0, {'a/big.7z': 3 << 30, 'a/b/small.txt': 42}))

    def test_challenge_on_root(self):
        self.assertEqual(self.collect({}), (1, None))

    def test_challenge_on_subfolder(self):
        self.assertEqual(self.collect({
            '/public/': f'{UP}<a href="a/">a/</a>   {STAMP}      -\n',
            '/public/a/': f'{UP}<a href="b/">b/</a>   {STAMP}      -\n<a href="small.txt">small.txt</a>   {STAMP}      42\n',
        }), (1, None))

    def test_challenge_on_file_size(self):
        self.assertEqual(self.collect({
            '/public/': f'{UP}<a href="a/">a/</a>   {STAMP}      -\n',
            '/public/a/': f'{UP}<a href="big.7z">big.7z</a>   {STAMP}      3G\n',
        }), (1, None))

    def test_index_page_instead_of_listing_does_not_stop_the_crawl(self):
        code, files = self.collect({
            '/public/': f'{UP}<a href="a/">a/</a>   {STAMP}      -\n',
            '/public/a/': f'{UP}<a href="b/">b/</a>   {STAMP}      -\n<a href="small.txt">small.txt</a>   {STAMP}      42\n',
            '/public/a/b/': '<html><body>Archived site</body></html>',
        })
        self.assertEqual((code, files), (0, {'a/small.txt': 42}))

    def test_nothing_collected(self):
        self.assertEqual(self.collect({'/public/': UP}), (1, None))


if __name__ == '__main__':
    unittest.main()
