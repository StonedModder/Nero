"""Bounded, in-memory telemetry for host observations."""

from collections import deque
from math import ceil, isfinite

_EVENT_KINDS = frozenset({
    "build", "action", "observe", "transport", "feedback", "dispatch",
    "inference", "app", "stop", "error", "log",
})

type _Record = dict[str, int | float | str]


def _integer(value: int, name: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _milliseconds(value: int | float, name: str) -> None:
    if type(value) not in (int, float) or value < 0:
        raise ValueError(f"{name} must be non-negative milliseconds")
    if type(value) is float and not isfinite(value):
        raise ValueError(f"{name} must be finite")


def _percentile(samples: list[int | float], fraction: float) -> int | float:
    """Return a nearest-rank percentile from nonempty sorted samples."""
    return samples[ceil(len(samples) * fraction) - 1]


class Timeline:
    """Keep the latest host observations in a shared, bounded window.

    Supply nondecreasing timestamps from one host monotonic clock. Frame
    rates describe observations at the host, not rendering in the game.
    """

    def __init__(self, capacity: int = 256) -> None:
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self._records: deque[_Record] = deque(maxlen=capacity)

    def _append(self, record: _Record) -> None:
        if self._records and record["ms"] < self._records[-1]["ms"]:
            raise ValueError("observation timestamps must be nondecreasing")
        self._records.append(record)

    def frame(self, seq: int, ms: int | float, size: int) -> None:
        """Record a frame sequence number, host timestamp and byte count."""
        _integer(seq, "seq")
        _milliseconds(ms, "ms")
        _integer(size, "size")
        self._append({"kind": "frame", "seq": seq, "ms": ms, "size": size})

    def event(
        self,
        ms: int | float,
        kind: str,
        seq: int,
        elapsed_ms: int | float = 0,
    ) -> None:
        """Record a fixed event category and duration, never a text payload."""
        if type(kind) is not str or kind not in _EVENT_KINDS:
            raise ValueError("unsupported event kind")
        _milliseconds(ms, "ms")
        _integer(seq, "seq")
        _milliseconds(elapsed_ms, "elapsed_ms")
        self._append({
            "kind": kind,
            "seq": seq,
            "ms": ms,
            "elapsed_ms": elapsed_ms,
        })

    def recent(self) -> list[_Record]:
        """Return independent JSON-compatible records, oldest first."""
        return [record.copy() for record in self._records]

    def summary(self) -> dict:
        """Summarize only retained records, using nearest-rank percentiles."""
        frames = []
        durations: dict[str, list[int | float]] = {}
        for record in self._records:
            if record["kind"] == "frame":
                frames.append(record)
            else:
                durations.setdefault(record["kind"], []).append(
                    record["elapsed_ms"]
                )

        observed_fps = 0.0
        if len(frames) > 1:
            span_ms = frames[-1]["ms"] - frames[0]["ms"]
            if span_ms > 0:
                observed_fps = (len(frames) - 1) * 1000 / span_ms

        gaps = sum(
            max(0, current["seq"] - previous["seq"] - 1)
            for previous, current in zip(frames, frames[1:])
        )
        stages = {}
        for kind, samples in durations.items():
            samples.sort()
            stages[kind] = {
                "count": len(samples),
                "p50_ms": _percentile(samples, 0.50),
                "p95_ms": _percentile(samples, 0.95),
            }

        return {
            "frames": len(frames),
            "observed_fps": observed_fps,
            "bytes": sum(frame["size"] for frame in frames),
            "gaps": gaps,
            "stages": stages,
        }
