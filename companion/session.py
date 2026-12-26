"""Shared session for local tools. Only a trusted local caller can grant input."""
from collections import deque
from contextlib import contextmanager
import copy
import threading
import time

from .control import Control
from .mapping import locate, visible
from .replay import replay
from .steering import Steering
from .telemetry import Timeline
from .vision import Stream


def now():
    return time.monotonic_ns() // 1_000_000


class Session:
    def __init__(self, app, *, pace_ms=100, regions=None, provider=None, label=None):
        self.app = app
        self.stream = Stream(app.build, app.session)
        self.timeline = Timeline()
        self.control = Control(app.press, app.release)
        self.steering = Steering(self.note, provider=provider, label=label)
        self.lock = threading.RLock()
        self.io = threading.Lock()
        self.latest = None
        self.events = deque(maxlen=64)
        self.regions = copy.deepcopy(regions)
        self.cancel = threading.Event()
        self.cancel.set()
        self.last_press = None
        self.external_stop = threading.Event()
        self.epoch = 0
        self.pace(pace_ms)

    def pace(self, ms):
        if type(ms) is not int or not 20 <= ms <= 1000:
            raise ValueError('Choose 20 to 1000 ms')
        self.pace_ms = ms

    def note(self, text, interrupt=False):
        if interrupt:
            self.pause()
        self.control.steer(text)

    def pause(self):
        started = now()
        with self.lock:
            self.cancel.set()
            self.epoch += 1
            self.control.takeover()
            self.last_press = None
            if self.latest:
                self.timeline.event(now(), 'stop', self.latest['seq'], now() - started)

    def close(self):
        self.cancel.set()
        try:
            self.steering.mute()
            self.control.disconnect()
        finally:
            self.app.close()

    def resume(self, mode):
        with self.lock:
            self._fresh()
            if self.latest['epoch'] != self.epoch:
                raise ValueError('Wait for a new frame after takeover')
            self.cancel.set()
            self.control.resume(mode, self.app.owned())
            self.cancel = threading.Event()

    def _fresh(self):
        if self.external_stop.is_set() or not self.latest or now() - self.latest['ms'] > 1500 or not self.app.owned():
            self.pause()
            raise ValueError('Need a fresh frame and control of this app')

    def observe(self):
        with self.io:
            epoch = self.epoch
            started = now()
            try:
                if self.external_stop.is_set():
                    raise InterruptedError
                meta, rgb = self.app.frame()
                if self.external_stop.is_set():
                    raise InterruptedError
                if not isinstance(meta, dict) or meta.get('takeover', False) is not False or not self.app.owned():
                    raise ValueError('User input or ownership changed')
                w, h, seq = meta['width'], meta['height'], meta['seq']
                if (meta['build'], meta['session']) != (self.app.build, self.app.session):
                    raise ValueError('Wrong build or run')
                nodes = meta.get('nodes', [])
                if not isinstance(nodes, list) or len(nodes) > 128:
                    raise ValueError('Invalid control list')
                if nodes:
                    locate(nodes, 0, 0, w, h)
                checks = self.regions
                if checks is None:
                    checks = [(n['id'], n['box'], meta['color']) for n in nodes]
                matches = [name for name, box, color in checks if visible(rgb, w, h, box, color)]
                focus = matches[0] if len(matches) == 1 else None
                reported = meta.get('focus')
                if reported is not None and (not isinstance(reported, str) or len(reported) > 128):
                    raise ValueError('Invalid focus')
                valid = focus is not None and reported in (None, focus)
                with self.lock:
                    ms = now()
                    if ms - started > 1500:
                        raise ValueError('Frame arrived too late')
                    delta = self.stream.push(meta['build'], meta['session'], seq, ms, w, h, rgb)
                    self.timeline.frame(seq, ms, len(rgb))
                    self.timeline.event(ms, 'observe', seq, ms - started)
                    if self.last_press and valid and self.last_press[1] != focus:
                        self.timeline.event(ms, 'feedback', seq, ms - self.last_press[0])
                        self.last_press = None
                    self.control.observe(seq)
                    self.latest = dict(delta, epoch=epoch, width=w, height=h, ms=ms, nodes=nodes,
                                       focus=focus, reported=reported, visible=valid)
                    return copy.deepcopy(self.latest)
            except (KeyError, TypeError, AttributeError) as exc:
                self.pause()
                raise ValueError('Malformed app frame') from exc
            except BaseException:
                self.pause()
                raise

    def tap(self, button, seq, token):
        with self.lock:
            self._fresh()
            if token is not self.cancel or token.is_set() or seq != self.latest['seq']:
                raise ValueError('Interrupted or stale action')
            start = now()
            if not self.latest['visible']:
                raise ValueError('Input requires one matching highlight')
            self.control.act(button, 50)
            self.last_press = (start, self.latest['focus'])
            self.timeline.event(now(), 'action', seq, now() - start)
            self.events.append((seq, button, self.latest['focus']))

    def run(self, spec, notify=None):
        token = self.cancel
        seq = None
        previous = None

        def press(button):
            nonlocal previous
            previous = self.latest['focus']
            self.tap(button, seq, token)

        def read():
            nonlocal seq, previous
            if token.wait(self.pace_ms / 1000):
                raise InterruptedError('Cancelled')
            snap = self.observe()
            seq = snap['seq']
            if notify:
                notify(snap)
            settled = snap['visible'] and snap['focus'] != previous
            if settled:
                previous = None
            return seq, snap['focus'] or 'unknown', settled

        try:
            return replay(spec, read, press, token.is_set)
        finally:
            self.pause()

    def status(self):
        with self.lock:
            return dict(target=self.app.target, build=self.app.build, session=self.app.session,
                        owned=self.app.owned(), mode=self.control.mode, paused=self.cancel.is_set(),
                        age_ms=now() - self.latest['ms'] if self.latest else None,
                        frame=copy.deepcopy(self.latest), recent=self.stream.recent(),
                        actions=list(self.events), metrics=self.timeline.summary())

    def picture(self, seq, box):
        with self.lock:
            return self.stream.crop(seq, box)


@contextmanager
def paired(provider, title, artifact, sha, cancel):
    """Trusted integrations only. The lease authenticates the app and owns the device lock."""
    from .project import ordinary, digest
    if provider is None or cancel.is_set() or not title or digest(ordinary(artifact, 128 << 20)) != sha:
        raise ValueError('Need an approved artifact and paired provider')
    with provider.lease(title, artifact, sha, time.monotonic() + 30, cancel) as lease:
        if cancel.is_set() or lease.current() is not None:
            raise ValueError('Cannot confirm an idle target')
        if lease.install() != sha or lease.installed() != (title, sha):
            raise ValueError('Installation unconfirmed; check target before retrying')
        if cancel.is_set():
            raise InterruptedError
        app = lease.launch()
        try:
            if (not app.session or app.build != sha or app.target != 'PS5'
                    or lease.current() != (title, sha, app.session) or cancel.is_set()):
                raise ValueError('Launch unconfirmed')
            session = Session(app)
            session.external_stop = cancel
            session.observe()
            if cancel.is_set() or lease.current() != (title, sha, app.session):
                raise ValueError('First frame not bound to running app')
            yield session
        finally:
            try:
                app.release()
            finally:
                app.close()
