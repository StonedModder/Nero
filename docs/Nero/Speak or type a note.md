---
title: Speak or type a note
tags: [nero]
---

# Speak or type a note

Use a note to point out something you want changed in your app or game. For example, type `Move the score away from the edge`.

Type or say `stop` or `pause` on its own to request an interruption. Capitalization and surrounding spaces do not matter. A sentence such as `pause after this screen` is an ordinary note.

**Notes never grant permission.** Saying or typing `yes`, `resume`, or an approval does not authorize an action.

## Try a typed note

From a Python 3.12 session where the companion package is available, run:

```python
from companion.steering import Steering

def receive(text, interrupt):
    print("Interrupt:" if interrupt else "Note:", text)

steering = Steering(receive)
steering.type_note("Move the score away from the edge")
steering.type_note("pause")
```

You should see:

```text
Note: Move the score away from the edge
Interrupt: pause
```

Typing works while voice input is muted. The example prints the interruption request rather than controlling an app.

## Try push-to-talk

Voice input starts muted. The host must supply a transcription provider with a visible name and supply the audio samples. The companion library does not open a microphone.

This example uses a simulated provider and a short block of silence. It needs no microphone or transcription service.

```python
from companion.steering import Steering

def receive(text, interrupt):
    print("Interrupt:" if interrupt else "Note:", text)

def example_provider(pcm_bytes):
    return "Check the title screen"

steering = Steering(receive, provider=example_provider, label="Simulated example")
print(steering.status()["provider"])
steering.unmute()
steering.begin()
steering.audio(bytes(3200))
steering.end()
steering.mute()
```

You should see:

```text
Simulated example
Note: Check the title screen
```

The example provider returns fixed text; it does not recognize speech.

For real speech, check the provider name before unmuting. The host should show that name, call `begin()` when you press the talk control, supply mono 16-bit PCM at 16 kHz while you hold it, and call `end()` when you release it. Keep each note to ten seconds or less.

The companion does not save audio. It passes the captured samples to the configured provider when you finish. Check that provider's privacy and retention practices before using it.

## If something goes wrong

- **The provider name is rejected:** Enter a readable name that identifies the transcription provider. Spaces, zero-width characters, and other invisible characters alone are not a valid name.
- **No provider or voice input is muted:** Type a note instead, or configure a named provider and unmute before starting.
- **You want to cancel:** Call `mute()`. This discards the current capture and ignores a late transcript. It cannot recall audio already sent to the provider.
- **The note was too long or the audio format was invalid:** Start a fresh capture. The previous capture was discarded.
- **Transcription failed:** Check the provider, then try a new capture or type the note. An empty transcript delivers nothing.
- **You are unsure whether capture is active:** Check `steering.status()` for `muted`, `recording`, `transcribing`, and the provider name.

[Start Here](Start%20Here.md)
