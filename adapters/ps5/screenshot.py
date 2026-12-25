"""PS5 gallery observations, never paired app evidence. No controller or desktop access.

A trusted caller holds the hardware lease and supplies a selected, bounded
FTP session and a one-shot Create callback. Use a physical capture when no
approved controller is available. Never replay input or remove gallery items.
"""

import argparse
import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops

ROOT = "/user/av_contents/photo"
MAX = 24 * 1024 * 1024
SEG = r"[A-Za-z0-9_-]{1,48}"
PHOTO = re.compile(
    re.escape(ROOT)
    + rf"(?:/{SEG}){{0,4}}/[0-9]{{8}}_[0-9]{{6}}_[0-9]{{1,16}}\.(?i:jpeg|jpg|png|jxr)"
)


def allowed(path):
    return isinstance(path, str) and PHOTO.fullmatch(path) is not None


class Gallery:
    """Read-only subset of an already connected ftplib.FTP. No arbitrary paths."""

    def __init__(self, ftp):
        self._ftp = ftp

    def index(self):
        queue = [(ROOT, 0)]
        files = {}
        count = 0
        for directory, depth in queue:

            def row(line, directory=directory, depth=depth):
                nonlocal count
                count += 1
                if count > 25000 or len(line) > 1024:
                    raise ValueError("gallery too large")
                attrs, sep, name = line.partition(" ")
                facts = dict(
                    pair.split("=", 1) for pair in attrs.lower().split(";") if pair
                )
                if not sep or not facts.get("type"):
                    raise ValueError("invalid listing")
                full = directory + "/" + name
                if facts["type"] == "dir" and depth < 4 and re.fullmatch(SEG, name):
                    if len(queue) >= 512:
                        raise ValueError("too many directories")
                    queue.append((full, depth + 1))
                elif facts["type"] == "file" and allowed(full):
                    if full in files:
                        raise ValueError("ambiguous listing")
                    files[full] = int(facts["size"])

            if not self._ftp.retrlines("MLSD " + directory, row).startswith("226 "):
                raise ValueError("incomplete gallery listing")
        return files

    def read(self, path):
        if not allowed(path):
            raise ValueError("not a photo")
        chunks = bytearray()

        def receive(block):
            if len(chunks) + len(block) > MAX:
                raise ValueError("photo too large")
            chunks.extend(block)

        if not self._ftp.retrbinary("RETR " + path, receive).startswith("226 "):
            raise ValueError("incomplete photo")
        return bytes(chunks)


@dataclass(frozen=True)
class Screenshot:
    original: bytes = field(repr=False)
    preview: bytes | None = field(repr=False)
    summary: dict


def _decode(data):
    if type(data) is not bytes or not 0 < len(data) <= MAX:
        raise ValueError("invalid photo length")
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as im:
            if (
                im.width > 8192
                or im.height > 4320
                or im.width * im.height > 16777216
                or getattr(im, "is_animated", False)
            ):
                raise ValueError("invalid screenshot geometry")
            im.load()
            return im.convert("RGB")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError(
            "unsupported or incomplete screenshot; use JPEG or PNG"
        ) from exc


def describe(data, previous=None, *, full=False):
    """Compare original RGB before resizing. Return no image for a duplicate."""
    im = _decode(data)
    info = {
        "source": "ps5-screen",
        "observed_at": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "size": list(im.size),
        "sha256": sha256(data).hexdigest(),
        "view": "preview",
        "changed": None,
    }
    if previous is not None:
        old = _decode(previous.original)
        if old.size == im.size:
            box = ImageChops.difference(old, im).getbbox()
            info["changed"] = box is not None
            if not box and not full:
                info["view"] = "unchanged"
                return Screenshot(data, None, info)
            if box and not full:
                x, y, r, b = box
                info["box"] = list(box)
                if (r - x) * (b - y) < im.width * im.height // 3:
                    roi = (
                        max(0, x - 24),
                        max(0, y - 24),
                        min(im.width, r + 24),
                        min(im.height, b + 24),
                    )
                    info.update(view="crop", crop=list(roi))
                    im = im.crop(roi)
    if full:
        info["view"] = "full"
    else:
        im.thumbnail((640, 360), Image.Resampling.LANCZOS)
    out = BytesIO()
    im.save(out, format="PNG")
    return Screenshot(data, out.getvalue(), info)


def capture(gallery, create_once, *, previous=None, timeout=12, pause=0.35):
    """Observe one new stable console file, never an old 'latest' capture.

    The owner must bound each I/O call by the same budget. An expired or
    failed operation is not evidence about the game or console's health.
    """
    if not (0 < timeout <= 30 and 0 < pause <= 2):
        raise ValueError("invalid wait")
    end = time.monotonic() + timeout

    def check():
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError("no confirmed new PS5 screenshot")
        return left

    baseline = set(gallery.index())
    check()
    if create_once() is not True:
        raise ValueError("unconfirmed trigger")
    candidate = None
    last = None
    while True:
        time.sleep(min(check(), pause))
        check()
        listing = gallery.index()
        check()
        fresh = listing.keys() - baseline
        if not fresh:
            if candidate is not None:
                raise ValueError("new file disappeared")
            continue
        if len(fresh) != 1 or (candidate and candidate not in fresh):
            raise ValueError("ambiguous capture")
        candidate = fresh.pop()
        size = listing[candidate]
        if not allowed(candidate) or not 0 <= size <= MAX:
            raise ValueError("unexpected photo")
        if not size or size != last:
            last = size
            continue
        data = gallery.read(candidate)
        check()
        if len(data) != size:
            raise ValueError("partial screenshot")
        final = gallery.index()
        if final.keys() - baseline != {candidate} or final[candidate] != size:
            raise ValueError("ambiguous or changing screenshot")
        check()
        result = describe(data, previous)
        check()
        return result


def main():
    parser = argparse.ArgumentParser(
        description="Inspect an exported PS5 screenshot locally. Never claims a live session."
    )
    parser.add_argument("image", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()

    def load(path):
        if path.is_symlink() or not path.is_file():
            raise ValueError("expected a regular image")
        with path.open("rb") as handle:
            return handle.read(MAX + 1)

    try:
        if args.out.suffix.lower() != ".png":
            raise ValueError("choose a new PNG")
        previous = describe(load(args.previous)) if args.previous else None
        result = describe(load(args.image), previous, full=args.full)
        if result.preview is not None:
            with args.out.open("xb") as handle:
                handle.write(result.preview)
        print(
            json.dumps(
                dict(result.summary, source="local-export", live=False),
                separators=(",", ":"),
            )
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
