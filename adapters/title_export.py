"""Move one pinned export, without manufacturing or executing a console title.

The operator owns the source and private inbox. Only the final library subfolder
may be watched by an importer. Publishers may race each other, not untrusted
local writers. All filesystem work uses native paths, never model arguments.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import tempfile
import threading
import time


class Refused(Exception):
    pass


TITLE = re.compile('[A-Z]{4}[0-9]{5}')
SHA = re.compile('[0-9a-f]{64}')
NAME = re.compile(r'[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,126}')
RESERVED = re.compile(r'(CON|AUX|NUL|PRN|COM[0-9]|LPT[0-9])', re.I)
META = 'sce_sys/param.json'
BLOCK = 1024 * 1024
MAX_BYTES = 16 * 1024**3


def require(ok, code):
    if not ok:
        raise Refused(code)


def refused(code):
    hints = {
        'atomic_publish_unsupported': 'Use Windows Python for a mounted Windows drive or a native Linux filesystem.',
        'title_export_required': 'Select a complete title folder, not a standalone build.',
        'check_destination': 'Run status before retrying; the final folder may have been published.',
    }
    reply = {'ok': False, 'error': code}
    if code in hints:
        reply['next'] = hints[code]
    return reply


def _safe(item):
    require(not stat.S_ISLNK(item.st_mode) and
            not getattr(item, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'unsafe_path')
    return item


def _directory(path):
    path = Path(path)
    require('..' not in path.parts and (not path.drive or path.is_absolute()), 'unsafe_path')
    path = path.absolute()
    require(path.parent != path, 'unsafe_path')
    for part in (*reversed(path.parents), path):
        info = _safe(part.lstat())
        require(stat.S_ISDIR(info.st_mode), 'not_directory')
    return path, (info.st_dev, info.st_ino)


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'bad_metadata')
    return result


def _meta(data):
    try:
        value = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_unique,
                           parse_constant=lambda _: require(False, 'bad_metadata'))
    except (ValueError, RecursionError):
        raise Refused('bad_metadata') from None
    require(type(value) is dict, 'bad_metadata')
    return value


def _publish(source, final):
    # os.rename would silently replace an existing empty directory on POSIX.
    if os.name == 'nt':
        os.rename(source, final)
        return
    require(sys.platform == 'linux', 'atomic_publish_unsupported')
    import ctypes
    fn = getattr(ctypes.CDLL(None, use_errno=True), 'renameat2', None)
    require(fn is not None, 'atomic_publish_unsupported')
    if fn(-100, os.fsencode(source), -100, os.fsencode(final), 1):  # AT_FDCWD / RENAME_NOREPLACE
        num = ctypes.get_errno()
        if num in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP, errno.EXDEV):
            raise Refused('atomic_publish_unsupported')
        raise OSError(num, 'publish')


def _stamp(info):
    # Windows file descriptors may report the 1601 epoch for ctime.
    stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)
    return stamp if os.name == 'nt' else (*stamp, info.st_ctime_ns)


def inventory(folder, check, copy_to=None):
    """Canonical path, byte count and full digest; include empty folders too."""
    tree, meta, heads = {}, {}, {}
    size = 0
    names = set()

    def visit(here, depth):
        nonlocal size
        check()
        require(depth <= 24, 'size_limit')
        with os.scandir(here) as stream:
            for entry in stream:
                check()
                path = Path(entry.path)
                key = path.relative_to(folder).as_posix()
                name = entry.name
                require(NAME.fullmatch(name) and name[-1] not in ' .'
                        and not RESERVED.fullmatch(name.split('.')[0].rstrip())
                        and len(key) <= 512 and key.lower() not in names, 'unsafe_path')
                require(len(names) < 16384, 'size_limit')
                names.add(key.lower())
                item = _safe(path.lstat())
                dest = copy_to / key if copy_to else None
                if stat.S_ISDIR(item.st_mode):
                    tree[key] = None
                    if dest:
                        dest.mkdir(mode=0o700)
                    visit(path, depth + 1)
                    continue
                require(stat.S_ISREG(item.st_mode) and item.st_nlink == 1, 'unsafe_path')
                size += item.st_size
                require(size <= MAX_BYTES, 'size_limit')
                if key in (META, 'build.json'):
                    require(item.st_size <= BLOCK, 'bad_metadata')
                    meta[key] = bytearray()
                sha = hashlib.sha256()
                flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
                with os.fdopen(os.open(path, flags | getattr(os, 'O_NONBLOCK', 0)), 'rb') as src:
                    require(_stamp(os.fstat(src.fileno())) == _stamp(item), 'source_changed')
                    out = dest.open('xb') if dest else None
                    try:
                        left = item.st_size
                        while left:
                            check()
                            chunk = src.read(min(BLOCK, left))
                            require(chunk, 'source_changed')
                            if left == item.st_size and key in ('nero.elf', 'eboot.bin'):
                                heads[key] = chunk[:20]
                            if key in meta:
                                meta[key].extend(chunk)
                            if out:
                                out.write(chunk)
                            sha.update(chunk)
                            left -= len(chunk)
                        require(not src.read(1) and _stamp(os.fstat(src.fileno())) == _stamp(item),
                                'source_changed')
                        if out:
                            out.flush()
                            os.fsync(out.fileno())
                    finally:
                        if out:
                            out.close()
                tree[key] = item.st_size, sha.hexdigest()

    visit(folder, 0)
    check()
    digest = hashlib.sha256(json.dumps(tree, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    result = {'sha256': digest, 'bytes': size, 'files': sum(v is not None for v in tree.values())}
    if set(tree) == {'build.json', 'nero.elf'} and 'build.json' in meta:
        receipt = _meta(meta['build.json'])
        head = heads.get('nero.elf', b'')
        build = receipt.get('build')
        require(head[:6] == b'\x7fELF\x02\x01' and head[18:20] == b'\x3e\0'
                and receipt.get('target') == 'x86_64-sie-ps5'
                and type(build) is str and re.fullmatch('[0-9a-f]{16}', build)
                and receipt.get('sha256') == tree['nero.elf'][1], 'bad_build')
        return dict(result, kind='packager_input', build=build, binary=tree['nero.elf'][1],
                    next='export_title_with_development_tools')
    require(META in meta and heads.get('eboot.bin'), 'title_export_required')
    require(not heads['eboot.bin'].startswith(b'\x7fELF'), 'loose_executable')
    title = _meta(meta[META]).get('titleId')
    require(type(title) is str and TITLE.fullmatch(title), 'bad_title')
    return dict(result, kind='title_folder', title=title, signatures='not_checked')


def _check_time(stop, end):
    require(not stop.is_set(), 'cancelled')
    require(time.monotonic() < end, 'timeout')


def _readback(path, check, expected):
    _directory(path)
    require(inventory(path, check) == expected, 'destination_conflict')


def _recheck(source, check, expected):
    # The exporter may have written a new revision during copy or readback.
    # A pinned digest belongs to the exact source, not only the scratch tree.
    try:
        current = inventory(source, check)
    except (Refused, OSError) as exc:
        if isinstance(exc, Refused) and str(exc) in ('timeout', 'cancelled'):
            raise
        raise Refused('source_changed') from None
    require(current == expected, 'source_changed')


def _transfer(source, parent, target, expected, check, bound):
    # Temporary tree stays outside the library. Never delete or update a final title.
    scratch = Path(tempfile.mkdtemp(dir=parent, prefix='.nero-'))
    original = _directory(scratch)
    try:
        require(inventory(source, check, scratch) == expected, 'source_changed')
        _readback(scratch, check, expected)
        bound()
        _recheck(source, check, expected)
        require(_directory(scratch) == original, 'destination_changed')
        bound()
        check()
        try:
            _publish(scratch, target)
        except FileExistsError:
            pass  # Concurrent writer: accept only identical readback below.
    finally:
        if os.path.lexists(scratch) and _directory(scratch) == original:
            shutil.rmtree(scratch)
    try:
        bound()
        _readback(target, check, expected)
        bound()
        check()
    except (OSError, Refused):
        raise Refused('check_destination') from None


class Title:
    """The tool cannot choose the title, paths, transport or trusted digest."""
    def __init__(self, source, inbox=None, title=None, digest=None, *, prepare=False):
        self.source = _directory(source)
        self.inbox = self.library = None
        self.title, self.digest, self.prepare = title, digest, prepare
        self.busy = threading.Lock()
        self.last = self.revision = None
        if inbox is not None:
            require(type(digest) is str and SHA.fullmatch(digest), 'full_sha256_required')
            require(prepare or (type(title) is str and TITLE.fullmatch(title)), 'bad_title')
            self.inbox = _directory(inbox)
            base = self.inbox[0]
            self.library = self.inbox if prepare else _directory(base / 'library')
            require(not base.is_relative_to(self.source[0]) and not self.source[0].is_relative_to(base)
                    and not os.path.samefile(base, self.source[0]), 'overlap')

    def _bound(self):
        for pair in (self.source, self.inbox, self.library):
            if pair:
                require(_directory(pair[0]) == pair, 'directory_changed')

    def tools(self):
        return [{'name': 'title', 'description': 'Check or stage one pinned title folder. Not install or launch.',
                 'inputSchema': {'type': 'object', 'additionalProperties': False,
                                 'required': ['action'], 'properties': {
                                     'action': {'type': 'string', 'enum': ['status', 'stage']},
                                     'timeout_ms': {'type': 'integer', 'minimum': 1, 'maximum': 120000},
                                     'if_revision': {'type': 'string', 'pattern': '^[0-9a-f]{16}$'}}}}]

    def dispatch(self, msg, stop):
        return self.request(msg, stop), []

    def request(self, msg, stop):
        if not self.busy.acquire(False):
            return {'ok': False, 'error': 'busy'}
        try:
            require(type(msg) is dict and not set(msg) - {'version', 'operation', 'action', 'timeout_ms', 'if_revision'}
                    and msg.get('operation') == 'title' and type(msg.get('version')) is int and msg['version'] == 1,
                    'invalid')
            action = msg.get('action')
            allowed = ('inspect',) if not self.inbox else (('prepare',) if self.prepare else ('status', 'stage'))
            require(action in allowed, 'unsupported')
            timeout = msg.get('timeout_ms', 30000)
            require(type(timeout) is int and 1 <= timeout <= 120000, 'invalid')
            if 'if_revision' in msg:
                require(action == 'status' and type(msg['if_revision']) is str
                        and re.fullmatch('[0-9a-f]{16}', msg['if_revision']), 'invalid')
            end = time.monotonic() + timeout / 1000
            def check():
                _check_time(stop, end)
            check()
            self._bound()
            source = self.source[0]
            info = inventory(source, check)
            if action == 'inspect':
                return dict(info, ok=True)
            if self.prepare:
                require(info['kind'] == 'packager_input', 'native_build_required')
                name = 'build-' + info['build']
            else:
                require(info['kind'] == 'title_folder', 'title_export_required')
                require(info['title'] == self.title, 'wrong_title')
                name = self.title
            require(info['sha256'] == self.digest, 'wrong_digest')
            target = self.library[0] / name
            self._bound()
            try:
                target.lstat()
            except FileNotFoundError:
                present = False
            else:
                _readback(target, check, info)
                self._bound()
                _recheck(source, check, info)
                present = True
            if not present and action != 'status':
                _transfer(source, self.inbox[0], target, info, check, self._bound)
                present = True
            else:
                self._bound()
                check()
            state = 'prepared' if self.prepare else ('staged' if present else 'absent')
            if self.last != state:
                self.last, self.revision = state, secrets.token_hex(8)
            if msg.get('if_revision') == self.revision:
                return {'ok': True, 'unchanged': True}
            return {'ok': True, 'state': state, 'item': name, 'digest': self.digest[:16],
                    'revision': self.revision, 'registration': 'unknown'}
        except Refused as exc:
            return refused(str(exc))
        except (OSError, ValueError, OverflowError):
            return {'ok': False, 'error': 'check_folders'}
        finally:
            self.busy.release()
