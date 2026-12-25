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

3. Look for `"ok":true`, `"connection_scope":"this_server"` and `"adapter_bound":false`. This command starts a separate copy of Nero, checks it and exits. It never contacts your console. `"paired":false` here is normal.
4. In your connected editor, ask: “Run Nero’s doctor check. Which app is this copy connected to?” Read that answer separately. `"adapter_bound":true` means this copy has an app connection set up. It does not prove the app is still running. For the PC example below, look for `"connected":true` and `"backend":"host"` and ask for a fresh picture. The two answers can differ.

**No Nero tools listed?** Use step 2 to check the folder and Python version. See [[Reference]] for editor setup. If the editor only has the standalone server, use the PC example below for buttons and pictures. You do not need Remote Play or a capture card.

## Remember a console on this PC

If your development tools already saved one address for Nero, go straight to step 2. This is a local address book, not a sign-in. It does not give Nero permission to press buttons.

1. To save a new address, run `py -3 -IB cli\nero.py device add living-room -` from the original Nero folder. Enter the local address when the cursor waits. Use a name of up to 32 lowercase letters, digits or hyphens, starting with a letter. Nero saves the address only after a **ready** or **standby** answer. Look for `"saved":true`.
2. Run `py -3 -IB cli\nero.py device status`. Nero checks the only saved console. It never searches the network.
3. If you see **choose_profile**, use `py -3 -IB cli\nero.py device status --profile living-room`. If you see **no_profile**, add the console first. **profile_exists** means the original address was not replaced.

Nero stores each address as plain text, not a password, in `%USERPROFILE%\.nero-devices` on Windows or `~/.nero-devices` on Linux. A host can set `NERO_DEVICE_HOME` to an absolute private folder outside a repository instead. **unsafe_store** means to check that folder, its permissions and the file. On WSL, keep the profiles in your Linux home folder. Windows-mounted folders may not support private permissions. Never use a shared folder, link or shortcut. To forget a console, remove just its own file (for example, `living-room.nero`). Removing the PC tools leaves this folder alone.

## Check whether your PS5 answers

This is optional. It checks one console on your home network. It cannot pair, wake the console, start an app or take a picture.

1. On the PS5, open **Settings → Network → Connection Status → View Connection Status**. Find the **IPv4 Address**. Keep it private.
2. Open Command Prompt in the original Nero folder. Run this command. When the cursor waits, type the address and press **Enter**. The address is not part of the command history.

```bat
py -3 -IB cli\nero.py device status -
```

3. Look for `{"ok":true,"status":"ready"}`. That means the console answered. `standby` means it reported rest mode. Neither result proves that an app is connected.

**No answer?** For `timeout` or `network_error`, check that your computer and console are on the same network and try once more. A timeout does not prove that the PS5 is off. For `invalid_address`, check the digits. Enter just the address, not a web link. For `invalid_reply`, verify the console address before trying again. The tool does not look for other devices.

## Check PS5 services separately

In Command Prompt, run `py -3 -IB cli\nero.py device connect -` and type the private address on the next line. For a saved console, use `py -3 -IB cli\nero.py device connect --profile living-room`. You can also use `NeroTools\cli\nero.py` after installation. The check does not sign in or press buttons. When no FTP greeting is present, it fetches the latest stable official `ftpsrv-ps5.elf`, verifies the release digest, and sends it to the loader on port 9021. Add `--no-auto-ftp` to skip that recovery step.

- `status` and `ok` describe discovery only. `network: response` means at least one network reply, even a refused connection.
- Nero checks port 2121 first. If the greeting is missing or invalid, it tries 2120 within the same time limit. Only `ftp.greeting: ready` identifies a responding FTP service. Read `ftp.port` for the port and `ftp.other` for the other attempt, if any. If neither is ready, no service was selected.
- `accepted` followed by a greeting timeout means something answered but did not finish the FTP greeting. Check the existing service before trying again. Do not assume the console froze or start a second copy.
- `app.connect: accepted` means a socket opened. For a title check, look for a fresh picture and the correct running build. This command leaves `screen` and `title` unknown.

**Check the upstream version (optional).** `py -3 -IB cli\nero.py device ftpsrv-version` contacts GitHub, not your console. `latest` is the stable release tag, not the installed version. If it is `null`, the lookup failed. `device connect` performs the download and start automatically when the loader is reachable; use `--no-auto-ftp` for a read-only check.

## Check, verify or stop the running PS5 app

ShadowMount Plus writes a lifecycle line such as `[GAME] started: PPSA12849 pid=123 app_id=0x12345678` to its debug log. Nero reads that bounded log over the local ShadowMount API (port 10101) and uses a small app-control payload (port 9117) for the live running title.

1. Build `nero-appctl.elf` from `adapters/ps5/appctl.c` with the PS5 payload SDK and copy it to `%USERPROFILE%\.nero-devices\nero-appctl.elf` (or set `NERO_APPCTL_ELF`). Load it with `py -3 -IB cli\nero.py device app load -` or let `device app kill` load the cached copy.
2. Run `py -3 -IB cli\nero.py device app status --profile living-room`. `OK none` means no big app is running; otherwise look for `title` and `app_id`.
3. After launching your title, run `py -3 -IB cli\nero.py device app verify-launch PPSA12849 --profile living-room`. Look for `state: started` and `running: true`; `exit_observed: true` reports that the title exited soon after the launch line.
4. Run `py -3 -IB cli\nero.py device app kill PPSA12849 --profile living-room`. It refuses a different or unknown title. `state: closed` with `verified: true` means the follow-up check no longer sees that title; `unconfirmed` means the request was sent but closure was not proven.

## See pictures from the running PC app

Use Ubuntu with Python 3.12 or newer and the tools listed under **See the graphical example** in [[Make your first app]]. This check starts a separate copy of Star Trail on your computer. It does not use Remote Play or pair a PS5.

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

The pictures above come from the PC app. The check also tests a private connection using sample data. In `report.json`, `"simulated_pipe_cases": 8` means those eight checks passed. It does not mean eight consoles connected.

A development host can pass pictures and button presses through a private connection it opens when it starts Star Trail. This route does not need Remote Play. The host must still pair with the app and confirm the running build. The PC command does not do that. If the host loses the app or reports a different build, reconnect through that host and request a new picture before pressing a button.

Return to [[Start Here]].

## When a development host starts the app for you

1. Use the host that already manages your development console and supports Nero’s automatic connection. The standalone PC preview has no console driver. A **Ready** network reply alone is not enough.
2. Start Star Trail from that host. Nero asks the host to verify the selected console and the app build. It checks a fresh, nonblank picture before opening the connection. You do not need a Remote Play viewer for this path.
3. Ask for a new picture with **image** set to **true** before each button. A frame number alone does not count. If you see **No enrolled console driver**, check that the host supports the selected console. If you see **Ambiguous console**, the host has more than one matching entry. Do not pick a different console to work around it.

This path has been checked with a test driver only. Return to [[Start Here]].