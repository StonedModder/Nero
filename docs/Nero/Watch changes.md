---
title: Watch changes
tags: [nero]
---

# Watch changes

Compare consecutive frames from your app to find exactly which part of the picture changed. You can also recover a brief flash or message after it disappears.

This is a host-side Python library. It works with frames you supply and does not connect to a console or capture video itself.

## Try a small example

From the project root, use Python 3.12 to run this example. It creates a black picture four pixels wide and three pixels high, briefly turns one pixel red, then returns to black.

```python
from companion.vision import Stream

stream = Stream("example-build", "example-session")
black = bytes(4 * 3 * 3)
flash = black[:18] + b"\xff\x00\x00" + black[21:]

for seq, ms, picture in [
    (1, 0, black),
    (2, 16, flash),
    (3, 32, black),
    (4, 48, black),
    (5, 2000, black),
]:
    result = stream.push(
        "example-build", "example-session", seq, ms, 4, 3, picture
    )
    print(result["kind"], result["box"], result["changed"])

print(stream.recent())
print(stream.crop(2, [2, 1, 1, 1]).hex())
```

You should see:

```text
full [0, 0, 4, 3] 12
change [2, 1, 1, 1] 1
change [2, 1, 1, 1] 1
still None 0
refresh [0, 0, 4, 3] 0
[1, 2, 3, 4, 5]
ff0000
```

The two changes are the red pixel appearing and disappearing. The final `ff0000` confirms that you can still retrieve the red pixel from frame 2.

## Read the result

Each result includes the frame sequence number (`seq`), an event (`kind`), a rectangle (`box`) and a pixel count (`changed`).

| Event | Meaning |
| --- | --- |
| `full` | First frame. The entire picture establishes the starting point. |
| `change` | One or more pixels differ from the preceding frame. The rectangle encloses all changed pixels. |
| `still` | Nothing changed. There is no rectangle. |
| `refresh` | The picture is unchanged, but a periodic full-picture update is due. |

A rectangle is `[x, y, width, height]`, measured in pixels from the top-left corner. Coordinates start at zero. The rectangle can contain unchanged pixels; `changed` counts only pixels that actually differ, not individual color channels.

Changes take priority over a scheduled refresh. The next unchanged frame can provide the refresh. The default refresh interval is 2,000 milliseconds.

## Use your own frames

1. Create one `Stream` for each build and capture session.
2. Supply immutable `bytes` containing red, green and blue values in that order, row by row, with no padding. Each frame must contain exactly `width * height * 3` bytes.
3. Increase the sequence number for every frame. Supply nondecreasing timestamps in milliseconds.
4. Use `stream.crop(result["seq"], result["box"])` when the box is not `None`. The returned bytes contain only the selected rectangle, packed row by row.

The default history retains eight frames, including unchanged ones. Set `capacity` when creating the stream to request between 1 and 256 frames. The retained RGB data is capped at 64 MiB per stream, so larger pictures can reduce the number retained. Eight full HD frames fit within the default budget.

Use `stream.recent()` to check which frames are still available, oldest first. Save a crop promptly if you need it beyond the history window.

## Troubleshooting

- **Frame rejected:** Check the build and session names, sequence number, timestamp and RGB byte count. Convert a mutable buffer with `bytes(buffer)` before submitting it.
- **Resolution changed:** Start a new stream. Each side must be at most 4,096 pixels, and each frame must fit within 24,883,200 RGB bytes.
- **Crop rejected:** Check that the rectangle has positive width and height and stays entirely inside the picture.
- **Missing frame (`KeyError`):** Check `recent()`. An older frame may have been evicted. Retrieve the crop sooner or increase capacity within the memory budget.
- **Unexpected changes:** Comparison is exact. Even a one-level difference in a color channel counts. Check whether your capture source adds noise or compression artifacts.

[Start Here](Start%20Here.md)
