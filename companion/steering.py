"""Host-only typed notes and bounded push-to-talk transcription."""

from collections.abc import Callable
from threading import RLock
from unicodedata import category

SAMPLE_RATE = 16_000
MAX_SECONDS = 10
MAX_BYTES = SAMPLE_RATE * 2 * MAX_SECONDS

# These blank characters are classified as letters or symbols.
_BLANK_GLYPHS = frozenset("\u115f\u1160\u2800\u3164\uffa0")


def _visible_label(label: str) -> bool:
    """Require a visible base character, not just spacing or formatting."""
    return any(
        category(char)[0] in "LNPS" and char not in _BLANK_GLYPHS
        for char in label
    )


class Steering:
    """Deliver notes without granting permissions or opening audio devices."""

    def __init__(
        self,
        deliver: Callable[[str, bool], None],
        provider: Callable[[bytes], str] | None = None,
        label: str | None = None,
    ) -> None:
        if not callable(deliver):
            raise TypeError("deliver must be callable")
        if provider is not None:
            if not callable(provider):
                raise TypeError("provider must be callable")
            if not isinstance(label, str) or not _visible_label(label):
                raise ValueError("A visible transcription provider label is required")
        elif label is not None:
            raise ValueError("A provider label requires a provider")

        self._deliver = deliver
        self._provider = provider
        self._label = label.strip() if label is not None else None
        self._lock = RLock()
        self._muted = True
        self._buffer: bytearray | None = None
        self._pending: object | None = None

    def status(self) -> dict[str, bool | int | str | None]:
        """Return a snapshot without exposing audio or note content."""
        with self._lock:
            return {
                "muted": self._muted,
                "recording": self._buffer is not None,
                "transcribing": self._pending is not None,
                "provider": self._label,
                "buffered_bytes": len(self._buffer) if self._buffer is not None else 0,
            }

    def type_note(self, text: str) -> None:
        """Deliver a typed note, even while voice input is muted."""
        if not isinstance(text, str):
            raise TypeError("A note must be text")
        text = text.strip()
        if text:
            self._deliver(text, text.lower() in {"stop", "pause"})

    def mute(self) -> None:
        """Discard captured audio and invalidate any outstanding transcript."""
        with self._lock:
            self._muted = True
            self._buffer = None
            self._pending = None

    def unmute(self) -> None:
        """Enable push-to-talk for the configured, labeled provider."""
        with self._lock:
            if self._provider is None:
                raise RuntimeError("No transcription provider configured")
            self._muted = False

    def begin(self) -> None:
        """Start a new push-to-talk capture."""
        with self._lock:
            if self._muted:
                raise RuntimeError("Voice input is muted")
            if self._buffer is not None or self._pending is not None:
                raise RuntimeError("Voice input is already active")
            self._buffer = bytearray()

    def audio(self, pcm: bytes) -> None:
        """Append complete mono PCM16 samples at 16 kHz, up to ten seconds."""
        with self._lock:
            if self._buffer is None:
                raise RuntimeError("No active capture")
            if not isinstance(pcm, bytes):
                self._buffer = None
                raise TypeError("PCM input must be bytes")
            if len(pcm) % 2:
                self._buffer = None
                raise ValueError("PCM16 input requires complete two-byte samples")
            if len(pcm) > MAX_BYTES - len(self._buffer):
                self._buffer = None
                raise ValueError("Voice capture exceeds ten seconds")
            self._buffer.extend(pcm)

    def end(self) -> None:
        """Transcribe the capture synchronously, discarding stale results."""
        with self._lock:
            if self._buffer is None:
                raise RuntimeError("No active capture")
            pcm = bytes(self._buffer)
            self._buffer = None
            if not pcm:
                return
            provider = self._provider
            if provider is None:
                raise RuntimeError("No transcription provider configured")
            token = object()
            self._pending = token

        # A slow provider must not prevent mute() from cancelling delivery.
        try:
            transcript = provider(pcm)
        except BaseException:
            with self._lock:
                if self._pending is token:
                    self._pending = None
            raise
        finally:
            del pcm

        with self._lock:
            if self._pending is not token:
                return
            self._pending = None
            self.type_note(transcript)
