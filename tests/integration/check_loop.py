"""Run Star Trail's native SDL event path and independently score captured pixels.

Linux / WSL test only. Does not deploy, pair, access a console or use a real pad.
"""

from __future__ import annotations
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import select
import shlex
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "mcp")]
import core  # noqa: E402
from integration.picture import png  # noqa: E402
from integration.pilot import Pilot  # noqa: E402
from integration.session import Session, Identity, digest, verify_build  # noqa: E402


class LocalView:
    def __init__(self, p, build, exe, cwd):
        self.proc = p
        self.cwd = cwd
        self.closed = False
        session, self.id = self.ack(time.monotonic() + 4)
        self.identity = Identity("host", "Nero.StarTrail", build, session, exe)

    def ack(self, deadline):
        if not select.select(
            [self.proc.stdout], [], [], max(0, deadline - time.monotonic())
        )[0]:
            raise TimeoutError
        line = self.proc.stdout.readline(64).split()
        if len(line) != 2:
            raise ConnectionError("View stopped. See the SDL log.")
        return line[0].decode("ascii"), int(line[1])

    def active(self, ident, deadline, cancel):
        return (
            not self.closed
            and self.proc.poll() is None
            and self.identity == ident
            and time.monotonic() < deadline
            and not cancel.is_set()
        )

    def read(self, ident, after, deadline, cancel):
        if not self.active(ident, deadline, cancel) or after >= self.id:
            raise ConnectionError
        self.raw = (self.cwd / "Nero.frame").read_bytes()
        return self.raw

    def tap(self, ident, frame, button, deadline, cancel):
        if not self.active(ident, deadline, cancel) or frame != self.id:
            raise ConnectionError
        self.proc.stdin.write(f"{frame} {button}\n".encode("ascii"))
        self.proc.stdin.flush()
        session, self.id = self.ack(deadline)
        if session != ident.session or self.id != frame + 1:
            raise ConnectionError

    def release(self, ident):
        assert self.identity == ident
        self.closed = True


def score(frames):
    """Read only tile colors, not game state, predicted route or production solver."""
    walls = remaining = previous = None
    for index, frame in enumerate(frames):
        colors = {
            (x, y): frame.pixel(64 + x * 32, 46 + y * 32)
            for x in range(12)
            for y in range(7)
        }
        assert set(colors.values()) <= {
            (92, 240, 205),
            (89, 102, 124),
            (255, 206, 69),
            (34, 41, 54),
        }
        (hero,) = [pos for pos, color in colors.items() if color == (92, 240, 205)]
        barrier = {pos for pos, color in colors.items() if color == (89, 102, 124)}
        gold = {pos for pos, color in colors.items() if color == (255, 206, 69)}
        if previous is None:
            assert len(gold) == 3 and barrier
            walls, remaining = barrier, gold.copy()
        else:
            assert (
                barrier == walls
                and abs(hero[0] - previous[0]) + abs(hero[1] - previous[1]) == 1
            )
            assert remaining is not None
            remaining.discard(hero)
            assert gold == remaining
        previous = hero
        assert (
            (frame.pixel(8, 8) == (109, 240, 122))
            == (not remaining)
            == (index == len(frames) - 1)
        )
    assert remaining == set()
    return walls


def check_counter(f):
    white = (246, 245, 243)
    glyph = [
        sum((f.pixel(260 + 5 * x, 116 + 5 * y) == white) << (2 - x) for x in range(3))
        for y in range(5)
    ]
    assert glyph == [2, 6, 2, 2, 7], f"Counter should show 1, read rows {glyph}"


def flush_frames(out, buffered, delay):
    """Save only after shutdown, including on failed assertions. Bound RAM per launch."""
    if not buffered:
        return
    if delay:
        # Simulate slow storage lasting longer than the picture freshness limit.
        time.sleep(2.15)
    with (out / "timeline.jsonl").open("a", encoding="utf8") as tape:
        for frame, raw, row in buffered:
            original = out / "originals" / row["original"]
            picture = out / "screenshots" / row["picture"]
            data = png(frame)
            for path, body, key in (
                (original, raw, "original_sha"),
                (picture, data, "png_sha"),
            ):
                with path.open("xb") as dest:
                    dest.write(body)
                row[key] = sha256(body).hexdigest()
                assert digest(path) == row[key]
            print(json.dumps(row), file=tape)
    buffered.clear()


def check(out, ps5=None, slow_storage=False):
    if not __debug__:
        raise SystemExit("Checks need assertions enabled.")
    out.mkdir(exist_ok=False, parents=True)
    for name in ("screenshots", "originals", "logs"):
        (out / name).mkdir()
    names = (
        "native/nero.c",
        "native/nero.h",
        "demo/prospero.c",
        "tests/integration/view.c",
    )
    inputs = {name: digest(ROOT / name) for name in names}
    build = sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()[:16]
    timeline = []
    games = []
    with tempfile.TemporaryDirectory(prefix="nero-loop-") as temp:
        folder = Path(temp)
        exe = folder / "view"
        env = dict(
            HOME=temp,
            TMPDIR=temp,
            PATH="/usr/bin:/bin",
            LC_ALL="C",
            SDL_VIDEODRIVER="dummy",
            SDL_AUDIODRIVER="dummy",
        )
        flags = subprocess.check_output(
            ["pkg-config", "--cflags", "--libs", "sdl2"],
            cwd=folder,
            env=env,
            timeout=10,
            text=True,
        )
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                f'-DNERO_BUILD="{build}"',
                ROOT / names[0],
                ROOT / names[-1],
                "-o",
                exe,
                *shlex.split(flags),
            ],
            env=env,
            cwd=folder,
            timeout=40,
            check=True,
        )
        binary = digest(exe)
        assert build.encode() in exe.read_bytes()

        @contextmanager
        def launch(label):
            assert binary == digest(exe)
            with (out / "logs" / f"{label}.log").open("xb") as log:
                buffered = []
                start = time.monotonic_ns()
                p = subprocess.Popen(
                    [exe],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=log,
                    cwd=folder,
                    env=env,
                )
                assert p.stdin is not None and p.stdout is not None
                try:
                    link = LocalView(p, build, binary, folder)
                    active = Session(link, link.identity, test_host=True)
                    core.bind(active)
                    assert core.dispatch({"version": 1, "operation": "status"})["ok"]

                    def call(req, cancel):
                        nonlocal start
                        if req["operation"] == "input":
                            start = time.monotonic_ns()
                            shot = active.latest
                            assert shot is not None and buffered
                            buffered[-1][2]["input_age_ms"] = (
                                time.time_ns() // 1_000_000 - shot.captured_ms
                            )
                        return core.dispatch(req, cancel)

                    def save(action, shot):
                        elapsed = (time.monotonic_ns() - start) / 1e6
                        f = shot.frame
                        assert link.id == f.frame_id
                        name = f"{label}-{f.frame_id:03d}-{action or 'launch'}"
                        assert len(buffered) < 80
                        row = dict(
                            shot.compact(),
                            session=shot.session,
                            scene=shot.scene,
                            original=name + ".frame",
                            picture=name + ".png",
                            action=action or "launch",
                            response_ms=round(elapsed, 3),
                        )
                        timeline.append(row)
                        buffered.append((f, link.raw, row))
                        frames.append(f)

                    frames = []
                    pilot = Pilot(active, call, save)
                    yield pilot, frames
                    pilot.stop()
                    assert link.closed and not active.paired
                    assert not core.dispatch(
                        {"version": 1, "operation": "input", "button": "right"}
                    )["ok"]
                    p.stdin.close()
                    assert p.wait(timeout=3) == 0
                finally:
                    core.disconnect()
                    if p.poll() is None:
                        p.kill()
                        p.wait(timeout=3)
                    p.stdin.close()
                    p.stdout.close()
                    assert p.poll() is not None
                    flush_frames(out, buffered, slow_storage and label == "menu")

        with launch("menu") as (pilot, frames):
            first = pilot.step()
            assert (
                first.frame.pixel(0, 0) == (21, 24, 31)
                and first.scene == "menu"
                and first.background == 0
            )
            settings = pilot.step("cross")
            assert settings.scene == "settings" and settings.frame.pixel(22, 63) == (
                246,
                245,
                243,
            )
            change = pilot.step("right")
            assert (
                change.scene == "settings"
                and change.frame.pixel(0, 0) == (22, 43, 50)
                and change.background == 1
            )
            assert pilot.step("circle").scene == "menu"
            assert pilot.step("down").frame.pixel(22, 110) == (246, 245, 243)
            count = pilot.step("cross")
            check_counter(count.frame)
            assert count.counter == 1
            reply = core.dispatch({"version": 1, "operation": "logs", "cursor": 0})
            assert reply["ok"] and reply["entries"].count("input") == 5, reply
        layouts = []
        for label, side in [("passage", "left"), ("switchback", "right")]:
            with launch(label) as (pilot, frames):
                new = pilot.step()
                assert (
                    new.session != first.session
                    and new.background == 1
                    and new.counter == 0
                    and new.frame.pixel(0, 0) == (22, 43, 50)
                )
                assert pilot.step("triangle").scene == "game_menu"
                pilot.step(side)
                assert pilot.step("cross").scene == "play"
                paused = pilot.step("circle")
                assert paused.scene == "pause" and paused.frame.pixel(106, 100) == (
                    229,
                    68,
                    81,
                )
                assert pilot.step("circle").scene == "play"
                start = len(frames) - 1
                moves = pilot.collect_three()
                assert moves == len(frames) - start - 1
                layouts.append(score(frames[start:]))
                games.append(
                    dict(map=label, moves=moves, victory=timeline[-1]["picture"])
                )
        assert layouts[0] != layouts[1] and len({r["session"] for r in timeline}) == 3
    assert inputs == {name: digest(ROOT / name) for name in names}
    summary = dict(
        classification="host SDL only; generated controller events",
        build=build,
        executable=binary,
        sources=inputs,
        games=games,
        passed=len(games),
        attempted=2,
        frames=len(timeline),
        max_ms=max(r["response_ms"] for r in timeline),
        max_input_age_ms=max(
            r["input_age_ms"] for r in timeline if "input_age_ms" in r
        ),
        slow_storage=slow_storage,
    )
    if ps5:
        directory, sha = ps5
        summary.update(
            ps5_build=verify_build(ROOT, Path(directory), sha),
            ps5_sha256=sha,
            ps5_run=False,
        )
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--evidence",
        type=Path,
        required=True,
        help="New folder for test pictures and logs",
    )
    p.add_argument("--verify-build", nargs=2, metavar=("DIR", "SHA256"))
    p.add_argument(
        "--slow-storage",
        action="store_true",
        help="Delay the first save for 2.15 seconds to test input timing",
    )
    args = p.parse_args()
    check(args.evidence, args.verify_build, args.slow_storage)
