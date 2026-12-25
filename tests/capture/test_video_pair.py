"""Selected pictures, never a console assertion. No capture hardware required."""
import base64
import json
import subprocess as sp
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from adapters import display


def image(shade, patch=False, width=480):
    rgb = bytes([shade]) * (width * (width * 9 // 16) * 3)
    return (bytes([shade + 40]) * 300 + rgb[300:]) if patch else rgb


def ppm(rgb):
    return b'P6\n480 270\n255\n' + rgb


class PairTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.a, self.b = (Path(td.name) / x for x in ('A.ppm', 'B.ppm'))
        self.a.write_bytes(ppm(image(12)))
        self.b.write_bytes(ppm(image(12, True)))

    def test_dim_detail_not_called_black(self):
        v = display.Review.files(self.a, self.b).summary()
        self.assertEqual(v['signals'], ['flat', 'dim'])
        self.assertEqual(v['changed_pixels'], 100)
        self.assertEqual(v['source'], 'selected_pair')
        self.assertFalse(v['authenticated'])
        self.assertFalse(v['live'])
        self.assertNotIn('build', v)
        self.assertNotIn('frame_id', v)

    def test_originals_compared_not_thumbnails(self):
        data = image(130, True, 960)
        second = data[:-1] + bytes([131])
        pair = display.Review((data, 960, 540), (second, 960, 540))
        self.assertEqual(pair.summary()['signals'], ['detail', 'detail'])
        self.assertEqual(pair.summary()['changed_pixels'], 1)
        self.assertEqual(pair.previews[0].rgb, pair.previews[1].rgb)
        self.assertNotEqual(*pair.summary()['refs'])

    def test_static_bright_and_color(self):
        data = image(214, True)
        report = display.Review((data, 480, 270), (data, 480, 270)).summary()
        self.assertEqual(report['signals'], ['bright', 'bright'])
        self.assertEqual(report['changed_pixels'], 0)
        self.assertEqual(report['refs'][0], report['refs'][1])
        red = b'\xff\x00\x00' * (480 * 270)
        self.assertEqual(display.Review((red,480,270), (red,480,270)).summary()['signals'], ['flat'] * 2)

    def test_reject_mismatched_and_damaged(self):
        for data in [b'', ppm(image(1))[:-1], ppm(image(1))+b'!', b'P6\n960 540\n255\n'+image(1,False,960),
                     b'P6\n480 240\n255\n'+image(1)[:480*240*3]]:
            self.b.write_bytes(data)
            with self.assertRaises(ValueError):
                display.Review.files(self.a, self.b)
        with self.assertRaises(ValueError):
            display.Review.files(self.a, self.a.parent)

    def test_tool_can_only_read_the_two_originals(self):
        pair = display.Review.files(self.a, self.b)
        before = pair.summary()
        self.a.write_bytes(ppm(image(140)))
        self.b.unlink()
        stop = threading.Event()
        for fields in ({'operation':'input'}, {'version':True}, {'image':True}, {'image':'first'},
                       {'path':str(self.a)}, {'pid':5}, {'target':'host'}):
            result, extra = pair.dispatch({'version':1, 'operation':'display', **fields}, stop)
            self.assertFalse(result['ok'])
            self.assertEqual(extra, [])
        self.assertEqual(pair.dispatch({'version':1, 'operation':'display'}, stop), (before, []))
        stop.set()
        self.assertEqual(pair.dispatch({'version':1, 'operation':'display','image':'after'},stop)[0]['error'], 'cancelled')

    def test_stdio_cli_agree(self):
        cmd = [sys.executable, '-IB']
        info = sp.check_output([*cmd, ROOT/'cli/nero.py', 'compare-display', self.a, self.b], timeout=15)
        self.assertLess(len(info), 300)
        with sp.Popen([*cmd, ROOT/'mcp/server.py', '--display-pair', self.a, self.b], stdin=sp.PIPE,
                      stdout=sp.PIPE, stderr=sp.PIPE, text=True) as p:
            def call(n, method, **params):
                msg = {'jsonrpc':'2.0','method':method,'params':params}
                if n:
                    msg['id'] = n
                p.stdin.write(json.dumps(msg)+'\n')
                p.stdin.flush()
                if n:
                    return json.loads(p.stdout.readline())['result']
            try:
                call(1, 'initialize', protocolVersion='2025-06-18')
                call(None, 'notifications/initialized')
                self.assertEqual([t['name'] for t in call(2,'tools/list')['tools']], ['display'])
                content = call(3, 'tools/call', name='display')['content']
                self.assertEqual(len(content), 1)
                self.assertEqual(json.loads(content[0]['text']), json.loads(info))
                self.assertTrue(call(4,'tools/call', name='display', arguments={'file':'no'})['isError'])
                shot = call(5,'tools/call',name='display',arguments={'image':'after'})['content'][1]
                self.assertEqual(shot['mimeType'], 'image/png')
                png = base64.b64decode(shot['data'],validate=True)
                self.assertEqual(png[:8],b'\x89PNG\r\n\x1a\n')
                self.assertEqual(png[16:24],bytes.fromhex('000001e00000010e'))
            finally:
                p.stdin.close()
                p.wait(timeout=10)
            self.assertEqual(p.returncode, 0)
            self.assertEqual(p.stderr.read(), '')


if __name__ == '__main__':
    unittest.main()
