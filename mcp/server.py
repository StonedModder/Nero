"""Newline JSON-RPC and single-message local CLI."""
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core


def encode(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate field')
    return obj


def reject(_):
    raise ValueError('invalid number')


def decode(text):
    return json.loads(text, object_pairs_hook=unique, parse_constant=reject)


def emit(value):
    with output:
        print(encode(value), flush=True)


output = threading.Lock()


def reply(key, result):
    emit({'jsonrpc': '2.0', 'id': key, 'result': result})


def fault(key, code, text):
    emit({'jsonrpc': '2.0', 'id': key, 'error': {'code': code, 'message': text}})


def identifier(value):
    return type(value) in (int, str) and (type(value) is int or len(value) <= 128)


def serve(bridge=None):
    pending = {}
    lock = threading.Lock()
    state = 0

    def call(key, message, stop):
        try:
            if bridge is None:
                result, extra = core.dispatch(message, stop), []
            else:
                result, extra = bridge.dispatch(message, stop)
            reply(key, {'content': [{'type': 'text', 'text': encode(result)}, *extra],
                        'isError': not result['ok']})
        finally:
            with lock:
                pending.pop(key, None)

    try:
        while True:
            line = sys.stdin.buffer.readline(65537)
            if not line:
                break
            if len(line) > 65536:
                while line and not line.endswith(b'\n'):
                    line = sys.stdin.buffer.readline(65537)
                fault(None, -32700, 'Message too large')
                continue
            try:
                msg = decode(line.decode('utf-8'))
            except (ValueError, RecursionError):
                fault(None, -32700, 'Parse error')
                continue
            if (type(msg) is not dict or msg.get('jsonrpc') != '2.0'
                    or type(msg.get('method')) is not str
                    or set(msg) - {'jsonrpc', 'method', 'id', 'params'}
                    or ('id' in msg and not identifier(msg['id']))):
                fault(None, -32600, 'Invalid message')
                continue
            method, params = msg['method'], msg.get('params', {})
            if 'id' not in msg:
                if type(params) is dict:
                    if method == 'notifications/initialized' and state == 1:
                        state = 2
                    elif method == 'notifications/cancelled':
                        target = params.get('requestId')
                        if identifier(target):
                            with lock:
                                if target in pending:
                                    pending[target][0].set()
                continue
            key = msg['id']
            if type(params) is not dict:
                fault(key, -32602, 'Invalid parameters')
            elif method == 'ping':
                reply(key, {})
            elif method == 'initialize' and state == 0:
                version = params.get('protocolVersion')
                if version not in ('2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25'):
                    version = '2025-06-18'
                state = 1
                reply(key, {'protocolVersion': version, 'capabilities': {'tools': {}},
                            'serverInfo': {'name': 'nero-host', 'version': '1.0'}})
            elif state != 2:
                fault(key, -32002, 'Not initialized')
            elif method == 'tools/list':
                if set(params) - {'_meta'}:
                    fault(key, -32602, 'Invalid parameters')
                else:
                    reply(key, {'tools': core.tools() if bridge is None else bridge.tools()})
            elif method == 'tools/call':
                name, args = params.get('name'), params.get('arguments', {})
                if (type(name) is not str or type(args) is not dict or 'operation' in args
                        or set(params) - {'name', 'arguments', '_meta'}):
                    fault(key, -32602, 'Invalid parameters')
                    continue
                message = {'version': 1, **args, 'operation': name}
                stop = threading.Event()
                worker = threading.Thread(target=call, args=(key, message, stop))
                with lock:
                    if key in pending or len(pending) >= 8:
                        fault(key, -32600, 'Duplicate or busy')
                        continue
                    pending[key] = (stop, worker)
                worker.start()
            else:
                fault(key, -32601, 'Method not found')
    finally:
        with lock:
            jobs = list(pending.values())
        for stop, _ in jobs:
            stop.set()
        core.disconnect()
        for _, worker in jobs:
            worker.join()


def main(argv):
    if not argv:
        serve()
        return
    if len(argv) == 5 and argv[0] == '--title-inbox':
        import importlib.util
        path = Path(__file__).resolve().parents[1] / 'adapters/title_export.py'
        spec = importlib.util.spec_from_file_location('nero_title', path)
        adapter = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(adapter)
            title = adapter.Title(*argv[1:])
        except Exception:
            raise SystemExit('Check title export, private inbox/library, title ID and full folder hash.') from None
        serve(title)
        return
    if len(argv) == 3 and argv[0] == '--display-pair':
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        try:
            from adapters.display import Review
            pair = Review.files(argv[1], argv[2])
        except (ValueError, OSError, ImportError):
            raise SystemExit('Check the source preview and two local 16:9 P6 pictures of equal size.') from None
        serve(pair)
        return
    if len(argv) == 2 and argv[0] == '--host-project-sha256':
        # Startup policy is outside tools/call. Never resolve imports from the project.
        import importlib.util
        script = Path(__file__).resolve().parents[1] / 'cli/nero.py'
        spec = importlib.util.spec_from_file_location('nero_cli', script)
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        try:
            with cli.host_session(argv[1]) as app:
                serve(app)
        except Exception:
            raise SystemExit('Check project, approved PC build and cleanup') from None
        return
    if argv in (['-h'], ['--help']):
        print('Usage: server.py [--doctor | --request JSON | --host-project-sha256 HASH | --display-pair FIRST SECOND]')
        print('--title-inbox SOURCE INBOX TITLE SHA256: verify/stage one pinned export, no console control.')
        print('--display-pair: compare two local P6 pictures. No control or live capture.')
        print('--host-project-sha256: allow this trusted PC build only, in the current project.')
        print('No arguments: read MCP messages from standard input.')
        print('--doctor: check this computer without touching a console.')
        print('--request JSON: send one version 1 message, for example:')
        print(encode({'version': 1, 'operation': 'capabilities'}))
        return
    if argv == ['--doctor']:
        argv = ['--request', encode({'version': 1, 'operation': 'doctor'})]
    try:
        if len(argv) != 2 or argv[0] != '--request' or len(argv[1]) > 65536:
            raise ValueError
        result = core.dispatch(decode(argv[1]))
    except (ValueError, RecursionError):
        result = core.error('invalid')
    finally:
        core.disconnect()
    emit(result)


if __name__ == '__main__':
    main(sys.argv[1:])