"""Compile the public menu example and verify actual pixels and event ordering."""
from pathlib import Path
import os
import shutil
import subprocess as sp
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HARNESS = r"""
#include "nero.h"
#include <assert.h>
#include <string.h>
static unsigned count, logs;
static NeroCue last;
static void signal_event(void *user, NeroCue value) {
    assert(user == &count);
    last = value;
    ++count;
}
static void log_event(const char *s) { assert(s && *s); ++logs; }
static uint8_t a[NERO_BYTES], b[NERO_BYTES];
int main(void) {
    NeroEvents events = {signal_event, &count, 0};
    NeroMenu menu = {"Edge", {"ABCDEFGHIJK", "J-9", "Sky"},
        {"123456789012345678901234567890", "Two", "Three"}, NERO_ALPINE, 1};
    unsigned i = 0;
    assert(nero_draw_menu(a, &menu, i, 0));
    assert(nero_draw_menu(b, &menu, i, 237) && !memcmp(a, b, sizeof a));
    assert(!nero_draw_menu(a, &menu, 3, 0));
    assert(!nero_draw_menu(NULL, &menu, 0, 0));
    menu.hints[2] = "1234567890123456789012345678901";
    assert(!nero_draw_menu(a, &menu, 0, 0));
    menu.hints[2] = "Three";
    menu.title = "ABCDEFGHIJKL";
    assert(!nero_draw_menu(a, &menu, 0, 0));
    menu.title = "  "; assert(!nero_draw_menu(a, &menu, 0, 0));
    menu.title = "!"; assert(!nero_draw_menu(a, &menu, 0, 0));
    assert(!memcmp(a, b, sizeof a));
    assert(!nero_navigate(&i, "right", &events) && !count && !i);
    assert(nero_navigate(&i, "up", &events) && i == 2 && last == NERO_NAVIGATE);
    assert(nero_navigate(&i, "down", &events) && !i && count == 2);
    assert(nero_navigate(&i, "cross", &events) && last == NERO_CONFIRM);
    assert(nero_navigate(&i, "circle", &events) && last == NERO_BACK);
    Nero n;
    nero_init_at(&n, log_event, NULL);
    n.events = events;
    assert(!strcmp(nero_focus(&n), "Settings"));
    nero_action(&n, "cross");
    assert(!strcmp(nero_focus(&n), "Background") && last == NERO_CONFIRM);
    nero_action(&n, "right");
    assert(n.save_failed && n.background == 0 && last == NERO_ERROR);
    nero_action(&n, "cross");
    assert(n.save_failed && n.background == 0 && count == 7 && last == NERO_ERROR);
    nero_action(&n, "circle");
    assert(last == NERO_BACK && n.input_active);
    nero_tick(&n, NERO_WATCHDOG_MS);
    assert(!n.input_active && count == 8);
    n.events.muted = 1;
    unsigned old_logs = logs;
    nero_action(&n, "down");
    assert(count == 8 && logs > old_logs && !strcmp(nero_focus(&n), "Counter"));
    nero_action(&n, "triangle");
    nero_action(&n, "cross");
    nero_action(&n, "circle");
    int x = n.hero_x, y = n.hero_y;
    nero_action(&n, "right");
    assert(n.scene == NERO_PAUSE && n.hero_x == x && n.hero_y == y && count == 8);
    return 0;
}
"""


class Menu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.base = Path(folder.name)
        cls.cc = ['zig', 'cc'] if os.name == 'nt' and shutil.which('zig') else ['cc']
        cls.demo = cls.build(ROOT / 'templates/observatory.c')

    @classmethod
    def build(cls, source):
        exe = cls.base / (source.stem + ('.exe' if os.name == 'nt' else ''))
        sp.run([*cls.cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', ROOT / 'native',
                ROOT / 'native/nero.c', source, '-o', exe], check=True, timeout=180, cwd=cls.base)
        return exe

    def render(self, *args):
        pic = sp.check_output([self.demo, *args], cwd=self.base, timeout=10)
        header = b'P6\n480 270\n255\n'
        self.assertTrue(pic.startswith(header))
        self.assertEqual(len(pic), len(header) + 480*270*3)
        return pic[len(header):]

    def test_events_limits_and_save_failure(self):
        path = self.base / 'event_check.c'
        path.write_text(HARNESS, encoding='ascii')
        sp.run([self.build(path)], cwd=self.base, timeout=10, check=True)

    def test_palettes_and_focus(self):
        screens = set()
        for key in ('sky', 'tide', 'summit'):
            for row in range(3):
                rgb = self.render(key, *(['down'] * row))
                screens.add(rgb)
                for index in range(3):
                    pos = 3 * (480 * (63 + index * 47) + 22)
                    self.assertEqual(rgb[pos:pos+3] == bytes.fromhex('f6f5f3'), row == index)
        self.assertEqual(len(screens), 9)

    def test_wrap_open_and_return(self):
        for key in ('sky', 'tide', 'summit'):
            for row in range(3):
                args = [key] + ['down'] * row
                rgb = self.render(*args)
                self.assertNotEqual(rgb, self.render(*args, 'cross'))
                self.assertEqual(rgb, self.render(*args, 'cross', 'circle'))
            self.assertEqual(self.render(key, 'up'), self.render(key, 'down', 'down'))

    def test_bad_command_leaves_no_picture(self):
        for args in ([], ['missing'], ['sky', 'other']):
            r = sp.run([self.demo, *args], capture_output=True, cwd=self.base, timeout=10)
            self.assertEqual((r.returncode, r.stdout), (2, b''))
