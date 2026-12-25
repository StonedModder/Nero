"""A repeatable PC demonstration using only a disposable copy of Star Trail."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    'native/nero.c', 'native/nero.h', 'demo/prospero.c',
    'tests/integration/view.c', 'tests/integration/check_loop.py',
    'tests/clients/compare.py', 'adapters/frames.py', 'adapters/controls.py',
    'integration/picture.py', 'integration/pilot.py', 'integration/session.py',
    'integration/pad.py', 'mcp/core.py',
)
DRAW = b'number(p, 260, 116, 5, a->counter, WHITE);'
FAULT = DRAW.replace(b'counter,', b'counter + 1u,')


def snapshot():
    source = {}
    for name in FILES:
        p = ROOT / name
        if not p.is_file() or p.resolve() != p or p.stat().st_size > 1_000_000:
            raise ValueError('Restore the complete source preview: ' + name)
        source[name] = p.read_bytes()
    if source[FILES[0]].count(DRAW) != 1 or FAULT in source[FILES[0]]:
        raise ValueError('Use an unchanged Star Trail source preview.')
    return source


def verify(before, after, result):
    if not (before['shown'] == 2 and after['shown'] == 1
            and before['counter'] == after['counter'] == 1
            and before['action'] == after['action'] == 'cross'
            and before['frame'] == after['frame'] == 6
            and before['background'] == after['background'] == 1
            and before['build'] != after['build'] == result['build']
            and result['attempted'] == result['passed'] == 2
            and [g['map'] for g in result['games']] == ['passage', 'switchback']):
        raise ValueError('Unexpected counter, build or game result. Check the saved evidence.')


def run(folder):
    if not sys.platform.startswith('linux'):
        raise ValueError('Open the full Nero source folder in Ubuntu (WSL) to run the PC demo.')
    if not __debug__:
        raise ValueError('Run without Python optimization.')
    if not all(shutil.which(t, path='/usr/bin:/bin') for t in ('cc', 'pkg-config')):
        raise ValueError('Ubuntu needs a C compiler, pkg-config and SDL2 development files.')
    parent = folder.parent.resolve(strict=True)
    if (not folder.name or folder.name in ('.', '..') or not parent.is_dir()
            or parent.is_relative_to(ROOT)):
        raise ValueError('Choose a new folder outside Nero with an existing parent.')
    out = parent / folder.name
    source = snapshot()
    try:
        out.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError('Evidence folder already exists. Use a new name.') from None

    with TemporaryDirectory(prefix='practice-', dir=out) as location:
        work = Path(location)
        for name, body in source.items():
            p = work / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(body)
        entry = work / FILES[0]
        clean = source[FILES[0]]

        def invoke(script, *args, fault=False):
            env = dict(PATH='/usr/bin:/bin', HOME=location, TMPDIR=location, LC_ALL='C')
            r = subprocess.run([sys.executable, '-IB', script, *args], cwd=work,
                               stdin=subprocess.DEVNULL, env=env, capture_output=True,
                               text=True, timeout=150)
            if fault:
                expected = 'AssertionError: Counter should show 1, read rows [7, 1, 7, 4, 7]'
                if r.returncode == 1 and r.stderr.rstrip().endswith(expected):
                    (out / 'expected-failure.txt').write_text(expected + '\n', encoding='utf8')
                    return
            elif not r.returncode:
                return json.loads(r.stdout)
            (out / 'error.txt').write_text(r.stderr[-4000:], encoding='utf8')
            raise ValueError('Demo stopped. Check error.txt and Ubuntu SDL2 setup. Use a new folder.')

        entry.write_bytes(clean.replace(DRAW, FAULT))
        invoke(FILES[4], '--evidence', out / 'before', fault=True)
        entry.write_bytes(clean)
        result = invoke(FILES[4], '--evidence', out / 'after')
        costs = invoke(FILES[5], out / 'before', out / 'after')
        pair = json.loads(costs['compact'])
        verify(pair['before'], pair['after'], result)
        if snapshot() != source or result['sources'][FILES[0]] != sha256(clean).hexdigest():
            raise ValueError('Source changed during test. Reopen a clean copy.')
    report = dict(source='host SDL', physical=False, counter=pair,
                  fix='Removed the extra one from the displayed count.',
                  games=result['games'], frames_after=result['frames'],
                  text_bytes=costs['text_bytes'], png_bytes=costs['png_bytes'])
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    return json.dumps(report, separators=(',', ':'))
