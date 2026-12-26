# Run the local checks

## Evidence and independence

This is a test specification. No host implementation, hardware behavior or product compatibility is verified here. Label each result host, simulated, hardware or unverified. Record revision, fixture identity, build hash, test case, expected result, observed result and evidence reference. An independent reviewer must repeat the checks from a clean checkout of the submitted revision. A failed assertion returns for correction with reproducible steps; submission alone is not a pass.

## Local checks

Run checks on this machine. Validation is local; hardware checks are separate and require the designated console.

From the repository root on Linux or WSL with real symlink support:

```sh
set -e
export NERO_REQUIRE_LINKS=1
for suite in host capture security integration mcp native clients companion; do
  python3 -B -m unittest discover -s "tests/$suite" -v
done
```

On Windows PowerShell (filesystem-dependent fallbacks stay explicit):

```powershell
py -3 -B -m unittest discover -s tests/host -v
py -3 -B -m unittest discover -s tests/companion -v
py -3 -IB tests/companion/check_panel.py
```

Use a desktop with Tk and Zig for the Windows panel check. The test compiles the included C example, clicks scaled controls, checks delayed visual feedback, pauses input and reads a past frame. Windows tests also exercise file permissions on NTFS. If symbolic links are unavailable on Windows, verify those tests separately on Linux. The full Linux suite needs a C++ compiler, Make and CMake in addition to the C compiler.

## Test a fresh checkout

Use Python 3.12+, a C compiler, SDL2 development files, `pkg-config` and Pillow in Ubuntu. Start from the checkout root. A single discovery command at `tests/` can silently miss the nested suites. Check counts, failures and skips separately. The optional external clients require their own environment; see [Clients](CLIENTS.md).

```sh
python3 -IB cli/nero.py run --host-demo --evidence ../counter-check
python3 -IB tests/bridge/check_channel.py --evidence ../button-check
python3 -IB tests/bridge/check_stdio.py --evidence ../editor-pictures
python3 -IB tests/bridge/check_pad.py --evidence ../pad-check
python3 -IB scripts/package/preview.py --out ../private-preview
(cd ../private-preview && sha256sum -c SHA256SUMS.txt)
```

Choose new output paths for every run. Follow [the counter exercise](Nero/Find%20and%20fix%20a%20problem.md) and [picture guide](Nero/App%20pictures.md) to inspect the results. Open `Nero/Start Here.md` in the extracted wiki. The source preview and wiki are private; neither contains the SDK. The package builder runs from the checkout, not the exported ZIP. Check [native builds](Nero/Native%20builds.md) separately with the approved local SDK. Do not run hosted workflows.

## Clean host setup

Start with an empty temporary workspace and Python 3.12. Inventory prerequisites and count setup actions. Use unittest, mock toolchains, an in-memory app, synthetic screenshots and a controllable monotonic clock. Require neither network access nor an SDK for this suite. Exercise the CLI and MCP stdio frontends against identical requests and compare typed results. Check that diagnostics never corrupt protocol output.

Restart after changing UI preferences and selected views. Confirm persistence without restoring an active session, held input or credentials. Test missing and corrupt preferences with safe defaults. Remove the test installation and its disposable state, then repeat setup. Verify unrelated files and prior user data remain untouched.

## Contract and lifecycle matrix

- Accept `{"version":1,"operation":"status","timeout_ms":3000}`. Reject `{"version":1,"operation":"status","timeout_ms":0}` as `invalid` and an unknown version as `unsupported`.
- Reject unpaired capture and input as `unpaired`. Reject mismatched confirmation, changed app identity, wrong build and repeated action sequence without acting. A missing capability must return `unsupported`, never a broader fallback.
- Advance simulated time through action expiry, timeout and heartbeat loss. Exercise cancel and disconnect during capture and while input is held. Verify release of every held control, a single terminal outcome and no automatic replay after reconnect.
- Supply missing frame fields, invalid dimensions and altered screenshot bytes. Reject each. A repeated identifier is `stale_frame` even with a healthy heartbeat. A forced fresh frame with identical pixels must be accepted when its identifier advances.
- Add synthetic canary strings to the test logs. Never use a real credential. Verify redaction before persistence, bounded incremental output and absence of private data in exported summaries.

## Build recovery

Use isolated mock builds to produce a known-good artifact followed by a failed incremental build. Confirm that only staging changes, diagnostics identify the failed step and the previous artifact hash survives. Exercise explicit retry, successful promotion and rollback. Verify restore selects the recorded last good artifact and that failure never triggers deployment.

## Visual regression fixture

Create an original geometric counter with a deterministic initial value. On a disposable test branch, make the label display two increments for one action. Keep the intentional fault out of the release build. Save a fresh before frame, submit one bounded increment and save the next eligible frame. Compare the visible numeral against the expected single increment. Replay the same initial state and sequence to reproduce the defect, then repeat with the corrected fixture. Preserve both outcomes and distinguish a rendering defect from stale capture or duplicated input.

## Original game challenge

Use an original small game with two distinct layouts, three visible collectibles per layout, obstacles, a start menu and a victory screen. Verify pause, stop, immediate input release and recovery from a blocked route. Reset each layout to a documented starting frame. The player must collect all three items and reach the goal using visible frames alone. Do not expose hidden coordinates, internal state, logs or fixture answers to the player. Record each action and fresh observation.

An independent scorer examines the saved frames and action sequence for each layout. Require visible collection of all three items and a visible goal completion state. Reject missing evidence, an early goal or stale observations. Record completion rate, action count, response latency, elapsed time, screenshots and the replayable timeline separately for each layout. Repeat from reset to check reproducibility.

## Separate hardware gate

Hardware checks require an approved application interface and exclusive lock. Independently confirm pairing, app-only screenshots, build attribution, input release and recovery after disconnect. Repeat the visual fixtures with real before and after frames. Compare setup effort, first verified frame time and recovery against recorded baselines only. Keep hardware evidence separate from simulated results; unavailable facilities remain unverified.
