"""Named local addresses for one directed status check. Never credentials or pairing."""

import os
import re
import stat
import sys
from pathlib import Path

_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")
_RESERVED = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")


def _error(status):
    return {"ok": False, "status": status}


def _ordinary(p):
    return not p.is_symlink() and not p.is_junction()


def _store():
    # Never derive a private profile location from an untrusted project file.
    home = Path(os.environ.get("NERO_DEVICE_HOME", Path.home() / ".nero-devices"))
    if (not home.is_absolute() or ".." in home.parts or home.parent == home
            or home.drive.startswith("\\\\") or ":" in str(home)[len(home.drive):]):
        raise ValueError
    for node in [*reversed(home.parents), home]:
        if not _ordinary(node) or os.path.lexists(node / ".git"):
            raise ValueError
    if not home.parent.is_dir() or home.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError
    if os.path.lexists(home):
        if not home.is_dir():
            raise ValueError
        if os.name == "posix" and (home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077):
            raise ValueError
    return home


def _read(path):
    if not _ordinary(path):
        raise ValueError
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16:
        raise ValueError
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        if not os.path.samestat(info, os.fstat(handle.fileno())):
            raise ValueError
        data = handle.read(17)
    if not re.fullmatch(rb"[0-9.]{7,15}\n", data):
        raise ValueError
    return data[:-1].decode("ascii")


def resolve(args):
    """Resolve one saved profile or stdin address for a directed action."""
    if getattr(args, "address", None) == "-":
        address = sys.stdin.readline(32).rstrip("\r\n")
        if not re.fullmatch(r"[0-9.]{7,15}", address):
            raise ValueError
        return address
    if getattr(args, "address", None) is not None:
        raise ValueError
    home = _store()
    name = getattr(args, "profile", None)
    if not _NAME.fullmatch(name or "") or _RESERVED.fullmatch(name or ""):
        raise ValueError
    return _read(home / (name + ".nero"))


def check(args, probe):
    address = args.address
    if address == "-":
        address = sys.stdin.readline(32).rstrip("\r\n")
    if args.action == "status" and address is not None:
        return probe(address)
    try:
        home = _store()
        name = args.profile
        if name is None:
            if not home.exists():
                return _error("no_profile")
            for entry in home.iterdir():
                if entry.name.endswith(".nero"):
                    if name is not None:
                        return _error("choose_profile")
                    name = entry.name[:-5]
            if name is None:
                return _error("no_profile")
        if not _NAME.fullmatch(name) or _RESERVED.fullmatch(name):
            return _error("invalid_name")
        path = home / (name + ".nero")
        if args.action == "status":
            if not os.path.lexists(path):
                return _error("no_profile")
            return probe(_read(path))
        if os.path.lexists(path):
            return _error("profile_exists")
        reply = probe(address)
        if not reply["ok"]:
            return reply
        # The directed probe accepts only a canonical local IPv4 literal.
        # Recheck the directory after the network wait; never overwrite a file.
        if _store() != home:
            return _error("unsafe_store")
        home.mkdir(mode=0o700, exist_ok=True)
        if _store() != home:
            return _error("unsafe_store")
        with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb") as handle:
            handle.write(address.encode("ascii") + b"\n")
        if _read(path) != address:
            return _error("unsafe_store")
        return {**reply, "saved": True}
    except (ValueError, OSError, RuntimeError):
        return _error("unsafe_store")