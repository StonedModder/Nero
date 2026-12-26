import unittest
from unittest.mock import Mock

import companion.replay as replay


def make_spec():
    return {
        "name": "Open settings",
        "steps": [
            {"before": "Home", "button": "right", "after": "Settings"},
            {"before": "Settings", "button": "cross", "after": "Display"},
        ],
    }


def one_step():
    spec = make_spec()
    spec["steps"].pop()
    return spec


def frames(*labels):
    return [(seq, label, True) for seq, label in enumerate(labels, 1)]


def active():
    return False


class ReplayTests(unittest.TestCase):
    def test_validates_all_supported_buttons(self):
        spec = one_step()
        for button in ("up", "down", "left", "right", "cross", "circle"):
            with self.subTest(button=button):
                spec["steps"][0]["button"] = button
                self.assertEqual(
                    replay.validate(spec),
                    {"ok": True, "step": 1, "reason": "valid"},
                )

    def test_rejects_invalid_shapes_and_values(self):
        invalid = [
            None,
            {},
            {"name": "", "steps": one_step()["steps"]},
            {"name": "  ", "steps": one_step()["steps"]},
            {"name": "Test", "steps": []},
            {"name": "Test", "steps": "right"},
            {"name": "Test", "steps": [{}]},
            {"name": "Test", "steps": [None]},
            {**one_step(), "delay": 1},
        ]
        for field, value in (
            ("before", ""),
            ("after", None),
            ("button", "RIGHT"),
            ("button", "triangle"),
            ("button", []),
            ("delay", 0.1),
        ):
            spec = one_step()
            spec["steps"][0][field] = value
            invalid.append(spec)

        for spec in invalid:
            with self.subTest(spec=spec):
                result = replay.validate(spec)
                self.assertIs(result["ok"], False)
                self.assertEqual(result["step"], 1)
                self.assertTrue(result["reason"])

    def test_invalid_later_step_prevents_all_callbacks(self):
        spec = make_spec()
        spec["steps"][1]["button"] = "hold"
        callback = Mock()
        result = replay.replay(spec, callback, callback, callback)
        self.assertEqual(result, replay.validate(spec))
        self.assertFalse(result["ok"])
        self.assertEqual(result["step"], 2)
        callback.assert_not_called()

    def test_two_new_frames_on_both_sides_of_every_press(self):
        stream = iter(frames(
            "Home", "Home", "Settings", "Settings",
            "Settings", "Settings", "Display", "Display",
        ))
        events = []

        def observe():
            frame = next(stream)
            events.append(frame[0])
            return frame

        result = replay.replay(make_spec(), observe, events.append, active, limit=2)
        self.assertEqual(result, {"ok": True, "step": 2, "reason": "passed"})
        self.assertEqual(events, [1, 2, "right", 3, 4, 5, 6, "cross", 7, 8])

    def test_invisible_frames_reset_streak_on_both_sides(self):
        observe = Mock(side_effect=[
            (1, "Home", True),
            (2, "Other", False),
            (3, "Home", True),
            (4, "Home", True),
            (5, "Settings", True),
            (6, "Settings", False),
            (7, "Settings", True),
            (8, "Settings", True),
        ])
        presses = []

        def press(button):
            presses.append((button, observe.call_count))

        result = replay.replay(one_step(), observe, press, active, limit=4)
        self.assertTrue(result["ok"])
        self.assertEqual(presses, [("right", 4)])
        self.assertEqual(observe.call_count, 8)

    def test_before_focus_is_exact_and_divergence_is_terminal(self):
        for label in ("home", "Home ", "Other"):
            with self.subTest(label=label):
                observe = Mock(side_effect=frames("Home", label, "Home", "Home"))
                press = Mock()
                result = replay.replay(one_step(), observe, press, active)
                self.assertFalse(result["ok"])
                self.assertIn("before", result["reason"])
                self.assertEqual(observe.call_count, 2)
                press.assert_not_called()

    def test_after_divergence_never_retries_or_advances(self):
        observe = Mock(side_effect=frames(
            "Home", "Home", "Settings", "Other", "Settings", "Settings",
        ))
        press = Mock()
        result = replay.replay(make_spec(), observe, press, active)
        self.assertFalse(result["ok"])
        self.assertEqual(result["step"], 1)
        self.assertIn("after", result["reason"])
        self.assertEqual(observe.call_count, 4)
        press.assert_called_once_with("right")

    def test_sequence_must_increase_across_press_and_step_boundaries(self):
        for bad_seq in (4, 3):
            with self.subTest(bad_seq=bad_seq):
                observe = Mock(side_effect=[
                    *frames("Home", "Home", "Settings", "Settings"),
                    (bad_seq, "Settings", True),
                ])
                press = Mock()
                result = replay.replay(make_spec(), observe, press, active)
                self.assertFalse(result["ok"])
                self.assertEqual(result["step"], 2)
                self.assertIn("sequence", result["reason"])
                press.assert_called_once_with("right")

        observe = Mock(side_effect=[
            (1, "Home", True),
            (2, "Home", True),
            (2, "Settings", False),
        ])
        press = Mock()
        result = replay.replay(one_step(), observe, press, active)
        self.assertFalse(result["ok"])
        self.assertIn("sequence", result["reason"])
        press.assert_called_once_with("right")

    def test_invalid_observations_fail_closed(self):
        for frame in (
            None,
            (1, "Home"),
            (True, "Home", True),
            (1.0, "Home", True),
            (1, None, True),
            (1, "Home", 1),
            [1, "Home", True],
        ):
            with self.subTest(frame=frame):
                observe = Mock(return_value=frame)
                press = Mock()
                result = replay.replay(one_step(), observe, press, active)
                self.assertFalse(result["ok"])
                self.assertIn("invalid observation", result["reason"])
                self.assertEqual(observe.call_count, 1)
                press.assert_not_called()

    def test_limit_bounds_reads_without_pressing(self):
        observe = Mock(side_effect=[
            (1, "Home", False),
            (2, "Home", True),
            (3, "Home", False),
            (4, "Home", True),
        ])
        press = Mock()
        result = replay.replay(one_step(), observe, press, active, limit=3)
        self.assertFalse(result["ok"])
        self.assertIn("limit", result["reason"])
        self.assertEqual(observe.call_count, 3)
        press.assert_not_called()

    def test_after_limit_does_not_repeat_press(self):
        observe = Mock(side_effect=[
            (1, "Home", True),
            (2, "Home", True),
            (3, "Settings", False),
            (4, "Settings", True),
        ])
        press = Mock()
        result = replay.replay(one_step(), observe, press, active, limit=2)
        self.assertFalse(result["ok"])
        self.assertIn("after", result["reason"])
        self.assertEqual(observe.call_count, 4)
        press.assert_called_once_with("right")

    def test_invalid_limits_do_not_read_or_press(self):
        for limit in (True, 0, 1, -1, 2.5, None):
            with self.subTest(limit=limit):
                callback = Mock()
                result = replay.replay(one_step(), callback, callback, callback, limit)
                self.assertFalse(result["ok"])
                callback.assert_not_called()

    def test_cancellation_before_first_read(self):
        observe = Mock()
        press = Mock()
        result = replay.replay(one_step(), observe, press, lambda: True)
        self.assertEqual(result, {"ok": False, "step": 1, "reason": "cancelled"})
        observe.assert_not_called()
        press.assert_not_called()

    def test_cancellation_after_each_read_including_final_frame(self):
        for stop_at in range(1, 5):
            with self.subTest(stop_at=stop_at):
                observe = Mock(side_effect=frames(
                    "Home", "Home", "Settings", "Settings",
                ))
                press = Mock()
                result = replay.replay(
                    one_step(), observe, press,
                    lambda read=observe, limit=stop_at: read.call_count >= limit,
                )
                self.assertFalse(result["ok"])
                self.assertEqual(result["reason"], "cancelled")
                self.assertEqual(observe.call_count, stop_at)
                self.assertEqual(press.call_count, int(stop_at > 2))

    def test_cancellation_rechecked_immediately_before_press(self):
        observe = Mock(side_effect=frames("Home", "Home"))
        press = Mock()
        checks_after_second_read = 0

        def cancelled():
            nonlocal checks_after_second_read
            if observe.call_count == 2:
                checks_after_second_read += 1
            return checks_after_second_read >= 2

        result = replay.replay(one_step(), observe, press, cancelled)
        self.assertEqual(result["reason"], "cancelled")
        press.assert_not_called()

    def test_snapshot_survives_nested_edits_and_list_replacement(self):
        spec = make_spec()
        stream = iter(frames(
            "Home", "Home", "Settings", "Settings",
            "Settings", "Settings", "Display", "Display",
        ))
        presses = []

        def observe():
            if spec["steps"]:
                spec["steps"][0]["after"] = "Changed"
                spec["steps"][1]["button"] = "circle"
                spec["steps"][1]["before"] = "Changed"
                spec["steps"].clear()
                spec["steps"] = []
            return next(stream)

        result = replay.replay(spec, observe, presses.append, active)
        self.assertTrue(result["ok"])
        self.assertEqual(presses, ["right", "cross"])

    def test_press_failure_is_terminal(self):
        observe = Mock(side_effect=frames("Home", "Home"))
        press = Mock(side_effect=RuntimeError("input failed"))
        result = replay.replay(one_step(), observe, press, active)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "press failed")
        self.assertEqual(observe.call_count, 2)
        press.assert_called_once_with("right")

    def test_observation_failure_stops_without_input(self):
        observe = Mock(side_effect=RuntimeError("unavailable"))
        press = Mock()
        result = replay.replay(one_step(), observe, press, active)
        self.assertFalse(result["ok"])
        self.assertIn("callback failed", result["reason"])
        observe.assert_called_once_with()
        press.assert_not_called()


if __name__ == "__main__":
    unittest.main()
