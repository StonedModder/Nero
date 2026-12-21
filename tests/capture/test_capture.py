import hashlib
import unittest

from adapters.frames import Frame, wait_for_change
from adapters.controls import Action, Controls, GoalError, next_move, play_goal


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.now += seconds
        return False


def frame(rgb=b"\x00" * 12, number=1, width=2, height=2):
    data = f"P6\n{width} {height}\n255\n".encode() + rgb
    return Frame.from_ppm(
        data, number, "host-fixture", "demo-test", f"2026-01-01T00:00:00.{number:06d}Z"
    )


class CaptureTests(unittest.TestCase):
    def test_provenance_and_binary_boundary(self):
        data = b"P6\n# owned pixels\n1 1\n255\n\n #"
        f = Frame.from_ppm(data, 7, "host", "build-a", "2026-01-01T00:00:00+00:00")
        self.assertEqual(f.pixel(0, 0), (10, 32, 35))
        self.assertEqual(f.sha256, hashlib.sha256(data).hexdigest())
        self.assertEqual((f.source, f.build, f.frame_id), ("host", "build-a", 7))
        self.assertEqual(f.captured_at, "2026-01-01T00:00:00+00:00")

    def test_invalid(self):
        valid = b"P6\n1 1\n255\nabc"
        for data in (
            valid[:-1],
            valid + b"x",
            valid.replace(b"P6", b"P3"),
            valid.replace(b"255", b"256"),
            b"P6\n0 1\n255\n",
            b"P6\n8192 8192\n255\n",
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                Frame.from_ppm(data, 1, "host", "test", "2026-01-01T00:00:00Z")
        for stamp in ("bad", "2026-01-01T00:00:00", "2026-01-01T00:00:00+01:00"):
            with self.assertRaises(ValueError):
                Frame.from_ppm(valid, 1, "host", "test", stamp)
        with self.assertRaises(ValueError):
            Frame.from_ppm(valid, -1, "", "test", "2026-01-01T00:00:00Z")

    def test_regions_and_copy(self):
        f = frame()
        g = f.annotated(1, 1, 1, 1, (8, 0, 0))
        self.assertTrue(f.blank())
        self.assertFalse(g.blank())
        self.assertEqual(f.compare(g), 1)
        self.assertEqual(f.compare(g, (0, 0, 1, 2)), 0)
        self.assertEqual(f.compare(g, tolerance=8), 0)
        self.assertEqual(g.crop(1, 1, 1, 1).resize(3, 2).pixel(2, 1), (8, 0, 0))
        self.assertEqual(f.pixel(1, 1), (0, 0, 0))
        with self.assertRaises(ValueError):
            f.crop(-1, 0, 1, 1)
        with self.assertRaises(ValueError):
            f.pixel(2, 0)

    def test_liveness(self):
        for expected in ("static", "frozen", "stale_frame", "changed"):
            clock = Clock()
            count = 1

            def read():
                nonlocal count
                count += 1
                rgb = b"\x01" * 12 if expected == "changed" else bytes(12)
                return frame(rgb, 1 if expected == "stale_frame" else count), (
                    1 if expected == "frozen" else count
                )

            result = wait_for_change(
                frame(), read, 1, 1, 0.1, clock=clock, sleep=clock.wait
            )
            self.assertEqual(result.state, expected)
            self.assertLessEqual(clock.now, 1)


class InputTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.events = []
        self.send = lambda session, op, data: self.events.append(
            (session, op, data, self.clock())
        )
        self.controls = Controls(
            "paired", self.send, consent=True, clock=self.clock, wait=self.clock.wait
        )

    def test_menu_replay(self):
        state = {"page": "settings", "background": False, "counter": 0}

        def app(session, op, payload):
            self.send(session, op, payload)
            if op != "input":
                return
            (key,) = payload["buttons"]
            page = state["page"]
            if (page, key) == ("settings", "cross"):
                state["page"] = "inside"
            elif (page, key) == ("inside", "right"):
                state["background"] = not state["background"]
            elif (page, key) == ("inside", "circle"):
                state["page"] = "settings"
            elif (page, key) == ("settings", "down"):
                state["page"] = "counter"
            elif (page, key) == ("counter", "cross"):
                state["counter"] += 1

        c = Controls(
            "paired", app, consent=True, clock=self.clock, wait=self.clock.wait
        )
        keys = ("cross", "right", "circle", "down", "cross")
        c.replay("paired", [Action(i * 100, (key,)) for i, key in enumerate(keys)])
        self.assertEqual(state, {"page": "counter", "background": True, "counter": 1})
        self.assertEqual(
            [round(e[3], 2) for e in self.events if e[1] == "input"],
            [0, 0.1, 0.2, 0.3, 0.4],
        )
        self.assertEqual(self.events[-1][1], "release_all")

    def test_scope_and_bounds(self):
        with self.assertRaises(PermissionError):
            Controls("paired", self.send)
        with self.assertRaises(PermissionError):
            self.controls.press("other", "cross")
        self.assertFalse(any(e[1] == "input" for e in self.events))
        for action in (
            Action(0, ("system",)),
            Action(0, ("up", "down")),
            Action(0, ("cross",), 2001),
            Action(0, (), 10, ("left", 101, 0)),
        ):
            with self.assertRaises(ValueError):
                action.validate()
        self.controls.resume("paired", consent=True)
        self.controls.combo("paired", ("cross", "right"))
        self.controls.stick("paired", "left", -100, 100)
        self.assertEqual(self.events[-2][2]["stick"], ("left", -100, 100))
        with self.assertRaises(ValueError):
            self.controls.replay("paired", [Action(0, ("up",)), Action(1, ("right",))])
        self.assertEqual(self.events[-1][1], "release_all")

    def test_timeout_pause_stop_and_disconnect(self):
        with self.assertRaises(TimeoutError):
            self.controls.press("paired", "cross", 100, timeout_ms=20)
        self.assertEqual(self.events[-1][1], "release_all")
        self.controls.resume("paired", consent=True)
        self.controls.pause()
        with self.assertRaises(PermissionError):
            self.controls.press("paired", "up")
        self.controls.resume("paired", consent=True)
        self.controls.stop()
        with self.assertRaises(PermissionError):
            self.controls.resume("paired", consent=True)

        def interrupt(seconds):
            c.disconnect()
            return True

        c = Controls(
            "paired", self.send, consent=True, clock=self.clock, wait=interrupt
        )
        with self.assertRaises(InterruptedError):
            c.press("paired", "cross")
        self.assertEqual(self.events[-1][1], "release_all")
        with self.assertRaises(PermissionError):
            c.resume("paired", consent=True)

    def test_callback_failure_releases(self):
        def fail(session, op, data):
            self.send(session, op, data)
            if op == "input":
                raise OSError("fixture lost")

        c = Controls("paired", fail, consent=True)
        with self.assertRaises(OSError):
            c.press("paired", "up")
        self.assertEqual(self.events[-1][1], "release_all")


class Board:
    COLORS = {
        ".": bytes.fromhex("222936"),
        "#": bytes.fromhex("59667C"),
        "*": bytes.fromhex("FFCE45"),
        "@": bytes.fromhex("5CF0CD"),
    }
    DELTA = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

    def __init__(self, layout):
        self.hero = (0, 0)
        self.stars = {(11, 0), (5, 3), (11, 6)}
        self.walls = (
            {(3, y) for y in range(6)}
            if layout == 0
            else {(x, 2) for x in range(1, 12)} | {(7, y) for y in range(4, 7)}
        )
        self.number = 0
        self.moves = []

    def capture(self):
        self.number += 1
        rgb = bytearray(480 * 270 * 3)
        for y in range(7):
            for x in range(12):
                p = (x, y)
                tile = (
                    "@"
                    if p == self.hero
                    else "#"
                    if p in self.walls
                    else "*"
                    if p in self.stars
                    else "."
                )
                i = ((46 + 32 * y) * 480 + 64 + 32 * x) * 3
                rgb[i : i + 3] = self.COLORS[tile]
        if not self.stars:
            i = (8 * 480 + 8) * 3
            rgb[i : i + 3] = bytes.fromhex("6DF07A")
        return frame(bytes(rgb), self.number, 480, 270)

    def send(self, session, op, data):
        if op == "release_all":
            return
        (key,) = data["buttons"]
        dx, dy = self.DELTA[key]
        self.moves.append(key)
        x, y = self.hero[0] + dx, self.hero[1] + dy
        if 0 <= x < 12 and 0 <= y < 7 and (x, y) not in self.walls:
            self.hero = (x, y)
            self.stars.discard(self.hero)


class GoalTests(unittest.TestCase):
    def test_old_pixels_cannot_steer_or_win(self):
        from dataclasses import replace

        for when in ("2026-01-01T00:00:00Z", "2026-01-01T00:00:00.000001+00:00"):
            for victory in (False, True):
                with self.subTest(when=when, victory=victory):
                    board = Board(0)
                    first = board.capture()
                    if victory:
                        board.stars.clear()
                    second = replace(board.capture(), captured_at=when)
                    self.assertGreater(second.frame_id, first.frame_id)
                    clock = Clock()
                    controls = Controls(
                        "game", board.send, consent=True, clock=clock, wait=clock.wait
                    )
                    frames = iter([first, second])
                    with self.assertRaisesRegex(GoalError, "stale"):
                        play_goal(lambda: next(frames), controls, "game", max_moves=1)
                    self.assertEqual(len(board.moves), 1)

    def test_recover_dropped_input(self):
        board = Board(0)
        clock = Clock()
        dropped = []

        def unreliable(session, op, data):
            if op == "input" and not dropped:
                dropped.append(data["buttons"])
                return
            board.send(session, op, data)

        controls = Controls(
            "game", unreliable, consent=True, clock=clock, wait=clock.wait
        )
        count = play_goal(board.capture, controls, "game")
        self.assertEqual(count, len(board.moves) + 1)
        self.assertEqual(dropped[0], (board.moves[0],))
        self.assertFalse(board.stars)

    def test_buttons_and_changed_pixels(self):
        for b in ("l1", "l2", "l3", "r1", "r2", "r3"):
            Action(0, (b, "cross"), stick=("right", 80, -20)).validate()
        a, b = frame(), frame(bytes.fromhex("010203000000000010ff00ff"))
        self.assertEqual(a.compare(b), 3)
        self.assertEqual(a.compare(b, tolerance=3), 2)

    def test_both_visible_layouts(self):
        paths = []
        for layout in (0, 1):
            board = Board(layout)
            clock = Clock()
            controls = Controls(
                "game", board.send, consent=True, clock=clock, wait=clock.wait
            )
            steps = play_goal(board.capture, controls, "game")
            self.assertEqual(steps, len(board.moves))
            self.assertFalse(board.stars)
            self.assertEqual(next_move(board.capture()), "victory")
            paths.append(board.moves)
        self.assertNotEqual(*paths)

    def test_invalid_unreachable_and_stuck(self):
        with self.assertRaises(GoalError):
            next_move(frame())
        board = Board(0)
        board.walls.update(((0, 1), (1, 0)))
        with self.assertRaisesRegex(GoalError, "reachable"):
            next_move(board.capture())
        board = Board(1)
        clock = Clock()
        controls = Controls(
            "game", lambda *args: None, consent=True, clock=clock, wait=clock.wait
        )
        with self.assertRaisesRegex(GoalError, "stuck"):
            play_goal(board.capture, controls, "game")
        old = board.capture()
        with self.assertRaisesRegex(GoalError, "stale"):
            play_goal(lambda: old, controls, "game")


if __name__ == "__main__":
    unittest.main()
