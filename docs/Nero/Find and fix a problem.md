---
title: Find and fix a problem
tags: [nero]
---

# Find and fix a wrong counter

Make the demo display the wrong number, let the picture test catch it, then fix it. This is the computer-only example from [Make your first app](Make%20your%20first%20app.md).

> [!important] Work on a disposable copy
> Never edit your original source folder. The test needs Ubuntu in Windows Subsystem for Linux (WSL), Python 3.12, a C compiler, `pkg-config` and the SDL2 development files installed in Ubuntu.

## Let Nero do the exercise

1. Open the source folder (**Nero-Preview** if extracted) in File Explorer. Type `wsl -d Ubuntu` in the address bar and press **Enter**. Use the Ubuntu tools listed above. You do not need to open or edit a source file.
2. Run this command in Ubuntu. It builds a temporary copy of Star Trail with a wrong counter, checks the picture, restores the correct line and rebuilds. It never changes your original files or contacts a console.

```sh
python3 -IB cli/nero.py run --host-demo --evidence ../counter-check
```

3. Open **counter-check** next to **Nero-Preview**. Compare **before → screenshots → menu-006-cross.png** with the same file under **after**. One press should show **2** before the fix and **1** after. The extra one was only in the number drawn on screen.
4. Open **report.json**. Look for `"physical": false` and two entries under `games`. The two victory pictures are in **after → screenshots**. **expected-failure.txt** is the record of the wrong number, not a new error.

No window opens. If **counter-check** already exists, pick another new folder like `../counter-check-2`. If the command stops, check **error.txt** if present and the Ubuntu tools in [Make your first app](Make%20your%20first%20app.md). Keep the folder so you can compare results. Next: [Test a game](Test%20a%20game.md).

## Try it by hand instead

### Make a safe copy

1. In File Explorer, find the Nero source folder containing **native** and **tests**. Select the whole source folder and press **Ctrl+C**.
2. Create a new, empty folder named **Counter practice** outside the source folder. Open it and press **Ctrl+V**. Rename the pasted folder **Nero-copy**.
3. Open **Nero-copy**. Check that it contains `native/nero.c` and `tests/integration/check_loop.py`. Type `wsl -d Ubuntu` in the File Explorer address bar and press **Enter**. Keep this terminal open for both tests.

## Make the picture test fail

1. In File Explorer, open **Counter practice → Nero-copy → native → nero.c** in a text editor. Check the path before editing.
2. Find this exact line:

   ```c
   number(p, 260, 116, 5, a->counter, WHITE);
   ```

3. Replace only that line with the following. Press **Ctrl+S** to save.

   ```c
   number(p, 260, 116, 5, a->counter + 1u, WHITE);
   ```

4. In Ubuntu, run the picture test from **Nero-copy**:

   ```sh
   python3 -I -B tests/integration/check_loop.py --evidence ../wrong-count
   ```

5. Look for `Counter should show 1` in the failure message. In File Explorer, open **Counter practice → wrong-count → screenshots → menu-006-cross.png**. The counter should show **2** instead of **1**. The extra `+ 1u` changes the number drawn on screen.

## Fix it and check again

1. In the same copy of `native/nero.c`, replace the changed line with the original line below. Press **Ctrl+S**.

   ```c
   number(p, 260, 116, 5, a->counter, WHITE);
   ```

2. In the same Ubuntu terminal, run the test again with a new output folder:

   ```sh
   python3 -I -B tests/integration/check_loop.py --evidence ../right-count
   ```

3. Expect the test to finish without the counter error. Open **Counter practice → right-count → screenshots → menu-006-cross.png**. Check that the counter now shows **1**.

![One press shows 2 before the fix and 1 after it in the computer demo](media/counter.png)

*Host picture comparison: the wrong-count picture shows 2; the right-count picture shows 1 after the same button press. Compare the counter, not the background.*

## If the result is different

1. If the original line is missing, stop. Check that you opened `native/nero.c` in the new source copy, not a menu project or the original source.
2. If either output folder already exists, leave it alone. Start again in a new, empty practice folder so the two runs cannot reuse old pictures.
3. If the automatic exercise stops before checking the counter, open `error.txt` in the new **counter-check** folder next to **Nero-Preview**. If you see `No module named 'integration.pad'`, extract the corrected preview into a new folder. Run the command above from the new **Nero-Preview** folder. The controller file comes with Nero. You do not need to install a Python package.
4. For another error, follow [When something goes wrong](When%20something%20goes%20wrong.md).

---

[← App sessions](App%20sessions.md) · [Guide index](Start%20Here.md) · [Test a game →](Test%20a%20game.md)
