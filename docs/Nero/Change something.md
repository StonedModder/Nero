---
title: Change something
tags: [nero, windows]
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

## Try the actual menu

1. Follow [[App pictures]]. Ask for this change: “Open Settings and change Charcoal to Lagoon.” The example uses **Cross** and **Right**.
2. Compare `menu-002-cross.png` with `menu-003-right.png`. Check the color and name. View `passage-001-launch.png` to check what stayed after a restart.
3. Each test uses a disposable copy of the settings. Run it again with a new folder to start from Charcoal.

Next: [[Find and fix a problem]] · [[Start Here]]
