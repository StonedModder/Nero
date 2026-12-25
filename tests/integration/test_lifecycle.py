"""Real local projects and negative contract cases. No network or console."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from integration.lifecycle import Binding, Lifecycle, Observation
from adapters.local_app import host_session
from host import projects
from integration import lifecycle

CLI = ROOT / "cli/nero.py"
SERVER = ROOT / "mcp/server.py"
PY = [sys.executable, "-IB"]


class ReadOnly:
    """Negative controls, not a console adapter."""
    capabilities = frozenset({"status", "launch"})

    def __init__(self):
        self.binding = Binding("host", "Sample", "a" * 64)
        self.value = Observation(self.binding, "absent")
        self.writes = 0

    def abort(self):
        self.aborted = True

    def observe(self, end, stop):
        return self.value

    def change(self, action, instance, end, stop):
        self.writes += 1


class Contract(unittest.TestCase):
    def setUp(self):
        self.pc = ReadOnly()
        self.session = Lifecycle(self.pc.binding, self.pc)

    def call(self, action, **extra):
        return self.session.request(dict(operation="app", action=action, **extra))

    def test_no_launch_without_stop_and_no_unknown_operations(self):
        self.assertEqual(self.session.actions, ["status"])
        for action in ("install", "launch", "kill", "stop", "restart"):
            self.assertEqual(self.call(action)["error"], "unsupported")
        self.assertEqual(self.pc.writes, 0)

    def test_same_short_hash_different_full_hash(self):
        other = self.pc.binding._replace(sha256="a" * 63 + "b")
        for obj in (other, self.pc.binding._replace(target="ps5"), self.pc.binding._replace(app="Elsewhere")):
            self.pc.value = Observation(obj, "installed")
            self.assertEqual(self.call("status")["error"], "wrong_build")

    def test_foreign_instance_and_unknown_state(self):
        self.pc.value = Observation(self.pc.binding, "running", "foreign")
        self.assertEqual(self.call("status")["error"], "wrong_instance")
        self.pc.value = Observation(self.pc.binding, "queued")
        self.assertEqual(self.call("status")["error"], "unconfirmed")

    def test_write_ack_is_not_a_receipt(self):
        self.pc.capabilities |= {"install"}
        self.session = Lifecycle(self.pc.binding, self.pc)
        self.assertEqual(self.call("install")["error"], "unconfirmed")
        self.assertEqual(self.call("install")["error"], "reconnect_required")
        self.assertEqual(self.pc.writes, 1)
        self.assertTrue(self.pc.aborted)

    def test_validation_and_cancel(self):
        for extra in ({"version": True}, {"timeout_ms": False}, {"timeout_ms": 5001},
                      {"pid": 1}, {"path": "local"}, {"shell": "x"}, {"if_revision": None}):
            self.assertEqual(self.call("status", **extra)["error"], "invalid")
        stop = threading.Event()
        stop.set()
        r = self.session.request(dict(operation="app", action="status"), stop)
        self.assertEqual(r["error"], "cancelled")
        with patch.object(self.pc, "observe", side_effect=RuntimeError("private-data")):
            self.assertEqual(self.call("status"), {"ok": False, "error": "unavailable"})
        self.assertEqual(self.call("status")["error"], "reconnect_required")

    def test_timeout_before_observation(self):
        with patch("integration.lifecycle.time.monotonic", side_effect=[1, 9]):
            self.assertEqual(self.call("status")["error"], "timeout")

    def test_compact_response_only_after_observation(self):
        first = self.call("status")
        short = self.call("status", if_revision=first["revision"])
        self.assertEqual(short, {"ok": True, "unchanged": True})
        self.pc.value = Observation(self.pc.binding, "installed")
        self.assertEqual(self.call("status", if_revision=first["revision"])["state"], "installed")


class Projects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(td.cleanup)
        cls.base = Path(td.name)
        cls.sha = {}
        for name, template in (("Lantern", "menu"), ("Orbit", "2d"), ("Hello", "text")):
            subprocess.run([*PY, CLI, "init", name, "--template", template], cwd=cls.base,
                           check=True, timeout=10, capture_output=True)
            r = subprocess.run([*PY, CLI, "build"], cwd=cls.base / name, text=True,
                               timeout=340, capture_output=True, check=True)
            cls.sha[name] = r.stdout.split()[-1]

    def command(self, name, *actions, sha=None, ok=True, cli=CLI):
        r = subprocess.run([*PY, cli, "app", "--host", "--sha256", sha or self.sha[name], *actions],
                           cwd=self.base / name, capture_output=True, text=True, timeout=15)
        obj = json.loads(r.stdout)
        self.assertEqual((r.returncode, obj["ok"]), (0 if ok else 1, ok), (r.stderr, obj))
        return obj

    def test_real_projects_and_repeatable_stop(self):
        for name in ("Lantern", "Orbit"):
            result = self.command(name, "status", "install", "launch", "launch", "restart", "stop", "stop")
            self.assertEqual((result["target"], result["app"]), ("host", name))
            self.assertEqual(result["states"], ["absent", "installed", "running", "running",
                                                "running", "stopped", "stopped"])
            self.assertFalse((self.base / name / "frame.ppm").exists())
            print(name, result)

    def test_installed_cli_and_short_lived_program(self):
        subprocess.run([*PY, CLI, "install", "tools"], cwd=self.base, check=True,
                       timeout=10, capture_output=True)
        r = self.command("Hello", "install", "launch", "status", cli=self.base / "tools/cli/nero.py")
        self.assertEqual(r["state"], "exited")
        subprocess.run([*PY, CLI, "uninstall", "tools"], cwd=self.base, check=True,
                       timeout=10, capture_output=True)

    def test_pin_source_and_artifact(self):
        self.command("Lantern", "install", sha=self.sha["Orbit"], ok=False)
        self.command("Lantern", "install", sha=self.sha["Lantern"][:16], ok=False)
        for leaf in ("main.c", ".nero/app.bin"):
            f = self.base / "Lantern" / leaf
            old = f.read_bytes()
            try:
                f.write_bytes(old + b"changed")
                self.command("Lantern", "install", "launch", ok=False)
            finally:
                f.write_bytes(old)
        self.assertEqual(self.command("Lantern", "launch", ok=False)["error"], "install_required")
        self.assertEqual(self.command("Lantern", "install", "other", ok=False)["error"], "invalid_sequence")

    def test_lease_owns_only_its_child_and_cleans_up(self):
        def send(s, op):
            return s.request(dict(operation="app", action=op))
        with contextlib.chdir(self.base / "Lantern"), host_session(projects, lifecycle, self.sha["Lantern"]) as a:
            with contextlib.chdir(self.base / "Orbit"), host_session(projects, lifecycle, self.sha["Orbit"]) as b:
                for session in (a, b):
                    self.assertTrue(send(session, "install")["ok"])
                    self.assertEqual(send(session, "launch")["state"], "running")
                first, other = a.provider.child, b.provider.child
                self.assertTrue(send(a, "restart")["ok"])
                self.assertIsNotNone(first.poll())
                self.assertIsNone(other.poll())
                second = a.provider.child
                self.assertIsNot(first, second)
            self.assertIsNotNone(other.poll())
            self.assertIsNone(second.poll())
        self.assertIsNotNone(second.poll())
        self.assertFalse(a.provider.path.exists())

    def test_cancel_after_write_reaps_child(self):
        with contextlib.chdir(self.base / "Lantern"), host_session(projects, lifecycle, self.sha["Lantern"]) as app:
            self.assertTrue(app.sequence(["install"])["ok"])
            original = app.provider.change
            def interrupt(action, instance, end, cancel):
                original(action, instance, end, cancel)
                cancel.set()
            with patch.object(app.provider, "change", side_effect=interrupt):
                self.assertEqual(app.sequence(["launch"])["error"], "cancelled")
            self.assertIsNone(app.provider.child)
            self.assertEqual(app.sequence(["launch"])["error"], "reconnect_required")

    def test_lifetime_expiry_does_not_stop_new_child(self):
        with contextlib.chdir(self.base / "Lantern"), host_session(projects, lifecycle, self.sha["Lantern"]) as app:
            self.assertTrue(app.sequence(["install", "launch"])["ok"])
            first = app.provider.child
            app.provider._expire(first)
            self.assertEqual(app.sequence(["status"])["state"], "stopped")
            self.assertEqual(app.sequence(["launch"])["state"], "running")
            app.provider._expire(first)
            self.assertEqual(app.sequence(["status"])["state"], "running")

    def test_expiry_between_status_and_stop(self):
        for requested in ("stop", "restart"):
            with self.subTest(requested=requested), contextlib.chdir(self.base / "Lantern"), \
                    host_session(projects, lifecycle, self.sha["Lantern"]) as app:
                self.assertEqual(app.sequence(["install", "launch"])["state"], "running")
                adapter = app.provider
                first, original = adapter.child, adapter.change

                def expire_before_stop(action, instance, end, cancel):
                    if action == "stop":
                        adapter._expire(first)
                    return original(action, instance, end, cancel)

                with patch.object(adapter, "change", side_effect=expire_before_stop):
                    result = app.sequence([requested])
                self.assertTrue(result["ok"], result)
                self.assertIsNotNone(first.poll())
                if requested == "stop":
                    self.assertEqual(result["state"], "stopped")
                    self.assertEqual(app.sequence(["launch"])["state"], "running")
                self.assertIsNot(adapter.child, first)
                adapter._expire(first)
                self.assertEqual(app.sequence(["status", "stop"])["states"], ["running", "stopped"])

    def test_real_stdio_roundtrip(self):
        proc = subprocess.Popen([*PY, SERVER, "--host-project-sha256", self.sha["Orbit"]],
                                cwd=self.base / "Orbit", stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        replies = queue.Queue()
        def read():
            for line in proc.stdout:
                replies.put(json.loads(line))
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        def call(n, method, **params):
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if n:
                msg["id"] = n
            print(json.dumps(msg), file=proc.stdin, flush=True)
            if n:
                reply = replies.get(timeout=10)
                self.assertEqual(reply["id"], n)
                return reply["result"]
        def tool(n, action, **args):
            result = call(n, "tools/call", name="app", arguments=dict(action=action, **args))
            return json.loads(result["content"][0]["text"])
        try:
            call(1, "initialize", protocolVersion="2025-06-18")
            call(None, "notifications/initialized")
            self.assertEqual([t["name"] for t in call(2, "tools/list")["tools"]], ["app"])
            before = tool(3, "status")
            self.assertEqual(tool(4, "install")["state"], "installed")
            self.assertEqual(tool(5, "launch", if_revision=before["revision"])["error"], "stale_revision")
            self.assertEqual(tool(6, "launch", app="Lantern")["error"], "invalid")
            running = tool(7, "launch")
            self.assertEqual(running["state"], "running")
            compact = tool(8, "status", if_revision=running["revision"])
            self.assertIs(compact["unchanged"], True)
            sizes = [len(json.dumps(t, separators=(",", ":")).encode()) for t in (running, compact)]
            print("Orbit full and unchanged UTF-8 bytes:", sizes)
            self.assertLess(sizes[1], sizes[0])
            self.assertNotEqual(tool(9, "restart")["revision"], running["revision"])
            self.assertEqual(tool(10, "stop")["state"], "stopped")
            self.assertEqual(tool(11, "launch")["state"], "running")
            proc.stdin.close()
            self.assertEqual(proc.wait(timeout=8), 0)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
            reader.join(timeout=3)
            for stream in (proc.stdout, proc.stdin, proc.stderr):
                stream.close()


if __name__ == "__main__":
    unittest.main()
