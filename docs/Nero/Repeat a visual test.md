---
title: Repeat a visual test
tags: [nero]
---

# Repeat a visual test

Write down which control should have focus, which button to press, and which control should have focus afterward. Nero checks what is visible before and after each press instead of relying on a timer.

## Try a test without a device

Run this example in Python 3.12 with the project on your Python import path. It uses simulated observations and records button names in a list. It does not connect to a device or send real input.

```python
from companion.replay import replay, validate

test = {
    "name": "Open settings",
    "steps": [
        {"before": "Home", "button": "right", "after": "Settings"},
        {"before": "Settings", "button": "cross", "after": "Display"},
    ],
}

frames = iter([
    (1, "Home", True),
    (2, "Home", True),
    (3, "Settings", True),
    (4, "Settings", True),
    (5, "Settings", True),
    (6, "Settings", True),
    (7, "Display", True),
    (8, "Display", True),
])
buttons = []

check = validate(test)
if not check["ok"]:
    raise ValueError(check)

result = replay(
    test,
    observe=lambda: next(frames),
    press=buttons.append,
    cancelled=lambda: False,
)

print(buttons)
print(result)
```

You should see:

```text
['right', 'cross']
{'ok': True, 'step': 2, 'reason': 'passed'}
```

## Edit the test

- Give the test a nonempty `name`.
- Add one entry to `steps` for each button press.
- Set `before` and `after` to exact focus labels. Capitalization and spaces matter.
- Use `up`, `down`, `left`, `right`, `cross`, or `circle` for `button`.

Changes made while a test is running take effect only on the next run.

To try a failure, change the first `after` value to `Audio` without changing the simulated frames. The result should report a focus divergence at step 1. Only `right` should appear in the button list.

## Supply observations

When connecting the test to your own host code, provide three functions:

- `observe()` returns `(sequence, focus, visible)`. The sequence must be an increasing integer across the entire run. The focus is a string. The visibility flag must be a Boolean from a separate pixel check, not a guess based on the focus label.
- `press(button)` performs one synchronous button press and returns when it is complete.
- `cancelled()` returns `True` when the test should stop.

Each visual check needs two consecutive visible frames with the expected focus. An invisible frame breaks the pair. A visible frame with a different focus stops the test immediately. The next step needs its own fresh pair of frames, even when its starting focus matches the previous result.

The default limit is 20 observations per check. Set `limit` to an integer of at least 2 to change it. This bounds the number of reads, not the time spent inside a callback. Make sure your callbacks return promptly.

## Recover from a stopped test

Read `step` and `reason` in the result. Step numbering starts at 1.

- **Focus diverged:** Check the actual focus and the spelling of the expected label. Restore the starting screen before running again.
- **Observation limit reached:** Check whether the control is visible and the pixel check is working. Increase the limit only if more fresh frames are needed.
- **Sequence did not increase:** Check that the observation source supplies new frames rather than repeating an old one.
- **Cancelled or callback failed:** Resolve the interruption and confirm the current screen before restarting.
- **Press failed:** Check the visible result first. The button may already have taken effect.

Nero does not automatically retry a press. A new run starts at step 1.

[Start Here](Start%20Here.md)
