"""Reviewable single-file source edits for trusted, single-writer projects."""

from __future__ import annotations

import difflib
import errno
import hashlib
import os
import stat
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

MAX_BYTES = 1024 * 1024
_WINDOWS = os.name == "nt"
_SUFFIXES = frozenset({
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl",
})
_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"}
_DEVICES.update(
    prefix + number
    for prefix in ("COM", "LPT")
    for number in "0123456789¹²³"
)


def _check_name(name: str) -> None:
    if (
        not name
        or name in {".", ".."}
        or name.endswith((" ", "."))
        or any(ord(c) < 32 or c in '<>:"|?*' for c in name)
        or name.split(".", 1)[0].rstrip(" ").upper() in _DEVICES
    ):
        raise ValueError("Invalid or reserved path component")


def _root_path(root: str | os.PathLike[str]) -> Path:
    raw = os.fspath(root)
    if not isinstance(raw, str) or not raw:
        raise ValueError("A project directory is required")

    windows = PureWindowsPath(raw)
    if windows.drive.startswith("\\\\") or ".." in windows.parts:
        raise ValueError("Device, network and traversal paths are not allowed")

    if os.name == "nt":
        if bool(windows.drive) != bool(windows.root):
            raise ValueError("Ambiguous project directory")
    elif windows.drive or "\\" in raw:
        raise ValueError("Invalid project directory")

    directory = Path(raw)
    if not directory.is_absolute():
        directory = Path.cwd() / directory
    for part in directory.parts[1:]:
        _check_name(part)
    return directory


def _relative_path(path: str | os.PathLike[str]) -> str:
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw or PureWindowsPath(raw).anchor:
        raise ValueError("Use a relative source path")

    parts = raw.replace("\\", "/").split("/")
    for part in parts:
        _check_name(part)
    if Path(parts[-1]).suffix.lower() not in _SUFFIXES:
        raise ValueError("Expected a C or C++ source or header file")
    return "/".join(parts)


def _inspect(path: Path) -> os.stat_result:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Links and reparse points are not allowed")
    return info


def _read(root: Path, relative: str) -> tuple[bytes, int]:
    target = root / relative
    for parent in reversed(target.parents):
        if not stat.S_ISDIR(_inspect(parent).st_mode):
            raise ValueError("Expected a directory in the source path")

    info = _inspect(target)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected a regular file with exactly one link")
    if info.st_size > MAX_BYTES:
        raise ValueError("Source exceeds the size limit")

    with target.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Source exceeds the size limit")
    return data, stat.S_IMODE(info.st_mode)


def _text(data: bytes) -> str:
    if type(data) is not bytes or len(data) > MAX_BYTES or b"\0" in data:
        raise ValueError("Expected bounded UTF-8 source without NUL bytes")
    return data.decode("utf-8")


def _ending(text: str) -> str:
    remaining = text.replace("\r\n", "")
    if "\r" in remaining or ("\r\n" in text and "\n" in remaining):
        raise ValueError("Mixed or unsupported line endings")
    return "\r\n" if "\r\n" in text else "\n"


def _fragment(value: str, ending: str) -> str:
    if type(value) is not str or len(value) > MAX_BYTES or "\0" in value:
        raise ValueError("Expected a bounded text fragment without NULs")
    value = value.replace("\r\n", "\n")
    if "\r" in value:
        raise ValueError("Unsupported line ending in edit")
    return value.replace("\n", ending)


def _lines(text: str) -> list[str]:
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


@dataclass(frozen=True, slots=True)
class Proposal:
    """An immutable snapshot. Approval must come from a separate trusted UI."""

    root: Path
    path: str
    _before: bytes = field(repr=False)
    _after: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.root, Path) or _root_path(self.root) != self.root:
            raise ValueError("Expected an absolute project directory")
        if type(self.path) is not str or _relative_path(self.path) != self.path:
            raise ValueError("Expected a canonical relative source path")

        before = _text(self._before)
        after = _text(self._after)
        if before == after:
            raise ValueError("The edit must change the source")

        before_ending = _ending(before)
        after_ending = _ending(after)
        if "\n" in before and "\n" in after and before_ending != after_ending:
            raise ValueError("The edit would change line endings")

    @property
    def digest(self) -> str:
        """Bind the absolute project, relative path and exact ordered bytes."""
        digest = hashlib.sha256(b"nero-source-edit-v1\0")
        for value in (
            os.fsencode(self.root),
            self.path.encode("utf-8"),
            self._before,
            self._after,
        ):
            digest.update(len(value).to_bytes(8, "big"))
            digest.update(value)
        return digest.hexdigest()

    @property
    def diff(self) -> str:
        """Return a unified diff, marking missing final newlines explicitly."""
        changes = difflib.unified_diff(
            _lines(_text(self._before)),
            _lines(_text(self._after)),
            fromfile="a/" + self.path,
            tofile="b/" + self.path,
        )
        return "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in changes
        )


def propose(
    root: str | os.PathLike[str],
    path: str | os.PathLike[str],
    old: str,
    new: str,
) -> Proposal:
    """Preview one unambiguous literal replacement without writing anything."""
    directory = _root_path(root)
    relative = _relative_path(path)
    before, _ = _read(directory, relative)
    text = _text(before)
    ending = _ending(text)
    old = _fragment(old, ending)
    new = _fragment(new, ending)

    if not old:
        raise ValueError("The search text cannot be empty")
    start = text.find(old)
    if start < 0 or text.find(old, start + 1) >= 0:
        raise ValueError("Expected exactly one match")

    after = text[:start] + new + text[start + len(old):]
    return Proposal(directory, relative, before, after.encode("utf-8"))


def _windows_access(path: Path) -> bytes:
    """Read the self-relative Windows owner, group and DACL descriptor."""
    import ctypes
    from ctypes import wintypes

    get_security = ctypes.WinDLL(
        "advapi32", use_last_error=True
    ).GetFileSecurityW
    get_security.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )
    get_security.restype = wintypes.BOOL

    # OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION |
    # DACL_SECURITY_INFORMATION.
    information = 0x00000001 | 0x00000002 | 0x00000004
    needed = wintypes.DWORD()
    if not get_security(str(path), information, None, 0, ctypes.byref(needed)):
        error = ctypes.get_last_error()
        if error != 122:  # ERROR_INSUFFICIENT_BUFFER
            raise ctypes.WinError(error)
    if not needed.value:
        raise PermissionError("Cannot verify Windows access permissions")

    buffer = ctypes.create_string_buffer(needed.value)
    if not get_security(
        str(path), information, buffer, len(buffer), ctypes.byref(needed)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if not 0 < needed.value <= len(buffer):
        raise PermissionError("Invalid Windows security descriptor length")
    return buffer.raw[:needed.value]


def _posix_acl(path: Path) -> bytes | None:
    """Return a Linux access ACL, or None only for confirmed absence."""
    getxattr = getattr(os, "getxattr", None)
    if sys.platform != "linux" or not callable(getxattr):
        raise PermissionError("Cannot verify the POSIX access ACL on this host")

    try:
        acl = getxattr(path, "system.posix_acl_access", follow_symlinks=False)
    except OSError as exc:
        if exc.errno == errno.ENODATA:
            return None
        raise PermissionError("Cannot verify the POSIX access ACL") from exc
    except NotImplementedError as exc:
        raise PermissionError("Cannot verify the POSIX access ACL") from exc

    if type(acl) is not bytes or not acl:
        raise PermissionError("Cannot verify the POSIX access ACL")
    return acl


def _check_access(target: Path, temporary: Path) -> None:
    """Reject a replacement whose access permissions cannot be preserved."""
    if _WINDOWS:
        original = _windows_access(target)
        replacement = _windows_access(temporary)
        if not original or original != replacement:
            raise PermissionError(
                "Replacement would change Windows access permissions"
            )
        return

    original = target.stat()
    replacement = temporary.stat()
    if (original.st_uid, original.st_gid) != (
        replacement.st_uid, replacement.st_gid
    ):
        raise PermissionError("Replacement would change file ownership")

    if _posix_acl(target) != _posix_acl(temporary):
        raise PermissionError("Replacement would change the POSIX access ACL")


def _replace(target: Path, data: bytes, mode: int) -> None:
    """Stage in the same directory and replace only after permission checks."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=target.parent, prefix=".nero-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            # Never copy source bytes under unverified access permissions.
            _check_access(target, temporary)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())

        temporary.chmod(mode)
        if stat.S_IMODE(temporary.stat().st_mode) != mode:
            raise PermissionError("Cannot preserve file permission bits")

        # chmod can affect an ACL. Verify the final state before committing.
        _check_access(target, temporary)
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except PermissionError:
                if os.name != "nt":
                    raise
                temporary.chmod(stat.S_IWRITE)
                temporary.unlink(missing_ok=True)


def apply(proposal: Proposal, approval: str) -> Proposal:
    """Apply an approved snapshot atomically and return its unapproved inverse."""
    if type(proposal) is not Proposal:
        raise TypeError("Expected a source edit proposal")
    if type(approval) is not str or approval != proposal.digest:
        raise PermissionError("Approval does not match this proposal")

    current, mode = _read(proposal.root, proposal.path)
    if current != proposal._before:
        raise ValueError("Source has changed; review a new proposal")

    undo = Proposal(proposal.root, proposal.path, proposal._after, current)
    _replace(proposal.root / proposal.path, proposal._after, mode)
    return undo
