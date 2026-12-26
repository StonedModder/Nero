"""Application-only launcher for an already authenticated development facility.

The host supplies the facility and pins the pair locally; neither can be named by
an incoming tool. No transport, password or fallback is inferred from an IP.
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256 as hash_bytes
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic, time_ns
import json
import math
import os
import re
import stat
import uuid

from adapters.title_export import Refused, inventory
from integration.pad import Pad
from integration.session import BUTTONS, DEMO_APP, Identity, decode, is_title, tag, title_build, verify_build

APP = DEMO_APP  # legacy host API
_CLEANUP_SECONDS = 1.0
_DRAIN_GRACE = 0.2
Required = frozenset(('launch', 'observe', 'tap', 'restore'))
ROOT = Path(__file__).resolve().parents[1]


class Unavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Pair:
    device: str
    app: str
    permissions: frozenset[str]


class Report:
    """Do not attempt to sanitize arbitrary driver text. Record only known events."""
    def __init__(self):
        self.events = deque(maxlen=128)

    def record(self, code):
        allowed = ('opened', 'release', 'rollback', 'closed', 'rejected', 'driver_error',
                   'cleanup_failed', 'timeout', 'cancelled')
        self.events.append((time_ns(), code if type(code) is str and code in allowed else 'rejected'))


def _validate(path, directory):
    if not isinstance(path, Path) or not path.is_absolute() or '..' in path.parts:
        raise ValueError('Use an absolute path without parent references')
    try:
        for p in (path, *path.parents):
            info = p.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
                raise ValueError('Linked paths are not allowed')
        if not (path.is_dir() if directory else path.is_file()):
            raise ValueError('Unexpected file type')
    except OSError:
        raise ValueError('Required file or directory unavailable') from None


def _check(deadline, cancel):
    if cancel.is_set():
        raise InterruptedError('Operation cancelled')
    if type(deadline) not in (int, float) or not math.isfinite(deadline) or deadline <= monotonic():
        raise TimeoutError('Development operation expired')


def verify_staged_title(library, folder, app, approved_sha, deadline, cancel):
    """Local preflight only. No driver, device lock, registration or launch."""
    _check(deadline, cancel)
    build = title_build(app, approved_sha)
    _validate(library, True)
    _validate(folder, True)
    if folder.parent != library or folder.name != app:
        raise ValueError('Choose the enrolled title in the configured library')
    try:
        info = inventory(folder, lambda: _check(deadline, cancel))
    except Refused:
        raise ValueError('Invalid staged title') from None
    if info['kind'] != 'title_folder' or info['title'] != app or info['sha256'] != approved_sha:
        raise PermissionError('Title or folder digest changed')
    _check(deadline, cancel)
    return build


class _Lease:
    """One transaction per lock. A timed-out operation cannot overlap recovery."""
    def __init__(self, driver, lock, cancel, report, app):
        self.app = app
        self.driver, self.lock, self.cancel, self.report = driver, lock, cancel, report
        self.abort = Event()
        self.mutex = Lock()
        self.released = False
        self.launched = False
        self.failed = False
        self.unsafe = False
        self.token = None
        self.identity = None
        self.last = None
        self.consumed = None
        self.supports_pad = False
        self.owner = json.dumps(dict(owner='nero', started_ns=time_ns(), pid=os.getpid(),
                                     token=uuid.uuid4().hex)).encode('ascii')
        with self.lock.open('xb') as stream:
            stream.write(self.owner)

    def check(self, deadline, external):
        if self.abort.is_set():
            raise ConnectionError('Closed development session')
        _check(deadline, self.cancel)
        _check(deadline, external)

    def call(self, operation, deadline, external):
        deadline = min(deadline, monotonic()+30)
        self.check(deadline, external)
        if not self.mutex.acquire(False):
            raise ConnectionError('Another operation is still active')
        finished = Event()
        outcome = []

        def run():
            try:
                self.check(deadline, external)
                outcome.append(operation(deadline, self.abort))
            except Exception as exc:
                if type(exc) in (TimeoutError, InterruptedError, PermissionError):
                    outcome.append(type(exc)('Operation refused or expired'))
                else:
                    outcome.append(Unavailable('Development facility failed'))
            finally:
                self.mutex.release()
                finished.set()
        try:
            thread = Thread(target=run, daemon=True)
            try:
                thread.start()
            except Exception:
                self.mutex.release()
                raise Unavailable('Worker unavailable') from None
            while not finished.wait(.01):
                self.check(deadline, external)
            self.check(deadline, external)
            if not outcome:
                raise Unavailable('Operation did not complete')
            if isinstance(outcome[0], BaseException):
                raise outcome[0]
            return outcome[0]
        except BaseException as error:
            self.failed = True
            self.abort.set()
            self.report.record({TimeoutError:'timeout', InterruptedError:'cancelled',
                                PermissionError:'rejected'}.get(type(error), 'driver_error'))
            raise

    def start(self, pair, payload, artifact, build, deadline):
        def open_checked(end, stop):
            driver = self.driver
            peer = driver.authenticate(end, stop)
            if (type(peer) is not Pair or type(peer.permissions) is not frozenset or peer != pair):
                raise PermissionError
            self.check(end, stop)
            self.token = driver.checkpoint(self.app, end, stop)
            if self.token is None or self.token is False:
                raise Unavailable
            self.check(end, stop)
            self.launched = True
            if self.app == APP:
                identity = driver.launch(self.app, payload, artifact, end, stop)
            else:
                identity = driver.launch_title(self.app, artifact, end, stop)
            if (type(identity) is not Identity or not tag(identity.session) or
                    identity != Identity('app', self.app, build, identity.session, artifact)):
                raise PermissionError
            self.check(end, stop)
            if driver.active(identity, end, stop) is not True:
                raise PermissionError
            self.identity = identity
            return identity
        result = self.call(open_checked, deadline, self.cancel)
        self.supports_pad = type(self.driver) is _PipeFacility and 'pad' in pair.permissions
        self.report.record('opened')
        return result

    def _focused(self, identity, deadline, cancel, action):
        def checked(end, stop):
            if identity != self.identity or self.driver.active(identity, end, stop) is not True:
                raise PermissionError
            self.check(end, cancel)
            return action(end, stop)
        return self.call(checked, deadline, cancel)

    def active(self, identity, deadline, cancel):
        return self._focused(identity, deadline, cancel, lambda end, stop: True)

    def read(self, identity, after, deadline, cancel):
        if type(after) is not int or after < 0:
            raise ValueError('Bad picture number')
        def capture(end, stop):
            raw = self.driver.read(identity, after, end, stop)
            # Reject here too: the public session turns decoding failures into
            # result codes, which must not accidentally commit a bad launch.
            if type(raw) is not bytes:
                raise Unavailable
            shot = decode(raw, source=identity.source, build=identity.build,
                          session=identity.session, app=identity.app)
            if (shot.frame.frame_id <= after or not -250 <= time_ns() // 1_000_000 - shot.captured_ms <= 2000
                    or (self.last and (shot.beat <= self.last[0] or shot.captured_ms <= self.last[1]
                                       or shot.frame.frame_id <= self.last[2]))):
                raise Unavailable
            self.last = shot.beat, shot.captured_ms, shot.frame.frame_id
            return raw
        return self._focused(identity, deadline, cancel, capture)

    def tap(self, identity, frame_id, button, deadline, cancel):
        if type(button) is not str or button not in BUTTONS or type(frame_id) is not int or frame_id < 1:
            raise ValueError('Bad app input')
        self._send(identity, frame_id, deadline, cancel,
                   lambda end, stop: self.driver.tap(identity, frame_id, button, end, stop))

    def pad(self, identity, gesture, deadline, cancel):
        if not self.supports_pad or type(gesture) is not Pad:
            raise PermissionError('No gesture capability')
        self._send(identity, gesture.frame_id, deadline, cancel,
                   lambda end, stop: self.driver.pad(identity, gesture, end, stop))

    def _send(self, identity, frame_id, deadline, cancel, send):
        def act(end, stop):
            if (not self.last or self.last[2] != frame_id or
                    not -250 <= time_ns() // 1_000_000 - self.last[1] <= 2000 or
                    getattr(self, 'consumed', None) == frame_id):
                raise PermissionError
            self.consumed = frame_id
            ack = send(end, stop)
            if ack is not None and ack is not True:
                raise Unavailable
        return self._focused(identity, deadline, cancel, act)

    def _cleanup(self, name, *args):
        end = monotonic() + _CLEANUP_SECONDS
        try:
            ack = getattr(self.driver, name)(*args, end, Event())
            if ack is not None and ack is not True:
                raise Unavailable
            if monotonic() >= end:
                raise TimeoutError
            self.report.record('closed' if name == 'close' else name)
        except BaseException:
            self.unsafe = True
            self.report.record('cleanup_failed')

    def _release(self):
        if self.launched and not self.released:
            self.released = True
            self._cleanup('release', self.app)

    def release(self, identity):
        if self.identity != identity:
            raise PermissionError('Wrong application session')
        self.abort.set()
        def release_once():
            with self.mutex:
                self._release()
        worker = Thread(target=release_once, daemon=True)
        worker.start()
        worker.join(.15)

    def finish(self, rollback):
        self.abort.set()
        def finish_locked():
            with self.mutex:
                self._release()
                if self.launched and (rollback or self.failed or self.cancel.is_set() or self.unsafe):
                    self._cleanup('rollback', self.app, self.token)
                self._cleanup('close')
                if not self.unsafe:
                    try:
                        _validate(self.lock, False)
                        with self.lock.open('rb') as f:
                            if f.read(len(self.owner)+1) != self.owner:
                                raise ValueError
                        self.lock.unlink()
                    except (OSError, ValueError):
                        self.unsafe = True
                        self.report.record('cleanup_failed')
        worker = Thread(target=finish_locked, daemon=True)
        worker.start()
        # On success, release and close each have their own deadline. A short
        # drain grace alone can reject a compliant driver. Errors still return
        # promptly: the worker owns the lock until recovery actually completes.
        wait = _DRAIN_GRACE if rollback else 2 * _CLEANUP_SECONDS + _DRAIN_GRACE
        worker.join(wait)
        if not rollback and (worker.is_alive() or self.unsafe):
            raise Unavailable('Cleanup not confirmed; check the development facility')


class _PipeFacility:
    """One lease. Authentication, app focus and rollback stay with the host.

    launch_pipes receives the demo, verified bytes, hash, argument tuple,
    deadline and cancellation event. launch_title_pipes takes a staged title
    and its full digest instead of demo bytes. Both return an unbuffered, launch-owned
    process endpoint and the actual deployed hash. The host owns final cleanup
    (including both descriptors on partial startup) in release and close.
    """
    def __init__(self, host, build):
        self.host, self.build, self.channel = host, build, None
        self.authenticate = host.authenticate
        self.checkpoint = host.checkpoint
        self.close = host.close
        self.rollback = host.rollback

    def launch(self, app, payload, artifact, deadline, cancel):
        _check(deadline, cancel)
        stream, actual = self.host.launch_pipes(
            app, payload, artifact, ('--nero-private-pipe-v1',), deadline, cancel)
        return self._attach(app, stream, actual, artifact, deadline, cancel)

    def launch_title(self, app, artifact, deadline, cancel):
        _check(deadline, cancel)
        stream, actual = self.host.launch_title_pipes(
            app, artifact, ('--nero-private-pipe-v2',), deadline, cancel)
        return self._attach(app, stream, actual, artifact, deadline, cancel)

    def _attach(self, app, stream, actual, artifact, deadline, cancel):
        from integration.channel import _PipeChannel
        if type(actual) is not str or actual != artifact:
            raise PermissionError('Unexpected running artifact')
        _check(deadline, cancel)
        self.channel = _PipeChannel(stream, self.build, artifact, 'app', deadline, cancel, app=app)
        return self.channel.identity

    def active(self, identity, deadline, cancel):
        return (self.channel is not None and self.channel.active(identity, deadline, cancel)
                and self.host.active(identity, deadline, cancel) is True)

    def read(self, identity, after, deadline, cancel):
        if self.channel is None:
            raise Unavailable('No app stream')
        return self.channel.read(identity, after, deadline, cancel)

    def tap(self, identity, frame_id, button, deadline, cancel):
        if self.channel is None:
            raise Unavailable('No app stream')
        return self.channel.tap(identity, frame_id, button, deadline, cancel)

    def pad(self, identity, gesture, deadline, cancel):
        if self.channel is None:
            raise Unavailable('No app stream')
        return self.channel.pad(identity, gesture, deadline, cancel)

    def release(self, app, deadline, cancel):
        try:
            if self.channel is not None:
                self.channel.close()
        finally:
            result = self.host.release(app, deadline, cancel)
        return result


class Launcher:
    """Trusted host construction, not a tool accepting caller-supplied paths."""
    @classmethod
    def for_pipes(cls, driver, pair, builds, lock, report):
        """Use only for a paired facility that owns the title's private POSIX pipes."""
        import select
        if not hasattr(select, 'poll'):
            raise Unavailable('Title pipes require a POSIX host')
        return cls(driver, pair, builds, lock, report, pipes=True)

    def __init__(self, driver, pair, builds, lock, report, *, pipes=False):
        if type(pipes) is not bool:
            raise ValueError('Invalid launch mode')
        self.pipes = pipes
        if type(pair) is not Pair or type(pair.app) is not str or (pair.app != APP and not is_title(pair.app)):
            raise PermissionError('A local app pairing is required')
        launch = 'launch' if pair.app == APP else 'launch_title'
        ops = (launch + '_pipes',) if pipes else (launch, 'read', 'tap')
        for name in ('authenticate', 'checkpoint', 'active', 'release', 'rollback', 'close', *ops):
            if not callable(getattr(driver, name, None)):
                raise Unavailable('Missing approved development facility')
        if (type(pair.device) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', pair.device) or
                type(pair.permissions) is not frozenset or
                (pair.permissions != Required and not (pipes and pair.permissions == Required | {'pad'}))):
            raise PermissionError('A local app pairing is required')
        _validate(builds, True)
        _validate(lock.parent, True)
        if lock.name != 'hardware.lock':
            raise ValueError('Use the project device lock')
        self.pair, self.driver, self.builds, self.lock, self.report = pair, driver, builds, lock, report

    @contextmanager
    def lease(self, app, binary, sha256, deadline, cancel):
        _check(deadline, cancel)
        if (type(app) is not str or app != self.pair.app or type(sha256) is not str
                or not re.fullmatch('[a-f0-9]{64}', sha256)):
            raise PermissionError('Unapproved application or build')
        if app == APP:
            _validate(binary, False)
            if binary.name != 'nero.elf' or binary.parent.parent != self.builds:
                raise ValueError('Choose a build in the configured directory')
            _validate(binary.parent/'build.json', False)
            build = verify_build(ROOT, binary.parent, sha256)
            with binary.open('rb') as f:
                payload = f.read(128 * 1024 * 1024 + 1)
            if len(payload) > 128 * 1024 * 1024 or hash_bytes(payload).hexdigest() != sha256:
                raise ValueError('Build changed')
        else:
            # A title is already staged. Never send an executable, path or
            # registration request to a demo driver in place of a title.
            build = verify_staged_title(self.builds, binary, app, sha256, deadline, cancel)
            payload = None
        _check(deadline, cancel)
        driver = _PipeFacility(self.driver, build) if self.pipes else self.driver
        channel = _Lease(driver, self.lock, cancel, self.report, app)
        rollback = True
        try:
            identity = channel.start(self.pair, payload, sha256, build, deadline)
            yield identity, channel
            if cancel.is_set():
                raise InterruptedError('Session cancelled')
            if channel.failed:
                raise Unavailable('Session interrupted')
            rollback = False
        finally:
            channel.finish(rollback)