"""Host-only tests for control lookup, RGB coverage and overlay geometry."""

import unittest

from companion import mapping


class LocateTests(unittest.TestCase):
    def setUp(self):
        self.node = {
            "id": "play",
            "box": [1, 1, 3, 2],
            "source": "src/menu.cpp",
            "line": 17,
        }

    def test_hit_returns_original_node_and_miss_returns_none(self):
        nodes = [self.node]
        self.assertIs(mapping.locate(nodes, 1, 1, 8, 6), self.node)
        self.assertIs(mapping.locate(nodes, 3, 2, 8, 6), self.node)
        self.assertIsNone(mapping.locate(nodes, 4, 2, 8, 6))
        self.assertIsNone(mapping.locate(nodes, 1, 3, 8, 6))
        self.assertIsNone(mapping.locate([], 0, 0, 8, 6))

    def test_touching_edges_are_not_ambiguous(self):
        other = dict(self.node, id="exit", box=[4, 1, 2, 2])
        nodes = [self.node, other]
        self.assertIs(mapping.locate(nodes, 4, 1, 8, 6), other)

    def test_overlap_only_rejected_at_ambiguous_pixel(self):
        other = dict(self.node, id="exit", box=[3, 2, 3, 2])
        nodes = [self.node, other]
        self.assertIs(mapping.locate(nodes, 1, 1, 8, 6), self.node)
        self.assertIsNone(mapping.locate(nodes, 7, 5, 8, 6))
        with self.assertRaises(ValueError):
            mapping.locate(nodes, 3, 2, 8, 6)

    def test_duplicate_ids_rejected_even_away_from_hit(self):
        other = dict(self.node, box=[5, 4, 2, 2])
        with self.assertRaises(ValueError):
            mapping.locate([self.node, other], 1, 1, 8, 6)

    def test_valid_source_paths(self):
        for source in ("menu.c", "ui/menu.hpp", r"src\ui\menu.cc", "UI/Menu.CXX"):
            with self.subTest(source=source):
                node = dict(self.node, source=source)
                self.assertIs(mapping.locate([node], 1, 1, 8, 6), node)

    def test_unsafe_or_unrelated_source_paths(self):
        paths = (
            "/src/menu.cpp",
            "../menu.cpp",
            "src/../menu.cpp",
            r"src\..\menu.cpp",
            r"C:\src\menu.cpp",
            "C:menu.cpp",
            r"\src\menu.cpp",
            r"\\server\share\menu.cpp",
            r"\\?\C:\menu.cpp",
            "src/menu.cpp:stream.cpp",
            "src//menu.cpp",
            "./menu.cpp",
            "src/.. /menu.cpp",
            "src./menu.cpp",
            "src/NUL.cpp",
            "COM1/menu.cpp",
            "src/lpt2.h",
            "src/bad\x00name.cpp",
            "src/*.cpp",
            "notes.txt",
            "menu.cpp.exe",
            "",
            None,
        )
        for source in paths:
            with self.subTest(source=source), self.assertRaises(ValueError):
                mapping.locate([dict(self.node, source=source)], 0, 0, 8, 6)

    def test_invalid_node_after_hit_is_not_ignored(self):
        for change in (
            {"id": ""},
            {"id": " "},
            {"id": 3},
            {"line": 0},
            {"line": True},
            {"line": 1.5},
            {"source": "../menu.cpp"},
            {"box": [7, 5, 2, 1]},
        ):
            other = dict(self.node, id="other")
            other.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                mapping.locate([self.node, other], 1, 1, 8, 6)

    def test_invalid_node_collections_and_missing_fields(self):
        for nodes in (None, {}, (), [None], [{}]):
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                mapping.locate(nodes, 1, 1, 8, 6)
        for key in self.node:
            incomplete = self.node.copy()
            del incomplete[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                mapping.locate([incomplete], 1, 1, 8, 6)

    def test_point_must_be_a_frame_pixel(self):
        for point in ((-1, 0), (8, 0), (0, 6), (0, -1), (True, 1), (1, 1.0)):
            with self.subTest(point=point), self.assertRaises(ValueError):
                mapping.locate([], *point, 8, 6)


class VisibleTests(unittest.TestCase):
    def test_exact_half_and_one_channel_difference(self):
        rgb = bytes([10, 20, 30, 10, 20, 31])
        self.assertTrue(mapping.visible(rgb, 2, 1, [0, 0, 2, 1], (10, 20, 30)))
        self.assertFalse(mapping.visible(rgb, 2, 1, [1, 0, 1, 1], [10, 20, 30]))

    def test_odd_area_requires_majority(self):
        rgb = [255, 0, 0, 0, 0, 0, 255, 0, 0]
        self.assertTrue(mapping.visible(rgb, 3, 1, [0, 0, 3, 1], [255, 0, 0]))
        self.assertFalse(mapping.visible(rgb, 3, 1, [0, 0, 3, 1], [0, 0, 0]))

    def test_offset_rectangle_uses_full_frame_stride_without_mutation(self):
        red = bytes([255, 0, 0])
        black = bytes(3)
        rgb = bytearray(red * 4 + black * 2 + red + black + red)
        before = bytes(rgb)
        self.assertFalse(mapping.visible(rgb, 3, 3, [1, 1, 2, 2], (255, 0, 0)))
        self.assertTrue(mapping.visible(rgb, 3, 3, [1, 1, 2, 2], (0, 0, 0)))
        self.assertEqual(rgb, before)

    def test_invalid_color(self):
        for color in (None, b"abc", (0, 0), [0, 0, 0, 0], [0, -1, 0],
                      [0, 256, 0], [True, 0, 0], [0, 0.0, 0]):
            with self.subTest(color=color), self.assertRaises(ValueError):
                mapping.visible(bytes(3), 1, 1, [0, 0, 1, 1], color)

    def test_invalid_frame_data_including_outside_box(self):
        for rgb in (None, "abcdef", bytes(5), bytes(7), [0] * 5 + [-1],
                    [0] * 5 + [256], [0] * 5 + [True], [0] * 5 + [1.0]):
            with self.subTest(rgb=rgb), self.assertRaises(ValueError):
                mapping.visible(rgb, 2, 1, [0, 0, 1, 1], (0, 0, 0))


class GeometryTests(unittest.TestCase):
    def test_centered_horizontal_and_vertical_bars(self):
        self.assertEqual(
            mapping.project([0, 0, 4, 2], 4, 2, 8, 8),
            [0, 2, 8, 4],
        )
        self.assertEqual(
            mapping.project([0, 0, 2, 4], 2, 4, 8, 8),
            [2, 0, 4, 8],
        )

    def test_fractional_scale_preserves_box_and_input(self):
        box = [1, 1, 2, 1]
        self.assertEqual(mapping.project(box, 4, 2, 6, 6), [1.5, 3, 3, 1.5])
        self.assertEqual(box, [1, 1, 2, 1])

    def test_invalid_boxes_rejected_by_all_operations(self):
        for box in (None, [], [0, 0, 1], [0, 0, 1, 1, 1], [-1, 0, 1, 1],
                    [0, -1, 1, 1], [0, 0, 0, 1], [0, 0, 1, -1],
                    [1, 0, 2, 1], [0, 1, 1, 2], [False, 0, 1, 1],
                    [0, 0, 1.0, 1]):
            node = {"id": "test", "source": "ui.h", "line": 1, "box": box}
            with self.subTest(box=box):
                with self.assertRaises(ValueError):
                    mapping.locate([node], 0, 0, 2, 2)
                with self.assertRaises(ValueError):
                    mapping.visible(bytes(12), 2, 2, box, (0, 0, 0))
                with self.assertRaises(ValueError):
                    mapping.project(box, 2, 2, 4, 4)

    def test_invalid_frame_and_view_dimensions(self):
        box = [0, 0, 1, 1]
        for bad in (0, -1, True, 1.0, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    mapping.locate([], 0, 0, bad, 1)
                with self.assertRaises(ValueError):
                    mapping.visible(bytes(3), 1, bad, box, [0, 0, 0])
                with self.assertRaises(ValueError):
                    mapping.project(box, bad, 1, 2, 2)
                with self.assertRaises(ValueError):
                    mapping.project(box, 1, 1, bad, 2)
                with self.assertRaises(ValueError):
                    mapping.project(box, 1, 1, 2, bad)
