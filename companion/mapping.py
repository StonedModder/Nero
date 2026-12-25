"""Map captured pixels to project controls without modifying the frame."""

from pathlib import PureWindowsPath


_SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"}
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
_RESERVED.update(f"{name}{n}" for name in ("COM", "LPT") for n in "123456789¹²³")


def _integer(value):
    return type(value) is int


def _dimensions(width, height):
    if not all(_integer(n) and n > 0 for n in (width, height)):
        raise ValueError("dimensions must be positive integers")


def _box(box, width, height):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise ValueError("box must contain x, y, width and height")
    if not all(_integer(n) for n in box):
        raise ValueError("box coordinates and dimensions must be integers")
    x, y, w, h = box
    _dimensions(w, h)
    if x < 0 or y < 0 or x + w > width or y + h > height:
        raise ValueError("box lies outside the frame")
    return x, y, w, h


def _source(path):
    if not isinstance(path, str) or not path:
        raise ValueError("source must be a relative C/C++ project path")
    if any(ord(c) < 32 or c in '<>:"|?*' for c in path):
        raise ValueError("invalid source path character")
    parts = path.replace("\\", "/").split("/")
    for part in parts:
        if not part or part in (".", "..") or part.endswith((" ", ".")):
            raise ValueError("invalid source path component")
        if part.split(".", 1)[0].rstrip(" ").upper() in _RESERVED:
            raise ValueError("reserved Windows device name")
    if PureWindowsPath(path).suffix.lower() not in _SOURCE_SUFFIXES:
        raise ValueError("source must be a C/C++ source or header file")


def locate(nodes, x, y, width, height):
    """Return the unique node under a frame pixel, or None for a miss."""
    _dimensions(width, height)
    if not (_integer(x) and _integer(y) and 0 <= x < width and 0 <= y < height):
        raise ValueError("point must be an integer pixel inside the frame")
    if not isinstance(nodes, list):
        raise ValueError("nodes must be a list")

    seen = set()
    hit = None
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("each node must be a dictionary")
        identifier = node.get("id")
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError("node id must be a nonempty string")
        if identifier in seen:
            raise ValueError("duplicate node id")
        seen.add(identifier)
        _source(node.get("source"))
        line = node.get("line")
        if not _integer(line) or line < 1:
            raise ValueError("source line must be a positive integer")
        left, top, w, h = _box(node.get("box"), width, height)
        if left <= x < left + w and top <= y < top + h:
            if hit is not None:
                raise ValueError("multiple nodes cover the selected pixel")
            hit = node
    return hit


def _channels(values):
    return all(_integer(n) and 0 <= n <= 255 for n in values)


def visible(rgb, width, height, box, color):
    """Test whether at least half the box exactly matches an RGB color."""
    _dimensions(width, height)
    x, y, w, h = _box(box, width, height)
    if not isinstance(color, (tuple, list)) or len(color) != 3 or not _channels(color):
        raise ValueError("color must contain three integer channels from 0 to 255")
    if not isinstance(rgb, (bytes, bytearray, list, tuple)):
        raise ValueError("rgb must be a flat sequence of RGB channels")
    if len(rgb) != width * height * 3:
        raise ValueError("RGB data length does not match the frame dimensions")
    if isinstance(rgb, (list, tuple)) and not _channels(rgb):
        raise ValueError("RGB channels must be integers from 0 to 255")

    red, green, blue = color
    matches = 0
    for row in range(y, y + h):
        start = (row * width + x) * 3
        for i in range(start, start + w * 3, 3):
            if rgb[i] == red and rgb[i + 1] == green and rgb[i + 2] == blue:
                matches += 1
    return matches * 2 >= w * h


def project(box, width, height, view_w, view_h):
    """Return a floating-point overlay box in a centered aspect-fit view."""
    _dimensions(width, height)
    _dimensions(view_w, view_h)
    x, y, w, h = _box(box, width, height)
    scale = min(view_w / width, view_h / height)
    left = (view_w - width * scale) / 2
    top = (view_h - height * scale) / 2
    return [left + x * scale, top + y * scale, w * scale, h * scale]
