"""One directed status request. A reply is not proof of pairing or app access."""

from ipaddress import IPv4Address, IPv4Network
import re
import socket


_PRIVATE = tuple(IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_REQUEST = b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n"
_LIMIT = 4096
_STATUS = {"HTTP/1.1 200 Ok": "ready", "HTTP/1.1 620 Server Standby": "standby"}


def _status(packet):
    if not packet or len(packet) > _LIMIT:
        return None
    try:
        text = packet.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None
    first, *lines = text.rstrip("\n").split("\n")
    headers = {}
    for line in lines:
        key, sep, value = line.partition(":")
        key = key.lower()
        if not sep or not re.fullmatch(r"[a-z0-9-]+", key) or key in headers:
            return None
        if not value.replace("\t", " ").isprintable():
            return None
        headers[key] = value.strip()
    if headers.get("host-type") != "PS5" or not headers.get("host-id"):
        return None
    return _STATUS.get(first)


def probe(address, timeout=2):
    """Return only ok and status. Failure never implies the console is off."""
    if not isinstance(address, str):
        return {"ok": False, "status": "invalid_address"}
    try:
        ip = IPv4Address(address)
    except ValueError:
        return {"ok": False, "status": "invalid_address"}
    # Exclude common network/broadcast suffixes and leave SO_BROADCAST disabled.
    if not any(ip in net for net in _PRIVATE) or ip.packed[-1] in (0, 255):
        return {"ok": False, "status": "invalid_address"}
    if type(timeout) not in (int, float) or not 0 < timeout <= 30:
        return {"ok": False, "status": "invalid_timeout"}

    peer = (str(ip), 9302)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.connect(peer)
            if sock.send(_REQUEST) != len(_REQUEST):
                return {"ok": False, "status": "network_error"}
            packet, source = sock.recvfrom(_LIMIT + 1)
    except socket.timeout:
        return {"ok": False, "status": "timeout"}
    except OSError:
        return {"ok": False, "status": "network_error"}

    state = _status(packet) if source == peer else None
    if state is None:
        return {"ok": False, "status": "invalid_reply"}
    return {"ok": True, "status": state}
