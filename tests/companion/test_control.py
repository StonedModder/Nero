import asyncio
import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from companion.control import Control


class InputQueue:
    """Host-side fake with separate queued and active inputs."""

    def __init__(self):
        self.pending = []
        self.held = []
        self.releases = 0
        self.fail_press = False
        self.fail_release = False

    def press(self, button, hold_ms):
        self.pending.append((button, hold_ms))
        if self.fail_press:
            raise RuntimeError("Enqueue failed after accepting input")

    def start_hold(self):
        self.held.append(self.pending.pop(0))

    def release(self):
        self.releases += 1
        self.pending.clear()
        self.held.clear()
        if self.fail_release:
            raise RuntimeError("Release status unknown")


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.queue = InputQueue()
        self.control = Control(self.queue.press, self.queue.release)

    def enable(self, seq=1):
        self.control.observe(seq)
        self.control.resume("act", owned=True)

    def test_initial_state_requires_observation_and_ownership(self):
        self.assertEqual(self.control.mode, "watch")
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        self.control.observe(0)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=1)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        self.enable()
        self.assertEqual(self.control.mode, "act")

    def test_watch_and_guide_cannot_press(self):
        self.control.observe(1)
        for mode in ("watch", "guide"):
            self.control.resume(mode, owned=True)
            with self.assertRaises(ValueError):
                self.control.act("cross", 100)
        with self.assertRaises(ValueError):
            self.control.resume("remote", owned=True)
        self.assertEqual(self.queue.pending, [])

    def test_one_press_per_strictly_newer_frame(self):
        self.enable()
        self.control.act("up", 50)
        self.control.resume("act", owned=True)
        with self.assertRaises(ValueError):
            self.control.act("down", 50)
        for seq in (1, 0, -1, True, 1.5, "2", Control.MAX_SEQUENCE + 1):
            with self.subTest(seq=seq), self.assertRaises(ValueError):
                self.control.observe(seq)
        with self.assertRaises(ValueError):
            self.control.act("down", 50)
        self.control.observe(2)
        self.control.act("down", 50)
        self.assertEqual(self.queue.pending, [("up", 50), ("down", 50)])

    def test_button_and_duration_validation(self):
        self.enable()
        for button in ("home", "Cross", "", None, []):
            with self.subTest(button=button), self.assertRaises(ValueError):
                self.control.act(button, 50)
        for duration in (0, -1, True, 1.5, "50", Control.MAX_HOLD_MS + 1):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                self.control.act("cross", duration)
        self.assertEqual(self.queue.pending, [])
        buttons = ("up", "down", "left", "right", "cross", "circle")
        for seq, button in enumerate(buttons, start=2):
            self.control.observe(seq)
            self.control.act(button, 1)
        self.assertEqual(self.queue.pending, [(button, 1) for button in buttons])

    def test_takeover_and_stop_cancel_active_and_queued_inputs(self):
        for name in ("takeover", "stop"):
            with self.subTest(halt=name):
                queue = InputQueue()
                control = Control(queue.press, queue.release)
                control.observe(1)
                control.resume("act", owned=True)
                control.act("cross", Control.MAX_HOLD_MS)
                queue.start_hold()
                control.observe(2)
                control.act("right", 100)
                getattr(control, name)()
                self.assertEqual(queue.held, [])
                self.assertEqual(queue.pending, [])
                self.assertEqual(queue.releases, 1)
                self.assertEqual(control.mode, "watch")
                with self.assertRaises(ValueError):
                    control.resume("act", owned=True)
                control.observe(3)
                with self.assertRaises(ValueError):
                    control.act("cross", 100)
                control.resume("act", owned=True)
                control.act("circle", 100)
                self.assertEqual(queue.pending, [("circle", 100)])

    def test_loss_of_ownership_cancels_an_active_hold(self):
        self.enable()
        self.control.act("left", 5000)
        self.queue.start_hold()
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=False)
        self.assertEqual(self.queue.held, [])
        self.assertEqual(self.control.mode, "watch")
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_invalid_mode_cannot_prevent_ownership_loss_halt(self):
        self.enable()
        self.control.act("cross", Control.MAX_HOLD_MS)
        self.queue.start_hold()
        self.assertEqual(self.queue.held, [("cross", Control.MAX_HOLD_MS)])
        self.control.observe(2)
        self.control.act("right", 100)

        with self.assertRaises(ValueError):
            self.control.resume("invalid", owned=False)

        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.held, [])
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(self.queue.releases, 1)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        with self.assertRaises(ValueError):
            self.control.observe(2)
        self.control.observe(3)
        with self.assertRaises(ValueError):
            self.control.act("cross", 100)
        self.control.resume("act", owned=True)
        self.control.act("circle", 100)
        self.assertEqual(self.queue.pending, [("circle", 100)])

    def test_unconfirmed_ownership_precedes_mode_type_validation(self):
        for mode, owned in ((None, False), ([], None), ("invalid", 1)):
            with self.subTest(mode=mode, owned=owned):
                queue = InputQueue()
                control = Control(queue.press, queue.release)
                control.observe(1)
                control.resume("act", owned=True)
                control.act("left", 5000)
                queue.start_hold()
                control.observe(2)

                with self.assertRaises(ValueError):
                    control.resume(mode, owned=owned)

                self.assertEqual(control.mode, "watch")
                self.assertEqual(queue.held, [])
                self.assertEqual(queue.pending, [])
                self.assertEqual(queue.releases, 1)
                with self.assertRaises(ValueError):
                    control.resume("act", owned=True)
                control.observe(3)
                control.resume("act", owned=True)
                self.assertEqual(control.mode, "act")

    def test_ownership_loss_with_invalid_mode_and_failed_release_is_terminal(self):
        self.enable()
        self.control.act("down", 5000)
        self.queue.start_hold()
        self.queue.fail_release = True

        with self.assertRaises(ValueError):
            self.control.resume("invalid", owned=False)

        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.releases, 1)
        self.queue.fail_release = False
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        with self.assertRaises(ValueError):
            self.control.act("cross", 100)

    def test_leaving_act_mode_releases_and_invalidates_frame(self):
        self.enable()
        self.control.act("circle", 5000)
        self.queue.start_hold()
        self.control.resume("guide", owned=True)
        self.assertEqual(self.control.mode, "guide")
        self.assertEqual(self.queue.held, [])

        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_notes_do_not_authorize_input_and_interrupt_halts(self):
        self.control.steer("resume act")
        self.assertEqual(self.control.mode, "watch")
        self.enable()
        self.control.act("right", 5000)
        self.queue.start_hold()
        self.control.steer("Check the menu")
        self.assertEqual(self.control.mode, "act")
        self.assertTrue(self.queue.held)
        self.control.steer("Let me drive", interrupt=True)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.held, [])
        self.assertEqual(
            self.control.drain(),
            ["resume act", "Check the menu", "Let me drive"],
        )
        self.assertEqual(self.control.drain(), [])
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_full_note_queue_cannot_prevent_interrupt(self):
        self.enable()
        for index in range(Control.MAX_NOTES):
            self.control.steer(str(index))
        self.control.act("cross", 1000)
        with self.assertRaises(ValueError):
            self.control.steer("Stop now", interrupt=True)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(len(self.control.drain()), Control.MAX_NOTES)
        for text in ("", "  ", None, "a" * (Control.MAX_NOTE_LENGTH + 1)):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.control.steer(text)
        self.assertEqual(self.control.drain(), [])

    def test_invalid_note_cannot_prevent_interrupt(self):
        self.enable()
        self.control.act("up", Control.MAX_HOLD_MS)
        self.queue.start_hold()
        with self.assertRaises(ValueError):
            self.control.steer("", interrupt=True)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.held, [])
        self.assertEqual(self.control.drain(), [])
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_enqueue_failure_cancels_partial_input_and_requires_recovery(self):
        self.enable()
        self.queue.fail_press = True
        with self.assertRaises(ValueError):
            self.control.act("up", 100)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(self.queue.releases, 1)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        self.queue.fail_press = False
        self.enable(2)
        self.control.act("up", 100)
        self.assertEqual(self.queue.pending, [("up", 100)])

    def test_cancelled_press_cleans_up_before_propagating(self):
        cancellation = asyncio.CancelledError("Press interrupted")

        def cancelled_press(button, hold_ms):
            self.queue.press(button, hold_ms)
            if button == "right":
                raise cancellation

        self.control = Control(cancelled_press, self.queue.release)
        self.enable()
        self.control.act("cross", Control.MAX_HOLD_MS)
        self.queue.start_hold()
        self.control.observe(2)

        with self.assertRaises(asyncio.CancelledError) as caught:
            self.control.act("right", 100)

        self.assertIs(caught.exception, cancellation)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(self.queue.held, [])
        self.assertEqual(self.queue.releases, 1)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        with self.assertRaises(ValueError):
            self.control.observe(2)
        self.control.observe(3)
        with self.assertRaises(ValueError):
            self.control.act("circle", 100)
        self.control.resume("act", owned=True)
        self.control.act("circle", 100)
        self.assertEqual(self.queue.pending, [("circle", 100)])

    def test_cancelled_release_disables_session_permanently(self):
        cancellation = asyncio.CancelledError("Release interrupted")

        def cancelled_release():
            self.queue.releases += 1
            raise cancellation

        self.control = Control(self.queue.press, cancelled_release)
        self.enable()
        self.control.act("cross", Control.MAX_HOLD_MS)
        self.queue.start_hold()

        with self.assertRaises(asyncio.CancelledError) as caught:
            self.control.takeover()

        self.assertIs(caught.exception, cancellation)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.releases, 1)
        self.assertEqual(self.queue.held, [("cross", Control.MAX_HOLD_MS)])
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        with self.assertRaises(ValueError):
            self.control.act("circle", 100)
        self.control.disconnect()
        self.assertEqual(self.queue.releases, 1)

    def test_cancelled_press_preserves_cancellation_when_release_fails(self):
        cancellation = asyncio.CancelledError("Press interrupted")

        def cancelled_press(button, hold_ms):
            self.queue.press(button, hold_ms)
            raise cancellation

        self.control = Control(cancelled_press, self.queue.release)
        self.queue.fail_release = True
        self.enable()

        with self.assertRaises(asyncio.CancelledError) as caught:
            self.control.act("up", 100)

        self.assertIs(caught.exception, cancellation)
        self.assertIsInstance(caught.exception.__cause__, ValueError)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.releases, 1)
        self.assertEqual(self.queue.pending, [])
        self.queue.fail_release = False
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_cancelled_cleanup_after_enqueue_failure_is_terminal(self):
        cancellation = asyncio.CancelledError("Cleanup interrupted")

        def cancelled_release():
            self.queue.release()
            raise cancellation

        self.control = Control(self.queue.press, cancelled_release)
        self.queue.fail_press = True
        self.enable()

        with self.assertRaises(asyncio.CancelledError) as caught:
            self.control.act("left", 100)

        self.assertIs(caught.exception, cancellation)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(self.queue.releases, 1)
        self.queue.fail_press = False
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_cancelled_release_during_disconnect_remains_terminal(self):
        def cancelled_release():
            self.queue.release()
            raise asyncio.CancelledError

        self.control = Control(self.queue.press, cancelled_release)
        self.enable()
        self.control.act("down", 5000)
        self.queue.start_hold()

        with self.assertRaises(asyncio.CancelledError):
            self.control.disconnect()

        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.held, [])
        self.assertEqual(self.queue.releases, 1)
        self.control.disconnect()
        self.assertEqual(self.queue.releases, 1)
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_release_failure_permanently_disables_session(self):
        self.enable()
        self.control.act("down", 1000)
        self.queue.fail_release = True
        with self.assertRaises(ValueError):
            self.control.takeover()
        self.assertEqual(self.control.mode, "watch")
        self.queue.fail_release = False
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)
        with self.assertRaises(ValueError):
            self.control.act("down", 100)

    def test_enqueue_and_release_failure_disable_session(self):
        self.enable()
        self.queue.fail_press = True
        self.queue.fail_release = True
        with self.assertRaises(ValueError):
            self.control.act("cross", 100)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.releases, 1)
        self.queue.fail_press = False
        self.queue.fail_release = False
        with self.assertRaises(ValueError):
            self.control.observe(2)
        with self.assertRaises(ValueError):
            self.control.resume("act", owned=True)

    def test_disconnect_during_hold_releases_on_next_service_tick(self):
        self.enable()
        self.control.act("cross", Control.MAX_HOLD_MS)
        host, peer = socket.socketpair()
        with host, peer:
            host.setblocking(False)

            def service_tick():
                try:
                    data = host.recv(1)
                except BlockingIOError:
                    data = None
                if data == b"":
                    self.control.disconnect()
                    return
                if self.queue.pending:
                    self.queue.start_hold()

            service_tick()
            self.assertEqual(self.queue.held, [("cross", Control.MAX_HOLD_MS)])
            self.assertEqual(self.queue.releases, 0)
            peer.close()
            service_tick()
            self.assertEqual(self.queue.held, [])
            self.assertEqual(self.queue.pending, [])
            self.assertEqual(self.queue.releases, 1)
            self.assertEqual(self.control.mode, "watch")
            with self.assertRaises(ValueError):
                self.control.observe(2)
            with self.assertRaises(ValueError):
                self.control.resume("act", owned=True)

    def test_disconnect_is_terminal_and_idempotent(self):
        self.enable()
        self.control.disconnect()
        self.control.disconnect()
        self.assertEqual(self.queue.releases, 1)
        denied = (
            lambda: self.control.observe(2),
            lambda: self.control.resume("act", owned=True),
            lambda: self.control.act("cross", 30),
            lambda: self.control.steer("Continue"),
            self.control.drain,
            self.control.takeover,
            self.control.stop,
        )
        for operation in denied:
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                operation()

    def test_concurrent_actions_cannot_share_a_frame(self):
        self.enable()
        barrier = threading.Barrier(8)

        def attempt():
            barrier.wait(timeout=5)
            try:
                self.control.act("left", 100)
            except ValueError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: attempt(), range(8)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(self.queue.pending, [("left", 100)])

    def test_takeover_racing_press_leaves_no_pending_input(self):
        self.enable()
        barrier = threading.Barrier(2)

        def press():
            barrier.wait(timeout=5)
            try:
                self.control.act("cross", 5000)
            except ValueError:
                pass

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(press)
            barrier.wait(timeout=5)
            self.control.takeover()
            future.result(timeout=5)
        self.assertEqual(self.control.mode, "watch")
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(self.queue.held, [])

    def test_callback_cannot_reenter_and_authorize_another_press(self):
        def reentrant_press(button, hold_ms):
            self.queue.press(button, hold_ms)
            self.control.observe(2)

        self.control = Control(reentrant_press, self.queue.release)
        self.enable()
        with self.assertRaises(ValueError):
            self.control.act("cross", 100)
        self.assertEqual(self.queue.pending, [])
        self.assertEqual(self.control.mode, "watch")


if __name__ == "__main__":
    unittest.main()
