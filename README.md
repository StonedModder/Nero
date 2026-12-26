![Nero — Visual tools for PS5 homebrew](docs/assets/nero.png)

# Nero

Nero is a development toolkit for **PS5 homebrew apps and games**. Start a C project, build it on your PC and check how your app responds to input. You can work from the command line or connect a compatible editor.

[User guide](docs/Nero/Start%20Here.md) · [Command reference](docs/Nero/Reference.md) · [Troubleshooting](docs/Nero/When%20something%20goes%20wrong.md)

## Visual testing

Press **Down** once in a menu. Did the highlight move one row, skip an item or stay where it was?

For apps that support Nero, compare screenshots taken before and after an action with the inputs recorded in the app’s log. That helps you tell a missed button press from a screen that didn’t update. After a fix, repeat the same steps to check the result.

Already have screenshots? [Compare saved images on your PC](docs/Nero/App%20pictures.md) without connecting a console.

## Try a live PC session

[Open the sound menu walkthrough](docs/Nero/Live%20project.md) to watch a running C app, record a test and compare two builds. Bring your own C or C++ project with a [small app hook](docs/Nero/App%20hook.md). Nero reads the frames your app provides, not your desktop.

## Build your first project

You can start on Windows with **Python 3.12 or newer** and **Zig**. You don’t need a console or a PS5 SDK for this step.

[Download the source](https://github.com/StonedModder/Nero/archive/refs/heads/main.zip) and extract it, or clone the repository with Git. Open PowerShell in the folder containing `cli`. Install the tools in a new `NeroTools` folder:

```powershell
py -3 cli/nero.py install NeroTools
py -3 NeroTools/cli/nero.py setup
py -3 NeroTools/cli/nero.py doctor
```

Look for `PC host ready`. The `native PS5 unsupported` message is normal for the PC tools. Choose an unused project name, then build it:

```powershell
py -3 NeroTools/cli/nero.py init my-app --template menu
cd my-app
py -3 ../NeroTools/cli/nero.py build
py -3 ../NeroTools/cli/nero.py test
```

Expect `Compile check passed`. This checks compilation without running the app. Edit `main.c` and rebuild, or follow [Run your app](docs/Nero/App%20sessions.md) to start, restart and stop your PC build.

## Guides

| Task | Where to start |
| --- | --- |
| Set up your tools or choose a project template | [Windows setup](docs/Nero/Set%20up%20Nero.md) · [Project templates](docs/Nero/Templates.md) |
| Make a change and check the result | [Edit and rebuild](docs/Nero/Change%20something.md) · [Visual debugging on Ubuntu or WSL](docs/Nero/Find%20and%20fix%20a%20problem.md) |
| Work from your editor | [Editor setup and available tools](docs/Nero/Editor%20tools.md) |
| Prepare for PS5 development | [Native builds](docs/Nero/Native%20builds.md) · [Console connections](docs/Nero/Check%20a%20connection.md) |
| Work on Nero itself | [Architecture](docs/ARCHITECTURE.md) · [Local tests](docs/TESTING.md) · [Security](docs/SECURITY.md) |

## PS5 support

Console features are experimental. Live screenshots and input require a compatible development setup and an app that supports them. The native build command currently builds the bundled example with your own SDK. It does not convert a PC project into a PS5 app.

Read [Connect safely](docs/Nero/Connect%20safely.md) before using `device connect`. By default, it may download and start an FTP server. Use `device connect --no-auto-ftp` for a read-only check.

---

Nero is an independent project in the spirit of ChatGPT Skydive, built for the homebrew community. It is not affiliated with OpenAI or Sony.
