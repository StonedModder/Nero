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
| `disconnected` with `no_adapter` | This copy of Nero has no app connection. Check the copy your editor is using. No console was contacted. |
| `unpaired` | This app connection has no confirmed session. Check the selected app before sending buttons. |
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

## Try a different menu design

Open Ubuntu in the extracted **Nero-Preview** folder. You need the C compiler from [[Make your first app]]. These examples draw pictures on the PC. They do not install anything on a console.

1. Build the example once. Run these commands in Ubuntu. Choose new output names if you already have files with these names.

```sh
cc -std=c11 native/nero.c templates/observatory.c -o ../observatory
../observatory sky down cross > ../orion.ppm
../observatory tide up > ../water.ppm
../observatory summit > ../peak.ppm
```

2. Open the pictures in the parent folder with an image viewer that supports PPM. In **Sky Atlas**, **Orion** should be selected and its note should read **Three bright stars in a row**. **Tide Log** should highlight **Slack water**. **Summit** starts on **Saddle**.
3. Try adding `circle` after `cross` and before `>` in the first picture command. Use a fresh filename. The note changes back to a hint. Each command starts at the first item. `up` and `down` wrap around the list.

If you get an empty picture, check the spelling of the theme and the buttons. Only use the lowercase words shown above. If the build fails, check that the folder contains `templates/observatory.c` and `native/nero.h`.

**To make it yours:** edit a copy of the example. Use up to 11 characters per title or item and 30 per hint. Stick to English letters, numbers, spaces, periods, dashes and slashes. Keep each label nonempty. Rebuild after editing. The menu needs three items. A white bar and arrow show the selection without relying on color. Leave `still` at 1 for a fixed scene. In Star Trail, `reduce_motion` stops decorative movement. `NeroEvents` can notify an app of selections, errors and pickups. Setting `muted` to 1 turns off those notifications without disabling buttons. No sound recordings are included.

## Start and stop your own PC build

Use a project you made and trust. This runs your program with your normal PC permissions. It does not install anything on a console. A matching build number checks the copy, not whether its code is safe.

1. Finish [[Set up Nero]]. Open PowerShell in the original Nero folder. Pick a new project name if `Lantern` already exists.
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

If the code is rejected, check the folder name, rebuild and use the new code. If closing fails, check your PC before trying again. Do not start a second copy. Type `cd ..` to return to the Nero folder. For a visual example, see [[App pictures]].

## Check a native build before handing it off

Use Windows PowerShell in the extracted preview folder. You need Python 3.12 or newer. Only use your own private folders. Keep them separate from the Nero source, the SDK and each other. None of these commands pairs with or controls a console.

1. Replace `D:\MyBuild` with the folder containing your `nero.elf` and `build.json`. Inspect it. If it came from WSL, select its Windows folder on the same drive.

```powershell
$build = 'D:\MyBuild'
$info = py -3 -IB cli/nero.py title inspect $build | ConvertFrom-Json
$info
```

2. Look for `packager_input` and check that `binary` matches your original build receipt. This is **not** an installed app. To give a verified copy to your development packaging tool, replace `D:\PrivateOutput` with an existing private folder.

```powershell
py -3 -IB cli/nero.py title prepare $build --out 'D:\PrivateOutput' --sha256 $info.sha256
```

3. Look for `prepared`. The new `build-` folder has the executable and its receipt. Use your own development tool to export the title. Nero does not sign it. Renaming the executable is not packaging.

### If you already have a complete title folder

Use a trusted export with `eboot.bin` and `sce_sys/param.json`. The export must contain only the app files. Nero checks the layout and bytes, **not** whether the console accepts them. The following example copies a folder. It does not register, install or start the title.

1. Replace the three example values. Use your actual title ID, not the display name. Choose an existing private inbox with an existing `library` subfolder. Only `library` may be watched for imports. Leave the inbox itself unwatched.
2. Run the first block. Check for `title_folder` and the expected title ID. The long `sha256` value identifies all the files together. Use only an export you trust.

```powershell
$source = 'D:\MyExport'
$inbox = 'D:\MyInbox'
$id = 'DEMO00001'
$export = py -3 -IB cli/nero.py title inspect $source | ConvertFrom-Json
$export
```

3. Check the destination, copy once and read it back. If an importer watches the library, this may trigger that importer. Use an unwatched library to test the copy alone.

```powershell
py -3 -IB cli/nero.py title status $source --inbox $inbox --title $id --sha256 $export.sha256
py -3 -IB cli/nero.py title stage $source --inbox $inbox --title $id --sha256 $export.sha256
py -3 -IB cli/nero.py title status $source --inbox $inbox --title $id --sha256 $export.sha256
```

Expect `absent` on a fresh library, then `staged` twice. An identical copy is reused. `registration: unknown` means there is no confirmation from the console. Check your development host separately. Do not treat a library entry as proof the app launched.

- `atomic_publish_unsupported`: use Windows Python on a Windows drive. In Ubuntu use a Linux filesystem for the inbox, not a Windows drive mounted in WSL. Nero will not risk replacing an existing directory.
- `title_export_required`: select the complete export, not a build or ZIP. `check_folders`: check that the folders exist, including `library`, and that you can use them.
- `source_changed`: wait for the build or export to finish. Keep that folder unchanged. Inspect it again and compare the new code with the one you intended to copy.
- `wrong_digest` or `destination_conflict`: compare with your original copy. Keep the old version. Use a fresh inbox for a new build. If the copy was interrupted, run `status` before retrying.

For a development connection, see [[Check a connection]].

## Check a PS5 screenshot (source preview)

A **PS5 screen** picture includes system dialogs. An **app frame** shows only what the app drew. A screen picture cannot verify the running build, player number or a crash. Never share a picture that shows personal information.

To inspect a screenshot you already exported from the PS5, use a checkout with Python and Pillow installed. From its root, run `python -m adapters.ps5.screenshot first.jpg --out first-preview.png`. For a second picture run `python -m adapters.ps5.screenshot second.jpg --previous first.jpg --out change.png`. Choose a new output name each time. This is a local comparison, not a live connection.

The short reply reports a small preview, a crop around a change, or `unchanged` with no new image. It never sends the original in text. A change can be a clock or notification. Check the selected label before crediting an action. An unchanged picture alone does not mean a freeze.

Live capture requires a trusted connection to the PS5 gallery and one confirmed Create action. The host adapter waits for one new stable image and leaves it on the PS5. This is not a bundled controller or a desktop capture. If the service does not reply, the result is unknown. Do not reuse an old picture. If the format is unsupported, export a JPEG or PNG from your PS5.

## Enable FTP and control a running PS5 app

`device connect` checks discovery and services, then fetches the latest stable official `ftpsrv-ps5.elf` when no FTP greeting is available. It verifies the release SHA-256 digest before sending the payload to the console loader on TCP 9021. Use `--no-auto-ftp` for a read-only check. The greeting parser accepts both single-line `220 ` replies and multi-line `220-` banners.

`device app status`, `device app verify-launch TITLE` and `device app kill TITLE` use the exact nine-character title ID. Launch evidence comes from ShadowMount Plus's `[GAME] started:` debug-log line read through its POST API on port 10101. The app-control payload (`adapters/ps5/appctl.c`, port 9114) reports the running big app and refuses `kill` unless the visible title matches. `kill` reports `closed` only after a follow-up `status` no longer shows that title; use `unconfirmed` as a warning, not success.

## Update or remove Nero

Use [[Set up Nero]] to remove the tools only when finished. Keep your own projects and any backups. Extract a newer preview into a **new** folder, then repeat setup there. Do not overwrite an old project.

For help, include the Windows version, the action you tried, the first error, and what you expected. Remove addresses, usernames, access codes and private pictures before sharing anything. See [[When something goes wrong]].

Return to [[Start Here]].