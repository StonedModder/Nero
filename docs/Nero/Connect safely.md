---
title: Connect safely
tags: [nero]
---

# Check before you run an app

You need Windows, Python 3.12 or newer and the Nero source folder. This check does not start an app or change the PS5.

1. Open the folder that contains `mcp` in File Explorer. Type `powershell` in the address bar and press **Enter**.
2. Run this check:

   ```powershell
   py -3 -I -B mcp\server.py --doctor
   ```

3. Look for `"ok":true` and `"adapter_bound":false`. This copy works but has no app attached. A request for a picture here returns `disconnected` with the reason `no_adapter`. Neither that result nor `"paired":false` tells you whether the PS5 is registered elsewhere.

**If the file is missing**, open the Nero source folder, not just the guide folder. If the tool is busy, let the current test stop before trying again. Do not delete a device lock or paste passwords into chat.

For a console run, Nero needs a connected service that can start the paired app. Closing a session can take a few seconds. If you see **Cleanup not confirmed**, stop sending buttons. Wait for the service to confirm that the app stopped and released its controls before trying again. If the device stays busy, do not remove the lock.

## Using another development app

A saved device profile tells Nero **where** to check. The paired host decides **which app** may run. One console can have several enrolled apps. Select one exact title and its approved build in the trusted host, not in a tool message. Older device-only entries still select the example, never another app.

If the connection check says `ready` but the app refuses a connection, check that app's service separately. You can still verify and stage a local export. A standalone `--doctor` result does not describe another running host. See [App sessions](App%20sessions.md) for the handoff.

## Which actions change something?

- `device status` asks one console for its power state. `device add` also saves a file on your computer. Neither pairs it.
- `device connect --no-auto-ftp` checks for replies. Without the flag, Nero can download and start a privileged FTP service. That may interrupt a working session. Use the non-changing check first.
- Console app commands can load a helper or close an app. Save progress before a planned stop. A title ID is not permission to control an app.
- Use a trusted, isolated development network. The demo’s app connection uses a private token, not encryption. Keep tokens, local profiles, log files and screenshots out of shared folders. Never forward these services to the Internet.

For app gestures, Nero uses one fresh picture per action. If the app detects that the connection closed during a held input, it releases that input on its next check. Reconnect and request a new picture before sending another action. This is not a system controller disconnect.

If a controller assignment prompt appears, stop sending inputs. Resolve it locally and check a new picture before continuing. Never disconnect someone else’s controller. A missing picture is not a reason to restart a console.

---

[← Native builds](Native%20builds.md) · [Guide index](Start%20Here.md) · [Check a connection →](Check%20a%20connection.md)
