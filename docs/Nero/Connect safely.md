---
title: Connect safely
tags: [nero, setup]
---
# Check before you run an app

You need Windows, Python 3.12 or newer and the Nero source folder. This check does not start an app or change the PS5.

1. Open the folder that contains `mcp` in File Explorer. Type `powershell` in the address bar and press **Enter**.
2. Run this check:

   ```powershell
   py -3 -I -B mcp\server.py --doctor
   ```

3. Look for `"ok":true` and `"paired":false`. The first means the local tool works. The second means it cannot see or control a PS5 app. That is expected for this standalone preview.

**If the file is missing**, open the Nero source folder, not just the guide folder. If the tool is busy, let the current test stop before trying again. Do not delete a device lock or paste passwords into chat.

For a console run, Nero needs a connected service that can start the paired app. A capture card is optional. Closing a session can take a few seconds. If you see **Cleanup not confirmed**, stop sending buttons. Wait for the service to confirm that the app stopped and released its controls before trying again. If the device stays busy, do not remove the lock.

Next: [[Make your first app]] · [[Start Here]]