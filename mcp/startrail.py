"""Serve a trusted app lease or explicitly run the separate Ubuntu PC demo."""
import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess as sp
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'mcp'), str(ROOT)]
import server
from integration.channel import HostChannel
from integration.picture import png
from integration.pad import Pad, pad_tool
from integration.pilot import open_app
from integration.session import DEMO_APP, Session, digest, is_title
from security.paired import Launcher, Pair, Required, Unavailable


class Bridge:
    """One process, one bound session. Never return pixels from another call."""
    def __init__(self, session, *, require_picture=False):
        self.image_gate = require_picture
        self.require_picture = require_picture
        self.session = session
        self.host = session.identity.source == 'host'
        self.scope = 'host_app' if self.host else 'paired_app'
        self.lock = threading.Lock()

    def tools(self):
        tools = server.core.tools()
        for tool in tools:
            name = tool['name']
            fields = tool['inputSchema']['properties']
            label = 'PC demo Star Trail' if self.host else 'Paired development app'
            tool['description'] = label + ': ' + name
            if name == 'capture':
                fields['image'] = {'type': 'boolean', 'default': False,
                                   'description': 'Include the matching PNG instead of just metadata.'}
            if name == 'input':
                fields['scope'] = {'type': 'string', 'const': self.scope}
                tool['description'] += ('. Request capture with image=true before each tap.' if self.image_gate
                                        else '. Capture first; one tap per fresh picture.')
        if self.session.paired and getattr(self.session.link, 'supports_pad', False) is True:
            tools.append(pad_tool(self.scope))
        return tools

    def dispatch(self, request, stop):
        message = request.copy()
        op = message['operation']
        image = message.pop('image', False) if op in ('capture', 'pad') else False
        if type(image) is not bool:
            return server.core.error('invalid'), []
        if op in ('input', 'pad') and message.pop('scope', self.scope) != self.scope:
            return server.core.error('invalid'), []
        if not self.lock.acquire(False):
            return server.core.error('invalid'), []
        try:
            # An internal first-frame check is not the caller's observation.
            if self.require_picture and op in ('input', 'pad'):
                return server.core.error('stale_frame'), []
            if op == 'pad':
                if not self.session.paired:
                    return server.core.error('unpaired'), []
                if getattr(self.session.link, 'supports_pad', False) is not True:
                    return server.core.error('unsupported'), []
                version = message.pop('version', None)
                if type(version) is not int or version != 1:
                    return server.core.error('invalid'), []
                timeout = message.pop('timeout_ms', 3000)
                if not server.core.valid(timeout, server.core.COMMON['timeout_ms']):
                    return server.core.error('invalid'), []
                message.pop('operation')
                try:
                    gesture = Pad.parse(message)
                except ValueError:
                    return server.core.error('invalid'), []
                if timeout <= gesture.hold_ms:
                    return server.core.error('timeout'), []
                self.require_picture = self.image_gate
                result = self.session.execute({'operation': 'pad', 'scope': 'paired_app',
                                               'pad': gesture}, time.monotonic() + timeout / 1000, stop)
                result = server.core.compact('capture', result, {})
                if stop.is_set() or (result['ok'] and not self.session.paired):
                    return server.core.error('cancelled'), []
            else:
                if self.image_gate and op in ('capture', 'input'):
                    self.require_picture = True
                result = server.core.dispatch(message, stop)
            if not result.get('ok'):
                return result, []
            result['backend'] = self.session.identity.source
            if op in ('doctor', 'capabilities', 'status'):
                result['connected'] = result['paired']
                result['paired'] = result['connected'] and not self.host
                if (result['connected'] and 'capabilities' in result
                        and getattr(self.session.link, 'supports_pad', False) is True):
                    result['capabilities'].append('pad')
            if 'scope' in result:
                result['scope'] = self.scope
            if 'input_scope' in result:
                result['input_scope'] = self.scope
            if not image:
                return result, []
            shot = self.session.latest
            if not shot or shot.compact() != result['frame']:
                return server.core.error('stale_frame'), []
            data = base64.b64encode(png(shot.frame)).decode('ascii')
            if stop.is_set() or not self.session.paired:
                return server.core.error('cancelled'), []
            self.require_picture = False
            return result, [{'type': 'image', 'mimeType': 'image/png', 'data': data}]
        finally:
            self.lock.release()


_single = threading.Lock()


@contextmanager
def _exclusive_server():
    if not _single.acquire(False):
        raise RuntimeError('A development app server is already active')
    try:
        yield
    finally:
        _single.release()


def _serve(session, *, require_picture=False):
    server.core.bind(session)
    try:
        server.serve(Bridge(session, require_picture=require_picture))
    finally:
        server.core.disconnect()


def serve_paired(launcher, folder, approved_sha, cancel):
    """For embedding in a trusted development host. No driver selection over RPC."""
    if type(launcher) is not Launcher:
        raise PermissionError('Use a locally configured development launcher')
    with _exclusive_server(), open_app(
            launcher, folder, approved_sha, cancel, app=launcher.pair.app) as session:
        title = launcher.pair.app != DEMO_APP
        if title:
            _first_picture(session, cancel)
        _serve(session, require_picture=title)


def _first_picture(session, cancel):
    result = session.execute({'operation': 'capture'}, time.monotonic() + 5, cancel)
    first = session.latest
    if (not result.get('ok') or first is None or first.frame.blank()
            or first.compact() != result.get('frame') or cancel.is_set()):
        raise Unavailable('No fresh application picture')


@contextmanager
def connect_device(device_id, facilities, builds, lock, report, folder, approved_sha, cancel,
                   *, pad=False, app=DEMO_APP):
    """Auto-bind one locally enrolled facility, then prove the running app with pixels.

    Trusted host API, not an MCP tool. Entries are (Pair, driver, use_private_pipes).
    A legacy device ID instead of a Pair applies only to the bundled demo.
    Never take the app, pin or registry from a network reply.
    Selection performs no I/O. Authentication stays inside the device lease.
    """
    if cancel.is_set():
        raise InterruptedError('Connection cancelled')
    if type(device_id) is not str or not device_id or type(facilities) not in (list, tuple):
        raise ValueError('Expected a local device identifier and facility list')
    if len(facilities) > 64:
        raise ValueError('Select a smaller local registry')
    if type(app) is not str or (app != DEMO_APP and not is_title(app)) or type(pad) is not bool:
        raise ValueError('Invalid local app selection')
    permissions = Required | {'pad'} if pad else Required
    selected = []
    for entry in facilities:
        if (type(entry) is not tuple or len(entry) != 3 or type(entry[0]) not in (str, Pair)
                or type(entry[2]) is not bool):
            raise ValueError('Invalid local facility entry')
        pin, driver, pipes = entry
        if type(pin) is str:
            pin = Pair(pin, DEMO_APP, permissions)
        if pin.device == device_id and pin.app == app:
            selected.append((pin, driver, pipes))
    if len(selected) != 1:
        raise Unavailable('Ambiguous console' if selected else 'No enrolled console driver')
    pin, driver, pipes = selected[0]
    if pad and not pipes:
        raise ValueError('Pad gestures require a title pipe')
    if pin.permissions != permissions:
        raise PermissionError('Requested permissions do not match local enrollment')
    make = Launcher.for_pipes if pipes else Launcher
    launcher = make(driver, pin, builds, lock, report)
    with open_app(launcher, folder, approved_sha, cancel, app=app) as session:
        _first_picture(session, cancel)
        yield session


def serve_device(device_id, facilities, builds, lock, report, folder, approved_sha, cancel,
                 *, pad=False, app=DEMO_APP):
    """Open the selected development app before binding the stdio server."""
    with _exclusive_server(), connect_device(
            device_id, facilities, builds, lock, report, folder, approved_sha, cancel,
            pad=pad, app=app) as session:
        _serve(session, require_picture=True)


def serve_host():
    """Compile the fixed PC sample in an isolated directory. No device fallback."""
    with _exclusive_server(), tempfile.TemporaryDirectory(prefix='nero-demo-') as tmp:
        env = dict(PATH='/usr/bin:/bin', HOME=tmp, TMPDIR=tmp, XDG_DATA_HOME=tmp,
                   SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', LC_ALL='C')
        files = ('native/nero.h', 'native/nero.c', 'demo/prospero.c')
        sources = {path: digest(ROOT / path) for path in files}
        build = sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()[:16]
        binary = Path(tmp) / 'star-trail'
        flags = sp.check_output(['pkg-config', '--cflags', '--libs', 'sdl2'], env=env,
                                cwd=tmp, stdin=sp.DEVNULL, text=True, timeout=10)
        sp.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                f'-DNERO_BUILD="{build}"', '-DNERO_FRAME_SOURCE="host"',
                ROOT / files[1], ROOT / files[2], '-o', binary, *shlex.split(flags)],
               cwd=tmp, env=env, stdin=sp.DEVNULL, stdout=sp.DEVNULL, timeout=60, check=True)
        if sources != {p: digest(ROOT / p) for p in files}:
            raise RuntimeError('Sample source changed during build')
        artifact = digest(binary)
        with sp.Popen([binary, '--nero-private-pipe-v1'], env=env, cwd=tmp,
                      stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, bufsize=0) as child:
            assert child.stdin is not None
            try:
                link = HostChannel(child, build, artifact)
                _serve(Session(link, link.identity, test_host=True))
            finally:
                child.stdin.close()
                try:
                    code = child.wait(4)
                except sp.TimeoutExpired:
                    child.kill(); child.wait(); raise
                if code:
                    raise RuntimeError('PC demo did not shut down cleanly')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host-demo', action='store_true', required=True,
                        help='Compile the PC example and serve it over MCP stdio. Never connects to a console.')
    parser.parse_args()
    if not sys.platform.startswith('linux'):
        parser.error('Run the PC example in Ubuntu with a C compiler, pkg-config and SDL2 development files.')
    try:
        serve_host()
    except (OSError, sp.SubprocessError, RuntimeError, ValueError):
        parser.exit(1, 'PC demo unavailable. Check Ubuntu build tools and SDL2. No device was contacted.\n')