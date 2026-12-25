---
title: Editor tools
tags: [nero]
---

# Connect an editor

MCP lets an editor ask Nero for a picture or an action through a local program. The standard server and the Star Trail demo are different programs.

1. Open the source folder in File Explorer. Type `cmd` in the address bar and press **Enter**.
2. Type this line and press **Enter**:

```bat
py -3 -I -B mcp\server.py --doctor
```

3. Look for `"ok":true`, `"connection_scope":"this_server"` and `"adapter_bound":false`. This command starts a separate copy of Nero, checks it and exits. It never contacts your console. `"paired":false` here is normal.
4. In your connected editor, ask: “Run Nero’s doctor check. Which app is this copy connected to?” Read that answer separately. `"adapter_bound":true` means this copy has an app connection set up. It does not prove the app is still running. For the PC example below, look for `"connected":true` and `"backend":"host"` and ask for a fresh picture. The two answers can differ.

**No Nero tools listed?** Use step 2 to check the folder and Python version. Follow the setup below. If the editor only has the standalone server, use the PC example below for buttons and pictures. You do not need Remote Play or a capture card.

## Keep your editor settings safe

For editors that use a JSON file with a `mcpServers` group of entries, Nero's optional setup tool adds `nero-host`. It needs a separate, unused backup file. That backup contains **all** the original settings. Keep it private. Restoring a backup refuses to overwrite changes you made after setup.

To see the options without editing anything, run `py -3 -I -B mcp\install.py --help`. Don't use this tool for other settings formats.

Close the editor first. In PowerShell, replace both paths with your own. Choose an existing settings file and a **new** backup name in a private folder.

```powershell
$config = 'D:\Private\settings.json'
$backup = 'D:\Private\before-nero.json'
py -3 -IB mcp/install.py install $config $backup
```

Look for `installed`. Reopen the editor and check for `nero-host`. This registers the standalone server, not Star Trail. To undo the change, close the editor and run `py -3 -IB mcp/install.py restore $config $backup` in the same shell. Look for `restored`. If refused, keep both files and compare the settings privately. Never replace newer work with an old backup.

## See pictures from the running PC app

Use Ubuntu with Python 3.12 or newer and the tools listed under **See the graphical example** in [Make your first app](Make%20your%20first%20app.md). This check starts a separate copy of Star Trail on your computer. It does not use Remote Play or pair a PS5.

1. Open Ubuntu in the Nero source folder. Pick a new output folder next to it. This example uses **editor-pictures**.
2. Run the following command. It sends requests as an editor would, without changing your editor settings.

```sh
python3 -I -B tests/bridge/check_stdio.py --evidence ../editor-pictures
```

3. Open **editor-pictures**. The menu in `menu.png` should change to Settings in `settings.png` after **Cross**. Compare it with `lagoon.png`: **Right** turns the background blue-green. In `left.png`, **Left** should have changed it back to Charcoal without leaving Settings.
4. Open `report.json`. Look for `"backend": "host"` and `"physical": false`. The check also tries a late button press. `"stale_rejected": true` means Nero ignored it.

If the folder already exists, use another name. If the build fails, check the Ubuntu requirements and try again in a fresh folder. No window opens during this check.

**See “MCP request … failed”?** Note the request number and error code. The app may have received the last button press. Don't repeat it. Run the check again with a fresh folder, such as `../editor-pictures-2`. Open the new `report.json` before comparing pictures.

For an editor that runs local commands in Ubuntu, start `python3 -I -B mcp/startrail.py --host-demo` from the Nero source folder as its standard input/output server. This mode starts a temporary PC app, not a console. Ask for `doctor`: expect `"connected":true`, `"paired":false` and `"backend":"host"`. Ask for `capture` with `image` set to `true` to get a picture. Without that option, Nero returns only the picture details. Capture again before each button press. A late press closes the session. Restart the server to reconnect. Stop the server to close the temporary app; its settings are not saved between runs.

## What the connection check proves

The pictures above come from the PC app. If `report.json` shows `simulated_pipe_cases: 8`, those are eight checks with sample data, not eight real connections. A standalone server cannot tell you what is on a TV.

## When a development host starts the app for you

1. Use a trusted host that already manages your designated development console and supports the paired app connection. This path has been checked with a test driver only.
2. Start Star Trail from that host. The host must verify the selected console and app build. Look for a fresh, nonblank app picture. A network reply or saved image is not enough.
3. Ask for a fresh picture with `image: true` before each input. If the connection is lost or the build changes, stop and reconnect through the same host. `No enrolled console driver` means there is no matching driver. `Ambiguous console` means more than one matched. Check the host’s selection rather than choosing another device.

## Other editor modes

Use just one startup option at a time. Choose your Python 3.12+ executable, then give the editor separate arguments `-I`, `-B`, the absolute path to `mcp/server.py`, and the option and values below. Restart the server when changing modes. Never put a password in the settings.

- **Test a single request** in Ubuntu: `python3 -IB mcp/server.py --request '{"version":1,"operation":"capabilities"}'`. Expect a reply and an exit, not a persistent server. Don’t include this option or `--doctor` in the editor entry.
- **Compare two pictures:** `--display-pair FIRST SECOND` takes the two same-size P6 files from [App pictures](App%20pictures.md). Ask `display` for the changed pixel count. Set `image` to `before` or `after` for a preview. This mode cannot press buttons.
- **Manage a PC app:** start in the project directory with `--host-project-sha256 HASH` from [App sessions](App%20sessions.md). The `app` tool accepts `action`: start with `status`, then `install`, `launch`, `restart` or `stop` if available. Use the latest `revision` as `if_revision` to guard a change. If the state has changed, read status again. Close the session when finished.
- **Check a title export:** `--title-inbox SOURCE INBOX TITLE SHA256` uses the four values from [Native builds](Native%20builds.md). This authorizes copying to the library. Use only an unwatched test inbox for practice. Ask the `title` tool for `action: status`, then `stage` only if you intend to copy, then `status` again. A staged folder does not prove registration.

## Ask for one change at a time

| Tool | Use it to… |
| --- | --- |
| `doctor`, `capabilities` | Check this server and the actions available now. |
| `status` | Ask which app state is available. |
| `capture` | Read the current frame details. In the Star Trail server, request `image: true` for a PNG. |
| `input` | Send one `button`: `cross`, `circle`, `triangle`, `up`, `down`, `left` or `right`. Check the next picture. |
| `logs` | Read recent events. Use `cursor` and `limit` to request a small batch. |
| `pad` (only if listed) | Send a gesture for the latest `frame_id`. Sticks `lx`, `ly`, `rx`, `ry` run from −100 to 100; right and down are positive. Triggers `l2`, `r2` run from 0 to 255. `hold_ms` is 1–2000, normally 50. |

Example: “Show me the Star Trail menu. If Settings is selected, press Cross once and show me the result.” If the new picture is missing or late, stop. Check the current selection again instead of repeating Cross. See [App pictures](App%20pictures.md) for the local gesture test.

---

[← App pictures](App%20pictures.md) · [Guide index](Start%20Here.md) · [Native builds →](Native%20builds.md)
