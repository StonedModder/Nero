"""Download and start the latest official ftpsrv payload when FTP is absent.

The owner explicitly authorizes this for their designated development console.
Only the official ps5-payload-dev/ftpsrv release is accepted; the asset digest
from GitHub's API is verified before anything is sent to the loader.
"""

import os
import time
import urllib.request
from hashlib import sha256
from pathlib import Path

from adapters.ps5 import discovery, transport, versions
from integration import lifecycle

LOADER_PORT = 9021
MAX_BYTES = 16 * 1024 * 1024


def store_dir():
    home = Path(os.environ.get("NERO_DEVICE_HOME", str(Path.home() / ".nero-devices")))
    if not home.is_absolute() or ".." in home.parts:
        raise ValueError("invalid device store")
    return home


def _download(url, limit, opener=None):
    opener = urllib.request.urlopen if opener is None else opener
    with opener(url, timeout=10) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("asset too large")
    return data


def obtain(directory=None, *, timeout=10, opener=None):
    """Return (path, metadata) for the verified latest ftpsrv-ps5.elf or None."""
    info = versions.release(timeout=timeout)
    if info is None:
        return None
    asset = info["assets"][versions.ASSET]
    expected = asset["digest"].split(":", 1)[1]
    folder = store_dir() if directory is None else Path(directory)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / versions.ASSET
    if (
        target.is_file()
        and not target.is_symlink()
        and target.stat().st_size == asset["size"]
        and sha256(target.read_bytes()).hexdigest() == expected
    ):
        return target, info
    data = _download(asset["url"], asset["size"], opener)
    if len(data) != asset["size"] or sha256(data).hexdigest() != expected:
        raise ValueError("ftpsrv digest mismatch")
    tmp = folder / ".ftpsrv-ps5.elf.tmp"
    with tmp.open("wb") as handle:
        handle.write(data)
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    return target, info


def start(addr, payload, deadline, cancel, *, loader_port=LOADER_PORT):
    """Send the verified ELF to the loader, then wait for a complete greeting."""
    data = Path(payload).read_bytes()
    if not data.startswith(b"\x7fELF") or len(data) > MAX_BYTES:
        raise lifecycle.Failure("invalid")
    sock, clock = transport.connect_tcp(addr, loader_port, deadline, cancel, cap=3.0)
    try:
        transport.send_all(sock, data, clock, cap=15.0)
        # Keep the loader connection open while the payload starts: keeping it
        # avoids a closed stdout pipe if the payload writes a startup line.
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                return None
            row = discovery.select_ftp(addr, min(deadline, time.monotonic() + 2.5), cancel)
            if row.get("greeting") == "ready":
                return row
            time.sleep(0.25)
    finally:
        sock.close()
    return None


def ensure(addr, deadline, cancel, *, directory=None, opener=None):
    """Return a compact receipt after checking or enabling FTP when authorized."""
    if not discovery._valid(addr):
        return {"status": "invalid_address"}
    row = discovery.select_ftp(addr, min(deadline, time.monotonic() + 4), cancel)
    if row.get("greeting") == "ready":
        return {"status": "ready", "action": "none", "ftp": row}
    if cancel is not None and cancel.is_set() or time.monotonic() >= deadline:
        return {"status": "cancelled" if cancel is not None and cancel.is_set() else "timeout", "ftp": row}
    # Only use an available loader; never download just to fail on a closed port.
    try:
        probe_sock, _ = transport.connect_tcp(addr, LOADER_PORT, min(deadline, time.monotonic() + 2), cancel, cap=2.0)
        probe_sock.close()
    except lifecycle.Failure:
        return {"status": "loader_unavailable", "ftp": row}
    try:
        got = obtain(directory, timeout=10, opener=opener)
    except (OSError, ValueError) as exc:
        return {"status": "download_failed", "reason": type(exc).__name__, "ftp": row}
    if got is None:
        return {"status": "download_failed", "ftp": row}
    payload, info = got
    try:
        final = start(addr, payload, deadline, cancel)
    except lifecycle.Failure as exc:
        return {"status": "start_failed", "reason": str(exc), "ftp": row, "tag": info["tag"]}
    if final is None:
        return {"status": "start_unconfirmed", "ftp": row, "tag": info["tag"]}
    return {
        "status": "ready",
        "action": "started",
        "tag": info["tag"],
        "sha256": sha256(payload.read_bytes()).hexdigest(),
        "ftp": final,
    }
