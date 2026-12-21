"""Explicit, reversible registration of the local Nero host."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile


NAME = 'nero-host'
FORMAT = 'nero-host-backup-v1'
MAX_CONFIG = 4 * 1024 * 1024


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('duplicate JSON field')
    return value


def reject_number(_):
    raise ValueError('invalid JSON number')


def decode(raw: bytes) -> dict:
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                       parse_constant=reject_number)
    if type(value) is not dict:
        raise ValueError('expected a JSON object')
    return value


def encode(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2)
            + '\n').encode('utf-8')


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_regular(path: Path, maximum: int) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('expected an ordinary, unlinked file')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(info, opened):
            raise ValueError('file changed while opening')
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('file too large')
    return raw


def paths(config, backup) -> tuple[Path, Path]:
    config, backup = Path(config), Path(backup)
    if config.is_symlink() or backup.is_symlink():
        raise ValueError('links are not accepted')
    config = config.resolve(strict=True)
    backup = backup.resolve(strict=False)
    if config == backup:
        raise ValueError('choose a separate backup file')
    return config, backup


def registration() -> dict:
    return {'command': str(Path(sys.executable).resolve()),
            'args': [str(Path(__file__).resolve().with_name('server.py'))]}


def registered(original: bytes) -> bytes:
    data = decode(original)
    servers = data.setdefault('mcpServers', {})
    if type(servers) is not dict:
        raise ValueError('mcpServers must be an object')
    if NAME in servers:
        raise ValueError('nero-host already exists')
    servers[NAME] = registration()
    result = encode(data)
    if len(result) > MAX_CONFIG:
        raise ValueError('resulting configuration too large')
    return result


def replace_checked(path: Path, expected: bytes, replacement: bytes) -> None:
    mode = stat.S_IMODE(path.lstat().st_mode) & 0o777
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.nero-', suffix='.tmp')
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        if read_regular(path, MAX_CONFIG) != expected:
            raise ValueError('configuration changed')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def install(config, backup) -> None:
    config, backup = paths(config, backup)
    original = read_regular(config, MAX_CONFIG)
    updated = registered(original)
    record = {'format': FORMAT, 'target': str(config),
              'original': base64.b64encode(original).decode('ascii'),
              'original_sha256': digest(original),
              'installed_sha256': digest(updated)}
    raw = encode(record)
    fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if read_regular(backup, 2 * MAX_CONFIG) != raw:
        raise ValueError('backup verification failed')
    replace_checked(config, original, updated)


def restore(config, backup) -> None:
    config, backup = paths(config, backup)
    record = decode(read_regular(backup, 2 * MAX_CONFIG))
    fields = {'format', 'target', 'original', 'original_sha256', 'installed_sha256'}
    if (set(record) != fields or any(type(v) is not str for v in record.values())
            or record['format'] != FORMAT or record['target'] != str(config)):
        raise ValueError('backup does not match configuration')
    original = base64.b64decode(record['original'], validate=True)
    if len(original) > MAX_CONFIG or digest(original) != record['original_sha256']:
        raise ValueError('invalid backup contents')
    current = read_regular(config, MAX_CONFIG)
    if digest(current) != record['installed_sha256'] or current != registered(original):
        raise ValueError('configuration changed since installation')
    replace_checked(config, current, original)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=('install', 'restore'))
    parser.add_argument('config', type=Path)
    parser.add_argument('backup', type=Path)
    options = parser.parse_args(argv)
    try:
        if options.action == 'install':
            install(options.config, options.backup)
            print('installed')
        else:
            restore(options.config, options.backup)
            print('restored')
    except FileExistsError:
        print('Backup already exists; choose an unused file.', file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError, OverflowError):
        print('Operation refused: check files, backup or changed configuration.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
