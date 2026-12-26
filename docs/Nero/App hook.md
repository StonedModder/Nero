---
title: App hook
tags: [nero]
---

# Connect a C or C++ project

Start with [the PC walkthrough](Live%20project.md). Keep your renderer. Add a small PC test entry point that reads one line, advances your app and returns your own framebuffer. See `examples/sound-menu/main.c` in the checkout for a working example, including binary output on Windows.

## Declare the build

Place `nero-session.json` at the project root. Use forward slashes and list every input, including headers, resource files and build scripts. Nero stages only these files in a new folder.

```json
{"name":"Sound menu","recipe":"c","inputs":["main.c","menu.c","menu.h","accent.txt"]}
```

- `c` and `c++` compile the listed `.c`, `.cc`, `.cpp` or `.cxx` files together with the staging folder on the header search path. Use the matching language. The compiler comes from your trusted PATH outside the project.
- `make` runs the default target in your declared `Makefile`. Produce `app` (`app.exe` on Windows) in the staging root. `cmake` needs `CMakeLists.txt`, configures and builds in `out`, and expects `out/app` or `out/app.exe`. Set the output directory explicitly for multi-configuration generators. Use your build file to link local graphics libraries. Build scripts are executable code, not restricted configuration.
- Use ordinary, unlinked files. Names can include letters, digits, underscores and internal dots and hyphens. Exclude hidden files and generated outputs. The limits are 512 inputs, 32 MiB per file and 128 MiB in total. The plan does not pin external libraries, tools or environment settings.

## Return pictures on request

Read one ASCII line from standard input: `frame`, `up`, `down`, `left`, `right`, `cross` or `circle`. Treat each button as a single tap. On end of input release any app-side input. Do not control other applications. Write one UTF-8 JSON header line followed **immediately** by exactly `width × height × 3` raw bytes. Use 8-bit red, green, blue, row by row from top left without padding. Flush after each frame. Keep diagnostics off standard output. Keep headers under 16 KiB and respond promptly; reads older than 1.5 seconds are not accepted.

```json
{"build":"BUILD","session":"RUN","seq":1,"width":192,"height":108,"focus":"Audio","color":[42,202,182],"nodes":[{"id":"Audio","box":[16,12,160,24],"source":"menu.c","line":5}]}
```

Replace `BUILD` and `RUN` with the exact `NERO_BUILD` and `NERO_SESSION` environment values. Increase `seq` even when pixels are unchanged. Keep dimensions fixed for a run. Restart the session after a resize. These are local correlation checks, not remote authentication.

For a picture only, omit `nodes`, `focus` and `color`. To check focus, return a node for every control and a consistent highlight color. The rectangle is left, top, width, height in framebuffer pixels. At least half the pixels must match the color exactly and only one rectangle may match. The app’s reported focus, if present, must agree. A highlight is not proof that every letter or value was drawn correctly. For independent pixel checks, Python callers can pass `regions=[("Audio", [16,12,160,24], (42,202,182))]` to `Session` instead of using app-supplied positions. Declare all expected targets. Set `takeover` to true when a user intervenes; stop issuing app input immediately in the app itself.

## PC and PS5 are different targets

These commands execute PC builds. A PS5 integration must supply a trusted paired provider, exclusive device lease, verified native artifact, install readback, exact running title and instance, fresh frames, input ownership checks and release. `companion.session.paired` is a Python integration interface; it does not provision a console, install a service or establish pairing. The PC example cannot demonstrate PS5 support. See [Connect safely](Connect%20safely.md).

[Start Here](Start%20Here.md)
