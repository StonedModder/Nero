# Nero companion architecture

## Purpose and boundary

Nero is an independent, provider-neutral companion for testing a cooperating development application. Observe a frame, perform one authorized action, then observe again to establish its effect. The host operates offline without a cloud account or model provider. This specification describes intended behavior, not an implementation or a compatibility claim.

## Components

Following N01, use Python 3.12 with typed dataclasses, argparse, asyncio, JSON, SQLite and unittest. The CLI and optional MCP over stdio frontend share one validated core, operation dispatcher and error mapping. Keep protocol output separate from diagnostics. Neither frontend exposes an arbitrary shell tool, filesystem browser or general launch service.

A portable C native library embedded in the application supplies narrow callbacks for application-owned screenshots, input and diagnostics. A separate paired app interface connects it to the host; stdio describes the frontend transport, not a device protocol. A deterministic in-memory adapter exercises the same boundaries without hardware. No external reference implementation or SDK is bundled.

## Version 1 contract

The contract defines a small typed subset. Decode a request into a version, operation and required integer `timeout_ms` between 1 and 3000 milliseconds inclusive. A frontend supplies 3000 if the user omits it. Reject booleans as integers. Validate operation-specific arguments before dispatch. Reject malformed values and unknown fields as `invalid`; reject unknown versions or unavailable capabilities as `unsupported`. Never substitute simulated success.

Example request: `{"version":1,"operation":"status","timeout_ms":3000}`. An illustrative negotiated result is `{"version":1,"capabilities":["status","capture"]}`. On that connection an input request fails with `unsupported`. A zero timeout is `invalid`.

- `status` reports pairing state and negotiated capabilities.
- `capture` returns a bounded application frame and its metadata.
- `input` accepts only allowlisted application-local actions with bounded duration and an increasing sequence bound to the active session and build.
- `logs` returns bounded, redacted application diagnostics, never unrestricted files.

These names do not guarantee availability. Pairing and cancellation are lifecycle controls, not additional advertised operations.

## Identity, consent and lifecycle

To pair, display the application identity and build fingerprint on both sides. Require local confirmation of the matching identity and a fresh challenge before granting a session. Reject missing confirmation as `unpaired`. Protect credentials in the host credential store, keep session material ephemeral and revoke it on unpairing. Never persist credentials in UI state, logs, evidence or source control. Require renewed confirmation after an identity change.

Measure timeout using a monotonic clock. A cancel request stops pending work and returns `cancelled`; an expired deadline returns `timeout`. On disconnect return `disconnected`. The native watchdog must release all input on cancellation, timeout, action expiry, disconnect or heartbeat loss, even if the host cannot respond. Never automatically replay an uncertain action. A heartbeat establishes liveness, not frame freshness.

## Frames, state and evidence

Require `frame_id`, `source`, `build`, `captured_at`, `width`, `height` and `sha256`. Use increasing frame identifiers within a session, UTC capture timestamps for correlation and SHA-256 over the delivered screenshot bytes for integrity. Validate dimensions, source, build and hash. Return `stale_frame` for an old observation. Forced observation must obtain a new frame even when its pixels and hash are unchanged.

Keep UI preferences and selected views in local SQLite storage; restore them without resuming control. Store bounded evidence separately: classification, before and after frames, build, action, elapsed time and expected versus observed result. Redact sensitive diagnostics before storage and exclude raw evidence from Git.

## Build isolation and evolution

Build in a separate staging workspace using an explicitly configured local toolchain. Record incremental diagnostics and artifact hashes. Promote only successful artifacts atomically; retain the last good build for restore after failure. Retry and deployment require separate decisions. Builds are not v1 remote operations.

Future proposals include richer frame filtering, incremental log cursors and additional typed build workflows. Require versioned negotiation, negative tests and independent review before expanding the contract.

## Scope of the interface

The JSON file is an interface inventory, not a complete wire schema. The example is a status envelope. Capture, input and logs require separately validated operation arguments before implementation. They stay unavailable until negotiated. Bind frames to the active application, session and build. Never treat a host fixture as a hardware observation.

## Project lifecycle v1

`integration/lifecycle.py` is the common CLI and MCP implementation. A trusted caller binds a target, project name, complete artifact SHA-256 and an already authorized adapter. Each binding owns exactly one selected app. A provider must scope its observations and updates to that app and device, enforce cancellation and deadlines, and implement bounded abort. A physical provider additionally requires authenticated pairing, an exclusive hardware lease, input release and recovery. Never derive those permissions from a picture, discovery reply or tool argument.

The adapter reports `status`, `install`, `launch` and `stop` independently. Without status it cannot bind. Without both launch and stop, the session offers neither. The core derives restart by confirming stop before starting a new instance. Requests are serialized. A successful write alone is not evidence. After a change, independently observe the full build identity and expected state, with a fresh instance tag for a launch. A process observed running does not prove a usable screen or a responsive UI. Verify those separately. No state-changing retry after an uncertain write: abort, close the session and inspect the target.

`adapters/local_app.py` is the PC implementation. From a **trusted local project directory**, supply the digest of your own reviewed PC build at startup. The CLI and MCP server use the same directory, history, source and binary checks. Install stages up to 64 MiB in a fresh temporary directory. Launch uses no shell or user arguments. Stop closes stdin before terminating an unresponsive direct child. The PC lease expires each child after five minutes. Temporary staging is not an OS sandbox: only run trusted foreground apps. Desktop descendants or background services are outside this contract. A CLI sequence runs at most 16 actions, then disposes the lease. Its `states` are observations before teardown, `closed` reports successful cleanup, and build prefixes are for display only.

Start the optional MCP session with `python -IB /path/to/Nero/mcp/server.py --host-project-sha256 FULL_SHA256` in that project. Only the `app` tool is advertised there. The normal server stays unbound. An embedded trusted host can instead call `serve(Lifecycle(binding, provider))` inside its own authorized lease and close the lease on exit. No console driver ships with this preview.

```json
{"name":"app","arguments":{"action":"status","timeout_ms":3000}}
```

`action` is one of status, install, launch, restart or stop as advertised. Optional `version` is 1, `timeout_ms` is 1–5000. Use the last `revision` as `if_revision` for an inexpensive status check or a guarded write. An unchanged reply applies only to that exact revision in the same session. A changed status returns a fresh observation. A stale write is rejected without changing the app. On `busy` check status again. On `reconnect_required` or `cleanup_unconfirmed` close the connection and check the local app before starting another session. Never send file paths, hashes, addresses or process IDs as tool arguments.

## Read-only display comparison

`python3 -IB mcp/server.py --display-pair first.ppm second.ppm` selects two local, trusted, equal-size P6 pictures at startup. Share only material the client may see. This mode exposes just `display`. Call it without arguments for the compact report, or use `{"name":"display","arguments":{"image":"after"}}` to add a 480 × 270 PNG. `before` selects the first picture. Restart to select another pair. No tool accepts a path or controls the app in this mode.

The CLI `compare-display` and MCP share `adapters.display.Review`. It counts differing RGB triples at the original resolution, computes short content references and retains only measurements and previews. If every channel spans at most two levels, the picture is flat. Otherwise the mean byte value below 48 is dim, 208 or above is bright, and the rest is detail. These are hints, not a signal detector. Video noise can change pixels. Neither an unchanged image nor a changed image proves liveness. Ingest order and time are not capture metadata. No device or build is inferred. Use `read-display` for separate optical correlation; a matching strip still is not authentication.
