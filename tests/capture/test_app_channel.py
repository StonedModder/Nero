"""Offline checks for the app-only channel. No outside connections."""
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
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

    def test_open_title_link_requires_exact_running_export(self):
        app = Mock()
        artifact = 'c' * 64
        info = dict(app='TEST12345', build=artifact[:16], session='b' * 16, artifact=artifact)
        app.info.return_value = info
        link, _ = channel.open_link(app, info['build'], artifact, deadline=1,
                                    cancel=None, app=info['app'])
        self.assertEqual(link.identity.app, info['app'])
        self.assertTrue(link.active(link.identity, 1, None))
        for changed in (dict(app='TEST54321'), dict(artifact=artifact[:16] + 'a' * 48),
                        dict(artifact=None), dict(app=None)):
            app.info.return_value = {**info, **changed}
            self.assertFalse(link.active(link.identity, 1, None))
            with self.assertRaises(Failure):
                channel.open_link(app, info['build'], artifact, deadline=1,
                                  cancel=None, app=info['app'])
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

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDL socket fixture")
    def test_peer_release_and_complete_event_pages(self):
        root = Path(__file__).resolve().parents[2]
        harness = r"""
#define NERO_NET 1
#define main demo_main
#include "demo/prospero.c"
#undef main
#include <assert.h>

static int begin(void) {
    int ends[2];
    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, ends) == 0);
    net.fd = ends[0];
    assert(fcntl(net.fd, F_SETFL, O_NONBLOCK) == 0);
    net.taken = 100;
    net.frame = 19;
    net_pad("0123456789abcdef 00000013 ff0f00c864637fff07d0", 100);
    assert(net.hold_ms == 2000 && app.pad.hold_ms && app.input_active);
    return ends[1];
}

int main(void) {
    nero_init(&app, NULL);
    strcpy(channel.session, "0123456789abcdef");
    int peer = begin();
    net_service(101);
    assert(app.input_active && net.hold_ms);
    close(peer);
    net_service(102);
    assert(!app.input_active && !app.pad.hold_ms && !net.hold_ms && net.fd < 0);
    assert(!net.frame);
    peer = begin();
    net_service(2100);
    assert(!app.input_active && !net.hold_ms && net.want && !net.frame);
    close(peer);
    net_reset_connection();
    net.frame = 20;
    net.taken = 3000;
    net_tap("0123456789abcdef 20 up", 3001);
    assert(net.want && !net.frame);
    net_event_at = net_event_count = 0;
    for (unsigned i = 0; i < 48; ++i) net_note(10000 + i, "heartbeat");
    char cursor[16];
    while (fgets(cursor, sizeof cursor, stdin)) {
        net_logs(cursor);
        assert(net.out_len && net.out_len < 700);
        assert(fwrite(channel.packet, 1, net.out_len, stdout) == net.out_len);
        fflush(stdout);
    }
    return 0;
}
"""
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "sdl2"], text=True)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "app-release"
            subprocess.run(
                ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", root,
                 '-DNERO_BUILD="0123456789abcdef"', root / "native/nero.c",
                 "-x", "c", "-", "-o", exe, *shlex.split(flags)],
                input=harness, text=True, cwd=tmp, check=True, timeout=60,
            )
            def page(cursor):
                data = subprocess.check_output([exe], cwd=tmp, timeout=10, input=f"{cursor}\n", text=True)
                return json.loads(data)

            first = page(0)
            second = page(first["cursor"])
            self.assertEqual(first["events"] + second["events"],
                             [f"heartbeat@{10000 + i}" for i in range(48)])
            self.assertEqual(first["cursor"], len(first["events"]))
            self.assertEqual(second["cursor"], 48)
            self.assertEqual(page(48)["events"], [])
