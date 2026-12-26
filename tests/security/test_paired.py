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


class TitleFixture(Fixture):
    def __init__(self, case):
        super().__init__(case.pair, case.identity)
        self.case = case
        self.targets = []
        self.changes = {}
        self.pipe_start = None

    def launch_title(self, app, artifact, deadline, cancel):
        self.case.assertTrue(self.case.lock.exists())
        self.case.assertEqual((app, artifact), (self.case.pair.app, self.case.art))
        self.record('launch_title')
        return self.identity

    def launch_title_pipes(self, *args):
        assert self.pipe_start is not None
        return self.pipe_start(*args)

    def read(self, identity, after, deadline, cancel):
        return self.case.frame(identity, after + 1, **self.changes)

    def checkpoint(self, app, deadline, cancel):
        self.targets.append(app)
        return super().checkpoint(app, deadline, cancel)

    def release(self, app, deadline, cancel):
        self.targets.append(app)
        return super().release(app, deadline, cancel)

    def rollback(self, app, token, deadline, cancel):
        self.targets.append(app)
        return super().rollback(app, token, deadline, cancel)


class PairedTitle(TestCase):
    """A staged application is not the demo, even on the same device."""
    def setUp(self):
        from adapters.title_export import inventory
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.lock = self.root / 'hardware.lock'
        self.stop = Event()
        self.report = Report()
        self.pair = Pair('local-device', 'TEST12345', Required)
        self.folder = self.root / self.pair.app
        (self.folder / 'sce_sys').mkdir(parents=True)
        (self.folder / 'sce_sys/param.json').write_text(json.dumps({'titleId': self.pair.app}))
        (self.folder / 'eboot.bin').write_bytes(b'local test only')
        self.art = inventory(self.folder, lambda: None)['sha256']
        self.identity = Identity('app', self.pair.app, self.art[:16], 'a' * 16, self.art)
        self.stub = TitleFixture(self)
        self.entries = [(self.pair.device, None, False), (self.pair, self.stub, False)]

    def frame(self, identity, number, **overrides):
        header = dict(version=2, source='app', app=identity.app, build=identity.build,
                      session=identity.session, captured_ms=time_ns() // 1_000_000,
                      frame_id=number, width=480, height=270, format='RGB24', beat=number)
        header.update(overrides)
        return json.dumps(header).encode('ascii') + b'\n' + b'abc' * (480*270-1) + b'xyz'

    def connect(self, **options):
        from startrail import connect_device
        return connect_device(self.pair.device, self.entries, self.root, self.lock,
                              self.report, self.folder, self.art, self.stop,
                              app=self.pair.app, **options)

    def test_select_one_of_two_titles_on_same_device(self):
        other = TitleFixture(self)
        other.pair = replace(self.pair, app='TEST54321')
        other.identity = replace(self.identity, app=other.pair.app)
        selected = (self.pair, self.stub, False)
        unused = (other.pair, other, False)
        for entries in ([unused, selected], [selected, unused]):
            self.entries = entries
            with self.connect() as session:
                self.assertEqual(session.identity, self.identity)
            self.assertFalse(other.calls)
            self.assertFalse(self.lock.exists())
        self.assertEqual(self.stub.calls.count('launch_title'), 2)

    def test_title_pipes_use_enrolled_identity(self):
        import os
        import select
        import threading
        from types import SimpleNamespace
        if not hasattr(select, 'poll'):
            self.skipTest('private pipes require POSIX')
        seen = []
        workers = []

        def start(app, digest, args, end, cancel):
            self.assertEqual((app, digest, args), (self.pair.app, self.art, ('--nero-private-pipe-v2',)))
            rd, wr = os.pipe()
            back, send = os.pipe()
            pipe = SimpleNamespace(stdin=os.fdopen(wr, 'wb', 0), stdout=os.fdopen(back, 'rb', 0),
                                   poll=lambda: None)
            self.addCleanup(pipe.stdin.close)
            self.addCleanup(pipe.stdout.close)

            def serve():
                with os.fdopen(rd, 'rb') as reader, os.fdopen(send, 'wb') as writer:
                    stamp = 0
                    for number, command in enumerate(reader, 1):
                        seen.append(command)
                        stamp = max(stamp + 1, time_ns() // 1_000_000)
                        raw = self.frame(self.identity, number, captured_ms=stamp)
                        writer.write(raw[:-1] + bytes([number]))
                        writer.flush()
            worker = threading.Thread(target=serve, daemon=True)
            workers.append(worker)
            worker.start()
            return pipe, digest

        self.stub.pipe_start = start
        self.entries = [(self.pair, self.stub, True)]
        with self.connect() as session:
            self.assertEqual(session.identity, self.identity)
            self.assertFalse(session.link.supports_pad)
            self.assertEqual(session.latest.frame.frame_id, 1)
            self.assertEqual(session.latest.frame.rgb[-1], 1)
            result = session.execute(dict(operation='input', scope='paired_app', button='cross'),
                                     monotonic()+2, self.stop)
            self.assertTrue(result['ok'])
            reply = session.execute(dict(operation='capture'), monotonic()+2, self.stop)
            self.assertTrue(reply['ok'])
            self.assertEqual(reply['frame']['frame_id'], 2)
            self.assertEqual(session.latest.frame.rgb[-1], 2)
        for worker in workers:
            worker.join(1)
            self.assertFalse(worker.is_alive())
        self.assertEqual(seen, [b'LOOK\n', f'TAP {self.identity.session} 1 cross\n'.encode()])
        self.assertNotIn('launch', self.stub.calls)
        self.assertFalse(self.lock.exists())

    def test_title_pipe_wrong_running_digest_rolls_back(self):
        import select
        if not hasattr(select, 'poll'):
            self.skipTest('private pipes require POSIX')
        # Match the entire routing tag but not the approved folder digest.
        actual = self.art[:-1] + ('f' if self.art[-1] != 'f' else '0')

        def start(app, digest, args, end, cancel):
            self.assertEqual((app, digest), (self.pair.app, self.art))
            self.stub.record('launch_title_pipes')
            # The stream must not even be opened on a digest mismatch.
            return object(), actual

        self.stub.pipe_start = start
        self.entries = [(self.pair, self.stub, True)]
        with self.assertRaises(PermissionError), self.connect():
            self.fail()
        self.assertEqual(self.stub.calls, ['authenticate', 'checkpoint', 'launch_title_pipes',
                                          'release', 'rollback', 'close'])
        self.assertEqual(self.stub.targets, [self.pair.app] * 3)
        self.assertFalse(self.lock.exists())

    def test_other_or_duplicate_registry_never_calls_driver(self):
        legacy, entry = self.entries
        other = (replace(self.pair, app='TEST54321'), self.stub, False)
        for entries in ([legacy], [other], [entry, entry]):
            self.entries = entries
            with self.assertRaises(Unavailable), self.connect():
                self.fail()
        self.entries = [(replace(self.pair, permissions=Required | {'pad'}), self.stub, False)]
        with self.assertRaises(PermissionError), self.connect():
            self.fail()
        self.assertEqual(self.stub.calls, [])

    def test_enrollment_requires_title_capable_driver(self):
        demo = Fixture(self.pair, self.identity)
        with self.assertRaises(Unavailable):
            Launcher(demo, self.pair, self.root, self.lock, self.report)
        for name in ('*', 'TEST1234', '../TEST12345', 'test12345', 'TEST１２３４５', ''):
            with self.assertRaises(PermissionError):
                Launcher(self.stub, replace(self.pair, app=name), self.root, self.lock, self.report)
        self.assertFalse(self.lock.exists())

    def test_full_digest_metadata_and_library_checked_before_auth(self):
        from adapters.title_export import inventory
        approved = self.art
        self.art = self.art[:16] + ('f' if self.art[16] != 'f' else '0') + self.art[17:]
        with self.assertRaises(PermissionError), self.connect():
            self.fail()
        self.art = approved
        (self.folder / 'new-asset').write_bytes(b'changed')
        with self.assertRaises(PermissionError), self.connect():
            self.fail()
        (self.folder / 'sce_sys/param.json').write_text('{"titleId":"TEST54321"}')
        self.art = inventory(self.folder, lambda: None)['sha256']
        with self.assertRaises(PermissionError), self.connect():
            self.fail()
        self.folder = self.folder.rename(self.root / 'different')
        with self.assertRaises(ValueError), self.connect():
            self.fail()
        self.assertEqual(self.stub.calls, [])
        self.assertFalse(self.lock.exists())

    def test_peer_cannot_switch_to_demo_or_change_grants(self):
        for peer in (replace(self.pair, app=APP), replace(self.pair, device='other'),
                     replace(self.pair, permissions=Required | {'pad'})):
            self.stub.pair = peer
            with self.assertRaises(PermissionError), self.connect():
                self.fail()
        self.assertNotIn('checkpoint', self.stub.calls)
        self.assertFalse(self.lock.exists())

    def test_wrong_launch_rolls_back_only_selected_title(self):
        self.stub.identity = replace(self.identity, app='TEST54321')
        with self.assertRaises(PermissionError), self.connect():
            self.fail()
        self.assertEqual(self.stub.calls[-3:], ['release', 'rollback', 'close'])
        self.assertEqual(self.stub.targets, [self.pair.app] * 3)
        self.assertFalse(self.lock.exists())

    def test_wrong_title_or_demo_picture_rolls_back(self):
        for changes in (dict(app='TEST54321'), dict(version=1), dict(source='host'),
                        dict(session='f' * 16), dict(scene='menu'), dict(captured_ms=1)):
            self.stub.changes = changes
            with self.assertRaises(Unavailable), self.connect():
                self.fail()
            self.assertEqual(self.stub.calls[-3:], ['release', 'rollback', 'close'])
            self.assertFalse(self.lock.exists())

    def test_title_frame_adapter(self):
        from adapters.ps5.frames import decode_picture
        raw = self.frame(self.identity, 1)
        args = dict(build=self.identity.build, session=self.identity.session)
        shot = decode_picture(raw, **args, app=self.pair.app)
        self.assertIsNone(shot.stars)
        with self.assertRaises(ValueError):
            decode_picture(raw, **args)

    def test_both_servers_require_title_picture_without_remote_selection(self):
        from unittest.mock import patch
        import startrail

        def use(bridge):
            self.assertEqual(bridge.session.identity, self.identity)
            self.assertIsNotNone(bridge.session.latest)
            self.assertTrue(bridge.require_picture)
            for tool in bridge.tools():
                self.assertNotIn('app', tool['inputSchema']['properties'])
                self.assertNotIn(self.pair.app, tool['description'])
            input_request = dict(version=1, operation='input', button='cross')
            self.assertEqual(bridge.dispatch(input_request, self.stop)[0]['error'], 'stale_frame')
            self.assertNotIn('tap', self.stub.calls)

        launcher = Launcher(self.stub, self.pair, self.root, self.lock, self.report)
        with patch.object(startrail.server, 'serve', side_effect=use) as serve:
            startrail.serve_paired(launcher, self.folder, self.art, self.stop)
            startrail.serve_device(self.pair.device, self.entries, self.root, self.lock,
                                   self.report, self.folder, self.art, self.stop, app=self.pair.app)
            self.assertEqual(serve.call_count, 2)
        self.assertFalse(self.lock.exists())

    def test_verify_staged_title_needs_no_device(self):
        from security.paired import verify_staged_title
        args = (self.root, self.folder, self.pair.app, self.art, monotonic()+5, self.stop)
        self.assertEqual(verify_staged_title(*args), self.identity.build)
        with self.assertRaises(ValueError):
            verify_staged_title(self.folder, *args[1:])
        self.stop.set()
        with self.assertRaises(InterruptedError):
            verify_staged_title(*args)
        self.assertFalse(self.lock.exists())
        self.assertFalse(self.stub.calls)

    def test_title_lease_only_accepts_its_own_selection(self):
        launcher = Launcher(self.stub, self.pair, self.root, self.lock, self.report)
        for name in (APP, 'TEST54321'):
            with self.assertRaises(PermissionError), launcher.lease(
                    name, self.folder, self.art, monotonic()+5, self.stop):
                self.fail()
        self.assertEqual(self.stub.calls, [])
        self.assertFalse(self.lock.exists())

    def test_title_round_trip(self):
        with self.connect() as session:
            self.assertEqual(session.identity, self.identity)
            self.assertEqual(session.latest.frame.frame_id, 1)
            result = session.execute(dict(operation='input', scope='paired_app', button='cross'),
                                     monotonic()+2, self.stop)
            self.assertTrue(result['ok'])
        self.assertEqual(self.stub.calls[:3], ['authenticate', 'checkpoint', 'launch_title'])
        self.assertEqual(self.stub.calls.count('tap'), 1)
        self.assertEqual(self.stub.calls[-2:], ['release', 'close'])
        self.assertFalse(self.lock.exists())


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