"""Authorized paired-app callbacks only. No OS input facilities."""

from collections import deque
from datetime import datetime
from dataclasses import dataclass
from threading import Event, RLock, Lock
import time


BUTTONS = frozenset(
    (
        "up",
        "down",
        "left",
        "right",
        "cross",
        "circle",
        "triangle",
        "square",
        "l1",
        "r1",
        "l2",
        "r2",
        "l3",
        "r3",
    )
)
DIRECTIONS = (("up", 0, -1), ("down", 0, 1), ("left", -1, 0), ("right", 1, 0))
FLOOR = (34, 41, 54)
WALL = (89, 102, 124)
STAR = (255, 206, 69)
HERO = (92, 240, 205)
VICTORY = (109, 240, 122)


class GoalError(ValueError):
    pass


def next_move(frame):
    """Return the first step to the nearest reachable visible star."""
    if (frame.width, frame.height) != (480, 270):
        raise GoalError("expected native 480x270 board")
    if frame.pixel(8, 8) == VICTORY:
        return "victory"
    tiles = {}
    heroes = []
    for y in range(7):
        for x in range(12):
            color = frame.pixel(48 + 32 * x + 16, 30 + 32 * y + 16)
            if color not in (FLOOR, WALL, STAR, HERO):
                raise GoalError("unrecognized tile center")
            tiles[x, y] = color
            if color == HERO:
                heroes.append((x, y))
    if len(heroes) != 1:
        raise GoalError("expected exactly one hero")
    queue = deque([(heroes[0], None)])
    seen = set(heroes)
    while queue:
        (x, y), first = queue.popleft()
        if tiles[x, y] == STAR:
            return first
        for name, dx, dy in DIRECTIONS:
            p = (x + dx, y + dy)
            if p not in seen and tiles.get(p, WALL) != WALL:
                seen.add(p)
                queue.append((p, first or name))
    raise GoalError("no reachable star or victory indication")


def _number(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("out of bounds")
    return value


@dataclass(frozen=True, slots=True)
class Action:
    at_ms: int
    buttons: tuple = ()
    hold_ms: int = 50
    stick: tuple | None = None

    def validate(self):
        _number(self.at_ms, 0, 60000)
        _number(self.hold_ms, 1, 2000)
        if (
            type(self.buttons) is not tuple
            or len(self.buttons) > 4
            or any(type(b) is not str or b not in BUTTONS for b in self.buttons)
        ):
            raise ValueError("invalid buttons")
        keys = set(self.buttons)
        if (
            len(keys) != len(self.buttons)
            or {"up", "down"} <= keys
            or {"left", "right"} <= keys
        ):
            raise ValueError("conflicting buttons")
        if self.stick is not None:
            if type(self.stick) is not tuple or len(self.stick) != 3:
                raise ValueError("invalid stick")
            side, x, y = self.stick
            if type(side) is not str or side not in ("left", "right"):
                raise ValueError("invalid stick")
            _number(x, -100, 100)
            _number(y, -100, 100)
        elif not keys:
            raise ValueError("empty action")


class Controls:
    """One consent grant per paired session; callbacks must be prompt.

    send(session, operation, payload) is the trusted app transport. It must
    reject unpaired sessions and independently release on transport loss.
    """

    def __init__(
        self, session, send, *, consent=False, clock=time.monotonic, wait=None
    ):
        if (
            type(session) is not str
            or not session.strip()
            or len(session) > 128
            or not callable(send)
        ):
            raise ValueError("paired session and callback required")
        if consent is not True:
            raise PermissionError("explicit consent required")
        self._session = session
        self._send = send
        self._clock = clock
        self._cancel = Event()
        self._wait = wait or self._cancel.wait
        self._lock = RLock()
        self._busy = Lock()
        self._state = "active"

    def _release(self):
        with self._lock:
            try:
                self._send(self._session, "release_all", {})
            except BaseException:
                self._state = "disconnected"
                self._cancel.set()
                raise

    def _halt(self, state):
        with self._lock:
            if self._state not in ("stopped", "disconnected"):
                self._state = state
            self._cancel.set()
            self._release()

    def pause(self):
        self._halt("paused")

    def stop(self):
        self._halt("stopped")

    def disconnect(self):
        self._halt("disconnected")

    def resume(self, session, *, consent=False):
        with self._lock:
            if (
                session != self._session
                or consent is not True
                or self._state != "paused"
                or self._busy.locked()
            ):
                raise PermissionError("cannot resume session")
            self._cancel.clear()
            self._state = "active"

    def _check(self, session, deadline):
        if (
            type(session) is not str
            or session != self._session
            or self._state != "active"
        ):
            raise PermissionError("inactive or different session")
        if self._clock() >= deadline:
            raise TimeoutError("app input timeout")

    def _until(self, target, deadline, session):
        while True:
            self._check(session, deadline)
            remaining = min(target, deadline) - self._clock()
            if remaining <= 0:
                self._check(session, deadline)
                return
            if self._wait(remaining):
                raise InterruptedError("input cancelled")

    def press(self, session, button, hold_ms=50, *, timeout_ms=3000):
        self.replay(session, (Action(0, (button,), hold_ms),), timeout_ms=timeout_ms)

    def combo(self, session, buttons, hold_ms=50, *, timeout_ms=3000):
        self.replay(session, (Action(0, buttons, hold_ms),), timeout_ms=timeout_ms)

    def stick(self, session, side, x, y, hold_ms=50, *, timeout_ms=3000):
        self.replay(
            session, (Action(0, (), hold_ms, (side, x, y)),), timeout_ms=timeout_ms
        )

    def replay(self, session, timeline, *, timeout_ms=3000):
        if not self._busy.acquire(blocking=False):
            raise RuntimeError("input already in progress")
        try:
            _number(timeout_ms, 1, 60000)
            start = self._clock()
            deadline = start + timeout_ms / 1000
            self._check(session, deadline)
            if type(timeline) not in (list, tuple) or not 1 <= len(timeline) <= 256:
                raise ValueError("invalid timeline length")
            actions = tuple(timeline)
            end = 0
            for action in actions:
                if type(action) is not Action:
                    raise ValueError("expected Action")
                action.validate()
                if action.at_ms < end:
                    raise ValueError("overlapping actions")
                end = action.at_ms + action.hold_ms
                if end > 60000:
                    raise ValueError("timeline too long")
            for action in actions:
                self._until(start + action.at_ms / 1000, deadline, session)
                with self._lock:
                    self._check(session, deadline)
                    self._send(
                        self._session,
                        "input",
                        {
                            "buttons": action.buttons,
                            "stick": action.stick,
                            "hold_ms": action.hold_ms,
                        },
                    )
                self._until(self._clock() + action.hold_ms / 1000, deadline, session)
                self._release()
        except BaseException:
            self._halt("paused")
            raise
        finally:
            self._busy.release()


def play_goal(capture, controls, session, *, max_moves=256):
    """Closed-loop play using only fresh pixels and directional input."""
    _number(max_moves, 1, 512)
    previous = None
    stalled = 0
    for step in range(max_moves + 1):
        frame = capture()
        if previous is not None:
            if (
                (frame.source, frame.build)
                != (
                    previous.source,
                    previous.build,
                )
                or frame.frame_id <= previous.frame_id
                or datetime.fromisoformat(frame.captured_at)
                <= datetime.fromisoformat(previous.captured_at)
            ):
                raise GoalError("stale or switched capture")
        move = next_move(frame)
        if move == "victory":
            return step
        if previous is not None:
            same = all(
                frame.pixel(64 + 32 * x, 46 + 32 * y)
                == previous.pixel(64 + 32 * x, 46 + 32 * y)
                for y in range(7)
                for x in range(12)
            )
            stalled = stalled + 1 if same else 0
            if stalled >= 3:
                raise GoalError("stuck after repeated directional input")
        if step == max_moves:
            break
        controls.press(session, move)
        previous = frame
    raise GoalError("move budget exhausted")
