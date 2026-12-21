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

## Update or remove Nero

Use [[Set up Nero]] to remove the tools only when finished. Keep your own projects and any backups. Extract a newer preview into a **new** folder, then repeat setup there. Do not overwrite an old project.

For help, include the Windows version, the action you tried, the first error, and what you expected. Remove addresses, usernames, access codes and private pictures before sharing anything. See [[When something goes wrong]].

Return to [[Start Here]].
