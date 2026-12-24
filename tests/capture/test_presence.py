import json
from pathlib import Path
import sys
import socket
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from adapters.presence import probe


def local_ip(*octets):
    return ".".join(map(str, octets))


ADDRESS = local_ip(10, 22, 12, 34)
PEER = (ADDRESS, 9302)
REQUEST = b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n"
READY = b"HTTP/1.1 200 Ok\nhost-type:PS5\nhost-id:private-id\nhost-name:private-name\n"


class PresenceTests(unittest.TestCase):
    def setUp(self):
        replacement = patch("adapters.presence.socket.socket")
        self.factory = replacement.start()
        self.addCleanup(replacement.stop)
        self.sock = self.factory.return_value.__enter__.return_value
        self.sock.send.return_value = len(REQUEST)
        self.sock.recvfrom.return_value = READY, PEER

    def test_one_directed_request_redacted_result(self):
        result = probe(ADDRESS)
        self.assertEqual(json.loads(json.dumps(result)), {"ok": True, "status": "ready"})
        self.factory.assert_called_once_with(socket.AF_INET, socket.SOCK_DGRAM)
        self.assertEqual(self.sock.method_calls, [
            call.settimeout(2), call.connect(PEER), call.send(REQUEST), call.recvfrom(4097)
        ])
        self.factory.return_value.__exit__.assert_called_once()

    def test_standby_with_crlf(self):
        reply = b"HTTP/1.1 620 Server Standby\r\nHost-Type: PS5\r\nHost-Id: fixture\r\n\r\n"
        for target in (local_ip(10, 0, 0, 1), local_ip(172, 16, 0, 1),
                       local_ip(172, 31, 255, 254), local_ip(192, 168, 0, 1)):
            with self.subTest(target=target):
                self.sock.recvfrom.return_value = reply, (target, 9302)
                self.assertEqual(probe(target, 0.5), {"ok": True, "status": "standby"})
                self.sock.settimeout.assert_called_with(0.5)
                self.sock.connect.assert_called_with((target, 9302))

    def test_invalid_inputs_never_open_socket(self):
        for address in (None, 123, ADDRESS.encode(), "", "localhost", "10.1", ADDRESS + "/24",
                        ADDRESS + ":9302", "::ffff:" + ADDRESS, "127.0.0.1", "0.0.0.0",
                        "169.254.1.1", "192.0.2.1", "172.15.1.1", "172.32.1.1", "8.8.8.8",
                        "224.0.0.1", "255.255.255.255", local_ip(10, 1, 1, 255), local_ip(10, 22, 12, 0)):
            with self.subTest(address=address):
                self.assertEqual(probe(address), {"ok": False, "status": "invalid_address"})
        for timeout in (None, True, "2", 0, -1, 31, float("nan"), float("inf")):
            self.assertEqual(probe(ADDRESS, timeout), {"ok": False, "status": "invalid_timeout"})
        self.factory.assert_not_called()

    def test_wrong_peer(self):
        for peer in ((ADDRESS, 9303), (local_ip(10, 22, 12, 35), 9302)):
            self.sock.recvfrom.return_value = READY, peer
            self.assertEqual(probe(ADDRESS), {"ok": False, "status": "invalid_reply"})

    def test_invalid_replies(self):
        for packet in (
            b"", b"HTTP/1.1 200 Ok\n", READY.replace(b"PS5", b"PS4"),
            READY.replace(b"host-type", b"other"), READY.replace(b"host-id", b"other"),
            READY.replace(b"private-id", b" \t"), READY.replace(b"200 Ok", b"200 Ok extra"),
            READY.replace(b"200 Ok", b"620 Ok"), READY.replace(b"200", b"404"),
            READY.replace(b"host-id", b"\nhost-id"), READY + b"HOST-ID:other",
            READY + b"host-type:PS4", READY + b"bad", READY + b"x:\xff",
            READY + b"x:\0", READY + b"x:" + b"a" * 4096,
        ):
            with self.subTest(packet=packet[:80]):
                self.sock.recvfrom.return_value = packet, PEER
                self.assertEqual(probe(ADDRESS), {"ok": False, "status": "invalid_reply"})

    def test_timeout_no_retry(self):
        self.sock.recvfrom.side_effect = socket.timeout(ADDRESS)
        self.assertEqual(probe(ADDRESS), {"ok": False, "status": "timeout"})
        self.sock.send.assert_called_once_with(REQUEST)
        self.sock.recvfrom.assert_called_once()
        self.factory.return_value.__exit__.assert_called_once()

    def test_network_error_redacted(self):
        self.sock.connect.side_effect = OSError(ADDRESS)
        self.assertEqual(probe(ADDRESS), {"ok": False, "status": "network_error"})
        self.sock.send.assert_not_called()

    def test_short_send_no_retry(self):
        self.sock.send.return_value = 1
        self.assertEqual(probe(ADDRESS), {"ok": False, "status": "network_error"})
        self.sock.send.assert_called_once_with(REQUEST)
        self.sock.recvfrom.assert_not_called()