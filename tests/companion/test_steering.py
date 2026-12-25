"""Host-only steering tests using synthetic PCM and in-memory callbacks."""

import unittest
from threading import Event, Thread

from companion.steering import Steering


class SteeringTests(unittest.TestCase):
    def setUp(self):
        self.notes = []
        self.calls = []

    def deliver(self, text, interrupt):
        self.notes.append((text, interrupt))

    def transcribe(self, pcm):
        self.calls.append(pcm)
        return "Move the label left"

    def voice(self):
        return Steering(self.deliver, self.transcribe, "Test transcriber")

    def test_typed_notes_work_without_voice(self):
        steering = Steering(self.deliver)
        self.assertTrue(steering.status()["muted"])
        self.assertIsNone(steering.status()["provider"])
        steering.type_note("  Check the title  ")
        steering.type_note("   ")
        self.assertEqual(self.notes, [("Check the title", False)])
        with self.assertRaises(RuntimeError):
            steering.unmute()
        with self.assertRaises(TypeError):
            steering.type_note(None)

    def test_only_whole_stop_and_pause_interrupt(self):
        steering = Steering(self.deliver)
        for text in (
            "stop",
            " PAUSE ",
            "stop now",
            "please pause",
            "stop!",
            "unpause",
            "yes",
            "I grant permission",
            "resume",
        ):
            steering.type_note(text)
        self.assertEqual(
            self.notes,
            [
                ("stop", True),
                ("PAUSE", True),
                ("stop now", False),
                ("please pause", False),
                ("stop!", False),
                ("unpause", False),
                ("yes", False),
                ("I grant permission", False),
                ("resume", False),
            ],
        )

    def test_provider_requires_visible_label(self):
        for label in (None, "", " \t\n", 42):
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    Steering(self.deliver, self.transcribe, label)
        with self.assertRaises(ValueError):
            Steering(self.deliver, label="Missing provider")
        with self.assertRaises(TypeError):
            Steering(self.deliver, 42, "Invalid provider")
        with self.assertRaises(TypeError):
            Steering(None)
        steering = Steering(self.deliver, self.transcribe, "  Local example  ")
        self.assertEqual(steering.status()["provider"], "Local example")

    def test_zero_width_space_cannot_name_provider(self):
        with self.assertRaises(ValueError):
            Steering(self.deliver, self.transcribe, "\u200b")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.notes, [])

    def test_invisible_only_provider_labels_are_rejected(self):
        for label in (
            " \t\u200b\n",
            "\u200c\u200d",
            "\ufeff",
            "\u2060",
            "\u200e\u200f",
            "\u202a\u202c",
            "\u2066\u2069",
            "\u00ad",
            "\x00\x01",
            "\u00a0\u3000",
            "\u034f",
            "\u0301\ufe0f",
            "\u115f\u1160",
            "\u3164\uffa0",
            "\u2800",
            " \u200b\ufeff\u2800\u034f ",
        ):
            with self.subTest(label=ascii(label)):
                with self.assertRaisesRegex(ValueError, "visible"):
                    Steering(self.deliver, self.transcribe, label)
        self.assertEqual(self.calls, [])

    def test_visible_unicode_provider_names_are_preserved(self):
        for label in (
            "Transcripción local",
            "音声認識",
            "صوت",
            "Cafe\u0301",
            "🎙️ Local",
        ):
            with self.subTest(label=label):
                steering = Steering(self.deliver, self.transcribe, f"  {label}  ")
                self.assertEqual(steering.status()["provider"], label)
                self.assertTrue(steering.status()["muted"])
                steering.unmute()
                self.assertFalse(steering.status()["muted"])
        self.assertEqual(self.calls, [])

    def test_starts_muted_and_rejects_audio_outside_capture(self):
        steering = self.voice()
        self.assertTrue(steering.status()["muted"])
        with self.assertRaises(RuntimeError):
            steering.begin()
        with self.assertRaises(RuntimeError):
            steering.audio(b"\x00\x00")
        with self.assertRaises(RuntimeError):
            steering.end()
        steering.unmute()
        with self.assertRaises(RuntimeError):
            steering.audio(b"\x00\x00")
        self.assertEqual(self.calls, [])

    def test_capture_combines_chunks_and_clears_buffer(self):
        steering = self.voice()
        steering.unmute()
        steering.begin()
        steering.audio(b"\x01\x00")
        steering.audio(b"\x02\x00")
        state = steering.status()
        self.assertTrue(state["recording"])
        self.assertEqual(state["buffered_bytes"], 4)
        with self.assertRaises(RuntimeError):
            steering.begin()
        steering.end()
        self.assertEqual(self.calls, [b"\x01\x00\x02\x00"])
        self.assertIsInstance(self.calls[0], bytes)
        self.assertEqual(self.notes, [("Move the label left", False)])
        self.assertFalse(steering.status()["recording"])
        self.assertFalse(steering.status()["transcribing"])
        self.assertEqual(steering.status()["buffered_bytes"], 0)

    def test_empty_capture_and_blank_transcript_deliver_nothing(self):
        steering = Steering(self.deliver, lambda pcm: "  ", "Blank example")
        steering.unmute()
        steering.begin()
        steering.end()
        steering.begin()
        steering.audio(b"\x00\x00")
        steering.end()
        self.assertEqual(self.notes, [])
        self.assertFalse(steering.status()["transcribing"])

    def test_ten_second_limit_and_overflow_cleanup(self):
        steering = self.voice()
        steering.unmute()
        full = bytes(16_000 * 2 * 10)
        steering.begin()
        steering.audio(full)
        steering.end()
        self.assertEqual(self.calls, [full])

        steering.begin()
        steering.audio(full)
        with self.assertRaises(ValueError):
            steering.audio(b"\x00\x00")
        self.assertFalse(steering.status()["recording"])
        self.assertEqual(steering.status()["buffered_bytes"], 0)
        with self.assertRaises(RuntimeError):
            steering.end()
        self.assertEqual(len(self.calls), 1)

        steering.begin()
        steering.audio(b"\x01\x00")
        steering.end()
        self.assertEqual(self.calls[-1], b"\x01\x00")

    def test_bad_pcm_discards_entire_capture(self):
        steering = self.voice()
        steering.unmute()
        for chunk, error in ((b"\x01", ValueError), ("audio", TypeError)):
            with self.subTest(chunk=chunk):
                steering.begin()
                steering.audio(b"\x00\x00")
                with self.assertRaises(error):
                    steering.audio(chunk)
                self.assertFalse(steering.status()["recording"])
                self.assertEqual(steering.status()["buffered_bytes"], 0)
        self.assertEqual(self.calls, [])

    def test_mute_discards_capture_but_keeps_typing_available(self):
        steering = self.voice()
        steering.unmute()
        steering.begin()
        steering.audio(b"\x01\x00")
        steering.mute()
        steering.mute()
        self.assertTrue(steering.status()["muted"])
        self.assertEqual(steering.status()["buffered_bytes"], 0)
        with self.assertRaises(RuntimeError):
            steering.end()
        steering.type_note("pause")
        self.assertEqual(self.notes, [("pause", True)])
        self.assertEqual(self.calls, [])

    def test_delayed_transcript_is_ignored_after_mute_and_unmute(self):
        entered = Event()
        release = Event()
        errors = []

        def provider(pcm):
            entered.set()
            if not release.wait(3):
                raise TimeoutError("Test provider was not released")
            return "stop"

        steering = Steering(self.deliver, provider, "Delayed example")
        steering.unmute()
        steering.begin()
        steering.audio(b"\x00\x00")

        def finish():
            try:
                steering.end()
            except Exception as error:
                errors.append(error)

        thread = Thread(target=finish)
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            self.assertTrue(steering.status()["transcribing"])
            with self.assertRaises(RuntimeError):
                steering.begin()
            steering.mute()
            steering.unmute()
            steering.begin()
            steering.audio(b"\x01\x00")
        finally:
            release.set()
            thread.join(3)

        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(self.notes, [])
        self.assertTrue(steering.status()["recording"])
        self.assertEqual(steering.status()["buffered_bytes"], 2)
        steering.end()
        self.assertEqual(self.notes, [("stop", True)])

    def test_provider_error_and_invalid_transcript_allow_retry(self):
        results = iter([RuntimeError("Unavailable"), None, "pause"])

        def provider(pcm):
            result = next(results)
            if isinstance(result, Exception):
                raise result
            return result

        steering = Steering(self.deliver, provider, "Retry example")
        steering.unmute()
        for error in (RuntimeError, TypeError):
            steering.begin()
            steering.audio(b"\x00\x00")
            with self.assertRaises(error):
                steering.end()
            state = steering.status()
            self.assertFalse(state["recording"])
            self.assertFalse(state["transcribing"])
            self.assertEqual(state["buffered_bytes"], 0)
        self.assertEqual(self.notes, [])
        steering.begin()
        steering.audio(b"\x01\x00")
        steering.end()
        self.assertEqual(self.notes, [("pause", True)])

    def test_delivery_error_does_not_leave_pending_state(self):
        def fail(text, interrupt):
            raise RuntimeError("Delivery failed")

        steering = Steering(fail, self.transcribe, "Delivery example")
        steering.unmute()
        steering.begin()
        steering.audio(b"\x00\x00")
        with self.assertRaisesRegex(RuntimeError, "Delivery failed"):
            steering.end()
        self.assertFalse(steering.status()["transcribing"])
        steering.begin()
        steering.end()
