"""Exercise timed controls in the native SDL app over MCP. No console access."""
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_stdio import ROOT, call, client, rpc, unpack, verify_labels


def native_checks():
    # Real C parser and state, plus a separate native SDL process for timeouts.
    from integration.channel import HostChannel
    from integration.pad import Pad
    from integration.session import Session, digest
    with TemporaryDirectory() as temp:
        env = dict(PATH='/usr/bin:/bin', HOME=temp, TMPDIR=temp, XDG_DATA_HOME=temp,
                   SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', LC_ALL='C')
        flags = shlex.split(sp.check_output(['pkg-config', '--cflags', '--libs', 'sdl2'],
                                          text=True, env=env, cwd=temp, timeout=10))
        exe = Path(temp) / 'check-gesture'
        build = '0123456789abcdef'
        # The harness can inspect native state at press time, not just the final pixels.
        harness = r"""
#define main demo_main
#include "demo/prospero.c"
#undef main
#include <assert.h>
int main(int argc, char **argv) {
    if (argc > 1) return demo_main(argc, argv);
    nero_init(&app, NULL);
    strcpy(channel.session, "0123456789abcdef");
    channel.frame = 19;
    char good[] = "PAD 0123456789abcdef 00000013 ff0f00c864637fff07d0\n";
    channel.used = sizeof good - 1;
    for (size_t i = 0; i < channel.used; ++i) {
        memcpy(channel.line, good, sizeof good);
        channel.line[i] = '\0';
        channel.available = 1;
        assert(!begin_gesture(0) && !channel.available && !app.input_active);
    }
    memcpy(channel.line, good, sizeof good);
    channel.available = 1;
    assert(!begin_gesture(2001));
    assert(!begin_gesture(0));
    channel.available = 1;
    assert(begin_gesture(1));
    assert(app.pad.buttons == 0xff0f && app.pad.hold_ms == 2000);
    assert(app.pad.lx == -100 && app.pad.ly == 100 && app.pad.rx == 0 && app.pad.ry == -1);
    assert(app.pad.l2 == 127 && app.pad.r2 == 255 && app.input_active);
    assert(!nero_pad_begin(&app, app.pad));
    nero_release_all(&app);
    assert(!app.pad.buttons && !app.pad.hold_ms && !app.input_active);
    assert(!app.pad.lx && !app.pad.ly && !app.pad.rx && !app.pad.ry && !app.pad.l2 && !app.pad.r2);
    NeroPad p = {.buttons=NP_UP | NP_DOWN, .hold_ms=10};
    assert(!nero_pad_begin(&app, p));
    p.buttons = NP_RIGHT; p.rx = 101;
    assert(!nero_pad_begin(&app, p));
    p.rx = 0; p.hold_ms = 2001;
    assert(!nero_pad_begin(&app, p));
    p.hold_ms = 1600;
    assert(nero_pad_begin(&app, p));
    nero_tick(&app, NERO_WATCHDOG_MS);
    assert(!app.input_active && !app.pad.buttons);
    return 0;
}
"""
        sp.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-I', ROOT,
                f'-DNERO_BUILD="{build}"', '-DNERO_FRAME_SOURCE="host"', ROOT / 'native/nero.c',
                '-x', 'c', '-', '-o', exe, *flags], input=harness, text=True, check=True,
               cwd=temp, env=env, timeout=60)
        sp.run([exe], cwd=temp, env=env, check=True, timeout=10)
        for cancel in (True, False):
            with sp.Popen([exe, '--nero-private-pipe-v1'], cwd=temp, env=env, bufsize=0,
                          stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL) as child:
                try:
                    link = HostChannel(child, build, digest(exe))
                    session = Session(link, link.identity, test_host=True)
                    stop = threading.Event()
                    start = session.execute(dict(operation='capture'), time.monotonic()+2, stop)
                    gesture = Pad(start['frame']['frame_id'], buttons=('cross',), hold_ms=1800)
                    timer = threading.Timer(0.12, stop.set)
                    if cancel:
                        timer.start()
                    begin = time.monotonic()
                    try:
                        result = session.execute(dict(operation='pad', scope='paired_app', pad=gesture),
                                                 begin + (2.5 if cancel else 0.15), stop)
                    finally:
                        timer.cancel()
                    assert result == {'ok': False, 'error': 'cancelled' if cancel else 'timeout'}, result
                    assert not session.paired and child.wait(1) == 0
                    assert time.monotonic() - begin < 1.5
                finally:
                    if child.poll() is None:
                        child.kill()


def permission_checks():
    # Synthetic launcher and frames, real OS pipes. Never a physical-console result.
    from dataclasses import replace
    import os
    from types import SimpleNamespace
    from unittest.mock import patch
    import startrail
    from test_paired import Security
    from security.paired import Required
    from integration.pad import Pad

    for grant in ('absent', 'mismatch', 'allowed'):
        case = Security()
        case.setUp()
        case.picture()
        peer = case.identity
        transcript = []
        errors = []
        workers = []
        if grant == 'allowed':
            case.stub.pair = replace(case.pair, permissions=Required | {'pad'})

        def serve(reader, writer):
            try:
                with reader, writer:
                    for command in reader:
                        transcript.append(command)
                        time.sleep(.015)
                        writer.write(case.stub.read(peer, len(transcript)-1, None, None))
                        writer.flush()
            except Exception as exc:
                errors.append(type(exc).__name__)

        def start(app, payload, digest, args, end, stop):
            assert case.lock.is_file() and digest == case.art
            rd, wr = os.pipe()
            back, send = os.pipe()
            pipe = SimpleNamespace(stdin=os.fdopen(wr, 'wb', 0), stdout=os.fdopen(back, 'rb', 0),
                                   poll=lambda: None)
            case.addCleanup(pipe.stdin.close)
            case.addCleanup(pipe.stdout.close)
            worker = threading.Thread(target=serve, args=(os.fdopen(rd, 'rb'), os.fdopen(send, 'wb')),
                                      daemon=True)
            workers.append(worker)
            worker.start()
            return pipe, digest

        def use(bridge):
            enabled = grant == 'allowed'
            assert any(t['name'] == 'pad' for t in bridge.tools()) == enabled
            act = dict(version=1, operation='pad', buttons=['cross'], image=True, frame_id=2)
            assert not bridge.dispatch(act, case.stop)[0]['ok']
            look = dict(version=1, operation='capture', image=True)
            shot, images = bridge.dispatch(look, case.stop)
            assert shot['frame']['frame_id'] == 2 and images
            result, images = bridge.dispatch(act, case.stop)
            if enabled:
                assert result['ok'] and images and result['frame']['frame_id'] == 3
                assert bridge.dispatch(act, case.stop)[0]['error'] == 'stale_frame'
            else:
                assert result['error'] == 'unsupported' and not images

        case.stub.launch_pipes = start
        try:
            with patch.object(startrail.server, 'serve', side_effect=use):
                try:
                    startrail.serve_device(case.pair.device, [(case.pair.device, case.stub, True)],
                                           case.root, case.lock, case.report, case.folder, case.art,
                                           case.stop, pad=grant != 'absent')
                    assert grant != 'mismatch'
                except PermissionError:
                    assert grant == 'mismatch' and 'checkpoint' not in case.stub.calls
            for worker in workers:
                worker.join(1)
                assert not worker.is_alive()
            assert not errors and not case.lock.exists()
            expected = [] if grant == 'mismatch' else [b'LOOK\n', b'LOOK\n']
            if grant == 'allowed':
                expected.append(Pad(2, ('cross',)).wire(peer.session))
            assert transcript == expected
        finally:
            case.doCleanups()


def check(out):
    out.mkdir(parents=True, exist_ok=False)
    frames = []
    with client(False) as p:
        assert all(t['name'] != 'pad' for t in rpc(p, 620, 'tools/list')['tools'])
    with client(True) as p:
        tools = rpc(p, 621, 'tools/list')['tools']
        assert any(t['name'] == 'pad' for t in tools), 'No native pad capability'
        assert 'pad' in call(p, 'capabilities')[0]['capabilities']
        steps = [('menu', {}), ('settings', dict(buttons=['cross', 'l1'], hold_ms=140)),
                 ('lagoon', dict(rx=90, ry=4)), ('left', dict(lx=-100, ly=-6)),
                 ('trigger', dict(r2=245)), ('neutral', dict(l2=170))]
        last = 0
        for name, action in steps:
            start = time.monotonic()
            if not action:
                result, images = call(p, 'capture', image=True)
            else:
                result, images = call(p, 'pad', frame_id=last, image=True, **action)
            elapsed = (time.monotonic() - start) * 1000
            assert result['ok'] and len(images) == 1, result
            assert elapsed >= action.get('hold_ms', 0) - 2
            shot = result['frame']
            assert shot['frame_id'] > last and shot['source'] == 'host'
            data = base64.b64decode(images[0]['data'], validate=True)
            pixels = unpack(data)
            assert sha256(b'P6\n480 270\n255\n' + pixels).hexdigest() == shot['sha256']
            expected = {'trigger': 'lagoon', 'left': 'settings', 'neutral': 'settings'}.get(name, name)
            verify_labels(expected, pixels)
            (out / (name + '.png')).write_bytes(data)
            frames.append(dict(shot, picture=name+'.png', action=action, expected=expected,
                               observed='matched glyphs', elapsed_ms=round(elapsed, 2)))
            last = shot['frame_id']
        result, images = call(p, 'pad', buttons=['circle'], frame_id=last)
        assert not images and result['ok'] and result['frame']['frame_id'] > last
        assert not call(p, 'pad', buttons=['cross'], frame_id=last)[0]['ok']
    with client(True) as p:
        frame = call(p, 'capture')[0]['frame']['frame_id']
        for bad in ({}, dict(lx=True), dict(rx=101), dict(ry=-101), dict(l2=-1), dict(r2=256),
                    dict(buttons=['no']), dict(buttons=['up', 'down']), dict(buttons=['up']*2),
                    dict(lx=1, hold_ms=0), dict(lx=-1, hold_ms=2001), dict(lx=1, version=True),
                    dict(lx=1, scope='paired_app'), dict(lx=1, other=0)):
            result, images = call(p, 'pad', frame_id=frame, **bad)
            assert result.get('error') == 'invalid' and not images, (bad, result)
        assert call(p, 'pad', frame_id=frame, lx=80, timeout_ms=30)[0]['error'] == 'timeout'
        assert call(p, 'pad', frame_id=frame, buttons=['cross'])[0]['ok']
    native_checks()
    permission_checks()
    report = dict(backend='host SDL', physical=False, frames=frames, compact=True,
                  invalid_rejected=True, replay_rejected=True, shutdown=['timeout', 'cancel'],
                  simulated_permissions=['absent', 'mismatch', 'allowed'])
    (out / 'pad.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    print('PASS host pad:', len(frames), 'pictures, build', frames[0]['build'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    check(parser.parse_args().evidence)
