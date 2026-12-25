"""Exercise live Star Trail over MCP stdio on Ubuntu. Does not contact a console."""
import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
from itertools import count
import json
from pathlib import Path
import select
import struct
import subprocess as sp
import sys
import time
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'mcp'), str(ROOT / 'tests/security'), str(ROOT)]


def unpack(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    chunks = []
    pos = 8
    while pos < len(data):
        length, kind = struct.unpack_from('>I4s', data, pos)
        end = pos + 8 + length
        assert zlib.crc32(data[pos+4:end]) == struct.unpack_from('>I', data, end)[0]
        chunks.append((kind, data[pos+8:end]))
        pos = end + 4
    assert pos == len(data) and [k for k, _ in chunks] == [b'IHDR', b'IDAT', b'IEND']
    assert struct.unpack('>IIBBBBB', chunks[0][1]) == (480, 270, 8, 2, 0, 0, 0)
    rows = zlib.decompress(chunks[1][1]); stride = 1441
    assert len(rows) == stride * 270 and not any(rows[::stride])
    return b''.join(rows[i+1:i+stride] for i in range(0, len(rows), stride))


def verify_labels(name, rgb):
    # Compare complete glyph silhouettes. The landscape behind them moves.
    def region(x, y, width, height):
        ink = bytes.fromhex('f6f5f3')
        mask = bytearray()
        for row in range(y, y + height):
            start = (row * 480 + x) * 3
            for off in range(start, start + width * 3, 3):
                mask.append(rgb[off:off+3] == ink)
        return sha256(mask).hexdigest()
    edit = 'bf35052bef5dfc9abf427aebc49a59e62aef54ec0feb2bfaa75ff399519ff90c'
    toggle = '8523710ce9f8444b509309291c620e9b32d68f57d63531bcabf70bc3a138c3dc'
    charcoal = '761df9e7e2d4bdfdf649dddc1e17b3c29336be47ae65f0295f4b9c6060f73e15'
    lagoon = 'f9b7d5f59ae1f561fea532d98f3691c41c3a7a017434ed6e7beeb20e723d4e54'
    assert region(22, 199, 144, 14) == (edit if name == 'menu' else toggle), 'Wrong edit prompt'
    assert region(242, 191, 94, 14) == (lagoon if name == 'lagoon' else charcoal), 'Wrong background name'


def rpc(p, key, method, **params):
    request = {'jsonrpc': '2.0', 'method': method, 'params': params}
    if key is not None:
        request['id'] = key
    p.stdin.write(json.dumps(request).encode() + b'\n'); p.stdin.flush()
    if key is None:
        return
    assert select.select([p.stdout], [], [], 20)[0], 'No MCP response'
    line = p.stdout.readline(700000)
    assert line.endswith(b'\n'), 'MCP startup failed or response truncated'
    reply = json.loads(line)
    assert reply['id'] == key and reply['jsonrpc'] == '2.0'
    if 'error' in reply:
        error = reply['error']
        code = error.get('code') if isinstance(error, dict) else None
        # Never echo server text, data, or a malformed code into the report.
        label = code if type(code) is int else 'unknown code'
        raise AssertionError(f'MCP request {key} failed: {label}')
    return reply['result']


# Reserve 0 and 1 for initialize and tools/list in each new session.
_tool_ids = count(2)


def call(p, name, **args):
    result = rpc(p, next(_tool_ids), 'tools/call', name=name, arguments=args)
    meta, *rest = result['content']
    value = json.loads(meta['text'])
    assert result['isError'] == (not value['ok'])
    return value, rest


@contextmanager
def client(live):
    args = ['startrail.py', '--host-demo'] if live else ['server.py']
    with sp.Popen([sys.executable, '-I', '-B', *args], cwd=ROOT / 'mcp',
                  stdin=sp.PIPE, stdout=sp.PIPE) as p:
        assert p.stdin is not None and p.stdout is not None
        try:
            rpc(p, 0, 'initialize', protocolVersion='2025-06-18')
            rpc(p, None, 'notifications/initialized')
            tools = rpc(p, 1, 'tools/list')['tools']
            capture = next(t for t in tools if t['name'] == 'capture')
            assert ('image' in capture['inputSchema']['properties']) == live
            yield p
        finally:
            p.stdin.close()
            try:
                code = p.wait(8)
            except sp.TimeoutExpired:
                p.kill(); p.wait(); raise
            assert code == 0, code


def check_development_binding():
    # Reuse only the security suite's isolated fake driver. Never claim hardware.
    import startrail
    from test_paired import Security
    case = Security(); case.setUp()
    try:
        def interact(bridge):
            assert case.lock.is_file()
            status, _ = bridge.dispatch({'version': 1, 'operation': 'doctor'}, case.stop)
            assert status['paired'] and status['backend'] == 'app'
            assert status['adapter_bound'] and status['connection_scope'] == 'this_server'
            image, _ = bridge.dispatch({'version': 1, 'operation': 'capture'}, case.stop)
            assert image['frame']['source'] == 'app'
        with patch.object(startrail.server, 'serve', side_effect=interact) as serve:
            startrail.serve_paired(case.driver, case.folder, case.art, case.stop)
            assert not case.lock.exists() and case.stub.calls[-2:] == ['release', 'close']
            case.stub.authenticated = False
            try:
                startrail.serve_paired(case.driver, case.folder, case.art, case.stop)
            except PermissionError:
                pass
            else:
                raise AssertionError('Invalid pairing admitted')
            assert serve.call_count == 1 and case.stub.calls.count('launch') == 1
            assert not case.lock.exists()
    finally:
        case.doCleanups()
    check_title_pipes(Security)


def check_title_pipes(Security):
    # OS pipes are real, the lifecycle and pixels are simulated. This is not a device run.
    import os
    import threading
    from types import SimpleNamespace
    from security.paired import APP, Launcher, Unavailable

    for fault in ('none', 'unpaired', 'artifact', 'host', 'build', 'session', 'focus', 'closed'):
        case = Security(); case.setUp()
        commands, errors, threads = [], [], []
        provider = case.stub
        peer = case.identity
        if fault == 'unpaired':
            provider.authenticated = False

        def title(reader, writer):
            first_ms = 0
            try:
                with reader, writer:
                    for command in reader:
                        commands.append(command)
                        if fault == 'closed':
                            return
                        raw = provider.read(peer, len(commands)-1, None, None)
                        head, pixels = raw.split(b'\n', 1)
                        fields = json.loads(head)
                        if fault == 'host':
                            fields['source'] = 'host'
                        if fault == 'build':
                            fields['build'] = '0' * 16
                        if fault == 'session' and len(commands) > 1:
                            fields['session'] = 'b' * 16
                        if len(commands) > 1:
                            fields['captured_ms'] = max(fields['captured_ms'], first_ms + 1)
                        first_ms = fields['captured_ms']
                        writer.write(json.dumps(fields).encode('ascii') + b'\n' + pixels)
                        writer.flush()
            except Exception as exc:
                errors.append(type(exc).__name__)

        def launch(app, payload, artifact, args, deadline, stop):
            assert app == APP and args == ('--nero-private-pipe-v1',) and case.lock.exists()
            assert sha256(payload).hexdigest() == case.art == artifact
            r, w = os.pipe(); a, b = os.pipe()
            child = SimpleNamespace(stdin=os.fdopen(w, 'wb', 0), stdout=os.fdopen(a, 'rb', 0),
                                    poll=lambda: None)
            case.addCleanup(child.stdin.close); case.addCleanup(child.stdout.close)
            thread = threading.Thread(target=title, args=(os.fdopen(r, 'rb'), os.fdopen(b, 'wb')), daemon=True)
            threads.append(thread); thread.start()
            return child, ('0' * 64 if fault == 'artifact' else artifact)

        provider.launch_pipes = launch
        try:
            driver = Launcher.for_pipes(provider, case.pair, case.root, case.lock, case.report)
            caught = None
            try:
                with driver.lease(APP, case.binary, case.art, time.monotonic()+4, case.stop) as (identity, link):
                    assert identity == peer and case.lock.exists()
                    end = time.monotonic()+2
                    first = link.read(identity, 0, end, case.stop)
                    assert json.loads(first.split(b'\n', 1)[0])['frame_id'] == 1
                    if fault == 'focus':
                        provider.in_focus = False
                    link.tap(identity, 1, 'left', end, case.stop)
                    second = link.read(identity, 1, end, case.stop)
                    assert json.loads(second.split(b'\n', 1)[0])['frame_id'] == 2
            except (PermissionError, Unavailable) as exc:
                caught = type(exc)
            assert caught is {'unpaired': PermissionError, 'artifact': PermissionError, 'host': Unavailable,
                              'build': Unavailable, 'session': Unavailable, 'focus': PermissionError,
                              'closed': Unavailable}.get(fault), (fault, caught)
            # On rollback the error can reach the caller while the cleanup
            # thread still owns the lock. Never remove it from the test.
            if caught is not None:
                until = time.monotonic() + 2
                while case.lock.exists() and time.monotonic() < until:
                    time.sleep(.01)
            assert not case.lock.exists() and provider.calls[-1:] == ['close'], (
                fault, provider.calls, [code for _, code in case.report.events])
            assert ('rollback' in provider.calls) == (fault not in ('none', 'unpaired'))
            assert provider.calls.count('release') == int(fault != 'unpaired')
            assert bool(threads) == (fault != 'unpaired')
        finally:
            case.doCleanups()
            for thread in threads:
                thread.join(2); assert not thread.is_alive()
        expected = [] if fault in ('unpaired', 'artifact') else [b'LOOK\n']
        if fault in ('none', 'session'):
            expected.append(f'TAP {peer.session} 1 left\n'.encode('ascii'))
        assert commands == expected and not errors, (fault, commands, errors)


def check(out):
    if out.is_relative_to(ROOT):
        raise ValueError('Choose a new folder outside the source tree')
    out.mkdir(exist_ok=False, parents=True)
    with client(False) as p:
        status, _ = call(p, 'doctor')
        assert not status['paired'] and not status['capabilities']
        assert status['adapter_bound'] is False and status['connection_scope'] == 'this_server'
        missing, _ = call(p, 'capture')
        assert missing['error'] == 'disconnected' and missing['reason'] == 'no_adapter'
        assert missing['connection_scope'] == 'this_server'
    records = []
    with client(True) as p:
        info, _ = call(p, 'doctor')
        assert info['connected'] and not info['paired'] and info['backend'] == 'host'
        assert info['input_scope'] == 'host_app'
        assert info['adapter_bound'] and info['connection_scope'] == 'this_server'
        assert call(p, 'capture', image='yes')[0]['error'] == 'invalid'
        assert call(p, 'input', button='home')[0]['error'] == 'invalid'
        assert call(p, 'input', button='cross', scope='paired_app')[0]['error'] == 'invalid'
        time.sleep(2.1)  # Client initialization can take longer than a picture's lifetime.
        meta, extra = call(p, 'capture')
        assert meta['ok'] and not extra and meta['frame']['source'] == 'host'
        prior = meta['frame']; assert prior['build']
        for name, button in [('menu', None), ('settings', 'cross'), ('lagoon', 'right'), ('left', 'left')]:
            if button:
                ack, _ = call(p, 'input', button=button)
                assert ack['ok'] and ack['scope'] == 'host_app'
            start = time.monotonic()
            data, images = call(p, 'capture', image=True)
            assert data['ok'] and len(images) == 1
            frame = data['frame']; item = images[0]
            assert item['type'] == 'image' and item['mimeType'] == 'image/png'
            raw = base64.b64decode(item['data'], validate=True); rgb = unpack(raw)
            assert frame['frame_id'] > prior['frame_id'] and frame['source'] == 'host'
            assert frame['build'] == prior['build'] and (frame['width'],frame['height']) == (480,270)
            assert sha256(b'P6\n480 270\n255\n' + rgb).hexdigest() == frame['sha256']
            assert rgb[:3] == (bytes([22,43,50]) if name == 'lagoon' else bytes([21,24,31]))
            verify_labels('settings' if name == 'left' else name, rgb)
            records.append(dict(frame, action=button or 'look', picture=name+'.png',
                                png_sha256=sha256(raw).hexdigest(), capture_ms=round((time.monotonic()-start)*1000,2)))
            (out / (name+'.png')).write_bytes(raw)
            prior = frame
        assert call(p, 'logs')[0]['entries'].count('input') == 3
        time.sleep(2.1)
        assert call(p, 'input', button='circle')[0]['error'] == 'stale_frame'
        assert not call(p, 'doctor')[0]['connected']
    check_development_binding()
    result = dict(simulated_pipe_cases=8, backend='host', physical=False, simulated_driver='allowed and denied',
                  compact=True, stale_rejected=True, actions=3, frames=records)
    (out / 'report.json').write_text(json.dumps(result, indent=2), encoding='utf8')
    print(json.dumps(result))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run with assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True, help='New folder outside the source tree')
    check(parser.parse_args().evidence.resolve())