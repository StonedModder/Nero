---
title: When something goes wrong
tags: [nero, troubleshooting]
---
# When something goes wrong

Find the symptom below. Start with the first error you see. This preview runs on your computer only.

## Setup fails or a file is missing

1. In File Explorer, open the Nero source folder, not the notes folder. Look for **cli**, **native** and **tests**.
2. Follow [[Set up Nero]] from that folder. If Python or Zig is missing, install the missing tool and reopen PowerShell.
3. Look for **PC host ready** and a compiler version. `native PS5 unsupported` does not mean the computer setup failed.

## The compiler stops or SDL2 is missing

1. For a Windows menu project, read the first error mentioning `main.c`. Check the indicated line against your last edit, correct it and save the file.
2. Repeat the build and test in [[Make your first app]]. Expect **Built PC artifact** and **Compile check passed**. A compile check does not open a window.
3. For the picture test, use Ubuntu WSL instead of PowerShell. Check that Ubuntu has Python 3.12, a C compiler, `pkg-config` and the SDL2 development files. Installing them only in Windows is not enough.

## Pictures are old or the output folder already exists

1. Close the old picture. Check which output folder you used in the last test.
2. For the example in [[Make your first app]], use `../second-run` if `../first-run` already exists. For the counter exercise, start with a new practice folder as described in [[Find and fix a problem]]. Keep the old pictures for comparison.
3. For **App pictures** and **Test a game**, use `../button-check-2` in place of `../button-check` if the first folder exists. Choose a different unused name if needed.
4. Wait for the test to finish. For **Make your first app** and the counter exercise, open **screenshots** inside the new folder, such as `first-run/screenshots` or `right-count/screenshots`. For **App pictures** and **Test a game**, open **pictures** instead: `button-check/pictures` or `button-check-2/pictures`.
5. Check `menu-001-launch.png` for the menu and `menu-006-cross.png` for the counter.

## The PC test stops with `stale_frame` or `capture_clock_timeout`

1. Keep the last picture and the **logs** folder. Do not send the last button press again. It may already have worked.
2. If Ubuntu adjusted its clock, the PC picture test can wait briefly for the next picture. If it stops, let the clock settle, then start a new test in an unused folder. For example, use `../second-run` instead of `../first-run` in [[Make your first app]].
3. Check the new menu and counter pictures. If the test stops again, keep the error and the time it happened. An old picture alone cannot tell you whether the PS5 is connected.

## The tool says no_adapter or unpaired

1. In the editor that started the app, ask for Nero’s **doctor** check. A separate command window checks a different copy of Nero.
2. If you see `no_adapter` or `"adapter_bound":false`, this copy has no app connection. It did not ask the PS5 to pair. Older previews could say `unpaired` here. Leave console settings alone. Follow [[Check a connection]] to select the running example.
3. If you see `unpaired` with `"adapter_bound":true`, check the selected app session in the program that launched it. Do not retry buttons until you can see a fresh picture.
4. For the PC example, follow [[Make your first app]]. It does not need a console.

## The screen is blank or looks frozen

1. Check which test you started. The Windows compile check does not display the menu. The Ubuntu picture test saves separate pictures rather than a live view.
2. Wait for the test to finish. Use **screenshots** for **Make your first app** and the counter exercise (`first-run/screenshots` or `right-count/screenshots`). Use **pictures** for **App pictures** and **Test a game** (`button-check/pictures`). If the folder already exists, use `../button-check-2` for the new run and open `button-check-2/pictures`.
3. Open `menu-001-launch.png`, then `menu-002-cross.png` in that folder. Expect the menu first and Settings second.
4. If the pictures are missing or blank, check the first error in Ubuntu. Resolve any missing tools, then repeat the test with a fresh output folder. If the same problem returns, keep the error and both pictures if available.

## Button presses seem to do nothing

1. Check whether you are looking at a saved PNG. A picture cannot receive button presses. The computer test supplies its own input.
2. Open `menu-002-cross.png` and then `menu-003-right.png` from the same run. Expect Settings, then the Lagoon background.
3. If nothing changes, check that the test finished and that both pictures came from the new output folder. If the test failed, keep the first error and the last picture it saved.

Next: [[Find and fix a problem]] · [[Start Here]]
