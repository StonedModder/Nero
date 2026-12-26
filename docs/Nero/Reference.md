---
title: Reference
tags: [nero]
---

# Command reference

## Live PC projects

Use `session` with the [project walkthrough](Live%20project.md). In this table `P` is the folder containing `nero-session.json`, `D` is the current approval digest, and `T` is an editable test file. Build plans are local. **Only build and run projects you trust.**

| Command after `cli/nero.py` | Result |
| --- | --- |
| `session plan P` | Lists files, hashes, compiler arguments and approval digest. Does not run project code. |
| `session watch P --approve D --frames 10 --pace 100` | Starts a PC app. Prints summaries, no taps. Choose 1–10000 frames and 20–1000 ms between reads. |
| `session panel P --approve D` | Opens the live PC preview. Watch is the default. Escape releases pending input. |
| `session check P T --approve D --act` | Runs one named focus test. Test files for `check` and `compare` can contain up to 64 steps and 256 KiB. Optional `--pace 100` and `--evidence NEW_FOLDER` for two private PNGs and a JSON report. Returns 0 on a pass, 2 on a failed check. |
| `session editor P --approve D` | Local MCP over standard input and output: observe, crop, timeline, pause. No editor permission to tap or edit. |
| `session edit P FILE OLD NEW` | Preview a single exact source replacement. Add `--accept EDIT_DIGEST` only after reviewing it. |
| `session compare P OTHER T --before-sha D --after-sha OTHER_DIGEST --act` | Run the same test in two approved folders. Return 0 only for a confirmed focus divergence followed by a pass on a different binary; otherwise 2 or an error. |

Run `py -3 -IB cli/nero.py help` in the full source folder on Windows or `python3 -IB cli/nero.py help` on Ubuntu. Append `--help` to any command for its exact syntax. Replace uppercase names with your own values. The installed tools are a smaller copy; start from the full source for the graphical demo, editor and native build.

## Projects

| Command after `nero.py` | Result |
| --- | --- |
| `install DIR` · `uninstall DIR` | Create or remove the local tool copy. Choose a new folder for installation. See [Set up Nero](Set%20up%20Nero.md). |
| `setup` · `doctor` | Check the local tools, compiler and templates. No PS5 is needed. |
| `init NAME --template TYPE` | Create a new child folder. Omit the option for `text`. See [Templates](Templates.md). |
| `build` · `build --clean` | Compile in the project folder. The first can reuse a verified build; the second rebuilds. |
| `test` | Check compilation only. Does not run the program. |
| `history` · `restore` | List successful builds or recover the latest verified output. Neither restores `main.c`. |
| `app --host --sha256 HASH ACTION…` | Run a sequence of `status`, `install`, `launch`, `restart` and `stop` on this PC. See [App sessions](App%20sessions.md). |

From `first-menu`, run `py -3 -IB ../NeroTools/cli/nero.py history`. Compare the record with your last successful build. To recover that output, repeat with `restore` instead of `history`. If no usable copy exists, repair your source and use `build --clean`. Keep `.nero/history.json` and `.nero/app.bin` together with the project’s private build files.

## Pictures and native builds

| Command | Guide |
| --- | --- |
| `run --host-demo --evidence DIR` | [Find and fix a problem](Find%20and%20fix%20a%20problem.md) · [Test a game](Test%20a%20game.md) |
| `compare-display FIRST SECOND` · `read-display --build ID FIRST SECOND` | [App pictures](App%20pictures.md) explains P6 files and the 16-character test build tag. |
| `build-native --sdk-dir SDK --out DIR` | [Native builds](Native%20builds.md) covers local compilation and the build receipt. |
| `title inspect SOURCE` · `title prepare SOURCE --out DIR --sha256 HASH` | Inspect a folder or prepare a verified copy for packaging. |
| `title status SOURCE --inbox DIR --title ID --sha256 HASH` · `title stage` with the same arguments | Check or copy a complete title into a private library. See [Native builds](Native%20builds.md). |

## Devices

| Command group | Purpose |
| --- | --- |
| `device add NAME -` · `device status` | Save or check one address. See [Check a connection](Check%20a%20connection.md) for `-` and `--profile NAME`. |
| `device connect --no-auto-ftp` · `device ftpsrv-version` | Check existing services or ask for the current release tag. Without the flag, `connect` can start a server. See [Connect safely](Connect%20safely.md). |
| `device app status` · `device app load` · `device app verify-launch TITLE` · `device app kill TITLE` | Experimental app operations. Read [App sessions](App%20sessions.md) for prerequisites, side effects, time limits and confirmation. |

## Other programs

- [Editor tools](Editor%20tools.md) covers `mcp/server.py`, `mcp/install.py`, `mcp/startrail.py` and the editor test.
- [App pictures](App%20pictures.md) covers `adapters/ps5/screenshot.py`, the button and gesture checks and saved pictures.
- [Make your first app](Make%20your%20first%20app.md) covers the standalone graphical test. [Templates](Templates.md) includes the three menu designs.

## Local documentation package

From the checkout root in Ubuntu, run `python3 -IB scripts/package/preview.py --out ../private-preview` with a new folder name. Open `SHA256SUMS.txt` there and run `(cd ../private-preview && sha256sum -c SHA256SUMS.txt)`. Both archives should say `OK`. Extract `Nero-Wiki.zip` to read **Nero → Start Here.md** offline. `Nero-Preview.zip` contains selected source files and the guide, not a console installer. The optional `--comparison` accepts only a matching copy of the included PC illustration. If packaging fails, use a clean checkout rather than removing the checks.

## Update or remove Nero


Use [Set up Nero](Set%20up%20Nero.md) to remove the tools only when finished. Keep your own projects and any backups. Extract a newer preview into a **new** folder, then repeat setup there. Do not overwrite an old project.

For help, include the Windows version, the action you tried, the first error, and what you expected. Remove addresses, usernames, access codes and private pictures before sharing anything. See [When something goes wrong](When%20something%20goes%20wrong.md).

---

[← When something goes wrong](When%20something%20goes%20wrong.md) · [Guide index](Start%20Here.md)
