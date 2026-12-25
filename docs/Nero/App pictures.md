---
title: App pictures
tags: [nero]
---

# Follow a button press with a picture

This runs **Star Trail** on your computer, not a PS5. It uses the app's own start screen and buttons. It cannot see your desktop or control another game. No capture card is needed.

1. Check the Ubuntu requirements under **See the graphical example** in [Make your first app](Make%20your%20first%20app.md). Open Ubuntu in the Nero source folder. You don’t need to repeat the first example. The command below creates a new folder called **button-check** next to the source folder. If that name is already taken, replace it with an unused name in the command and the steps below.
2. Run the check. It saves pictures instead of opening a window.

```sh
python3 -I -B tests/bridge/check_channel.py --evidence ../button-check
```

3. Open **button-check → pictures**. Compare `menu-001-launch.png` with `menu-002-cross.png`. The first shows a white bar and an arrow next to **Settings**. **Cross** opens it. Look for **Editing / Background** and two arrows around **Charcoal**.
4. Compare `menu-003-right.png` with `passage-001-launch.png`. **Right** changed the background to **Lagoon**. The new launch should still have the blue-green background. In `menu-006-cross.png`, the counter should show **1**.
5. Go up one level from **pictures** to the output folder, normally **button-check**. Open `summary.json` in a text editor. The **victory** entry for each map gives its final picture. The check pauses, resumes and collects three stars on each map. In the same folder, `timeline.json` pairs every button with the next picture.

**To stop:** press **Ctrl+C** in Ubuntu. The app uses one press at a time and releases each button. To try again, use a different output folder. If the check stops before the first picture, follow [When something goes wrong](When%20something%20goes%20wrong.md).

## Pictures work but the background won’t change

Live pictures come straight from the app. They don’t need Remote Play or a folder on the device. The app still needs its settings folder to save a new background. If it can’t save your choice, the old color stays on screen.

The check above tests this on purpose. In **button-check → logs → no-folder.log**, you should see `settings_unavailable` and `settings_write_error`. Open **button-check → no-folder**. Compare `menu.png` with `cross.png` to see Settings open. In `right.png`, look for **Not saved / Old color restored**. **Cross** tries to save again. **Circle** returns to the menu. This check uses a temporary folder and won’t change your own settings. If you see these messages in **menu.log** instead, check that your user account can write to its data folder, then run the check again with a new output folder.

## Check the full-size picture on your PC

This optional PC check uses a tagged OpenGL test program, not the native demo binary. It tests your PC, not a connection to the console. You need Ubuntu with a C compiler, `pkg-config`, the SDL2 and OpenGL development files, and Mesa software rendering.

1. Open Ubuntu in the Nero source folder. Pick an unused name for the output folder. The example uses `display-check`.
2. Run these lines in order. Stop if any line fails.

```sh
mkdir ../display-check
cc -std=c11 -O2 native/nero.c tests/native/test_g19.c -o ../display-check/check-gl $(pkg-config --cflags --libs sdl2 gl)
(cd ../display-check && SDL_VIDEODRIVER=offscreen LIBGL_ALWAYS_SOFTWARE=1 ./check-gl)
```

3. Look for four **PASS** lines. The `display-check` folder contains four 1920 × 1080 pictures: `menu.ppm`, `settings.ppm`, `lagoon.ppm` and `counter.ppm`. The check compares every pixel, including the numbers along the bottom.

If you see **GL setup** or a missing library, use the regular button check above instead. That checks the smaller pictures only. Use a fresh folder for each attempt.

## Check which build made two pictures

The full-size Star Trail demo draws a small black and white strip near the lower right. It shows which version drew the picture and the picture number. You do not need Remote Play to read it.

1. Finish the PC check above. Stay in the Nero source folder in Ubuntu.
2. Run this command with the two pictures in the order you captured them:

```sh
python3 -IB cli/nero.py read-display --build 746573742d676c31 ../display-check/menu.ppm ../display-check/settings.ppm
```

3. Look for `frame_id` **1** followed by **3**. This example uses the PC test build. `authenticated: false` is normal. A picture can come from a recording. It cannot confirm the console, prove a live connection or let you send buttons.

Only use this command for a build that draws the test strip. The native SDL demo does not draw it. For other images use `compare-display` below. For a compatible tagged test build, use its 16-character ID. Choose two full pictures from the same run. Save each as a plain binary PPM file (P6, 255, no comments), 16:9 from 960 × 540 to 3840 × 2160. Remove any borders around the video, not parts of the picture.

If the strip is unclear, hide any overlays and capture again. If the number did not advance, check the order and take two new pictures a second apart.

## Compare two pictures from any app

You do not need the strip for this check. Use the two pictures from the PC check above, or your own local P6 pictures of the same size. Choose 16:9 pictures between 480 and 3840 pixels wide.

1. In the Nero source folder in Ubuntu, run:

```sh
python3 -IB cli/nero.py compare-display ../display-check/menu.ppm ../display-check/settings.ppm
```

2. Check `changed_pixels`. The menu and settings example should give a number above zero. Zero means the files show the same pixels. It does not mean the app froze.
3. Read `signals` in picture order. `dim` and `bright` describe dark and light scenes with some variation. `detail` is in between. `flat` means nearly one color. It does not prove the cable is unplugged.

If you expected a change, check the input source and save two fresh pictures at the same resolution. The check does not identify the app, prove a live connection or send buttons.

## Try both sticks, triggers and a button combination

1. In the same Ubuntu window, run this separate check from the Nero source folder. Pick a new output folder if **pad-check** already exists.

```sh
python3 -IB tests/bridge/check_pad.py --evidence ../pad-check
```

2. Look for `PASS host pad`. In **pad-check**, compare `menu.png` with `settings.png`. Holding **Cross** and **L1** together opens Settings once. The right stick switches to Lagoon in `lagoon.png`. The left stick switches back to Charcoal in `left.png`.
3. Open `trigger.png` and `neutral.png`. **R2** changes the background to Lagoon and **L2** restores Charcoal. Open `pad.json` for the exact inputs and observed frames.

The computer demo reads one action per press. Other apps can read every held button and axis together. Push a stick at least 40 percent or squeeze a trigger halfway for a menu change. The hold ends on the first app tick after the requested time. No controller input goes to the desktop or console menu.

If the check stops, first run the button check above. If that works, make sure the program and tests came from the same preview. Restart with a fresh folder. Don’t resend a press based on an old picture.

## Read recent app events

The native demo keeps its most recent 48 events. A connected development host can ask for a small batch starting at `cursor` 0. Use the **returned cursor** for the next batch until no events remain. A full page can end before the last event. Older entries drop out as new ones arrive, so keep a separate private record if you need the whole run. Start again at 0 after an app restart. Event messages confirm what the app reported, not what the screen showed.

## Check a PS5 screenshot from a saved file

A **PS5 screen** picture includes system dialogs. An **app frame** shows only what the app drew. A screen picture cannot verify the running build, player number or a crash. Never share a picture that shows personal information.

To inspect a screenshot you already exported from the PS5, use a checkout with Python and Pillow installed. From its root, run `python3 -IB adapters/ps5/screenshot.py first.jpg --out first-preview.png`. For a second picture run `python3 -IB adapters/ps5/screenshot.py second.jpg --previous first.jpg --out change.png`. Choose a new output name each time. This is a local comparison, not a live connection.

The short reply reports a small preview, a crop around a change, or `unchanged` with no new image. It never sends the original in text. A change can be a clock or notification. Check the selected label before crediting an action. An unchanged picture alone does not mean a freeze.

Live capture requires a trusted connection to the PS5 gallery and one confirmed Create action. The host adapter waits for one new stable image and leaves it on the PS5. This is not a bundled controller or a desktop capture. If the service does not reply, the result is unknown. Do not reuse an old picture. If the format is unsupported, export a JPEG or PNG from your PS5.

Use `--full` only when you need the entire picture. Check the output for account names and notifications before sharing it.

---

[← Test a game](Test%20a%20game.md) · [Guide index](Start%20Here.md) · [Editor tools →](Editor%20tools.md)
