"""Replay named visual tests using synchronous, host-provided callbacks."""

from collections.abc import Callable

_BUTTONS = frozenset({"up", "down", "left", "right", "cross", "circle"})
_STEP_KEYS = {"before", "button", "after"}

type Step = tuple[str, str, str]
type Result = dict[str, bool | int | str]
type Observation = tuple[int, str, bool]


class _InvalidSpec(ValueError):
    def __init__(self, step: int, reason: str):
        super().__init__(reason)
        self.step = step


def _result(ok: bool, step: int, reason: str) -> Result:
    return {"ok": ok, "step": step, "reason": reason}


def _text(value: object) -> bool:
    return type(value) is str and bool(value.strip())


def _snapshot(spec: object) -> tuple[Step, ...]:
    if type(spec) is not dict or spec.keys() != {"name", "steps"}:
        raise _InvalidSpec(1, "expected name and steps")
    if not _text(spec["name"]):
        raise _InvalidSpec(1, "name must be a nonempty string")

    steps = spec["steps"]
    if type(steps) is not list or not steps:
        raise _InvalidSpec(1, "steps must be a nonempty list")

    snapshot = []
    for index, item in enumerate(steps, 1):
        if type(item) is not dict or item.keys() != _STEP_KEYS:
            raise _InvalidSpec(index, "expected before, button and after")
        before, button, after = item["before"], item["button"], item["after"]
        if not _text(before) or not _text(after):
            raise _InvalidSpec(index, "focus must be a nonempty string")
        if type(button) is not str or button not in _BUTTONS:
            raise _InvalidSpec(index, "unsupported button")
        snapshot.append((before, button, after))
    return tuple(snapshot)


def validate(spec: object) -> Result:
    """Check the entire test without observing or sending any input."""
    try:
        steps = _snapshot(spec)
    except _InvalidSpec as error:
        return _result(False, error.step, str(error))
    return _result(True, len(steps), "valid")


def replay(
    spec: object,
    observe: Callable[[], Observation],
    press: Callable[[str], None],
    cancelled: Callable[[], bool],
    limit: int = 20,
) -> Result:
    """Run a frozen test, allowing at most limit reads per visual check."""
    try:
        steps = _snapshot(spec)
    except _InvalidSpec as error:
        return _result(False, error.step, str(error))

    if type(limit) is not int or limit < 2:
        return _result(False, 1, "limit must be an integer of at least 2")

    last_seq = None

    def wait_for(target: str, phase: str) -> str | None:
        nonlocal last_seq
        streak = 0
        for _ in range(limit):
            if cancelled():
                return "cancelled"
            frame = observe()
            if cancelled():
                return "cancelled"
            if type(frame) is not tuple or len(frame) != 3:
                return f"{phase}: invalid observation"
            seq, focus, visible = frame
            if type(seq) is not int or type(focus) is not str or type(visible) is not bool:
                return f"{phase}: invalid observation"
            if last_seq is not None and seq <= last_seq:
                return f"{phase}: sequence did not increase"
            last_seq = seq
            if not visible:
                streak = 0
                continue
            if focus != target:
                return f"{phase}: focus diverged"
            streak += 1
            if streak == 2:
                return None
        return f"{phase}: observation limit reached"

    for index, (before, button, after) in enumerate(steps, 1):
        try:
            reason = wait_for(before, "before")
            if reason:
                return _result(False, index, reason)
            if cancelled():
                return _result(False, index, "cancelled")
        except Exception:
            return _result(False, index, "before: callback failed")

        try:
            press(button)
        except Exception:
            return _result(False, index, "press failed")

        try:
            reason = wait_for(after, "after")
            if reason:
                return _result(False, index, reason)
        except Exception:
            return _result(False, index, "after: callback failed")

    return _result(True, len(steps), "passed")
