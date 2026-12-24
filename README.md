# Nero · private development preview

Build a small C project on Windows. Follow **Star Trail** on your PC as Nero reads each picture, presses one button and checks the next picture. The game draws its own images. No camera, capture card or cloud service is required.

**[Open the offline guide](docs/Nero/Start%20Here.md)** · [Check the first app](docs/Nero/Make%20your%20first%20app.md) · [Fix a counter](docs/Nero/Find%20and%20fix%20a%20problem.md)

## See the debugging loop

From the extracted source folder in Ubuntu or WSL, with Python 3.12+, a C compiler, `pkg-config` and SDL2 development files:

```sh
python3 -IB cli/nero.py run --host-demo --evidence ../counter-check
```

Open `../counter-check/report.json`. Compare `before/screenshots/menu-006-cross.png` with the same picture under `after`. The disposable example first draws 2 for a count of 1, then restores the display code, recompiles and verifies 1. The second run also checks both Star Trail maps. This is an offscreen PC test, not an automatic repair of arbitrary code or a PS5 session. Use a new output name for each run.

## Try it

In PowerShell, from the extracted source folder with Python 3.12+ and Zig:

```powershell
py -3 cli/nero.py install NeroTools
py -3 NeroTools/cli/nero.py setup
py -3 NeroTools/cli/nero.py doctor
py -3 NeroTools/cli/nero.py init first-menu --template menu
cd first-menu
py -3 ../NeroTools/cli/nero.py build
py -3 ../NeroTools/cli/nero.py test
cd ..
```

This checks a PC project, not a PS5 deployment. For the separate graphical demo in Ubuntu with Python 3.12, a C compiler, pkg-config and SDL2 development files:

```sh
python3 -I -B tests/bridge/check_channel.py --evidence ../button-check
```

Open `button-check/pictures`. [Read the screenshots](docs/Nero/App%20pictures.md) or [follow both maps](docs/Nero/Test%20a%20game.md). Remove the local installation from the original folder with `py -3 cli/nero.py uninstall NeroTools`. Your project stays in place.

```text
Windows CLI → local project builder → PC artifact
Editor → local stdio tools → shared operations → paired app provider (not connected)
PC picture test → shared operations → private pipes → Star Trail → image + state
```

[Architecture](docs/ARCHITECTURE.md) · [Clients](docs/CLIENTS.md) · [Safety](docs/SECURITY.md) · [Tests](docs/TESTING.md) · [References](docs/RESEARCH.md)

## Check one PS5

Open Command Prompt in this folder. Run `py -3 -IB cli/nero.py device status -`, type the console’s local IPv4 address and press Enter. The same command works with `NeroTools/cli/nero.py` after installation. `ready` and `standby` report the console’s response, not a paired session or a running app. [Read the results](docs/Nero/Check%20a%20connection.md). For a separate native cross-build in Ubuntu, see [Reference](docs/Nero/Reference.md).

## Limits

This is not a release candidate. The Windows menu template and graphical test are separate. The console build was cross-compiled, not installed or tested on a PS5. No console launcher, pairing credentials, SDK, private logs or raw captures are distributed. No other title or client is certified. Nero is independent and is not endorsed by Sony. Private use only; no redistribution license granted.
