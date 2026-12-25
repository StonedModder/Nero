![Nero — Visual tools for PS5 homebrew](docs/assets/nero.png)

# Nero

**Build a homebrew app, press a button and see what changed.** Nero puts the picture before and after each action next to the build that produced it. You can tell whether a menu moved, a setting stuck or a counter jumped twice.

Nero is a spiritual sibling to ChatGPT Skydive, built independently for PS5 homebrew development. It is not affiliated with OpenAI or Sony.

[Start here](docs/Nero/Start%20Here.md) · [Windows setup](docs/Nero/Set%20up%20Nero.md) · [Command reference](docs/Nero/Reference.md) · [Troubleshooting](docs/Nero/When%20something%20goes%20wrong.md)

## Get the source

```sh
git clone https://github.com/StonedModder/Nero.git
cd Nero
```

You can also choose **Code → Download ZIP** on GitHub. Extract it before running commands. The examples call this top folder the *source folder*. Keep the `cli`, `demo`, `native` and `tests` folders together.

## See it work without a console

In **Star Trail**, one press should add one point. The walkthrough builds a temporary copy with a drawing mistake, catches it in a picture, rebuilds the corrected copy and plays through two maps. Your source files stay untouched.

![Star Trail on PC: one press shows 2 in the faulty build and 1 after the correction](docs/Nero/media/counter.png)

From the full checkout in **Ubuntu or Ubuntu on WSL**, use Python 3.12+, a C compiler, `pkg-config` and the SDL2 development files. Choose a new output folder next to the checkout.

```sh
python3 -IB cli/nero.py run --host-demo --evidence ../counter-check
```

Open `../counter-check/report.json`. Compare `before/screenshots/menu-006-cross.png` with `after/screenshots/menu-006-cross.png`. No window opens. [Follow the exercise by hand](docs/Nero/Find%20and%20fix%20a%20problem.md) or [try the maps](docs/Nero/Test%20a%20game.md).

## Choose your next step

| Goal | Guide |
| --- | --- |
| Create a C project on Windows with Python and Zig | [First app](docs/Nero/Make%20your%20first%20app.md) · [Seven starter projects](docs/Nero/Templates.md) |
| Run your own trusted build and stop it safely | [App sessions](docs/Nero/App%20sessions.md) |
| Compare frames, review inputs or use an editor | [Pictures and controls](docs/Nero/App%20pictures.md) · [Editor tools](docs/Nero/Editor%20tools.md) |
| Build the native demo with your local SDK | [Offline builds and export checks](docs/Nero/Native%20builds.md) |
| Check a console without starting a service | [Connection checks](docs/Nero/Check%20a%20connection.md) |

**Development preview.** The PC demo is the reproducible example. A native build or a staged folder does not confirm installation, a live PS5 picture or player-one input. Console features require a compatible development setup. For diagnostics use `device status` or `device connect --no-auto-ftp`. Without that flag, `connect` may download and start an FTP server. Read [Connect safely](docs/Nero/Connect%20safely.md) first.

## Inside the project

`cli/` and `host/` manage projects. `native/`, `templates/` and `demo/` contain the C examples. `adapters/`, `integration/` and `security/` handle pictures, input and sessions. `mcp/` connects editors. The [wiki](docs/Nero/Start%20Here.md) travels with the source; open `docs/Nero` in Obsidian for the visual map.

[Architecture](docs/ARCHITECTURE.md) · [Editor integration](docs/CLIENTS.md) · [Local checks](docs/TESTING.md) · [Security](docs/SECURITY.md) · [Source notes](docs/RESEARCH.md)
