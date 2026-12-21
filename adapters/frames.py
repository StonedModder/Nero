"""Host-owned RGB24 captures. No filesystem, device or network access."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256 as digest
import math
from struct import iter_unpack
import re
import time


MAX_PIXELS = 4096 * 4096
_WS = b" \t\r\n\v\f"


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("integer outside bounds")
    return value


def _dimensions(width, height):
    _integer(width, 1, 8192)
    _integer(height, 1, 8192)
    if width * height > MAX_PIXELS:
        raise ValueError("image too large")


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)", value
    ):
        raise ValueError("UTC timestamp required")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("UTC timestamp required")
    return stamp


def _header(data):
    if type(data) is not bytes or not data.startswith(b"P6"):
        raise ValueError("P6 bytes required")
    pos = 0
    tokens = []
    limit = min(len(data), 4096)
    for _ in range(4):
        while pos < limit:
            if data[pos] in _WS:
                pos += 1
            elif data[pos] == 35:
                end = data.find(b"\n", pos, limit)
                if end < 0:
                    raise ValueError("unterminated comment")
                pos = end + 1
            else:
                break
        start = pos
        while pos < limit and data[pos] not in _WS and data[pos] != 35:
            pos += 1
        if start == pos or pos >= limit:
            raise ValueError("invalid P6 header")
        tokens.append(data[start:pos])
    magic, w, h, maximum = tokens
    if (
        magic != b"P6"
        or maximum != b"255"
        or not all(t.isdigit() and len(t) <= 5 for t in (w, h))
    ):
        raise ValueError("expected P6 RGB24")
    if data[pos] not in _WS:
        raise ValueError("missing raster separator")
    width, height = int(w), int(h)
    _dimensions(width, height)
    # Never strip raster whitespace: the first channel may itself be 0x0a.
    pos += 1
    size = width * height * 3
    if data[pos - 1 : pos + 1] == b"\r\n" and len(data) - pos == size + 1:
        pos += 1
    if len(data) - pos != size:
        raise ValueError("incorrect raster length")
    return width, height, data[pos:]


@dataclass(frozen=True, slots=True)
class Frame:
    frame_id: int
    source: str
    build: str
    captured_at: str
    width: int
    height: int
    rgb: bytes = field(repr=False)
    sha256: str = field(init=False)

    def __post_init__(self):
        _integer(self.frame_id, 0, 2**63 - 1)
        for value in (self.source, self.build):
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > 256
                or not value.isprintable()
            ):
                raise ValueError("invalid provenance")
        _utc(self.captured_at)
        _dimensions(self.width, self.height)
        if type(self.rgb) is not bytes or len(self.rgb) != self.width * self.height * 3:
            raise ValueError("invalid RGB24 raster")
        object.__setattr__(self, "sha256", digest(self.to_ppm()).hexdigest())

    @classmethod
    def from_ppm(
        cls, data: bytes, frame_id: int, source: str, build: str, captured_at: str
    ):
        width, height, rgb = _header(data)
        frame = cls(frame_id, source, build, captured_at, width, height, rgb)
        # Capture hash identifies the original wire bytes, including comments.
        object.__setattr__(frame, "sha256", digest(data).hexdigest())
        return frame

    def to_ppm(self):
        return f"P6\n{self.width} {self.height}\n255\n".encode("ascii") + self.rgb

    def _copy(self, width, height, rgb):
        return Frame(
            self.frame_id,
            self.source,
            self.build,
            self.captured_at,
            width,
            height,
            bytes(rgb),
        )

    def _region(self, x, y, width, height):
        _integer(x, 0, self.width - 1)
        _integer(y, 0, self.height - 1)
        _integer(width, 1, self.width - x)
        _integer(height, 1, self.height - y)
        return x, y, width, height

    def pixel(self, x, y) -> tuple[int, int, int]:
        self._region(x, y, 1, 1)
        i = (y * self.width + x) * 3
        return tuple(self.rgb[i : i + 3])

    def crop(self, x, y, width, height):
        self._region(x, y, width, height)
        rows = []
        for row in range(y, y + height):
            i = (row * self.width + x) * 3
            rows.append(self.rgb[i : i + width * 3])
        return self._copy(width, height, b"".join(rows))

    def resize(self, width, height):
        _dimensions(width, height)
        out = bytearray()
        for y in range(height):
            row = (y * self.height // height) * self.width
            for x in range(width):
                i = (row + x * self.width // width) * 3
                out.extend(self.rgb[i : i + 3])
        return self._copy(width, height, out)

    def compare(self, other, region=None, tolerance=0):
        """Count differing pixels; tolerance applies to individual channels."""
        _integer(tolerance, 0, 255)
        if not isinstance(other, Frame) or (self.width, self.height) != (
            other.width,
            other.height,
        ):
            raise ValueError("incompatible dimensions")
        if region is not None:
            return self.crop(*region).compare(other.crop(*region), tolerance=tolerance)
        if self.rgb == other.rgb:
            return 0
        a, b = self.rgb, other.rgb
        if not tolerance:
            # Compare complete triples without a nested generator for each pixel.
            return sum(
                x != y for x, y in zip(iter_unpack("3s", a), iter_unpack("3s", b))
            )
        return sum(
            any(abs(a[j] - b[j]) > tolerance for j in range(i, i + 3))
            for i in range(0, len(a), 3)
        )

    def blank(self, tolerance=0):
        """A spatially uniform frame, not a liveness verdict."""
        _integer(tolerance, 0, 255)
        return all(
            max(self.rgb[c::3]) - min(self.rgb[c::3]) <= tolerance for c in range(3)
        )

    def annotated(self, x, y, width, height, color=(255, 0, 0)):
        self._region(x, y, width, height)
        if not isinstance(color, tuple) or len(color) != 3:
            raise ValueError("RGB tuple required")
        ink = bytes(_integer(c, 0, 255) for c in color)
        out = bytearray(self.rgb)
        for row in range(y, y + height):
            columns = (
                range(x, x + width)
                if row in (y, y + height - 1)
                else (x, x + width - 1)
            )
            for col in columns:
                i = (row * self.width + col) * 3
                out[i : i + 3] = ink
        return self._copy(self.width, self.height, out)


@dataclass(frozen=True, slots=True)
class Observation:
    state: str
    frame: Frame
    heartbeat: int


def wait_for_change(
    initial,
    read,
    heartbeat,
    timeout=3.0,
    interval=0.05,
    region=None,
    *,
    clock=time.monotonic,
    sleep=time.sleep,
):
    """Poll a nonblocking read() -> (Frame, app heartbeat counter).

    Fresh capture and app progress are independent. The final poll must show
    both streams advancing within the liveness window to classify static.
    """
    for n in (timeout, interval):
        if type(n) not in (float, int) or not math.isfinite(n) or not 0 < n <= 30:
            raise ValueError("invalid timing")
    _integer(heartbeat, 0, 2**63 - 1)
    if region is not None:
        initial._region(*region)
    start = clock()
    deadline = start + timeout
    last = initial
    beat_at = frame_at = None
    window = min(timeout, max(interval * 3, timeout / 2))
    while clock() < deadline:
        frame, beat = read()
        now = clock()
        if now > deadline:
            break
        _integer(beat, 0, 2**63 - 1)
        if (frame.source, frame.build, frame.width, frame.height) != (
            initial.source,
            initial.build,
            initial.width,
            initial.height,
        ):
            raise ValueError("capture stream changed")
        if (
            beat < heartbeat
            or frame.frame_id < last.frame_id
            or _utc(frame.captured_at) < _utc(last.captured_at)
        ):
            return Observation("stale_frame", frame, beat)
        if beat > heartbeat:
            beat_at = now
        heartbeat = beat
        if frame.frame_id == last.frame_id:
            if frame.rgb != last.rgb or frame.captured_at != last.captured_at:
                return Observation("stale_frame", frame, beat)
        elif _utc(frame.captured_at) > _utc(last.captured_at):
            frame_at = now
            last = frame
        else:
            return Observation("stale_frame", frame, beat)
        if (
            beat_at is not None
            and now - beat_at <= window
            and frame_at is not None
            and now - frame_at <= window
        ):
            if initial.compare(last, region):
                return Observation("changed", last, heartbeat)
        remaining = deadline - clock()
        if remaining > 0:
            sleep(min(interval, remaining))
    now = clock()
    if beat_at is None or now - beat_at > window:
        state = "frozen"
    elif frame_at is None or now - frame_at > window:
        state = "stale_frame"
    else:
        state = "static"
    return Observation(state, last, heartbeat)
