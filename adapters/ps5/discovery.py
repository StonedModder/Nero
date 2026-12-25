"""Directed, read-only service diagnostics. A socket never establishes UI health."""

import argparse
import json
import re
import socket
import time
from ipaddress import IPv4Address

from adapters import presence
from host import devices

FTP_PORTS = (2121, 2120)
APP_PORT = 9100


def _valid(addr):
    try:
        ip = IPv4Address(addr)
    except ValueError:
        return False
    return (
        str(ip) == addr
        and ip.packed[-1] not in (0, 255)
        and any(ip in n for n in presence._PRIVATE)
    )


def _stop(end, cancel):
    if cancel is not None and cancel.is_set():
        return "cancelled"
    if time.monotonic() >= end:
        return "unobserved"
    return None


def _greeting(sock, end, cancel):
    buf = b""
    for index in range(32):
        while b"\n" not in buf:
            if len(buf) >= 512:
                return "invalid"
            if reason := _stop(end, cancel):
                return reason
            sock.settimeout(max(0.001, end - time.monotonic()))
            block = sock.recv(512 - len(buf))
            if not block:
                return "eof"
            buf += block
        if reason := _stop(end, cancel):
            return reason
        line, _, buf = buf.partition(b"\n")
        if len(line) > 511 or not re.fullmatch(rb"[^\r\n\x00]*\r", line):
            return "invalid"
        if line.startswith(b"220 "):
            return "ready"
        if index == 0 and not line.startswith(b"220-"):
            return "invalid"
    return "invalid"


def _tcp(addr, port, deadline, cancel):
    row = {"connect": "unobserved"}
    if port in FTP_PORTS:
        row["greeting"] = "unobserved"
    started = time.monotonic()
    end = min(deadline, started + (4 if port in FTP_PORTS else 2))
    phase = "connect"
    try:
        if reason := _stop(end, cancel):
            row[phase] = reason
            return row
        with socket.create_connection(
            (addr, port), timeout=max(0.001, min(2, end - time.monotonic()))
        ) as sock:
            row.update(
                connect="accepted",
                connect_ms=round((time.monotonic() - started) * 1000),
            )
            if port not in FTP_PORTS:
                return row
            phase = "greeting"
            row[phase] = _greeting(sock, end, cancel)
    except ConnectionRefusedError:
        row[phase] = "refused" if phase == "connect" else "error"
    except TimeoutError:
        row[phase] = "timeout"
    except OSError:
        row[phase] = "error"
    finally:
        row["total_ms"] = round((time.monotonic() - started) * 1000)
    return row


def select_ftp(addr, deadline, cancel=None):
    """Stop at a complete greeting. If neither replies, retain both observations."""
    if not _valid(addr):
        return {"connect": "invalid_address", "greeting": "unobserved"}
    attempts = []
    for port in FTP_PORTS:
        if attempts and _stop(deadline, cancel):
            break
        # Reserve time for the fallback even when the first server is silent.
        end = min(deadline, time.monotonic() + 2) if not attempts else deadline
        row = _tcp(addr, port, end, cancel)
        row["port"] = port
        attempts.append(row)
        if row["greeting"] == "ready":
            break
    if len(attempts) == 1:
        return attempts[0]

    def evidence(row):
        return (
            row["greeting"] == "ready",
            row["connect"] == "accepted",
            row["connect"] == "refused",
        )

    first, second = attempts
    if evidence(first) > evidence(second):
        return dict(first, other=second)
    return dict(second, other=first)


def ensure_ftp(addr, deadline, cancel, state=None):
    """Readiness only. Do not start another service on ambiguous evidence."""
    if not _valid(addr):
        return "invalid_address"
    row = select_ftp(addr, deadline, cancel)
    if cancel is not None and cancel.is_set():
        return "cancelled"
    return row["greeting"] if row["connect"] == "accepted" else row["connect"]


def services(addr, deadline, cancel=None):
    if not _valid(addr):
        return {"ok": False, "status": "invalid_address"}
    reason = _stop(deadline, cancel)
    status = (
        reason
        or presence.probe(
            addr, timeout=max(0.001, min(2, deadline - time.monotonic()))
        )["status"]
    )
    app = _tcp(addr, APP_PORT, deadline, cancel)
    ftp = select_ftp(addr, deadline, cancel)
    seen = status in ("ready", "standby") or any(
        r["connect"] in ("accepted", "refused")
        for r in (app, ftp, ftp.get("other", ftp))
    )
    return {
        "ok": status in ("ready", "standby"),
        "status": status,
        "network": "response" if seen else "unknown",
        "app": app,
        "ftp": ftp,
        "screen": "unknown",
        "title": "unknown",
    }


def connect_services(addr, deadline, cancel=None, *, auto_ftp=True, directory=None, opener=None):
    """Read-only checks, then optionally install and start official ftpsrv."""
    observed = services(addr, deadline, cancel)
    if not auto_ftp or observed.get("status") not in ("ready", "standby"):
        return observed
    if observed.get("ftp", {}).get("greeting") == "ready":
        observed["ftp_setup"] = {"status": "ready", "action": "none", "ftp": observed["ftp"]}
        return observed
    from adapters.ps5 import ftpsrv
    result = ftpsrv.ensure(addr, deadline, cancel, directory=directory, opener=opener)
    observed["ftp_setup"] = result
    if result.get("status") == "ready" and result.get("ftp"):
        observed["ftp"] = result["ftp"]
        observed["network"] = "response"
    return observed


def main(argv=None):
    parser = argparse.ArgumentParser(description="PS5 service diagnostics; optionally enable FTP")
    parser.add_argument("--profile")
    parser.add_argument("--auto-ftp", action="store_true", help="download and start official ftpsrv when FTP is not ready")
    parser.add_argument("address", nargs="?", choices=["-"])
    args = parser.parse_args(argv)
    if args.profile and args.address:
        parser.error("use one target only")
    args.action = "status"
    probe = (lambda addr: connect_services(addr, time.monotonic() + 35)) if args.auto_ftp else (lambda addr: services(addr, time.monotonic() + 10))
    reply = devices.check(args, probe)
    print(json.dumps(reply, separators=(",", ":")))
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())