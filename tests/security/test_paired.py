"""Local test doubles. No development hardware or SDK required."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep, time_ns
from unittest import TestCase
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mcp"))
from integration.session import Identity, INPUTS, digest
from integration.pilot import open_app
from security.paired import APP, Pair, Launcher, Report, Required, Unavailable


class Fixture:
    def __init__(self, pair, identity):
        self.pair, self.identity = pair, identity
        self.calls = []
        self.in_focus = True
        self.held = False
        self.fail = ''
        self.authenticated = True

    def record(self, name):
        self.calls.append(name)
        if self.fail == name:
            raise OSError('CANARY-EXAMPLE-DO-NOT-LOG')

    def authenticate(self, deadline, cancel):
        self.record('authenticate')
        return self.pair if self.authenticated else None

    def checkpoint(self, app, deadline, cancel):
        self.record('checkpoint')
        return 'restore-point'

    def launch(self, app, payload, artifact, deadline, cancel):
        self.record('launch')
        if sha256(payload).hexdigest() != artifact:
            raise ValueError('Changed payload')
        return self.identity

    def active(self, identity, deadline, cancel):
        self.record('active')
        return self.in_focus and identity == self.identity

    def tap(self, identity, frame_id, button, deadline, cancel):
        self.held = True
        self.record('tap')
        self.held = False

    def read(self, identity, after, deadline, cancel):
        self.record('read')
        header = dict(version=1, source='app', build=identity.build, session=identity.session,
                      captured_ms=time_ns() // 1_000_000, frame_id=after+1, width=480,
                      height=270, format='RGB24', beat=after+1, scene='menu', background=0,
                      counter=0, stars=0, fps=60)
        return json.dumps(header).encode('ascii') + b'\n' + b'abc' * (480*270)

    def release(self, app, deadline, cancel):
        self.record('release')
        self.held = False

    def rollback(self, app, token, deadline, cancel):
        if token != 'restore-point':
            raise ValueError
        self.record('rollback')

    def close(self, deadline, cancel):
        self.record('close')


class Security(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.lock = self.root / 'hardware.lock'
        self.folder = self.root / 'build'
        self.folder.mkdir()
        sources = {p: digest(ROOT / p) for p in INPUTS}
        key = sha256(json.dumps([sources, {}, 'fixture'], sort_keys=True).encode()).hexdigest()[:16]
        blob = b'local test only ' + key.encode()
        self.art = sha256(blob).hexdigest()
        self.binary = self.folder / 'nero.elf'
        self.binary.write_bytes(blob)
        record = dict(target='x86_64-sie-ps5', sha256=self.art, sources=sources,
                      compiler='fixture', libraries={}, build=key)
        (self.folder / 'build.json').write_text(json.dumps(record), 'utf8')
        self.identity = Identity('app', APP, key, 'a' * 16, self.art)
        self.pair = Pair('local-device', APP, Required)
        self.stub = Fixture(self.pair, self.identity)
        self.report = Report()
        self.driver = Launcher(self.stub, self.pair, self.root, self.lock, self.report)
        self.stop = Event()

    def lease(self):
        return self.driver.lease(APP, self.binary, self.art, monotonic()+5, self.stop)

    def auto(self, entries=None):
        from startrail import connect_device
        if entries is None:
            entries = [(self.pair.device, self.stub, False)]
        return connect_device(self.pair.device, entries, self.root, self.lock,
                              self.report, self.folder, self.art, self.stop)

    def picture(self):
        original = self.stub.read
        self.stub.read = lambda *args: original(*args)[:-3] + b'xyz'

    def test_auto_only_one_driver_and_fresh_image(self):
        self.picture()
        entries = [('another', None, False), (self.pair.device, self.stub, False)]
        with self.auto(entries) as session:
            self.assertTrue(session.paired and self.lock.exists())
            self.assertEqual(session.latest.frame.frame_id, 1)
            self.assertEqual(self.stub.calls[:3], ['authenticate', 'checkpoint', 'launch'])
            self.assertNotIn('tap', self.stub.calls)
        self.assertEqual(self.stub.calls[-2:], ['release', 'close'])
        self.assertFalse(self.lock.exists())

    def test_auto_missing_duplicate_and_cancelled(self):
        entry = (self.pair.device, self.stub, False)
        for entries in [[], [('another', self.stub, False)], [entry, entry]]:
            with self.assertRaises(Unavailable), self.auto(entries):
                self.fail()
        with self.assertRaises(ValueError), self.auto([(self.pair.device, self.stub, 1)]):
            self.fail()
        self.stop.set()
        with self.assertRaises(InterruptedError), self.auto():
            self.fail()
        self.assertEqual(self.stub.calls, [])

    def test_auto_denies_wrong_device_or_permission_before_launch(self):
        for peer in [replace(self.pair, device='other'), replace(self.pair, permissions=frozenset()),
                     replace(self.pair, app='other'), None]:
            self.stub.pair = peer
            with self.assertRaises(PermissionError), self.auto():
                self.fail()
        self.assertNotIn('checkpoint', self.stub.calls)
        self.assertFalse(self.lock.exists())

    def test_auto_blank_and_stale_rollback(self):
        original = self.stub.read
        for stale in (False, True):
            if stale:
                self.stub.read = lambda *args: original(*args).replace(b'"captured_ms": ', b'"captured_ms": -')
            with self.assertRaises(Unavailable), self.auto():
                self.fail()
            self.assertIn('rollback', self.stub.calls)
            self.assertFalse(self.lock.exists())
            self.stub.calls.clear()

    def test_auto_mcp_requires_client_observation(self):
        from unittest.mock import patch
        import startrail
        self.picture()
        def use(bridge):
            req = {'version': 1, 'operation': 'input', 'button': 'cross'}
            self.assertEqual(bridge.dispatch(req, self.stop)[0]['error'], 'stale_frame')
            self.assertNotIn('tap', self.stub.calls)
            sleep(0.01)
            meta, images = bridge.dispatch({'version': 1, 'operation': 'capture', 'image': False}, self.stop)
            self.assertTrue(meta['ok'] and not images)
            self.assertEqual(bridge.dispatch(req, self.stop)[0]['error'], 'stale_frame')
            self.assertNotIn('tap', self.stub.calls)
            sleep(0.01)
            result, images = bridge.dispatch({'version': 1, 'operation': 'capture', 'image': True}, self.stop)
            self.assertTrue(result['ok'] and images)
            self.assertTrue(bridge.dispatch(req, self.stop)[0]['ok'])
            self.assertEqual(self.stub.calls.count('tap'), 1)
            self.assertEqual(bridge.dispatch(req, self.stop)[0]['error'], 'stale_frame')
            self.assertEqual(self.stub.calls.count('tap'), 1)
        with patch.object(startrail.server, 'serve', side_effect=use) as fake:
            startrail.serve_device(self.pair.device, [(self.pair.device, self.stub, False)],
                                   self.root, self.lock, self.report, self.folder, self.art, self.stop)
            fake.assert_called_once()
        self.assertFalse(self.lock.exists())

    def test_open_app_release_and_exclusion(self):
        with open_app(self.driver, self.folder, self.art, self.stop) as session:
            self.assertTrue(self.lock.is_file())
            self.assertTrue(session.paired)
            with self.assertRaises(FileExistsError), self.lease():
                self.fail()
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.stub.calls.count('release'), 1)
        self.assertEqual(self.stub.calls[-1], 'close')
        self.assertNotIn('rollback', self.stub.calls)

    def test_no_driver(self):
        with self.assertRaises(Unavailable):
            Launcher(None, self.pair, self.root, self.lock, self.report)

    def test_authentication_required(self):
        self.stub.authenticated = False
        with self.assertRaises(PermissionError), self.lease():
            self.fail()
        self.assertEqual(self.stub.calls, ['authenticate', 'close'])
        self.assertFalse(self.lock.exists())

    def test_wrong_pair_scope_or_app(self):
        for pair in (replace(self.pair, device='other'), replace(self.pair, app='other'),
                     replace(self.pair, permissions=frozenset()),
                     replace(self.pair, permissions=Required | {'system'})):
            self.stub.pair = pair
            with self.assertRaises(PermissionError), self.lease():
                self.fail()
        self.assertNotIn('launch', self.stub.calls)

    def test_changed_binary_and_paths(self):
        for name in (self.root/'bad.elf', self.folder/'..'/'build'/'nero.elf', self.root.parent/'nero.elf'):
            with self.assertRaises(ValueError), self.driver.lease(APP, name, self.art, monotonic()+1, self.stop):
                self.fail()
        self.binary.write_bytes(b'changed')
        with self.assertRaises(ValueError), self.lease():
            self.fail()
        self.assertFalse(self.stub.calls)

    def test_wrong_build_rolls_back(self):
        self.stub.identity = replace(self.identity, build='f'*16)
        with self.assertRaises(PermissionError), self.lease():
            self.fail()
        self.assertEqual(self.stub.calls[-3:], ['release','rollback','close'])

    def test_failed_launch_and_redaction(self):
        self.stub.fail = 'launch'
        with self.assertRaises(Unavailable) as error, self.lease():
            self.fail()
        self.assertNotIn('CANARY', str(error.exception) + repr(self.report.events))
        self.assertTrue(self.report.events)
        self.assertNotIn(str(self.root), repr(self.report.events))
        self.assertEqual(self.stub.calls[-3:], ['release','rollback','close'])

    def test_stale_lock_preserved(self):
        self.lock.write_text('unknown owner', 'ascii')
        with self.assertRaises(FileExistsError), self.lease():
            self.fail()
        self.assertEqual(self.lock.read_text('ascii'), 'unknown owner')
        self.assertFalse(self.stub.calls)

    def test_disconnect_during_input(self):
        self.stub.fail = 'tap'
        with self.assertRaises(Unavailable), self.lease() as (i, link):
            link.read(i, 0, monotonic()+2, self.stop)
            link.tap(i, 1, 'right', monotonic()+2, self.stop)
        self.assertFalse(self.stub.held)
        self.assertEqual(self.stub.calls[-3:], ['release','rollback','close'])

    def test_focus_loss_prevents_input(self):
        with self.assertRaises(PermissionError), self.lease() as (i, link):
            self.stub.in_focus = False
            link.tap(i, 1, 'up', monotonic()+1, self.stop)
        self.assertNotIn('tap', self.stub.calls)

    def test_cancellation_and_deadline(self):
        with self.assertRaises(TimeoutError), self.driver.lease(APP, self.binary, self.art, monotonic()-1, self.stop):
            self.fail()
        self.stop.set()
        with self.assertRaises(InterruptedError), self.lease():
            self.fail()
        self.assertFalse(self.stub.calls)

    def test_dropped_read_and_late_input_rejected(self):
        with self.lease() as (i, link):
            self.assertTrue(link.read(i, 0, monotonic()+1, self.stop).endswith(b'abc'))
        with self.assertRaises(ConnectionError):
            link.tap(i, 2, 'up', monotonic()+1, self.stop)
        self.assertNotIn('tap', self.stub.calls)

    def test_timeout_during_verification_never_claims_device(self):
        from unittest.mock import patch
        from security import paired
        verified = Event()
        verify = paired.verify_build
        def verify_then_expire(*args):
            result = verify(*args)
            verified.set()
            return result
        with patch.object(paired, 'verify_build', verify_then_expire), \
             patch.object(paired, 'monotonic', lambda: 11 if verified.is_set() else 0):
            with self.assertRaises(TimeoutError), self.driver.lease(APP, self.binary, self.art, 10, self.stop):
                self.fail()
        self.assertTrue(verified.is_set())
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.stub.calls, [])

    def test_driver_timeout_quarantines_busy_device(self):
        from unittest.mock import patch
        from security import paired
        # Advance only the lease clock, only after the driver has entered.
        # Hashing files on a mounted volume is not part of driver latency.
        wait = Event()
        self.addCleanup(wait.set)
        entered = []
        def busy(deadline, cancel):
            entered.append(monotonic())
            wait.wait(4)
            return self.pair
        self.stub.authenticate = busy
        with patch.object(paired, 'monotonic', lambda: 11 if entered else 0):
            with self.assertRaises(TimeoutError), self.driver.lease(APP, self.binary, self.art, 10, self.stop):
                self.fail()
            self.assertEqual(len(entered), 1)
            self.assertLess(monotonic() - entered[0], 1.15)
            self.assertTrue(self.lock.exists())
            self.assertNotIn('close', self.stub.calls)
        wait.set()
        for _ in range(100):
            if not self.lock.exists():
                break
            sleep(.02)
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.stub.calls, ['close'])

    def test_confirmed_close_within_driver_budget(self):
        closed = Event()
        def slow_close(deadline, cancel):
            sleep(.35)
            self.stub.record('close')
            closed.set()
            return True
        self.stub.close = slow_close
        try:
            with self.lease():
                self.assertTrue(self.lock.exists())
        finally:
            # Let the old implementation finish its worker on regression.
            if not closed.is_set():
                closed.wait(1)
                sleep(.05)
        self.assertTrue(closed.is_set())
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.stub.calls[-2:], ['release', 'close'])

    def test_late_close_keeps_lock(self):
        def late_close(deadline, cancel):
            sleep(1.08)
            self.stub.record('close')
            return True
        self.stub.close = late_close
        with self.assertRaises(Unavailable), self.lease():
            pass
        self.assertEqual(self.stub.calls[-2:], ['release', 'close'])
        self.assertTrue(self.lock.exists())

    def test_stalled_cleanup_is_not_success(self):
        self.stub.fail = 'release'
        with self.assertRaises(Unavailable), self.lease():
            pass
        self.assertIn('close', self.stub.calls)
        self.assertTrue(self.lock.exists())

    def test_camera_requires_new_picture(self):
        with self.assertRaises(PermissionError), self.lease() as (i, link):
            link.read(i, 0, monotonic()+2, self.stop)
            for _ in range(2):
                link.tap(i, 1, 'cross', monotonic()+2, self.stop)
        self.assertEqual(self.stub.calls.count('tap'), 1)

    def test_invalid_picture_stops_and_restores(self):
        self.stub.read = lambda identity, after, deadline, cancel: b'bad frame'
        with self.assertRaises(Unavailable), open_app(self.driver, self.folder, self.art, self.stop) as session:
            result = session.execute({'operation': 'capture'}, monotonic()+2, self.stop)
            self.assertFalse(result['ok'])
        self.assertEqual(self.stub.calls[-3:], ['release', 'rollback', 'close'])
        self.assertFalse(self.lock.exists())

    def test_negative_cleanup_ack(self):
        self.stub.release = lambda app, deadline, cancel: False
        with self.assertRaises(Unavailable), self.lease():
            pass
        self.assertTrue(self.lock.exists())
        self.assertIn('cleanup_failed', [code for _, code in self.report.events])

    def test_foreign_lock_owner_retained(self):
        with self.assertRaises(Unavailable), self.lease():
            self.lock.write_text('another owner', 'ascii')
        self.assertEqual(self.lock.read_text('ascii'), 'another owner')