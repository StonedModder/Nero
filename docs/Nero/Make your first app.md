---
title: Make your first app
tags: [nero]
---

# Make a menu and check the first screen

Start with a small request: “Make a menu with Settings and a counter. Remember the background I choose.”

> [!note] Development preview
> The menu template checks your Windows tools. The separate picture test runs the included graphical demo on your computer. Neither step installs an app on your PS5. The demo saves its own pictures, so you do not need a capture card.

## Build your first menu

1. If you already saw **PC host ready**, keep your existing **NeroTools** folder and skip setup. Otherwise, follow [Set up Nero](Set%20up%20Nero.md) through **PC host ready**. Open PowerShell in the Nero source folder, next to **NeroTools**. Use an unused project name.
2. Create the menu, build it and check that it compiles. Build turns your source files into an app.

```powershell
py -3 NeroTools/cli/nero.py init first-menu --template menu
cd first-menu
py -3 ../NeroTools/cli/nero.py build
py -3 ../NeroTools/cli/nero.py test
cd ..
```

3. Look for **Created first-menu (menu)**, **Built PC artifact** and **Compile check passed**. This check does not open a window. If the folder already exists, use a fresh name in both of the first two commands. Do not delete your old project.

## See the graphical example

1. For this optional check, use Ubuntu in Windows Subsystem for Linux with Python 3.12, a C compiler, `pkg-config` and the SDL2 development files. In File Explorer, open the original Nero source folder, not **first-menu**. Type `wsl -d Ubuntu` in the address bar and press **Enter**. Check that it contains **tests/integration**.
2. Run the example. It presses the buttons for you and saves a picture after each step.

```sh
python3 -I -B tests/integration/check_loop.py --evidence ../first-run
```

3. Open **first-run** next to the source folder. Under **screenshots**, view `menu-001-launch.png` for the starting menu. **Cross** opens Settings (`menu-002-cross.png`). **Right** switches the background to Lagoon (`menu-003-right.png`). Back on the menu, `menu-006-cross.png` should show a counter of **1**.
4. If the command reports that the folder exists, change `../first-run` to `../second-run` and try again. If it cannot find `sdl2`, check that the SDL2 development files are installed in Ubuntu, not just Windows.

---

[← Set up Nero](Set%20up%20Nero.md) · [Guide index](Start%20Here.md) · [Templates →](Templates.md)
