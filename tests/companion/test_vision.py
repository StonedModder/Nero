"""Host-only tests for bounded RGB24 frame comparison."""

import random
import unittest
from unittest.mock import patch

from companion import vision


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.stream = vision.Stream("build-a", "session-a")
        self.black = bytes(4 * 3 * 3)

    def push(self, seq, ms, rgb):
        return self.stream.push("build-a", "session-a", seq, ms, 4, 3, rgb)

    def test_first_frame_still_and_refresh(self):
        self.assertEqual(self.stream.recent(), [])
        self.assertEqual(
            self.push(0, 100, self.black),
            {"kind": "full", "box": [0, 0, 4, 3], "seq": 0, "changed": 12},
        )
        self.assertEqual(
            self.push(1, 2099, self.black),
            {"kind": "still", "box": None, "seq": 1, "changed": 0},
        )
        self.assertEqual(
            self.push(2, 2100, self.black),
            {"kind": "refresh", "box": [0, 0, 4, 3], "seq": 2, "changed": 0},
        )
        self.assertEqual(self.push(3, 2100, self.black)["kind"], "still")
        self.assertEqual(self.push(4, 4100, self.black)["kind"], "refresh")
        self.assertEqual(self.stream.recent(), [0, 1, 2, 3, 4])

    def test_exact_sparse_box_and_pixel_count(self):
        self.push(1, 0, self.black)
        image = bytearray(self.black)
        image[3:6] = b"\xff\x80\x01"
        image[17] = 128
        image[30] = 1
        result = self.push(2, 10, bytes(image))
        self.assertEqual(
            result,
            {"kind": "change", "box": [1, 0, 2, 3], "seq": 2, "changed": 3},
        )

    def test_each_channel_and_corner(self):
        self.push(0, 0, self.black)
        seq = 0
        for x, y in ((0, 0), (3, 0), (0, 2), (3, 2)):
            for channel in range(3):
                for value in (1, 128, 255):
                    with self.subTest(x=x, y=y, channel=channel, value=value):
                        image = bytearray(self.black)
                        image[(y * 4 + x) * 3 + channel] = value
                        seq += 1
                        result = self.push(seq, seq, bytes(image))
                        self.assertEqual(result["box"], [x, y, 1, 1])
                        self.assertEqual(result["changed"], 1)
                        seq += 1
                        self.push(seq, seq, self.black)

    def test_transient_and_reversion_are_both_retained(self):
        flash = b"\xff\x00\x00" + self.black[3:]
        self.push(10, 0, self.black)
        appeared = self.push(11, 2000, flash)
        disappeared = self.push(12, 2001, self.black)
        for result in (appeared, disappeared):
            self.assertEqual(result["kind"], "change")
            self.assertEqual(result["box"], [0, 0, 1, 1])
            self.assertEqual(result["changed"], 1)
        self.assertEqual(self.stream.crop(11, appeared["box"]), b"\xff\x00\x00")
        self.assertEqual(self.stream.crop(12, disappeared["box"]), bytes(3))
        self.assertEqual(self.push(13, 2002, self.black)["kind"], "refresh")

    def test_packed_crop_excludes_row_padding(self):
        image = bytes(range(36))
        self.push(1, 0, image)
        self.assertEqual(
            self.stream.crop(1, [1, 0, 2, 3]),
            image[3:9] + image[15:21] + image[27:33],
        )
        self.assertEqual(self.stream.crop(1, (0, 1, 4, 2)), image[12:])
        self.assertEqual(self.stream.crop(1, [0, 0, 4, 3]), image)
        self.assertEqual(self.stream.crop(1, [3, 2, 1, 1]), image[-3:])

    def test_capacity_eviction_and_recent_snapshot(self):
        self.stream = vision.Stream("build-a", "session-a", capacity=2)
        self.push(1, 1, self.black)
        self.push(3, 1, self.black)
        snapshot = self.stream.recent()
        snapshot.clear()
        self.assertEqual(self.stream.recent(), [1, 3])
        self.push(7, 2, self.black)
        self.assertEqual(self.stream.recent(), [3, 7])
        with self.assertRaises(KeyError):
            self.stream.crop(1, [0, 0, 1, 1])
        with self.assertRaises(KeyError):
            self.stream.crop(999, [0, 0, 1, 1])

    def test_capacity_one_still_compares_previous_frame(self):
        self.stream = vision.Stream("build-a", "session-a", capacity=1)
        self.push(1, 0, self.black)
        result = self.push(2, 1, self.black[:-1] + b"\x01")
        self.assertEqual(result["box"], [3, 2, 1, 1])
        self.assertEqual(self.stream.recent(), [2])

    def test_total_history_byte_limit_overrides_capacity(self):
        with patch.object(vision, "MAX_HISTORY_BYTES", len(self.black) * 2 + 1):
            self.stream = vision.Stream("build-a", "session-a", capacity=8)
            for seq in range(6):
                self.push(seq, seq, bytes([seq]) * len(self.black))
            self.assertEqual(self.stream.recent(), [4, 5])
            self.assertEqual(self.stream.crop(4, [0, 0, 1, 1]), b"\x04" * 3)
            with self.assertRaises(KeyError):
                self.stream.crop(3, [0, 0, 1, 1])

    def test_invalid_configuration(self):
        for build, session in (("", "s"), ("b", " "), (None, "s"), ("b", 3)):
            with self.subTest(build=build, session=session):
                with self.assertRaises(ValueError):
                    vision.Stream(build, session)
        for capacity in (0, -1, True, 2.5, vision.MAX_CAPACITY + 1):
            with self.subTest(capacity=capacity):
                with self.assertRaises(ValueError):
                    vision.Stream("b", "s", capacity=capacity)
        for refresh in (0, -1, False, 1.5):
            with self.subTest(refresh=refresh):
                with self.assertRaises(ValueError):
                    vision.Stream("b", "s", refresh_ms=refresh)

    def test_rejected_frames_do_not_advance_state(self):
        self.push(5, 100, self.black)
        valid = ["build-a", "session-a", 6, 101, 4, 3, self.black]
        for index, value in (
            (0, "other"),
            (1, "other"),
            (2, 5),
            (2, 4),
            (2, -1),
            (2, True),
            (2, 6.0),
            (3, 99),
            (3, -1),
            (3, False),
            (4, 0),
            (4, -1),
            (4, 4.0),
            (5, True),
            (5, 0),
            (6, self.black[:-1]),
            (6, self.black + b"\0"),
        ):
            with self.subTest(index=index, value=value):
                args = valid.copy()
                args[index] = value
                with self.assertRaises(ValueError):
                    self.stream.push(*args)
                self.assertEqual(self.stream.recent(), [5])

        with self.assertRaises(ValueError):
            self.stream.push("build-a", "session-a", 6, 101, 3, 4, self.black)
        for rgb in (bytearray(self.black), memoryview(self.black), "not bytes"):
            with self.assertRaises(TypeError):
                self.push(6, 101, rgb)
        self.assertEqual(self.push(6, 100, self.black)["kind"], "still")

    def test_invalid_initial_sizes(self):
        for width, height in (
            (0, 1),
            (1, -1),
            (vision.MAX_DIMENSION + 1, 1),
            (1, vision.MAX_DIMENSION + 1),
            (4096, 4096),
        ):
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError):
                    self.stream.push("build-a", "session-a", 0, 0, width, height, b"")
        self.assertEqual(self.stream.recent(), [])
        self.assertEqual(self.push(0, 0, self.black)["kind"], "full")

    def test_invalid_boxes(self):
        self.push(1, 0, self.black)
        for box in (
            None,
            "0011",
            [],
            [0, 0, 1],
            [0, 0, 1, 1, 1],
            [-1, 0, 1, 1],
            [0, -1, 1, 1],
            [0, 0, 0, 1],
            [0, 0, 1, -1],
            [3, 0, 2, 1],
            [0, 2, 1, 2],
            [False, 0, 1, 1],
            [0, 0, 1.0, 1],
        ):
            with self.subTest(box=box):
                with self.assertRaises(ValueError):
                    self.stream.crop(1, box)

    def test_random_frames_match_pixel_reference(self):
        rng = random.Random(173)
        width, height = 37, 19
        previous = bytes(width * height * 3)
        self.stream.push("build-a", "session-a", 0, 0, width, height, previous)
        for seq in range(1, 41):
            image = bytearray(previous)
            for _ in range(rng.randrange(1, 200)):
                image[rng.randrange(len(image))] = rng.randrange(256)
            current = bytes(image)
            changed = [
                (i % width, i // width)
                for i in range(width * height)
                if previous[i * 3 : i * 3 + 3] != current[i * 3 : i * 3 + 3]
            ]
            result = self.stream.push(
                "build-a", "session-a", seq, seq, width, height, current
            )
            self.assertEqual(result["changed"], len(changed))
            if changed:
                xs, ys = zip(*changed)
                expected = [
                    min(xs),
                    min(ys),
                    max(xs) - min(xs) + 1,
                    max(ys) - min(ys) + 1,
                ]
                self.assertEqual(result["box"], expected)
            else:
                self.assertIsNone(result["box"])
            previous = current

    def test_full_hd_sparse_and_dense_changes(self):
        width, height = 1920, 1080
        size = width * height * 3
        black = bytes(size)
        self.stream.push("build-a", "session-a", 1, 0, width, height, black)
        sparse = black[:-1] + b"\x80"
        result = self.stream.push(
            "build-a", "session-a", 2, 1, width, height, sparse
        )
        self.assertEqual(result["box"], [1919, 1079, 1, 1])
        self.assertEqual(result["changed"], 1)
        white = b"\xff" * size
        result = self.stream.push(
            "build-a", "session-a", 3, 2, width, height, white
        )
        self.assertEqual(result["box"], [0, 0, width, height])
        self.assertEqual(result["changed"], width * height)
        self.assertEqual(self.stream.crop(2, [1919, 1079, 1, 1]), b"\0\0\x80")
