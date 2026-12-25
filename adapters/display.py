"""Compare selected pictures or read Star Trail's N1 stripe. No device access or trust decision."""
import binascii
import hashlib
import os
from pathlib import Path
import re
import stat


MAX_BYTES = 3840 * 2160 * 3 + 128
PPM = re.compile(rb"P6\s+([1-9][0-9]{2,3})\s+([1-9][0-9]{2,3})\s+255(?:\r\n|\n| )")


def _check_content(rgb, width, height):
    # The game and menus contain a two-dimensional picture. Compute 12x12
    # area averages across the entire upper 90%, excluding the ID stripe.
    # No point sampling: narrow bright lines must not alias into large tiles.
    grid = []
    stride = width * 3
    for y in range(12):
        first = height * 9 * y // 120
        last = height * 9 * (y + 1) // 120
        band = []
        for x in range(12):
            left = (width * x // 12) * 3
            right = (width * (x + 1) // 12) * 3
            total = sum(sum(rgb[i + left:i + right]) for i in range(first * stride, last * stride, stride))
            band.append(total // ((last - first) * (right - left)))
        grid.append(band)
    for lines in (grid, zip(*grid)):
        if sum(max(line) - min(line) >= 22 for line in lines) < 3:
            raise ValueError('Blank or low-contrast scene. Use compare-display to check for dim detail.')


def read_tag(rgb, width, height, expected_build):
    """Read a full, unbordered RGB24 picture, never a console identity."""
    if not isinstance(expected_build, str) or not re.fullmatch('[0-9a-f]{16}', expected_build):
        raise ValueError('Use the 16 lowercase hexadecimal digits in the build receipt.')
    if (type(width) is not int or type(height) is not int or not 960 <= width <= 3840
            or width * 9 != height * 16 or not isinstance(rgb, (bytes, bytearray))
            or len(rgb) != width * height * 3):
        raise ValueError('Use an uncropped 16:9 RGB picture, 960x540 to 3840x2160.')
    _check_content(rgb, width, height)
    packet = bytearray(16)
    for bit in range(128):
        # Centers of 3x3 logical cells in the original 480x270 canvas.
        row, col = divmod(bit, 32)
        x = (2 * (342 + 3 * col) + 3) * width // 960
        y = (2 * (255 + 3 * row) + 3) * height // 540
        sample = 0
        for scan in range(y - 1, y + 2):
            start = (scan * width + x - 1) * 3
            sample += sum(rgb[start:start + 9])
        if 85 * 27 < sample < 170 * 27:
            raise ValueError('Unclear stripe. Check for borders or overlays.')
        if sample >= 170 * 27:
            packet[bit // 8] |= 128 >> (bit % 8)
    if packet[:2] != b'N1' or binascii.crc_hqx(packet[:14], 0xffff) != int.from_bytes(packet[14:], 'big'):
        raise ValueError('Missing or damaged Star Trail stripe.')
    if packet[2:10].hex() != expected_build:
        raise ValueError('The picture shows a different build.')
    frame = int.from_bytes(packet[10:14], 'big')
    if not frame:
        raise ValueError('Invalid frame number. Take another picture.')
    return {'build': expected_build, 'frame_id': frame, 'width': width, 'height': height,
            'rgb_sha256': hashlib.sha256(rgb).hexdigest()}


def _read_rgb(path):
    path = Path(path).absolute()
    if os.name == 'nt' and (path.drive.startswith('\\\\') or ':' in str(path)[2:]):
        raise ValueError('Select local pictures without streams.')
    try:
        for part in (path, *path.parents):
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('Use regular pictures without links.')
        if not stat.S_ISREG(path.lstat().st_mode) or path.suffix.lower() != '.ppm':
            raise ValueError('Select a regular .ppm file.')
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        with os.fdopen(os.open(path, flags | getattr(os, 'O_NONBLOCK', 0)), 'rb') as photo:
            info = os.fstat(photo.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
                raise ValueError('Invalid picture file or size.')
            data = photo.read(info.st_size + 1)
    except OSError:
        raise ValueError('Cannot open picture. Check both file locations.') from None
    header = PPM.match(data[:128])
    if not header or len(data) != info.st_size:
        raise ValueError('Expected one binary P6 picture with a maximum value of 255.')
    return data[header.end():], int(header[1]), int(header[2])


def read_picture(path, build):
    return read_tag(*_read_rgb(path), build)


def _signal(frame):
    if frame.blank(2):
        return 'flat'
    level = sum(frame.rgb) / len(frame.rgb)
    if level < 48:
        return 'dim'
    return 'bright' if level >= 208 else 'detail'


class Review:
    """Compare originals once. Only keep immutable thumbnails and measurements."""

    def __init__(self, first, second):
        from datetime import datetime, timezone
        from adapters.frames import Frame

        # Ordinals and ingest time are internal, not capture provenance.
        when = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        frames = []
        for number, item in enumerate((first, second)):
            if not isinstance(item, tuple) or len(item) != 3:
                raise ValueError('Expected RGB bytes, width and height.')
            rgb, width, height = item
            if (type(width) is not int or type(height) is not int
                    or not 480 <= width <= 3840 or width * 9 != height * 16):
                raise ValueError('Use 16:9 pictures from 480 to 3840 pixels wide.')
            frames.append(Frame(number, 'selected_pair', 'unknown', when, width, height, rgb))
        self._changed = frames[0].compare(frames[1])
        self._size = (frames[0].width, frames[0].height)
        self._signals = tuple(_signal(f) for f in frames)
        self._refs = tuple(f.sha256[:16] for f in frames)
        self.previews = tuple(f.resize(480, 270) for f in frames)

    @classmethod
    def files(cls, first, second):
        return cls(_read_rgb(first), _read_rgb(second))

    def summary(self):
        return {'ok': True, 'source': 'selected_pair', 'authenticated': False,
                'live': False, 'size': list(self._size), 'signals': list(self._signals),
                'changed_pixels': self._changed, 'refs': list(self._refs)}

    @staticmethod
    def tools():
        return [{'name': 'display',
                 'description': 'Compare two selected pictures. Optional preview. Not live or authenticated.',
                 'inputSchema': {'type': 'object', 'additionalProperties': False,
                                 'properties': {'image': {'type': 'string', 'enum': ['before', 'after']}}}}]

    def dispatch(self, message, stop):
        if (type(message) is not dict or set(message) - {'operation', 'version', 'image'}
                or type(message.get('version')) is not int or message['version'] != 1
                or message.get('operation') != 'display'
                or ('image' in message and message['image'] not in ('before', 'after'))):
            return {'ok': False, 'error': 'invalid'}, []
        if stop.is_set():
            return {'ok': False, 'error': 'cancelled'}, []
        extra = []
        if 'image' in message:
            from base64 import b64encode
            from integration.picture import png
            preview = self.previews[0 if message['image'] == 'before' else 1]
            extra.append({'type': 'image', 'mimeType': 'image/png',
                          'data': b64encode(png(preview)).decode('ascii')})
        if stop.is_set():
            return {'ok': False, 'error': 'cancelled'}, []
        return self.summary(), extra


def compare(first, second, build):
    frames = [read_picture(p, build) for p in (first, second)]
    if frames[1]['frame_id'] <= frames[0]['frame_id']:
        raise ValueError('Frame number did not advance. Capture two new pictures in order.')
    return {'source': 'local PPM files', 'classification': 'optical correlation only',
            'authenticated': False, 'frames': frames}
