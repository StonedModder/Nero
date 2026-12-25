---
title: Read a session timeline
tags: [nero]
---

# Read a session timeline

Use a timeline to check how often your host receives frames, how much frame data it receives, and which steps take the longest. The timeline stays in memory. It does not connect to a device, read application logs, or save a session.

## Try a short session

From the project root, run this example in Python 3.12. It uses sample observations, so you do not need a running application.

```python
from companion.telemetry import Timeline

timeline = Timeline(capacity=256)
timeline.frame(seq=10, ms=1000, size=1200)
timeline.event(ms=1010, kind="transport", seq=10, elapsed_ms=8)
timeline.frame(seq=11, ms=1050, size=1400)
timeline.event(ms=1060, kind="transport", seq=11, elapsed_ms=12)
timeline.frame(seq=13, ms=1100, size=1300)

summary = timeline.summary()
print(summary["observed_fps"], summary["bytes"], summary["gaps"])
print(summary["stages"]["transport"])
print(timeline.recent())
```

The first line should show `20.0 3900 1`. The transport summary should show two samples, a p50 of 8 ms and a p95 of 12 ms. The last line lists all five observations, oldest first.

## Read the numbers

- **Observed FPS** is the number of frame intervals divided by the time between the first and last retained frames. **This is a host observation rate, not the game's rendering FPS.** Capture timing, transport delays and host scheduling can all affect it.
- **Frames** counts retained frame observations. **Bytes** adds their supplied sizes, not all network traffic.
- **Gaps** counts missing sequence numbers between consecutive frames. The example skips sequence 12. A gap alone does not tell you where a frame went missing.
- **Stages** groups event durations by kind. The p50 shows a typical duration; the p95 helps identify slower observations. Both use the nearest ranked sample. Check `count` before drawing conclusions from a small sample.

## Record your own observations

Use one host monotonic clock for both frames and events. For example, `time.monotonic_ns() / 1_000_000` gives milliseconds after `import time`. Record observations in timestamp order. Equal timestamps are allowed.

Pass the frame sequence number and byte count to `frame()`. For an event, use the related sequence number and a measured duration in milliseconds. An omitted duration counts as zero.

Supported event kinds are `build`, `action`, `observe`, `transport`, `feedback`, `dispatch`, `inference`, `app`, `stop`, `error` and `log`. These are categories only. Do not pass application text, log messages, credentials or other private data.

The default window holds 256 records shared between frames and events. Each new record replaces the oldest once the window fills. `summary()` covers only that window. `recent()` returns a JSON-compatible list of copies; editing the list does not change the timeline.

## If the results look wrong

- **Zero observed FPS:** Check that the window contains at least two frames with different timestamps. Increase capacity if frequent events push frames out.
- **Unexpected gaps:** Check the source sequence numbers. Start a new timeline when the source restarts or changes numbering.
- **Missing stage:** Check that the event was recorded and is still in the window.
- **`ValueError`:** Check the event spelling, timestamp order and units. Use a positive integer capacity, non-negative integer sequence numbers and byte counts, and finite non-negative timestamps and durations.

[Start Here](Start%20Here.md)
