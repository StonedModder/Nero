---
title: Set up Nero
tags: [nero, windows]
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

To check whether one PS5 answers on your home network, see [[Check a connection]]. This is optional. It does not pair the app.

Next: [[Make your first app]]. **Keep NeroTools** until you finish the exercises.

## Remove the tools when finished

From the original Nero source folder, use the same copy that installed the tools:

```powershell
py -3 cli/nero.py uninstall NeroTools
```

Your **my-app** folder stays. If Nero reports changed files, save your edits elsewhere and compare the folder with the original before trying again. Do not delete a folder you do not recognize.

Next: [[Start Here]]
