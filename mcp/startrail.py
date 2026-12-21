"""Serve a trusted Star Trail lease or explicitly run the separate Ubuntu PC demo."""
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

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'mcp'), str(ROOT)]
import server
from integration.channel import HostChannel
from integration.picture import png
from integration.pilot import open_app
from integration.session import Session, digest
from security.paired import Launcher


class Bridge:
    """One process, one bound session. Never return pixels from another call."""
    def __init__(self, session):
        self.session = session
        self.host = session.identity.source == 'host'
        self.scope = 'host_app' if self.host else 'paired_app'
        self.lock = threading.Lock()

    def tools(self):
        tools = server.core.tools()
        for tool in tools:
            name = tool['name']
            fields = tool['inputSchema']['properties']
            tool['description'] = ('PC demo' if self.host else 'Development app') + ' Star Trail: ' + name
            if name == 'capture':
                fields['image'] = {'type': 'boolean', 'default': False,
                                   'description': 'Include the matching PNG instead of just metadata.'}
            if name == 'input':
                fields['scope'] = {'type': 'string', 'const': self.scope}
                tool['description'] += '. Capture first; one tap per fresh picture.'
        return tools

    def dispatch(self, request, stop):
        message = request.copy()
        op = message['operation']
        image = message.pop('image', False) if op == 'capture' else False
        if type(image) is not bool:
            return server.core.error('invalid'), []
        if op == 'input' and message.pop('scope', self.scope) != self.scope:
            return server.core.error('invalid'), []
        if not self.lock.acquire(False):
            return server.core.error('invalid'), []
        try:
            result = server.core.dispatch(message, stop)
            if not result.get('ok'):
                return result, []
            result['backend'] = self.session.identity.source
            if op in ('doctor', 'capabilities', 'status'):
                result['connected'] = result['paired']
                result['paired'] = result['connected'] and not self.host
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
            return result, [{'type': 'image', 'mimeType': 'image/png', 'data': data}]
        finally:
            self.lock.release()


_single = threading.Lock()


@contextmanager
def _exclusive_server():
    if not _single.acquire(False):
        raise RuntimeError('A Star Trail server is already active')
    try:
        yield
    finally:
        _single.release()


def _serve(session):
    server.core.bind(session)
    try:
        server.serve(Bridge(session))
    finally:
        server.core.disconnect()


def serve_paired(launcher, folder, approved_sha, cancel):
    """For embedding in a trusted development host. No driver selection over RPC."""
    if type(launcher) is not Launcher:
        raise PermissionError('Use a locally configured development launcher')
    with _exclusive_server(), open_app(launcher, folder, approved_sha, cancel) as session:
        _serve(session)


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
