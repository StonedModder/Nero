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
