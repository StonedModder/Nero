import json
import os
from collections import deque
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FLOOR, WALL, STAR, HERO, WIN = (
    bytes.fromhex(c) for c in ("222936", "59667C", "FFCE45", "5CF0CD", "6DF07A")
)
DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.build = Path(tmp.name)
        cls.exe = cls.build / ("demo.exe" if os.name == "nt" else "demo")
        cc = ["zig", "cc"] if os.name == "nt" else ["cc"]
        env = os.environ.copy()
        for key in ("TMP", "TEMP", "TMPDIR", "ZIG_LOCAL_CACHE_DIR"):
            env[key] = str(cls.build / key)
            Path(env[key]).mkdir()
        # Reuse the toolchain cache, not application outputs, across clean builds.
        subprocess.run(
            cc
            + [
                "-std=c11",
                "-DNERO_TEST_STEP",
                "-Wall",
                "-Wextra",
                "-Werror",
                str(ROOT / "native/nero.c"),
                str(ROOT / "demo/main.c"),
                "-o",
                str(cls.exe),
            ],
            cwd=cls.build,
            env=env,
            check=True,
            timeout=120,
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=self.build)
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        self.proc = subprocess.Popen(
            [str(self.exe)],
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.frame = 0
        self.send("observe")

    def stop(self):
        if self.proc.poll() is None:
            try:
                out, err = self.proc.communicate("quit\n", timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.communicate()
                raise
            self.assertEqual(self.proc.returncode, 0, err)
            self.assertEqual(out, "")

    def send(self, action):
        self.proc.stdin.write(action + "\n")
        self.proc.stdin.flush()
        self.state = json.loads(self.proc.stdout.readline())
        self.frame += 1
        self.assertEqual(self.state["frame_id"], self.frame)
        self.assertEqual(self.state["heartbeat"], self.frame)
        self.assertEqual(self.state["source"], "host")
        self.assertGreaterEqual(self.state["fps"], 0)
        raw = (self.cwd / "frame.ppm").read_bytes()
        header = b"P6\n480 270\n255\n"
        self.assertTrue(raw.startswith(header))
        self.rgb = raw[len(header) :]
        self.assertEqual(len(self.rgb), 480 * 270 * 3)
        return self.state

    def pixel(self, x, y):
        i = (y * 480 + x) * 3
        return self.rgb[i : i + 3]

    def grid(self):
        cells = {
            (x, y): self.pixel(64 + 32 * x, 46 + 32 * y)
            for y in range(7)
            for x in range(12)
        }
        self.assertLessEqual(set(cells.values()), {FLOOR, WALL, STAR, HERO})
        self.assertEqual(list(cells.values()).count(HERO), 1)
        return cells

    def digit(self, i):
        return tuple(
            "".join(
                "1"
                if self.pixel(262 + 20 * i + 5 * x, 118 + 5 * y)
                == bytes.fromhex("F6F5F3")
                else "0"
                for x in range(3)
            )
            for y in range(5)
        )

    def test_menu_settings_counter_restart(self):
        self.assertEqual(self.state["scene"], "menu")
        self.assertEqual(self.state["background"], 0)
        self.assertEqual(self.pixel(28, 65), bytes.fromhex("E54451"))
        # The first streak is still offscreen. The second moves one pixel
        # per 17 ms fixture step in this uncovered strip, independent of I/O.
        streak = bytes.fromhex("30343F")
        self.assertEqual(self.pixel(16, 59), streak)
        self.assertNotEqual(self.pixel(30, 60), streak)
        self.send("observe")
        self.assertNotEqual(self.pixel(16, 59), streak)
        self.assertEqual(self.pixel(30, 60), streak)
        self.assertEqual(self.send("cross")["scene"], "settings")
        old = self.pixel(0, 0)
        self.assertEqual(self.send("right")["background"], 1)
        self.assertNotEqual(self.pixel(0, 0), old)
        self.assertEqual(self.send("circle")["scene"], "menu")
        self.send("down")
        self.assertEqual(self.pixel(28, 112), bytes.fromhex("E54451"))
        zero = ("111", "101", "101", "101", "111")
        one = ("010", "110", "010", "010", "111")
        self.assertEqual(self.digit(0), zero)
        self.assertEqual(self.send("cross")["counter"], 1)
        self.assertEqual(self.digit(0), one)
        for n in range(2, 11):
            self.assertEqual(self.send("cross")["counter"], n)
        self.assertEqual((self.digit(0), self.digit(1)), (one, zero))
        self.stop()
        self.start()
        self.assertEqual(self.state["background"], 1)
        self.assertEqual(self.state["counter"], 0)
        self.assertEqual(self.pixel(0, 0), bytes.fromhex("162B32"))

    @staticmethod
    def path(cells):
        origin = next(k for k, v in cells.items() if v == HERO)
        queue = deque([(origin, [])])
        seen = {origin}
        while queue:
            pos, route = queue.popleft()
            if cells[pos] == STAR:
                return route
            for action, (dx, dy) in DIRECTIONS.items():
                dest = pos[0] + dx, pos[1] + dy
                if dest not in seen and cells.get(dest, WALL) != WALL:
                    seen.add(dest)
                    queue.append((dest, route + [action]))
        raise AssertionError("No reachable gold star in the rendered board")

    def assert_footer(self, action):
        # Read the rendered letters, not the scene name or game state.
        letters = {
            "P": "75744",
            "A": "25755",
            "U": "55557",
            "S": "74717",
            "E": "74647",
            "R": "75765",
            "M": "57755",
            " ": "00000",
            "C": "74447",
            "I": "72227",
            "L": "44447",
        }
        ink = bytes.fromhex("AFBACC")
        for i, char in enumerate("CIRCLE " + action + " "):
            for row, mask in enumerate(letters[char]):
                observed = sum(
                    1 << (2 - col)
                    for col in range(3)
                    if self.pixel(48 + i * 8 + col * 2, 257 + row * 2) == ink
                )
                self.assertEqual(observed, int(mask), (action, i, char, row))

    def test_both_layouts_by_pixels(self):
        walls = []
        for layout, choice in enumerate(("left", "right")):
            self.assertEqual(self.send("triangle")["scene"], "game_menu")
            self.assertEqual(self.send(choice)["scene"], "game_menu")
            self.assertEqual(self.state["layout"], layout)
            self.assertEqual(self.send("up")["scene"], "game_menu")
            self.assertEqual(self.send("cross")["scene"], "play")
            cells = self.grid()
            self.assertEqual(list(cells.values()).count(STAR), 3)
            walls.append({k for k, v in cells.items() if v == WALL})
            self.assertTrue(walls[-1])
            self.send("left")
            self.assertEqual(self.grid(), cells)
            self.assert_footer("PAUSE")
            self.assertEqual(self.send("circle")["scene"], "pause")
            self.assert_footer("RESUME")
            self.assertEqual(self.send("circle")["scene"], "play")
            self.assertEqual(self.send("circle")["scene"], "pause")
            self.send("right")
            self.assertEqual(self.send("cross")["scene"], "play")
            self.assertEqual(self.grid(), cells)
            for collected in range(1, 4):
                for action in self.path(cells):
                    x, y = next(k for k, v in cells.items() if v == HERO)
                    dx, dy = DIRECTIONS[action]
                    self.assertNotEqual(self.pixel(8, 8), WIN)
                    self.send(action)
                    cells = self.grid()
                    self.assertEqual(cells[x + dx, y + dy], HERO)
                self.assertEqual(list(cells.values()).count(STAR), 3 - collected)
                self.assertEqual(self.state["stars"], collected)
            self.assertEqual(self.pixel(8, 8), WIN)
            self.assertEqual(self.state["scene"], "victory")
            self.assert_footer("MAPS")
            button = "circle" if layout else "cross"
            self.assertEqual(self.send(button)["scene"], "game_menu")
            self.assertEqual(self.state["stars"], 0)
        self.assertNotEqual(*walls)


if __name__ == "__main__":
    unittest.main()
