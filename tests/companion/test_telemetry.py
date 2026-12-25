import json
import unittest

from companion.telemetry import Timeline


class TimelineTests(unittest.TestCase):
    def test_empty_window(self):
        timeline = Timeline()
        self.assertEqual(timeline.recent(), [])
        self.assertEqual(timeline.summary(), {
            "frames": 0,
            "observed_fps": 0.0,
            "bytes": 0,
            "gaps": 0,
            "stages": {},
        })

    def test_host_rate_uses_frame_intervals_not_sequence_numbers(self):
        timeline = Timeline()
        timeline.event(10, "build", 0, 8)
        timeline.frame(10, 100, 120)
        timeline.event(120, "action", 10, 4)
        timeline.frame(13, 150, 200)
        timeline.frame(14, 200, 180)
        timeline.event(500, "stop", 14)

        summary = timeline.summary()
        self.assertEqual(summary["frames"], 3)
        self.assertEqual(summary["observed_fps"], 20.0)
        self.assertEqual(summary["bytes"], 500)
        self.assertEqual(summary["gaps"], 2)

    def test_single_frame_and_equal_timestamps_have_no_rate(self):
        timeline = Timeline()
        timeline.frame(0, 1.5, 0)
        self.assertEqual(timeline.summary()["observed_fps"], 0.0)
        timeline.frame(1, 1.5, 4)
        self.assertEqual(timeline.summary()["observed_fps"], 0.0)
        timeline.frame(2, 2.5, 4)
        self.assertEqual(timeline.summary()["observed_fps"], 2000.0)

    def test_only_forward_sequence_jumps_count_as_gaps(self):
        timeline = Timeline()
        for ms, seq in enumerate([10, 10, 2, 3, 7]):
            timeline.frame(seq, ms, 1)
        self.assertEqual(timeline.summary()["gaps"], 3)

    def test_nearest_rank_percentiles_are_independent_per_stage(self):
        timeline = Timeline()
        for seq in range(20):
            timeline.event(seq, "transport", seq, 20 - seq)
        timeline.event(20, "inference", 19, 2.75)
        timeline.event(21, "feedback", 19)

        stages = timeline.summary()["stages"]
        self.assertEqual(stages["transport"], {
            "count": 20, "p50_ms": 10, "p95_ms": 19,
        })
        self.assertEqual(stages["inference"], {
            "count": 1, "p50_ms": 2.75, "p95_ms": 2.75,
        })
        self.assertEqual(stages["feedback"], {
            "count": 1, "p50_ms": 0, "p95_ms": 0,
        })

    def test_capacity_is_shared_and_summary_forgets_evicted_records(self):
        timeline = Timeline(capacity=3)
        timeline.frame(1, 0, 500)
        timeline.event(1, "transport", 1, 99)
        timeline.frame(5, 2, 20)
        timeline.event(3, "transport", 5, 4)
        timeline.frame(6, 4, 30)

        self.assertEqual([r["ms"] for r in timeline.recent()], [2, 3, 4])
        summary = timeline.summary()
        self.assertEqual(summary["frames"], 2)
        self.assertEqual(summary["bytes"], 50)
        self.assertEqual(summary["gaps"], 0)
        self.assertEqual(summary["observed_fps"], 500.0)
        self.assertEqual(summary["stages"]["transport"]["p95_ms"], 4)

    def test_default_capacity_is_256(self):
        timeline = Timeline()
        for seq in range(300):
            timeline.frame(seq, seq, 1)
        records = timeline.recent()
        self.assertEqual(len(records), 256)
        self.assertEqual(records[0]["seq"], 44)
        self.assertEqual(records[-1]["seq"], 299)

    def test_recent_is_chronological_json_and_returns_copies(self):
        timeline = Timeline()
        timeline.frame(2, 10, 200)
        timeline.event(10, "observe", 2, 0.5)
        timeline.event(11, "dispatch", 2, 1)
        expected = [
            {"kind": "frame", "seq": 2, "ms": 10, "size": 200},
            {"kind": "observe", "seq": 2, "ms": 10, "elapsed_ms": 0.5},
            {"kind": "dispatch", "seq": 2, "ms": 11, "elapsed_ms": 1},
        ]
        records = timeline.recent()
        self.assertEqual(json.loads(json.dumps(records, allow_nan=False)), expected)
        records[0]["size"] = 0
        records[1]["kind"] = "changed"
        records.clear()
        self.assertEqual(timeline.recent(), expected)
        self.assertEqual(timeline.summary()["bytes"], 200)

    def test_summary_is_an_independent_snapshot(self):
        timeline = Timeline()
        timeline.event(0, "action", 1, 7)
        summary = timeline.summary()
        summary["stages"]["action"]["p50_ms"] = 100
        self.assertEqual(timeline.summary()["stages"]["action"]["p50_ms"], 7)
        json.dumps(timeline.summary(), allow_nan=False)

    def test_all_supported_kinds_accept_only_numeric_metadata(self):
        timeline = Timeline()
        kinds = [
            "build", "action", "observe", "transport", "feedback",
            "dispatch", "inference", "app", "stop", "error", "log",
        ]
        for seq, kind in enumerate(kinds):
            timeline.event(seq, kind, seq)
        self.assertEqual([r["kind"] for r in timeline.recent()], kinds)
        for record in timeline.recent():
            self.assertEqual(set(record), {"kind", "ms", "seq", "elapsed_ms"})

    def test_free_text_is_rejected_without_retaining_or_echoing_it(self):
        timeline = Timeline()
        text = "private application message"
        for args in [
            (0, text, 0),
            (0, "app", text),
            (0, "log", 0, text),
            (text, "error", 0),
        ]:
            with self.subTest(args=args):
                with self.assertRaises(ValueError) as caught:
                    timeline.event(*args)
                self.assertNotIn(text, str(caught.exception))
        self.assertEqual(timeline.recent(), [])

    def test_invalid_capacity(self):
        for capacity in [0, -1, 1.5, True, None]:
            with self.subTest(capacity=capacity):
                with self.assertRaises(ValueError):
                    Timeline(capacity)

    def test_invalid_fields_leave_window_unchanged(self):
        timeline = Timeline(capacity=1)
        timeline.frame(1, 10, 100)
        original = timeline.recent()
        for args in [
            (-1, 11, 1), (True, 11, 1), (2, -1, 1), (2, 11, -1),
            (2, 11, 1.5), (2, 11, False), (2, float("nan"), 1),
            (2, float("inf"), 1),
        ]:
            with self.subTest(frame=args):
                with self.assertRaises(ValueError):
                    timeline.frame(*args)
        for args in [
            (11, "frame", 1), (11, "unknown", 1), (11, None, 1),
            (11, "action", -1), (11, "log", 1, -1),
            (11, "app", 1, float("nan")),
            (11, "error", 1, float("inf")),
            (11, "observe", 1, True),
        ]:
            with self.subTest(event=args):
                with self.assertRaises(ValueError):
                    timeline.event(*args)
        self.assertEqual(timeline.recent(), original)

    def test_backwards_timestamps_are_rejected_across_record_types(self):
        timeline = Timeline()
        timeline.frame(1, 10, 5)
        with self.assertRaises(ValueError):
            timeline.event(9, "observe", 1)
        timeline.event(12, "observe", 1)
        with self.assertRaises(ValueError):
            timeline.frame(2, 11, 5)
        self.assertEqual([r["ms"] for r in timeline.recent()], [10, 12])


if __name__ == "__main__":
    unittest.main()
