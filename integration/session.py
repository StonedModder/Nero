"""Verify app-owned frames. Give one observed frame one prompt action.

A paired development provider is a trusted dependency, never a path or code
supplied by a tool request. Local recordings alone grant no control.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256, file_digest
import json
from pathlib import Path
import re
import threading
import time
from typing import Protocol

from adapters.frames import Frame
from integration.pad import Pad

DEMO_APP = "Nero.StarTrail"
SIZE = 480 * 270 * 3
FIELDS = frozenset(
    "version source build session captured_ms frame_id width height format beat scene background counter stars fps".split()
)
DEMO_FIELDS = {"scene", "background", "counter", "stars", "fps"}
TITLE_FIELDS = (FIELDS - DEMO_FIELDS) | {"app"}
SCENES = ("menu", "settings", "game_menu", "play", "pause", "victory")
BUTTONS = ("cross", "circle", "triangle", "up", "down", "left", "right")
INPUTS = ("native/nero.h", "native/nero.c", "demo/prospero.c", "demo/build_prospero.py")


def unique(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Duplicate field")
    return data


def tag(s):
    return type(s) is str and bool(re.fullmatch(r"[0-9a-f]{16}", s))


def is_title(app):
    # The same canonical ID as the local title handoff, never a path or wildcard.
    return type(app) is str and re.fullmatch(r"[A-Z]{4}[0-9]{5}", app) is not None


def title_build(app, artifact):
    """Only a frame routing tag; authorization always checks the full digest."""
    if not is_title(app) or type(artifact) is not str or not re.fullmatch("[0-9a-f]{64}", artifact):
        raise ValueError("Expected an exact title and full folder digest")
    return artifact[:16]


def digest(path):
    if (
        not path.is_file()
        or path.is_symlink()
        or path.stat().st_size > 128 * 1024 * 1024
    ):
        raise ValueError("Expected a regular file")
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def verify_build(root: Path, folder: Path, expected_sha256: str):
    """Check an external approval against the binary, source tree and build ID."""
    record = folder / "build.json"
    if folder.is_symlink() or record.is_symlink() or not record.is_file():
        raise ValueError("Do not use a linked build folder")
    with (folder / "build.json").open("rb") as f:
        raw = f.read(16385)
    if len(raw) > 16384:
        raise ValueError("Build record too large")
    m = json.loads(raw, object_pairs_hook=unique)
    if type(m) is not dict or m.get("target") != "x86_64-sie-ps5":
        raise ValueError("Wrong target")
    if (
        digest(folder / "nero.elf") != expected_sha256
        or m.get("sha256") != expected_sha256
    ):
        raise ValueError("Build contents changed")
    inputs = {name: digest(root / name) for name in INPUTS}
    if inputs != m.get("sources"):
        raise ValueError("Source changed; rebuild before launch")
    seed = json.dumps([inputs, m.get("libraries"), m.get("compiler")], sort_keys=True)
    key = sha256(seed.encode()).hexdigest()[:16]
    if m.get("build") != key or key.encode() not in (folder / "nero.elf").read_bytes():
        raise ValueError("Build identity changed")
    return key


@dataclass(frozen=True)
class Snapshot:
    frame: Frame
    session: str
    captured_ms: int
    beat: int
    scene: str | None
    background: int | None
    counter: int | None
    stars: int | None
    fps: int | None

    def compact(self):
        return {
            key: getattr(self.frame, key)
            for key in (
                "frame_id",
                "source",
                "build",
                "captured_at",
                "width",
                "height",
                "sha256",
            )
        }


def decode(data: bytes, *, source: str, build: str, session: str, app=DEMO_APP) -> Snapshot:
    """Decode the locally selected protocol; never select a title from a frame."""
    if type(data) is not bytes or not SIZE < len(data) <= SIZE + 512:
        raise ValueError("Incomplete or oversized picture")
    if source not in ("app", "host") or not tag(build) or not tag(session):
        raise ValueError("Missing session identity")
    header, sep, rgb = data.partition(b"\n")
    if not sep or len(rgb) != SIZE:
        raise ValueError("Expected one RGB picture")
    try:
        m = json.loads(header.decode("ascii"), object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("Invalid picture metadata") from exc
    demo = app == DEMO_APP
    fields = FIELDS if demo else TITLE_FIELDS
    if type(m) is not dict or m.keys() != fields:
        raise ValueError("Unexpected fields")
    if not demo and (not is_title(app) or source != "app" or m["app"] != app):
        raise ValueError("Wrong title or source")
    if (m["build"], m["session"], m["source"]) != (build, session, source):
        raise ValueError("Wrong build, session or source")
    for k in fields - {"source", "build", "session", "format", "scene", "app"}:
        upper = 253402300799999 if k == "captured_ms" else 4294967295
        if type(m[k]) is not int or not 0 <= m[k] <= upper:
            raise ValueError("Invalid picture metadata")
    if (m["version"], m["width"], m["height"], m["format"]) != (1 if demo else 2, 480, 270, "RGB24"):
        raise ValueError("Unsupported picture format")
    if not min(m["frame_id"], m["beat"], m["captured_ms"]):
        raise ValueError("Invalid picture counters")
    if demo and (m["scene"] not in SCENES or m["background"] > 1 or m["stars"] > 3):
        raise ValueError("Invalid app state")
    seconds, ms = divmod(m["captured_ms"], 1000)
    when = datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=ms * 1000)
    frame = Frame(
        m["frame_id"],
        source,
        build,
        when.isoformat(timespec="milliseconds"),
        480,
        270,
        rgb,
    )
    return Snapshot(
        frame,
        session,
        m["captured_ms"],
        m["beat"],
        m.get("scene"),
        m.get("background"),
        m.get("counter"),
        m.get("stars"),
        m.get("fps"),
    )


@dataclass(frozen=True)
class Identity:
    source: str
    app: str
    build: str
    session: str
    artifact: str


class Connection(Protocol):
    # Supplied by a trusted provider after pairing and verification of focus.
    def active(
        self, identity: Identity, deadline: float, cancel: threading.Event, /
    ) -> bool: ...
    def read(
        self,
        identity: Identity,
        after: int,
        deadline: float,
        cancel: threading.Event,
        /,
    ) -> bytes: ...
    def tap(
        self,
        identity: Identity,
        frame_id: int,
        button: str,
        deadline: float,
        cancel: threading.Event,
        /,
    ) -> None: ...
    def release(self, identity: Identity, /) -> None: ...


class Session:
    """Small responses; original pixels stay local. No automatic retries of input."""

    capabilities = ("capture", "input", "status", "logs")

    def __init__(self, link: Connection, identity: Identity, *, test_host=False, app=DEMO_APP):
        if app != DEMO_APP and (test_host or identity.build != title_build(app, identity.artifact)):
            raise ValueError("Unexpected title build")
        if identity.app != app or identity.source != (
            "host" if test_host else "app"
        ):
            raise ValueError("Unexpected application or capture source")
        if (
            not tag(identity.session)
            or not tag(identity.build)
            or not re.fullmatch(r"[0-9a-f]{64}", identity.artifact)
        ):
            raise ValueError("Invalid session")
        self.identity, self.link = identity, link
        self._closing = threading.Lock()
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self.latest = None
        self._used = True
        self._log = deque(maxlen=128)
        self._cursor = 0
        if self.link.active(identity, time.monotonic() + 1, self._closed) is not True:
            raise PermissionError("Open the paired development app first")

    @property
    def paired(self):
        return not self._closed.is_set()

    def release_all(self):
        with self._closing:
            if self._closed.is_set():
                return
            self._closed.set()
        self.link.release(self.identity)

    def _guard(self, deadline, cancel):
        if cancel.is_set() or self._closed.is_set() or time.monotonic() >= deadline:
            raise TimeoutError
        if self.link.active(self.identity, deadline, cancel) is not True:
            raise ConnectionError
        if cancel.is_set() or self._closed.is_set() or time.monotonic() >= deadline:
            raise TimeoutError

    def _notice(self, name):
        self._cursor += 1
        self._log.append((self._cursor, name))

    def _capture(self, deadline, cancel):
        old = self.latest
        after = old.frame.frame_id if old else 0
        i = self.identity
        raw = self.link.read(i, after, deadline, cancel)
        shot = decode(raw, source=i.source, build=i.build, session=i.session, app=i.app)
        self._guard(deadline, cancel)
        if (
            shot.frame.frame_id <= after
            or (old and (shot.captured_ms <= old.captured_ms or shot.beat <= old.beat))
            or not -250 <= time.time_ns() // 1000000 - shot.captured_ms <= 2000
        ):
            raise ValueError("Old picture")
        self.latest = shot
        self._used = False
        self._notice("capture")
        return shot

    def execute(self, message, deadline, cancel):
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "error": "invalid"}
        try:
            self._guard(deadline, cancel)
            op = message.get("operation")
            if op == "status":
                return {"ok": True}
            if op == "logs":
                cursor = message["cursor"]
                rows = [(k, v) for k, v in self._log if k > cursor][: message["limit"]]
                return {
                    "ok": True,
                    "entries": [s for _, s in rows],
                    "cursor": rows[-1][0] if rows else cursor,
                }
            if op == "capture":
                return {"ok": True, "frame": self._capture(deadline, cancel).compact()}
            if message.get("scope") != "paired_app":
                return {"ok": False, "error": "unsupported"}
            if op == "pad":
                gesture = message.get("pad")
                if type(gesture) is not Pad or getattr(self.link, "supports_pad", False) is not True:
                    return {"ok": False, "error": "unsupported"}
            elif op != "input" or message.get("button") not in BUTTONS:
                return {"ok": False, "error": "unsupported"}
            shot = self.latest
            if (
                self._used
                or shot is None
                or not -250 <= time.time_ns() // 1000000 - shot.captured_ms <= 2000
            ):
                raise ValueError("Capture first")
            if op == "pad" and gesture.frame_id != shot.frame.frame_id:
                return {"ok": False, "error": "stale_frame"}
            self._used = True
            if op == "pad":
                self.link.pad(self.identity, gesture, deadline, cancel)
                self._guard(deadline, cancel)
                self._notice("input")
                return {"ok": True, "frame": self._capture(deadline, cancel).compact()}
            self.link.tap(
                self.identity, shot.frame.frame_id, message["button"], deadline, cancel
            )
            self._guard(deadline, cancel)
            self._notice("input")
            return {"ok": True}
        except Exception as exc:
            self.release_all()
            reason = (
                "cancelled"
                if cancel.is_set()
                else "timeout"
                if isinstance(exc, TimeoutError)
                else "stale_frame"
                if isinstance(exc, ValueError)
                else "disconnected"
            )
            return {"ok": False, "error": reason}
        finally:
            self._lock.release()