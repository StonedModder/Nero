"""Integration checks: real host processes and a separately labelled lease fixture."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion.editor import Bridge
from companion.local import Local
from companion.project import Project, digest
from companion.repair import propose, apply
from companion.session import Session, paired
from companion.workflow import check

EXAMPLE = ROOT / 'examples/sound-menu'


class Sound(unittest.TestCase):
    def test_real_focus_regression_repair_and_undo(self):
        with tempfile.TemporaryDirectory() as folder:
            root = shutil.copytree(EXAMPLE, Path(folder) / 'external')
            path = root / 'menu.c'
            path.write_bytes(path.read_bytes().replace(b'focus + 1', b'focus + 2', 1))
            original = path.read_bytes()
            spec = json.loads((root / 'down.json').read_bytes())
            broken = Project(root)
            report = check(broken, broken.approval, spec)
            self.assertFalse(report['result']['ok'], report)
            self.assertEqual(report['focus'], 'Voice')
            self.assertEqual(len(report['actions']), 1)
            proposal = propose(root, 'menu.c', '"down")) return (focus + 2', '"down")) return (focus + 1')
            self.assertEqual(path.read_bytes(), original)
            undo = apply(proposal, proposal.digest)
            fixed = Project(root)
            self.assertNotEqual(broken.approval, fixed.approval)
            after = check(fixed, fixed.approval, spec)
            self.assertTrue(after['result']['ok'], after)
            self.assertEqual(after['focus'], 'Music')
            self.assertNotEqual(report['build'], after['build'])
            apply(undo, undo.digest)
            self.assertEqual(path.read_bytes(), original)

    def test_compare_uses_failed_step_not_final_focus(self):
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            broken = shutil.copytree(EXAMPLE, Path(folder) / 'broken')
            path = broken / 'menu.c'
            path.write_bytes(path.read_bytes().replace(b'focus + 1', b'focus + 2', 1))
            test = Path(folder) / 'two.json'
            spec = json.loads((EXAMPLE / 'down.json').read_bytes())
            spec['steps'].append(dict(before='Music', button='down', after='Voice'))
            test.write_text(json.dumps(spec), encoding='utf8')
            run = subprocess.run([sys.executable, '-IB', ROOT / 'cli/nero.py', 'session', 'compare',
                                  broken, EXAMPLE, test, '--before-sha', Project(broken).approval,
                                  '--after-sha', Project(EXAMPLE).approval, '--act'], cwd=folder,
                                 capture_output=True, timeout=120)
            self.assertTrue(run.stdout, run.stderr)
            data = json.loads(run.stdout)
            self.assertEqual(data['before']['result']['step'], 1)
            self.assertEqual(data['before']['result']['reason'], 'after: focus diverged')
            self.assertTrue(data['after']['result']['ok'])
            self.assertEqual(data['after']['result']['step'], 2)
            self.assertEqual(data['before']['focus'], 'Voice')
            self.assertEqual(data['after']['focus'], 'Voice')
            self.assertTrue(data['changed_to_pass'])
            self.assertEqual(run.returncode, 0)

    def compare_builds(self, before, after):
        import subprocess
        run = subprocess.run([sys.executable, '-IB', ROOT / 'cli/nero.py', 'session', 'compare',
                              before, after, EXAMPLE / 'down.json', '--before-sha', Project(before).approval,
                              '--after-sha', Project(after).approval, '--act'], cwd=before.parent,
                             capture_output=True, timeout=120)
        self.assertTrue(run.stdout, run.stderr)
        return run.returncode, json.loads(run.stdout)

    def test_compare_pixel_only(self):
        with tempfile.TemporaryDirectory() as folder:
            fixed = shutil.copytree(EXAMPLE, Path(folder) / 'fixed')
            source = fixed / 'main.c'
            raw = source.read_bytes().replace(br'\"focus\":\"%s\",', b'')
            source.write_bytes(raw.replace(b'items[focus], ', b''))
            broken = shutil.copytree(fixed, Path(folder) / 'broken')
            path = broken / 'menu.c'
            path.write_bytes(path.read_bytes().replace(b'focus + 1', b'focus + 2', 1))
            code, data = self.compare_builds(broken, fixed)
            for key, expected in [('before', 'Voice'), ('after', 'Music')]:
                self.assertIsNone(data[key]['reported'])
                self.assertTrue(data[key]['frame']['visible'])
                self.assertEqual(data[key]['focus'], expected)
            self.assertTrue(data['changed_to_pass'])
            self.assertEqual(code, 0)

    def test_compare_conflicting_report_is_not_a_repair(self):
        with tempfile.TemporaryDirectory() as folder:
            conflict = shutil.copytree(EXAMPLE, Path(folder) / 'conflict')
            path = conflict / 'main.c'
            path.write_bytes(path.read_bytes().replace(b'items[focus], ', b'items[0], '))
            code, data = self.compare_builds(conflict, EXAMPLE)
            self.assertEqual(data['before']['focus'], 'Music')
            self.assertEqual(data['before']['reported'], 'Audio')
            self.assertFalse(data['before']['frame']['visible'])
            self.assertTrue(data['after']['result']['ok'])
            self.assertFalse(data['changed_to_pass'])
            self.assertEqual(code, 2)

    def test_recording_limits_include_escaped_unicode(self):
        from companion.workflow import load_test, MAX_TEST_BYTES
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.json'
            a, b = '音' * 100, '乐' * 100
            steps = [dict(before=a, button='down', after=b), dict(before=b, button='up', after=a)] * 32
            spec = dict(name='test', steps=steps)
            raw = json.dumps(spec).encode('ascii')
            self.assertGreater(len(raw), 65536)
            path.write_bytes(raw.ljust(MAX_TEST_BYTES))
            self.assertEqual(load_test(path), spec)
            path.write_bytes(raw.ljust(MAX_TEST_BYTES + 1))
            with self.assertRaises(ValueError):
                load_test(path)
            steps.append(steps[0])
            path.write_bytes(json.dumps(spec).encode('ascii'))
            with self.assertRaises(ValueError):
                load_test(path)

    def test_takeover_serializes_with_pipe_write_and_flush(self):
        from concurrent.futures import ThreadPoolExecutor
        project = Project(EXAMPLE)
        with closing(project.build(project.approval)) as build, closing(Local(build)) as app:
            with closing(Session(app)) as session, ThreadPoolExecutor(2) as pool:
                frame = session.observe()
                session.resume('act')
                session.tap('down', frame['seq'], session.cancel)
                original = app.process.stdin
                lock = app.guard
                at_write = threading.Event()
                proceed = threading.Event()
                attempted = threading.Event()
                order = []

                class Gate:
                    def __enter__(self):
                        if not lock.acquire(blocking=False):
                            attempted.set()
                            lock.acquire()

                    def __exit__(self, *args):
                        lock.release()

                class Pipe:
                    def write(self, data):
                        at_write.set()
                        if not proceed.wait(2):
                            raise OSError('test gate timeout')
                        return original.write(data)

                    def flush(self):
                        original.flush()
                        order.append('flushed')

                    def close(self):
                        original.close()

                def takeover():
                    session.pause()
                    order.append('released')
                    attempted.set()

                with patch.object(app, 'guard', Gate()), patch.object(app.process, 'stdin', Pipe()):
                    reader = pool.submit(session.observe)
                    try:
                        self.assertTrue(at_write.wait(2))
                        release = pool.submit(takeover)
                        self.assertTrue(attempted.wait(2))
                    finally:
                        proceed.set()
                    reader.result(timeout=4)
                    release.result(timeout=4)
                self.assertEqual(order, ['flushed', 'released'])
                self.assertTrue(session.cancel.is_set())
                self.assertEqual(app.delivered, 1)
                self.assertIsNone(app.pending)

    def test_private_evidence_is_opt_in_and_never_overwritten(self):
        import io
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from companion.workflow import run_check
        p = Project(EXAMPLE)
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()) as stdout:
            folder = Path(temp) / 'take'
            args = SimpleNamespace(test=EXAMPLE / 'down.json', evidence=folder, approve=p.approval, pace=40)
            self.assertEqual(run_check(args, p), 0)
            report = json.loads((folder / 'report.json').read_bytes())
            self.assertEqual(report, json.loads(stdout.getvalue()))
            self.assertEqual(report['target'], 'PC')
            self.assertLess(report['start'], report['frame']['seq'])
            pictures = [(folder / name).read_bytes() for name in ('start.png', 'end.png')]
            self.assertTrue(all(b.startswith(b'\x89PNG\r\n\x1a\n') for b in pictures))
            self.assertNotEqual(*pictures)
            with self.assertRaises(FileExistsError):
                run_check(args, p)
            self.assertEqual((folder / 'start.png').read_bytes(), pictures[0])

    def test_read_only_editor(self):
        p = Project(EXAMPLE)
        with closing(p.build(p.approval)) as b, closing(Local(b)) as app, closing(Session(app)) as s:
            bridge = Bridge(s)
            stop = threading.Event()

            def call(name, **args):
                return bridge.dispatch(dict(version=1, operation=name, **args), stop)

            self.assertFalse(call('act')[0]['ok'])
            first = call('observe')[0]['result']['frame']
            self.assertEqual(first['focus'], 'Audio')
            data, images = call('crop', seq=first['seq'], x=0, y=0, width=4, height=4)
            self.assertTrue(data['ok'])
            self.assertTrue(images[0]['data'].startswith('iVBOR'))
            self.assertTrue(call('timeline')[0]['ok'])
            self.assertTrue(call('pause')[0]['ok'])
            with self.assertRaises(ValueError):
                s.resume('act')
            stop.set()
            self.assertFalse(call('observe')[0]['ok'])


class Fixture:
    target = 'PS5'
    session = 'fixture'
    build = digest(b'test')
    seq = 0
    closed = False
    pending = None
    owner = True
    reported = 'menu'

    def owned(self):
        return self.owner

    def frame(self):
        self.seq += 1
        return dict(width=2, height=2, focus=self.reported, seq=self.seq,
                    build=self.build, session=self.session), bytes(12)

    def press(self, button, ms):
        self.pending = button

    def release(self):
        self.pending = None

    def close(self):
        self.closed = True


class CooperatingApp(unittest.TestCase):
    def setUp(self):
        self.app = Fixture()
        self.session = Session(self.app, regions=[('menu', [0, 0, 2, 2], (0, 0, 0))])
        self.addCleanup(self.session.close)

    def test_pixels_not_metadata(self):
        self.app.reported = 'wrong'
        f = self.session.observe()
        self.assertEqual(f['focus'], 'menu')
        self.assertFalse(f['visible'])

    def test_stop_cancels_pending_tap_and_invalidates_old_task(self):
        s = self.session
        f = s.observe()
        s.resume('act')
        token = s.cancel
        s.tap('down', f['seq'], token)
        self.assertEqual(self.app.pending, 'down')
        s.steering.type_note('stop')
        self.assertIsNone(self.app.pending)
        f = s.observe()
        s.resume('act')
        with self.assertRaises(ValueError):
            s.tap('down', f['seq'], token)
        self.assertIsNone(self.app.pending)

    def test_lost_ownership(self):
        s = self.session
        f = s.observe()
        s.resume('act')
        self.app.owner = False
        with self.assertRaises(ValueError):
            s.tap('down', f['seq'], s.cancel)
        self.assertTrue(s.cancel.is_set())

    def test_stale_or_wrong_frame(self):
        s = self.session
        s.observe()
        self.app.seq = 0
        with self.assertRaises(ValueError):
            s.observe()
        original = self.app.frame
        for key in ('build', 'session'):
            def wrong(key=key):
                header, raw = original()
                header[key] = 'wrong'
                return header, raw
            with patch.object(self.app, 'frame', wrong), self.assertRaises(ValueError):
                s.observe()

    def test_no_provider_no_launch(self):
        with self.assertRaises(ValueError), paired(None, 'sound', None, 'x', threading.Event()):
            self.fail()

    def test_lease_fixture_not_hardware(self):
        app = self.app

        class Provider:
            runs = 0
            current_id = None
            installed_id = ('sound', app.build)

            @contextmanager
            def lease(self, *args):
                yield self

            def current(self):
                return self.current_id

            def install(self):
                return app.build

            def installed(self):
                return self.installed_id

            def launch(self):
                self.runs += 1
                self.current_id = ('sound', app.build, app.session)
                return app

        p = Provider()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'artifact'
            path.write_bytes(b'test')
            def lease():
                return paired(p, 'sound', path, app.build, threading.Event())
            with patch.object(p, 'installed_id', ('other', app.build)), self.assertRaises(ValueError), lease():
                self.fail()
            self.assertEqual(p.runs, 0)
            with lease() as live:
                self.assertEqual(live.latest['seq'], 1)
            self.assertTrue(app.closed)
            with self.assertRaises(ValueError), lease():
                self.fail()
            self.assertEqual(p.runs, 1)
