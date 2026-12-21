---
title: Check a connection
tags: [nero, setup]
---
# Can your editor talk to Nero?

Start with the Nero source folder and Python 3.12 or newer. This test checks the program on your computer. It does not install anything on a PS5.

1. Open the source folder in File Explorer. Type `cmd` in the address bar and press **Enter**.
2. Type this line and press **Enter**:

```bat
py -3 -I -B mcp\server.py --doctor
```

3. Look for `"ok":true`. Now use your connected editor to ask: “Run Nero’s doctor check. Is a development app paired?”
4. Compare the answers. In this preview, `"paired":false` means the program answered but no app is connected. Buttons and screenshots are unavailable in this mode. You do not need a capture card.

**No Nero tools listed?** The command in step 2 works without an editor. Use it to check the folder and Python version. See [[Reference]] before changing any editor settings. If the editor reports a device and this check does not, stop and check which copy you opened.

## See pictures from the running PC app

Use Ubuntu with Python 3.12 or newer and the tools listed under **See the graphical example** in [[Make your first app]]. This check starts a separate copy of Star Trail on your computer. It does not use Remote Play or pair a PS5.

1. Open Ubuntu in the Nero source folder. Pick a new output folder next to it. This example uses **editor-pictures**.
2. Run the following command. It sends requests as an editor would, without changing your editor settings.

```sh
python3 -I -B tests/bridge/check_stdio.py --evidence ../editor-pictures
```

3. Open **editor-pictures**. The menu in `menu.png` should change to Settings in `settings.png` after **Cross**. Compare it with `lagoon.png`: **Right** turns the background blue-green.
4. Open `report.json`. Look for `"backend": "host"` and `"physical": false`. The check also tries a late button press. `"stale_rejected": true` means Nero ignored it.

If the folder already exists, use another name. If the build fails, check the Ubuntu requirements and try again in a fresh folder. No window opens during this check.

**See “MCP request … failed”?** Note the request number and error code. The app may have received the last button press. Don't repeat it. Run the check again with a fresh folder, such as `../editor-pictures-2`. Open the new `report.json` before comparing pictures.

For an editor that runs local commands in Ubuntu, start `python3 -I -B mcp/startrail.py --host-demo` from the Nero source folder as its standard input/output server. This mode starts a temporary PC app, not a console. Ask for `doctor`: expect `"connected":true`, `"paired":false` and `"backend":"host"`. Ask for `capture` with `image` set to `true` to get a picture. Without that option, Nero returns only the picture details. Capture again before each button press. A late press closes the session. Restart the server to reconnect. Stop the server to close the temporary app; its settings are not saved between runs.

Return to [[Start Here]].
