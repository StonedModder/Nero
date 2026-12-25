"""Bounded, lossless RGB24 frame history and exact visual change detection."""

from collections import deque
from dataclasses import dataclass


MAX_FRAME_BYTES = 3840 * 2160 * 3
MAX_HISTORY_BYTES = 64 * 1024 * 1024
MAX_DIMENSION = 4096
MAX_CAPACITY = 256
MAX_IDENTITY_LENGTH = 256
MAX_INTEGER = (1 << 64) - 1

# Reserve space inside the history budget for the stream, two bounded names,
# the scanline mask, deque blocks and up to 256 frame records, including
# their sequence integers and bytes object headers.
METADATA_RESERVE = 128 * 1024


@dataclass(frozen=True, slots=True)
class _Frame:
    seq: int
    rgb: bytes


def _integer(name: str, value: int, minimum: int = 0) -> None:
    if type(value) is not int or not minimum <= value <= MAX_INTEGER:
        raise ValueError(
            f"{name} must be an integer between {minimum} and {MAX_INTEGER}"
        )


def _identity(name: str, value: str) -> None:
    if (
        type(value) is not str
        or not 1 <= len(value) <= MAX_IDENTITY_LENGTH
        or not value.strip()
    ):
        raise ValueError(
            f"{name} must be a nonblank string of at most "
            f"{MAX_IDENTITY_LENGTH} characters"
        )


def _difference(
    previous: bytes, current: bytes, width: int, height: int, mask: int
) -> tuple[list[int] | None, int]:
    """Reduce each changed RGB triplet to one bit, one scanline at a time."""
    if previous == current:
        return None, 0

    stride = width * 3
    left, top = width, height
    right = bottom = -1
    changed = 0

    for y in range(height):
        start = y * stride
        end = start + stride
        old = previous[start:end]
        new = current[start:end]
        if old == new:
            continue

        bits = int.from_bytes(old, "little") ^ int.from_bytes(new, "little")
        # Combine the three channels, then fold each byte to its low bit.
        bits |= (bits >> 8) | (bits >> 16)
        bits |= bits >> 4
        bits |= bits >> 2
        bits |= bits >> 1
        pixels = bits & mask

        changed += pixels.bit_count()
        first = ((pixels & -pixels).bit_length() - 1) // 24
        last = (pixels.bit_length() - 1) // 24
        left = min(left, first)
        right = max(right, last)
        top = min(top, y)
        bottom = y

    return [left, top, right - left + 1, bottom - top + 1], changed


class Stream:
    """Compare consecutive RGB24 frames from one build, session and size.

    Retained history shares a fixed budget between pixels and bounded metadata.
    Sequence numbers and millisecond timestamps are unsigned 64-bit integers.
    """

    __slots__ = (
        "_build",
        "_session",
        "_capacity",
        "_refresh_ms",
        "_frames",
        "_width",
        "_height",
        "_mask",
        "_last_ms",
        "_last_full_ms",
        "_limit",
    )

    def __init__(
        self, build: str, session: str, capacity: int = 8, refresh_ms: int = 2000
    ) -> None:
        _identity("build", build)
        _identity("session", session)
        _integer("capacity", capacity, 1)
        _integer("refresh_ms", refresh_ms, 1)
        if capacity > MAX_CAPACITY:
            raise ValueError(f"capacity cannot exceed {MAX_CAPACITY}")

        self._build = build
        self._session = session
        self._capacity = capacity
        self._refresh_ms = refresh_ms
        self._frames: deque[_Frame] = deque()
        self._width = 0
        self._height = 0
        self._mask = 0
        self._last_ms = -1
        self._last_full_ms = -1
        self._limit = 0

    def push(
        self,
        build: str,
        session: str,
        seq: int,
        ms: int,
        width: int,
        height: int,
        rgb: bytes,
    ) -> dict:
        """Validate, compare and retain a frame. Rejection changes no state."""
        _identity("build", build)
        _identity("session", session)
        if build != self._build or session != self._session:
            raise ValueError("build or session does not match this stream")
        _integer("seq", seq)
        _integer("ms", ms)
        _integer("width", width, 1)
        _integer("height", height, 1)
        if width > MAX_DIMENSION or height > MAX_DIMENSION:
            raise ValueError(f"dimensions cannot exceed {MAX_DIMENSION}")
        size = width * height * 3
        if size > MAX_FRAME_BYTES:
            raise ValueError("frame exceeds the RGB24 byte limit")
        if type(rgb) is not bytes:
            raise TypeError("rgb must be immutable bytes")
        if len(rgb) != size:
            raise ValueError("RGB24 data must contain exactly width * height * 3 bytes")
        if self._frames:
            if (width, height) != (self._width, self._height):
                raise ValueError("frame size does not match this stream")
            if seq <= self._frames[-1].seq:
                raise ValueError("sequence numbers must strictly increase")
            if ms < self._last_ms:
                raise ValueError("timestamps cannot go backwards")

        if not self._frames:
            limit = min(
                self._capacity, (MAX_HISTORY_BYTES - METADATA_RESERVE) // size
            )
            if limit < 1:
                raise ValueError("frame does not fit the history memory budget")
            self._width = width
            self._height = height
            self._limit = limit
            self._mask = int.from_bytes(b"\x01\x00\x00" * width, "little")
            kind = "full"
            box = [0, 0, width, height]
            changed = width * height
        else:
            box, changed = _difference(
                self._frames[-1].rgb, rgb, width, height, self._mask
            )
            if changed:
                kind = "change"
            elif ms - self._last_full_ms >= self._refresh_ms:
                kind = "refresh"
                box = [0, 0, width, height]
            else:
                kind = "still"

        if kind in ("full", "refresh"):
            self._last_full_ms = ms
        self._last_ms = ms
        if len(self._frames) == self._limit:
            self._frames.popleft()
        self._frames.append(_Frame(seq, rgb))
        return {"kind": kind, "box": box, "seq": seq, "changed": changed}

    def recent(self) -> list[int]:
        """Return retained sequence numbers, oldest first."""
        return [frame.seq for frame in self._frames]

    def crop(self, seq: int, box: list[int] | tuple[int, ...]) -> bytes:
        """Return tightly packed RGB24 pixels for an in-bounds [x, y, w, h]."""
        _integer("seq", seq)
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            raise ValueError("box must contain x, y, width and height")
        x, y, width, height = box
        _integer("x", x)
        _integer("y", y)
        _integer("width", width, 1)
        _integer("height", height, 1)

        frame = next((item for item in reversed(self._frames) if item.seq == seq), None)
        if frame is None:
            raise KeyError(seq)
        if x + width > self._width or y + height > self._height:
            raise ValueError("box extends outside the frame")

        stride = self._width * 3
        start = y * stride + x * 3
        if width == self._width:
            return frame.rgb[start : start + height * stride]

        row_bytes = width * 3
        data = memoryview(frame.rgb)
        return b"".join(
            data[offset : offset + row_bytes]
            for offset in range(start, start + height * stride, stride)
        )
