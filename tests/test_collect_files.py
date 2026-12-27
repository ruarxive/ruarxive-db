import io
import json
import logging
import os
import socket
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

try:
    import collect_files
    import paramiko
except ImportError as e:
    raise unittest.SkipTest(f'requirements-dev.txt is not installed: {e}')

STORAGE = 'pool2/archive/public'


class Server(paramiko.ServerInterface):
    def check_auth_password(self, username, password):
        return paramiko.AUTH_SUCCESSFUL if (username, password) == ('test', 'test') else paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return 'password'

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED


class SFTP(paramiko.SFTPServerInterface):
    """Serves a local folder; drops the connection when the file or folder drop_at is requested."""

    def __init__(self, server, *args, root, drop_at, transport, **kwargs):
        self.root, self.drop_at, self.transport = root, drop_at, transport

    def local(self, path):
        if self.drop_at and path.endswith(self.drop_at):
            self.transport.close()
        return self.root / path.lstrip('/')

    def list_folder(self, path):
        try:
            return [paramiko.SFTPAttributes.from_stat(p.stat(), p.name) for p in sorted(self.local(path).iterdir())]
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)

    def stat(self, path):
        try:
            return paramiko.SFTPAttributes.from_stat(self.local(path).stat())
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)


class CollectFilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host_key = paramiko.RSAKey.generate(2048)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ('first/a.7z', 'second/site/b.warc.gz', 'second/site/c.warc.gz', 'third/d.7z'):
            path = self.root / STORAGE / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('x' * 10)
        reference = self.root / 'data/reference'
        reference.mkdir(parents=True)
        (reference / 'dirlist.txt').write_text('first\nsecond\nthird\n')

        # The collector works relative to the current directory and replaces the root log handlers.
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        root_logger = logging.getLogger()
        self.addCleanup(setattr, root_logger, 'handlers', root_logger.handlers)
        self.addCleanup(root_logger.setLevel, root_logger.level)

    def serve(self, listener, drop_at):
        try:
            connection, _ = listener.accept()
        except OSError:  # the listener was closed before the collector connected
            return
        transport = paramiko.Transport(connection)
        self.addCleanup(transport.close)
        transport.add_server_key(self.host_key)
        transport.set_subsystem_handler('sftp', paramiko.SFTPServer, SFTP,
                                        root=self.root, drop_at=drop_at, transport=transport)
        transport.start_server(server=Server())

    def collect(self, *args, drop_at=None):
        """Exit code and the paths in the written list, or None when no list was written."""
        listener = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(listener.close)
        threading.Thread(target=self.serve, args=(listener, drop_at), daemon=True).start()
        env = {'SFTP_HOST': '127.0.0.1', 'SFTP_PORT': str(listener.getsockname()[1]),
               'SFTP_USERNAME': 'test', 'SFTP_PASSWORD': 'test', 'HOME': str(self.root)}
        code = 0
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, 'argv', ['collect_files.py', *args]), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                collect_files.main()
            except SystemExit as e:
                code = e.code
        written = list((self.root / 'data').glob('filelists/*.jsonl'))
        if not written:
            return code, None
        rows = [json.loads(line) for line in written[0].read_text().splitlines()]
        self.assertTrue(all(r['size'] == 10 for r in rows), rows)
        return code, sorted(r['path'].removeprefix(f'/{STORAGE}/') for r in rows)

    def test_all_directories_from_dirlist(self):
        self.assertEqual(self.collect(), (
            0, ['first/a.7z', 'second/site/b.warc.gz', 'second/site/c.warc.gz', 'third/d.7z']))

    def test_only_given_directories(self):
        self.assertEqual(self.collect('--dirs', 'third', 'first/'), (0, ['first/a.7z', 'third/d.7z']))

    def test_nested_directory_is_rejected(self):
        self.assertEqual(self.collect('--dirs', 'second/site'), (2, None))

    def test_missing_directory_writes_nothing(self):
        self.assertEqual(self.collect('--dirs', 'missing'), (1, None))

    def test_connection_lost_on_a_file(self):
        self.assertEqual(self.collect(drop_at='c.warc.gz'), (1, ['first/a.7z']))

    def test_connection_lost_on_a_subfolder(self):
        self.assertEqual(self.collect(drop_at='second/site'), (1, ['first/a.7z']))

    def test_connection_lost_on_a_top_directory(self):
        self.assertEqual(self.collect(drop_at='public/second'), (1, ['first/a.7z']))

    def test_connection_lost_before_anything_is_collected(self):
        self.assertEqual(self.collect(drop_at='a.7z'), (1, None))


if __name__ == '__main__':
    unittest.main()
