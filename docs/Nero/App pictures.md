---
title: App pictures
tags: [nero, pictures]
---
# Follow a button press with a picture

This runs **Star Trail** on your computer, not a PS5. It uses the app's own start screen and buttons. It cannot see your desktop or control another game. No capture card is needed.

1. Use the Ubuntu setup in [[Make your first app]]. Open Ubuntu in the Nero source folder. Pick a new output folder next to it.
2. Run the check. It saves pictures instead of opening a window.

```sh
python3 -I -B tests/bridge/check_channel.py --evidence ../button-check
```

3. Open **button-check → pictures**. Compare `menu-001-launch.png` with `menu-002-cross.png`. The first shows the menu. Pressing **Cross** opened **Settings**.
4. Compare `menu-003-right.png` with `passage-001-launch.png`. **Right** changed the background to **Lagoon**. The new launch should still have the blue-green background. In `menu-006-cross.png`, the counter should show **1**.
5. Look for the final picture for each map in `summary.json` under **victory**. The check pauses, resumes and collects three stars on each map. `timeline.json` pairs every button with the next picture.

**To stop:** press **Ctrl+C** in Ubuntu. The app uses one press at a time and releases each button. To try again, use a different output folder. If the check stops before the first picture, follow [[When something goes wrong]].

Next: [[Test a game]] · [[Start Here]]
