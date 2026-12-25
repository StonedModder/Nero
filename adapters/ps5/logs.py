"""Redacted, bounded application event logs from the console.

Events come from the application's own structured stderr lines (returned over
the loader connection) and its bounded in-app event ring. Only known fields and
short printable values are kept; nothing here reads files on the console.
"""
from __future__ import annotations

import json

KEYS = ("build", "ms", "event", "scene", "frame", "beat", "fps",
        "background", "counter", "stars")
MAX_ROWS = 64


def parse_lines(lines) -> list:
    """Keep structured app events, drop everything else."""
    out = []
    for line in lines:
        text = line.strip()
        if not text.startswith("{") or len(text) > 600:
            continue
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if type(row) is not dict or type(row.get("event")) is not str:
            continue
        clean = {}
        for key in KEYS:
            value = row.get(key)
            if key == "event":
                if len(value) <= 32 and value.isprintable():
                    clean[key] = value
            elif key == "scene":
                if type(value) is str and len(value) <= 16 and value.isprintable():
                    clean[key] = value
            elif key == "build":
                if type(value) is str and len(value) <= 32 and value.isprintable():
                    clean[key] = value
            elif type(value) is int:
                clean[key] = value
        out.append(clean)
        if len(out) >= MAX_ROWS:
            break
    return out


def ring_events(reply) -> list:
    """Parse the bounded in-app ring response: {"events":["name@ms", ...]}."""
    if type(reply) is not dict or reply.get("ok") is not True:
        return []
    rows = []
    if not isinstance(reply.get("events"), list):
        return []
    for item in reply["events"][:MAX_ROWS]:
        if type(item) is not str or len(item) > 48:
            continue
        name, sep, at = item.rpartition("@")
        if not sep or not name or not at.isascii() or not at.isdigit():
            continue
        if len(name) <= 32 and name.replace("_", "a").isalnum():
            rows.append({"event": name, "ms": int(at)})
    return rows


def summary(rows) -> dict:
    counts = {}
    for row in rows:
        name = row.get("event", "")
        counts[name] = counts.get(name, 0) + 1
    return {"count": len(rows), "events": counts, "last": rows[-1] if rows else None}
