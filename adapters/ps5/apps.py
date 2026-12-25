"""Read ShadowMount launch lifecycle state and control the running big app.

ShadowMount Plus publishes launch evidence in its debug log:
  [GAME] started: PPSA12849 pid=123 app_id=0x12345678
The app-control payload (nero-appctl.elf, built from appctl.c) supplies the
running title and requests a kill only when the exact title matches.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import time
from pathlib import Path

from adapters.ps5 import discovery, transport
from integration import lifecycle

SHADOWMOUNT_PORT = 10101
APPCTL_PORT = 9117
LOADER_PORT = 9021
TITLE = re.compile(r"[A-Z]{4}[0-9]{5}")
_START = re.compile(
    r"\[GAME\] started: ([A-Z]{4}[0-9]{5}) pid=([0-9]+) app_id=0x([0-9A-Fa-f]{1,8})\s*\r?$",
    re.MULTILINE,
)
_EXIT = re.compile(
    r"\[GAME\] (?:process exited, awaiting same-app handoff|finalizing stopped application): "
    r"([A-Z]{4}[0-9]{5}) pid=([0-9]+)",
    re.MULTILINE,
)


def _valid_title(title):
    return isinstance(title, str) and TITLE.fullmatch(title) is not None


def _valid_timeout(timeout, limit=120):
    return type(timeout) in (int, float) and 0 < timeout <= limit


def shadowmount_log(addr, timeout=5):
    """Bounded read of ShadowMount's debug-log API (never sends device data)."""
    if not discovery._valid(addr) or not _valid_timeout(timeout, 10):
        return {"ok": False, "error": "invalid_request"}
    conn = http.client.HTTPConnection(addr, SHADOWMOUNT_PORT, timeout=timeout)
    try:
        conn.request(
            "POST",
            "/api/v1/debug-log",
            body=b'{"max_bytes":262144}',
            headers={"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        body = response.read(300001)
        if response.status != 200 or len(body) > 300000:
            return {"ok": False, "error": "shadowmount_http"}
        data = json.loads(body)
        if not isinstance(data, dict) or data.get("status") != 0:
            return {"ok": False, "error": "shadowmount_reply"}
        content = data.get("content")
        total = data.get("file_size", data.get("total_bytes"))
        if not isinstance(content, str) or len(content.encode("utf-8")) > 262144:
            return {"ok": False, "error": "shadowmount_reply"}
        if type(total) is not int or total < 0:
            return {"ok": False, "error": "shadowmount_reply"}
        return {"ok": True, "content": content, "total_bytes": total}
    except (OSError, http.client.HTTPException, ValueError):
        return {"ok": False, "error": "shadowmount_unavailable"}
    finally:
        conn.close()


def _starts(content):
    return {
        (match.group(1), int(match.group(2)), "0x" + match.group(3).lower())
        for match in _START.finditer(content)
    }


def _exits(content):
    return {(match.group(1), int(match.group(2))) for match in _EXIT.finditer(content)}


def appctl_command(addr, line, timeout=4):
    """One bounded line to the app-control payload; one answer line back."""
    if (
        not discovery._valid(addr)
        or not _valid_timeout(timeout, 30)
        or not isinstance(line, str)
        or not line
        or len(line) > 64
        or any(c in line for c in "\r\n\0")
    ):
        return {"ok": False, "error": "invalid_request"}
    try:
        sock, clock = transport.connect_tcp(
            addr, APPCTL_PORT, time.monotonic() + timeout, None, cap=timeout
        )
    except (OSError, ValueError, lifecycle.Failure):
        return {"ok": False, "error": "appctl_unavailable"}
    try:
        transport.send_all(sock, (line + "\n").encode("ascii"), clock)
        raw, _ = transport.recv_line(sock, clock, limit=256, cap=2.0)
    except (OSError, ValueError, lifecycle.Failure):
        return {"ok": False, "error": "appctl_unavailable"}
    finally:
        sock.close()
    try:
        reply = raw.decode("ascii").rstrip("\r")
    except UnicodeDecodeError:
        return {"ok": False, "error": "appctl_reply"}
    if reply.startswith("ERR "):
        return {"ok": False, "error": reply[4:].split(" ", 1)[0], "reply": reply}
    if not reply.startswith("OK") or len(reply) > 256:
        return {"ok": False, "error": "appctl_reply"}
    return {"ok": True, "reply": reply}


def appctl_status(addr, timeout=4):
    """Parse the app-control payload's current big-app status."""
    result = appctl_command(addr, "status", timeout)
    if not result["ok"]:
        return result
    reply = result["reply"]
    if reply == "OK none":
        return {"ok": True, "running": False}
    match = re.fullmatch(r"OK app_id=0x([0-9a-fA-F]{8}) title=([A-Za-z0-9]+)", reply)
    if not match:
        return {"ok": False, "error": "appctl_reply"}
    return {
        "ok": True,
        "running": match.group(2) != "unknown",
        "app_id": "0x" + match.group(1).lower(),
        "title": match.group(2),
    }


def verify_launch(addr, title, timeout=20, poll=0.5):
    """Confirm a new launch from ShadowMount's lifecycle log, then app state."""
    if not discovery._valid(addr) or not _valid_title(title):
        return {"ok": False, "error": "invalid_request"}
    if not _valid_timeout(timeout, 120) or type(poll) not in (int, float) or not 0.1 <= poll <= 5:
        return {"ok": False, "error": "invalid_request"}
    start = time.monotonic()
    deadline = start + timeout
    first = shadowmount_log(addr)
    baseline = _starts(first["content"]) if first.get("ok") else None
    baseline_status = appctl_status(addr)
    if baseline is None and not baseline_status.get("ok"):
        return {"ok": False, "error": "observe_unavailable"}
    baseline_running = (
        baseline_status.get("running")
        and baseline_status.get("title") == title
        if baseline_status.get("ok")
        else None
    )
    was_running = baseline_running
    while time.monotonic() < deadline:
        if baseline is not None:
            log = shadowmount_log(addr)
            if log.get("ok"):
                starts = [item for item in _starts(log["content"]) if item not in baseline]
                matching = [item for item in starts if item[0] == title]
                if matching:
                    launched = max(matching)
                    exits = _exits(log["content"])
                    exited = (launched[0], launched[1]) in exits
                    state = appctl_status(addr)
                    confirmed = (
                        state.get("ok")
                        and state.get("running")
                        and state.get("title") == title
                        and state.get("app_id") == launched[2]
                    )
                    return {
                        "ok": True,
                        "state": "started",
                        "title": title,
                        "pid": launched[1],
                        "app_id": launched[2],
                        "evidence": "shadowmount",
                        "running": bool(confirmed),
                        "exit_observed": exited,
                    }
        status = appctl_status(addr)
        if status.get("ok"):
            now_running = bool(status.get("running") and status.get("title") == title)
            if now_running and was_running is False:
                return {
                    "ok": True,
                    "state": "started",
                    "title": title,
                    "evidence": "appctl",
                    "running": True,
                    "exit_observed": False,
                }
            was_running = now_running
        time.sleep(min(poll, max(0.0, deadline - time.monotonic())))
    return {"ok": False, "state": "not_observed", "title": title}


def kill_app(addr, title, timeout=8, poll=0.25):
    """Request a kill for the exact title, then verify it is no longer running."""
    if not discovery._valid(addr) or not _valid_title(title):
        return {"ok": False, "error": "invalid_request"}
    if not _valid_timeout(timeout, 60) or type(poll) not in (int, float) or not 0.1 <= poll <= 5:
        return {"ok": False, "error": "invalid_request"}
    before = appctl_status(addr)
    if before.get("ok") and not before.get("running"):
        return {"ok": False, "state": "no_app"}
    deadline = time.monotonic() + timeout
    request = appctl_command(addr, "kill " + title, min(5, timeout))
    if not request.get("ok"):
        return {
            "ok": False,
            "state": request.get("error", "kill_failed"),
            "reply": request.get("reply"),
        }
    match = re.match(r"OK requested app_id=0x([0-9a-fA-F]{8}) title=([A-Z0-9]+)", request["reply"])
    if not match:
        return {"ok": False, "state": "appctl_reply"}
    app_id = "0x" + match.group(1).lower()
    while time.monotonic() < deadline:
        status = appctl_status(addr)
        if status.get("ok") and (
            not status.get("running") or status.get("title") != title
        ):
            return {
                "ok": True,
                "state": "closed",
                "title": title,
                "app_id": app_id,
                "verified": True,
            }
        time.sleep(min(poll, max(0.0, deadline - time.monotonic())))
    return {"ok": False, "state": "unconfirmed", "title": title, "app_id": app_id}


def appctl_payload():
    override = os.environ.get("NERO_APPCTL_ELF")
    if override:
        return Path(override)
    return Path.home() / ".nero-devices" / "nero-appctl.elf"


def ensure_appctl(addr, timeout=10, payload=None):
    """Return ready try; load the cached payload through the loader if needed."""
    if not discovery._valid(addr) or not _valid_timeout(timeout, 60):
        return {"ok": False, "error": "invalid_request"}
    status = appctl_status(addr)
    if status.get("ok"):
        return {"ok": True, "state": "ready", "action": "none"}
    path = appctl_payload() if payload is None else Path(payload)
    try:
        data = path.read_bytes()
    except OSError:
        return {"ok": False, "error": "payload_missing"}
    if len(data) > 16 * 1024 * 1024 or not data.startswith(b"\x7fELF"):
        return {"ok": False, "error": "invalid_payload"}
    sock = None
    try:
        sock, clock = transport.connect_tcp(
            addr, LOADER_PORT, time.monotonic() + timeout, None, cap=3.0
        )
        transport.send_all(sock, data, clock, cap=15.0)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = appctl_status(addr, min(2, max(0.2, deadline - time.monotonic())))
            if status.get("ok"):
                return {"ok": True, "state": "ready", "action": "loaded"}
            time.sleep(0.25)
        return {"ok": False, "error": "load_unconfirmed"}
    except (OSError, ValueError, lifecycle.Failure):
        return {"ok": False, "error": "loader_unavailable"}
    finally:
        if sock is not None:
            sock.close()
