"""App-owned pictures from the console channel. Bounded decode, no display grabs."""
from __future__ import annotations

import re
from pathlib import Path

from integration import session as isession
from integration.picture import png

FRAME_KEYS = ("frame_id", "source", "build", "captured_at", "width", "height", "sha256")


def decode_picture(raw: bytes, *, build: str, session: str, source: str = "app",
                   app: str = isession.DEMO_APP):
    """Validate one wire picture against the bound build and session tag."""
    if type(raw) is not bytes:
        raise ValueError("Picture bytes required")
    return isession.decode(raw, source=source, build=build, session=session, app=app)


def compact(snapshot) -> dict:
    """Small metadata reply: no pixels, no extra prose."""
    row = snapshot.compact()
    row["scene"] = snapshot.scene
    row["beat"] = snapshot.beat
    return row


def write_png(snapshot, path) -> Path:
    path = Path(path)
    if path.suffix.lower() != ".png":
        raise ValueError("Use a .png name")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(png(snapshot.frame))
    return path


def changed_region(before, after, *, cell: int = 16) -> dict:
    """Summarise changed cells instead of returning whole pictures."""
    if type(cell) is not int or cell < 1:
        raise ValueError("Use a positive cell size")
    if (before.width, before.height) != (after.width, after.height):
        raise ValueError("Frames differ in size")
    width, height = before.width, before.height
    cells = []
    total = 0
    for top in range(0, height, cell):
        for left in range(0, width, cell):
            region = (left, top, min(cell, width - left), min(cell, height - top))
            count = before.compare(after, region=region)
            if count:
                cells.append({"x": left, "y": top, "w": region[2], "h": region[3], "n": count})
                total += count
    return {"changed_pixels": total, "cells": cells[:48], "cells_total": len(cells)}


def is_hex16(value) -> bool:
    return type(value) is str and bool(re.fullmatch(r"[0-9a-f]{16}", value))
