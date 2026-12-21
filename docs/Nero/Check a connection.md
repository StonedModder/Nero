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

Return to [[Start Here]].
