"""Host-only protocol and reversible configuration checks."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import subprocess
import threading
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / 'mcp'


def load(name):
    spec = importlib.util.spec_from_file_location('nero_test_' + name,
                                                  SOURCE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.object(sys, 'dont_write_bytecode', True):
    core = load('core')
    install = load('install')
    with patch.dict(sys.modules, {'core': core}), patch.object(sys, 'path', sys.path.copy()):
        server = load('server')


def send(operation, **fields):
    return core.dispatch({'version': 1, 'operation': operation, **fields})


def rpc(method, key=None, **params):
    message = {'jsonrpc': '2.0', 'method': method, 'params': params}
    if key is not None:
        message['id'] = key
    return json.dumps(message)


def exchange(*lines):
    data = ('\n'.join(lines) + '\n').encode()
    stream = io.TextIOWrapper(io.BytesIO(data), encoding='utf-8')
    output = io.StringIO()
    with stream, patch.object(sys, 'stdin', stream), patch.object(sys, 'stdout', output):
        server.main([])
    return [json.loads(line) for line in output.getvalue().splitlines()]


START = (rpc('initialize', 1, protocolVersion='2025-06-18'),
         rpc('notifications/initialized'))


class StdioIds(unittest.TestCase):
    def setUp(self):
        path = SOURCE.parent / 'tests' / 'bridge' / 'check_stdio.py'
        spec = importlib.util.spec_from_file_location('nero_bridge_test', path)
        assert spec is not None and spec.loader is not None
        self.bridge = importlib.util.module_from_spec(spec)
        with patch.object(sys, 'path', sys.path.copy()):
            spec.loader.exec_module(self.bridge)

    def test_tool_calls_do_not_reuse_request_ids(self):
        response = {'isError': False, 'content': [{'type': 'text', 'text': '{"ok":true}'}]}
        process = object()
        with patch.object(self.bridge, 'rpc', return_value=response) as invoke:
            for _ in range(160):
                self.bridge.call(process, 'doctor')
        ids = [req.args[1] for req in invoke.call_args_list]
        self.assertEqual(len(ids), 160)
        self.assertEqual(len(set(ids)), len(ids))
        self.assertFalse({0, 1}.intersection(ids))  # initialize and tools/list

    def test_rpc_error_identifies_code_without_reflecting_server_details(self):
        from types import SimpleNamespace
        error = {'code': -32600, 'message': 'private text', 'data': 'private detail'}
        raw = json.dumps({'jsonrpc': '2.0', 'id': 7, 'error': error}).encode() + b'\n'
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(raw))
        with patch.object(self.bridge.select, 'select', return_value=([process.stdout], [], [])):
            with self.assertRaisesRegex(AssertionError, r'^MCP request 7 failed: -32600$'):
                self.bridge.rpc(process, 7, 'tools/call')
        self.assertEqual(len(process.stdin.getvalue().splitlines()), 1)


class LocalAdapter:
    paired = True
    capabilities = core.CAPS

    def __init__(self):
        self.calls = []
        self.released = threading.Event()
        self.started = threading.Event()
        self.finished = threading.Event()
        self.block = False
        self.frame = dict(frame_id=1, source='host', build='demo',
                          captured_at='2026-01-01T00:00:00Z', width=480,
                          height=270, sha256='a' * 64, extra='omit')

    def execute(self, message, deadline, cancel):
        self.calls.append(message)
        self.started.set()
        if self.block:
            cancel.wait(2)
            self.finished.set()
            return core.error('cancelled')
        return dict(ok=True, frame=self.frame, cursor=4,
                    entries=['ready', 'omit', {'event': 'input'}], extra='omit')

    def release_all(self):
        self.released.set()


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        core.disconnect()
        self.addCleanup(core.disconnect)

    def test_initialize_list_ping_and_call(self):
        rows = exchange(*START, rpc('ping', 2), rpc('tools/list', 3),
                        rpc('tools/call', 4, name='doctor', arguments={}))
        self.assertEqual(len(rows), 4)
        replies = {row['id']: row['result'] for row in rows}
        self.assertEqual(replies[1]['protocolVersion'], '2025-06-18')
        self.assertEqual(replies[2], {})
        schemas = {t['name']: t['inputSchema'] for t in replies[3]['tools']}
        self.assertEqual(set(schemas), {*core.CAPS, 'doctor', 'capabilities'})
        self.assertTrue(all(not s['additionalProperties'] for s in schemas.values()))
        self.assertEqual(schemas['input']['required'], ['button'])
        self.assertFalse(replies[4]['isError'])
        self.assertEqual(json.loads(replies[4]['content'][0]['text']), send('doctor'))

    def test_invalid_messages_and_recovery(self):
        rows = exchange('{', '[]', '{"id":1,"id":2}', 'x' * 65537,
                        rpc('tools/list', 9), *START,
                        rpc('tools/call', 2, name='status', arguments={'operation': 'input'}),
                        rpc('unknown', 3), rpc('ping', 4))
        self.assertEqual([r['error']['code'] for r in rows if 'error' in r],
                         [-32700, -32600, -32700, -32700, -32002, -32602, -32601])
        self.assertEqual(rows[-1]['result'], {})

    def test_doctor_shortcut_and_help(self):
        output = io.StringIO()
        with patch.object(sys, 'stdout', output):
            server.main(['--doctor'])
        self.assertEqual(json.loads(output.getvalue()), send('doctor'))
        output = io.StringIO()
        with patch.object(sys, 'stdout', output):
            server.main(['--help'])
        self.assertIn('--doctor', output.getvalue())

    def test_cli_and_tool_errors(self):
        for text, expected in [('not-json', core.error('invalid')),
                               ('{"version":1,"operation":"status"}', send('status'))]:
            output = io.StringIO()
            with patch.object(sys, 'stdout', output):
                server.main(['--request', text])
            self.assertEqual(json.loads(output.getvalue()), expected)
        rows = exchange(*START, rpc('tools/call', 2, name='shell', arguments={}))
        result = rows[-1]['result']
        self.assertTrue(result['isError'])
        self.assertEqual(json.loads(result['content'][0]['text']), core.error('unsupported'))

    def test_no_adapter_is_not_a_pairing_result(self):
        missing = dict(core.error('disconnected'), reason='no_adapter',
                       connection_scope='this_server')
        app = LocalAdapter()
        for operation in core.CAPS:
            args = {'button': 'cross'} if operation == 'input' else {}
            with self.subTest(operation=operation):
                self.assertEqual(send(operation, **args), missing)
                self.assertFalse(send('doctor')['adapter_bound'])
                app.paired = False
                core.bind(app)
                self.assertTrue(send('doctor')['adapter_bound'])
                self.assertEqual(send(operation, **args), core.error('unpaired'))
                self.assertEqual(app.calls, [])
                core.disconnect()
        self.assertEqual(send('input'), core.error('invalid'))
        app.paired = True
        core.bind(app)
        self.assertTrue(send('status')['ok'])
        core.disconnect()
        self.assertEqual(send('status'), missing)

    def test_pairing_and_validation(self):
        app = LocalAdapter()
        core.bind(app)
        for op, args in [('status', {'version': True}), ('status', {'timeout_ms': 3001}),
                         ('input', {}), ('input', {'button': 'cross', 'scope': 'global'}),
                         ('input', {'button': 'shell'}), ('capture', {'path': 'other'}),
                         ('logs', {'cursor': -1}), ('logs', {'limit': False}),
                         ('status', {'command': 'anything'})]:
            self.assertEqual(send(op, **args), core.error('invalid'))
        self.assertEqual(send('shell'), core.error('unsupported'))
        self.assertEqual(app.calls, [])
        app.capabilities = ('status',)
        self.assertEqual(send('capture'), core.error('unsupported'))
        self.assertEqual(send('capabilities')['capabilities'], ['status'])
        app.paired = False
        self.assertEqual(send('status'), core.error('unpaired'))

    def test_compact_output_and_release(self):
        app = LocalAdapter()
        core.bind(app)
        self.assertEqual(send('input', button='left')['scope'], 'paired_app')
        self.assertEqual(app.calls[-1]['scope'], 'paired_app')
        self.assertEqual(send('logs', cursor=2, limit=2),
                         core.success(cursor=4, entries=['ready', '[redacted]']))
        self.assertEqual(set(send('capture')['frame']), set(core.FRAME))
        app.frame['width'] = 1
        self.assertEqual(send('capture'), core.error('invalid'))
        core.disconnect()
        self.assertTrue(app.released.is_set())

    def test_invalid_frame_metadata(self):
        app = LocalAdapter()
        core.bind(app)
        for k, v in [('captured_at', 'yesterday'), ('captured_at', '2026-02-30T00:00:00Z'),
                     ('sha256', None), ('source', 'ps5'), ('height', True)]:
            with self.subTest(field=k), patch.dict(app.frame, {k: v}):
                self.assertEqual(send('capture'), core.error('invalid'))

    def test_stdio_child_lifecycle(self):
        # Exercise actual line framing and flushes, including a round-trip
        # after an unsupported call. No editor config or device required.
        with subprocess.Popen([sys.executable, '-I', '-B', str(SOURCE / 'server.py')],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding='utf-8') as child:
            sink, source, errors = child.stdin, child.stdout, child.stderr
            assert sink is not None and source is not None and errors is not None
            timer = threading.Timer(8, child.kill)
            timer.start()

            def ask(method, key=None, **params):
                sink.write(rpc(method, key, **params) + '\n')
                sink.flush()
                if key is not None:
                    response = json.loads(source.readline())
                    self.assertEqual(response['jsonrpc'], '2.0')
                    self.assertEqual(response['id'], key)
                    return response['result']

            try:
                init = ask('initialize', 1, protocolVersion='2025-11-25',
                           capabilities={}, clientInfo=dict(name='test', version='1'))
                self.assertEqual(init['protocolVersion'], '2025-11-25')
                ask('notifications/initialized')
                self.assertEqual(ask('tools/list', 2)['tools'], core.tools())
                answer = ask('tools/call', 3, name='doctor', arguments={})
                self.assertFalse(answer['isError'])
                self.assertEqual(json.loads(answer['content'][0]['text']), send('doctor'))
                refused = ask('tools/call', 4, name='shell', arguments={})
                self.assertTrue(refused['isError'])
                self.assertEqual(json.loads(refused['content'][0]['text']), core.error('unsupported'))
                self.assertEqual(ask('ping', 5), {})
                sink.close()
                self.assertEqual(child.wait(timeout=3), 0)
                self.assertEqual(source.read(), '')
                self.assertEqual(errors.read(), '')
            finally:
                timer.cancel()
                if child.poll() is None:
                    child.kill()
                timer.join(1)

    def test_no_abandoned_queue_after_timeout(self):
        app = LocalAdapter()
        core.bind(app)
        created = []
        original = threading.Thread

        def track(*args, **kwargs):
            created.append(original(*args, **kwargs))
            return created[-1]

        with core._busy, patch.object(threading, 'Thread', track):
            for _ in range(4):
                self.assertEqual(send('status', timeout_ms=10), core.error('timeout'))
            self.assertFalse(any(t.is_alive() for t in created))
        self.assertEqual(app.calls, [])
        self.assertTrue(send('status')['ok'])

    def stalled_cleanup(self, cancel_now):
        gate = threading.Event()
        entered = threading.Event()
        done = threading.Event()
        stop = threading.Event()
        calls, replies = [], []
        app = LocalAdapter()
        app.block = True

        def stalled():
            calls.append(1)
            entered.set()
            gate.wait(3)

        def request():
            replies.append(core.dispatch(dict(version=1, operation='status',
                                               timeout_ms=2000 if cancel_now else 150), stop))
            done.set()

        app.release_all = stalled
        core.bind(app)
        caller = threading.Thread(target=request)
        caller.start()
        try:
            self.assertTrue(app.started.wait(1))
            if cancel_now:
                stop.set()
            self.assertTrue(entered.wait(1))
            self.assertTrue(done.wait(.5), 'response waited for stalled release')
            self.assertEqual(replies, [core.error('cancelled' if cancel_now else 'timeout')])
            self.assertEqual(send('status', timeout_ms=50), core.error('timeout'))
            self.assertEqual(len(app.calls), 1)
        finally:
            gate.set()
            caller.join(2)
        app.block = False
        self.assertTrue(send('status')['ok'])
        self.assertEqual(len(calls), 1)

    def test_timeout_during_stalled_cleanup(self):
        self.stalled_cleanup(False)

    def test_disconnect_during_unresponsive_input(self):
        app = LocalAdapter()
        gate = threading.Event()
        calls, replies = [], []

        def execute(message, deadline, cancel):
            app.started.set()
            gate.wait(3)
            return core.success()

        def release_all():
            calls.append(1)
            app.released.set()

        app.execute = execute
        app.release_all = release_all
        core.bind(app)
        caller = threading.Thread(target=lambda: replies.append(send('input', button='up')))
        caller.start()
        try:
            self.assertTrue(app.started.wait(1))
            core.disconnect()
            self.assertTrue(app.released.wait(1))
            caller.join(1)
            self.assertEqual(replies, [core.error('cancelled')])
            core.bind(LocalAdapter())
            self.assertEqual(send('status', timeout_ms=50), core.error('timeout'))
        finally:
            gate.set()
            caller.join(2)
        self.assertTrue(send('status')['ok'])
        self.assertEqual(len(calls), 1)

    def test_cancel_during_stalled_cleanup(self):
        self.stalled_cleanup(True)

    def test_deadline_and_cancellation(self):
        for cancel_now in (False, True):
            app = LocalAdapter()
            app.block = True
            core.bind(app)
            stop = threading.Event()
            if cancel_now:
                def cancel_when_started():
                    if app.started.wait(1):
                        stop.set()
                helper = threading.Thread(target=cancel_when_started)
                helper.start()
            result = core.dispatch(dict(version=1, operation='status',
                                        timeout_ms=1500 if cancel_now else 150), stop)
            if cancel_now:
                helper.join(2)
            self.assertEqual(result, core.error('cancelled' if cancel_now else 'timeout'))
            self.assertTrue(stop.is_set())
            self.assertTrue(app.finished.wait(1))
            self.assertTrue(app.released.wait(1))


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / 'client.json'
        self.backup = Path(folder.name) / 'backup.json'
        self.original = b'{"theme":"light", "mcpServers":{"other":{"enabled":true}}}\n'
        self.config.write_bytes(self.original)

    def test_round_trip(self):
        install.install(self.config, self.backup)
        data = json.loads(self.config.read_bytes())
        self.assertEqual(data['mcpServers'].pop('nero-host'), install.registration())
        self.assertEqual(data, json.loads(self.original))
        install.restore(self.config, self.backup)
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertTrue(self.backup.is_file())

    def test_stale_restore_and_backup_collision(self):
        install.install(self.config, self.backup)
        saved = self.backup.read_bytes()
        self.config.write_bytes(b'{}')
        with self.assertRaises(ValueError):
            install.restore(self.config, self.backup)
        with self.assertRaises(FileExistsError):
            install.install(self.config, self.backup)
        self.assertEqual(self.config.read_bytes(), b'{}')
        self.assertEqual(self.backup.read_bytes(), saved)

    def test_invalid_config_is_untouched(self):
        for raw in (b'[]', b'{', b'{"a":1,"a":2}', b'{"mcpServers":[]}',
                    b'{"mcpServers":{"nero-host":{}}}'):
            self.config.write_bytes(raw)
            with self.assertRaises(ValueError):
                install.install(self.config, self.backup)
            self.assertEqual(self.config.read_bytes(), raw)
            self.assertFalse(self.backup.exists())


if __name__ == '__main__':
    unittest.main()