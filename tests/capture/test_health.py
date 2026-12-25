import io
import json
import sys
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from adapters.ps5 import discovery as d

ADDR = ".".join(map(str, (10, 1, 2, 3)))


class Health(unittest.TestCase):
    def cli(self, status, app, ftp):
        with (
            patch.object(d.presence, "probe", return_value={"status": status}),
            patch.object(
                d.socket, "create_connection", side_effect=[app, ftp]
            ) as connect,
            patch("sys.stdin", io.StringIO(ADDR + "\n")),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            code = d.main(["-"])
        self.assertEqual(connect.call_count, 2)
        self.assertNotIn(ADDR, out.getvalue())
        data = json.loads(out.getvalue())
        self.assertEqual(data["title"], "unknown")
        self.assertEqual(data["screen"], "unknown")
        self.assertEqual(data["status"], status)
        self.assertEqual(code, 0 if status in ("ready", "standby") else 1)
        return data

    def peer(self, *chunks):
        sock = MagicMock()
        sock.__enter__.return_value = sock
        sock.recv.side_effect = chunks
        return sock

    def test_real_failure_shape(self):
        ftp = self.peer(TimeoutError())
        r = self.cli("ready", TimeoutError(), ftp)
        self.assertEqual(r["network"], "response")
        self.assertEqual(r["app"]["connect"], "timeout")
        self.assertEqual(r["ftp"]["connect"], "accepted")
        self.assertEqual(r["ftp"]["greeting"], "timeout")
        ftp.send.assert_not_called()

    def test_previously_reported_ready_without_any_read(self):
        ftp = self.peer(TimeoutError())
        with patch.object(d.socket, "create_connection", return_value=ftp) as connect:
            self.assertEqual(d.ensure_ftp(ADDR, time.monotonic() + 2, None), "timeout")
            ftp.recv.assert_called_once()
            connect.assert_called_once()

    def test_banner_and_request_first(self):
        for chunks, want in [
            ([b"22", b"0 Ready\r\n"], "ready"),
            ([b"220-Welcome\r\n220 Ready\r\n"], "ready"),
            ([b"220-Welcome\r\nhello\r", b"\n220 ", b"OK\r\n"], "ready"),
            ([b"220-Welcome\r\n", b""], "eof"),
            ([b"220-Welcome\r\n", TimeoutError()], "timeout"),
            ([b"220 " + b"a" * 508], "invalid"),
            ([b"220 Broken\n"], "invalid"),
            ([b"421 Busy\r\n"], "invalid"),
            ([b""], "eof"),
        ]:
            app = self.peer()
            result = self.cli("timeout", app, self.peer(*chunks))
            app.recv.assert_not_called()
            self.assertEqual(result["network"], "response")
            self.assertEqual(result["ftp"]["greeting"], want)

    def test_refused_not_offline(self):
        r = self.cli("timeout", ConnectionRefusedError(), TimeoutError())
        self.assertEqual(r["network"], "response")
        self.assertEqual(r["app"]["connect"], "refused")
        self.assertEqual(r["ftp"]["greeting"], "unobserved")

    def test_all_silent(self):
        self.assertEqual(
            self.cli("timeout", TimeoutError(), TimeoutError())["network"], "unknown"
        )

    def test_no_io(self):
        stop = Event()
        stop.set()
        with (
            patch.object(d.socket, "create_connection") as connect,
            patch.object(d.presence, "probe") as udp,
        ):
            for end, cancel, want in [
                (0, None, "unobserved"),
                (time.monotonic() + 1, stop, "cancelled"),
            ]:
                r = d.services(ADDR, end, cancel)
                self.assertEqual(r["ftp"]["connect"], want)
                self.assertEqual(r["network"], "unknown")
            self.assertFalse(d.services("hostname", time.monotonic() + 1)["ok"])
            connect.assert_not_called()
            udp.assert_not_called()
