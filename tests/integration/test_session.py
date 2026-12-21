"""Negative and positive controls for the Star Trail app protocol."""

from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest import TestCase, mock
from hashlib import sha256
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "mcp")]
import core  # noqa: E402
from integration import session as s  # noqa: E402
from integration.pilot import Pilot, open_app  # noqa: E402
from integration.picture import png  # noqa: E402

ID = s.Identity("host", "Nero.StarTrail", "f" * 16, "a" * 16, "b" * 64)
PIX = b"\x15\x18\x1f" * (480 * 270)


def raw(**changes):
    header = dict(
        version=1,
        source="host",
        session=ID.session,
        build=ID.build,
        width=480,
        height=270,
        format="RGB24",
        scene="menu",
        captured_ms=time.time_ns() // 1000000,
        beat=1,
        frame_id=1,
        counter=0,
        background=0,
        stars=0,
        fps=60,
    )
    header.update(changes)
    return json.dumps(header).encode() + b"\n" + PIX


def decode(data):
    return s.decode(data, source="host", build=ID.build, session=ID.session)


class Link:
    def __init__(self):
        self.focus = True
        self.data = raw()
        self.taps = []
        self.releases = 0

    def active(self, *args):
        return self.focus

    def read(self, *args):
        return self.data

    def tap(self, identity, frame_id, button, deadline, cancel):
        self.taps.append((frame_id, button))

    def release(self, *args):
        self.releases += 1


class Pictures(TestCase):
    def test_invalid(self):
        data = raw()
        for item in (
            data[:-1],
            data + b"x",
            data.replace(b"{", b'{"beat":1,'),
            b"[" * 500 + b"\n" + PIX,
            raw(source="app"),
            raw(session="0" * 16),
            raw(build="0" * 16),
            raw(beat=True),
            raw(captured_ms=0),
            raw(stars=4),
            raw(height=271),
            raw(extra=1),
            raw(scene="home"),
            raw(format="RGBA"),
        ):
            with self.assertRaises(ValueError):
                decode(item)

    def test_small_reply(self):
        sample = decode(raw())
        self.assertEqual(sample.frame.sha256, sha256(sample.frame.to_ppm()).hexdigest())
        self.assertLess(len(json.dumps(sample.compact())), 350)
        self.assertTrue(png(sample.frame).startswith(b"\x89PNG"))

    def test_build_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            inputs = {name: s.digest(ROOT / name) for name in s.INPUTS}
            key = sha256(
                json.dumps([inputs, {}, "compiler"], sort_keys=True).encode()
            ).hexdigest()[:16]
            file = folder / "nero.elf"
            file.write_bytes(b"test only " + key.encode())
            expected = s.digest(file)
            rec = dict(
                target="x86_64-sie-ps5",
                sha256=expected,
                sources=inputs,
                compiler="compiler",
                libraries={},
                build=key,
            )

            def save():
                (folder / "build.json").write_text(json.dumps(rec), encoding="utf8")

            save()
            self.assertEqual(s.verify_build(ROOT, folder, expected), key)
            with self.assertRaises(ValueError):
                s.verify_build(ROOT, folder, "a" * 64)
            rec["sources"]["native/nero.c"] = "0" * 64
            save()
            with self.assertRaises(ValueError):
                s.verify_build(ROOT, folder, expected)
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "contents"):
                s.verify_build(ROOT, folder, expected)

    def test_unavailable(self):
        with self.assertRaisesRegex(RuntimeError, "No paired"):
            with open_app(None, ROOT, ID.artifact, threading.Event()):
                self.fail()

    def test_wrong_launch(self):
        closed = []

        class Provider:
            @contextmanager
            def lease(self, *args):
                try:
                    yield replace(ID, source="app", artifact="c" * 64), Link()
                finally:
                    closed.append(True)

        with (
            mock.patch("integration.pilot.verify_build", return_value=ID.build),
            self.assertRaises(PermissionError),
        ):
            with open_app(Provider(), ROOT, ID.artifact, threading.Event()):
                self.fail()
        self.assertEqual(closed, [True])


class Events(TestCase):
    def setUp(self):
        self.link = Link()
        self.s = s.Session(self.link, ID, test_host=True)
        core.bind(self.s)
        self.addCleanup(core.disconnect)

    def call(self, op, **values):
        return core.dispatch(dict(operation=op, version=1, **values))

    def first(self):
        result = self.call("capture")
        self.assertTrue(result["ok"], result)
        return self.s.latest.captured_ms

    def test_lock_source_and_focus(self):
        with self.assertRaises(ValueError):
            s.Session(self.link, ID)
        with self.assertRaises(ValueError):
            s.Session(self.link, replace(ID, app="Other"), test_host=True)
        self.first()
        self.link.focus = False
        self.assertEqual(self.call("input", button="cross")["error"], "disconnected")
        self.assertFalse(self.link.taps)
        self.assertFalse(self.s.paired)

    def test_requires_picture(self):
        self.assertEqual(self.call("input", button="right")["error"], "stale_frame")
        self.assertFalse(self.link.taps)

    def test_one_tap_only(self):
        self.first()
        self.assertTrue(self.call("input", button="left")["ok"])
        self.assertFalse(self.call("input", button="right")["ok"])
        self.assertEqual(self.link.taps, [(1, "left")])
        self.assertTrue(self.link.releases)

    def test_outdated(self):
        self.link.data = raw(captured_ms=time.time_ns() // 1000000 - 5000)
        self.assertEqual(self.call("capture")["error"], "stale_frame")

    def test_future(self):
        self.link.data = raw(captured_ms=time.time_ns() // 1000000 + 60000)
        self.assertEqual(self.call("capture")["error"], "stale_frame")

    def test_same_beat(self):
        stamp = self.first()
        self.link.data = raw(frame_id=2, captured_ms=stamp + 1)
        self.assertEqual(self.call("capture")["error"], "stale_frame")

    def test_old_id(self):
        stamp = self.first()
        self.link.data = raw(beat=2, captured_ms=stamp + 1)
        self.assertEqual(self.call("capture")["error"], "stale_frame")

    def test_switch(self):
        self.first()
        self.link.data = raw(session="f" * 16)
        self.assertEqual(self.call("capture")["error"], "stale_frame")
        self.assertTrue(self.link.releases)

    def test_pause_scope(self):
        self.assertFalse(self.call("input", button="home")["ok"])
        self.assertFalse(self.call("input", button="left", scope="system")["ok"])
        self.assertFalse(self.link.taps)

    def test_cancelled(self):
        pilot = Pilot(self.s, core.dispatch)
        pilot.step()
        pilot.stop()
        with self.assertRaises(InterruptedError):
            pilot.step("cross")
        self.assertFalse(self.link.taps)

    def test_new_picture(self):
        pilot = Pilot(self.s, core.dispatch)
        stamp = pilot.step().captured_ms
        self.link.data = raw(frame_id=2, beat=2, captured_ms=stamp + 1)
        self.assertEqual(pilot.step("right").frame.frame_id, 2)
        self.assertEqual(self.call("logs", cursor=1)["entries"], ["input", "capture"])

    def test_read_failure_closes(self):
        self.link.read = mock.Mock(side_effect=OSError("failed"))
        self.assertEqual(self.call("capture")["error"], "disconnected")
        self.assertFalse(self.s.paired)
