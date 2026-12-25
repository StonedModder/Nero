---
title: Take back control
tags: [nero]
---

# Take back control

Call `takeover()` as soon as you start using the controls yourself. Nero switches to **watch**, cancels queued presses and releases its held inputs. You do not need to wait for a long press to finish.

## Choose how Nero helps

- **watch** — observe without pressing buttons.
- **guide** — provide guidance without pressing buttons.
- **act** — allow one press per fresh observation after a local ownership check.

Use `stop()` to halt input without ending the session. Use `disconnect()` to end the session permanently.

## Try it locally

This Python example uses an in-memory queue. It does not connect to a device.

```python
from companion.control import Control

pending = []


def press(button, hold_ms):
    pending.append((button, hold_ms))


def release():
    pending.clear()


control = Control(press, release)
control.observe(1)
control.resume("act", owned=True)
control.act("cross", 5000)
print(pending)  # [('cross', 5000)]

control.takeover()
print(control.mode, pending)  # watch []

control.observe(2)
control.resume("guide", owned=True)
print(control.mode)  # guide

control.disconnect()
```

After takeover, you should see `watch []`. The queued press has been cancelled. The next observation allows you to resume guidance without enabling button presses.

The example uses `owned=True` because the queue belongs entirely to this example. In a real host, confirm locally that Nero owns the intended input before passing `True`. Never accept an ownership claim or a frame number from a steering message.

The host's press callback must enqueue immediately without waiting for the hold to finish. Its release callback must synchronously cancel both queued and active Nero inputs, without touching unrelated controllers.

Check for a disconnected peer on every service tick, even during a hold. Call `disconnect()` immediately when the connection ends. Do not wait for the hold to expire.

## Correct a task without taking over

Use `control.steer("Check the selected item")` to leave a note without changing modes.

To stop input at the same time, use `control.steer("Wait for me", interrupt=True)`.

Read pending notes with `control.drain()`. This returns them in arrival order and clears the queue. Up to 32 notes of 1,024 characters each can be queued. An interrupt still stops input if the note is invalid or the queue is full.

Notes do not authorize button presses or resume automation.

## If ownership is lost

Call `takeover()` immediately if you cannot confirm which input belongs to Nero.

If a local ownership check fails during `resume()`, pass `owned=False`. Nero switches to **watch**, cancels queued and held inputs, and raises `ValueError`. This happens even if the requested mode is invalid.

For example, `control.resume("invalid", owned=False)` still stops input. Correcting the mode alone will not restart automation. Confirm that the inputs have been released before attempting recovery.

## Resume safely

1. Confirm that Nero's inputs have been released and that you are ready to give control back.
2. Obtain a newer observation and pass its sequence number to `observe()`.
3. Check ownership locally. If confirmed, call `resume("act", owned=True)`.
4. Check the visible result before allowing another press on a newer frame.

A new observation alone does not resume automation. A previous observation cannot be reused after an interruption or failed ownership check.

If a controller assignment prompt appears, take over immediately. Do not guess a profile or repeat presses. Resolve ownership first and wait for a fresh observation without the prompt.

## If something goes wrong

A denied command raises `ValueError`. Check the mode, ownership and observation sequence. Supported buttons are `up`, `down`, `left`, `right`, `cross` and `circle`. Holds must be whole milliseconds from 1 through 10,000.

If a press fails or is cancelled, Nero switches to **watch** and attempts to release all its queued and held inputs. This includes a press that the host accepted just before cancellation. Check that cleanup succeeded before following the recovery steps above.

If the host uses `asyncio`, a callback's `CancelledError` propagates to the caller. Do not treat cancellation as a successful press or automatically retry it.

**A failed or cancelled release permanently disables the session.** Keep automation stopped and verify the input state independently. A **watch** mode alone does not prove that a release succeeded. Clear any remaining Nero-owned inputs through the host without disturbing other controllers.

After a failed release or a disconnect, create a new session only after cleanup and ownership are confirmed.

[Start Here](Start%20Here.md)
