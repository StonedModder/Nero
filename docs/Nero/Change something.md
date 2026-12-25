---
title: Change something
tags: [nero]
---

# Check an image change

Use this small practice image to check how Nero counts changes. Nothing connects to your PS5. You need Python 3.12 or newer and the Nero source folder.

1. Open that folder in File Explorer. Type `powershell` in the address bar and press Enter.
2. Copy this line into PowerShell. It creates two black dots, paints one red on a copy, then compares the two pictures.

```powershell
py -3 -B -c "from adapters.frames import Frame; a=Frame(1,'example','demo','2026-01-01T00:00:00Z',2,1,bytes(6)); b=a.annotated(0,0,1,1); print(a.compare(b)); print(a.blank())"
```

3. Look for `1` and then `True`. One dot changed. The original picture is still all black.
4. Change `a.compare(b)` to `a.compare(a)` and try again. You should see `0` because both pictures are identical. Close PowerShell to discard the example.

If you see `No module named 'adapters'`, open the folder containing **adapters**, not the **docs** folder. Try step 2 again.

## Edit your own menu

After [Make your first app](Make%20your%20first%20app.md), save a backup of `first-menu/main.c` outside the project. Change `"Settings"` to `"Options"` in the last `printf` line, save, then run `py -3 -IB ../NeroTools/cli/nero.py build` from **first-menu**. Look for a new build code. If compilation fails, undo the text edit. `restore` cannot undo source edits. To see the menu in a terminal, open PowerShell in **first-menu**, run `zig cc main.c -o menu.exe` and then `.\menu.exe`. The program waits for text. Type `up` and press Enter to see **Options**. Enter `cross`, `right`, `circle`, `down`, `cross` one at a time. The final line should show `counter=1`. Press Ctrl+C to stop. Reopen the program and enter `up` to check the saved background. Only run your own trusted code.

## Try the graphical demo instead

1. Follow [App pictures](App%20pictures.md). The test opens Settings and changes Charcoal to Lagoon. The example uses **Cross** and **Right**.
2. Compare `menu-002-cross.png` with `menu-003-right.png`. Check the color and name. View `passage-001-launch.png` to check what stayed after a restart.
3. Each test uses a disposable copy of the settings. Run it again with a new folder to start from Charcoal.

---

[← Templates](Templates.md) · [Guide index](Start%20Here.md) · [Protect an existing project →](Protect%20an%20existing%20project.md)
