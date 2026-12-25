"""Allowlisted application input for the console channel.

Buttons and gesture layouts match integration.session and integration.pad, so
the console driver and the PC pipe driver accept exactly the same actions.
"""
from __future__ import annotations

from integration.pad import MASK, Pad
from integration.session import BUTTONS, tag

# The console channel implements the same tap and pad wire lines as the pipe.
BUTTON_SET = frozenset(BUTTONS)
WIRE_MASK = dict(MASK)
GESTURE_LIMIT = 2000


def tap_command(session: str, frame_id: int, button: str) -> str:
    if type(button) is not str or button not in BUTTON_SET:
        raise ValueError("Button not allowed")
    if type(frame_id) is not int or frame_id < 1:
        raise ValueError("Frame required")
    if not tag(session):
        raise ValueError("Session required")
    return f"TAP {session} {frame_id} {button}"


def pad_command(session: str, gesture: Pad) -> str:
    if type(gesture) is not Pad or not tag(session):
        raise ValueError("Gesture required")
    return gesture.wire(session).decode("ascii").rstrip("\n")
