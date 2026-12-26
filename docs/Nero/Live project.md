---
title: Live project
tags: [nero]
---

# Watch and test your own app

Use a trusted project. A PC session compiles and runs local code under your account. The temporary build folder keeps generated files separate; it is **not a sandbox**. Read the source, build scripts, inputs and test before you approve them. Do not let an editor choose its own approval or run an untrusted project.

## See a menu change

Use the full checkout or extracted preview. Start at the folder containing `cli` and `examples`. Use Python 3.12 or newer, Zig on Windows or `cc` on Linux. The panel needs Python’s Tk support and a graphical desktop. For Windows, replace `python3` with `py -3`.

```sh
python3 -IB cli/nero.py session plan examples/sound-menu
```

Check that the plan lists the two C files, header and accent color file. Review the compiler and arguments. Copy the long `approval` value into `DIGEST` below. This value identifies reviewed inputs and commands. It is not the hash of the compiled program. A changed input requires a new plan.

```sh
python3 -IB cli/nero.py session panel examples/sound-menu --approve DIGEST
```

1. **Watch** shows the moving background and highlighted Audio row. No buttons go to the app. Press **F11** to expand or shrink the window.
2. Choose **Guide**. Click Music or pick it in the list. An outline marks the target without altering the captured picture. Clicking also shows the file and line supplied by the app. That location is a hint, not permission to change code.
3. Choose **Act**. Press **Down** once. Wait for both the pixel check and the app to say Music. The app delays the change deliberately. Tap **Take over** or press **Escape** to discard pending input. If Nero has already started sending a tap, takeover waits for that write to finish. It cannot undo a delivered tap. The PC hook has no sustained holds or system controller access.
4. Type `Voice` to select a new target. `stop` pauses input. Other notes stay local. To continue, return to **Live**, wait for a newer frame and explicitly select a mode. **Stop session** closes this instance. A failed read is not evidence of a console crash.
5. Select an older frame to inspect it. History is limited by both frame count and memory. Faster reads may catch shorter events but increase CPU use. **Remember pace** stores just the interval for this project in `.nero-companion` in your home folder. Delete the matching settings file to reset it. No authorization is saved.
6. Record up to 64 steps in one session. Saved tests use UTF-8. Both `check` and `compare` accept up to 64 steps and 256 KiB per test file. If a file is too large, shorten the control names or split the test into shorter runs. Wait for each target to appear before pressing again. If the app received a tap but missed the target, take over and save the failing sequence. Taking over or saving cancels unsent taps and leaves them out of the recording. If a read is still in progress, wait for it to finish and save again. **Save expected steps** writes a new JSON file you choose. Review the test before running it. Expected results come from your selected target, not whatever the app happened to show. Use a new filename; existing files are not replaced.

## Repeat it without the panel

```sh
python3 -IB cli/nero.py session watch examples/sound-menu --approve DIGEST --frames 4
python3 -IB cli/nero.py session check examples/sound-menu examples/sound-menu/down.json --approve DIGEST --act
```

The second command starts a fresh app and waits for Audio, taps Down once, then waits for Music. Look for `result.ok` and `focus`. Add `--evidence ../menu-run` to `session check` to save the initial and final pictures as `start.png` and `end.png`, plus `report.json` with the PC build, run, actions and verdict. Choose a new folder outside your checkout. An interrupted check can leave partial files; without a report, do not assume a pass. Keep project images private.

An unrelated animation is not a pass. A conflicting stable target fails the step; unchanged focus waits only up to the read limit. Recheck the initial state, region and highlight color before adjusting `--pace`. A check expects a **change** of focus. It is not a test of actions that keep focus in place.

## Reproduce and fix a skipped row

Make a separate working copy of `examples/sound-menu` called `broken`. In `broken/menu.c` change `focus + 1` to `focus + 2` on the Down line. Review its new plan. Run the same `down.json` with `broken` as the project. You should see Voice instead of Music and a failed first step. To compare both folders, run:

```sh
python3 -IB cli/nero.py session compare broken examples/sound-menu examples/sound-menu/down.json --before-sha BROKEN_DIGEST --after-sha DIGEST --act
```

Look for `changed_to_pass` and compare the two build IDs. A `true` result means the first build landed on the wrong row and a different build passed the whole test. Nero checks the same step in both runs. Later steps may lead back to the row where the first run failed.

The highlight alone can identify the selected row. If the app also names a row, it must match the picture. A disagreement or timeout does not count as a confirmed repair.

To repair the copy, preview the change first:

```sh
python3 -IB cli/nero.py session edit broken menu.c "return (focus + 2) % 3;" "return (focus + 1) % 3;"
```

Check that the diff changes only the Down line. If it looks wrong, stop here. Otherwise, paste the edit approval from that preview in place of EDIT_DIGEST:

```sh
python3 -IB cli/nero.py session edit broken menu.c "return (focus + 2) % 3;" "return (focus + 1) % 3;" --accept EDIT_DIGEST
```

Review `session plan broken` again. Repeat `session check` with the new plan approval. Down should now select Music. To undo the edit, swap the two quoted expressions, review the reverse diff and approve it separately. If the source changed or more than one line matches, inspect the file and start a fresh preview with a longer, unique expression. The separate `restore` command restores a managed build artifact, not source.

## Use an editor

For a trusted local MCP client, set the program to your Python executable and the arguments to `-IB`, the absolute path of `cli/nero.py`, `session`, `editor`, your absolute project path, `--approve` and the reviewed plan digest. The app starts when the server starts. Call `observe` for a summary, `crop` with `seq`, `x`, `y`, `width` and `height` for a selected PNG, `timeline` for timings or `pause` to stop input. There is no remote grant, build edit or tap command. Only connect a client you trust with the content of requested images and file labels. The client may forward them to its own provider.

See [App hook](App%20hook.md) to use your project and [Reference](Reference.md) for all options.

[Start Here](Start%20Here.md)
