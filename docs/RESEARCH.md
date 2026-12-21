# Nero compatibility research

These are source inspections, not compatibility claims. Linked revisions fix the scope of each observation. License labels describe the files inspected, not permission to redistribute a whole project. No reference was installed, wrapped or executed.

## Source matrix

| Reference and commit | License file | Documented or observed in source | Nero decision (inferred) |
|---|---|---|---|
| griches/PS5_DevLoop `118000a73dc7` | GPL v3 text.[13] | Title-specific frame path reflected in client; docs distinguish app frame vs full screen. About one second for app frame is an upstream estimate only, not a timed first verified launch. No reference executed.[14][15] | Adopt an independently designed observe-act-observe workflow for attributable verification. Reject installing, invoking, wrapping or depending on PS5_DevLoop. |
| deegolol/echo `7efeb0e74530` | MIT.[16] | Primary-monitor JPEG change filtering with optional forced frame, width and quality controls; README names a Windows installer.[17][18] | Adopt configurable frame-change filtering with forced fresh observations to reduce transfers without hiding unchanged verification results. Reject desktop capture. |
| RJ-14/chute `9e216105db85` | MIT.[19] | OSDriver interface and dry-run / platform selection; README includes downloads and screenshot sections.[20][21] | Adopt narrow capability adapters and a deterministic dry-run backend to test contracts and unsupported operations without hardware. |
| ps5-payload-dev/sdk `c733146e790f` | GPL v3 text.[22] | Community PS5 SDK hello-world example prepares a greeting; no redistribution, build, or supported deployment path established.[23][24] | Adopt a separately configured local SDK adapter with prerequisite checks and build recovery. Reject SDK redistribution to avoid assuming distribution rights. |
| ps5-payload-dev/SDL `ee4c47dc0d61` | zlib-style.[25] | SDL PS5 video source defines window framebuffer creation; upstream generic documentation is not a test of capture or controller injection.[26][27] | Adopt separate app-owned frame export and input contracts so rendering support cannot be mistaken for verified capture or controller support. |
| ps5-payload-dev/LakeSnes `a2db69012364` | MIT.[28] | README.prospero identifies LakeSnes PS5 port. Main includes file-reading code. Emulator example, not runtime verification.[29][30] | Adopt an original deterministic visual fixture for repeatable state transitions. Reject emulator dependencies and external content requirements. |
| ps5-payload-dev/yquake2 `9e233b6a601c` | mixed; GPLv2 and other components.[31] | Yamagi game client README. Unix main contains FPU initialization. PS5 support cannot be inferred from a repository owner.[32][33] | Reject a full game engine as the first validation target because unrelated dependencies would complicate failure diagnosis. |
| ps5-payload-dev/libcross2d `829b167262d3` | GPL v3 text.[34] | Graphics library test draws rectangles; readme names several platforms, not proof of a working PS5 target.[35][36] | Adopt original geometric scenes with predictable pixel regions to distinguish rendering, frame freshness and input-response failures. |
| ps5-payload-dev/dlnaplay `5d9246deb190` | GPL v3 text.[37] | DLNA / UPnP audio and video player README describing network and local media sources. Source includes usage and help.[38][39] | Reject general media discovery and streaming because the paired app needs only bounded frame delivery. |
| ps5-payload-dev/launchpad `429eb69ab54c` | GPL v3 text.[40] | Web-based launch utility; embedded asset macro observed. Reject broad launcher access and system modifications.[41][42] | Reject general launch management to keep all companion operations confined to the explicitly paired development app. |
| modelcontextprotocol/python-sdk `159edd355ced` | MIT.[43] | MCP tools described in README, server stdio transport source. No live client verification.[44][45] | Adopt an independently implemented MCP stdio frontend sharing validated operations with the offline CLI to prevent inconsistent behavior. |
| realLesiedd/FileDen `8e889508dfe2` | GPL v3 text.[46] | File manager with a phone web UI, file operations and background jobs reported. Source contains local settings loading. No remote filesystem exposure wanted.[47][48] | Reject remote file management. Adopt bounded, redacted diagnostics and build-status records to support recovery without filesystem exposure. |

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

Observed: the supplied pinned source observations identify a title-specific client frame path, framebuffer creation, an OSDriver abstraction and a client transport. Documented: upstream descriptions distinguish capture modes and describe client workflows; these are not runtime observations. Input-interface inspection was unsuccessful within the supplied evidence: the pinned SDL, chute and PS5_DevLoop entries do not identify an inspected application controller-input declaration, action contract or release implementation. No input API or controller capability can therefore be asserted from this matrix. Unknowns include application-only capture fidelity, controller behavior, deployment compatibility and end-to-end performance. Inferred feasibility is limited to an original host prototype and a cooperating development app.

Require explicit pairing, capability negotiation and app-owned frame export. Bind each observation and allowlisted, time-limited controller action to the active session, build and sequence number. Require automatic app-local input release on expiry, cancellation, disconnect or heartbeat loss. Return explicit unsupported results when capabilities are absent, without simulated success or broader fallback. Keep SDK installation and licensing separate; redistribute no SDK files, reference code or third-party assets. Preserve the last successful build and bounded, redacted diagnostics after failure without automatic deployment. Isolate host tests with synthetic frames, temporary workspaces, mock toolchains, simulated clocks and an in-memory app adapter. Keep simulated and hardware evidence distinct. Hardware validation requires an approved app interface and the exclusive lock.

## Recommendation

Use Python 3.12 with typed dataclasses, argparse, asyncio, JSON, SQLite and unittest for an offline-first host companion, plus a small original C adapter embedded in the paired development app. Define a versioned capability contract shared by the offline CLI and optional MCP stdio frontend. Implement deterministic host tests for build recovery, frame sequencing, configurable change filtering, forced fresh observations, controller-action expiry, heartbeat loss, input release, diagnostic redaction and explicit unsupported responses. Validate an original geometric fixture through the approved app interface before claiming live capture or controller compatibility. Implement all companion code independently.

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
