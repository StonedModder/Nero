"""Local, frame-gated control for a host-provided input queue."""

from collections import deque
from collections.abc import Callable
from threading import RLock


class Control:
    """Keep ownership decisions local and give human input priority.

    press must enqueue immediately without waiting for the hold to expire.
    release must synchronously cancel all queued and held Nero inputs.
    Neither callback should call back into this object.
    """

    BUTTONS = frozenset({"up", "down", "left", "right", "cross", "circle"})
    MODES = frozenset({"watch", "guide", "act"})
    MAX_HOLD_MS = 10_000
    MAX_NOTES = 32
    MAX_NOTE_LENGTH = 1024
    MAX_SEQUENCE = (1 << 63) - 1

    def __init__(
        self,
        press: Callable[[str, int], None],
        release: Callable[[], None],
    ) -> None:
        if not callable(press) or not callable(release):
            raise ValueError("Input callbacks must be callable")
        self._press = press
        self._release = release
        self._lock = RLock()
        self._mode = "watch"
        self._seq = -1
        self._used = -1
        self._barrier = -1
        self._closed = False
        self._in_callback = False
        self._notes: deque[str] = deque()

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    def _check_open(self) -> None:
        if self._closed:
            raise ValueError("Control is disconnected")
        if self._in_callback:
            raise ValueError("Input callbacks cannot issue commands")

    def observe(self, seq: int) -> None:
        """Record a strictly newer frame from the trusted local observer."""
        with self._lock:
            self._check_open()
            if type(seq) is not int or not self._seq < seq <= self.MAX_SEQUENCE:
                raise ValueError("Expected a newer nonnegative frame sequence")
            self._seq = seq

    def _halt(self) -> None:
        self._mode = "watch"
        self._barrier = self._seq
        self._used = self._seq
        self._in_callback = True
        try:
            self._release()
        except BaseException as exc:
            # An interrupted release cannot establish that input is safe.
            self._closed = True
            if not isinstance(exc, Exception):
                raise
            raise ValueError("Input release failed; control is disabled") from exc
        finally:
            self._in_callback = False

    def resume(self, mode: str, owned: bool) -> None:
        """Set a mode after a local ownership check, never from remote text."""
        with self._lock:
            self._check_open()
            # Ownership loss must halt input even if the requested mode is invalid.
            if owned is not True:
                self._halt()
                raise ValueError("Local ownership is not confirmed")
            if type(mode) is not str or mode not in self.MODES:
                raise ValueError("Unknown control mode")
            if self._seq <= self._barrier:
                raise ValueError("A newer observation is required")
            if self._mode == "act" and mode != "act":
                self._halt()
            self._mode = mode

    def act(self, button: str, hold_ms: int) -> None:
        """Enqueue one bounded press for the latest unused observation."""
        with self._lock:
            self._check_open()
            if self._mode != "act":
                raise ValueError("Input requires act mode")
            if self._seq <= self._used or self._seq <= self._barrier:
                raise ValueError("A fresh observation is required")
            if type(button) is not str or button not in self.BUTTONS:
                raise ValueError("Unsupported button")
            if type(hold_ms) is not int or not 1 <= hold_ms <= self.MAX_HOLD_MS:
                raise ValueError("Invalid hold duration")

            self._used = self._seq
            self._in_callback = True
            try:
                self._press(button, hold_ms)
            except BaseException as exc:
                # The host may have accepted input before raising cancellation.
                try:
                    self._halt()
                except Exception as release_error:
                    if not isinstance(exc, Exception):
                        raise exc from release_error
                    raise
                if not isinstance(exc, Exception):
                    raise
                raise ValueError("Input enqueue failed; control halted") from exc
            finally:
                self._in_callback = False

    def takeover(self) -> None:
        """Invalidate the current frame and synchronously return control."""
        with self._lock:
            self._check_open()
            self._halt()

    def stop(self) -> None:
        self.takeover()

    def disconnect(self) -> None:
        """Permanently disable this session and cancel outstanding input."""
        with self._lock:
            if self._closed:
                return
            self._check_open()
            self._closed = True
            self._notes.clear()
            self._halt()

    def steer(self, text: str, interrupt: bool = False) -> None:
        """Queue a note, optionally stopping input before accepting the note."""
        with self._lock:
            self._check_open()
            if type(interrupt) is not bool:
                raise ValueError("Interrupt must be a boolean")
            if interrupt:
                self._halt()
            if (
                type(text) is not str
                or not 1 <= len(text) <= self.MAX_NOTE_LENGTH
                or not text.strip()
            ):
                raise ValueError("Expected a nonempty, bounded note")
            if len(self._notes) >= self.MAX_NOTES:
                raise ValueError("Note queue is full")
            self._notes.append(text)

    def drain(self) -> list[str]:
        """Return pending notes in arrival order and clear the queue."""
        with self._lock:
            self._check_open()
            notes = list(self._notes)
            self._notes.clear()
            return notes
