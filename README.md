![Nero — Visual tools for PS5 homebrew](docs/assets/nero.png)

# Nero

Nero helps you test a native homebrew app by checking what it **draws** after each input. Its sample game, **Star Trail**, can report the correct score internally while showing the wrong number on screen. The included walkthrough catches that mistake in the rendered picture.

[Start here](docs/Nero/Start%20Here.md) · [Build a menu](docs/Nero/Make%20your%20first%20app.md) · [Check a connection](docs/Nero/Check%20a%20connection.md) · [Test a game](docs/Nero/Test%20a%20game.md)

> **Private development preview.** Run the full visual example on your PC. PS5 helpers include directed connection checks, automatic official ftpsrv recovery, ShadowMount launch evidence and exact-title app stop. Console deployment, player-one control and live app-frame capture remain under development.

## See a bug and its fix

Use Ubuntu or WSL with Python 3.12+, a C compiler, `pkg-config` and the SDL2 development headers. On WSL, keep the checkout in your Linux home directory. From the repository root:

```sh
python3 -IB cli/nero.py run --host-demo --evidence ../counter-check
```

Nero builds a disposable copy, draws **2** for a count of **1**, catches the mismatch, restores the display code and rebuilds. The second run checks both Star Trail maps. No console, capture card or cloud account is needed.

Open `../counter-check/report.json` and compare `before/screenshots/menu-006-cross.png` with its counterpart under `after/`. Use a new output directory for each run. [Walk through the counter test](docs/Nero/Find%20and%20fix%20a%20problem.md).

## Start a Windows project

With Python 3.12+ and Zig on your PATH, open PowerShell in the source folder:

```powershell
py -3 -IB cli/nero.py install NeroTools
py -3 -IB NeroTools/cli/nero.py setup
py -3 -IB NeroTools/cli/nero.py doctor
py -3 -IB NeroTools/cli/nero.py init first-menu --template menu
cd first-menu
py -3 -IB ../NeroTools/cli/nero.py build
py -3 -IB ../NeroTools/cli/nero.py test
cd ..
```

This builds a separate PC menu project. To remove the tools without removing the project, run `py -3 -IB cli/nero.py uninstall NeroTools` from the same source version.

## Check one PS5

```powershell
py -3 -IB cli/nero.py device connect -
```

Enter your console’s private IPv4 address on the next line. Nero checks only that address. For a saved console, replace `-` with `--profile living-room`. Use `device status -` instead for discovery alone.

| Result | What it establishes |
| --- | --- |
| `status: ready` or `standby` | The console answered discovery. |
| `ftp.greeting: ready` | The service on `ftp.port` sent a complete FTP greeting. Nero tries 2121 first, then 2120 if needed. |
| `app.connect: accepted` | A socket opened. The app’s identity and progress are still unknown. |
| `screen: unknown` | No live picture was checked. Silence alone cannot confirm a crash. |

When no FTP greeting is found, `device connect` fetches the latest stable official `ftpsrv-ps5.elf` from `ps5-payload-dev/ftpsrv`, verifies its SHA-256 digest, and sends it to the console loader on TCP 9021. Add `--no-auto-ftp` for a read-only service check. `py -3 -IB cli/nero.py device ftpsrv-version` only reports the latest release tag. [Troubleshoot service replies](docs/Nero/Check%20a%20connection.md#check-ps5-services-separately).

## Check or stop a running PS5 app

With ShadowMount Plus running and the app-control payload loaded, use the exact nine-character title ID:

```powershell
py -3 -IB cli/nero.py device app status --profile living-room
py -3 -IB cli/nero.py device app verify-launch PPSA12849 --profile living-room
py -3 -IB cli/nero.py device app kill PPSA12849 --profile living-room
```

`verify-launch` reads ShadowMount's `[GAME] started:` lifecycle line and confirms the running title through the app-control payload. `kill` refuses a different or unknown title, sends the stop request, then checks that the title is gone before reporting `closed`. Build `nero-appctl.elf` with `bash scripts/build_appctl.sh` (sets `PS5_PAYLOAD_SDK`) and place it at `%USERPROFILE%\.nero-devices\nero-appctl.elf` (or set `NERO_APPCTL_ELF`). `device app load` sends the cached payload through the loader when needed.

## Inspect an exported screenshot

From the full checkout with Pillow installed, use a photo you exported from the PS5 and a new output filename:

```sh
python3 -IB adapters/ps5/screenshot.py ../capture.jpg --out ../preview.png
```

Add `--previous ../earlier.jpg` to compare a pair. Nero can skip the preview when nothing changed. A changed image alone does not prove a button moved the selection. [How to read app pictures](docs/Nero/App%20pictures.md).

## Explore the source

| Directory | Purpose |
| --- | --- |
| `cli/`, `host/`, `templates/` | Project setup, builds and the PC walkthrough |
| `native/`, `demo/` | Star Trail game logic and front ends |
| `adapters/`, `integration/`, `security/` | Device checks, pictures, input and session boundaries |
| `mcp/`, `contracts/` | Editor tools and message formats |
| `tests/`, `docs/` | Reproducible checks and offline guides |

[Architecture](docs/ARCHITECTURE.md) · [Editor clients](docs/CLIENTS.md) · [Security](docs/SECURITY.md) · [Local checks](docs/TESTING.md) · [Research](docs/RESEARCH.md)

Nero is independent and is not affiliated with or endorsed by Sony. Private use only. No redistribution license is granted.
