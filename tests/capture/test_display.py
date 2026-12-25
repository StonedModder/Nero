"""Independent pixel decoder checks, including the real host GL framebuffer."""
import binascii
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'adapters'))
import display

BUILD = '746573742d676c31'


def synthetic(width=960, frame=1, corrupt=False, dim=False, blank=False):
    # Independent source: encode using whole-cell rectangles, not center samples.
    height = width * 9 // 16
    scale = width // 480
    pic = bytearray(bytes([10]) * (width * height * 3))
    if not blank:
        # Bright rectangle on a dark field, well away from the stripe.
        for y in range(height // 4, height // 2):
            start = (y * width + width // 4) * 3
            length = width // 2 * 3
            pic[start:start + length] = bytes([250]) * length
    tag = b'N1' + bytes.fromhex(BUILD) + frame.to_bytes(4, 'big')
    tag += binascii.crc_hqx(tag, 65535).to_bytes(2, 'big')
    for i, val in enumerate(tag):
        for bit in range(8):
            x = (342 + 24 * (i % 4) + 3 * bit) * scale
            y = (255 + 3 * (i // 4)) * scale
            shade = 220 if val & (128 >> bit) else 31
            if i == 5 and bit == 3:
                if corrupt:
                    shade = 251 - shade
                if dim:
                    shade = 120
            for row in range(y, y + 3 * scale):
                start = (row * width + x) * 3
                pic[start:start + 9 * scale] = bytes([shade]) * (9 * scale)
    return pic


class Display(unittest.TestCase):
    def test_scaled_video_range(self):
        for width in (960, 1440, 1920, 3840):
            result = display.read_tag(synthetic(width, 234567), width, width * 9 // 16, BUILD)
            self.assertEqual(result['frame_id'], 234567)

    def test_tag_failures(self):
        for picture, why in [(synthetic(corrupt=True), 'damaged'), (synthetic(dim=True), 'Unclear'),
                             (synthetic(frame=0), 'Invalid frame')]:
            with self.assertRaisesRegex(ValueError, why):
                display.read_tag(picture, 960, 540, BUILD)
        for wrong in ('abc', '0' * 16, None):
            with self.assertRaises(ValueError):
                display.read_tag(synthetic(), 960, 540, wrong)

    def test_blank_except_stripe(self):
        pic = synthetic(blank=True)
        with self.assertRaisesRegex(ValueError, 'Blank'):
            display.read_tag(pic, 960, 540, BUILD)

    def test_noisy_blank(self):
        for width in (960, 1920):
            pic = synthetic(width, blank=True)
            pic[0] = 255  # Single outlier reported in QA.
            with self.assertRaisesRegex(ValueError, 'Blank'):
                display.read_tag(pic, width, width * 9 // 16, BUILD)
            pic[0:width * 3] = bytes([255]) * (width * 3)
            with self.assertRaisesRegex(ValueError, 'Blank'):
                display.read_tag(pic, width, width * 9 // 16, BUILD)

    def test_4k_ten_bright_lines_are_not_a_picture(self):
        width = 3840
        pic = synthetic(width, blank=True)
        pic[:width * 30] = bytes([250]) * (width * 30)
        with self.assertRaisesRegex(ValueError, 'Blank'):
            display.read_tag(pic, width, 2160, BUILD)

    def test_sparse_lines_on_the_old_sampling_grid(self):
        width = 3840
        pic = synthetic(width, blank=True)
        for y in (7, 22):
            pic[y * width * 3:(y + 1) * width * 3] = bytes([255]) * (width * 3)
        with self.assertRaisesRegex(ValueError, 'Blank'):
            display.read_tag(pic, width, 2160, BUILD)

    def test_stripes_and_points_are_not_a_scene(self):
        for width in (960, 1920, 3840):
            height = width * 9 // 16
            pic = synthetic(width, blank=True)
            for y in range(0, height * 9 // 10, 21):
                pic[y * width * 3:(y + 1) * width * 3] = bytes([250]) * (width * 3)
            with self.assertRaisesRegex(ValueError, 'Blank'):
                display.read_tag(pic, width, height, BUILD)
            pic = synthetic(width, blank=True)
            for y in range(128):
                for x in range(160):
                    off = 3 * (((2*y+1) * 9 * height // 2560) * width + (2*x+1) * width // 320)
                    pic[off:off+3] = bytes([255]) * 3
            with self.assertRaisesRegex(ValueError, 'Blank'):
                display.read_tag(pic, width, height, BUILD)

    def test_malformed_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'bad.ppm'
            pic = synthetic()
            for data in (b'', b'P3\n960 540\n255\n' + pic, b'P6\n960 539\n255\n' + pic,
                         b'P6\n960 540\n255\n' + pic[:-1], b'P6\n960 540\n255\n' + pic + b'!'):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    display.read_picture(path, BUILD)
            with self.assertRaises(ValueError):
                display.read_picture(folder, BUILD)

    def test_duplicate_reverse_and_advancing(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = [Path(folder) / name for name in ('a.ppm', 'b.ppm')]
            for path, n in [(a, 78), (b, 82)]:
                path.write_bytes(b'P6\n960 540\n255\n' + synthetic(frame=n))
            for first, second in ((a, a), (b, a)):
                with self.assertRaisesRegex(ValueError, 'did not advance'):
                    display.compare(first, second, BUILD)
            self.assertFalse(display.compare(a, b, BUILD)['authenticated'])

    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('pkg-config') and shutil.which('cc'),
                         'requires Linux, SDL2, GL and a C compiler')
    def test_readback_in_cli(self):
        if sp.run(['pkg-config', '--exists', 'sdl2', 'gl'], timeout=10).returncode:
            self.skipTest('no SDL2 or GL development files')
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / 'check-gl'
            flags = shlex.split(sp.check_output(['pkg-config', '--cflags', '--libs', 'sdl2', 'gl'],
                                                text=True, timeout=10))
            sp.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', 'native/nero.c',
                    'tests/native/test_g19.c', '-o', binary, *flags], cwd=ROOT, check=True, timeout=90)
            sp.run([binary], cwd=folder, check=True, timeout=30,
                   env=dict(os.environ, SDL_VIDEODRIVER='offscreen', LIBGL_ALWAYS_SOFTWARE='1'))
            cli = [sys.executable, '-IB', ROOT / 'cli/nero.py', 'read-display', '--build']
            pics = ['menu.ppm', 'settings.ppm', 'lagoon.ppm', 'counter.ppm']
            for i in (0, 2):
                data = json.loads(sp.check_output([*cli, BUILD, *pics[i:i+2]], cwd=folder, timeout=15))
                self.assertFalse(data['authenticated'])
                self.assertEqual([r['frame_id'] for r in data['frames']], [1 + 2*i, 3 + 2*i])
                self.assertTrue(all(r['build'] == BUILD for r in data['frames']))
            fail = sp.run([*cli, '0' * 16, *pics[:2]], cwd=folder, capture_output=True, timeout=15)
            self.assertEqual(fail.returncode, 1)
            self.assertIn(b'different build', fail.stderr)


if __name__ == '__main__':
    unittest.main()
