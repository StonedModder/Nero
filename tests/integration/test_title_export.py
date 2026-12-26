"""Fixture files test staging only, not package signatures, import or hardware."""
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from adapters import title_export as export

CLI = [sys.executable, '-IB', ROOT / 'cli/nero.py']


def call(session, action='status', **options):
    request = dict(version=1, operation='title', action=action)
    return session.request({**request, **options}, threading.Event())


def fixture(source, title):
    (source / 'sce_sys').mkdir(parents=True)
    (source / 'sce_sys/param.json').write_text(json.dumps({'titleId': title}), encoding='utf8')
    (source / 'eboot.bin').write_bytes(b'inert data for a folder copy test')
    (source / 'Game data').mkdir()
    (source / 'Game data/table').write_bytes(b'xyz' * 450000)
    (source / 'empty').mkdir()


class Transfer(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.source = self.root / 'test title'
        self.inbox = self.root / 'inbox'
        self.library = self.inbox / 'library'
        self.library.mkdir(parents=True)
        self.title = 'DEMO00001'
        self.target = self.library / self.title
        fixture(self.source, self.title)
        self.info = call(export.Title(self.source), 'inspect')
        self.args = [self.source, self.inbox, self.title, self.info['sha256']]
        self.session = export.Title(*self.args)

    def require_publish(self):
        # Some WSL mounts do not implement atomic no-replace. Exercise the
        # refusal there and require a separate native-filesystem positive run.
        probe = self.root / 'probe'
        probe.mkdir()
        try:
            export._publish(probe, self.root / 'renamed')
        except export.Refused as exc:
            self.assertEqual(str(exc), 'atomic_publish_unsupported')
            self.assertEqual(call(self.session, 'stage')['error'], 'atomic_publish_unsupported')
            self.assertFalse(self.target.exists())
            self.assertEqual(list(self.inbox.iterdir()), [self.library])
            self.skipTest('No atomic no-replace on this volume; set TMPDIR to a native filesystem')

    def test_stage_to_paired_preflight(self):
        from time import monotonic
        from security.paired import verify_staged_title
        self.require_publish()
        # Compute the approval from a fixed roster, not the inventory under test.
        tree = {'Game data': None, 'empty': None, 'sce_sys': None}
        for name in ('eboot.bin', 'Game data/table', 'sce_sys/param.json'):
            data = (self.source / name).read_bytes()
            tree[name] = [len(data), hashlib.sha256(data).hexdigest()]
        encoded = json.dumps(tree, sort_keys=True, separators=(',', ':')).encode()
        approved = hashlib.sha256(encoded).hexdigest()
        handoff = export.Title(self.source, self.inbox, self.title, approved)
        self.assertEqual(call(handoff)['state'], 'absent')
        self.assertEqual(call(handoff, 'stage')['state'], 'staged')
        self.assertEqual(call(handoff)['registration'], 'unknown')
        args = (self.library, self.target, self.title, approved, monotonic()+10, threading.Event())
        self.assertEqual(verify_staged_title(*args), approved[:16])
        # A staged resource can drift even when the executable never changed.
        (self.target / 'Game data/table').write_bytes(b'changed')
        with self.assertRaises(PermissionError):
            verify_staged_title(*args)

    def test_cli_and_installed_tools_two_titles(self):
        self.require_publish()
        tools = self.root / 'tools'
        sp.run([*CLI, 'install', tools], check=True, capture_output=True, timeout=10)
        for name in (self.title, 'NERO54321'):
            if name != self.title:
                self.source = self.root / 'other'
                fixture(self.source, name)
            cmd = [*CLI[:2], tools/'cli/nero.py', 'title']
            info = json.loads(sp.check_output([*cmd, 'inspect', self.source], timeout=10))
            self.assertEqual(info['title'], name)
            opts = [self.source, '--inbox', self.inbox, '--title', name, '--sha256', info['sha256']]
            for action, state in [('status', 'absent'), ('stage', 'staged'), ('stage', 'staged')]:
                report = json.loads(sp.check_output([*cmd, action, *opts], timeout=10))
                self.assertEqual((report['state'], report['registration']), (state, 'unknown'))
            target = self.library / name
            self.assertTrue((target/'empty').is_dir())
            self.assertEqual((target/'Game data/table').read_bytes(), (self.source/'Game data/table').read_bytes())
            self.assertEqual(call(export.Title(target), 'inspect'), info)
        self.assertEqual(sorted(p.name for p in self.library.iterdir()), [self.title, 'NERO54321'])
        sp.run([*CLI, 'uninstall', tools], check=True, capture_output=True, timeout=10)
        self.assertFalse(tools.exists())

    def test_stdio_pins_and_compact_after_observation(self):
        self.require_publish()
        cmd = [*CLI[:2], ROOT/'mcp/server.py', '--title-inbox', *self.args]
        with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, text=True) as p:
            def rpc(n, method, **params):
                msg = dict(jsonrpc='2.0', method=method, params=params)
                if n:
                    msg['id'] = n
                p.stdin.write(json.dumps(msg) + '\n')
                p.stdin.flush()
                if n:
                    return json.loads(p.stdout.readline())['result']
            def ask(n, **args):
                content = rpc(n, 'tools/call', name='title', arguments=args)['content']
                self.assertEqual(len(content), 1)
                text = content[0]['text']
                self.assertNotIn(str(self.root), text)
                return text
            try:
                rpc(1, 'initialize', protocolVersion='2025-06-18')
                rpc(None, 'notifications/initialized')
                self.assertEqual([v['name'] for v in rpc(2, 'tools/list')['tools']], ['title'])
                self.assertFalse(json.loads(ask(3, action='stage', path='other'))['ok'])
                self.assertFalse(self.target.exists())
                self.assertEqual(json.loads(ask(4, action='status'))['state'], 'absent')
                full = ask(5, action='stage')
                rev = json.loads(full)['revision']
                repeat = ask(6, action='status', if_revision=rev)
                self.assertEqual(json.loads(repeat), {'ok': True, 'unchanged': True})
                print('title full and unchanged result UTF-8 bytes:', len(full.encode()), len(repeat.encode()))
                self.assertLess(len(repeat), 0.3 * len(full))
                (self.target/'Game data/table').write_bytes(b'changed')
                self.assertFalse(json.loads(ask(7, action='status', if_revision=rev))['ok'])
            finally:
                p.stdin.close()
                p.wait(timeout=10)
            self.assertEqual(p.returncode, 0)

    def test_existing_foreign_folder_and_empty_race(self):
        real = export._publish
        def race(src, dest):
            self.assertEqual(list(self.library.iterdir()), [])
            dest.mkdir()
            real(src, dest)
        with patch.object(export, '_publish', race):
            self.assertFalse(call(self.session, 'stage')['ok'])
        self.assertEqual(list(self.target.iterdir()), [])
        (self.target/'other').write_bytes(b'unchanged')
        self.assertFalse(call(self.session, 'stage')['ok'])
        self.assertEqual((self.target/'other').read_bytes(), b'unchanged')
        self.assertEqual(list(self.inbox.iterdir()), [self.library])

    def test_content_not_just_file_size_or_short_digest(self):
        args = self.args[:3]
        for other in ('a', 'b'):
            bad = self.args[-1][:16] + other * 48
            self.assertEqual(call(export.Title(*args, bad), 'stage')['error'], 'wrong_digest')
        self.assertEqual(call(export.Title(*self.args[:2], 'DIFF43210', self.args[-1]), 'stage')['error'], 'wrong_title')
        data = self.source / 'Game data/table'
        data.write_bytes(b'000' * 450000)
        self.assertEqual(call(self.session, 'stage')['error'], 'wrong_digest')
        self.assertFalse(self.target.exists())

    def test_ambiguous_metadata(self):
        for bad in (b'{}', b'{', b'[]', b'{"titleId":"DEMO00001","titleId":"DEMO00001"}',
                    b'{"titleId":"../target"}', b'{"titleId":"DEMO00001","x": NaN}'):
            (self.source/export.META).write_bytes(bad)
            self.assertFalse(call(self.session, 'stage')['ok'])
        self.assertFalse(self.target.exists())

    def test_copy_cancelled_and_partial_cleanup(self):
        stop = threading.Event()
        original = export.os.fsync
        def interrupt(fd):
            original(fd)
            stop.set()
        with patch.object(export.os, 'fsync', interrupt):
            reply = self.session.request(dict(version=1, operation='title', action='stage'), stop)
        self.assertEqual(reply['error'], 'cancelled')
        self.assertEqual(list(self.inbox.iterdir()), [self.library])
        self.assertFalse(self.target.exists())

    def test_error_during_promotion_and_readback(self):
        self.require_publish()
        with patch.object(export, '_publish', side_effect=OSError(str(self.root))):
            self.assertEqual(call(self.session, 'stage'), {'ok': False, 'error': 'check_folders'})
        self.assertFalse(self.target.exists())
        real = export._publish
        def corrupt(src, dest):
            real(src, dest)
            (dest/'Game data/table').write_bytes(b'wrong')
        with patch.object(export, '_publish', corrupt):
            self.assertEqual(call(self.session, 'stage')['error'], 'check_destination')
        self.assertEqual(call(self.session, 'stage')['error'], 'destination_conflict')

    def test_filesystem_without_atomic_no_replace(self):
        with patch.object(export, '_publish', side_effect=export.Refused('atomic_publish_unsupported')):
            report = call(self.session, 'stage')
        self.assertEqual(report['error'], 'atomic_publish_unsupported')
        self.assertIn('Windows', report['next'])
        self.assertEqual(list(self.inbox.iterdir()), [self.library])
        self.assertFalse(self.target.exists())

    def test_missing_or_swapped_library_is_not_created(self):
        self.library.rename(self.inbox/'removed')
        self.assertFalse(call(self.session, 'stage')['ok'])
        self.assertFalse(self.library.exists())
        self.library.mkdir()
        if export._directory(self.library) != self.session.library:
            self.assertEqual(call(self.session, 'stage')['error'], 'directory_changed')
        self.assertFalse(self.target.exists())

    def test_precommit_change_aborts_cleanly(self):
        original = export.inventory
        def altered(folder, check, copy_to=None):
            if copy_to:
                (self.source/'Game data/table').write_bytes(b'changed during staging')
            return original(folder, check, copy_to)
        with patch.object(export, 'inventory', altered):
            self.assertEqual(call(self.session, 'stage')['error'], 'source_changed')
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.inbox.iterdir()), [self.library])

    def test_source_changes_after_scratch_readback(self):
        original = export._readback
        def changed(path, check, expected):
            original(path, check, expected)
            if path.parent == self.inbox:
                (self.source / 'Game data/table').write_bytes(b'abc' * 450000)
        with patch.object(export, '_readback', changed):
            result = call(self.session, 'stage')
        self.assertEqual(result.get('error'), 'source_changed', result)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.inbox.iterdir()), [self.library])

    def test_changed_source_does_not_reuse_existing_confirmation(self):
        status = call(self.session, 'stage')
        self.assertTrue(status['ok'], status)
        original = export._readback
        def changed(path, check, expected):
            original(path, check, expected)
            (self.source / 'sce_sys/param.json').unlink()
        with patch.object(export, '_readback', changed):
            result = call(self.session, if_revision=status['revision'])
        self.assertEqual(result.get('error'), 'source_changed', result)
        self.assertTrue((self.target / 'sce_sys/param.json').is_file())

    def test_scope_and_busy(self):
        for action in ('install', 'launch', 'stop', 'inspect', 'prepare'):
            self.assertEqual(call(self.session, action)['error'], 'unsupported')
        for extra in ({'directory': 'x'}, {'operation': 'app'}, {'version': True},
                      {'timeout_ms': 0}, {'timeout_ms': True}, {'if_revision': 'not-a-pin'}):
            self.assertEqual(call(self.session, **extra)['error'], 'invalid')
        with self.session.busy:
            self.assertEqual(call(self.session, 'stage')['error'], 'busy')
        with patch.object(export.time, 'monotonic', side_effect=[1.0, 5.0]):
            self.assertEqual(call(self.session, 'stage', timeout_ms=1)['error'], 'timeout')
        self.assertFalse(self.target.exists())

    def test_source_and_inbox_must_be_separate(self):
        (self.source/'library').mkdir()
        with self.assertRaisesRegex(export.Refused, 'overlap'):
            export.Title(self.source, self.source, *self.args[2:])
        with self.assertRaises(OSError):
            export.Title(self.source, self.root/'missing', *self.args[2:])
        self.assertFalse((self.root/'missing').exists())

    def test_unsafe_names_and_loose_binary(self):
        for name in ('.env', 'private.', 'COM2.bin', 'item:2', 'x\\file', 'a/b'):
            self.assertTrue(not export.NAME.fullmatch(name) or name.endswith('.') or
                            export.RESERVED.fullmatch(name.split('.')[0]))
        (self.source/'.env').write_bytes(b'private')
        self.assertEqual(call(self.session, 'stage')['error'], 'unsafe_path')
        (self.source/'.env').unlink()
        (self.source/'eboot.bin').write_bytes(b'\x7fELF')
        self.assertEqual(call(self.session, 'stage')['error'], 'loose_executable')

    def test_linked_entries_if_available(self):
        made = 0
        for make in (os.link, os.symlink):
            p = self.source/'linked'
            try:
                make(self.source/'eboot.bin', p)
            except (OSError, NotImplementedError):
                continue
            made += 1
            self.assertEqual(call(self.session, 'stage')['error'], 'unsafe_path')
            p.unlink()
        if not made:
            self.skipTest('Filesystem has no link support')

    def test_native_packager_input_is_not_a_title(self):
        self.require_publish()
        build = self.root/'native'
        build.mkdir()
        blob = b'\x7fELF\x02\x01' + bytes(12) + b'\x3e\x00' + b'fixture'
        (build/'nero.elf').write_bytes(blob)
        receipt = dict(target='x86_64-sie-ps5', build='a'*16, sha256=hashlib.sha256(blob).hexdigest())
        (build/'build.json').write_text(json.dumps(receipt), encoding='utf8')
        data = call(export.Title(build), 'inspect')
        self.assertEqual(data['kind'], 'packager_input')
        digest = data['sha256']
        self.assertEqual(call(export.Title(build, self.inbox, self.title, digest), 'stage')['error'],
                         'title_export_required')
        out = self.root/'prepare'
        out.mkdir()
        job = export.Title(build, out, digest=digest, prepare=True)
        self.assertEqual(call(job, 'prepare')['state'], 'prepared')
        self.assertEqual((out/('build-' + 'a'*16)/'nero.elf').read_bytes(), blob)
        (build/'nero.elf').write_bytes(blob + b'drift')
        self.assertEqual(call(job, 'prepare')['error'], 'bad_build')
        self.assertFalse(self.target.exists())


if __name__ == '__main__':
    unittest.main()
