"""Test Nero's SDL event handling offscreen in an empty temporary directory."""
from pathlib import Path
import argparse
import hashlib
import time
import json
import os
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def check(evidence=None):
    with tempfile.TemporaryDirectory(prefix='nero-view-') as folder:
        env = dict(PATH='/usr/bin:/bin', HOME=folder, TMPDIR=folder,
                   SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', LC_ALL='C')
        def run(argv):
            result = subprocess.run(argv, cwd=folder, env=env, timeout=40, text=True,
                                    stdin=subprocess.DEVNULL, capture_output=True)
            if result.returncode:
                raise RuntimeError(result.stderr[-1600:] or f'Command exited {result.returncode}')
            return result

        flags = run(['pkg-config', '--cflags', '--libs', 'sdl2']).stdout
        exe = os.path.join(folder, 'check-view')
        run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                        ROOT / 'native/nero.c', ROOT / 'tests/native/test_frontend.c',
                        '-o', exe, *shlex.split(flags)])
        started = time.time_ns() // 1_000_000
        result = run([exe])
        records = [json.loads(line) for line in result.stderr.splitlines()]
        events = {item['event'] for item in records}
        if not {'ready', 'settings_saved', 'settings_write_error', 'controller_lost'} <= events:
            raise RuntimeError('Missing state transitions')
        if not result.stdout.startswith('PASS:') or any(item['build'] != 'frontend-test' for item in records):
            raise RuntimeError('Unexpected test build')
        frames: list[dict] = []
        for name, scene, background, action in [('before', 'menu', 0, 'Launch'),
                                                  ('after', 'settings', 1, 'Cross then Right')]:
            data = (Path(folder) / (name + '.frame')).read_bytes()
            header, pixels = data.split(b'\n', 1)
            item = json.loads(header)
            expected = dict(version=1, source='host', build='frontend-test', width=480,
                            height=270, format='RGB24', scene=scene, background=background)
            if not expected.items() <= item.items() or len(pixels) != 480*270*3:
                raise RuntimeError('Saved pixels and state disagree')
            if not started <= item['captured_ms'] <= time.time_ns() // 1_000_000:
                raise RuntimeError('Capture timestamp outside run')
            frames.append({**item, 'action': action, 'expected': expected, 'file': name+'.frame',
                           'sha256': hashlib.sha256(data).hexdigest()})
        before, after = frames
        if before['session'] != after['session'] or before['frame_id'] >= after['frame_id']:
            raise RuntimeError('Frame sequence is stale or from another run')
        if before['beat'] >= after['beat'] or before['captured_ms'] > after['captured_ms']:
            raise RuntimeError('Heartbeat or clock went backwards')
        if events & {'capture_open_error', 'capture_clock_error', 'capture_write_error'}:
            raise RuntimeError('Could not save the app picture')
        if evidence:
            evidence.mkdir(exist_ok=False)
            for item in frames:
                (evidence / item['file']).write_bytes((Path(folder) / item['file']).read_bytes())
            sources = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in
                       ('native/nero.c', 'native/nero.h', 'demo/prospero.c', 'tests/native/test_frontend.c',
                        'tests/native/check_frontend.py')}
            report = dict(classification='host', source_sha256=sources, frames=frames,
                          executable_sha256=hashlib.sha256(Path(exe).read_bytes()).hexdigest())
            (evidence / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
        print(result.stdout.strip(), len(records), 'events; host only')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path)
    check(parser.parse_args().evidence)
