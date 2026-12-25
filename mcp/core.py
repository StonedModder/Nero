"""Local v1 operations. Only trusted host code may bind an adapter."""
from __future__ import annotations

from datetime import datetime
import re
import threading
import time
from typing import Protocol, TypedDict


class Message(TypedDict, total=False):
    version: int
    operation: str
    timeout_ms: int
    button: str
    cursor: int
    limit: int
    scope: str


class Adapter(Protocol):
    paired: bool
    capabilities: tuple[str, ...]

    def execute(self, message: Message, deadline: float,
                cancel: threading.Event) -> dict: ...

    def release_all(self) -> None: ...


CAPS = ('status', 'capture', 'input', 'logs')
ERRORS = ('unsupported', 'unpaired', 'invalid', 'timeout', 'cancelled',
          'stale_frame', 'disconnected')
BUTTONS = ('up', 'down', 'left', 'right', 'cross', 'circle', 'triangle')
FRAME = ('frame_id', 'source', 'build', 'captured_at', 'width', 'height', 'sha256')
COMMON = {'version': {'type': 'integer', 'const': 1, 'default': 1},
          'timeout_ms': {'type': 'integer', 'minimum': 1, 'maximum': 3000,
                         'default': 3000}}
FIELDS = {name: {} for name in (*CAPS, 'capabilities', 'doctor')}
FIELDS['input'] = {'button': {'type': 'string', 'enum': list(BUTTONS)},
                   'scope': {'type': 'string', 'const': 'paired_app'}}
FIELDS['logs'] = {'cursor': {'type': 'integer', 'minimum': 0, 'maximum': 2**53 - 1},
                  'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50}}


def tools() -> list[dict]:
    return [{'name': name, 'description': 'Local host ' + name,
             'inputSchema': {'type': 'object', 'additionalProperties': False,
                             'properties': COMMON | fields,
                             'required': ['button'] if name == 'input' else []}}
            for name, fields in FIELDS.items()]


def error(code: str) -> dict:
    return {'version': 1, 'ok': False, 'error': code}


def success(**data) -> dict:
    return {'version': 1, 'ok': True, **data}


def valid(value, rule: dict) -> bool:
    if rule['type'] == 'integer':
        if type(value) is not int or not rule.get('minimum', 0) <= value <= rule.get('maximum', 2**53 - 1):
            return False
    elif type(value) is not str:
        return False
    return value == rule.get('const', value) and value in rule.get('enum', [value])


_adapter: Adapter | None = None
_guard = threading.RLock()
_busy = threading.Lock()
_active: dict[object, threading.Event] = {}
_running: Adapter | None = None


def release(adapter: Adapter | None) -> None:
    if adapter is not None:
        try:
            adapter.release_all()
        except Exception:
            pass


def bind(adapter: Adapter | None) -> None:
    global _adapter
    with _guard:
        old, _adapter = _adapter, adapter
        for event in _active.values():
            event.set()
        # The operation owns cleanup until its worker and release have both ended.
        if old is None or old is _running:
            return
    release(old)


def disconnect() -> None:
    bind(None)


def compact(op: str, value: dict, message: Message) -> dict:
    if type(value) is not dict or value.get('ok') is not True:
        code = value.get('error') if type(value) is dict else None
        return error(code if code in ERRORS else 'disconnected')
    if op == 'capture':
        frame = value.get('frame')
        if type(frame) is not dict or not all(k in frame for k in FRAME):
            return error('invalid')
        if any(type(frame[k]) is not int or frame[k] != n
               for k, n in [('width', 480), ('height', 270)]):
            return error('invalid')
        for key in ('source', 'build', 'captured_at', 'frame_id'):
            item = frame[key]
            if key == 'frame_id' and type(item) is int and 0 <= item < 2**53:
                continue
            if type(item) is not str or not re.fullmatch(r'[A-Za-z0-9_.:+-]{1,96}', item):
                return error('invalid')
        if ('ps5' in frame['source'].lower() or type(frame['sha256']) is not str
                or not re.fullmatch(r'[0-9a-fA-F]{64}', frame['sha256'])
                or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)', frame['captured_at'])):
            return error('invalid')
        try:
            datetime.fromisoformat(frame['captured_at'])
        except ValueError:
            return error('invalid')
        return success(frame={k: frame[k] for k in FRAME})
    if op == 'logs':
        cursor, entries = value.get('cursor'), value.get('entries')
        if not valid(cursor, FIELDS['logs']['cursor']) or cursor < message['cursor'] or type(entries) is not list:
            return error('invalid')
        safe = []
        for item in entries[:message['limit']]:
            event = item.get('event') if type(item) is dict else item
            safe.append(event if event in (*CAPS, *ERRORS, 'paired', 'ready') else '[redacted]')
        return success(cursor=cursor, entries=safe)
    if op == 'status':
        return success(paired=True, scope='paired_app')
    return success(button=message['button'], scope='paired_app')


def dispatch(request: Message, cancel: threading.Event | None = None) -> dict:
    if type(request) is not dict or not valid(request.get('version'), COMMON['version']):
        return error('invalid')
    op = request.get('operation')
    if type(op) is not str or not op:
        return error('invalid')
    if op not in FIELDS:
        return error('unsupported')
    rules = COMMON | FIELDS[op]
    if any(k != 'operation' and (k not in rules or not valid(v, rules[k]))
           for k, v in request.items()) or (op == 'input' and 'button' not in request):
        return error('invalid')
    message = request.copy()
    if op == 'input':
        message['scope'] = 'paired_app'
    if op == 'logs':
        message.setdefault('limit', 20)
        message.setdefault('cursor', 0)
    deadline = time.monotonic() + message.setdefault('timeout_ms', 3000) / 1000
    stop = cancel or threading.Event()
    if stop.is_set():
        return error('cancelled')
    with _guard:
        adapter = _adapter
        try:
            paired = adapter is not None and adapter.paired is True
            available = [c for c in CAPS if paired and c in adapter.capabilities]
        except Exception:
            return error('disconnected')
        if op in ('doctor', 'capabilities'):
            return success(transport='stdio', paired=paired, capabilities=available,
                           connection_scope='this_server', adapter_bound=adapter is not None,
                           input_scope='paired_app', timeout_ms=3000,
                           on_disconnect='release_all', host=True)
        # This process has no route to an app. No peer was asked to pair.
        if adapter is None:
            return dict(error('disconnected'), reason='no_adapter',
                        connection_scope='this_server')
        if not paired:
            return error('unpaired')
        if op not in available:
            return error('unsupported')
        token = object()
        _active[token] = stop
    done = threading.Event()
    result = error('disconnected')

    cleaning = threading.Event()
    cleaned = threading.Event()

    def cleanup():
        try:
            release(adapter)
        finally:
            cleaned.set()

    def interrupt():
        # Even an unresponsive execute() must receive a release request. Only
        # the operation worker can give the adapter back to the waiting queue.
        with _guard:
            if not done.is_set() and not cleaning.is_set() and _running is adapter:
                cleaning.set()
                try:
                    threading.Thread(target=cleanup, daemon=True).start()
                except RuntimeError:
                    cleaning.clear()  # Worker falls back to its own cleanup.

    def run():
        global _running
        nonlocal result
        try:
            with _guard:
                if stop.is_set() or time.monotonic() >= deadline or _adapter is not adapter:
                    return
                _running = adapter
            if adapter.paired is not True:
                result = error('unpaired')
                return
            result = compact(op, adapter.execute(message.copy(), deadline, stop), message)
        except Exception:
            result = error('disconnected')
        finally:
            with _guard:
                failed = stop.is_set() or time.monotonic() >= deadline or not result.get('ok')
                need_release = _running is adapter and failed
                own_cleanup = need_release and not cleaning.is_set()
                if own_cleanup:
                    cleaning.set()
                if not need_release:
                    _running = None
                    done.set()
            if need_release:
                if own_cleanup:
                    cleanup()
                else:
                    cleaned.wait()
                with _guard:
                    _running = None
                    done.set()
            _busy.release()

    try:
        # Wait within the caller's budget. A stalled adapter gets at most one
        # worker; queued calls never leave extra waiting threads behind.
        while not stop.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                stop.set()
                return error('timeout')
            if _busy.acquire(timeout=min(.01, left)):
                break
        else:
            return error('cancelled')
        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError:
            _busy.release()
            return error('disconnected')
        while not stop.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                stop.set()
                interrupt()
                return error('timeout')
            if done.wait(min(left, .01)) and not stop.is_set():
                if time.monotonic() >= deadline:
                    stop.set()
                    return error('timeout')
                if not result.get('ok'):
                    stop.set()
                return result
        interrupt()
        return error('cancelled')
    finally:
        with _guard:
            _active.pop(token, None)