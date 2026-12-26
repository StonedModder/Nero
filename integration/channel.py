"""Private app pipe framing shared by the PC app and paired launch facility.

The launcher supplies the process and the expected build, not an MCP argument.
HostChannel accepts only host pictures. The paired launcher pins the app source.
"""

import json
import os
import select
import stat
import threading
import time

from integration.pad import Pad
from integration.session import BUTTONS, DEMO_APP, Identity, SIZE, decode, tag, unique


class _PipeChannel:
    def __init__(self, process, build, artifact, source, deadline, cancel, *, app=DEMO_APP):
        if not hasattr(select, "poll") or not tag(build) or source not in ("app", "host"):
            raise ValueError("Need POSIX pipes and a known build")
        self.child = process
        self._closed = threading.Event()
        self._write = threading.Lock()
        self._pending = None
        self.last = None
        self.raw = None
        self._reader = process.stdout.fileno()
        self._writer = process.stdin.fileno()
        ends = (self._reader, self._writer)
        stats = [os.fstat(fd) for fd in ends]
        if (len({(s.st_dev, s.st_ino) for s in stats}) != 2
                or not all(stat.S_ISFIFO(s.st_mode) for s in stats)
                or not process.stdin.writable() or not process.stdout.readable()):
            raise ValueError("Expected two private pipes")
        os.set_blocking(self._reader, False)
        os.set_blocking(self._writer, False)
        deadline = min(deadline, time.monotonic() + 10)
        try:
            raw = self._exchange(b"LOOK\n", deadline, cancel)
            header = json.loads(raw.partition(b"\n")[0], object_pairs_hook=unique)
            if not isinstance(header, dict) or not tag(header.get("session")):
                raise ValueError("No launch session")
            self.identity = Identity(
                source, app, build, header["session"], artifact
            )
            self._cache(raw, 0)
        except Exception:
            self.close()
            raise

    def _cache(self, raw, after):
        shot = decode(
            raw, source=self.identity.source, build=self.identity.build,
            session=self.identity.session, app=self.identity.app
        )
        if (
            shot.frame.frame_id <= after
            or not -250 <= time.time_ns() // 1000000 - shot.captured_ms <= 2000
        ):
            raise ValueError("Need a new picture")
        self._pending = (shot, raw)

    def active(self, identity, deadline, cancel):
        return (
            identity == self.identity
            and not self._closed.is_set()
            and not cancel.is_set()
            and time.monotonic() < deadline
            and self.child.poll() is None
        )

    def _check(self, deadline, cancel):
        if self._closed.is_set() or cancel.is_set() or time.monotonic() >= deadline:
            raise TimeoutError
        if self.child.poll() is not None:
            raise ConnectionError

    def _exchange(self, message, deadline, cancel):
        with self._write:
            self._check(deadline, cancel)
            if os.write(self._writer, message) != len(message):
                raise ConnectionError
        data = bytearray()
        expected = None
        while expected is None or len(data) < expected:
            self._check(deadline, cancel)
            if not select.select([self._reader], [], [], 0.02)[0]:
                continue
            chunk = os.read(self._reader, 65536)
            if not chunk:
                raise ConnectionError
            data.extend(chunk)
            if expected is None:
                sep = data.find(b"\n", 0, 512)
                if sep >= 0:
                    expected = sep + 1 + SIZE
                elif len(data) >= 512:
                    raise ValueError("Picture header too long")
        self._check(deadline, cancel)
        if len(data) != expected:
            raise ValueError("More than one picture")
        return bytes(data)

    def read(self, identity, after, deadline, cancel):
        if not self.active(identity, deadline, cancel):
            raise ConnectionError
        # Initialization or a client pause can outlive a queued picture. A
        # capture may refresh it, but never retry a tap or extend its lifetime.
        if self._pending is not None:
            age = time.time_ns() // 1_000_000 - self._pending[0].captured_ms
            if age > 1000:
                self._pending = None
        if self._pending is None:
            self._cache(self._exchange(b"LOOK\n", deadline, cancel), after)
        if self._pending is None:
            raise ConnectionError
        self.last, self.raw = self._pending
        self._pending = None
        if self.last.frame.frame_id <= after:
            raise ValueError("Reused picture")
        return self.raw

    def tap(self, identity, frame_id, button, deadline, cancel):
        if type(button) is not str or button not in BUTTONS or type(frame_id) is not int:
            raise ValueError("Bad button or frame")
        message = f"TAP {self.identity.session} {frame_id} {button}\n".encode("ascii")
        self._send(identity, frame_id, message, deadline, cancel)

    def pad(self, identity, gesture, deadline, cancel):
        if type(gesture) is not Pad:
            raise ValueError("Bad gesture")
        self._send(identity, gesture.frame_id, gesture.wire(self.identity.session), deadline, cancel)

    def _send(self, identity, frame_id, message, deadline, cancel):
        if not self.active(identity, deadline, cancel):
            raise ConnectionError
        if self._pending or not self.last or frame_id != self.last.frame.frame_id:
            raise ValueError("One action per picture")
        self.last = None
        self._cache(self._exchange(message, deadline, cancel), frame_id)

    def close(self):
        with self._write:
            self._closed.set()
            self.child.stdin.close()

    def release(self, identity):
        if identity == self.identity:
            self.close()


class HostChannel(_PipeChannel):
    supports_pad = True

    def __init__(self, process, build, artifact):
        super().__init__(process, build, artifact, "host", time.monotonic() + 10, threading.Event())