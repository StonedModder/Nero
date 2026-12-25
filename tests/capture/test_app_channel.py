"""Offline checks for the app-only channel. No outside connections."""
import unittest
from unittest.mock import Mock

from adapters.frames import Frame
from adapters.ps5 import channel, controls, frames, logs
from integration.lifecycle import Failure


class AppChannelTests(unittest.TestCase):
    def test_session_and_frame(self):
        session = "b" * 16
        self.assertEqual(controls.tap_command(session, 1, "cross"), f"TAP {session} 1 cross")
        for args in [(session, True, "cross"), (session, 1, "other"), ("bad", 1, "up")]:
            with self.assertRaises(ValueError):
                controls.tap_command(*args)
        with self.assertRaises(ValueError):
            channel.AppChannel(None, "z" * 32, None)

    def test_wrong_build(self):
        app = Mock()
        app.info.return_value = {"session": "b" * 16, "build": "a" * 16}
        with self.assertRaises(Failure):
            channel.open_link(app, "c" * 16, "a" * 64, deadline=1, cancel=None)
        app.tap.assert_not_called()

    def test_read_once_and_release(self):
        app = Mock()
        app.info.return_value = {"session": "b" * 16, "build": "a" * 16}
        link, _ = channel.open_link(app, "a" * 16, "c" * 64, deadline=1, cancel=None)
        app.tap.return_value = ({"frame_id": 2}, b"second")
        app.look.return_value = ({"frame_id": 3}, b"third")
        link.tap(link.identity, 1, "up", 1, None)
        self.assertEqual(link.read(link.identity, 1, 1, None), b"second")
        self.assertEqual(link.read(link.identity, 2, 1, None), b"third")
        app.look.assert_called_once()
        link.release(link.identity)
        app.release.assert_called_once()
        with self.assertRaises(ConnectionError):
            link.read(link.identity, 3, 1, None)

    def test_log_bounds(self):
        rows = logs.parse_lines(['{"event":"ready","extra":"drop"}'] * 70)
        self.assertEqual(rows, [{"event": "ready"}] * 64)
        self.assertEqual(logs.ring_events({"ok": True, "events": None}), [])
        events = logs.ring_events({"ok": True, "events": ["start@1", "go@-4", "bad"]})
        self.assertEqual(events, [{"event": "start", "ms": 1}])

    def test_changed_edge_cell(self):
        first = Frame(1, "example", "demo", "2026-01-01T00:00:00Z", 17, 1, bytes(51))
        second = first.annotated(16, 0, 1, 1)
        report = frames.changed_region(first, second)
        self.assertEqual(report["changed_pixels"], 1)
        self.assertEqual(report["cells"][0]["x"], 16)
        with self.assertRaises(ValueError):
            frames.changed_region(first, second, cell=0)
