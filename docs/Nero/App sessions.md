---
title: App sessions
tags: [nero]
---

# Run one app at a time

## Start and stop your own PC build

Use a project you made and trust. This runs your program with your normal PC permissions. It does not install anything on a console. A matching build number checks the copy, not whether its code is safe.

1. Finish [Set up Nero](Set%20up%20Nero.md). Open PowerShell in the original Nero folder. Pick a new project name if `Lantern` already exists.
2. Create a menu and build it. The last word of the build message is a 64-character code that identifies your program.

```powershell
py -3 -IB NeroTools/cli/nero.py init Lantern --template menu
cd Lantern
py -3 -IB ../NeroTools/cli/nero.py build
```

3. Paste that full code when asked. Do not use a code from another project or a downloaded program.

```powershell
$build = Read-Host 'Paste the full code from your build'
py -3 -IB ../NeroTools/cli/nero.py app --host --sha256 $build status install launch restart stop
```

4. Look for `"states":["absent","installed","running","running","stopped"]` and `"closed":true`. This checks the program in the background, not a window. The temporary copy and its settings go away when the command ends. Your project stays. Short programs may show `exited` instead of `running`.

If the code is rejected, check the folder name, rebuild and use the new code. If closing fails, check your PC before trying again. Do not start a second copy. Type `cd ..` to return to the Nero folder. For a visual example, see [App pictures](App%20pictures.md).

Use one to sixteen actions in the same command. `status` reads the current state; `install` copies the verified build into the temporary folder; `launch` starts it; `restart` replaces that instance; `stop` asks it to close. A new command starts a new session.

## Hand off a development title

1. Use `title inspect` on a complete, trusted export. Compare the exact title ID and **full folder hash** with your independent approval. A file hash or a ZIP hash is different.
2. Use `title stage` and `title status` with that ID and hash and a private inbox. `staged` means the local copy matched. It does not mean installed, paired or running.
3. In your trusted development host, select an enrollment for the exact device and title, not just the device. Use the inbox's `library` folder as the build root. The driver must verify the registered copy and provide title pictures. A driver that only runs the example cannot launch a different app.
4. Check the first picture. In an editor, request a fresh picture with `image=true` before sending input. If two enrollments match or the title changed, stop and check the host configuration.

In the full source preview, see `docs/SECURITY.md` for the driver methods and picture format. You do not need to rename your app or rebuild it as Star Trail.

## Understand console results

The experimental `device app` group is separate from the PC example. It requires a compatible development environment, permission to control the selected app and exclusive use of the console. **Even a status check can start a helper.** Use [Check a connection](Check%20a%20connection.md) for non-changing diagnostics.

| Action | What to look for |
| --- | --- |
| `status` | The title the helper identifies now. A missing reply means unknown, not stopped. |
| `load` | Requests the console helper. The optional `--payload` selects a local binary. This can run privileged code. No helper binary ships with this guide. |
| `verify-launch TITLE` | Watches for a matching start. Begin observing **before** opening the app. This command does not launch it. `started` indicates a start; `not_observed` means the wait expired without confirmation. A fresh start is not proof the title stayed open. |
| `kill TITLE` | Requests closure of the matching title. Unsaved progress can be lost. Save and use normal in-app exit first. `closed` indicates a confirmed stop; `unconfirmed` means the wait did not establish a stop. Acknowledgement without a later state check is not proof of closure. |

`TITLE` is the exact ID (four uppercase letters and five digits), not the display name. Select a saved profile or use `-` for private input. `--timeout-ms` controls the wait: launch defaults to 20000 (1000–120000), closure to 8000 (1000–60000).

ShadowMount Plus can report a start in its debug log when logging is enabled. Installation and mounting do not count. During a handoff one process exits while the same app continues. If the log rotated, an old event is all you have, or the service stopped answering, inspect the current app before doing anything else. Do not repeat a close request on an unknown or replacement app.

---

[← Protect an existing project](Protect%20an%20existing%20project.md) · [Guide index](Start%20Here.md) · [Find and fix a problem →](Find%20and%20fix%20a%20problem.md)
