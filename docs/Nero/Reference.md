---
title: Reference
tags: [nero, setup]
---
# Check the local connection

Nero can answer a check on your PC without a console. Some editors use **MCP**, a way for a program to ask Nero for a specific action. This check does not change your editor or connect to your PS5.

1. Open the Nero source folder in Windows. Look for the `mcp` folder. You need Python 3.12 or later.
2. Type `cmd` in the address bar and press **Enter**. A Command Prompt window opens.
3. Run this check:

```bat
py -3 -I -B mcp\server.py --doctor
```

Look for `"ok":true`. That means the program answered. `"paired":false` and `"capabilities":[]` mean no development app is connected. A local check cannot prove what is on your TV.

| Message | What to do |
| --- | --- |
| `invalid` | Copy the full line into Command Prompt. |
| `unpaired` | Stop. Don't send buttons until Nero identifies your development app. |
| `unsupported` | Use `doctor` to check which actions are available. |
| `cancelled` | Nero stopped waiting. Check that no button is held before continuing. |
| `timeout` or `disconnected` | Check the app and its controller before trying again. Don't repeat a button blindly. |

If Windows cannot find the file, check that `mcp\server.py` exists in the folder you opened. If `py` isn't recognized, check the Python installation first.

## Keep your editor settings safe

For editors that use a JSON file with a `mcpServers` group of entries, Nero's optional setup tool adds `nero-host`. It needs a separate, unused backup file. That backup contains **all** the original settings. Keep it private. Restoring a backup refuses to overwrite changes you made after setup.

To see the options without editing anything, run `py -3 -I -B mcp\install.py --help`. Don't use this tool for other settings formats.

## Build the bundled PS5 demo offline

Use the full Nero source folder, not the installed PC tools. This builds the demo, not your current project. It doesn't install anything or contact a console. The PC `doctor` command checks only the PC tools.

1. Open Ubuntu in WSL in the source folder. You need Python 3.12 or later, `readelf`, `nm` and a trusted local SDK. Nero doesn't include the SDK.
2. Find the SDK folder containing `ps5-payload-sdk`, `sdl2-ps5` and `ps5-opengl-sdk-1.0.2`. Choose an existing private output folder outside both Nero and the SDK.
3. Replace both example paths with your Linux paths and run:

```sh
python3 -IB cli/nero.py build-native --sdk-dir "/path/to/sdk" --out "/path/to/output"
```

Look for `"target": "x86_64-sie-ps5"` and the `file` path in the JSON result. Each successful build creates a new `nero-` folder with `nero.elf` and its `build.json` record. This confirms a build, not a console test.

If `demo/build_prospero.py` or a source file is missing, reopen the complete source folder. For `Missing development component`, check the SDK root and the named file. If Nero rejects `--out`, create a separate writable folder and try again.

## Update or remove Nero

Use [[Set up Nero]] to remove the tools only when finished. Keep your own projects and any backups. Extract a newer preview into a **new** folder, then repeat setup there. Do not overwrite an old project.

For help, include the Windows version, the action you tried, the first error, and what you expected. Remove addresses, usernames, access codes and private pictures before sharing anything. See [[When something goes wrong]].

Return to [[Start Here]].
