---
title: Point to a control
tags: [nero]
---

# Point to a control

Use a pixel in your app's captured frame to find the control at that position, check its color, and place a highlight over a scaled preview. The highlight is separate from the captured pixels.

## Try a small frame

Open Python 3.12 from the project root and run this example. It uses a sample frame in memory, so you do not need a connected device.

```python
from companion.mapping import locate, project, visible

width, height = 4, 2
nodes = [
    {
        "id": "play",
        "box": [1, 0, 2, 2],
        "source": "src/menu.cpp",
        "line": 17,
    }
]

black = bytes([0, 0, 0])
green = bytes([0, 255, 0])
rgb = (black + green + green + black) * 2

node = locate(nodes, 1, 1, width, height)
if node is None:
    print("No control here")
else:
    print(node["id"], node["source"], node["line"])
    print(visible(rgb, width, height, node["box"], (0, 255, 0)))
    print(project(node["box"], width, height, 800, 600))
```

You should see:

```text
play src/menu.cpp 17
True
[200.0, 100.0, 400.0, 400.0]
```

The frame fits into the preview with 100 pixels of empty space above and below. Draw the highlight at `(200, 100)` with a width and height of 400 preview pixels.

## Use your own controls

1. Give each control a unique text ID, a box, a project-relative C/C++ source path, and a line number starting at 1.
2. Use `[x, y, width, height]` for each box. Measure from the frame's top-left pixel `(0, 0)`. The right and bottom edges are excluded.
3. Pass the selected **frame pixel** to `locate`, not the scaled preview position. A point outside all controls returns `None`.
4. Pass the original frame to `visible` as packed red, green, blue channels in row order, without padding or alpha. The result is `True` when at least half the pixels inside the box match all three color channels exactly.
5. Pass the preview dimensions to `project`. Use the returned box for a separate overlay in a centered, aspect-fitted preview. Keep fractional coordinates until drawing.

## If the result looks wrong

- **No control found:** Check that the point and boxes use the same frame dimensions. A point in the preview's empty border is not a frame pixel.
- **Ambiguous selection:** Correct overlapping boxes at the selected pixel. Changing the list order does not resolve an overlap.
- **Unexpected color result:** Check the channel order and sample the actual captured color. Even a one-channel difference counts as a mismatch.
- **`ValueError`:** Check for duplicate IDs, invalid line numbers, and boxes outside the frame. Use paths such as `src/menu.cpp`, not absolute paths or paths containing `..`. Confirm that the frame contains exactly `width × height × 3` channels, each an integer from 0 through 255.

[Start Here](Start%20Here.md)
