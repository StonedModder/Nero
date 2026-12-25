# Nero compatibility research

These are source inspections, not compatibility claims. Linked revisions fix the scope of each observation. License labels describe the files inspected, not permission to redistribute a whole project. No reference was installed, wrapped or executed.

## Source matrix

| Reference and commit | License file | Documented by upstream | Observed in source | Nero decision (inferred) |
|---|---|---|---|---|
| griches/PS5_DevLoop `118000a73dc7` | GPL v3 text.[13] | The guide distinguishes an app frame from a full-screen capture. Its estimate for one app frame is not a timed first launch.[14] | The client identifies cooperating titles for frame requests.[15] | Adopt an independently designed observe-act-observe workflow to verify attributable outcomes; reject installing, invoking, wrapping or depending on PS5_DevLoop to preserve independence. |
| deegolol/echo `7efeb0e74530` | MIT.[16] | The guide names a Windows setup executable.[17] | The primary-screen grabber can skip unchanged frames, force a refresh and adjust image size and quality.[18] | Adopt configurable change filtering with forced fresh observations to reduce transfers without masking unchanged outcomes; reject desktop capture to preserve application isolation. |
| RJ-14/chute `9e216105db85` | MIT.[19] | The guide links to releases and screenshots.[20] | The OS driver interface separates capabilities and selects a dry-run or platform driver.[21] | Adopt narrow capability adapters and a deterministic dry-run backend to test contracts and failure handling without hardware. |
| ps5-payload-dev/sdk `c733146e790f` | GPL v3 text.[22] | The README describes a community PS5 development kit.[23] | The hello-world sample constructs a greeting. This does not establish a supported deployment path.[24] | Adopt local prerequisite checks and recoverable builds to make setup failures actionable; reject SDK redistribution because distribution rights are not established. |
| ps5-payload-dev/SDL `ee4c47dc0d61` | zlib-style.[25] | The generic SDL overview covers joystick and graphics access.[26] | The PS5 video backend defines window framebuffer creation. That does not demonstrate a frame export.[27] | Adopt separate application-owned frame export and controller-action contracts to prevent rendering or polling capabilities from being mistaken for remote interaction support. |
| ps5-payload-dev/LakeSnes `a2db69012364` | MIT.[28] | The port note identifies LakeSnes for PS5.[29] | The emulator reads state data through a file helper.[30] | Adopt an original deterministic visual fixture to reproduce state transitions; reject emulator dependencies and external content requirements to simplify validation. |
| ps5-payload-dev/yquake2 `9e233b6a601c` | mixed; GPLv2 and other components.[31] | The README describes the Yamagi game client.[32] | Unix startup initializes the floating-point environment. This does not establish PS5 support.[33] | Reject a full game engine as the initial validation target because unrelated dependencies would obscure companion failures. |
| ps5-payload-dev/libcross2d `829b167262d3` | GPL v3 text.[34] | The library names several target platforms.[35] | The rendering test constructs geometric rectangles.[36] | Adopt original geometric scenes with predictable pixel regions to distinguish rendering, frame freshness and input-response failures. |
| ps5-payload-dev/dlnaplay `5d9246deb190` | GPL v3 text.[37] | The player guide lists local media and UPnP or DLNA sources.[38] | The executable parses a help option and prints usage.[39] | Reject general media discovery and streaming because bounded application-frame delivery is sufficient for visual verification. |
| ps5-payload-dev/launchpad `429eb69ab54c` | GPL v3 text.[40] | The README describes a web-based launch utility.[41] | The source includes an asset embedding macro.[42] | Reject general launch management to keep every companion operation confined to the explicitly paired development application. |
| modelcontextprotocol/python-sdk `159edd355ced` | MIT.[43] | The SDK guide describes exposing tools to an MCP host.[44] | The server module provides a standard input and output transport.[45] | Adopt an independently implemented MCP stdio frontend sharing validated operations with the offline CLI to prevent inconsistent behavior between clients. |
| realLesiedd/FileDen `8e889508dfe2` | GPL v3 text.[46] | The guide describes a phone web interface, file operations and background jobs.[47] | The application includes a settings loader.[48] | Reject remote file management and adopt bounded, redacted diagnostics with build-status records to support recovery without filesystem exposure. |

**Observed input interface.** The pinned SDL header declares `SDL_GameControllerGetButton` and `SDL_GameControllerGetAxis` for reading local controller state.[49] These declarations do not establish remote input or automatic release. Both remain unverified for Nero.

## Comparison protocol

| Measure | Published reference baseline | Nero measurement |
|---|---|---|
| Setup actions | Not measured | Count a clean setup, including pairing |
| Time to first verified frame | Unknown; an individual title frame estimate is not launch time.[14] | Time from command to frame matched to the build |
| Recovery after failed build | Unknown | Retain the prior artifact, retry and verify its identity |
| Repeatability | Unknown | Replay the same inputs on the same build and initial state |
| Context cost | Unknown | Count text and image use separately on identical tasks |

No measured advantage is claimed.

## Current capabilities

**Observed on the host.** The compiler entry and Makefile fragment are present in both tested Linux distributions. The Hermes and Codex commands resolve on Windows. Presence is not a tested build or client session.

**Not verified.** Physical deployment, paired application access, video capture, controller input, application telemetry and a complete client run still require separate tests.

## Proposed boundaries

An independent homebrew companion is feasible as a host prototype with a cooperating development application. Live application-only frame export, remote controller actions, deployment compatibility and end-to-end performance remain unverified. Local controller polling declarations do not establish a remote-action or input-release interface. Require explicit pairing and capability negotiation. Accept only frames exported by the paired application and allowlisted, time-limited application-local actions bound to the active session, build and sequence number. Require automatic input release on expiry, cancellation, disconnect or heartbeat loss. Return explicit unsupported results for unavailable capabilities without broader fallback or simulated success.

Preserve the last successful build after failure, retain bounded and redacted diagnostics, and require explicit retry without automatic deployment. Keep SDK acquisition and licensing separate; redistribute no SDK files, reference code or third-party assets. Isolate host tests with synthetic frames, temporary workspaces, mock toolchains, simulated clocks and an in-memory application adapter. Keep simulated results distinct from hardware evidence. Hardware validation requires the approved application interface and exclusive lock.

## Recommendation

Use Python 3.12 with typed dataclasses, argparse, asyncio, JSON, SQLite and unittest for a maintainable offline-first host companion, plus a small original C adapter embedded in the paired development application. Define one versioned capability contract shared by the offline CLI and optional MCP stdio frontend. Implement deterministic tests for build recovery, frame sequencing, configurable change filtering, forced fresh observations, action expiry, heartbeat loss, automatic input release, diagnostic redaction and explicit unsupported responses. Validate an original geometric fixture through the approved application interface before claiming live capture or controller compatibility. Implement all companion code independently.

## Sources

[13] https://github.com/griches/PS5_DevLoop/blob/118000a73dc726f134ee5053b9b04d8bc4605556/LICENSE
[14] https://github.com/griches/PS5_DevLoop/blob/118000a73dc726f134ee5053b9b04d8bc4605556/README.md
[15] https://github.com/griches/PS5_DevLoop/blob/118000a73dc726f134ee5053b9b04d8bc4605556/tools/ps5loop.py
[16] https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/LICENSE
[17] https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/README.md
[18] https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/bridge/screen.py
[19] https://github.com/RJ-14/chute/blob/9e216105db85f45e67380773d6410843aadaf43c/LICENSE
[20] https://github.com/RJ-14/chute/blob/9e216105db85f45e67380773d6410843aadaf43c/README.md
[21] https://github.com/RJ-14/chute/blob/9e216105db85f45e67380773d6410843aadaf43c/src/main/os/driver.ts
[22] https://github.com/ps5-payload-dev/sdk/blob/c733146e790f7f14aad2cc16e600fdce2ddedd90/LICENSE
[23] https://github.com/ps5-payload-dev/sdk/blob/c733146e790f7f14aad2cc16e600fdce2ddedd90/README.md
[24] https://github.com/ps5-payload-dev/sdk/blob/c733146e790f7f14aad2cc16e600fdce2ddedd90/samples/hello_world/main.c
[25] https://github.com/ps5-payload-dev/SDL/blob/ee4c47dc0d617b3bc8f35108f9956baf228a1322/LICENSE.txt
[26] https://github.com/ps5-payload-dev/SDL/blob/ee4c47dc0d617b3bc8f35108f9956baf228a1322/README.md
[27] https://github.com/ps5-payload-dev/SDL/blob/ee4c47dc0d617b3bc8f35108f9956baf228a1322/src/video/ps5/SDL_ps5video.c
[28] https://github.com/ps5-payload-dev/LakeSnes/blob/a2db690123649c7ffbc68a663af31efb3a41bf3f/LICENSE.txt
[29] https://github.com/ps5-payload-dev/LakeSnes/blob/a2db690123649c7ffbc68a663af31efb3a41bf3f/README.prospero
[30] https://github.com/ps5-payload-dev/LakeSnes/blob/a2db690123649c7ffbc68a663af31efb3a41bf3f/main.c
[31] https://github.com/ps5-payload-dev/yquake2/blob/9e233b6a601c393be4ff1dcb1c003750346b8bbb/LICENSE
[32] https://github.com/ps5-payload-dev/yquake2/blob/9e233b6a601c393be4ff1dcb1c003750346b8bbb/README.md
[33] https://github.com/ps5-payload-dev/yquake2/blob/9e233b6a601c393be4ff1dcb1c003750346b8bbb/src/backends/unix/main.c
[34] https://github.com/ps5-payload-dev/libcross2d/blob/829b167262d3567a048b6e69416f8e3be399c098/LICENSE
[35] https://github.com/ps5-payload-dev/libcross2d/blob/829b167262d3567a048b6e69416f8e3be399c098/README.MD
[36] https://github.com/ps5-payload-dev/libcross2d/blob/829b167262d3567a048b6e69416f8e3be399c098/test/main.cpp
[37] https://github.com/ps5-payload-dev/dlnaplay/blob/5d9246deb190ff43af158399d64ce14173e399ae/LICENSE
[38] https://github.com/ps5-payload-dev/dlnaplay/blob/5d9246deb190ff43af158399d64ce14173e399ae/README.md
[39] https://github.com/ps5-payload-dev/dlnaplay/blob/5d9246deb190ff43af158399d64ce14173e399ae/src/main.cpp
[40] https://github.com/ps5-payload-dev/launchpad/blob/429eb69ab54cd49dffb64c29c223bae2af48835d/LICENSE
[41] https://github.com/ps5-payload-dev/launchpad/blob/429eb69ab54cd49dffb64c29c223bae2af48835d/README.md
[42] https://github.com/ps5-payload-dev/launchpad/blob/429eb69ab54cd49dffb64c29c223bae2af48835d/main.c
[43] https://github.com/modelcontextprotocol/python-sdk/blob/159edd355ced5c9be0ae6f3b8a51981e71af9a8e/LICENSE
[44] https://github.com/modelcontextprotocol/python-sdk/blob/159edd355ced5c9be0ae6f3b8a51981e71af9a8e/README.md
[45] https://github.com/modelcontextprotocol/python-sdk/blob/159edd355ced5c9be0ae6f3b8a51981e71af9a8e/src/mcp/server/stdio.py
[46] https://github.com/realLesiedd/FileDen/blob/8e889508dfe2a73e7469cd01c3504d60e560f564/LICENSE
[47] https://github.com/realLesiedd/FileDen/blob/8e889508dfe2a73e7469cd01c3504d60e560f564/README.md
[48] https://github.com/realLesiedd/FileDen/blob/8e889508dfe2a73e7469cd01c3504d60e560f564/main.c
[49] https://github.com/ps5-payload-dev/SDL/blob/ee4c47dc0d617b3bc8f35108f9956baf228a1322/include/SDL_gamecontroller.h

## Registration versus execution

[ShadowMount Plus, 34206a50bd85](https://github.com/drakmor/ShadowMountPlus/blob/34206a50bd8513c71a6a95fed8e721b6de957696/README.md) ([GPL-3.0](https://github.com/drakmor/ShadowMountPlus/blob/34206a50bd8513c71a6a95fed8e721b6de957696/LICENSE)). Documentation only: it describes library discovery, registration and installation. Its own guide warns that the web interface lacks authentication. The library state alone cannot establish a running, associated build. No software from this project was installed or executed for this comparison. Do not treat the library as an authenticated control channel.

As with PS5_DevLoop [14], separate the action from the evidence of its effect. Nero checks the staged build, then the running instance, then requires separate visual proof for an app claim. Neither a queued request nor a visible library tile passes the launch check. Setup effort, first-frame latency, build recovery, repeatability and context cost for this reference are unmeasured. No parity or performance claim.
