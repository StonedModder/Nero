"""Status must be explicit. No test opens a real network connection."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[2] / "cli/nero.py"


FIXTURE = ".".join(map(str, (10, 23, 45, 67)))


class Status(unittest.TestCase):
    def test_source_and_installed(self):
        with TemporaryDirectory() as root:
            def cli(path, *args, code=0):
                r = subprocess.run([sys.executable, "-IB", str(path), *args], cwd=root,
                                   capture_output=True, text=True, timeout=15)
                self.assertEqual(r.returncode, code, r.stderr)
                return r.stdout
            cli(CLI, "install", "tools")
            for path in (CLI, Path(root) / "tools/cli/nero.py"):
                self.assertIn("pairing", cli(path, "device", "status", "--help"))
                self.assertEqual(json.loads(cli(path, "device", "status", "bad", code=1)),
                                 {"ok": False, "status": "invalid_address"})
            cli(CLI, "uninstall", "tools")
            self.assertFalse((Path(root) / "tools").exists())

    def test_one_reply_no_identifiers(self):
        main = runpy.run_path(str(CLI))["main"]
        address = FIXTURE
        with patch("socket.socket") as factory, patch("sys.stdin", StringIO(address + "\n")):
            sock = factory.return_value.__enter__.return_value
            sock.send.side_effect = len
            sock.recvfrom.return_value = (b"HTTP/1.1 200 Ok\nhost-type:PS5\nhost-id:private\n", (address, 9302))
            out = StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["device", "status", "-"]), 0)
            self.assertEqual(json.loads(out.getvalue()), {"ok": True, "status": "ready"})
            sock.connect.assert_called_once_with((address, 9302))
            sock.send.assert_called_once()

    def test_timeout_is_not_offline_or_success(self):
        main = runpy.run_path(str(CLI))["main"]
        with patch("socket.socket", side_effect=socket.timeout), redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["device", "status", FIXTURE]), 1)
        self.assertEqual(json.loads(out.getvalue()), {"ok": False, "status": "timeout"})


class Profiles(unittest.TestCase):
    def setUp(self):
        import os
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Windows-mounted WSL volumes can ignore 0700. Use private RAM for
        # disposable records there, never relax the store's permission check.
        if os.name == 'posix' and Path(tmp.name).stat().st_mode & 0o077:
            tmp = TemporaryDirectory(dir='/dev/shm')
            self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / 'devices'
        self.enterContext(patch.dict(os.environ, {'NERO_DEVICE_HOME': str(self.home)}))
        self.factory = self.enterContext(patch('socket.socket'))
        self.sock = self.factory.return_value.__enter__.return_value
        self.sock.send.side_effect = len
        self.sock.recvfrom.return_value = (
            b'HTTP/1.1 200 Ok\nhost-type:PS5\nhost-id:private\n', (FIXTURE, 9302))
        self.main = runpy.run_path(str(CLI))['main']

    def check(self, *args, code=0):
        out = StringIO()
        with redirect_stdout(out), patch('sys.stdin', StringIO(FIXTURE + '\n')):
            self.assertEqual(self.main(['device', *args]), code)
        self.assertNotIn(FIXTURE, out.getvalue())
        self.assertNotIn('private', out.getvalue())
        return json.loads(out.getvalue())

    def test_single_automatic_and_installed(self):
        self.assertEqual(self.check('status', code=1)['status'], 'no_profile')
        self.assertFalse(self.factory.called)
        self.assertEqual(self.check('add', 'den', '-'),
                         {'ok': True, 'status': 'ready', 'saved': True})
        self.sock.send.assert_called_once()
        self.assertEqual((self.home / 'den.nero').read_text(), FIXTURE + '\n')
        subprocess.run([sys.executable, '-IB', CLI, 'install', 'tools'], cwd=self.root,
                       check=True, capture_output=True, timeout=20)
        self.main = runpy.run_path(str(self.root / 'tools/cli/nero.py'))['main']
        self.assertEqual(self.check('status'), {'ok': True, 'status': 'ready'})
        self.assertEqual(self.sock.send.call_count, 2)
        self.sock.connect.assert_called_with((FIXTURE, 9302))

    def test_two_names_never_guess(self):
        self.check('add', 'den', FIXTURE)
        self.check('add', 'living-room', '-')
        self.factory.reset_mock()
        self.assertEqual(self.check('status', code=1)['status'], 'choose_profile')
        self.assertEqual(self.check('status', '--profile', 'absent', code=1)['status'], 'no_profile')
        self.assertFalse(self.factory.called)
        self.assertEqual(self.check('status', '--profile', 'den')['status'], 'ready')
        self.sock.send.assert_called_once()

    def test_failure_never_saves(self):
        self.factory.side_effect = socket.timeout
        self.assertEqual(self.check('add', 'den', '-', code=1)['status'], 'timeout')
        self.assertFalse(self.home.exists())
        self.assertEqual(self.check('add', 'den', 'invalid', code=1)['status'], 'invalid_address')
        self.assertFalse(self.home.exists())

    def test_names_overwrite_corruption(self):
        for name in ['../escape', 'aux', 'COM1', 'den.nero', 'Den', 'path:stream', 'x' * 33]:
            self.assertEqual(self.check('add', name, '-', code=1)['status'], 'invalid_name')
        self.assertFalse(self.factory.called)
        self.check('add', 'den', '-')
        f = self.home / 'den.nero'
        self.factory.reset_mock()
        self.assertEqual(self.check('add', 'den', '-', code=1)['status'], 'profile_exists')
        self.assertEqual(f.read_text(), FIXTURE + '\n')
        for bad in [b'invalid', b'\xff', b'x'*512, (FIXTURE+'\n'+FIXTURE+'\n').encode()]:
            f.write_bytes(bad)
            self.assertFalse(self.check('status', code=1)['ok'])
        self.assertFalse(self.factory.called)

    def test_standby_and_profile_read_do_not_expose_identity(self):
        self.sock.recvfrom.return_value = (
            b'HTTP/1.1 620 Server Standby\nhost-type:PS5\nhost-id:private\n', (FIXTURE, 9302))
        self.assertEqual(self.check('add', 'studio', '-'),
                         {'ok': True, 'status': 'standby', 'saved': True})
        self.assertEqual(self.check('status')['status'], 'standby')
        self.assertEqual(self.sock.send.call_count, 2)

    def test_unsafe_or_linked_store(self):
        import os
        with patch.dict(os.environ, {'NERO_DEVICE_HOME': '../devices'}):
            self.assertEqual(self.check('add', 'den', '-', code=1)['status'], 'unsafe_store')
        with patch.dict(os.environ, {'NERO_DEVICE_HOME': str(CLI.parent / 'devices')}):
            self.assertFalse(self.check('add', 'den', '-', code=1)['ok'])
        self.home.mkdir(mode=0o700)
        if os.name == 'posix':
            self.home.chmod(0o755)
            self.assertFalse(self.check('add', 'den', '-', code=1)['ok'])
            self.home.chmod(0o700)
        with patch.object(Path, 'is_symlink', lambda p: p == self.home):
            self.assertFalse(self.check('add', 'den', '-', code=1)['ok'])
        file = self.home / 'den.nero'
        file.write_text(FIXTURE + '\n')
        with patch.object(Path, 'is_junction', lambda p: p == file):
            self.assertFalse(self.check('status', code=1)['ok'])
        self.assertFalse(self.factory.called)


if __name__ == "__main__":
    unittest.main()