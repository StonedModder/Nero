"""Offline tests for latest-release ftpsrv download and conditional start."""

import hashlib
import os
import tempfile
import time
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from adapters.ps5 import discovery, ftpsrv
from integration import lifecycle

# Synthetic address for mocked connections only.
FIXTURE = ".".join(map(str, (10, 0, 0, 2)))


class Sock:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def metadata(data, tag="v1.2.3"):
    return {
        "tag": tag,
        "assets": {
            "ftpsrv-ps5.elf": {
                "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                "size": len(data),
                "url": "https://github.com/ps5-payload-dev/ftpsrv/releases/download/" + tag + "/ftpsrv-ps5.elf",
            }
        },
    }


class Ftpsrv(unittest.TestCase):
    def test_obtain_verifies_and_reuses(self):
        data = b"\x7fELF ftpsrv payload"
        with tempfile.TemporaryDirectory() as tmp, patch.object(ftpsrv.versions, "release", return_value=metadata(data)) as release:
            opener = lambda url, timeout: BytesIO(data)
            path, info = ftpsrv.obtain(tmp, opener=opener)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(info["tag"], "v1.2.3")
            if os.name == "posix":
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            called = []
            ftpsrv.obtain(tmp, opener=lambda *a: called.append(a) or (_ for _ in ()).throw(AssertionError()))
            self.assertEqual(called, [])
            release.assert_called()

    def test_obtain_rejects_digest_mismatch(self):
        data = b"\x7fELF ftpsrv payload"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(ftpsrv.versions, "release", return_value=metadata(data)),
            self.assertRaises(ValueError),
        ):
            ftpsrv.obtain(tmp, opener=lambda url, timeout: BytesIO(data[:-1] + b"X"))

    def test_start_sends_and_waits_for_ready(self):
        data = b"\x7fELF payload"
        sock = Sock()
        clock = object()
        ready = {"greeting": "ready", "port": 2121}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ftpsrv-ps5.elf"
            path.write_bytes(data)
            with patch.object(ftpsrv.transport, "connect_tcp", return_value=(sock, clock)), \
                 patch.object(ftpsrv.transport, "send_all") as send, \
                 patch.object(ftpsrv.discovery, "select_ftp", return_value=ready):
                self.assertEqual(ftpsrv.start(FIXTURE, path, time.monotonic() + 2, None), ready)
            send.assert_called_once()
            self.assertEqual(send.call_args[0][1], data)
            self.assertTrue(sock.closed)

    def test_ensure_already_ready(self):
        row = {"greeting": "ready"}
        with patch.object(ftpsrv.discovery, "select_ftp", return_value=row), \
             patch.object(ftpsrv, "obtain") as obtain:
            self.assertEqual(ftpsrv.ensure(FIXTURE, time.monotonic() + 2, None),
                             {"status": "ready", "action": "none", "ftp": row})
            obtain.assert_not_called()

    def test_ensure_loader_unavailable(self):
        row = {"greeting": "error", "port": 2120}
        with patch.object(ftpsrv.discovery, "select_ftp", return_value=row), \
             patch.object(ftpsrv.transport, "connect_tcp", side_effect=lifecycle.Failure("disconnected")):
            self.assertEqual(ftpsrv.ensure(FIXTURE, time.monotonic() + 2, None)["status"], "loader_unavailable")

    def test_ensure_download_failed(self):
        row = {"greeting": "error"}
        with patch.object(ftpsrv.discovery, "select_ftp", return_value=row), \
             patch.object(ftpsrv.transport, "connect_tcp", return_value=(Sock(), object())), \
             patch.object(ftpsrv, "obtain", side_effect=ValueError("digest")):
            result = ftpsrv.ensure(FIXTURE, time.monotonic() + 2, None)
            self.assertEqual(result["status"], "download_failed")
            self.assertEqual(result["reason"], "ValueError")

    def test_ensure_starts_latest(self):
        bad = {"greeting": "error"}
        good = {"greeting": "ready", "port": 2121}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ftpsrv-ps5.elf"
            path.write_bytes(b"\x7fELF payload")
            with patch.object(ftpsrv.discovery, "select_ftp", return_value=bad), \
                 patch.object(ftpsrv.transport, "connect_tcp", return_value=(Sock(), object())), \
                 patch.object(ftpsrv, "obtain", return_value=(path, {"tag": "v0.23"})), \
                 patch.object(ftpsrv, "start", return_value=good) as start:
                result = ftpsrv.ensure(FIXTURE, time.monotonic() + 2, None)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["action"], "started")
        self.assertEqual(result["tag"], "v0.23")
        self.assertEqual(result["sha256"], hashlib.sha256(b"\x7fELF payload").hexdigest())
        start.assert_called_once()

    def test_connect_services_adds_ftp_receipt(self):
        row = {"greeting": "error", "port": 2120}
        ready = {"greeting": "ready", "port": 2121}
        with patch.object(discovery, "services", return_value={"status": "ready", "ftp": row}), \
             patch.object(ftpsrv, "ensure", return_value={"status": "ready", "action": "started", "ftp": ready}) as ensure:
            result = discovery.connect_services(FIXTURE, time.monotonic() + 2)
        self.assertEqual(result["ftp"], ready)
        self.assertEqual(result["ftp_setup"]["action"], "started")
        ensure.assert_called_once()
        with patch.object(discovery, "services", return_value={"status": "ready", "ftp": row}), \
             patch.object(ftpsrv, "ensure") as ensure:
            result = discovery.connect_services(FIXTURE, time.monotonic() + 2, auto_ftp=False)
        self.assertNotIn("ftp_setup", result)
        ensure.assert_not_called()

    def test_invalid_address_never_downloads(self):
        with patch.object(ftpsrv, "obtain") as obtain:
            self.assertEqual(ftpsrv.ensure("not-an-address", time.monotonic() + 2, None)["status"], "invalid_address")
            obtain.assert_not_called()


if __name__ == "__main__":
    unittest.main()
