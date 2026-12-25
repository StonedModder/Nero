---
title: Check a connection
tags: [nero]
---

# Check the console and its services

Use Windows Command Prompt in the source folder. These examples do not start services. Read [Connect safely](Connect%20safely.md) before changing options.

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

## Check services without changing the console

```bat
py -3 -IB cli\nero.py device connect --no-auto-ftp --profile living-room
```

For a one-time check, replace `--profile living-room` with `-` and enter the address when prompted. Do not put an address directly after `connect`.

| Result | What it means |
| --- | --- |
| `ok` or `status: ready` | The console answered discovery. Read the other results separately. |
| `app.connect: accepted` | A connection opened. It does not tell you the active title or show a picture. |
| `ftp.greeting: ready` | An FTP service sent a complete welcome. Look at `ftp.port`. Login and a file transfer are separate checks. |
| `accepted` with an error, timeout or incomplete greeting | A connection opened but Nero could not read the whole reply. The service may still work in another client. |
| `screen` or `title` is `unknown` | Nero did not verify it. Do not infer a crash. |

Nero tries 2121 first, then 2120 if needed. The welcome can span several lines: `220-` starts a longer message and `220 ` ends it. If present, `ftp.other` shows the other attempt.

**FileZilla works but Nero does not?** Compare the actual address and port in FileZilla’s successful connection log with the current console address. Repeat the check with `-` instead of the saved profile. A stale address, a different port or a client parsing error can give two different results. Keep the working service running. Report the port, greeting result and first error without the address, login or full log.

## Understand automatic recovery

Omitting `--no-auto-ftp` can cause Nero to download the official stable ftpsrv release, check the download against its release digest and request startup. This can replace an existing service and interrupt transfers. A download, a request and a responding server are three different results. `ftp_setup.status: start_unconfirmed` means Nero could not confirm startup. Check again with automatic recovery **off**. Do not assume a second start is safe.

`device ftpsrv-version` asks GitHub for the latest release tag. It does not contact the PS5 or identify the version you are using.

---

[← Connect safely](Connect%20safely.md) · [Guide index](Start%20Here.md) · [When something goes wrong →](When%20something%20goes%20wrong.md)
