---
title: App pictures
tags: [nero, pictures]
---
# Follow a button press with a picture

This runs **Star Trail** on your computer, not a PS5. It uses the app's own start screen and buttons. It cannot see your desktop or control another game. No capture card is needed.

1. Check the Ubuntu requirements under **See the graphical example** in [[Make your first app]]. Open Ubuntu in the Nero source folder. You don’t need to repeat the first example. The command below creates a new folder called **button-check** next to the source folder. If that name is already taken, replace it with an unused name in the command and the steps below.
2. Run the check. It saves pictures instead of opening a window.

```sh
python3 -I -B tests/bridge/check_channel.py --evidence ../button-check
```

3. Open **button-check → pictures**. Compare `menu-001-launch.png` with `menu-002-cross.png`. The first shows the menu. Pressing **Cross** opened **Settings**.
4. Compare `menu-003-right.png` with `passage-001-launch.png`. **Right** changed the background to **Lagoon**. The new launch should still have the blue-green background. In `menu-006-cross.png`, the counter should show **1**.
5. Go up one level from **pictures** to the output folder, normally **button-check**. Open `summary.json` in a text editor. The **victory** entry for each map gives its final picture. The check pauses, resumes and collects three stars on each map. In the same folder, `timeline.json` pairs every button with the next picture.

**To stop:** press **Ctrl+C** in Ubuntu. The app uses one press at a time and releases each button. To try again, use a different output folder. If the check stops before the first picture, follow [[When something goes wrong]].

## Check the full-size picture on your PC

This optional check uses the same drawing code as the PS5 build. It tests your PC, not a connection to the console. You need Ubuntu with a C compiler, `pkg-config`, the SDL2 and OpenGL development files, and Mesa software rendering.

1. Open Ubuntu in the Nero source folder. Pick an unused name for the output folder. The example uses `display-check`.
2. Run these lines in order. Stop if any line fails.

```sh
mkdir ../display-check
cc -std=c11 -O2 native/nero.c tests/native/test_g19.c -o ../display-check/check-gl $(pkg-config --cflags --libs sdl2 gl)
(cd ../display-check && SDL_VIDEODRIVER=offscreen LIBGL_ALWAYS_SOFTWARE=1 ./check-gl)
```

3. Look for four **PASS** lines. The `display-check` folder contains four 1920 × 1080 pictures: `menu.ppm`, `settings.ppm`, `lagoon.ppm` and `counter.ppm`. The check compares every pixel, including the numbers along the bottom.

If you see **GL setup** or a missing library, use the regular button check above instead. That checks the smaller pictures only. Use a fresh folder for each attempt.

Next: [[Test a game]] · [[Start Here]]
