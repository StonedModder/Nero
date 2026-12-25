"""Offline tests for ShadowMount launch evidence and exact-title app control."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adapters.ps5 import apps

# Synthetic address for mocked connections only.
FIXTURE = ".".join(map(str, (10, 0, 0, 2)))

TITLE = "PPSA12849"


class Response:
    def __init__(self, body, status=200):
        self.body = body
        self.status = status

    def read(self, limit):
        return self.body[:limit]


class Connection:
    def __init__(self, response):
        self.response = response
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        self.request_data = (method, path, body, headers)

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class Apps(unittest.TestCase):
    def test_shadowmount_log_parses_and_bounds(self):
        response = Response(json.dumps({"status": 0, "content": "[GAME] started: PPSA12849 pid=1 app_id=0x12345678\n", "file_size": 59, "returned_bytes": 59, "truncated": False}).encode())
        conn = Connection(response)
        with patch.object(apps.http.client, "HTTPConnection", return_value=conn):
            result = apps.shadowmount_log(FIXTURE)
        self.assertTrue(result["ok"])
        self.assertEqual(result["total_bytes"], 59)
        self.assertEqual(conn.request_data[0], "POST")
        self.assertTrue(conn.closed)
        bad = Response(b"{}", 404)
        with patch.object(apps.http.client, "HTTPConnection", return_value=Connection(bad)):
            self.assertFalse(apps.shadowmount_log(FIXTURE)["ok"])
        rejected = Response(b'{"status":1,"content":"","file_size":0}')
        with patch.object(apps.http.client, "HTTPConnection", return_value=Connection(rejected)):
            self.assertFalse(apps.shadowmount_log(FIXTURE)["ok"])

    def test_appctl_status_parse(self):
        with patch.object(apps, "appctl_command", return_value={"ok": True, "reply": "OK none"}):
            self.assertEqual(apps.appctl_status(FIXTURE), {"ok": True, "running": False})
        with patch.object(apps, "appctl_command", return_value={"ok": True, "reply": "OK app_id=0x12345678 title=PPSA12849"}):
            self.assertEqual(apps.appctl_status(FIXTURE),
                             {"ok": True, "running": True, "app_id": "0x12345678", "title": TITLE})
        with patch.object(apps, "appctl_command", return_value={"ok": True, "reply": "garbage"}):
            self.assertEqual(apps.appctl_status(FIXTURE)["error"], "appctl_reply")

    def test_verify_launch_shadowmount_and_running(self):
        baseline = {"ok": True, "content": "[GAME] started: PPSA00001 pid=1 app_id=0x11111111\n", "total_bytes": 50}
        later = {"ok": True, "content": baseline["content"] + "[12:34:56]   [GAME] started: PPSA12849 pid=77 app_id=0x12345678\n", "total_bytes": 110}
        status = {"ok": True, "running": True, "app_id": "0x12345678", "title": TITLE}
        with patch.object(apps, "shadowmount_log", side_effect=[baseline, later]), \
             patch.object(apps, "appctl_status", return_value=status):
            result = apps.verify_launch(FIXTURE, TITLE, timeout=1, poll=0.1)
        self.assertEqual(result["state"], "started")
        self.assertEqual(result["pid"], 77)
        self.assertEqual(result["app_id"], "0x12345678")
        self.assertTrue(result["running"])
        self.assertEqual(result["evidence"], "shadowmount")

    def test_verify_launch_reports_exit(self):
        baseline = {"ok": True, "content": "", "total_bytes": 0}
        later = {"ok": True, "content": "[GAME] started: PPSA12849 pid=9 app_id=0xABCDEF01\n[12:34:57]   [GAME] finalizing stopped application: PPSA12849 pid=9\n", "total_bytes": 110}
        with patch.object(apps, "shadowmount_log", side_effect=[baseline, later]), \
             patch.object(apps, "appctl_status", return_value={"ok": True, "running": False}):
            result = apps.verify_launch(FIXTURE, TITLE, timeout=1, poll=0.1)
        self.assertTrue(result["exit_observed"])
        self.assertFalse(result["running"])

    def test_verify_launch_appctl_fallback(self):
        with patch.object(apps, "shadowmount_log", return_value={"ok": False, "error": "shadowmount_unavailable"}), \
             patch.object(apps, "appctl_status", side_effect=[{"ok": True, "running": False}, {"ok": True, "running": True, "title": TITLE, "app_id": "0x12345678"}]):
            result = apps.verify_launch(FIXTURE, TITLE, timeout=1, poll=0.1)
        self.assertEqual(result["state"], "started")
        self.assertEqual(result["evidence"], "appctl")

    def test_verify_launch_timeout(self):
        with patch.object(apps, "shadowmount_log", return_value={"ok": True, "content": "", "total_bytes": 0}), \
             patch.object(apps, "appctl_status", return_value={"ok": True, "running": False}):
            result = apps.verify_launch(FIXTURE, TITLE, timeout=0.3, poll=0.1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["state"], "not_observed")

    def test_kill_verifies_gone(self):
        statuses = [
            {"ok": True, "running": True, "title": TITLE, "app_id": "0x12345678"},
            {"ok": True, "running": True, "title": TITLE, "app_id": "0x12345678"},
            {"ok": True, "running": False},
        ]
        with patch.object(apps, "appctl_status", side_effect=statuses), \
             patch.object(apps, "appctl_command", return_value={"ok": True, "reply": "OK requested app_id=0x12345678 title=PPSA12849 source=lncutl"}) as command:
            result = apps.kill_app(FIXTURE, TITLE, timeout=1, poll=0.1)
        self.assertEqual(result["state"], "closed")
        self.assertTrue(result["verified"])
        command.assert_called_once_with(FIXTURE, "kill " + TITLE, 1)

    def test_kill_refuses_mismatch_and_no_app(self):
        mismatch = {"ok": False, "error": "title_mismatch", "reply": "ERR title_mismatch expected=PPSA12849 actual=PPSA00001"}
        with patch.object(apps, "appctl_status", return_value={"ok": True, "running": True, "title": TITLE}), \
             patch.object(apps, "appctl_command", return_value=mismatch):
            self.assertEqual(apps.kill_app(FIXTURE, TITLE)["state"], "title_mismatch")
        with patch.object(apps, "appctl_status", return_value={"ok": True, "running": False}):
            self.assertEqual(apps.kill_app(FIXTURE, TITLE)["state"], "no_app")

    def test_kill_unconfirmed_keeps_warning(self):
        still = {"ok": True, "running": True, "title": TITLE, "app_id": "0x12345678"}
        with patch.object(apps, "appctl_status", return_value=still), \
             patch.object(apps, "appctl_command", return_value={"ok": True, "reply": "OK requested app_id=0x12345678 title=PPSA12849 source=lncutl"}):
            result = apps.kill_app(FIXTURE, TITLE, timeout=0.3, poll=0.1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["state"], "unconfirmed")

    def test_ensure_appctl_loads_cached_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nero-appctl.elf"
            path.write_bytes(b"\x7fELF payload")
            sock = type("S", (), {"close": lambda self: None})()
            with patch.object(apps, "appctl_status", side_effect=[{"ok": False}, {"ok": True, "running": False}]), \
                 patch.object(apps.transport, "connect_tcp", return_value=(sock, object())), \
                 patch.object(apps.transport, "send_all") as send:
                result = apps.ensure_appctl(FIXTURE, timeout=1, payload=path)
            self.assertEqual(result, {"ok": True, "state": "ready", "action": "loaded"})
            send.assert_called_once()

    def test_invalid_title_rejected(self):
        self.assertFalse(apps.kill_app(FIXTURE, "ppsa12849")["ok"])
        self.assertFalse(apps.verify_launch(FIXTURE, "bad")["ok"])


if __name__ == "__main__":
    unittest.main()
