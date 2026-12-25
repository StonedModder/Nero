import io
import json
import time
import unittest
from unittest.mock import Mock

from PIL import Image

from adapters.ps5 import transport
from integration.lifecycle import Failure


class Wire(unittest.TestCase):
    def read(self, *chunks):
        sock = Mock()
        sock.recv.side_effect = chunks
        return transport.recv_line(
            sock, transport.Clock(time.monotonic() + 1, None), limit=8
        )

    def test_pixels_in_header_packet(self):
        body = bytes(range(256)) * 12
        self.assertEqual(self.read(b"{", b"}\n" + body), (b"{}", body))

    def test_ftp_greeting(self):
        from unittest.mock import patch

        for reply, expected in [
            (b"220 Ready\r\n", True),
            (b"421 Busy\r\n", False),
            (b"", False),
            (b"220-later\r\n", False),
            (b"220-Welcome\r\n220-Version: v0.23\r\n220 Service is ready\r\n", True),
            (b"220-Welcome\r\n220 Version: v0.23\r\n", True),
            (b"220-Welcome\r\n421 Busy\r\n", False),
        ]:
            sock = Mock()
            sock.recv.return_value = reply
            with patch.object(transport.socket, "create_connection", return_value=sock):
                self.assertEqual(
                    transport.answering("fixture", 2120, time.monotonic() + 1, None),
                    expected,
                )
                sock.close.assert_called_once()

    def client(self, *chunks):
        from unittest.mock import patch

        sock = Mock()
        sock.recv.side_effect = chunks
        sock.send.side_effect = len
        with patch.object(transport.socket, "create_connection", return_value=sock):
            return transport.Ftp("fixture", 2120, time.monotonic() + 1, None)

    def test_preliminary_then_complete(self):
        for parts in [
            (b"150 Opening\r\n", b"226 Complete\r\n"),
            (b"150 Opening\r\n226 Complete\r\n",),
            (b"150 Opening\r\n22", b"6 Complete\r\n"),
        ]:
            ftp = self.client(b"220 Ready\r\n", *parts)
            self.assertTrue(ftp.command("RETR photo").startswith("150 "))
            self.assertTrue(ftp._read_reply().startswith("226 "))

    def test_file_transfer_order_and_terminal_code(self):
        for action in ("retr", "stor"):
            for code in (b"226", b"426"):
                ftp = self.client(
                    b"220 Ready\r\n200 Binary\r\n150 Opening\r\n" + code + b" End\r\n"
                )
                data = Mock()
                data.recv.side_effect = [b"sample", b""]
                data.send.side_effect = len
                ftp._pasv = Mock(return_value=(data, ftp.clock))

                def transfer(ftp=ftp, action=action):
                    return (
                        ftp.retr("photo")
                        if action == "retr"
                        else ftp.stor("photo", b"sample")
                    )

                if code == b"426":
                    with self.assertRaises(Failure):
                        transfer()
                else:
                    self.assertEqual(
                        transfer(), b"sample" if action == "retr" else None
                    )
                data.close.assert_called_once()

    def test_multiline_greeting(self):
        banner = b"220-Welcome to ftpsrv.elf running on pid 1\r\n220-Version: v0.23\r\n220 Service is ready\r\n"
        for chunks in [(banner,), (b"220-Welcome\r\n", b"220-Version: v0.23\r\n", b"220 Service is ready\r\n"), (b"220-Welcome\r\n220-Ver", b"sion: v0.23\r\n220 Service is ready\r\n")]:
            ftp = self.client(*chunks)
            self.assertTrue(ftp._pending == b"")
        with self.assertRaises(Failure):
            self.client(b"220-Welcome\r\n220 Missing CR\n")

    def test_refuse_bad_banner_or_buffered_overflow(self):
        for reply in (b"421 Busy\r\n", b"220 Fake\n", b"2200 Bad\r\n"):
            with self.assertRaises(Failure):
                self.client(reply)
        ftp = self.client(b"220 Hello\r\n150 " + b"a" * 1024 + b"\r\n")
        with self.assertRaises(Failure):
            ftp._read_reply()

    def test_only_header_has_limit(self):
        self.assertEqual(self.read(b"12345678\nmore"), (b"12345678", b"more"))
        with self.assertRaises(Failure):
            self.read(b"123456789\n")
        with self.assertRaises(Failure):
            self.read(b"123456789")


DIR = "/user/av_contents/photo/NPXS40087/NPXS40087/102/"
A = DIR + "20261225_000000_00000001.png"
B = DIR + "20261225_000000_00000002.png"
C = DIR + "20261225_000000_00000003.png"


def picture(point=None, fmt="PNG"):
    im = Image.new("RGB", (1280, 720), "navy")
    if point:
        im.putpixel(point, (255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


class Screen(unittest.TestCase):
    def setUp(self):
        from adapters.ps5 import screenshot as shot

        self.shot = shot
        self.raw = picture()
        self.g = Mock(spec=["index", "read"])
        self.trigger = Mock(return_value=True)
        self.before = {A: len(self.raw)}
        self.after = {**self.before, B: len(self.raw)}
        self.g.read.return_value = self.raw

    def capture(self, *steps):
        self.g.index.side_effect = steps
        return self.shot.capture(self.g, self.trigger, timeout=1, pause=0.001)

    def test_old_ignored_and_one_trigger(self):
        f = self.capture(self.before, self.before, self.after, self.after, self.after)
        self.trigger.assert_called_once_with()
        self.g.read.assert_called_once_with(B)
        self.assertEqual(f.original, self.raw)
        self.assertEqual(f.summary["source"], "ps5-screen")
        self.assertEqual(f.summary["view"], "preview")
        self.assertLess(len(json.dumps(f.summary)), 380)
        self.assertNotIn("NPXS", json.dumps(f.summary))
        self.assertEqual(Image.open(io.BytesIO(f.preview)).size, (640, 360))

    def test_ambiguous_no_download(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.capture(self.before, {**self.after, C: 10})
        self.g.read.assert_not_called()

    def test_unacknowledged_no_retry(self):
        self.trigger.return_value = False
        with self.assertRaisesRegex(ValueError, "trigger"):
            self.capture(self.before)
        self.trigger.assert_called_once_with()

    def test_wrong_length(self):
        self.g.read.return_value = self.raw[:-10]
        with self.assertRaises(ValueError):
            self.capture(self.before, self.after, self.after, self.after)

    def test_no_new_picture(self):
        self.g.index.return_value = self.before
        with self.assertRaises(TimeoutError):
            self.shot.capture(self.g, self.trigger, timeout=0.02, pause=0.003)
        self.g.read.assert_not_called()

    def test_reject_unsafe(self):
        for name in [
            A + ".dat",
            A + "\r\nDELE x",
            DIR + "../" + A.split("/")[-1],
            "/elsewhere.jpg",
            A + ".jpg",
        ]:
            self.assertFalse(self.shot.allowed(name))
        with self.assertRaises(ValueError):
            self.shot.describe(b"not-a-picture")

    def test_no_duplicate_preview_and_small_change(self):
        prior = self.shot.describe(self.raw)
        same = self.shot.describe(self.raw, prior)
        self.assertIsNone(same.preview)
        self.assertEqual(same.summary["changed"], False)
        diff = self.shot.describe(picture((1279, 719)), prior)
        self.assertEqual(diff.summary["view"], "crop")
        self.assertEqual(diff.summary["box"], [1279, 719, 1280, 720])
        self.assertLess(len(diff.preview), len(prior.preview))

    def test_read_only_ftp(self):
        ftp = Mock(spec=["retrlines", "retrbinary"])

        def listing(cmd, accept):
            prefix = cmd.removeprefix("MLSD ") + "/"
            name = B.removeprefix(prefix).split("/")[0]
            if prefix + name == B:
                accept("type=file;size=" + str(len(self.raw)) + "; " + name)
                accept("type=file;size=3; " + name + ".dat")
            else:
                accept("type=dir; " + name)
                accept("type=dir; ..")
            return "226 complete"

        ftp.retrlines.side_effect = listing
        ftp.retrbinary.side_effect = lambda cmd, put: (put(self.raw), "226 complete")[1]
        gallery = self.shot.Gallery(ftp)
        self.assertEqual(gallery.index(), {B: len(self.raw)})
        self.assertEqual(gallery.read(B), self.raw)
        self.assertEqual(ftp.retrbinary.call_args.args[0], "RETR " + B)
        with self.assertRaises(ValueError):
            gallery.read("/elsewhere.jpg")

    def test_error_before_trigger(self):
        self.g.index.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.shot.capture(self.g, self.trigger)
        self.trigger.assert_not_called()
