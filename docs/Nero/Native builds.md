---
title: Native builds
tags: [nero]
---

# From source to a checked export

## Build the bundled PS5 demo offline

Use the full Nero source folder, not the installed PC tools. This builds the demo, not your current project. It doesn't install anything or contact a console. The PC `doctor` command checks only the PC tools.

1. Open Ubuntu in WSL in the source folder. You need Python 3.12 or later, `readelf`, `nm` and a trusted local SDK. Nero doesn't include the SDK.
2. Find the SDK folder containing `ps5-payload-sdk`, `sdl2-ps5-payload`. Choose an existing private output folder outside both Nero and the SDK.
3. Replace both example paths with your Linux paths and run:

```sh
python3 -IB cli/nero.py build-native --sdk-dir "/path/to/sdk" --out "/path/to/output"
```

Look for `"target": "x86_64-sie-ps5"` and the `file` path in the JSON result. Each successful build creates a new `nero-` folder with `nero.elf` and its `build.json` record. This confirms a build, not a console test. The build includes an optional app connection for frames, events and app-only controls. It remains closed without a deployment token. Read [Connect safely](Connect%20safely.md) before using any network feature. The separate app-control helper is not part of this build.

If `demo/build_prospero.py` or a source file is missing, reopen the complete source folder. For `Missing development component`, check the SDK root and the named file. If Nero rejects `--out`, create a separate writable folder and try again.

## Check a native build before handing it off

Use Windows PowerShell in the full source folder. You need Python 3.12 or newer. Only use your own private folders. Keep them separate from the Nero source, the SDK and each other. None of these commands pairs with or controls a console.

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

For a development connection, see [Check a connection](Check%20a%20connection.md).

All four `title` commands accept `--timeout-ms` (1–120000, default 30000). Nero checks the time between blocks. If a copy times out, check `status` before repeating it. Keep the original build and receipt together.

---

[← Editor tools](Editor%20tools.md) · [Guide index](Start%20Here.md) · [Connect safely →](Connect%20safely.md)
