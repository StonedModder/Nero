---
title: Set up Nero
tags: [nero]
---

# Check your Windows setup

This installs the PC build tools in one folder. They turn source files into an app. This check does not pair a console or run your project.

1. Open the Nero source folder in File Explorer. Type `powershell` in the address bar and press Enter. Check for Python 3.12 or newer and Zig:

```powershell
py -3 --version
zig version
```

2. If either command fails, install the missing tool and reopen PowerShell. Otherwise, choose a new folder name and use it in place of **NeroTools** if that name is already taken. Install the local copy and check it:

```powershell
py -3 cli/nero.py install NeroTools
py -3 NeroTools/cli/nero.py setup
py -3 NeroTools/cli/nero.py doctor
```

3. Look for **PC host ready** and a compiler version. **native PS5 unsupported** is expected here. It does not mean the PC check failed.
4. Try a new project. Use an unused name. The first build can take a few minutes.

```powershell
py -3 NeroTools/cli/nero.py init my-app
cd my-app
py -3 ../NeroTools/cli/nero.py build
py -3 ../NeroTools/cli/nero.py build
py -3 ../NeroTools/cli/nero.py test
cd ..
```

Look for **Built PC artifact**, **Verified cache hit**, then **Compile check passed**. The second build reuses the first one because you did not edit the file. If a build fails, read the first line mentioning **main.c**. Fix that line and try the build again. The `restore` command restores the last saved build, not your source edits.

## Check a fresh build

From the original Nero folder, run these commands. A clean build starts over instead of reusing the last file.

```powershell
cd my-app
py -3 ../NeroTools/cli/nero.py build --clean
py -3 ../NeroTools/cli/nero.py build --clean
cd ..
```

Both lines should say **Built PC artifact**. Compare the long codes at the end. They identify the contents of the files. They should match for this unchanged example on the same computer. If they differ, keep both lines and the version shown by **doctor**. A **Verified cache hit** means Nero reused the last file, so it does not count as a fresh build.

To check whether one PS5 answers on your home network, see [Check a connection](Check%20a%20connection.md). This is optional. It does not pair the app.

## Remove the tools when finished

Keep **NeroTools** until you finish the exercises. To remove it, close any running project and return to the original source folder. Use the **same version** of Nero that installed the tools. Substitute the folder name you chose at installation.

```powershell
py -3 -IB cli/nero.py uninstall NeroTools
```

Look for **Uninstalled PC host tools**. Your projects, editor settings and saved console profiles stay where they are. If you registered an editor, follow [Editor tools](Editor%20tools.md) to restore its settings separately.

If you see `Changed installation file` or `Unrecognized or incomplete installation`, stop and save your edits outside the installation folder. Compare it with a fresh copy of the same version. Check for missing or extra files, restore the original tool files only after backing up your work, then try again. Do not delete an unfamiliar folder. For an update, use a new source folder and run setup again.

## Ubuntu and WSL

Use your Linux home folder for a writable checkout. For the PC examples on Ubuntu 24.04, install the missing packages with `sudo apt install python3 build-essential pkg-config libsdl2-dev python3-pil`. Check `python3 --version`, `cc --version` and `pkg-config --modversion sdl2`. Linux uses `cc` instead of Zig. Use `python3` in place of `py -3` and forward slashes in paths. The graphical checks run without a window.

---

[← Choose a project folder](Choose%20a%20project%20folder.md) · [Guide index](Start%20Here.md) · [Make your first app →](Make%20your%20first%20app.md)
