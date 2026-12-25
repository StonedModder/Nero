"""Read Star Trail's N1 stripe. No device access or trust decision."""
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
            raise ValueError('Blank picture. Check the video source.')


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


def read_picture(path, build):
    path = Path(path).absolute()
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
    return read_tag(data[header.end():], int(header[1]), int(header[2]), build)


def compare(first, second, build):
    frames = [read_picture(p, build) for p in (first, second)]
    if frames[1]['frame_id'] <= frames[0]['frame_id']:
        raise ValueError('Frame number did not advance. Capture two new pictures in order.')
    return {'source': 'local PPM files', 'classification': 'optical correlation only',
            'authenticated': False, 'frames': frames}
