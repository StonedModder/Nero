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


if __name__ == "__main__":
    unittest.main()