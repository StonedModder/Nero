---
title: Templates
tags: [nero]
---

# Pick a starting point

In PowerShell, from the folder where you installed **NeroTools**, choose an unused project name and one template. This example makes a menu:

```powershell
py -3 -IB NeroTools/cli/nero.py init Lantern --template menu
cd Lantern
py -3 -IB ../NeroTools/cli/nero.py build
py -3 -IB ../NeroTools/cli/nero.py test
cd ..
```

Open `Lantern/main.c` to change the example. Choose a different name for each new project. `test` only compiles. It does not execute assertions or generate a picture.

| `--template` | What the example does when run |
| --- | --- |
| `text` (default) | Prints a greeting. Start here to check the compiler. |
| `menu` | Reads text commands and saves the background choice in `background.txt`. |
| `graphics` | Writes a gradient to `frame.ppm`. |
| `2d` | Draws tiles in `frame.ppm`. |
| `networking` | Packs and reads a message locally. It opens no network connection. |
| `utility` | Keeps numbers in the range 0 to 255. |
| `tests` | Checks example results with C assertions. |

For an interactive menu, follow [Change something](Change%20something.md). [App sessions](App%20sessions.md) uses a disposable working folder, so don’t use it to keep files the app creates.

## Try a different menu design

Open Ubuntu in the source folder (**Nero-Preview** if extracted). You need the C compiler from [Make your first app](Make%20your%20first%20app.md). These examples draw pictures on the PC. They do not install anything on a console.

1. Build the example once. Run these commands in Ubuntu. Choose new output names if you already have files with these names.

```sh
cc -std=c11 native/nero.c templates/observatory.c -o ../observatory
../observatory sky down cross > ../orion.ppm
../observatory tide up > ../water.ppm
../observatory summit > ../peak.ppm
```

2. Open the pictures in the parent folder with an image viewer that supports PPM. In **Sky Atlas**, **Orion** should be selected and its note should read **Three bright stars in a row**. **Tide Log** should highlight **Slack water**. **Summit** starts on **Saddle**.
3. Try adding `circle` after `cross` and before `>` in the first picture command. Use a fresh filename. The note changes back to a hint. Each command starts at the first item. `up` and `down` wrap around the list.

If you get an empty picture, check the spelling of the theme and the buttons. Only use the lowercase words shown above. If the build fails, check that the folder contains `templates/observatory.c` and `native/nero.h`.

**To make it yours:** edit a copy of the example. Use up to 11 characters per title or item and 30 per hint. Stick to English letters, numbers, spaces, periods, dashes and slashes. Keep each label nonempty. Rebuild after editing. The menu needs three items. A white bar and arrow show the selection without relying on color. Leave `still` at 1 for a fixed scene. In Star Trail, `reduce_motion` stops decorative movement. `NeroEvents` can notify an app of selections, errors and pickups. Setting `muted` to 1 turns off those notifications without disabling buttons. No sound recordings are included.

---

[← Make your first app](Make%20your%20first%20app.md) · [Guide index](Start%20Here.md) · [Change something →](Change%20something.md)
