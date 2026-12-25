"""Bounded console transports: TCP requests, a small FTP client and redaction.

Every blocking call is bounded by a monotonic deadline and a cancellation
event. Nothing here discovers a device or chooses an address; callers pass a
validated local profile value. Error text never carries the console address.
"""

from __future__ import annotations

import re
import socket
import time

from integration import lifecycle

MAX_LINE = 4096
MAX_REPLY = 16384
_IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def redact(text) -> str:
    """Replace IPv4 literals so messages and logs never carry an address."""
    return _IPV4.sub("<console>", str(text))


class Clock:
    """One request's time budget."""

    def __init__(self, deadline: float, cancel):
        self.deadline = deadline
        self.cancel = cancel

    def check(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise lifecycle.Failure("cancelled")
        if time.monotonic() >= self.deadline:
            raise lifecycle.Failure("timeout")

    def left(self) -> float:
        return max(0.0, self.deadline - time.monotonic())

    def timeout(self, cap: float) -> float:
        self.check()
        return max(0.01, min(cap, self.left()))


def connect_tcp(address, port, deadline, cancel, *, cap=3.0, code="disconnected"):
    clock = Clock(deadline, cancel)
    clock.check()
    timeout = clock.timeout(cap)
    try:
        sock = socket.create_connection((address, port), timeout=timeout)
    except OSError:
        raise lifecycle.Failure(code) from None
    sock.settimeout(timeout)
    return sock, clock


def send_all(sock, data, clock: Clock, *, cap=5.0):
    view = memoryview(data)
    while view:
        clock.check()
        sock.settimeout(clock.timeout(cap))
        try:
            sent = sock.send(view)
        except OSError:
            raise lifecycle.Failure("disconnected") from None
        if not sent:
            raise lifecycle.Failure("disconnected")
        view = view[sent:]


def recv_line(sock, clock: Clock, *, limit=MAX_LINE, cap=4.0, first=b""):
    clock.check()
    data = bytearray(first)
    if len(first.partition(b"\n")[0]) > limit:
        raise lifecycle.Failure("invalid")
    while b"\n" not in data:
        clock.check()
        sock.settimeout(clock.timeout(cap))
        try:
            chunk = sock.recv(4096)
        except TimeoutError:
            raise lifecycle.Failure("timeout") from None
        except OSError:
            raise lifecycle.Failure("disconnected") from None
        if not chunk:
            raise lifecycle.Failure("disconnected")
        data.extend(chunk)
        # TCP may coalesce the entire header and the beginning of RGB data.
        end = data.find(b"\n")
        if (len(data) if end < 0 else end) > limit:
            raise lifecycle.Failure("invalid")
    line, _, rest = data.partition(b"\n")
    return bytes(line), bytes(rest)


def recv_exact(sock, size, clock: Clock, *, first=b"", cap=6.0):
    data = bytearray(first)
    while len(data) < size:
        clock.check()
        sock.settimeout(clock.timeout(cap))
        try:
            chunk = sock.recv(min(1 << 20, size - len(data)))
        except TimeoutError:
            raise lifecycle.Failure("timeout") from None
        except OSError:
            raise lifecycle.Failure("disconnected") from None
        if not chunk:
            raise lifecycle.Failure("disconnected")
        data.extend(chunk)
    if len(data) != size:
        raise lifecycle.Failure("invalid")
    return bytes(data)


class Ftp:
    """Anonymous development FTP on the console. Bounded transfer sizes only."""

    def __init__(self, address, port, deadline, cancel):
        self.sock, self.clock = connect_tcp(address, port, deadline, cancel, cap=4.0)
        self._pending = b""
        try:
            if not self._read_reply().startswith("220 "):
                raise lifecycle.Failure("unconfirmed")
        except Exception:
            self.sock.close()
            raise

    def _read_reply(self):
        # A preliminary 150 releases the data transfer. Do not wait for 226 yet.
        # Multi-line replies begin with "XYZ-" and finish on a line starting
        # with the same code and a space, as ftpsrv's 220 banner does.
        code = None
        for _ in range(32):
            line, self._pending = recv_line(
                self.sock, self.clock, limit=1024, first=self._pending
            )
            if code is None:
                match = re.fullmatch(rb"([1-5][0-9]{2})([ -])[^\r\n]*\r", line)
                if not match:
                    raise lifecycle.Failure("invalid")
                code = match.group(1)
                if match.group(2) == b" ":
                    return line.decode("utf-8", "replace")
            else:
                if not re.fullmatch(rb"[^\r\n\x00]*\r", line):
                    raise lifecycle.Failure("invalid")
                if line.startswith(code + b" "):
                    return line.decode("utf-8", "replace")
        raise lifecycle.Failure("invalid")

    def command(self, line):
        if any(c in line for c in "\r\n\0"):
            raise lifecycle.Failure("invalid")
        send_all(self.sock, (line + "\r\n").encode("ascii"), self.clock)
        reply = self._read_reply()
        return reply

    def _expect(self, line, prefix):
        reply = self.command(line)
        if not reply.startswith(prefix):
            raise lifecycle.Failure("unconfirmed")
        return reply

    def _pasv(self):
        reply = self._expect("PASV", "227")
        found = re.search(r"\((\d+),(\d+),(\d+),(\d+),(\d+),(\d+)\)", reply)
        if not found:
            raise lifecycle.Failure("invalid")
        port = int(found.group(5)) * 256 + int(found.group(6))
        # Data connections reuse the control peer, never a new address.
        host = self.sock.getpeername()[0]
        data, clock = connect_tcp(
            host, port, self.clock.deadline, self.clock.cancel, cap=4.0
        )
        return data, clock

    def login(self):
        self._expect("USER anonymous", "230")

    def cwd(self, path):
        self._expect("CWD " + path, "250")

    def mkd(self, path):
        reply = self.command("MKD " + path)
        if not reply.startswith(("257", "521", "550")):
            raise lifecycle.Failure("unconfirmed")
        return reply[:3]

    def stor(self, remote, data, limit=64 * 1024 * 1024):
        if len(data) > limit:
            raise lifecycle.Failure("invalid")
        self._expect("TYPE I", "200")
        stream, clock = self._pasv()
        try:
            self._expect("STOR " + remote, "150")
            send_all(stream, data, clock, cap=10.0)
        finally:
            stream.close()
        reply = self._read_reply()
        if not reply.startswith("226"):
            raise lifecycle.Failure("unconfirmed")

    def retr(self, remote, limit=64 * 1024 * 1024):
        self._expect("TYPE I", "200")
        stream, clock = self._pasv()
        try:
            reply = self.command("RETR " + remote)
            if not reply.startswith("150"):
                return None
            data = bytearray()
            while True:
                if clock.cancel is not None and clock.cancel.is_set():
                    raise lifecycle.Failure("cancelled")
                if time.monotonic() >= clock.deadline:
                    raise lifecycle.Failure("timeout")
                stream.settimeout(clock.timeout(4.0))
                try:
                    chunk = stream.recv(1 << 20)
                except TimeoutError:
                    raise lifecycle.Failure("timeout") from None
                except OSError:
                    raise lifecycle.Failure("disconnected") from None
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > limit:
                    raise lifecycle.Failure("invalid")
        finally:
            stream.close()
        if not self._read_reply().startswith("226 "):
            raise lifecycle.Failure("unconfirmed")
        return bytes(data)

    def close(self):
        from contextlib import suppress

        with suppress(lifecycle.Failure, OSError):
            self.command("QUIT")
        with suppress(OSError):
            self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def reachable(address, port, deadline, cancel, *, cap=1.2) -> bool:
    """Host reachability from the network stack alone: a SYN-ACK or a RST both
    indicate a network response, not proof of UI or application state."""
    clock = Clock(deadline, cancel)
    try:
        timeout = clock.timeout(cap)
    except lifecycle.Failure:
        return False
    try:
        with socket.create_connection((address, port), timeout=timeout):
            return True
    except ConnectionRefusedError:
        return True
    except OSError:
        return False


def answering(address, port, deadline, cancel, *, cap=1.5) -> bool:
    """Require a complete FTP ready greeting, not just an accepted socket."""
    clock = Clock(deadline, cancel)
    try:
        timeout = clock.timeout(cap)
    except lifecycle.Failure:
        return False
    try:
        sock = socket.create_connection((address, port), timeout=timeout)
    except OSError:
        return False
    try:
        pending = b""
        for index in range(32):
            line, pending = recv_line(sock, clock, limit=512, cap=cap, first=pending)
            if not re.fullmatch(rb"[^\r\n\x00]*\r", line):
                return False
            if line.startswith(b"220 "):
                return True
            if index == 0 and not line.startswith(b"220-"):
                return False
        return False
    except (OSError, lifecycle.Failure):
        return False
    finally:
        sock.close()


def port_open(address, port, deadline, cancel, *, cap=1.2) -> bool:
    """Cheap listening check: the socket accepted. That is NOT proof a service
    answered, and a text protocol needs answering() for that. False is not
    proof the console is off either."""
    clock = Clock(deadline, cancel)
    try:
        timeout = clock.timeout(cap)
    except lifecycle.Failure:
        return False
    try:
        with socket.create_connection((address, port), timeout=timeout):
            return True
    except OSError:
        return False
