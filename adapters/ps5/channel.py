"""Authenticated console application channel.

One request per connection: `HELLO <token> <host UTC ms> <command>`. The
deployment token gates every request; the host's UTC time aligns the app's
frame timestamps with the host clock. Replies are a compact JSON line, or one
frame header line followed by exactly 480x270x3 RGB bytes.

`DeviceLink` adapts the channel to integration.session.Connection so the same
Session, Pilot and MCP frontends drive the console and the PC demo.
"""
from __future__ import annotations

import json
import threading
import time

from adapters.ps5 import controls, frames, transport
from integration import lifecycle
from integration.session import SIZE, Identity


def host_clock() -> int:
    return time.time_ns() // 1_000_000


class AppChannel:
    """Bounded request/response client for one selected application."""

    def __init__(self, address, token, port, *, default_timeout=4.0):
        if not isinstance(token, str) or len(token) != 32 or any(c not in "0123456789abcdef" for c in token):
            raise ValueError("Deployment token required")
        self.address, self.token, self.port = address, token, port
        self.default_timeout = default_timeout
        self.last_events = []
        self.closed = False

    def _exchange(self, command: str, deadline, cancel, *, picture=False):
        sock, clock = transport.connect_tcp(self.address, self.port, deadline, cancel,
                                            cap=self.default_timeout)
        try:
            line = f"HELLO {self.token} {host_clock()} {command}\n".encode("ascii")
            transport.send_all(sock, line, clock)
            raw, rest = transport.recv_line(sock, clock, limit=1024)
            try:
                meta = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise lifecycle.Failure("invalid") from None
            if type(meta) is not dict:
                raise lifecycle.Failure("invalid")
            if meta.get("ok") is False:
                code = meta.get("error")
                if code == "stale_frame":
                    raise lifecycle.Failure("stale_frame")
                if code == "unpaired":
                    raise lifecycle.Failure("unpaired")
                if code == "unsupported":
                    raise lifecycle.Failure("unsupported")
                raise lifecycle.Failure("invalid")
            if "width" in meta:
                if meta.get("width") != 480 or meta.get("height") != 270:
                    raise lifecycle.Failure("invalid")
                body = transport.recv_exact(sock, SIZE, clock, first=rest)
                return meta, raw + b"\n" + body
            if picture:
                raise lifecycle.Failure("unexpected")
            return meta, None
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def info(self, deadline, cancel):
        meta, _ = self._exchange("INFO", deadline, cancel)
        return meta

    def look(self, deadline, cancel):
        meta, raw = self._exchange("LOOK", deadline, cancel, picture=True)
        return meta, raw

    def tap(self, session, frame_id, button, deadline, cancel):
        command = controls.tap_command(session, frame_id, button)
        return self._exchange(command, deadline, cancel, picture=True)

    def pad(self, session, gesture, deadline, cancel):
        command = controls.pad_command(session, gesture)
        return self._exchange(command, deadline, cancel, picture=True)

    def logs(self, cursor, deadline, cancel):
        meta, _ = self._exchange(f"LOG {int(cursor)}", deadline, cancel)
        self.last_events = meta.get("events", [])
        return meta

    def release(self, deadline, cancel):
        meta, _ = self._exchange("RELEASE", deadline, cancel)
        return meta

    def quit(self, deadline, cancel):
        meta, _ = self._exchange("QUIT", deadline, cancel)
        self.closed = True
        return meta

    def reachable(self, deadline, cancel) -> bool:
        try:
            self.info(deadline, cancel)
            return True
        except lifecycle.Failure:
            return False


class DeviceLink:
    """integration.session.Connection over the console channel."""

    supports_pad = True

    def __init__(self, channel: AppChannel, identity: Identity):
        self.channel, self.identity = channel, identity
        self.closed = False
        self._pending = None
        self.reads = 0
        self.writes = 0

    def _check(self, identity, deadline, cancel):
        if self.closed or identity != self.identity:
            raise ConnectionError("Closed or different session")
        if cancel is not None and cancel.is_set():
            raise TimeoutError

    def _remember(self, meta, raw):
        if raw is None:
            return
        frame_id = meta.get("frame_id")
        if type(frame_id) is int and frame_id > 0:
            self._pending = (raw, frame_id)

    def active(self, identity, deadline, cancel) -> bool:
        try:
            self._check(identity, deadline, cancel)
            info = self.channel.info(deadline, cancel)
        except (lifecycle.Failure, ConnectionError, TimeoutError):
            return False
        return info.get("session") == identity.session and info.get("build") == identity.build

    def read(self, identity, after, deadline, cancel):
        self._check(identity, deadline, cancel)
        self.reads += 1
        if self._pending and self._pending[1] > after:
            raw = self._pending[0]
            self._pending = None
            return raw
        _meta, raw = self.channel.look(deadline, cancel)
        self._pending = None
        return raw

    def tap(self, identity, frame_id, button, deadline, cancel):
        self._check(identity, deadline, cancel)
        self.writes += 1
        meta, raw = self.channel.tap(self.identity.session, frame_id, button, deadline, cancel)
        self._remember(meta, raw)

    def pad(self, identity, gesture, deadline, cancel):
        self._check(identity, deadline, cancel)
        self.writes += 1
        meta, raw = self.channel.pad(self.identity.session, gesture, deadline, cancel)
        self._remember(meta, raw)

    def release(self, identity):
        if identity != self.identity:
            return
        self.closed = True
        self._pending = None
        self.channel.release(time.monotonic() + 2.0, threading.Event())


def open_link(channel: AppChannel, build: str, artifact: str, *, deadline, cancel):
    """Bind a link only when the running app matches the expected build."""
    info = channel.info(deadline, cancel)
    if info.get("build") != build or not frames.is_hex16(info.get("session")):
        raise lifecycle.Failure("wrong_build")
    identity = Identity("app", "Nero.StarTrail", build, info["session"], artifact)
    return DeviceLink(channel, identity), info
