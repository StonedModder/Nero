"""Check the actual Star Trail entry point with SDL offscreen. No console access."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import shlex
from statistics import median
import subprocess as sp
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "mcp"), str(ROOT / "tests/integration")]
from check_loop import check_counter, score  # noqa: E402
import core  # noqa: E402
from integration.channel import HostChannel  # noqa: E402
from integration.pilot import Pilot  # noqa: E402
from integration.session import Session, digest  # noqa: E402
from integration.picture import png  # noqa: E402


def check(out, temp):
    out.mkdir(exist_ok=False, parents=True)
    for part in ("originals", "pictures", "logs"):
        (out / part).mkdir()
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=temp,
        TMPDIR=temp,
        XDG_DATA_HOME=temp,
        SDL_VIDEODRIVER="dummy",
        SDL_AUDIODRIVER="dummy",
        LC_ALL="C",
    )
    names = ["native/nero.h", "native/nero.c", "demo/prospero.c"]
    sources = {p: digest(ROOT / p) for p in names}
    build = sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()[:16]
    libs = shlex.split(
        sp.check_output(
            ["pkg-config", "--cflags", "--libs", "sdl2"],
            cwd=temp,
            text=True,
            timeout=10,
            env=env,
        )
    )
    exe = Path(temp) / "star-trail"
    guard = Path(temp) / "test-guard"
    for main, binary in [
        (ROOT / "tests/bridge/test_guard.c", guard),
        (ROOT / names[-1], exe),
    ]:
        sp.run(
            [
                "cc",
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                f'-DNERO_BUILD="{build}"',
                '-DNERO_FRAME_SOURCE="host"',
                ROOT / names[1],
                main,
                "-o",
                binary,
                *libs,
            ],
            cwd=temp,
            env=env,
            check=True,
            timeout=60,
        )
    contract = sp.check_output([guard], cwd=temp, env=env, timeout=5, text=True).strip()
    assert contract.startswith("PASS guard ") and int(contract.split()[2]) > 100
    artifact = digest(exe)
    assert build.encode() in exe.read_bytes()
    timeline = []
    maps = []
    latencies = []

    @contextmanager
    def child(label, enabled=True, environment=env):
        assert digest(exe) == artifact
        args = [str(exe)] + (["--nero-private-pipe-v1"] if enabled else [])
        with (out / "logs" / (label + ".log")).open("xb") as log:
            p = sp.Popen(
                args,
                env=environment,
                cwd=temp,
                stdin=sp.PIPE,
                stdout=sp.PIPE,
                stderr=log,
                bufsize=0,
                close_fds=True,
            )
            assert p.stdin and p.stdout
            try:
                yield p
            finally:
                p.stdin.close()
                if p.poll() is None and not enabled:
                    p.terminate()
                try:
                    assert p.wait(10) == 0
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait(3)
                    p.stdout.close()

    @contextmanager
    def launch(label):
        frames, buffer = [], []
        with child(label) as p:
            start = time.perf_counter()
            link = HostChannel(p, build, artifact)
            active = Session(link, link.identity, test_host=True)
            core.bind(active)

            def call(req, cancel):
                nonlocal start
                if req["operation"] == "input":
                    start = time.perf_counter()
                return core.dispatch(req, cancel)

            def save(button, shot):
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                if button:
                    latencies.append(elapsed)
                f = shot.frame
                assert link.last == shot and f.source == "host" and not f.blank()
                name = f"{label}-{len(frames) + 1:03d}-{button or 'launch'}"
                frames.append(f)
                assert len(frames) < 82
                buffer.append((name, f, link.raw))
                timeline.append(
                    dict(
                        **shot.compact(),
                        session=shot.session,
                        scene=shot.scene,
                        background=shot.background,
                        counter=shot.counter,
                        stars=shot.stars,
                        action=button,
                        response_ms=elapsed,
                        picture=name + ".png",
                    )
                )

            try:
                yield Pilot(active, call, save), frames
            finally:
                core.disconnect()
                link.close()
                for name, frame, raw in buffer:
                    (out / "originals" / (name + ".frame")).write_bytes(raw)
                    (out / "pictures" / (name + ".png")).write_bytes(png(frame))
        rows = [
            json.loads(row)
            for row in (out / "logs" / (label + ".log")).read_text().splitlines()
        ]
        assert rows[-1]["event"] == "stopped"
        assert sum(r["event"] == "tap_released" for r in rows) == len(frames) - 1

    # No settings directory: a private channel should still deliver live frames.
    # An ordinary file cannot contain SDL's per-app folder, even as root.
    file_only = Path(temp) / "not-a-folder"
    file_only.write_bytes(b"unchanged")
    blocked = dict(env, HOME=str(file_only), XDG_DATA_HOME=str(file_only))
    samples = out / "no-folder"
    samples.mkdir()

    def capture_sample(name, link):
        assert link.last is not None and link.raw is not None
        assert link.last.frame.pixel(0, 0) == (21, 24, 31)
        (samples / (name + ".frame")).write_bytes(link.raw)
        (samples / (name + ".png")).write_bytes(png(link.last.frame))

    with child("no-folder", environment=blocked) as p:
        link = HostChannel(p, build, artifact)
        try:
            cancel = threading.Event()
            ident = link.identity
            assert int(ident.session, 16) != 0
            link.read(ident, 0, time.monotonic() + 3, cancel)
            assert link.last is not None
            assert link.last.scene == "menu" and not link.last.frame.blank()
            capture_sample("menu", link)
            for button in ("cross", "right"):
                previous = link.last.frame.frame_id
                link.tap(ident, previous, button, time.monotonic() + 3, cancel)
                link.read(ident, previous, time.monotonic() + 3, cancel)
                assert link.last is not None
                assert link.last.scene == "settings" and not link.last.frame.blank()
                capture_sample(button, link)
            assert link.last is not None and link.last.background == 0
        finally:
            link.close()
    events = [
        json.loads(line)["event"]
        for line in (out / "logs/no-folder.log").read_text().splitlines()
    ]
    assert "first_present" in events and "capture_unavailable" not in events
    assert "settings_unavailable" in events and "settings_write_error" in events
    assert events.count("tap_released") == 2 and events[-1] == "stopped"
    assert not {"settings_saved", "frame_saved", "display_error"}.intersection(events)
    assert file_only.read_bytes() == b"unchanged"
    assert not list(Path(temp).rglob("settings.dat*"))
    assert not list(Path(temp).rglob("Nero.frame*"))

    with launch("menu") as (pilot, frames):
        initial = pilot.step()
        assert initial.scene == "menu" and initial.frame.pixel(0, 0) == (21, 24, 31)
        assert pilot.step("cross").scene == "settings"
        change = pilot.step("right")
        assert change.background == 1 and change.frame.pixel(0, 0) == (22, 43, 50)
        assert pilot.step("circle").scene == "menu"
        assert pilot.step("down").frame.pixel(22, 110) == (246, 245, 243)
        counter = pilot.step("cross")
        check_counter(counter.frame)
        assert counter.counter == 1
    layouts = []
    for label, side in [("passage", "left"), ("switchback", "right")]:
        with launch(label) as (pilot, frames):
            new = pilot.step()
            assert new.session != initial.session and new.background == 1
            assert new.frame.pixel(0, 0) == (22, 43, 50) and new.counter == 0
            assert pilot.step("triangle").scene == "game_menu"
            pilot.step(side)
            assert pilot.step("cross").scene == "play"
            assert pilot.step("circle").scene == "pause"
            assert pilot.step("circle").scene == "play"
            start = len(frames) - 1
            moves = pilot.collect_three()
            assert moves == len(frames) - start - 1
            layouts.append(score(frames[start:]))
            maps.append(
                dict(layout=label, moves=moves, victory=timeline[-1]["picture"])
            )
            pilot.stop()
            assert not pilot.session.paired
    assert layouts[0] != layouts[1] and len({r["session"] for r in timeline}) == 3
    assert not list(Path(temp).rglob("Nero.frame"))
    with child("default", False) as p:
        p.stdin.write(b"LOOK\n")
        limit = time.monotonic() + 5
        while not list(Path(temp).rglob("Nero.frame")) and time.monotonic() < limit:
            time.sleep(0.04)
        assert list(Path(temp).rglob("Nero.frame"))
        assert not select.select([p.stdout], [], [], 0.25)[0] and p.poll() is None
    with child("blocked-reader") as p:
        p.stdin.write(b"LOOK\n")
        assert p.wait(10) == 0
    with child("bad-line") as p:
        p.stdin.write(b"LOOK\x00\n")
        assert p.wait(8) == 0 and not p.stdout.read()
    for label in ("stale", "replay"):
        with child(label) as p:
            link = HostChannel(p, build, artifact)
            session = Session(link, link.identity, test_host=True)
            assert session.execute(
                {"operation": "capture"}, time.monotonic() + 2, threading.Event()
            )["ok"]
            old = session.latest
            assert old is not None
            line = f"TAP {old.session} {old.frame.frame_id} cross\n".encode()
            if label == "stale":
                time.sleep(2.1)
            else:
                link.tap(
                    link.identity,
                    old.frame.frame_id,
                    "cross",
                    time.monotonic() + 2,
                    threading.Event(),
                )
            os.write(p.stdin.fileno(), line)
            assert p.wait(2) == 0
            session.release_all()
        log = (out / "logs" / (label + ".log")).read_text()
        assert log.count("tap_released") == int(label == "replay")
    assert sources == {p: digest(ROOT / p) for p in names}
    result = dict(
        source="host",
        entry="demo/prospero.c",
        build=build,
        sha256=artifact,
        contract=contract,
        games=maps,
        frames=len(timeline),
        actions=len(latencies),
        median_ms=median(latencies),
        max_ms=max(latencies),
        persisted=True,
        private_capture_without_folder=True,
        rejected=[
            "focus loss",
            "default off",
            "blocked reader",
            "bad line",
            "stale",
            "replay",
        ],
    )
    for name, value in [("timeline", timeline), ("summary", result)]:
        (out / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence",
        type=Path,
        required=True,
        help="New folder outside the source tree",
    )
    dest = parser.parse_args().evidence.resolve()
    if dest.is_relative_to(ROOT):
        raise SystemExit("Keep private pictures outside the source tree")
    with tempfile.TemporaryDirectory(prefix="nero-entry-") as temp:
        check(dest, temp)
