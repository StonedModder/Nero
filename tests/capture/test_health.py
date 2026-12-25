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
                d.socket, "create_connection", side_effect=[app, TimeoutError(), ftp]
            ) as connect,
            patch("sys.stdin", io.StringIO(ADDR + "\n")),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            code = d.main(["-"])
        self.assertEqual(
            [c.args[0][1] for c in connect.call_args_list], [9100, 2121, 2120]
        )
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
        with patch.object(
            d.socket, "create_connection", side_effect=[ftp, ConnectionRefusedError()]
        ) as connect:
            self.assertEqual(d.ensure_ftp(ADDR, time.monotonic() + 2, None), "timeout")
            ftp.recv.assert_called_once()
            self.assertEqual(connect.call_count, 2)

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

    def test_first_ready_stops(self):
        with patch.object(
            d.socket, "create_connection", return_value=self.peer(b"220 Hello\r\n")
        ) as conn:
            result = d.select_ftp(ADDR, time.monotonic() + 8)
            self.assertEqual(result["port"], 2121)
            self.assertEqual(result["greeting"], "ready")
            conn.assert_called_once()

    def test_fallback_and_refusal_preserved(self):
        for failure in (
            TimeoutError(),
            ConnectionRefusedError(),
            self.peer(b"421 Busy\r\n"),
        ):
            with patch.object(
                d.socket,
                "create_connection",
                side_effect=[failure, self.peer(b"220 OK\r\n")],
            ):
                r = d.select_ftp(ADDR, time.monotonic() + 8)
                self.assertEqual((r["port"], r["greeting"]), (2120, "ready"))
                self.assertEqual(r["other"]["port"], 2121)
        with (
            patch.object(d.presence, "probe", return_value={"status": "timeout"}),
            patch.object(
                d.socket,
                "create_connection",
                side_effect=[TimeoutError(), ConnectionRefusedError(), TimeoutError()],
            ),
        ):
            r = d.services(ADDR, time.monotonic() + 8)
            self.assertEqual(r["network"], "response")
            self.assertEqual(r["ftp"]["connect"], "refused")
            self.assertEqual(r["ftp"]["other"]["connect"], "timeout")

    def test_cancel_during_first(self):
        cancel = Event()

        def interrupt(*args, **kwargs):
            cancel.set()
            raise TimeoutError()

        with patch.object(d.socket, "create_connection", side_effect=interrupt) as conn:
            self.assertEqual(
                d.ensure_ftp(ADDR, time.monotonic() + 8, cancel), "cancelled"
            )
            conn.assert_called_once()

    def test_installed_command(self):
        import subprocess
        import tempfile

        cli = Path(__file__).resolve().parents[2] / "cli/nero.py"
        with tempfile.TemporaryDirectory() as tmp:

            def call(tool, *args):
                return subprocess.run(
                    [sys.executable, "-IB", tool, *args],
                    cwd=tmp,
                    check=False,
                    input="bad\n",
                    text=True,
                    capture_output=True,
                    timeout=15,
                )

            self.assertEqual(call(cli, "install", "tools").returncode, 0)
            for tool in (cli, "tools/cli/nero.py"):
                result = call(tool, "device", "connect", "-")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(
                    json.loads(result.stdout),
                    {"ok": False, "status": "invalid_address"},
                )
            self.assertEqual(call(cli, "uninstall", "tools").returncode, 0)
            self.assertFalse((Path(tmp) / "tools").exists())

    def test_release_metadata(self):
        from adapters.ps5 import versions

        def body(tag):
            asset = {
                "name": "ftpsrv-ps5.elf", "size": 123,
                "digest": "sha256:" + "a" * 64,
                "browser_download_url": "https://github.com/ps5-payload-dev/ftpsrv/releases/download/" + tag + "/ftpsrv-ps5.elf",
            }
            return json.dumps({"tag_name": tag, "draft": False, "prerelease": False, "assets": [asset]}).encode()

        with patch.object(versions, "HTTPSConnection") as web:
            response = web.return_value.getresponse.return_value
            response.status = 200
            for tag, want in [("v1.2.3", "v1.2.3"), ("v1.2", "v1.2"), ("arbitrary", None), ("v1.2-rc1", None)]:
                response.read.return_value = body(tag)
                self.assertEqual(versions.latest(), want)
            response.read.return_value = b'{"tag_name":"v1.2","draft":false,"prerelease":true}'
            self.assertIsNone(versions.latest())
            response.status = 302
            self.assertIsNone(versions.latest())
            web.return_value.request.side_effect = TimeoutError()
            self.assertIsNone(versions.latest())
            self.assertTrue(web.return_value.close.called)
